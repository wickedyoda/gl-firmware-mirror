# GL.iNet firmware mirror

A self-hosted **catalogue and mirror** of GL.iNet firmware: every published build for
routers, KVM and IoT devices, with the sha256 GL.iNet publishes, turned into a
searchable download page you can run in a single container.

![license](https://img.shields.io/badge/license-GPL--3.0-blue)
![image](https://img.shields.io/badge/image-ghcr.io%2Fwickedyoda%2Fgl--firmware--mirror-blue)
![platforms](https://img.shields.io/badge/platforms-amd64%20%7C%20arm64-lightgrey)

```
55 models · 536 builds · 693 files · 41.8 GB of firmware
```

Run it with the links pointing at GL.iNet, or mirror the firmware locally so your own
network no longer depends on `dl.gl-inet.com` being reachable.

---

## Contents

- [What this is](#what-this-is)
- [Quick start — container](#quick-start--container)
- [Quick start — from a clone](#quick-start--from-a-clone)
- [Configuration](#configuration)
- [Storage and the unprivileged user](#storage-and-the-unprivileged-user)
- [How it works](#how-it-works)
- [Integrity guarantees](#integrity-guarantees)
- [Deploying elsewhere](#deploying-elsewhere)
- [Repository layout](#repository-layout)
- [CI and security](#ci-and-security)
- [Troubleshooting](#troubleshooting)
- [Caveats](#caveats)
- [Licence](#licence)

---

## What this is

Three things that fit together:

1. **A catalogue** — a commit-ready JSON index of every GL.iNet build: model, version,
   channel, file name, size and sha256. Small, text, diffable.
2. **A download page** — one self-contained HTML file with search and channel/type
   filters, generated from the catalogue.
3. **A mirror** — a verifier/downloader that fetches the firmware you actually want and
   refuses to keep anything whose sha256 does not match.

### Why a catalogue and not a pile of firmware

The complete set is ~42 GB. Git hosting caps a file at 100 MB and is unhappy with
repositories of a few GB, so committing the images would be the wrong shape. Instead the
index is committed and the binaries are fetched into storage you control — a disk, a NAS,
or Cloudflare R2.

The practical result: `git clone` gives you a browsable, searchable firmware index
without downloading a single byte of firmware, and every file you later mirror is
checkable against the catalogue before it is promoted into place.

| Type | Models |
|---|---|
| Routers | 44 |
| KVM | 7 |
| IoT | 4 |

Channels present in the index: `stable`, `testing`, `beta`, `clean` (factory firmware),
`legacy` (3.x), `tor`, `snapshot`.

---

## Quick start — container

The image serves the page, the catalogue and — if you ask for it — mirrored firmware,
from one container: nginx for the bytes, a small background loop that keeps the catalogue
current.

```bash
docker run -d --name gl-firmware-mirror \
  -p 8080:8080 \
  -v gl-firmware-mirror-data:/data \
  ghcr.io/wickedyoda/gl-firmware-mirror:latest
```

Open <http://localhost:8080>. Links point at `fw.gl-inet.com` until you name models to
mirror.

**With Compose** — the whole deployment is the [`docker-compose/`](docker-compose/) folder:

```bash
cd docker-compose
docker compose pull          # or: docker compose up -d --build
docker compose up -d
curl -s localhost:8080/healthz
```

Edit [`docker-compose/.env`](docker-compose/.env) first. It holds configuration only —
no credentials — and every value is explained in the table below.

**Mirroring firmware locally**, for a handful of models:

```bash
docker run -d --name gl-firmware-mirror -p 8080:8080 \
  -v /srv/gl-fw:/data \
  -e MIRROR_BASE_URL=https://fw.example.internal \
  -e MIRROR_MODELS=be14000,flint3,s10 \
  -e MIRROR_CHANNEL=stable \
  ghcr.io/wickedyoda/gl-firmware-mirror:latest
```

### What the container serves

| Path | What it is |
|---|---|
| `/` | the generated page — search, channel and type filters |
| `/catalog.json` | the machine-readable index (all models, versions, sha256) |
| `/firmware/<upstream path>` | mirrored firmware, original path preserved |
| `/kvm/<upstream path>` | mirrored KVM images |
| `/healthz` | `ok` — used by the image healthcheck |

Firmware responses carry `Accept-Ranges` and `Cache-Control: public, max-age=31536000,
immutable`, so resumed downloads work and a file is fetched once per client.

---

## Quick start — from a clone

Python 3.9+ and nothing to `pip install` — the scripts are standard library only.

```bash
git clone https://github.com/wickedyoda/gl-firmware-mirror.git
cd gl-firmware-mirror

./scripts/crawl.py                                    # refresh the catalogue
./scripts/build_site.py --base-url https://fw.example.internal
./scripts/mirror.py --model be14000                   # fetch one model, verified
```

Open `dist/index.html`.

| Command | What it does |
|---|---|
| `./scripts/crawl.py` | Enumerate the public catalogue API into `catalog/index.json` and `catalog/models/*.json` |
| `./scripts/crawl.py --types ROUTER --max-models 3` | Smoke test on a subset |
| `./scripts/mirror.py --list` | Show the selection and total size; download nothing |
| `./scripts/mirror.py --dry-run` | Show what is missing on disk |
| `./scripts/mirror.py --model be14000 --channel stable` | Mirror one model's stable builds |
| `./scripts/mirror.py --type KVM --dest /srv/gl-fw --jobs 8` | Mirror all KVM builds to a given root |
| `./scripts/mirror.py --verify-only` | Re-hash what is on disk against the catalogue |
| `./scripts/build_site.py` | Generate `dist/index.html`, `dist/catalog.json`, `dist/robots.txt` |
| `./scripts/publish_r2.sh files` | Upload a mirrored tree to Cloudflare R2 (needs `rclone` and `R2_*`) |

---

## Configuration

### Container environment

| Variable | Default | Meaning |
|---|---|---|
| `MIRROR_BASE_URL` | *(empty)* | The URL used in download links. Empty links to `fw.gl-inet.com` |
| `MIRROR_MODELS` | *(empty)* | Comma-separated model codes to keep on this host. Empty = catalogue only |
| `MIRROR_CHANNEL` | `stable` | `stable`, `beta`, `testing`, `clean`, `legacy`, `tor`, `snapshot`, `all` |
| `MIRROR_JOBS` | `2` | Parallel downloads |
| `MIRROR_INTERVAL` | `86400` | Seconds between mirror passes |
| `MIRROR_ON_START` | `true` | Mirror immediately on boot |
| `REFRESH_INTERVAL` | `21600` | Seconds between catalogue refreshes |
| `REFRESH_ON_START` | `true` | Crawl once at boot |
| `DATA_DIR` | `/data` | Where the catalogue and firmware are written |
| `SITE_DIR` | `/usr/share/nginx/html` | Where the generated page is written |
| `GLFW_FILES_HOST` | `fw.gl-inet.com` | The only host `mirror.py` will download from |
| `GLFW_API` | `firmware-api.gl-inet.com` | API base `crawl.py` will talk to |

### Compose bundle

The image variables above, plus:

| Variable | Default | Meaning |
|---|---|---|
| `BIND_ADDRESS` | `127.0.0.1` | Host address the port is published on. `0.0.0.0` publishes everywhere |
| `PORT` | `8080` | Host port; the container always listens on 8080 |
| `IMAGE_TAG` | `latest` | Tag to pull: `latest`, a commit sha, or a release tag |
| `TZ` | `America/Chicago` | Container time zone |
| `DATA_PATH` | *(empty)* | Empty = named volume. `./data` = a directory beside the compose file |

---

## Storage and the unprivileged user

The image sets `USER nginx` — uid **100** — and never needs root: the listener is 8080,
logs go to stdout/stderr, and the pid and temp paths live under `/tmp/nginx`.

That makes ownership of the data directory the one thing to get right:

| Mount | First run |
|---|---|
| **Named volume** (the `DATA_PATH` default) | works — Docker initialises it from the image, so uid 100 owns it |
| **Bind mount** of a host directory | `mkdir -p /srv/gl-fw && chown -R 100:101 /srv/gl-fw` first |

A root-owned bind mount does not crash the container: it warns with the exact `chown` to
run, serves the catalogue baked into the image, and disables mirroring. Fix the ownership
and restart.

Inside the container:

```
/data/catalog/index.json     the index
/data/catalog/models/*.json  per-model copies
/data/files/firmware/...     mirrored firmware, upstream path preserved
/data/files/kvm/...          mirrored KVM images
/usr/share/nginx/html/       the generated page
```

---

## How it works

```
firmware-api.gl-inet.com ──┐
                           ├─ crawl.py ──> catalog/index.json ──┬─> build_site.py ──> dist/index.html
fw.gl-inet.com ────────────┘                                   │
                                                               └─> mirror.py ──> /data/files (sha256 verified)
```

`dl.gl-inet.com` is a single-page app; the data behind it is a public JSON API:

| Endpoint | Purpose |
|---|---|
| `GET /cloud-api/products?modelType=ROUTER\|KVM\|IOT` | product list |
| `GET /cloud-api/model/info?model=<code>` | router and IoT builds |
| `GET /cloud-api/kvm?model=<CODE>&type=release\|beta\|rc\|testing` | KVM builds |
| `GET /cloud-api/cellular?model=<CODE>` | cellular modem builds |

Base `https://firmware-api.gl-inet.com`, files at `https://fw.gl-inet.com`. The crawler is
polite: one request per model, eight in parallel, a full refresh in a few seconds.

The API's `stage` field maps to channels:

| stage | channel |
|---|---|
| `RELEASE` | `stable` |
| `TESTING`, `RC` | `testing` |
| `BETA` | `beta` |
| `CLEAN` | `clean` (factory firmware) |
| `TOR` | `tor` |
| `LEGACY` | `legacy` (3.x line) |
| `SNAPSHOT` | `snapshot` |

Both scripts treat the catalogue as untrusted input: `crawl.py` pins the API host and
`mirror.py` pins the download host to `fw.gl-inet.com` (override with `GLFW_FILES_HOST`),
and both refuse anything that is not `https`. A `file:` path or a rewritten catalogue
cannot redirect them somewhere else.

---

## Integrity guarantees

`mirror.py` never leaves a half-written file under a real name:

- it writes `<name>.part`, resumes with an HTTP `Range` request if interrupted, and
  renames only after the sha256 matches the catalogue;
- a mismatch deletes the partial file and fails loudly rather than publishing something
  wrong;
- `--verify-only` re-hashes the whole tree on demand:

```
verified 693/693; missing 0, corrupt 0
```

A file served by the mirror is provably the same bytes GL.iNet published. It is not proof
that GL.iNet authored them — nothing here is signed by the vendor — see
[Caveats](#caveats).

---

## Deploying elsewhere

### Cloudflare Worker + R2

Follows the same shape as the community reference mirror.

```bash
npm install -g wrangler
wrangler login
wrangler r2 bucket create gl-firmware

./scripts/mirror.py --dest files
./scripts/publish_r2.sh files                       # rclone + R2_* env vars

./scripts/build_site.py --base-url https://fw.example.com
cd worker && wrangler deploy
```

`worker/src/index.js` streams `/firmware/*` from R2 with Range support, returns R2's md5
ETag, and serves everything else from the built site. Add a custom domain to the Worker in
the Cloudflare dashboard. R2 suits this data: no egress charge, and firmware is read far
more often than written.

### Any static web server

`dist/` is plain HTML and the mirrored files keep their upstream paths, so nginx works:

```nginx
root /srv/mirror/dist;
location /firmware/ {
    alias /srv/mirror/files/firmware/;
    add_header Cache-Control "public, max-age=31536000, immutable";
}
```

---

## Repository layout

```
.github/workflows/
  validate.yml            compile, live crawl, catalogue schema, site build
  security.yml            Bandit, Trivy, script compile, credential scan, compose config
  codeql.yml              CodeQL for Python, security-extended
  docker.yml              build multi-arch image, publish to GHCR, smoke test it
  refresh-catalog.yml     daily crawl, commits catalog/ only when it changes

catalog/
  index.json              models -> versions -> files (sha256, size, url)
  models/<code>.json      one model each, for smaller diffs

scripts/
  crawl.py                API -> catalogue
  mirror.py               catalogue -> verified local files
  build_site.py           catalogue -> static page
  publish_r2.sh           local files -> R2

docker/
  nginx.conf              static serving, Range, immutable caching
  entrypoint.sh           first-run seeding, background refresh and mirroring

docker-compose/
  docker-compose.yml      the deployment
  .env                    configuration, no credentials
  README.md               deploy notes

Dockerfile                nginx + python, runs as uid 100
LICENSE                   GNU GPL v3.0, verbatim
NOTICE                    copyright, and the firmware exclusion
worker/                   Cloudflare Worker + wrangler config
```

---

## CI and security

| Workflow | Trigger | Checks |
|---|---|---|
| `validate.yml` | PR, push, dispatch | scripts compile, a live crawl returns models, every file has a 64-char sha256 and an https URL, the site builds, the committed catalogue matches a fresh crawl |
| `security.yml` | PR, push, daily | Bandit (medium+), Trivy secrets and misconfiguration with a HIGH/CRITICAL gate, `py_compile`, `bash -n`, no credentials in tracked files, the compose bundle validates |
| `codeql.yml` | PR, push, weekly | CodeQL for Python, `security-extended` |
| `docker.yml` | PR, push, tags | multi-arch build (amd64, arm64), publish to GHCR, then **pull the published image back and smoke test it** — health, page, catalogue, 404 and non-root uid |
| `refresh-catalog.yml` | daily | crawl, commit `catalog/` only when something changed |

`main` is protected: changes go through a pull request, `validate`, `Security` and
`Analyze (python)` must pass on an up-to-date branch, force-pushes and deletions are
refused, and there are no bypass actors.

The image is deliberately unprivileged and published as
`ghcr.io/wickedyoda/gl-firmware-mirror` — public, multi-arch, with a `sha-<commit>` tag
alongside `latest`.

---

## Troubleshooting

**The page is empty.** The catalogue could not be fetched. `docker logs
gl-firmware-mirror` shows the crawl result; the image ships a catalogue, so a page should
still render — links then point at `fw.gl-inet.com`.

**`Permission denied` writing `/data`.** A bind mount owned by root. `chown -R 100:101
<host path>` and restart. Using the named volume avoids this entirely.

**The crawl returns nothing.** The upstream API changed shape — check the current
`dl.gl-inet.com` bundle for endpoint names before assuming the catalogue is empty.

**A model is missing from the index.** Model codes are GL.iNet's own (`be14000`,
`flint3`, `s10`). `./scripts/mirror.py --list` shows what the catalogue knows.

**A download stops and restarts.** Expected: partial files are `.part` and resume with a
`Range` request, then verify.

---

## Caveats

- **This is a convenience mirror, not an official channel.** The firmware is GL.iNet's
  property. Keep their release notes and links intact, and never present a mirror as
  vendor-supported.
- **The API can change without notice.** See Troubleshooting.
- **Nothing here is signed by GL.iNet.** The sha256 comes from their catalogue over HTTPS
  at crawl time; it proves the mirror matches what they published, not that they authored
  it. Treat a first download as untrusted and compare against GL.iNet's published value
  if it matters.
- **Do not mirror what you do not need.** 42 GB is the whole estate; a handful of models is
  a few GB.

---

## Licence

**GNU General Public License v3.0** — the full text is in [LICENSE](LICENSE), with the
copyright notice in [NOTICE](NOTICE). You may use, modify and redistribute this software
under its terms; a distributed modified version must stay under the same licence.

Every script carries an `SPDX-License-Identifier: GPL-3.0-only` header, and the container
image is labelled `GPL-3.0-only`.

The firmware binaries are **not** covered by this licence. They are published by GL.iNet
and remain their property; this project only catalogues, verifies and serves them.
