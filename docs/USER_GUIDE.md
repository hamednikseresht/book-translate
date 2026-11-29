# User Guide

How to translate an English PDF book into a typeset Persian book with Persian Book Translator.

- [1. First start](#1-first-start)
- [2. Connect a model provider](#2-connect-a-model-provider)
- [3. Set prices](#3-set-prices)
- [4. Add a book](#4-add-a-book)
- [5. Translate](#5-translate)
- [6. Review and correct](#6-review-and-correct)
- [7. Download the book](#7-download-the-book)
- [8. Book settings](#8-book-settings)
- [9. Costs](#9-costs)
- [10. Troubleshooting](#10-troubleshooting)
- [Glossary of terms](#glossary-of-terms)

---

## 1. First start

```powershell
.\run.ps1
```

The browser opens at <http://127.0.0.1:8765>. The left menu has three pages:

| Page | Use it to |
|---|---|
| **Books** | add books, see progress and spend for each |
| **Providers** | connect the AI services that translate |
| **Pricing** | see what each model costs, per book |

The moon/sun button (top right) switches dark and light mode.

> The app runs only on your computer. Nothing is uploaded except the text sent to the model
> provider you choose.

## 2. Connect a model provider

**Providers → Add provider**

| Field | What to enter |
|---|---|
| Name | a short name, e.g. `myapi` (lowercase letters, digits, `_`) |
| Type | **OpenAI-compatible** for almost every service (OpenAI, DeepSeek, OpenRouter, New API gateways, LM Studio…); **Google Gemini SDK** for Gemini |
| Base URL | the value you would pass to `OpenAI(base_url=...)`, e.g. `https://api.example.com/v1` |
| API | **Auto** (recommended): uses Chat Completions and switches a model to the Responses API only if that model needs it |
| API key | your key. Stored only in the `.env` file on this computer and never shown again |
| Batch API | turn on only if the provider supports `/v1/batches` (about 50% cheaper, results within 24 h) |
| Local server | for Ollama or another local server: no key, one request at a time |

Then press **Test**, pick a model from the list and **Run test**. "OK" means the key and model work.

Built-in entries (`openai`, `deepseek`, `gemini`, `ollama`, `custom`) can be edited the same way.

## 3. Set prices

**Pricing → choose your provider → Import prices.**
This reads the provider's published price list (New API / One API gateways publish one at
`/api/pricing`). For other providers, enter prices by hand under *Set a price by hand*
(USD per 1 million input and output tokens).

The table is sorted cheapest first. With a book selected it shows what translating that book,
and checking its quality, would cost with each model. Models used by the selected book are highlighted.

> Without a price, the app still works, but costs for that model show as "no price" and are
> left out of totals.

## 4. Add a book

**Books → Add book**, then drop a PDF or click to choose one. The file is copied into the
`original/` folder and the book page opens.

- PDFs with a text layer are read directly (most accurate).
- Scanned pages without text are read with OCR: an Ollama vision model
  (`glm-ocr:bf16` by default), or the built-in RapidOCR if Ollama is not running.
- Page markers of e-book editions ("Page 20"), running headers and page numbers are removed;
  words split across lines and paragraphs split across pages are re-joined.

## 5. Translate

### One click: autopilot

On the book page press **Translate whole book**. Autopilot runs every step and shows live progress:

| Step | What happens |
|---|---|
| Extract | reads the PDF into chapters, paragraphs, quotes and notes |
| Glossary | finds technical terms and fixes one Persian rendering for each |
| Translate | translates paragraph by paragraph, in chunks of about 1,300 tokens |
| Review | a copy-editor pass compares with the English and fixes omissions, terms and style |
| Quality check | an independent model scores a sample (default 15%) |
| Safe fixes | the judge's corrections are applied only if they pass the checks |
| Typeset | builds the PDF and Word file |

You can close the browser or even the app: on the next start the job continues where it
stopped, and finished work is never paid for twice. **Pause** stops after the current requests.

### Try one chapter first

**Steps → Translate one chapter (sample)** translates, reviews and typesets one chapter so you
can judge the style before paying for the whole book.

### Steps one by one

The **Steps** menu also runs each step on its own: health check, extract, build glossary,
translate + review, quality check, typeset.

### Reviewing the glossary yourself

By default autopilot approves the model's glossary. To review it first, set
`job.auto_approve_glossary: false` in `config.yaml`. The job then stops after the glossary and
the button changes to **Review glossary** (see [6.1](#61-glossary)).

## 6. Review and correct

### 6.1 Glossary

**Glossary** tab: every English term with its Persian rendering.

- Search English or Persian; **Only not approved** shows new terms.
- Edit a rendering in place, then **Save** or **Approve all** (**Approve & continue** when a
  job is waiting).
- **Import** copies approved terms from another book, so a series uses the same vocabulary.
- **Add term** for anything the model missed.

Key terms (used 3 or more times) get the English original as a footnote at first use and
appear in the two-way glossary at the end of the book.

### 6.2 Translation

**Translation** tab: English and Persian side by side, chapter by chapter.
Badges show *draft*, *reviewed* or *edited*. Hover a paragraph and press **Edit** to change the
Persian. Your edit always wins over the model's text and is used the next time the book is typeset.

### 6.3 Quality

**Quality** tab, after a quality check:

| Number | Meaning |
|---|---|
| Print-ready | share of judged paragraphs that scored 4 or 5 |
| Overall / Accuracy / Fluency | averages out of 5 |
| Judged | share of the book that was checked |

**By chapter** shows weak chapters. **Flagged paragraphs** lists every paragraph that scored
below 4, worst first, with the judge's issues, *What the Persian says* (a back-translation) and
the judge's correction.

| Button | Effect |
|---|---|
| Apply fix / Apply all safe fixes | uses the correction only if it passes the completeness, number and script checks |
| Re-translate | translates and reviews that paragraph again |
| Re-check edited | scores again the paragraphs you changed |

The judge can be wrong, especially on deliberate wording (an idiom, a pun). Read before applying.

## 7. Download the book

**Download** (top right of the book page) → **PDF** or **Word (DOCX)**. Files are also in
`output/<book>/`.

The PDF has a cover, half-title, title page, colophon, table of contents with page numbers,
chapters starting on a new page, running heads, footnotes for key terms, author's notes at the
end of each chapter, and the two-way glossary. Blank pages before some chapters are intentional
(chapters start on the same side, as in printed books).

> If the PDF is open in a viewer while the book is typeset again, Windows locks the file;
> the new version is saved beside it with a timestamp in the name.

## 8. Book settings

**Settings** tab of the book.

**Models**, for each stage:

| Field | Meaning |
|---|---|
| Provider / Model | which model does this stage |
| Fallbacks | models tried in order if the main one is suspended or unavailable (same provider, or `provider:model`) |
| Batch | provider Batch API, about half price (only if the provider supports it) |
| No thinking | turns off hidden reasoning on models that support it: much faster and cheaper |

Stages: Glossary, Translate, Review, Quality check (use a different model family than the
translator), Confirm judge (optional strong model that re-checks only flagged paragraphs).

**Title page**: Persian title, author, translator, original title and author.

**Redo a stage** deletes that stage's results so it runs again (for example after changing the
model). It costs tokens again. Redo translate also redoes the review. Manual edits are kept,
except by **Redo extract**, which re-reads the PDF and deletes all translations and edits of the book.

## 9. Costs

- The **Books** page shows total spend and spend per book.
- The book's **Overview** shows actual cost per stage and model (from the real token counts)
  and an estimate for the whole book.
- Each quality-check run stops itself at a spending cap (`qa.max_usd_per_run`, default $0.50).

Typical cost for a 120–300 page book with a low-cost model: **$1.50–2.50** in total.

## 10. Troubleshooting

| Symptom | Cause and fix |
|---|---|
| Job shows **Error: health check failed … API key missing** | the stage uses a provider without a key: pick another provider in Settings, or add the key on Providers |
| "Model … temporarily suspended" in the log | provider-side outage: add **Fallbacks** for that stage; the job switches automatically |
| A model is very slow or times out | it is a "thinking" model: turn on **No thinking**, or choose another model |
| Chunks listed under **Failed chunks** | they failed every retry; press **Retry all**, or edit those paragraphs in Translation |
| "translation is not mainly Persian" on a URL-only paragraph | fixed in current versions; update (see [UPDATING.md](UPDATING.md)) |
| Chapters missing or wrong in the table of contents | the PDF has no bookmarks and unclear heading fonts. Check the chapter list in *Translation*; after updating the app, **Settings → Redo extract** re-reads the PDF with the newest rules (this resets translations of that book) |
| PDF has many blank pages | intentional: each chapter starts on the same side of the spread |
| DOCX looks different from the PDF | Word uses its own layout; fonts must be installed on the computer opening the file |
| Costs show "no price" | import or enter the model's price on **Pricing** |

Logs: **Log** tab of a book, or `work/<book>/logs/job.log`.

## Glossary of terms

| Term | Meaning |
|---|---|
| Chunk | a group of consecutive paragraphs sent in one request (never splits a paragraph) |
| Glossary | the fixed English → Persian term list for a book |
| Judge | the model that scores translation quality |
| Safe fix | a judge correction that passed the automatic checks |
| Fallback model | a backup model used when the main one is unavailable |
| Autopilot | one-click run of all steps |
