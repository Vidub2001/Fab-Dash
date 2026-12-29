<div align="center">

<img src="docs/img/icon.png" width="96" height="96" alt="">

# Fab-Dash

**One web page for your local AI machine: GPUs, llama-swap models and Docker services.**<br>
A single Python file with no dependencies, an interface in English, French and Spanish.

[![License: GPL-3.0-or-later](https://img.shields.io/badge/license-GPL--3.0--or--later-3cc48a)](LICENSE)
![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B%20·%20stdlib%20only-3776ab)
![Linux | NVIDIA](https://img.shields.io/badge/platform-Linux%20·%20NVIDIA-0b2545)
![Docker Compose](https://img.shields.io/badge/Docker-Compose-2496ed)

[Getting started](#getting-started) · [Configuration](#configuration) · [Security](#security) · [Contributing](#contributing) · [Complete guide](docs/GUIDE.md)

[Français](README.fr.md) · **English** · [Español](README.es.md)

<br>

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/theme-neon.webp"><img src="docs/img/theme-technical-light.webp" alt="Fab-Dash: GPU status, services, GPU and machine cards, llama-swap models" width="100%"></picture>

</div>

## Why Fab-Dash

- **Everything on one screen.** Load, VRAM, temperature and power of each NVIDIA GPU, CPU per thread, RAM, swap, disks and their throughput, with 2-minute charts refreshed every second.
- **Your models in one click.** Load, unload and benchmark the models of [llama-swap](https://github.com/mostlygeek/llama-swap); the measured speed (tok/s) is kept between restarts.
- **Your Docker services under control.** Start, stop and open your Docker Compose projects. The **exclusive mode** frees the GPUs before a model or a GPU service starts, so two heavy jobs never fight for VRAM.
- **Updates without surprises.** Once a week, Fab-Dash compares your Docker images with their registry (and checks git repositories and npm packages of locally built images), then shows the exact commands to run. It never runs them for you.
- **Disk space under watch.** A nightly scan shows each volume's growth and when it will hit the alert threshold, the largest folders, model files no configuration mentions (orphans) or stored twice (duplicates), and the Docker images, volumes and build cache you can reclaim, with the commands to copy.
- **Configured from the page.** The ⚙ Settings tab edits `config.json` with forms, suggests the Compose projects already on the machine and applies changes without a restart.
- **Light and private.** No database, no telemetry, no external call except the weekly registry check. Your other web apps can be embedded as tabs.

## Four looks

<table>
<tr>
<td width="50%" align="center"><img src="docs/img/theme-classic.webp" alt="Classic look"><br><sub>Classic</sub></td>
<td width="50%" align="center"><img src="docs/img/theme-neon.webp" alt="Neon look"><br><sub>Neon</sub></td>
</tr>
<tr>
<td width="50%" align="center"><img src="docs/img/theme-technical-dark.webp" alt="Technical look, dark"><br><sub>Technical · dark</sub></td>
<td width="50%" align="center"><img src="docs/img/theme-technical-light.webp" alt="Technical look, light"><br><sub>Technical · light</sub></td>
</tr>
</table>

The look is chosen at the top right of the page and remembered by each browser.

<table>
<tr>
<td width="33%" align="center"><img src="docs/img/settings.webp" alt="Settings tab"><br><sub>Settings</sub></td>
<td width="33%" align="center"><img src="docs/img/updates.webp" alt="Updates tab"><br><sub>Updates</sub></td>
<td width="33%" align="center"><img src="docs/img/help.webp" alt="Help tab"><br><sub>Help</sub></td>
</tr>
</table>

## Features

<details>
<summary><strong>Full feature list</strong></summary>

**Monitoring**
- One card per NVIDIA GPU: load gauge, VRAM, temperature, power, load and VRAM charts, processes using the card (with their Docker container).
- Machine card: CPU gauge and temperature, load average, one bar per thread, RAM, swap, disks (usage, read and write throughput), swap activity.
- Alert when a model is loaded but the GPUs are almost empty (model running on the CPU by mistake).
- Sampling only while a browser is open: no `nvidia-smi` calls when nobody is watching.

**llama-swap**
- Chat models as cards (file, context, split, vision and draft badges, last measured speed), side models (embeddings, speech) on one line.
- Load, unload, **Bench**: a long answer, a warm-up run then the measured run; results kept in `data/` with a history file and a Markdown report.
- Optional: leave the llama-swap URL empty and the block disappears.

**Services**
- Start, stop, open (↗) any Docker Compose project; health URL to know when it is ready.
- Exclusive mode for GPU services; services that drive other services; services with several engines.
- Logs of Fab-Dash, llama-swap and each service in the **Logs** tab.

**Updates**
- Weekly check of every image (anonymous HEAD request, no download, no Docker Hub quota used), hourly check of images that appeared since.
- Locally built images: git repositories, base image and npm packages of the build.
- Images pinned on a dated or versioned tag: newer tags of the same series are reported.
- **Refresh** re-checks, right away, only the images you just updated.
- Ready-to-copy commands: pull, restart only if the service was running, clean the old image.

**Interface**
- Settings tab with forms or raw JSON, check before saving, password by default.
- Embedded tabs for your other web apps (or links that open a new browser tab).
- Two-click confirmation for every action, one action at a time, **Cancel** at any moment.
- Four looks, three languages, fits a 1920 × 1000 screen without scrolling.

</details>

## Requirements

- Linux with Python 3.9 or later (standard library only, nothing to install with pip).
- NVIDIA GPUs and `nvidia-smi` for the GPU cards (the rest works without them).
- Docker with the Compose plugin for services and updates; the account running Fab-Dash must be in the `docker` group.
- [llama-swap](https://github.com/mostlygeek/llama-swap), optional.

## Getting started

```bash
git clone https://github.com/Vidub2001/Fab-Dash.git ~/fab-dash
cd ~/fab-dash
./install.sh
```

`install.sh` creates `config.json` from `config.example.json`, a `.env` file with a random password for the Settings tab (shown once), and a systemd service `fab-dash` running under your account. Then open <http://127.0.0.1:8095>.

Without systemd, for a quick try:

```bash
cp config.example.json config.json
DASH_SETTINGS_OPEN=1 python3 fabdash.py
```

To update Fab-Dash: `git pull`, then `sudo systemctl restart fab-dash` (a change to `index.html` alone only needs a page reload).

## Configuration

The [complete guide](docs/GUIDE.md) describes every feature, every key and the API in detail.

Everything can be set from the ⚙ **Settings** tab; it writes `config.json`, keeps the previous version in `config.json.bak-ui` and applies the changes at once (except `bind`, `port` and `data_dir`, read at start-up).

| Key | Default | Description |
|---|---|---|
| `lang` | `fr` | `fr`, `en` or `es`: interface, messages and Help tab |
| `title`, `subtitle` | machine name, none | name and subtitle at the top left |
| `bind`, `port` | `127.0.0.1`, `8095` | listen address and port |
| `llama_swap.url` | `http://127.0.0.1:8080` | llama-swap address; empty = no LLM block |
| `llama_swap.config`, `.container`, `.dir` | | `config.yaml` read for model details, container name, compose folder |
| `services` | `[]` | Docker Compose services: `id`, `name`, `dir`, `port`, `health`, `gpu`, `start_timeout`…; `compose_service` and `compose_profiles` to target one service of a project that holds several; `variants` for a menu in the tile that starts one compose service or another (e.g. two models of the same engine), each shown as a card in its own block with its context size (`ctx`, or the `CONTEXT` variable of the compose service) |
| `disks` | `["/"]` | mount points shown in the machine card |
| `tabs` | llama-swap | embedded web apps: `id`, `name`, `port` + `path` or `url`, `external` |
| `aux_models` | embed, bge, whisper… | patterns of side models (no buttons) |
| `bench_prompt`, `bench_max_tokens`, `bench_runs` | | bench settings |

Environment variables, in `.env` (read at start-up):

| Variable | Role |
|---|---|
| `DASH_PASSWORD` | password of the whole page (HTTP Basic, any user name) |
| `DASH_ALLOW_OPEN=1` | allows listening on the network without `DASH_PASSWORD` |
| `DASH_SETTINGS_PASSWORD` | password asked to save in the Settings tab |
| `DASH_SETTINGS_OPEN=1` | saves in the Settings tab without a password |
| `LLAMA_SWAP_KEY` | llama-swap API key, if enabled |

The Help tab shows `aide.<lang>.md`; put your own `aide.md` next to `index.html` to replace it (it is re-read each time the tab opens).

## Security

- By default Fab-Dash listens on `127.0.0.1` only. To open it to your network (`"bind": "0.0.0.0"`), set `DASH_PASSWORD`, or `DASH_ALLOW_OPEN=1` if you accept an open page on a trusted network.
- The account running Fab-Dash is in the `docker` group, which is equivalent to root access. A service can declare its own commands (`start_cmd`, `stop_cmd`, `update_steps`), which is why saving settings requires `DASH_SETTINGS_PASSWORD` unless you set `DASH_SETTINGS_OPEN=1`.
- There is no TLS: passwords travel in clear over HTTP. Never expose Fab-Dash on the Internet; use a VPN or a tunnel for remote access.
- POST requests require an `X-Requested-With` header (CSRF protection), bodies are limited in size, and no value coming from the browser reaches a shell.

## Project layout

| File | Role |
|---|---|
| `fabdash.py` | server: metrics, llama-swap, Docker Compose, updates, HTTP API |
| `index.html` | the whole interface (HTML, CSS and JavaScript, no CDN) |
| `locales/en.json`, `locales/es.json` | translations (French is the source language) |
| `aide.fr.md`, `aide.en.md`, `aide.es.md` | Help tab |
| `config.example.json` | configuration example |
| `fab-dash.service`, `install.sh` | systemd service and installer |

## Known limitations

- NVIDIA GPUs only (`nvidia-smi`); AMD and Intel cards are not measured yet.
- Linux only (`/proc` and `/sys` are read directly).
- The llama-swap endpoints used (`/running`, `/upstream/<id>/health`, `/unload`, `/logs`) are those of its current documentation.
- One action at a time; the page is not designed for several people driving the machine at once.

## Contributing

Issues and pull requests are welcome. French is the source language: server messages go through `_("…")` in `fabdash.py` with entries in the `server` section of `locales/en.json` and `locales/es.json`; interface texts are translated from the `ui` section of the same files.

## Development with AI

Fab-Dash is developed with substantial help from generative AI: much of the code and documentation is written with Claude (Anthropic). The maintainer decides what is built, reviews and tests each change on his own machine before publishing it, and answers for the result.

## Thanks

Inspired by [RigUp](https://github.com/guscanales/rigup) by guscanales (MIT). Built around [llama-swap](https://github.com/mostlygeek/llama-swap) by mostlygeek.

## Credits

Application icon: [“Deep Learning” by Icons8](https://icons8.com/icons/set/deep-learning--style-stickers), used under the [Icons8 free license](https://icons8.com/license) (link attribution).

## Author

Fab-Dash is developed by Fabrice Joffre: [joffre.me](https://joffre.me).

## License

Fab-Dash is free software, released under the GNU General Public License, version 3 or (at your option) any later version: see [LICENSE](LICENSE). The icon is not covered by this license (see Credits).
