# Persian Book Translator

Turns English PDF books (philosophy, logic, cognitive science…) into typeset Persian books:
a print-style PDF and an editable Word file. Runs on your computer; the language models are
called through any OpenAI-compatible API, Google Gemini, or a local Ollama.

## Documentation

| Guide | For |
|---|---|
| [User Guide](docs/USER_GUIDE.md) | translating a book step by step, reviewing, quality check, costs, troubleshooting |
| [Deployment Guide](docs/DEPLOYMENT.md) | installing on Windows, a Linux server (systemd + HTTPS proxy) or Docker; configuration; backups; security |
| [Updating Guide](docs/UPDATING.md) | updating the app, rolling back, changing models and prices, updating finished books, making a release |
| [Changelog](CHANGELOG.md) | what changed in each version |

## Start

```powershell
.\run.ps1
```

Opens <http://127.0.0.1:8765>. The first run builds the web interface (needs Node.js).
Without Node.js a simpler interface is used (also at `/classic`).

Requirements: Python 3.12, `pip install -r requirements.txt`, `python -m playwright install chromium`.

## Use

1. **Providers**: add your API (base URL + key). Keys are stored only in `.env`.
2. **Pricing**: import your provider's price list so costs are exact.
3. **Books → Add book**: upload a PDF (scanned pages are read with OCR).
4. Open the book → **Translate whole book**. Autopilot runs every step:
   extract → glossary → translate → review → quality check → safe fixes → typeset.
5. **Download** the PDF / DOCX. Edit any paragraph in **Translation** and press
   **Steps → Typeset** to rebuild.

Try **Steps → Translate one chapter (sample)** first to judge the style before paying for a whole book.

## What makes the output good

- **Glossary first**: technical terms get one fixed Persian rendering for the whole book
  (approved terms can be imported between books). Key terms get the English original as a
  footnote and appear in a two-way glossary at the end.
- **Two passes**: a translation pass, then a copy-editor pass that checks against the English.
- **Checks on every reply**: every paragraph present, mainly Persian, length ratio, numbers kept.
  Failing chunks are retried, then split, then listed for you.
- **Independent quality judge** on a sample (default 15%), with a spending cap. Its corrections
  are applied only if they pass the same checks, so a "fix" that drops a sentence is refused.
- **Book typography**: رقعی page, Noto Naskh body, Vazirmatn headings, cover, title page,
  colophon, table of contents with page numbers, running heads, Persian digits and punctuation.

## Reliability

- Everything is stored per book in `work/<book>/state.db`. Stop, crash or reboot at any time:
  the job continues where it stopped; finished work is never paid for twice.
- Each stage can list **fallback models**; if a model is suspended or unavailable the job
  switches automatically.
- A health check runs before every job (keys, models, fonts, Chromium, disk).

## Costs (real runs, gpt-6-luna translating, qwen3.8-flash judging)

| Book | Pages | Cost |
|---|---|---|
| 4E Cognitive Science and Wittgenstein | 117 | $0.64 + judge |
| Philosophy of Artificial Intelligence | 269 | $1.92 |
| Wittgenstein's Remarks on the Foundations of AI | 297 | $2.39 + judge |
| Wittgenstein and AI, Vol. I | 219 | $1.62 |

## Configuration

`config.yaml`: default models per stage, fallbacks, prices, chunk size, quality-check sample
and spending cap (`qa.max_usd_per_run`), page size and fonts. Per-book settings are in the
book's **Settings** tab. Providers and prices added in the UI go to `providers.local.yaml`.

## Development

```powershell
cd ui; npm run dev        # UI dev server with hot reload (proxies /api to :8765)
cd ui; npm run build      # builds into translator/web/dist
python -m pytest tests    # backend tests (fake model, no API calls)
```

## Note

Translations are for personal study. Publishing or distributing them requires permission
from the rights holders of the original books.
