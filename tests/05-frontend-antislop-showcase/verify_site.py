#!/usr/bin/env python3
"""Аудит site/ по правилам antislop и сверка данных с sources/repo/data/*.json.

Проверки:
1. Ноль длинных тире (U+2014) во всех файлах site/.
2. Ноль эмодзи во всех файлах site/.
3. Ноль внешних загружаемых ресурсов (<link href="http", <script src="http, url(http)).
4. Ноль outline: none / outline: 0.
5. Структура: <html lang="ru">, по одному h1/main/header/nav/footer, prefers-reduced-motion.
6. Числовые массивы site/js/data.js против sources/repo/data/*.json (допуск 0.05).
"""

import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.join(ROOT, "site")
DATA_DIR = os.path.join(ROOT, "sources", "repo", "data")
TOL = 0.05

EMOJI_RE = re.compile(
    "[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F\u2190-\u21FF\u2460-\u24FF]"
)

failures = []
passes = []


def check(name, ok, detail=""):
    (passes if ok else failures).append(name + ((" :: " + detail) if detail and not ok else ""))


SKIP_DIRS = {".git", "node_modules"}


def site_files():
    for dirpath, dirnames, names in os.walk(SITE):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for n in names:
            yield os.path.join(dirpath, n)


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


# 1-4: скан всех файлов site/
em_dash_hits, emoji_hits, external_hits, outline_hits = [], [], [], []
for path in site_files():
    rel = os.path.relpath(path, ROOT).replace(os.sep, "/")
    text = read(path)
    for i, line in enumerate(text.splitlines(), 1):
        if "\u2014" in line:
            em_dash_hits.append(f"{rel}:{i}")
        if EMOJI_RE.search(line):
            emoji_hits.append(f"{rel}:{i}")
        if re.search(r"<link[^>]*href=[\"']https?://", line) or re.search(r"<script[^>]*src=[\"']https?://", line) or re.search(r"url\(\s*[\"']?https?://", line):
            external_hits.append(f"{rel}:{i}")
        if re.search(r"outline:\s*(none|0)\b", line):
            outline_hits.append(f"{rel}:{i}")

check("0 длинных тире U+2014", not em_dash_hits, ", ".join(em_dash_hits))
check("0 эмодзи", not emoji_hits, ", ".join(emoji_hits))
check("0 внешних ресурсов", not external_hits, ", ".join(external_hits))
check("0 outline:none/0", not outline_hits, ", ".join(outline_hits))

# 5: структура index.html
html = read(os.path.join(SITE, "index.html"))
check("<html lang=\"ru\">", '<html lang="ru"' in html)
check("ровно один <h1", len(re.findall(r"<h1[\s>]", html)) == 1)
for tag in ("main", "header", "nav", "footer"):
    count = len(re.findall(r"<%s[\s>]" % tag, html))
    check(f"ровно один <{tag}>", count == 1, f"найдено {count}")
css_all = "".join(read(p) for p in site_files() if p.endswith(".css"))
check("prefers-reduced-motion", "prefers-reduced-motion" in css_all)

# 6: сверка чисел с JSON
js = read(os.path.join(SITE, "js", "data.js"))


def parse_js_blocks(text, prefix):
    """Достаёт плоские блоки 'ИМЯ: { key: number, ... }' из data.js."""
    blocks = {}
    for m in re.finditer(prefix + r"(\w+):\s*\{([^}]*)\}", text, re.MULTILINE):
        fields = {k: float(v) for k, v in re.findall(r"(\w+):\s*([\d.]+)", m.group(2))}
        blocks[m.group(1)] = fields
    return blocks


FIELD_MAP = {
    "vramSlots": "vram_expert_slots",
    "vramGib": "vram_expert_gib",
    "freeRamGb": "free_ram_gb",
    "shortDecode": "short_decode_tps",
    "shortHit": "short_cache_hit_pct",
    "longPrompt": "long_prompt_tokens",
    "longPrefill": "long_prefill_tps",
    "longDecode": "long_decode_tps",
    "longWall": "long_wall_sec",
}

agent_js = parse_js_blocks(js, r"^\s*(?=[AF])")
fast_js = parse_js_blocks(js, r"^\s*(?=[AF])")
go_js = parse_js_blocks(js, r"^\s*(?=low_|high_)")

for json_name, js_blocks, prefixes in (
    ("bench-agent-a1-a5.json", agent_js, ("A",)),
    ("bench-fast-f1-f5.json", fast_js, ("F",)),
):
    src = json.loads(read(os.path.join(DATA_DIR, json_name)))
    for entry in src["results"]:
        name = entry["name"].split("_")[0]
        if not name.startswith(prefixes):
            continue
        block = js_blocks.get(name)
        if block is None:
            check(f"{json_name}: профиль {name} в data.js", False, "блок не найден")
            continue
        for js_key, json_key in FIELD_MAP.items():
            a, b = block.get(js_key), entry.get(json_key)
            if a is None or b is None:
                check(f"{json_name}: {name}.{js_key}", False, "поле отсутствует")
            else:
                check(f"{json_name}: {name}.{js_key}", abs(a - b) <= TOL, f"{a} против {b}")

go_src = json.loads(read(os.path.join(DATA_DIR, "bench-go-effort.json")))
GO_MAP = {"wall": "wall_sec", "tps": "decode_tps", "tokens": "completion_tokens", "reasoning": "reasoning_chars"}
for entry in go_src["results"]:
    key = entry["mode"].replace("_b2048", "").replace("_b4096", "") + "_" + entry["case"].split("_")[0]
    block = go_js.get(key)
    if block is None:
        check(f"bench-go-effort.json: {key} в data.js", False, "блок не найден")
        continue
    for js_key, json_key in GO_MAP.items():
        a, b = block.get(js_key), entry.get(json_key)
        check(f"bench-go-effort.json: {key}.{js_key}", a is not None and abs(a - b) <= TOL, f"{a} против {b}")

# Отчёт
print("=" * 60)
print(f"PROXY-АУДИТ site/: {len(passes)} PASS, {len(failures)} FAIL")
print("=" * 60)
for f in failures:
    print("FAIL:", f)
if not failures:
    print("Все проверки пройдены.")
sys.exit(1 if failures else 0)
