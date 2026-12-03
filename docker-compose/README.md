# Deployment bundle

Two files, nothing else needed:

```
docker-compose/
├── .env
└── docker-compose.yml
```

## Start it

```bash
docker compose pull
docker compose up -d
curl -s localhost:8080/healthz
```

Use `docker compose up -d --build` instead of `pull` to build from the repository
above rather than pulling `ghcr.io/wickedyoda/gl-firmware-mirror`.

## Edit `.env` first

| Setting | Default | What it does |
|---|---|---|
| `BIND_ADDRESS` | `127.0.0.1` | Loopback only. `0.0.0.0` publishes everywhere, an address keeps it to one network. |
| `PORT` | `8080` | Host port; the container always listens on 8080. |
| `MIRROR_BASE_URL` | `http://firmware.local:8080` | The URL that appears in every download link. |
| `MIRROR_MODELS` | *(empty)* | Empty = catalogue-only, links go to fw.gl-inet.com. Set model codes (`be14000 flint3 s10`) to store firmware locally. |
| `MIRROR_CHANNEL` | `stable` | `stable`, `beta`, or both. |
| `DATA_PATH` | *(empty)* | Empty = named Docker volume. `./data` = a directory beside this file. |

## Storage and the non-root user

The image runs as uid **100** (`nginx`), so a bind-mounted directory has to be
owned by that uid before the first start:

```bash
mkdir -p data && chown -R 100:101 data
```

A named volume needs nothing — Docker initialises it from the image, so the
ownership is already right. That is why `DATA_PATH` defaults to empty.

If the ownership is wrong the container still starts: it warns with the exact
`chown` to run, serves the catalogue baked into the image, and disables mirroring
rather than crash-looping.

## Stop and remove

```bash
docker compose down          # keeps the data volume
docker compose down -v       # removes the firmware too
```
