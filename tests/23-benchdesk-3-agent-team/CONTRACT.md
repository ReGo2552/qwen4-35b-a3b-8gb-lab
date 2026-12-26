# BenchDesk API & Integration Contract (v1.0)

This contract is the **single source of truth** shared by three independent teams working in parallel:
- **Backend (`backend/`):** Go 1.24+ stdlib-only HTTP server implementing this API and serving static frontend files.
- **Frontend (`frontend/`):** Vanilla HTML/CSS/JS SPA consuming this API (with mock fixtures during parallel development).
- **QA (`qa/`):** Independent black-box Go test suite testing any server implementing this contract (plus a Mock OpenAI SSE server).

Do NOT modify `CONTRACT.md`. All three teams must adhere strictly to every path, field name, status code, and formula below.

---

## 1. Binary & Server Startup (`backend/`)

- Build command (inside `backend/`): `go build -o benchdesk ./cmd/benchdesk` (stdlib only, `GOPROXY=off`, zero third-party Go modules).
- CLI flags:
  - `--addr` (string, default `127.0.0.1:8095`): TCP listen address.
  - `--data-dir` (string, default `./data`): directory for persistent JSON storage (`suites/` and `runs/`). Must be created automatically if missing. Writes must be atomic (write temp file in same dir, then `os.Rename`) so a server restart preserves all suites and completed runs without corruption.
  - `--static` (string, default `""`): if non-empty, serve static files from this directory for non-API routes (`/` serves `index.html`). Routes under `/api/` and `/health` always hit API handlers and NEVER fall back to `index.html`.
- All JSON error responses use the exact shape: `{"error": "<human-readable message>"}` with `Content-Type: application/json`.

---

## 2. Health Endpoint

### `GET /health`
- Response `200 OK`:
```json
{
  "status": "ok",
  "version": "1.0.0"
}
```

---

## 3. Prompt Suites API

### Data Schema: `Suite`
```json
{
  "id": "suite-abc123",
  "name": "Qwen4 Daily Smoke",
  "description": "Code, RU prose, and reasoning checks",
  "created_at": "2026-12-26T15:00:00Z",
  "cases": [
    {
      "id": "go_add",
      "name": "Go Add Function",
      "category": "code",
      "prompt": "Write a Go function Add(a, b int) int.",
      "system_prompt": "Answer concisely.",
      "max_tokens": 256,
      "expected_substrings": ["func Add", "return"]
    }
  ]
}
```

### `POST /api/suites`
- Creates a new suite. Server assigns unique URL-safe `id` and RFC3339 UTC `created_at`.
- Validation (return `400 Bad Request` on violation):
  - `name` must be non-empty after trimming whitespace.
  - `cases` must have at least 1 item.
  - Each case must have non-empty `id` (unique within the suite) and non-empty `prompt`.
  - If `case.name` is empty, default to `case.id`. If `case.category` is empty, default to `"general"`.
  - If `case.max_tokens` is omitted or `0`, default to `256`. If `< 0` or `> 32768`, return `400`.
  - `expected_substrings` defaults to `[]` if omitted/null.
- Response `201 Created`: full `Suite` JSON object.

### `GET /api/suites`
- Response `200 OK`:
```json
{
  "suites": [ /* Suite objects sorted by created_at descending */ ]
}
```

### `GET /api/suites/{id}`
- Response `200 OK`: `Suite` JSON object.
- Response `404 Not Found`: `{"error": "suite not found"}`.

### `DELETE /api/suites/{id}`
- Response `204 No Content` (empty body) on success.
- Response `404 Not Found` if suite does not exist.

---

## 4. Benchmark Runs API

### Data Schema: `CaseResult`
```json
{
  "case_id": "go_add",
  "case_name": "Go Add Function",
  "category": "code",
  "status": "ok",
  "passed": true,
  "ttft_ms": 142.5,
  "total_ms": 980.2,
  "prompt_tokens": 48,
  "completion_tokens": 92,
  "decode_tps": 109.82,
  "output_text": "func Add(a, b int) int { return a + b }",
  "missing_substrings": [],
  "error": ""
}
```
- `status`: `"ok"` | `"error"` | `"canceled"`.

### Data Schema: `RunSummary`
```json
{
  "total_cases": 4,
  "completed_cases": 4,
  "passed_cases": 3,
  "error_cases": 1,
  "pass_rate": 0.75,
  "ttft_p50_ms": 140.0,
  "ttft_p95_ms": 210.5,
  "decode_tps_p50": 112.4,
  "decode_tps_p95": 118.9,
  "decode_tps_mean": 111.8,
  "total_wall_ms": 3420.0,
  "total_completion_tokens": 412
}
```
- **Exact percentile definition** (computed ONLY over results with `status == "ok"`):
  - Sort the `n` metric values ascending (`v[0] <= ... <= v[n-1]`).
  - If `n == 0`, return `0`.
  - If `n == 1`, return `v[0]`.
  - For quantile `q` (`0.50` for p50, `0.95` for p95): `pos = q * float64(n - 1)`, `lo = int(math.Floor(pos))`, `hi = int(math.Ceil(pos))`, `result = v[lo] + (pos - float64(lo)) * (v[hi] - v[lo])`.
- `pass_rate`: `float64(passed_cases) / float64(total_cases)` (or `0` if `total_cases == 0`).

### Data Schema: `Run`
```json
{
  "id": "run-xyz789",
  "suite_id": "suite-abc123",
  "suite_name": "Qwen4 Daily Smoke",
  "label": "base_t06",
  "base_url": "http://127.0.0.1:8091",
  "model": "qwen4-local",
  "temperature": 0.6,
  "min_p": 0.01,
  "concurrency": 1,
  "timeout_sec": 30,
  "status": "completed",
  "created_at": "2026-12-26T15:01:00Z",
  "finished_at": "2026-12-26T15:01:04Z",
  "summary": { /* RunSummary */ },
  "results": [ /* CaseResult in suite case order */ ]
}
```
- `status`: `"queued"` | `"running"` | `"completed"` | `"canceled"`.
- Note: `api_key` supplied on creation must NEVER be echoed back in `GET` responses or persisted to disk in plaintext.

### `POST /api/runs`
- Request JSON:
```json
{
  "suite_id": "suite-abc123",
  "label": "base_t06",
  "base_url": "http://127.0.0.1:8091",
  "model": "qwen4-local",
  "api_key": "",
  "temperature": 0.6,
  "min_p": 0.01,
  "concurrency": 1,
  "timeout_sec": 30
}
```
- Validation:
  - Missing/unknown `suite_id` -> `404 Not Found`.
  - Empty `label` or `model` -> `400 Bad Request`.
  - `base_url` must start with `http://` or `https://` -> else `400 Bad Request`.
  - `concurrency`: default `1` if omitted/0; must be `1..8` -> else `400`.
  - `timeout_sec`: default `30` if omitted/0; must be `1..600` -> else `400`.
  - `temperature`: if omitted, default `0.6`; must be `0.0..2.0` -> else `400`.
  - `min_p`: if omitted, default `0.0`; must be `0.0..1.0` -> else `400`.
- Execution semantics:
  - Returns `202 Accepted` immediately with the created `Run` JSON (`status` `"queued"` or `"running"`).
  - Snapshots the suite's cases at creation time (deleting the suite later does not break an active or finished run).
  - Runs cases concurrently using a bounded worker pool of exact size `concurrency` (at most `concurrency` simultaneous in-flight LLM requests per run!).
  - Target URL normalization: strip trailing `/`; if it ends with `/v1`, POST to `{base_url}/chat/completions`, otherwise POST to `{base_url}/v1/chat/completions`.
  - Outbound OpenAI request body:
    ```json
    {
      "model": "<run.model>",
      "messages": [
        {"role": "system", "content": "<case.system_prompt (omit system message if empty)>"},
        {"role": "user", "content": "<case.prompt>"}
      ],
      "temperature": 0.6,
      "min_p": 0.01,
      "max_tokens": 256,
      "stream": true,
      "stream_options": {"include_usage": true}
    }
    ```
    (Include `Authorization: Bearer <api_key>` header only if `api_key` is non-empty; omit `min_p` if `0` or include it — both are fine for OpenAI-compatible servers.)
  - **Streaming SSE parsing:**
    - Read `text/event-stream` lines starting with `data: `. Stop on `data: [DONE]`.
    - Ignore blank lines, SSE comments (`:...`), and keepalive frames.
    - If a `data:` line contains invalid/corrupted JSON -> fail that case gracefully with `status: "error"` and descriptive `error` message (NEVER panic!).
    - Concatenate `choices[0].delta.content` into `output_text`.
    - Record `ttft_ms` on the FIRST chunk where `delta.content` OR `delta.reasoning_content` is non-empty (in ms since request start).
    - If the upstream responds with `Content-Type: application/json` (non-streaming fallback), parse `choices[0].message.content`, set `ttft_ms = total_ms`, and read `usage`.
    - `completion_tokens`: use `usage.completion_tokens` if `> 0`; otherwise count the number of non-empty content/reasoning delta chunks received.
    - `decode_tps`: let `gen_ms = total_ms - ttft_ms`; if `completion_tokens == 0` -> `0`; else if `gen_ms > 1.0` -> `float64(completion_tokens) / (gen_ms / 1000.0)`; else if `total_ms > 0` -> `float64(completion_tokens) / (total_ms / 1000.0)`.
    - Substring grading: for each `sub` in `case.expected_substrings`, if `!strings.Contains(output_text, sub)` append to `missing_substrings`. `passed = (status == "ok" && len(missing_substrings) == 0)`.
    - Non-200 HTTP response, network error, or per-case `timeout_sec` timeout -> `status: "error"`, `passed: false`, `error: "..."`.
    - Never leak goroutines or HTTP response bodies.
    - Persist run JSON to `--data-dir` upon completion/cancellation.

### `GET /api/runs`
- Optional query filters: `?suite_id=<id>` and `?status=<status>`.
- Response `200 OK`:
```json
{
  "runs": [ /* Run objects sorted by created_at descending */ ]
}
```

### `GET /api/runs/{id}`
- Response `200 OK`: full `Run` JSON object.
- Response `404 Not Found`: `{"error": "run not found"}`.

### `POST /api/runs/{id}/cancel`
- Cancels an active (`"queued"` or `"running"`) run via its `context.Context`.
- Immediately aborts in-flight HTTP requests, marks unfinished cases `"canceled"`, sets run `status = "canceled"`, persists to disk.
- Response `200 OK`: updated `Run` JSON object.
- If run does not exist -> `404 Not Found`.
- If run is already `"completed"` or `"canceled"` -> `409 Conflict` with `{"error": "run already finished"}`.

### `DELETE /api/runs/{id}`
- Deletes a finished (`"completed"` or `"canceled"`) run from memory and disk.
- Response `204 No Content`.
- If run does not exist -> `404 Not Found`.
- If run is currently `"queued"` or `"running"` -> `409 Conflict` with `{"error": "cannot delete active run"}`.

---

## 5. A/B Compare & Export API

### `GET /api/compare?base={base_id}&cand={cand_id}`
- Validation:
  - Missing `base` or `cand` query param -> `400 Bad Request`.
  - Unknown `base` or `cand` run ID -> `404 Not Found`.
- Response `200 OK`:
```json
{
  "base_run": {
    "id": "run-a",
    "label": "base_t10",
    "model": "qwen4-local",
    "temperature": 1.0,
    "min_p": 0.0,
    "status": "completed",
    "summary": { /* RunSummary */ }
  },
  "cand_run": {
    "id": "run-b",
    "label": "base_t06",
    "model": "qwen4-local",
    "temperature": 0.6,
    "min_p": 0.01,
    "status": "completed",
    "summary": { /* RunSummary */ }
  },
  "deltas": {
    "pass_rate_delta": 0.25,
    "ttft_p50_delta_ms": -35.0,
    "ttft_p50_pct": -17.5,
    "decode_tps_p50_delta": 8.4,
    "decode_tps_p50_pct": 7.6
  },
  "cases": [
    {
      "case_id": "go_add",
      "case_name": "Go Add Function",
      "category": "code",
      "base_status": "ok",
      "cand_status": "ok",
      "base_passed": true,
      "cand_passed": true,
      "regression": false,
      "improvement": false,
      "base_ttft_ms": 180.0,
      "cand_ttft_ms": 145.0,
      "base_tps": 109.0,
      "cand_tps": 117.4
    }
  ]
}
```
- Delta math:
  - `pass_rate_delta = cand.pass_rate - base.pass_rate`
  - `ttft_p50_delta_ms = cand.ttft_p50_ms - base.ttft_p50_ms` (negative = faster/better!)
  - `ttft_p50_pct = ((cand - base) / base) * 100.0` (or `0` if `base == 0`)
  - `decode_tps_p50_delta = cand.decode_tps_p50 - base.decode_tps_p50` (positive = faster/better!)
  - `decode_tps_p50_pct = ((cand - base) / base) * 100.0` (or `0` if `base == 0`)
- `cases`: union of all `case_id`s from `base` (in order) plus any extra `case_id`s present only in `cand`.
  - `regression = base_passed && !cand_passed`
  - `improvement = !base_passed && cand_passed`

### `GET /api/runs/{id}/export?format=markdown|json`
- Default `format` if omitted: `"markdown"`.
- Invalid `format` -> `400 Bad Request`.
- Unknown `id` -> `404 Not Found`.
- `format=json` -> `200 OK`, `Content-Type: application/json`, full `Run` JSON.
- `format=markdown` -> `200 OK`, `Content-Type: text/markdown; charset=utf-8`, containing run label, model, temperature/min_p, summary stats (`pass_rate`, `ttft_p50_ms`, `ttft_p95_ms`, `decode_tps_p50`, `decode_tps_p95`), and a Markdown table of all cases (`case_id`, `status`, `passed`, `ttft_ms`, `decode_tps`).
