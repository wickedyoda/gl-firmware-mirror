#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 WickedYoda
"""Crawl the public GL.iNet firmware catalogue into a JSON index.

The download site (dl.gl-inet.com) is a single-page app over a public API at
firmware-api.gl-inet.com. This script enumerates every product and every
firmware build it publishes, together with the sha256 of each file, and writes
a stable, diff-friendly catalogue.

    ./scripts/crawl.py                     # everything
    ./scripts/crawl.py --types ROUTER, KVM # a subset
    ./scripts/crawl.py --max-models 3      # smoke test

No third-party dependencies.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

API = os.environ.get("GLFW_API", "https://firmware-api.gl-inet.com")
UA = "gl-firmware-mirror/1.0 (+https://github.com/wickedyoda/gl-firmware-mirror)"

# The site maps its three UI channels onto these API `type` values.
CHANNEL_TYPE = {"stable": "release", "beta": "beta", "testing": "rc|testing"}

# Stage -> channel, so the catalogue speaks the same language as the website.
# GL.iNet publishes more than stable/beta: CLEAN is factory firmware, TOR is the
# Tor build, LEGACY is the 3.x line, SNAPSHOT is an untagged build.
STAGE_CHANNEL = {
    "RELEASE": "stable",
    "BETA": "beta",
    "TESTING": "testing",
    "RC": "testing",
    "CLEAN": "clean",
    "LEGACY": "legacy",
    "TOR": "tor",
    "SNAPSHOT": "snapshot",
}


def check_url(url: str) -> str:
    """Refuse anything that is not https on the catalogue host.

    The API response decides where the mirror later writes and what it downloads,
    so it is treated as untrusted input. This guard is what makes the urlopen
    below safe: without it a `file:` or plain-http URL in the payload would be
    followed.
    """
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https":
        raise ValueError(f"refusing non-https URL: {url}")
    allowed = urllib.parse.urlparse(API).hostname
    if parsed.hostname != allowed:
        raise ValueError(f"refusing host {parsed.hostname!r}; expected {allowed!r}")
    return url


def api_get(path: str, params: dict | None = None, timeout: int = 30) -> dict:
    url = API + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    check_url(url)
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": UA})
    # check_url() above pins the scheme to https and the host to the API host.
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # nosec B310
        return json.loads(resp.read().decode("utf-8"))


def products(model_type: str) -> list[dict]:
    try:
        data = api_get("/cloud-api/products", {"modelType": model_type})
    except urllib.error.HTTPError as exc:
        print(f"  ! products {model_type}: HTTP {exc.code}", file=sys.stderr)
        return []
    return data.get("info") or []


def normalise(entries: list[dict], model_code: str, product_type: str) -> list[dict]:
    """Reduce the API shape to the fields a mirror actually needs.

    The cellular feed returns the same entries as model/info for non-cellular
    models, so entries are deduplicated on (version, stage, files) before they
    reach the catalogue.
    """
    out = []
    seen: set[tuple] = set()
    for entry in entries:
        files = []
        for dl in entry.get("download") or []:
            if not dl.get("link"):
                continue
            files.append(
                {
                    "name": dl.get("name") or os.path.basename(dl["link"]),
                    "url": dl["link"],
                    "sha256": (dl.get("sha256") or "").lower() or None,
                    "size": dl.get("size"),
                    "compiled": dl.get("compileTime"),
                }
            )
        if not files:
            continue
        files.sort(key=lambda f: (f["name"], f["url"]))
        stage = (entry.get("stage") or "").upper()
        key = (entry.get("version"), stage, entry.get("partner"), tuple(f["url"] for f in files))
        if key in seen:
            continue
        seen.add(key)
        out.append(
            {
                "model": model_code,
                "type": product_type,
                "version": entry.get("version"),
                "stage": stage or None,
                "channel": STAGE_CHANNEL.get(stage, (stage or "unknown").lower()),
                "released": entry.get("release_time"),
                "notes_html": entry.get("release_note") or "",
                "partner": entry.get("partner"),
                "files": files,
            }
        )
    # Newest first, then by version string — deterministic so diffs stay small.
    out.sort(key=lambda e: (e.get("released") or "", e.get("version") or ""), reverse=True)
    return out


def fetch_model(code: str, product_type: str) -> tuple[str, list[dict]]:
    """ROUTER/IOT use model/info; KVM has its own endpoint; cellular is extra."""
    collected: list[dict] = []

    if product_type == "KVM":
        for channel in ("stable", "beta", "testing"):
            try:
                data = api_get(
                    "/cloud-api/kvm",
                    {"model": code.upper(), "type": CHANNEL_TYPE[channel]},
                )
                collected += data.get("info") or []
            except urllib.error.HTTPError as exc:
                if exc.code != 404:
                    print(f"  ! kvm {code} {channel}: HTTP {exc.code}", file=sys.stderr)
            except Exception as exc:  # noqa: BLE001 - one model must not kill the crawl
                print(f"  ! kvm {code} {channel}: {exc}", file=sys.stderr)
    else:
        try:
            data = api_get("/cloud-api/model/info", {"model": code})
            collected += data.get("info") or []
        except urllib.error.HTTPError as exc:
            if exc.code != 404:
                print(f"  ! model {code}: HTTP {exc.code}", file=sys.stderr)
        except Exception as exc:  # noqa: BLE001
            print(f"  ! model {code}: {exc}", file=sys.stderr)

    # Cellular modems publish a separate feed; ignore when absent.
    try:
        data = api_get("/cloud-api/cellular", {"model": code.upper()})
        for entry in data.get("info") or []:
            entry.setdefault("stage", entry.get("stage") or "RELEASE")
            collected.append(entry)
    except Exception:  # noqa: BLE001 - optional feed
        pass

    return code, normalise(collected, code, product_type)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default="catalog", help="catalogue directory (default: catalog)")
    ap.add_argument("--types", default="ROUTER,IOT,KVM", help="comma-separated product types")
    ap.add_argument("--max-models", type=int, default=0, help="limit models per type (smoke test)")
    ap.add_argument("--jobs", type=int, default=8, help="parallel model fetches")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    types = [t.strip().upper() for t in args.types.split(",") if t.strip()]
    os.makedirs(os.path.join(args.out, "models"), exist_ok=True)

    catalogue: dict[str, dict] = {}
    stats = {"models": 0, "versions": 0, "files": 0, "bytes": 0, "unhashed": 0}

    for product_type in types:
        plist = products(product_type)
        if args.max_models:
            plist = plist[: args.max_models]
        if not args.quiet:
            print(f"{product_type}: {len(plist)} model(s)")

        with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as pool:
            futures = {pool.submit(fetch_model, p["code"], product_type): p for p in plist}
            for fut in concurrent.futures.as_completed(futures):
                product = futures[fut]
                code, versions = fut.result()
                if not versions:
                    if not args.quiet:
                        print(f"  - {code}: no downloadable firmware")
                    continue
                catalogue[code] = {
                    "code": code,
                    "name": product.get("name") or code,
                    "type": product_type,
                    "versions": versions,
                }
                stats["models"] += 1
                stats["versions"] += len(versions)
                stats["files"] += sum(len(v["files"]) for v in versions)
                stats["bytes"] += sum(
                    f["size"] or 0 for v in versions for f in v["files"]
                )
                stats["unhashed"] += sum(
                    1 for v in versions for f in v["files"] if not f["sha256"]
                )
                if not args.quiet:
                    newest = versions[0]["version"]
                    print(f"  + {code}: {len(versions)} version(s), newest {newest}")

    models = [catalogue[k] for k in sorted(catalogue)]
    index = {
        "source": API,
        "download_host": "https://fw.gl-inet.com",
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "stats": stats,
        "models": models,
    }

    index_path = os.path.join(args.out, "index.json")
    with open(index_path, "w", encoding="utf-8") as fh:
        json.dump(index, fh, indent=2, sort_keys=False, ensure_ascii=False)
        fh.write("\n")

    for model in models:
        with open(os.path.join(args.out, "models", model["code"] + ".json"), "w", encoding="utf-8") as fh:
            json.dump(model, fh, indent=2, ensure_ascii=False)
            fh.write("\n")

    if not args.quiet:
        print(
            f"\nwrote {index_path}: {stats['models']} models, {stats['versions']} versions, "
            f"{stats['files']} files, {stats['bytes'] / 1e9:.1f} GB, "
            f"{stats['unhashed']} without sha256"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
