# Deployment Guide

How to install Persian Book Translator on a personal computer or a server.

- [Requirements](#requirements)
- [A. Windows (personal computer)](#a-windows-personal-computer)
- [B. Linux server](#b-linux-server)
- [C. Docker (example)](#c-docker-example)
- [Configuration reference](#configuration-reference)
- [Where data lives and what to back up](#where-data-lives-and-what-to-back-up)
- [Security](#security)
- [Checking that it works](#checking-that-it-works)

---

## Requirements

| Component | Version | Needed for |
|---|---|---|
| Python | 3.12 | the application |
| Node.js | 20 or newer | building the web interface (once per update) |
| Chromium | installed by Playwright | typesetting the PDF |
| Disk | ~1.5 GB free | Chromium, packages; plus ~50 MB per book |
| Network | HTTPS to your model provider | translation |
| Ollama (optional) | any recent | local models, or OCR of scanned pages with `glm-ocr` |

pandoc (for DOCX) and RapidOCR come as Python packages; no system install is needed.

## A. Windows (personal computer)

```powershell
git clone https://github.com/hamednikseresht/book-translate.git
```
```powershell
cd book-translate
```
```powershell
python -m pip install -r requirements.txt
```
```powershell
python -m playwright install chromium
```
```powershell
.\run.ps1
```

`run.ps1` creates `.env` from `.env.example` if missing, builds the web interface on first run
(`ui/` → `translator/web/dist`), opens the browser and starts the server at
<http://127.0.0.1:8765>. Stop it with `Ctrl+C`.

Then follow the [User Guide](USER_GUIDE.md): add a provider, import prices, add a book.

**Optional: start automatically at logon.** Create a shortcut to
`powershell.exe -ExecutionPolicy Bypass -File "C:\path\to\book-translate\run.ps1"` in
`shell:startup`.

## B. Linux server

Reference layout (written for Ubuntu 22.04/24.04; not yet tried on a server): app in
`/opt/book-translate/app`, run as a dedicated user, reachable only through a reverse proxy
with login and HTTPS.

### 1. Install

```bash
sudo apt update && sudo apt install -y python3.12 python3.12-venv git curl
curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash - && sudo apt install -y nodejs
sudo useradd --system --create-home --home-dir /opt/book-translate --shell /usr/sbin/nologin translator
sudo -u translator git clone https://github.com/hamednikseresht/book-translate.git /opt/book-translate/app
cd /opt/book-translate/app
sudo -u translator python3.12 -m venv .venv
sudo -u translator .venv/bin/pip install -r requirements.txt
sudo .venv/bin/python -m playwright install-deps chromium
sudo -u translator .venv/bin/python -m playwright install chromium
sudo -u translator bash -c "cd ui && npm ci && npm run build"
sudo -u translator cp .env.example .env && sudo chmod 600 .env
```

### 2. Run as a service

`/etc/systemd/system/book-translate.service`:

```ini
[Unit]
Description=Persian Book Translator
After=network-online.target

[Service]
User=translator
WorkingDirectory=/opt/book-translate/app
Environment=TRANSLATOR_HOST=127.0.0.1
Environment=TRANSLATOR_PORT=8765
ExecStart=/opt/book-translate/app/.venv/bin/python -m translator
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload && sudo systemctl enable --now book-translate
sudo systemctl status book-translate
journalctl -u book-translate -f
```

Interrupted jobs resume automatically when the service starts, so a restart or reboot is safe.

### 3. Reverse proxy with login and HTTPS

The app has **no login of its own**. Expose it only through a proxy that asks for a password.
Example with [Caddy](https://caddyserver.com) (automatic HTTPS):

```bash
sudo apt install -y caddy
caddy hash-password --plaintext 'choose-a-strong-password'   # copy the output hash
```

`/etc/caddy/Caddyfile`:

```caddy
translate.example.com {
    basic_auth {
        hamed <paste-the-hash-here>
    }
    request_body {
        max_size 300MB
    }
    reverse_proxy 127.0.0.1:8765 {
        transport http {
            read_timeout 30m
        }
    }
}
```

```bash
sudo systemctl reload caddy
```

Typesetting a large book can take a few minutes; the long `read_timeout` covers it.
With nginx, use `auth_basic`, `client_max_body_size 300m;` and `proxy_read_timeout 1800s;`.

### 4. Firewall

```bash
sudo ufw allow OpenSSH && sudo ufw allow 80,443/tcp && sudo ufw enable
```

Port 8765 stays closed to the outside because the app listens on `127.0.0.1` only.

## C. Docker (example)

An example image definition. It has not been tested in this repository; adjust as needed.

```dockerfile
FROM node:20-slim AS ui
WORKDIR /ui
COPY ui/package*.json ./
RUN npm ci
COPY ui/ ./
RUN npm run build            # writes to ../translator/web/dist

FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
 && python -m playwright install --with-deps chromium
COPY . .
COPY --from=ui /translator/web/dist translator/web/dist
ENV TRANSLATOR_HOST=0.0.0.0 TRANSLATOR_PORT=8765
EXPOSE 8765
CMD ["python", "-m", "translator"]
```

```bash
docker build -t book-translate .
docker run -d --name book-translate -p 127.0.0.1:8765:8765 \
  -v "$PWD/original:/app/original" -v "$PWD/work:/app/work" -v "$PWD/output:/app/output" \
  -v "$PWD/.env:/app/.env" -v "$PWD/providers.local.yaml:/app/providers.local.yaml" \
  book-translate
```

Inside the container the app must listen on `0.0.0.0`; publishing it as `127.0.0.1:8765` keeps
it private to the host. Put the reverse proxy from B.3 in front for remote access.

## Configuration reference

### Environment variables

| Variable | Default | Meaning |
|---|---|---|
| `TRANSLATOR_HOST` | `127.0.0.1` | address the server listens on |
| `TRANSLATOR_PORT` | `8765` | port |
| `<NAME>_API_KEY` | — | provider keys, stored in `.env` (written by the Providers page) |

### Files

| File | In git | Purpose |
|---|---|---|
| `config.yaml` | yes | defaults: models per stage, fallbacks, prices, chunk size, quality check, page layout |
| `providers.local.yaml` | no | providers and prices added in the web interface |
| `.env` | no | API keys |

Main `config.yaml` sections:

| Key | Meaning |
|---|---|
| `stages.<stage>` | default provider, model, `batch`, `no_thinking`, `fallbacks` for glossary, translate, review, qa, qa2 |
| `job.chunk_tokens` | source tokens per translation request (default 1300) |
| `job.concurrency` | parallel requests per stage (default 4; local providers use 1) |
| `job.max_attempts` | retries per chunk before it is split or marked failed (default 5) |
| `job.auto_approve_glossary` | autopilot approves the glossary without stopping (default true) |
| `qa.sample_rate` | share of the book the judge checks (default 0.15) |
| `qa.max_usd_per_run` | quality check pauses itself above this spend (default 0.5; 0 = no cap) |
| `ocr.engine`, `ocr.model` | `ollama` with `glm-ocr:bf16`, or `rapidocr` |
| `render.page_size` | `roqee` (148×210 mm) or `vaziri` (170×240 mm) |
| `render.term_footnotes` | English original as footnote for key terms |

Per-book settings made in the web interface override `config.yaml` for that book.

## Where data lives and what to back up

| Path | Content | Back up? |
|---|---|---|
| `original/` | source PDFs | yes |
| `work/<book>/state.db` | everything for a book: paragraphs, translations, edits, glossary, scores, token usage | **yes** (most important) |
| `work/<book>/logs/` | job logs (rotating, 5 × 5 MB) | optional |
| `output/<book>/` | generated PDF/DOCX | optional (can be regenerated from `state.db`) |
| `.env`, `providers.local.yaml` | keys and providers | yes, keep private |

Back up while no job is running, or copy `state.db` together with its `-wal` file.
Example (Linux, daily via cron):

```bash
tar czf /backup/book-translate-$(date +%F).tgz -C /opt/book-translate/app original work .env providers.local.yaml
```

## Security

- **No built-in login.** Anyone who can open the web page can start jobs and spend your API
  budget. Keep `TRANSLATOR_HOST=127.0.0.1` and use a reverse proxy with a password for remote access.
- API keys are stored only in `.env` (mode `600` on Linux) and are never sent to the browser.
- Upload accepts PDF files only (checked by content), up to 300 MB, and never overwrites an existing book.
- The quality check has a spending cap; set budgets on your provider's dashboard as a second line of defence.
- Translations of copyrighted books are for personal study; do not publish them without permission.

## Checking that it works

```bash
curl -s http://127.0.0.1:8765/api/books        # list of books (JSON)
curl -s http://127.0.0.1:8765/api/providers    # providers and whether keys are set
python -m pytest tests                         # 14 tests, fake model, no API calls
```

In the web interface: open a book → **Steps → Health check**. It checks Python packages, fonts,
Chromium, pandoc, disk space, the book's database and a one-word request to every model
(including fallbacks) the book uses.
