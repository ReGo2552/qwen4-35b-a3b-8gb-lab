// Zero-dependency mock API + static dev server for Frontend Agent #2.
// Implements CONTRACT.md endpoints backed by ../sample_data/fixtures.json in memory.
import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PORT = Number(process.env.PORT || 8096);
const fixturesPath = path.resolve(__dirname, "../sample_data/fixtures.json");
const state = JSON.parse(fs.readFileSync(fixturesPath, "utf8"));

const MIME = {
  ".html": "text/html; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".js": "application/javascript; charset=utf-8",
  ".mjs": "application/javascript; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".svg": "image/svg+xml",
  ".png": "image/png",
};

function sendJson(res, status, obj) {
  const body = JSON.stringify(obj);
  res.writeHead(status, { "Content-Type": "application/json; charset=utf-8" });
  res.end(body);
}

function readBody(req) {
  return new Promise((resolve, reject) => {
    let raw = "";
    req.on("data", (c) => (raw += c));
    req.on("end", () => {
      try {
        resolve(raw ? JSON.parse(raw) : {});
      } catch (e) {
        reject(e);
      }
    });
    req.on("error", reject);
  });
}

function pctDelta(base, cand) {
  return base > 0 ? ((cand - base) / base) * 100 : 0;
}

function compareRuns(baseRun, candRun) {
  const bs = baseRun.summary;
  const cs = candRun.summary;
  const mapB = new Map((baseRun.results || []).map((r) => [r.case_id, r]));
  const mapC = new Map((candRun.results || []).map((r) => [r.case_id, r]));
  const ids = [...new Set([...mapB.keys(), ...mapC.keys()])];
  const cases = ids.map((cid) => {
    const rb = mapB.get(cid) || {};
    const rc = mapC.get(cid) || {};
    const bp = Boolean(rb.passed);
    const cp = Boolean(rc.passed);
    return {
      case_id: cid,
      case_name: rb.case_name || rc.case_name || cid,
      category: rb.category || rc.category || "general",
      base_status: rb.status || "",
      cand_status: rc.status || "",
      base_passed: bp,
      cand_passed: cp,
      regression: bp && !cp,
      improvement: !bp && cp,
      base_ttft_ms: rb.ttft_ms || 0,
      cand_ttft_ms: rc.ttft_ms || 0,
      base_tps: rb.decode_tps || 0,
      cand_tps: rc.decode_tps || 0,
    };
  });
  return {
    base_run: {
      id: baseRun.id, label: baseRun.label, model: baseRun.model,
      temperature: baseRun.temperature, min_p: baseRun.min_p,
      status: baseRun.status, summary: bs,
    },
    cand_run: {
      id: candRun.id, label: candRun.label, model: candRun.model,
      temperature: candRun.temperature, min_p: candRun.min_p,
      status: candRun.status, summary: cs,
    },
    deltas: {
      pass_rate_delta: cs.pass_rate - bs.pass_rate,
      ttft_p50_delta_ms: cs.ttft_p50_ms - bs.ttft_p50_ms,
      ttft_p50_pct: pctDelta(bs.ttft_p50_ms, cs.ttft_p50_ms),
      decode_tps_p50_delta: cs.decode_tps_p50 - bs.decode_tps_p50,
      decode_tps_p50_pct: pctDelta(bs.decode_tps_p50, cs.decode_tps_p50),
    },
    cases,
  };
}

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, `http://127.0.0.1:${PORT}`);
  const p = url.pathname;

  if (p === "/health" && req.method === "GET") {
    return sendJson(res, 200, { status: "ok", version: "1.0.0" });
  }
  if (p === "/api/suites" && req.method === "GET") {
    return sendJson(res, 200, { suites: state.suites });
  }
  if (p === "/api/suites" && req.method === "POST") {
    try {
      const b = await readBody(req);
      if (!b.name || !Array.isArray(b.cases) || b.cases.length === 0) {
        return sendJson(res, 400, { error: "invalid suite" });
      }
      const suite = {
        id: `suite-${Date.now().toString(36)}`,
        name: b.name.trim(),
        description: b.description || "",
        created_at: new Date().toISOString(),
        cases: b.cases.map((c) => ({
          id: c.id,
          name: c.name || c.id,
          category: c.category || "general",
          prompt: c.prompt,
          system_prompt: c.system_prompt || "",
          max_tokens: c.max_tokens || 256,
          expected_substrings: c.expected_substrings || [],
        })),
      };
      state.suites.unshift(suite);
      return sendJson(res, 201, suite);
    } catch {
      return sendJson(res, 400, { error: "bad json" });
    }
  }
  if (p.startsWith("/api/suites/")) {
    const id = decodeURIComponent(p.slice("/api/suites/".length));
    const idx = state.suites.findIndex((s) => s.id === id);
    if (idx < 0) return sendJson(res, 404, { error: "suite not found" });
    if (req.method === "GET") return sendJson(res, 200, state.suites[idx]);
    if (req.method === "DELETE") {
      state.suites.splice(idx, 1);
      res.writeHead(204);
      return res.end();
    }
  }
  if (p === "/api/runs" && req.method === "GET") {
    let list = [...state.runs];
    const sid = url.searchParams.get("suite_id");
    const st = url.searchParams.get("status");
    if (sid) list = list.filter((r) => r.suite_id === sid);
    if (st) list = list.filter((r) => r.status === st);
    return sendJson(res, 200, { runs: list });
  }
  if (p === "/api/runs" && req.method === "POST") {
    try {
      const b = await readBody(req);
      const suite = state.suites.find((s) => s.id === b.suite_id);
      if (!suite) return sendJson(res, 404, { error: "suite not found" });
      const run = {
        id: `run-${Date.now().toString(36)}`,
        suite_id: suite.id,
        suite_name: suite.name,
        label: b.label || "mock-run",
        base_url: b.base_url || "http://127.0.0.1:8091",
        model: b.model || "qwen4-local",
        temperature: b.temperature ?? 0.6,
        min_p: b.min_p ?? 0.01,
        concurrency: b.concurrency || 1,
        timeout_sec: b.timeout_sec || 30,
        status: "running",
        created_at: new Date().toISOString(),
        finished_at: "",
        summary: {
          total_cases: suite.cases.length, completed_cases: 0, passed_cases: 0, error_cases: 0,
          pass_rate: 0, ttft_p50_ms: 0, ttft_p95_ms: 0, decode_tps_p50: 0, decode_tps_p95: 0,
          decode_tps_mean: 0, total_wall_ms: 0, total_completion_tokens: 0,
        },
        results: [],
      };
      state.runs.unshift(run);
      // Simulate completion in 1.2s so UI polling can be tested interactively
      setTimeout(() => {
        if (run.status !== "running") return;
        run.results = suite.cases.map((c, i) => ({
          case_id: c.id, case_name: c.name, category: c.category, status: "ok", passed: true,
          ttft_ms: 310 + i * 25, total_ms: 4200 + i * 300, prompt_tokens: 180,
          completion_tokens: 420, decode_tps: 115.4 - i * 1.1,
          output_text: `Mock output for ${c.id} containing ${(c.expected_substrings || []).join(" ")}`,
          missing_substrings: [], error: "",
        }));
        run.status = "completed";
        run.finished_at = new Date().toISOString();
        run.summary = {
          total_cases: suite.cases.length, completed_cases: suite.cases.length,
          passed_cases: suite.cases.length, error_cases: 0, pass_rate: 1.0,
          ttft_p50_ms: 335, ttft_p95_ms: 410, decode_tps_p50: 114.2, decode_tps_p95: 115.4,
          decode_tps_mean: 113.8, total_wall_ms: 9100, total_completion_tokens: suite.cases.length * 420,
        };
      }, 1200);
      return sendJson(res, 202, run);
    } catch {
      return sendJson(res, 400, { error: "bad json" });
    }
  }
  if (p === "/api/compare" && req.method === "GET") {
    const baseId = url.searchParams.get("base");
    const candId = url.searchParams.get("cand");
    if (!baseId || !candId) return sendJson(res, 400, { error: "base and cand required" });
    const br = state.runs.find((r) => r.id === baseId);
    const cr = state.runs.find((r) => r.id === candId);
    if (!br || !cr) return sendJson(res, 404, { error: "run not found" });
    return sendJson(res, 200, compareRuns(br, cr));
  }
  if (p.startsWith("/api/runs/")) {
    const rest = p.slice("/api/runs/".length);
    if (rest.endsWith("/cancel") && req.method === "POST") {
      const id = decodeURIComponent(rest.slice(0, -"/cancel".length));
      const run = state.runs.find((r) => r.id === id);
      if (!run) return sendJson(res, 404, { error: "run not found" });
      if (run.status === "completed" || run.status === "canceled") return sendJson(res, 409, { error: "already finished" });
      run.status = "canceled";
      run.finished_at = new Date().toISOString();
      return sendJson(res, 200, run);
    }
    if (rest.endsWith("/export") && req.method === "GET") {
      const id = decodeURIComponent(rest.slice(0, -"/export".length));
      const run = state.runs.find((r) => r.id === id);
      if (!run) return sendJson(res, 404, { error: "run not found" });
      const fmt = url.searchParams.get("format") || "markdown";
      if (fmt === "json") return sendJson(res, 200, run);
      if (fmt !== "markdown") return sendJson(res, 400, { error: "invalid format" });
      const md = `# ${run.label} (${run.model})\n\n- Pass rate: ${(run.summary.pass_rate * 100).toFixed(1)}%\n- TTFT p50/p95: ${run.summary.ttft_p50_ms} / ${run.summary.ttft_p95_ms} ms\n- Decode p50/p95: ${run.summary.decode_tps_p50} / ${run.summary.decode_tps_p95} t/s\n`;
      res.writeHead(200, { "Content-Type": "text/markdown; charset=utf-8" });
      return res.end(md);
    }
    const id = decodeURIComponent(rest);
    const idx = state.runs.findIndex((r) => r.id === id);
    if (idx < 0) return sendJson(res, 404, { error: "run not found" });
    if (req.method === "GET") return sendJson(res, 200, state.runs[idx]);
    if (req.method === "DELETE") {
      if (state.runs[idx].status === "running" || state.runs[idx].status === "queued") {
        return sendJson(res, 409, { error: "cannot delete active run" });
      }
      state.runs.splice(idx, 1);
      res.writeHead(204);
      return res.end();
    }
  }

  // Static files from frontend/
  let rel = p === "/" ? "index.html" : p.replace(/^\/+/, "");
  const filePath = path.resolve(__dirname, rel);
  if (!filePath.startsWith(__dirname) || !fs.existsSync(filePath) || fs.statSync(filePath).isDirectory()) {
    res.writeHead(404);
    return res.end("Not found");
  }
  const ext = path.extname(filePath);
  res.writeHead(200, { "Content-Type": MIME[ext] || "application/octet-stream" });
  fs.createReadStream(filePath).pipe(res);
});

server.listen(PORT, "127.0.0.1", () => {
  console.log(`BenchDesk mock dev server listening on http://127.0.0.1:${PORT}`);
});
