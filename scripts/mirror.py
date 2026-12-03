#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 WickedYoda
"""Mirror firmware files listed in the catalogue, verifying every sha256.

    ./scripts/mirror.py --list                 # what would be downloaded
    ./scripts/mirror.py --model be14000        # one model, all versions
    ./scripts/mirror.py --channel stable       # only stable builds
    ./scripts/mirror.py --dest /srv/gl-fw      # somewhere with room
    ./scripts/mirror.py --verify-only          # re-hash what is on disk

Files keep their upstream path under the destination, so the mirror layout
matches fw.gl-inet.com and the catalog URLs can be rewritten to your own host
without a mapping table.

Downloads resume (HTTP Range) and a partial file is never mistaken for a good
one: it is written to <name>.part and only renamed after the sha256 matches.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

UA = "gl-firmware-mirror/1.0 (+https://github.com/wickedyoda/gl-firmware-mirror)"
FILES_HOST = os.environ.get("GLFW_FILES_HOST", "fw.gl-inet.com")
CHUNK = 1 << 20  # 1 MiB


def walk(catalog: dict, model: str | None, channel: str | None, ptype: str | None):
    for entry in catalog["models"]:
        if model and entry["code"].lower() != model.lower():
            continue
        if ptype and entry["type"] != ptype.upper():
            continue
        for version in entry["versions"]:
            if channel and version["channel"] != channel:
                continue
            for f in version["files"]:
                yield entry, version, f


def key_for(url: str) -> str:
    return urllib.parse.urlparse(url).path.lstrip("/")


def sha256_file(path: str, block: int = CHUNK) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(block), b""):
            h.update(chunk)
    return h.hexdigest()


def already_good(path: str, want: str | None) -> bool:
    if not os.path.exists(path):
        return False
    if not want:
        return True  # nothing to compare against
    return sha256_file(path) == want.lower()


def check_url(url: str) -> str:
    """Refuse anything that is not https on the expected download host.

    The URL comes from the catalogue, and the catalogue is input: treat it as
    untrusted. Pinning the host as well as the scheme means a tampered or rewritten
    catalogue cannot point the downloader at somewhere else. This guard is what makes
    the urlopen below safe.
    """
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https":
        raise ValueError(f"refusing non-https URL: {url}")
    if parsed.hostname != FILES_HOST:
        raise ValueError(f"refusing host {parsed.hostname!r}; expected {FILES_HOST!r}")
    return url


def download(url: str, dest: str, want: str | None, retries: int = 3) -> tuple[str, int]:
    """Download one file. Returns (status, bytes_written)."""
    check_url(url)
    os.makedirs(os.path.dirname(dest) or ".", exist_ok=True)
    part = dest + ".part"
    have = os.path.getsize(part) if os.path.exists(part) else 0

    for attempt in range(1, retries + 1):
        headers = {"User-Agent": UA}
        if have:
            headers["Range"] = f"bytes={have}-"
        req = urllib.request.Request(url, headers=headers)
        try:
            # check_url() at the top of download() pins the scheme to https.
            with urllib.request.urlopen(req, timeout=60) as resp:  # nosec B310
                mode = "ab" if (have and resp.status == 206) else "wb"
                if mode == "wb":
                    have = 0
                with open(part, mode) as out:
                    while True:
                        chunk = resp.read(CHUNK)
                        if not chunk:
                            break
                        out.write(chunk)
                        have += len(chunk)
            written = have
            if want:
                got = sha256_file(part)
                if got != want.lower():
                    os.remove(part)
                    raise ValueError(f"sha256 mismatch: got {got}, want {want}")
            os.replace(part, dest)
            return "ok", written
        except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
            if attempt == retries:
                return f"fail: {exc}", 0
            time.sleep(2 * attempt)
            have = os.path.getsize(part) if os.path.exists(part) else 0
    return "fail", 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--catalog", default="catalog/index.json")
    ap.add_argument("--dest", default="files", help="destination root (default: files)")
    ap.add_argument("--model", help="only this model code")
    ap.add_argument("--channel", help="stable|beta|testing|clean|legacy|tor|snapshot")
    ap.add_argument("--type", help="ROUTER|KVM|IOT")
    ap.add_argument("--jobs", type=int, default=4, help="parallel downloads")
    ap.add_argument("--list", action="store_true", help="list selection and exit")
    ap.add_argument("--dry-run", action="store_true", help="show what is missing, download nothing")
    ap.add_argument("--verify-only", action="store_true", help="re-hash local files against the catalogue")
    args = ap.parse_args()

    with open(args.catalog, encoding="utf-8") as fh:
        catalog = json.load(fh)

    work = []
    for entry, version, f in walk(catalog, args.model, args.channel, args.type):
        key = key_for(f["url"])
        dest = os.path.join(args.dest, key)
        work.append((entry, version, f, dest))

    if not work:
        print("nothing matches that selection", file=sys.stderr)
        return 1

    if args.list:
        total = sum(f.get("size") or 0 for _, _, f, _ in work)
        for entry, version, f, dest in work:
            print(f"{entry['code']:10} {version['version']:10} {version['channel']:9} {dest}")
        print(f"\n{len(work)} file(s), {total / 1e9:.2f} GB")
        return 0

    if args.verify_only:
        bad = missing = 0
        for entry, version, f, dest in work:
            if not os.path.exists(dest):
                missing += 1
                continue
            if not already_good(dest, f.get("sha256")):
                bad += 1
                print(f"BAD   {dest}")
        print(f"\nverified {len(work) - missing - bad}/{len(work)}; missing {missing}, corrupt {bad}")
        return 0 if bad == 0 else 2

    todo = [(e, v, f, d) for (e, v, f, d) in work if not already_good(d, f.get("sha256"))]
    have_bytes = sum(f.get("size") or 0 for _, _, f, d in work if os.path.exists(d))
    need_bytes = sum(f.get("size") or 0 for _, _, f, _ in todo)
    print(f"{len(work)} file(s) in selection, {len(todo)} to fetch, ~{need_bytes / 1e9:.2f} GB to go")

    if args.dry_run:
        for _, _, f, dest in todo:
            print(f"  would fetch {dest}")
        return 0

    ok = failed = 0
    done_bytes = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as pool:
        futures = {
            pool.submit(download, f["url"], dest, f.get("sha256")): (f, dest)
            for _, _, f, dest in todo
        }
        for fut in concurrent.futures.as_completed(futures):
            f, dest = futures[fut]
            status, written = fut.result()
            done_bytes += written
            if status == "ok":
                ok += 1
                print(f"  ok   {dest}  ({written / 1e6:.1f} MB)")
            else:
                failed += 1
                print(f"  FAIL {dest}: {status}", file=sys.stderr)

    print(f"\ndone: {ok} ok, {failed} failed, {done_bytes / 1e9:.2f} GB transferred")
    return 0 if failed == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
