"""Test 17B: Multi-turn pi 1.9.0 agent A/B on 6 tasks from qwen4-pi-lora/tasks/eval_hard.

Runs inside WSL2 (Ubuntu-24.04) using a compiled /tmp/pi-eval binary (-mode local)
and a tiny SSE-preserving HTTP proxy that injects exact sampling parameters
(temperature, top_p, top_k, min_p) per config without restarting Basalt or
modifying qwen4-pi-lora.
"""

from __future__ import annotations

import http.client
import http.server
import json
import os
import shutil
import socketserver
import subprocess
import sys
import threading
import time
import urllib.parse
from pathlib import Path
from typing import Any

UPSTREAM_HOST = "127.0.0.1"
UPSTREAM_PORT = 8091
PI_EVAL_BIN = "/tmp/pi-eval"
TASKS_SRC = Path("/mnt/e/Dev/Projects/llm/qwen4-pi-lora/tasks/eval_hard")
TASKS_STAGE = Path("/tmp/t17b-tasks")
RUNS_DIR = Path("/tmp/t17b-runs")
OUT_JSON = Path("/mnt/e/Dev/Projects/llm/qwen4-35b-a3b-8gb-lab/data/bench-test17b-pi-eval-hard.json")

SELECTED_TASKS = [
    "hard_anc_pi_0002",    # anchor, baseline FAIL
    "hard_go_conc_0001",   # go, baseline PASS (regression canary)
    "hard_go_conc_0005",   # go, baseline PASS + cjk=2 canary
    "hard_go_conc_0013",   # go, baseline PASS + cjk=2 canary
    "hard_go_std_0004",    # go, baseline FAIL (improvement canary)
    "hard_go_std_0014",    # go, baseline FAIL (improvement canary)
]

CONFIGS = [
    {"name": "base_t10", "model": "qwen4-local", "temperature": 1.0, "top_p": 0.95, "top_k": 20, "min_p": 0.0},
    {"name": "base_t06", "model": "qwen4-local", "temperature": 0.6, "top_p": 0.95, "top_k": 20, "min_p": 0.01},
    {"name": "open_t06", "model": "qwen4-open",  "temperature": 0.6, "top_p": 0.95, "top_k": 20, "min_p": 0.01},
]


class ThreadedHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def make_proxy_handler(sampling: dict[str, Any]):
    class SamplingProxy(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt: str, *args: Any) -> None:
            pass

        def _forward(self) -> None:
            length = int(self.headers.get("Content-Length", "0") or "0")
            body = self.rfile.read(length) if length > 0 else b""
            if self.command == "POST" and "/chat/completions" in self.path and body:
                try:
                    obj = json.loads(body.decode("utf-8"))
                    obj["temperature"] = sampling["temperature"]
                    obj["top_p"] = sampling["top_p"]
                    obj["top_k"] = sampling["top_k"]
                    obj["min_p"] = sampling["min_p"]
                    body = json.dumps(obj).encode("utf-8")
                except Exception:
                    pass

            conn = http.client.HTTPConnection(UPSTREAM_HOST, UPSTREAM_PORT, timeout=300)
            try:
                fwd_headers = {}
                for k, v in self.headers.items():
                    kl = k.lower()
                    if kl in ("host", "content-length", "connection", "transfer-encoding"):
                        continue
                    fwd_headers[k] = v
                fwd_headers["Host"] = f"{UPSTREAM_HOST}:{UPSTREAM_PORT}"
                if body:
                    fwd_headers["Content-Length"] = str(len(body))
                fwd_headers["Connection"] = "close"

                conn.request(self.command, self.path, body=body if body else None, headers=fwd_headers)
                resp = conn.getresponse()

                self.send_response(resp.status, resp.reason)
                is_chunked = False
                for k, v in resp.getheaders():
                    kl = k.lower()
                    if kl in ("connection", "keep-alive", "transfer-encoding"):
                        continue
                    self.send_header(k, v)
                if resp.getheader("Content-Length") is None:
                    self.send_header("Transfer-Encoding", "chunked")
                    is_chunked = True
                self.send_header("Connection", "close")
                self.end_headers()

                read_fn = resp.read1 if hasattr(resp, "read1") else resp.read
                while True:
                    chunk = read_fn(4096)
                    if not chunk:
                        break
                    if is_chunked:
                        self.wfile.write(f"{len(chunk):x}\r\n".encode("ascii") + chunk + b"\r\n")
                    else:
                        self.wfile.write(chunk)
                    self.wfile.flush()
                if is_chunked:
                    self.wfile.write(b"0\r\n\r\n")
                    self.wfile.flush()
            except Exception as exc:
                msg = f"proxy error: {exc}".encode("utf-8")
                try:
                    self.send_response(502)
                    self.send_header("Content-Length", str(len(msg)))
                    self.send_header("Connection", "close")
                    self.end_headers()
                    self.wfile.write(msg)
                except Exception:
                    pass
            finally:
                conn.close()

        def do_GET(self) -> None:
            self._forward()

        def do_POST(self) -> None:
            self._forward()

    return SamplingProxy


def stage_tasks() -> None:
    if TASKS_STAGE.exists():
        shutil.rmtree(TASKS_STAGE)
    TASKS_STAGE.mkdir(parents=True, exist_ok=True)
    for tid in SELECTED_TASKS:
        shutil.copytree(TASKS_SRC / tid, TASKS_STAGE / tid)


def run_config(cfg: dict[str, Any]) -> dict[str, Any]:
    server = ThreadedHTTPServer(("127.0.0.1", 0), make_proxy_handler(cfg))
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    run_name = f"t17b-{cfg['name']}"
    run_dir = RUNS_DIR / run_name
    if run_dir.exists():
        shutil.rmtree(run_dir)

    env = os.environ.copy()
    env["PATH"] = "/home/erik/.local/go/bin:/home/erik/.nvm/versions/node/v22.23.3/bin:" + env.get("PATH", "")
    for k in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"):
        env.pop(k, None)

    cmd = [
        PI_EVAL_BIN,
        "run",
        "-tasks", str(TASKS_STAGE),
        "-mode", "local",
        "-upstream", f"http://127.0.0.1:{port}",
        "-model", cfg["model"],
        "-thinking", "medium",
        "-workers", "1",
        "-out", str(RUNS_DIR),
        "-name", run_name,
    ]
    print(f"\n=== RUN {cfg['name']} ({cfg['model']}, temp={cfg['temperature']}, min_p={cfg['min_p']}) via proxy :{port} ===", flush=True)
    t0 = time.perf_counter()
    try:
        proc = subprocess.Popen(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        assert proc.stdout is not None
        for line in proc.stdout:
            sys.stdout.write(line)
            sys.stdout.flush()
        rc = proc.wait()
    finally:
        server.shutdown()
        server.server_close()

    wall = round(time.perf_counter() - t0, 2)
    summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    results = [
        json.loads(line)
        for line in (run_dir / "results.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    # Trim verbose verify_output so output JSON stays compact
    for r in results:
        if r.get("verify_output") and len(r["verify_output"]) > 600:
            r["verify_output"] = r["verify_output"][:600] + "..."
    return {
        "config": cfg,
        "rc": rc,
        "wall_s": wall,
        "summary": summary,
        "results": results,
    }


def main() -> None:
    stage_tasks()
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    report: dict[str, Any] = {
        "selected_tasks": SELECTED_TASKS,
        "configs": CONFIGS,
        "runs": {},
    }
    for cfg in CONFIGS:
        report["runs"][cfg["name"]] = run_config(cfg)
        OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
        OUT_JSON.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print("\n================ TEST 17B (PI-EVAL HARD) SUMMARY ================", flush=True)
    for cfg in CONFIGS:
        run = report["runs"][cfg["name"]]
        s = run["summary"]
        print(
            f"{cfg['name']:10s} | pass={s['passed_tasks']}/{s['total_tasks']} ({s['pass_rate']*100:5.1f}%) | "
            f"turns={s['avg_turns']:.1f} | edit1st={s['edit_first_try_rate']*100:5.1f}% | "
            f"cjk={s['cjk_chars_total']} ({s['cjk_affected_tasks']} tasks) | "
            f"comp={s['avg_completion_tokens']:.0f} | wall={run['wall_s']:.1f}s",
            flush=True,
        )


if __name__ == "__main__":
    main()
