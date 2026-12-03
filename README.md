# GL.iNet firmware mirror

A reproducible mirror of **dl.gl-inet.com**: a catalogue of every published GL.iNet
firmware build, tooling to download and checksum-verify the files, a static
download page, and a Cloudflare Worker + R2 deployment for serving it — the same
shape as the community mirror at `gl-fw.remotetohome.io`.

The point of the repo is that you can `git clone` it and have the whole thing:
the index is committed, so it is browsable and diffable without downloading a
single byte of firmware.

```
55 models · 536 builds · 693 files · ~41.8 GB of firmware
```

## Why it is a catalogue and not a pile of firmware

The complete set is ~42 GB. Git hosting caps a file at 100 MB and discourages
repositories over a few GB, so committing the images would be wrong. Instead:

- the **catalogue** (`catalog/`) is committed — small, text, diffable;
- the **files** are downloaded by `scripts/mirror.py` into a directory or object
  storage of your choosing;
- every file carries the **sha256 GL.iNet publishes**, so a mirror is provably
  the same bytes as upstream.

## Requirements

- Python 3.9+ (standard library only — nothing to `pip install`)
- Disk or object storage for the subset you want to mirror
- Optional: `rclone` (bulk upload to R2), `wrangler` (Worker deploy)

## Quick start

```bash
git clone https://github.com/<you>/gl-firmware-mirror.git
cd gl-firmware-mirror

./scripts/crawl.py                       # refresh the catalogue (2-3 seconds)
./scripts/build_site.py --base-url https://gl-fw.example.com
./scripts/mirror.py --model be14000      # fetch one model, verified
```

Open `dist/index.html` — a self-contained page with search, channel and type
filters.

## Commands

| Command | What it does |
|---|---|
| `./scripts/crawl.py` | Enumerates the public catalogue API into `catalog/index.json` and per-model files |
| `./scripts/crawl.py --types ROUTER --max-models 3` | Smoke test on a subset |
| `./scripts/mirror.py --list` | Show the selection and total size, download nothing |
| `./scripts/mirror.py --model be14000 --channel stable` | Mirror one model's stable builds |
| `./scripts/mirror.py --type KVM --dest /srv/gl-fw --jobs 8` | Mirror all KVM builds to a specific root |
| `./scripts/mirror.py --verify-only` | Re-hash what is already on disk against the catalogue |
| `./scripts/build_site.py` | Generate `dist/index.html` + `dist/catalog.json` |
| `./scripts/publish_r2.sh files` | Upload the mirrored tree to Cloudflare R2 |

## Layout

```
catalog/
  index.json              # everything: models -> versions -> files (sha256, size, url)
  models/<code>.json      # one model, for smaller diffs
scripts/
  crawl.py                # API -> catalogue
  mirror.py               # catalogue -> verified local files
  build_site.py           # catalogue -> static page
  publish_r2.sh           # local files -> R2
worker/
  src/index.js            # serves the page and streams R2 objects at /firmware/*
  wrangler.toml
dist/                     # generated: index.html, catalog.json, robots.txt
```

## Where the data comes from

`dl.gl-inet.com` is a single-page app; the data behind it is a public JSON API:

| Endpoint | Purpose |
|---|---|
| `GET /cloud-api/products?modelType=ROUTER\|KVM\|IOT` | product list |
| `GET /cloud-api/model/info?model=<code>` | router/IoT builds |
| `GET /cloud-api/kvm?model=<CODE>&type=release\|beta\|rc\|testing` | KVM builds |
| `GET /cloud-api/cellular?model=<CODE>` | cellular modem builds |

Base: `https://firmware-api.gl-inet.com`. Files are served from
`https://fw.gl-inet.com`. The crawler is polite: one request per model, eight in
parallel, and the whole catalogue refresh takes about three seconds.

Channels in the catalogue map the API's `stage` field:

| stage | channel |
|---|---|
| `RELEASE` | `stable` |
| `TESTING` / `RC` | `testing` |
| `BETA` | `beta` |
| `CLEAN` | `clean` (factory firmware) |
| `TOR` | `tor` |
| `LEGACY` | `legacy` (3.x line) |
| `SNAPSHOT` | `snapshot` |

## Mirroring safely

`mirror.py` never leaves a half-file under a real name: it writes `<name>.part`,
resumes with an HTTP `Range` request if interrupted, and only renames after the
sha256 matches the catalogue. A mismatch deletes the partial file and fails
loudly rather than publishing something wrong.

Run `--verify-only` on a schedule (or after a disk error) to re-hash the tree:

```
verified 693/693; missing 0, corrupt 0
```

## Running it as a container

The image serves the page, the catalogue and (optionally) mirrored firmware from a
single container: nginx for the files, a background loop that keeps the catalogue
current and mirrors whatever models you name.

```bash
# catalogue-only site, links point at fw.gl-inet.com
docker run -d --name gl-firmware-mirror -p 8080:8080 \
  -v /srv/gl-fw:/data \
  ghcr.io/wickedyoda/gl-firmware-mirror:latest

# with firmware mirrored locally for a few models
docker run -d --name gl-firmware-mirror -p 8080:8080 \
  -v /srv/gl-fw:/data \
  -e MIRROR_BASE_URL=http://gl-fw.example.internal:8080 \
  -e MIRROR_MODELS=RM1,RM10,be14000 \
  -e MIRROR_CHANNEL=stable \
  ghcr.io/wickedyoda/gl-firmware-mirror:latest
```

Or with Compose — the whole deployment is two files in [`docker-compose/`](docker-compose/):

```bash
cd docker-compose
docker compose pull      # or: docker compose up -d --build
docker compose up -d
curl -s localhost:8080/healthz
```

Edit `docker-compose/.env` first: `MIRROR_BASE_URL` is the URL that appears in every
download link, and `MIRROR_MODELS` decides whether firmware is stored locally or the
links simply point at fw.gl-inet.com. There are no credentials in it.

### It runs as a non-root user

The image sets `USER nginx` (uid **100**) and never needs root: the listener is
8080, logs go to stdout/stderr, and the pid and temp paths live under `/tmp`.

That makes ownership of the data directory the one thing to get right:

| Mount | First run |
|---|---|
| **Named volume** (the `DATA_PATH` default in `docker-compose/.env`) | works — Docker initialises it from the image, so uid 100 owns it |
| **Bind mount** of a host path | `mkdir -p /srv/gl-fw && chown -R 100:101 /srv/gl-fw` first |

A root-owned bind mount does not crash the container: it warns, serves the
catalogue baked into the image, and disables mirroring. Fix the ownership and
restart to enable it.

| Variable | Default | Meaning |
|---|---|---|
| `MIRROR_BASE_URL` | *(empty)* | Host used in download links; empty links to fw.gl-inet.com |
| `MIRROR_MODELS` | *(empty)* | Comma-separated model codes to mirror locally. Empty = catalogue only |
| `MIRROR_CHANNEL` | `stable` | `stable`, `beta`, `testing`, `clean`, `legacy`, `tor`, `snapshot`, or `all` |
| `MIRROR_JOBS` | `2` | Parallel downloads |
| `MIRROR_INTERVAL` | `86400` | Seconds between mirror passes |
| `MIRROR_ON_START` | `true` | Mirror immediately on boot |
| `REFRESH_INTERVAL` | `21600` | Seconds between catalogue refreshes |
| `REFRESH_ON_START` | `true` | Crawl once at boot |

Layout inside the container: `/data/catalog` (index), `/data/files` (firmware, path
preserved from upstream), `/usr/share/nginx/html` (generated page). Mount one volume
at `/data` and everything survives a restart.

`/healthz` returns `ok`; `/catalog.json` is the machine-readable index. Firmware is
served with `Accept-Ranges`, so resumed downloads work, and the hash of what you
download matches the sha256 on the page.

## Hosting on Cloudflare (like the reference mirror)

```bash
npm install -g wrangler
wrangler login
wrangler r2 bucket create gl-firmware

# 1. mirror the files locally, then push them
./scripts/mirror.py --dest files
./scripts/publish_r2.sh files            # needs R2_* env vars, uses rclone

# 2. build the page with your own host in the download links
./scripts/build_site.py --base-url https://gl-fw.example.com

# 3. deploy the worker
cd worker && wrangler deploy
```

`worker/src/index.js` streams `/firmware/*` from R2 with Range support (so
resumed downloads work), returns R2's md5 ETag, and serves everything else from
the built site. Add a custom domain to the Worker in the Cloudflare dashboard.

R2 is the right store for this shape of data: no egress charge, and the firmware
is read far more often than it is written.

### Hosting anywhere else

The page is plain static HTML and the files keep their upstream paths, so any
web server works — put `dist/` behind nginx and mount `files/` at `/firmware/`:

```nginx
root /srv/mirror/dist;
location /firmware/ {
    alias /srv/mirror/files/firmware/;
    add_header Cache-Control "public, max-age=31536000, immutable";
}
```

## Keeping the catalogue current

`.github/workflows/refresh-catalog.yml` runs the crawler daily and commits
`catalog/` only when something changed, so the repository stays current without
noise. `validate.yml` compiles the scripts, runs a 3-model crawl and builds the
site on every PR.

## Caveats worth knowing

- **This is a convenience mirror, not an official channel.** Firmware is
  GL.iNet's property; keep their release notes and links intact, and never
  present a mirror as vendor-supported.
- **The API can change.** If `crawl.py` starts returning nothing, check
  `dl.gl-inet.com`'s current bundle for the endpoint names before assuming the
  catalogue is empty.
- **Nothing here is signed by GL.iNet.** The sha256 comes from their catalogue
  over HTTPS on the same day you crawl; it proves the mirror matches what they
  published, not that they authored it.
- **Do not mirror what you do not need.** 42 GB is the whole estate; a handful
  of models is a few GB.

## Licence

MIT — see [LICENSE](LICENSE). The firmware itself is not covered by it.
