# Fab-Dash — Complete guide

**English** · [Français](GUIDE.fr.md) · [Español](GUIDE.es.md) · [Back to the README](../README.md)

This guide describes every feature of Fab-Dash, its configuration and how it works inside. For a quick install, see the [README](../README.md#getting-started).

The screenshots show an example machine (two GPUs, llama-swap and a few Docker Compose services) with simulated measurements.

## Contents

1. [Overview](#1-overview)
2. [Dashboard](#2-dashboard)
3. [Services with variants or engines](#3-services-with-variants-or-engines)
4. [Logs](#4-logs)
5. [Embedded tabs](#5-embedded-tabs)
6. [Updates](#6-updates)
6b. [Disk space (Disks tab)](#6b-disk-space-disks-tab)
7. [Help](#7-help)
8. [Looks](#8-looks)
9. [Languages](#9-languages)
10. [Settings](#10-settings)
11. [Configuration reference](#11-configuration-reference)
12. [How it works](#12-how-it-works)
13. [Security](#13-security)
14. [Install, update, troubleshooting](#14-install-update-troubleshooting)

---

## 1. Overview

Fab-Dash is a single web page for a local AI machine. It shows NVIDIA GPUs, CPU, RAM and disks in real time, drives [llama-swap](https://github.com/mostlygeek/llama-swap) models and Docker Compose services, and embeds your other web apps as tabs.

- **Components**: `fabdash.py` (server, Python standard library only) and `index.html` (HTML, CSS and JavaScript interface, no dependency, no CDN).
- **Requirements**: Linux, Python 3.9 or newer; `nvidia-smi` for GPUs; Docker with the Compose plugin for services; llama-swap is optional.
- **Default port**: `8095`, on `127.0.0.1`.

![Dashboard](img/guide/en-overview.webp)

The page has five fixed tabs, then one tab per embedded app, then the Settings button:

| Tab | Content |
|---|---|
| **Dashboard** | GPU status, services, GPU and machine cards, llama-swap models, blocks of services with variants |
| **Logs** | Fab-Dash action log, llama-swap log, logs of each service |
| **Updates** | Docker image and source updates, commands to copy |
| **Disks** | disk space: volumes, largest folders, model files (orphans, duplicates), Docker |
| **Help** | your own help (Markdown), or the help shipped with Fab-Dash |
| **Embedded apps** | another app's web interface, full height |
| **Settings** | the whole configuration, as forms or as JSON |

The header shows the logo, the name (`title`, the machine name by default) and the subtitle (`subtitle`), the tabs, the Settings button, the list of looks and the date. The open tab is remembered by the browser. The page fits a 1920 × 1000 screen without scrolling.

## 2. Dashboard

### 2.1 GPU status

A pill "*N* GPU · *used VRAM* / *total VRAM* GB", the **Free the GPUs** button (unloads the llama-swap model and stops all GPU services) and a summary line: GPUs free, GPUs used by *model + service*, or the action in progress.

A red banner appears below for an **action error** (dismiss with "×", otherwise it goes away after 10 minutes) or for the **"GPUs empty while a model is loaded"** alert: a model is loaded but the GPUs have used less than 1 GB in total for 20 s, a sign of a model running on the CPU (a container that lost GPU access). Embedding, voice and reranking models are ignored.

### 2.2 Services

One tile per service, in configuration order, plus a **llama-swap** tile first when llama-swap is configured.

| State | Meaning |
|---|---|
| stopped | no container of the compose project is running |
| starting… | container running, health URL not green yet |
| ready | container running and health URL OK |
| folder not found | the `dir` folder does not exist |
| docker error | `docker compose` failed |

Buttons: **Start**, **Stop**, **↗** (opens the app on the service port, using the host in your browser's address bar), and **Bench** for a service that declares a bench model. The "gpu" badge marks a service that takes part in exclusive mode.

**llama-swap tile**: **Start** reloads the last main model used (kept in `data/last_model.json`, also updated when another client loads a model), **Stop** unloads the model without stopping the container. If the container is stopped ("unreachable"), **Start** brings it back (`docker compose up -d` in `llama_swap.dir`) without loading a model.

### 2.3 GPU cards and machine card

Each **GPU card** shows a load gauge, VRAM, temperature, power, two 2-minute charts (load, and auto-scaled VRAM) and the processes using the card, with their Docker container name.

The **machine card** shows the CPU gauge and temperature, load average, one bar per thread, RAM and swap, usage of the configured disks, a RAM chart, read and write rates of each local disk and swap traffic (steady swap traffic means RAM is short).

Measurements are only taken while a page is open: with no visitor, Fab-Dash does not call `nvidia-smi`.

### 2.4 llama-swap models

One card per chat model declared in llama-swap: name, file, context, split across cards, **vision** and **draft** badges (read from llama-swap's `config.yaml`), last measured speed, **Load** / **Unload** and **Bench** buttons. Side models (embeddings, voice, transcription…) are grouped on one line, with a green dot when loaded. "Peer" models (other servers relayed by llama-swap) have no card.

**Bench**: loads the model if needed, then sends a long request twice ("Write 1500 words about the history of computing.", 2,000 tokens, temperature 0); the first run is a warm-up, only the second counts. The speed comes from llama.cpp's `timings.predicted_per_second`. Results go to `data/bench.json`, the full history to `data/bench-history.jsonl` and a table to `data/bench-report.md`.

The block's **Open ↗** button opens llama-swap's `/ui/`. Leave the llama-swap URL empty in Settings to hide everything about it.

### 2.5 Exclusive mode

GPUs cannot hold a large model and a GPU service at the same time. The **Exclusive mode** box (checked by default) prevents the clash:

| Action | Exclusive mode | Without exclusive mode |
|---|---|---|
| Load a model | stops GPU services first | loads without stopping anything |
| Start a GPU service | unloads the model and stops the other GPU services | starts without stopping anything |
| Start a non-GPU service | starts without stopping anything | same |
| Free the GPUs | unloads and stops everything | same |

Without exclusive mode, it is up to you to check that VRAM is enough.

### 2.6 Confirmation, one action at a time, cancel

Every action that changes something needs a second click within 4 seconds. Only one action runs at a time; the banner under the GPU status shows it with a **Cancel** button, which interrupts waits, kills a running `docker compose` command and unloads a half-loaded model.

## 3. Services with variants or engines

A service tile can carry a **menu**, of two kinds.

**Variants**: the tile starts, at your choice, one of several compose services of the same project that never run together (for example two models of the same inference engine, on the same GPUs).

- The tile menu picks the variant; **Start** starts its compose service (with its compose profiles, if any), **Stop** stops the one that runs.
- A **separate block**, to the right of the llama-swap models, shows one card per variant: name, note, **context size** (the `ctx` field, otherwise the `CONTEXT`, `CTX_SIZE` or `CTX` variable of the service in `docker-compose.yml`), last measured speed, **Start** / **Stop**, **Bench** (if the variant declares a bench model, reached through llama-swap) and **Open ↗**.
- Each variant has its own measured speed and its own source in the Logs tab.

![Block of a service with variants](img/guide/en-variant-block.webp)

**Engines**: the tile starts an app (for example a web UI for Claude Code) connected to the chosen engine. Each engine has a profile file `<profile>.env` in the service folder and either an **engine service** (another Fab-Dash service, started when needed) or a **llama-swap model** (preloaded). On start, Fab-Dash writes `LLM_PROFILE=<profile>` into the service's `.env` and runs `docker compose up -d`, which recreates the container if the profile changed. While the service runs, choosing another engine turns **Stop** into **Switch**. Fab-Dash never reads the content of the profiles.

## 4. Logs

A full-screen log area and a source picker: **actions** (Fab-Dash's timestamped log), **llama-swap** (its `/logs` API, otherwise `docker logs`), then each service (and each variant): the last 120 lines of `docker compose logs`.

## 5. Embedded tabs

Each declared tab shows an app's web interface in a full-height frame. The address is built on the host in your browser's address bar (`http://<host>:<port><path>`), or given in full (`url`). The frame loads on first opening, then stays. A bar offers **Reload** and **Open in a tab ↗**.

An app that forbids being shown inside another page (`X-Frame-Options` or `frame-ancestors` header) stays blank. Two fixes: tick **New tab** (the tab becomes a plain link, marked ↗), or serve the app through a small proxy (Caddy, for instance) that removes the restriction. Check:

```bash
curl -sI http://127.0.0.1:<port>/ | grep -iE 'x-frame-options|content-security-policy'   # nothing = can be embedded
```

## 6. Updates

A dot in the tab label sums it up: red when an update is available or a service must be restarted, green otherwise.

- **Scope**: the images of every container on the machine, running or stopped.
- **Frequency**: a registry check at most once a week (anonymous HEAD request for the digest, no download, no Docker Hub quota), plus an hourly check of images that appeared since.
- **Refresh** rereads the local state and checks right away, at the registry, the images you just changed.
- **To restart**: the image was pulled but the container still runs the old one.
- **One block per compose project**, with **commands to copy**: `docker compose pull`, restart only if the service was running, removal of the old image. Fab-Dash never runs these commands itself.
- **Images pinned to a dated or versioned tag** (`unified-cuda-2026-12-04`, `0.2.27-cuda13`): newer tags of the same series are reported (same prefix and suffix; for a version, same major version), with the commands to switch tags. Shown as information, not counted in the red dot.
- **Locally built images**: Fab-Dash checks their sources: git repositories of the project, base images of the `Dockerfile`, globally installed npm packages. It suggests `git pull`, a `:previous` tag to roll back and `docker compose build --pull`.
- **Service-specific procedure**: `update_steps` replaces the standard commands, `update_repos` adds repositories to watch, `build_env` sets variables in front of `docker compose build`.

![Updates tab](img/updates.webp)

## 6b. Disk space (Disks tab)

One scan per night (the hour is a setting), or on demand with **Scan now**. A red dot on the tab flags a volume above the alert threshold (85 % by default).

- **Volumes** (those in `disks`): usage, change over 7 days and, when it grows, the estimated number of days before the threshold.
- **Breakdown** of each volume between the subfolders of the “detailed folders” (`~` by default), Docker and the rest; model folders and Docker in colour.
- **Model files** of the declared folders: size, last access and status. **Orphan**: no configuration file mentions the file or one of its folders (llama-swap's `config.yaml` and its folder, the configuration files in the service and model folders, the files you add). **Duplicate**: same content as another file (same size, same start and end); an existing hard link is not counted. Untick “Report orphans” for a folder whose application manages its own models (ComfyUI, for instance).
- **Largest folders**, with their change over 7 days. Unreadable folders (permissions) are reported and not counted.
- **Docker** (`docker system df -v`): images without a container, dangling images, volumes, build cache. An image named by an active `image:` line of a compose file in use (`docker-compose.yml` or `compose.yaml` in the service folders, the llama-swap folder and the subfolders of `disk_scan.top_dirs`; comments and test or backup compose files do not count; pinned tag of a stopped service) is kept, as is the most recent of the other images of a repository still in use (rollback). Anonymous volumes without a container (leftovers of old containers) are grouped on one line and offered to `docker volume prune -f`; named volumes without a container are reported but never included in the commands.
- **Commands to copy**: `rm -i` for orphans, `ln -f` for duplicates on the same disk, `docker image rm`, `docker image prune -f`, `docker builder prune -f --filter until=168h`. Fab-Dash deletes nothing itself.
- Everything is set in **Settings**, **Disks tab** section (`disk_scan.*` keys).

## 7. Help

The Help tab shows `aide.md` if it exists next to `index.html` (your own text: which model for which job, house rules…), otherwise the help shipped in the chosen language (`aide.en.md`, `aide.fr.md`, `aide.es.md`). The file is reread each time the tab opens: an edit shows without a restart.

Supported Markdown: `## heading` (the first section full width, the next ones side by side), tables, lists, `**bold**` and `` `code` ``. After each Bench, the measured speed is written automatically into `aide.md`, in the table row whose first cell is exactly the model name (backup `aide.md.bak-auto`). For a service with variants, the target row is named after the service for the first variant ("Strata"), and after the service followed by the variant for the others ("Strata Qwen4"); a variant's `aide_row` field gives another name.

**Values filled in on display**: `aide.md` can contain markers replaced each time the tab is opened, without changing the file: `{{tps:KEY}}` shows the speed of the last Bench (`data/bench.json`; KEY: llama-swap model, `strata`, `strata:qwen4`…), `{{fiab:KEY}}` and `{{v32:KEY}}` show a score from `data/bench-scores.json`, a file kept up to date by your own benchmarks (`{"fiab": {"KEY": {"score": 49, "max": 51}}}`). A missing value shows as "—".

![Help tab](img/help.webp)

## 8. Looks

Four looks, picked from the list at the top right. They only change the appearance. Each browser keeps its own (Neon by default).

| Look | Appearance |
|---|---|
| **Classic** | plain, dark background, muted gauge zones |
| **Neon** | night-blue background, one glowing color per block, glows |
| **Technical · dark** | test-bench style: matte graphite, monospace font, amber, oscilloscope grid, segmented gauges and bars |
| **Technical · light** | same design on an eye-friendly "paper" grey |

<table>
<tr>
<td width="50%" align="center"><img src="img/theme-classic.webp" alt="Classic"><br><sub>Classic</sub></td>
<td width="50%" align="center"><img src="img/theme-neon.webp" alt="Neon"><br><sub>Neon</sub></td>
</tr>
<tr>
<td width="50%" align="center"><img src="img/theme-technical-dark.webp" alt="Technical · dark"><br><sub>Technical · dark</sub></td>
<td width="50%" align="center"><img src="img/theme-technical-light.webp" alt="Technical · light"><br><sub>Technical · light</sub></td>
</tr>
</table>

## 9. Languages

Interface in **French** (default), **English** or **Spanish**: page text, server messages, Updates and Help tabs, dates. Pick the language in Settings → General → Language (`lang` key); it applies to every browser. French is the source language; translations live in `locales/en.json` and `locales/es.json`.

## 10. Settings

The **Settings** button (top right) opens the whole configuration as forms. The left column lists the sections (and each service, edited on its own page); the chosen section fills the rest of the screen:

- **General**: language, display name, subtitle, listen address, port, data folder (the last three, marked ↻, are only read at startup).
- **Displayed disks**: mount points, in the order you want.
- **llama-swap and bench**: URL (empty = disabled), container, compose folder, `config.yaml` file, side model patterns, bench prompt, length and number of runs.
- **Services**: the tiles laid out like the Services block of the dashboard (rows and columns); drag a tile with the mouse (or ← →) to change its place, llama-swap included (`llama_swap.order`). **Edit** opens the service's form (id, name, compose folder, port, health URL, note, start timeout, GPU). **+ Service** suggests the **Docker Compose projects found on the machine** and not declared yet. Under each service: **+ Variant** or **+ Engine** (section 3) and **Advanced options** (start and stop commands, update procedure…).
- **Embedded tabs**: name, port and path or URL, New tab box.
- **Disks tab**: nightly scan, hour, alert threshold, detailed folders, model folders, files where models are named, Docker ([6b](#6b-disk-space-disks-tab)).
- **Edit the JSON** switches to the raw file; **Check** validates without saving; **Save** writes `config.json`, keeps the previous version in `config.json.bak-ui` and applies the changes at once, without a restart.

![Settings tab](img/guide/en-settings.webp)

![Service with variants in Settings](img/guide/en-settings-variants.webp)

![Service with engines in Settings](img/guide/en-settings-engines.webp)

Saving asks for the `DASH_SETTINGS_PASSWORD` password from the `.env` file (created by `install.sh`), unless `DASH_SETTINGS_OPEN=1`. With neither, the tab can be viewed but does not save.

## 11. Configuration reference

`config.json` is merged with the defaults: only the keys you change are needed (objects are merged key by key, lists are replaced).

| Key | Default | Purpose |
|---|---|---|
| `lang` | `fr` | `fr`, `en` or `es` |
| `title` | `""` | name at the top left and in the browser tab (empty = machine name) |
| `subtitle` | `""` | subtitle under the name |
| `bind` | `127.0.0.1` | listen address (`0.0.0.0` for the local network) |
| `port` | `8095` | HTTP port |
| `data_dir` | `data/` next to the script | bench, last model, update state |
| `llama_swap.url` | `http://127.0.0.1:8080` | llama-swap address; empty = disabled |
| `llama_swap.config` | `~/docker/llama-swap-config/config.yaml` | `config.yaml` read for model details |
| `llama_swap.container` | `llama-swap` | container whose logs are read as a fallback |
| `llama_swap.order` | `0` | position of the llama-swap tile in the Services block (0 = first) |
| `llama_swap.dir` | `~/docker/llama-swap` | compose folder, to restart llama-swap |
| `services` | `[]` | Docker Compose services (below) |
| `disks` | `["/"]` | paths, or `{"path", "label"}` |
| `tabs` | llama-swap | embedded tabs (below) |
| `aux_models` | `embed`, `bge`, `whisper`, `rerank`, `tts`, `higgs` | side model patterns (no buttons) |
| `bench_prompt` | `""` | empty = default text in the chosen language |
| `bench_max_tokens` | `2000` | requested length |
| `bench_runs` | `2` | number of runs (the first is a warm-up) |
| `disk_scan.enabled` | `true` | Disks tab scan every night |
| `disk_scan.hour` | `3` | scan hour (0-23) |
| `disk_scan.alert` | `85` | volume alert threshold, in % |
| `disk_scan.top_dirs` | `["~"]` | folders whose subfolders are each measured |
| `disk_scan.model_dirs` | `[]` | model folders: `{"path", "label", "orphans"}` (`orphans`: report files named nowhere, `true` by default) |
| `disk_scan.ref_files` | `[]` | files where models are named, in addition to the files found automatically; their active `image:` lines also keep Docker images (e.g. a reference compose file you want to keep) |
| `disk_scan.min_mb` | `100` | minimum model file size (MB) |
| `disk_scan.docker` | `true` | scan Docker |

**Service fields**:

| Field | Purpose |
|---|---|
| `id`, `name` | unique id, display name (required) |
| `dir` | folder of the `docker-compose.yml` (required, `~` accepted) |
| `port` | port of the ↗ link |
| `health` | URL that tells whether the service is ready (code < 500; a JSON with `"loaded": false` counts as not ready) |
| `gpu` | `true`: the service takes part in exclusive mode |
| `note` | secondary text in the tile |
| `start_timeout` | maximum wait for the ready state (300 s by default) |
| `compose_service`, `compose_profiles` | target a single service of a project that has several; enable compose profiles |
| `variants` | variants: `id`, `name`, `compose_service`, `compose_profiles`, `port`, `health`, `note`, `ctx`, `vision`, `draft`, `bench_model`, `aide_row` |
| `engines` | engines: `id`, `name`, `profile`, and `service` or `model` |
| `bench_model` | model (llama-swap side) measured by the tile's Bench button |
| `includes` | services driven together with this one (exclusive mode does not stop them against each other) |
| `start_cmd`, `stop_cmd` | replacement commands (argument list, or a string run by `bash -lc` in `dir`) |
| `update_steps`, `update_note`, `update_repos`, `update_replace`, `build_env` | service-specific update procedure (section 6) |
| `update_hold` | compose services whose pinned tag is only changed by hand (e.g. after your own tests): the Updates tab still shows the newer version, but its commands leave these services alone |
| `web` | `false` when the service has no web page: no “Open” button (default `true`) |

**Tab fields**: `id`, `name`, `port` and `path` (on the browser's host) or a full `url`, `external` (`true` = link to a new browser tab).

**Environment variables** (`.env` file, read at startup):

| Variable | Purpose |
|---|---|
| `DASH_PASSWORD` | password for the whole page (HTTP Basic, any user name) |
| `DASH_ALLOW_OPEN=1` | allows listening on the network without `DASH_PASSWORD` |
| `DASH_SETTINGS_PASSWORD` | password to save Settings |
| `DASH_SETTINGS_OPEN=1` | save Settings without a password |
| `LLAMA_SWAP_KEY` | llama-swap API key, if enabled |
| `DASH_CONFIG` | another path for `config.json` |

## 12. How it works

```
Browser ── HTTP ──► fabdash.py ──┬─► nvidia-smi        (GPUs, processes)
(index.html) 1 s / 4 s           ├─► /proc, /sys        (CPU, RAM, disks, temperatures)
                                 ├─► llama-swap (HTTP)  (models, loading, logs)
                                 └─► docker compose     (services, updates)
Browser ── iframe ──► embedded apps (direct, not through fabdash.py)
```

- A single Python process, multi-threaded HTTP server, no database: state is read on demand and cached for a few seconds; chart history (300 samples) is kept in memory.
- **Metrics**: one sample per second, only if a page asked for metrics in the last 30 seconds. GPUs from `nvidia-smi --query-gpu`, processes from `--query-compute-apps` (container found in `/proc/<pid>/cgroup`), CPU from `/proc/stat`, RAM from `/proc/meminfo`, rates from `/proc/diskstats` and `/proc/vmstat`.
- **llama-swap**: `/v1/models`, `/running`, `/upstream/<id>/health` (load), `/api/models/unload` (unload), `/logs`, `/v1/chat/completions` (bench); `config.yaml` is read without a YAML library for each model's file, context, split, vision and draft.
- **Services**: `docker compose ps --all --format json` in the folder (with `--profile` and the target service when needed), `docker compose up -d` / `stop`, or the commands from the configuration.
- **Actions**: one at a time (`409` otherwise), in a thread; the page follows them through `/api/state`.

**API** (JSON):

| Route | Purpose |
|---|---|
| `GET /api/state` | full state: name, language, running action, log, llama-swap, services (with variants and engines), disks, tabs |
| `GET /api/metrics?since=<t>` | latest sample, GPU processes, history since `t` |
| `GET /api/updates`, `POST /api/updates/refresh` | update state |
| `GET /api/disks`, `POST /api/disks/scan` | disk space, on-demand scan |
| `GET /api/config`, `POST /api/config` | read, check (`"check": true`) or save the configuration |
| `GET /api/compose-projects` | Docker Compose projects on the machine |
| `GET /api/logs?src=<source>` | logs |
| `POST /api/load`, `/api/unload`, `/api/bench`, `/api/free` | models, bench, freeing the GPUs |
| `POST /api/svc/start`, `/api/svc/stop` | services (`service`, and `engine` or `variant`) |
| `POST /api/cancel`, `/api/dismiss` | cancel the action, dismiss the error |

## 13. Security

- By default, listens on `127.0.0.1` only. Outside loopback, Fab-Dash refuses to start without `DASH_PASSWORD`, unless `DASH_ALLOW_OPEN=1` (open page on a trusted network).
- The account running Fab-Dash is in the `docker` group, which amounts to root access. Since a service can declare its own commands, saving Settings requires `DASH_SETTINGS_PASSWORD` (growing delay after each wrong attempt).
- POST requests: `X-Requested-With: fab-dash` header required (CSRF protection), body size limited (10 KB, 64 KB for the configuration), ids checked; no value coming from the browser ever reaches a shell.
- Strict Content-Security-Policy on the page, no external resource.
- No TLS: never expose Fab-Dash to the Internet; for remote access, use a VPN or a tunnel.

## 14. Install, update, troubleshooting

**Install**:

```bash
git clone https://github.com/Vidub2001/Fab-Dash.git ~/fab-dash
cd ~/fab-dash
./install.sh
```

`install.sh` creates `config.json` (from `config.example.json`), a `.env` with a random Settings password (shown once) and the `fab-dash` systemd service under your account. Then open <http://127.0.0.1:8095> and Settings to declare your services, disks and tabs. To open the page to your local network: `"bind": "0.0.0.0"`, `DASH_PASSWORD` (or `DASH_ALLOW_OPEN=1`) and, if the firewall is on, `sudo ufw allow from 192.168.1.0/24 to any port 8095 proto tcp`.

**Update**: `git pull`, then `sudo systemctl restart fab-dash`. A change to `index.html` or `aide.md` alone only needs a page reload.

**Troubleshooting**:

| Symptom | Likely cause | Action |
|---|---|---|
| "nvidia-smi unavailable" | `nvidia-smi` not in the service's `PATH`, or driver broken | run `nvidia-smi` with the same account |
| "llama-swap unreachable" | wrong URL or key, container stopped | `curl <url>/v1/models`; check `LLAMA_SWAP_KEY` |
| "GPUs empty" alert | the container lost GPU access (after `systemctl daemon-reload` with Docker's `systemd` cgroup driver) | `docker compose up -d --force-recreate`; lasting fix: `"exec-opts": ["native.cgroupdriver=cgroupfs"]` in `/etc/docker/daemon.json` |
| Service "folder not found" or "docker error" | wrong `dir`, or `docker compose` failing | `docker compose ps` in the folder, with the same account |
| Blank embedded tab | the app forbids iframes | section 5 |
| Settings: saving disabled | neither `DASH_SETTINGS_PASSWORD` nor `DASH_SETTINGS_OPEN` | add one of them to `.env`, then `sudo systemctl restart fab-dash` |
| The service no longer starts | invalid configuration (duplicate id, wrong engine or variant) | `journalctl -u fab-dash -n 20 --no-pager` |

**NVIDIA driver updated but not loaded yet**: after apt updates the driver, `nvidia-smi` answers “Driver/library version mismatch” until the next restart (the kernel keeps the old module). Fab-Dash shows it in the GPU state block with both versions and offers to restart. To get the **Restart the machine** button (offered only in this case), allow your account to run `systemctl reboot` through sudo, without a password and for this command only:

```bash
printf '%s\n' "$USER ALL=(root) NOPASSWD: /usr/bin/systemctl reboot" > /tmp/fab-dash-reboot
sudo visudo -cf /tmp/fab-dash-reboot && sudo install -m 0440 -o root -g root /tmp/fab-dash-reboot /etc/sudoers.d/fab-dash-reboot
sudo -l | grep reboot   # should show : (root) NOPASSWD: /usr/bin/systemctl reboot
```

Without this rule, the button answers that the restart is not allowed and Fab-Dash gives the `sudo reboot` command to copy. To keep automatic updates from changing the driver: `Unattended-Upgrade::Package-Blacklist { "nvidia-"; "libnvidia-"; };` in a file under `/etc/apt/apt.conf.d/`.

**Limits**: NVIDIA GPUs and Linux only; one action at a time; not meant for several people driving the machine at once; the llama-swap API endpoints used are those of its current documentation.
