#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 WickedYoda
"""Build a static download page from the catalogue.

    ./scripts/build_site.py                      # dist/index.html
    ./scripts/build_site.py --base-url https://gl-fw.example.com

The page is one self-contained HTML file with inline CSS and a little JS for
search and filtering — no framework, no build step, nothing to keep patched.
Links point at your own mirror (``--base-url`` + the upstream path); the
original fw.gl-inet.com link is kept as a fallback next to each file.
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os

PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="Checksum-verified mirror of GL.iNet firmware: {models} models, {versions} builds, {files} files.">
<meta name="robots" content="index, nofollow">
<style>
*,*::before,*::after{{box-sizing:border-box;margin:0;padding:0}}
:root{{--bg:#111418;--panel:#181d24;--line:#242b35;--fg:#e6e9ee;--dim:#8b95a5;--accent:#4da3ff;--ok:#37d67a;--warn:#f0b429}}
body{{background:var(--bg);color:var(--fg);font:16px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}}
.wrap{{max-width:1180px;margin:0 auto;padding:2rem 1.25rem 4rem}}
header{{border-bottom:1px solid var(--line);padding-bottom:1.25rem;margin-bottom:1.5rem}}
h1{{font-size:1.6rem;font-weight:600;letter-spacing:-.01em}}
.sub{{color:var(--dim);margin-top:.4rem;font-size:.95rem}}
.stats{{display:flex;gap:1.75rem;flex-wrap:wrap;margin-top:1rem;font-size:.9rem;color:var(--dim)}}
.stats b{{color:var(--fg);font-weight:600}}
.controls{{display:flex;gap:.75rem;flex-wrap:wrap;margin:1.25rem 0 1.75rem}}
input[type=search],select{{background:var(--panel);color:var(--fg);border:1px solid var(--line);border-radius:6px;padding:.6rem .8rem;font-size:.95rem;min-width:14rem}}
input[type=search]{{flex:1}}
.model{{background:var(--panel);border:1px solid var(--line);border-radius:10px;margin-bottom:.85rem;overflow:hidden}}
.model>summary{{cursor:pointer;padding:.85rem 1rem;display:flex;gap:.9rem;align-items:baseline;flex-wrap:wrap;list-style:none}}
.model>summary::-webkit-details-marker{{display:none}}
.model>summary:hover{{background:#1c222b}}
.code{{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;color:var(--accent);font-weight:600}}
.name{{font-weight:500}}
.tag{{font-size:.72rem;text-transform:uppercase;letter-spacing:.04em;color:var(--dim);border:1px solid var(--line);border-radius:999px;padding:.1rem .5rem}}
.body{{border-top:1px solid var(--line);padding:.25rem 1rem 1rem}}
table{{width:100%;border-collapse:collapse;font-size:.88rem}}
th,td{{text-align:left;padding:.45rem .5rem;border-bottom:1px solid var(--line);vertical-align:top}}
th{{color:var(--dim);font-weight:500;font-size:.78rem;text-transform:uppercase;letter-spacing:.04em}}
tr:last-child td{{border-bottom:none}}
.chan{{font-size:.72rem;padding:.1rem .45rem;border-radius:999px;border:1px solid var(--line);white-space:nowrap}}
.chan-stable{{color:var(--ok);border-color:#1f5c3a}}
.chan-testing{{color:var(--warn);border-color:#5c4a1f}}
.chan-beta{{color:#c48bff;border-color:#472f63}}
a{{color:var(--accent);text-decoration:none}}
a:hover{{text-decoration:underline}}
.mono{{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:.8rem;color:var(--dim)}}
.muted{{color:var(--dim)}}
footer{{margin-top:3rem;padding-top:1.25rem;border-top:1px solid var(--line);color:var(--dim);font-size:.82rem;line-height:1.7}}
.empty{{color:var(--dim);padding:2rem;text-align:center;display:none}}
@media(max-width:640px){{.hide-sm{{display:none}}}}
</style>
</head>
<body>
<div class="wrap">
<header>
  <h1>{title}</h1>
  <p class="sub">{subtitle}</p>
  <div class="stats">
    <span><b>{models}</b> models</span>
    <span><b>{versions}</b> builds</span>
    <span><b>{files}</b> files</span>
    <span><b>{size}</b> total</span>
    <span>catalogue updated <b>{updated}</b></span>
  </div>
</header>

<div class="controls">
  <input type="search" id="q" placeholder="Filter by model, version or file name…" autocomplete="off">
  <select id="chan">
    <option value="">All channels</option>
    {channels}
  </select>
  <select id="type">
    <option value="">All types</option>
    {types}
  </select>
</div>

<div id="list">
{models_html}
</div>
<p class="empty" id="empty">Nothing matches that filter.</p>

<footer>
  <p><strong>Every file is checksum-verified.</strong> The sha256 shown is the one published by
  GL.iNet's own catalogue and is re-checked after each download.</p>
  <p>Mirror generated from the public catalogue API. Firmware is the property of GL.iNet;
  this is a convenience mirror, not an official distribution channel.</p>
</footer>
</div>

<script>
const q = document.getElementById('q');
const chan = document.getElementById('chan');
const type = document.getElementById('type');
const cards = [...document.querySelectorAll('.model')];
const empty = document.getElementById('empty');

function apply() {{
  const needle = q.value.trim().toLowerCase();
  const c = chan.value, t = type.value;
  let shown = 0;
  for (const card of cards) {{
    const hay = card.dataset.search;
    const okText = !needle || hay.includes(needle);
    const okChan = !c || card.dataset.channels.split(' ').includes(c);
    const okType = !t || card.dataset.type === t;
    const show = okText && okChan && okType;
    card.style.display = show ? '' : 'none';
    if (show) {{
      shown++;
      // Opening a filtered card shows the matching rows only.
      if (needle) card.open = true;
    }}
  }}
  empty.style.display = shown ? 'none' : 'block';
}}
q.addEventListener('input', apply);
chan.addEventListener('change', apply);
type.addEventListener('change', apply);
</script>
</body>
</html>
"""


def human(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1000 or unit == "TB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1000
    return f"{n:.1f} TB"


def model_html(model: dict, base_url: str) -> str:
    rows = []
    channels = sorted({v["channel"] for v in model["versions"]})
    search_bits = [model["code"], model["name"]]

    for v in model["versions"]:
        for f in v["files"]:
            path = f["url"].split("://", 1)[-1].split("/", 1)[-1]
            mine = f"{base_url.rstrip('/')}/{path}" if base_url else f["url"]
            size = human(f["size"]) if f.get("size") else "—"
            sha = f.get("sha256") or "—"
            rows.append(
                "<tr>"
                f'<td><a href="{html.escape(mine)}">{html.escape(f["name"])}</a></td>'
                f'<td class="hide-sm">{html.escape(v["version"])}</td>'
                f'<td><span class="chan chan-{html.escape(v["channel"])}">{html.escape(v["channel"])}</span></td>'
                f'<td class="hide-sm muted">{html.escape((v.get("released") or "")[:10])}</td>'
                f'<td class="hide-sm">{size}</td>'
                f'<td class="mono" title="{html.escape(sha)}">{html.escape(sha[:16])}…</td>'
                f'<td class="hide-sm"><a href="{html.escape(f["url"])}" title="original">src</a></td>'
                "</tr>"
            )
            search_bits += [v["version"], f["name"], v["channel"]]

    latest = model["versions"][0]
    return (
        f'<details class="model" data-type="{html.escape(model["type"])}" '
        f'data-channels="{" ".join(channels)}" '
        f'data-search="{html.escape(" ".join(search_bits).lower())}">'
        "<summary>"
        f'<span class="code">{html.escape(model["code"])}</span>'
        f'<span class="name">{html.escape(model["name"])}</span>'
        f'<span class="tag">{html.escape(model["type"])}</span>'
        f'<span class="muted">newest {html.escape(str(latest.get("version")))} · '
        f'{len(model["versions"])} builds</span>'
        "</summary>"
        '<div class="body"><table>'
        "<thead><tr><th>File</th><th class=\"hide-sm\">Version</th><th>Channel</th>"
        "<th class=\"hide-sm\">Released</th><th class=\"hide-sm\">Size</th>"
        "<th>sha256</th><th class=\"hide-sm\">Upstream</th></tr></thead>"
        "<tbody>" + "\n".join(rows) + "</tbody></table></div></details>"
    )


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--catalog", default="catalog/index.json")
    ap.add_argument("--out", default="dist")
    ap.add_argument("--base-url", default=os.environ.get("MIRROR_BASE_URL", ""))
    ap.add_argument("--title", default="GL.iNet Firmware Mirror")
    ap.add_argument("--subtitle", default="Checksum-verified mirror of GL.iNet firmware for routers, KVM and IoT devices")
    args = ap.parse_args()

    with open(args.catalog, encoding="utf-8") as fh:
        catalog = json.load(fh)

    stats = catalog["stats"]
    channels = sorted({v["channel"] for m in catalog["models"] for v in m["versions"]})
    types = sorted({m["type"] for m in catalog["models"]})

    page = PAGE.format(
        title=html.escape(args.title),
        subtitle=html.escape(args.subtitle),
        models=stats["models"],
        versions=stats["versions"],
        files=stats["files"],
        size=human(stats.get("bytes") or 0),
        updated=html.escape(catalog.get("generated_at", "")[:10]),
        channels="\n".join(f'<option value="{html.escape(c)}">{html.escape(c)}</option>' for c in channels),
        types="\n".join(f'<option value="{html.escape(t)}">{html.escape(t)}</option>' for t in types),
        models_html="\n".join(model_html(m, args.base_url) for m in catalog["models"]),
    )

    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "index.html"), "w", encoding="utf-8") as fh:
        fh.write(page)
    with open(os.path.join(args.out, "catalog.json"), "w", encoding="utf-8") as fh:
        json.dump(catalog, fh, ensure_ascii=False, separators=(",", ":"))
        fh.write("\n")
    with open(os.path.join(args.out, "robots.txt"), "w", encoding="utf-8") as fh:
        fh.write("User-agent: *\nAllow: /\nDisallow: /firmware/\n")

    print(f"wrote {args.out}/index.html ({len(page) / 1024:.0f} KB), catalog.json, robots.txt")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
