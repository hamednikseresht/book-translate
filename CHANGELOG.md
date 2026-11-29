# Changelog

All notable changes. Versions follow `MAJOR.MINOR.PATCH`. Entries marked **Action needed**
tell existing users what to do after updating (see [docs/UPDATING.md](docs/UPDATING.md)).

## [1.0.0] - 2026-11-29

First release.

### Translation pipeline
- PDF extraction with PyMuPDF: chapters from bookmarks or font sizes, running heads and page
  numbers removed, hyphenation and cross-page paragraphs re-joined, e-book page markers cleaned.
- OCR for scanned pages: Ollama vision model (`glm-ocr:bf16`) with RapidOCR fallback.
- Per-book glossary with approval, import between books, footnotes and a two-way glossary
  appendix for key terms.
- Translation and copy-editor review passes, paragraph-aligned JSON output, validation of every
  reply (completeness, script, length, numbers), retries, chunk splitting.
- Quality check by an independent judge on a sample, spending cap, safe fixes only,
  re-check of edited paragraphs, optional confirm judge.
- Autopilot: all steps in one click.

### Reliability and cost
- Resumable SQLite state per book; batch jobs re-attached after restart.
- Fallback models per stage on unavailability; "no thinking" option.
- Providers: OpenAI-compatible (Chat Completions and Responses API), Gemini, Ollama; OpenAI and
  Gemini Batch APIs.
- Actual cost tracking per stage and model; price import from New API / One API gateways.

### Output
- Print-style PDF via Paged.js: cover, half-title, title page, colophon, table of contents,
  running heads, Persian digits and punctuation, رقعی / وزیری page sizes.
- Editable DOCX via pandoc with right-to-left styles.

### Interface
- shadcn/ui web app: books dashboard with upload, book pipeline view, glossary, side-by-side
  translation editor, quality report, settings, logs, providers and pricing pages, dark mode.
