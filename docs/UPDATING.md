# Updating Guide

How to update the application, and how to update models, prices and translations of books
you have already done.

- [1. Before you update](#1-before-you-update)
- [2. Update the application](#2-update-the-application)
- [3. After updating](#3-after-updating)
- [4. Roll back](#4-roll-back)
- [5. Updating models, prices and providers](#5-updating-models-prices-and-providers)
- [6. Updating a finished book](#6-updating-a-finished-book)
- [7. For developers: making a release](#7-for-developers-making-a-release)

---

## 1. Before you update

1. **Let running jobs finish, or press Pause** on each running book. (A job interrupted by an
   update resumes on the next start, but pausing first is cleaner.)
2. **Back up your data** (see [DEPLOYMENT.md → back up](DEPLOYMENT.md#where-data-lives-and-what-to-back-up)):

   ```powershell
   Compress-Archive -Path original, work, .env, providers.local.yaml -DestinationPath "backup-$(Get-Date -Format yyyy-MM-dd).zip"
   ```
3. Read the [CHANGELOG](../CHANGELOG.md) for anything marked **Action needed**.

Your data is never in git (`original/`, `work/`, `output/`, `.env`, `providers.local.yaml` are
ignored), so `git pull` does not touch it.

## 2. Update the application

### Windows

Stop the app (`Ctrl+C` in its window), then:

```powershell
git pull
```
```powershell
python -m pip install -r requirements.txt
```
```powershell
cd ui; npm ci; npm run build; cd ..
```
```powershell
.\run.ps1
```

`npm run build` rebuilds the web interface into `translator/web/dist`. Skip it if nothing under
`ui/` changed (`git diff --stat HEAD@{1} -- ui` shows that).

### Linux server

```bash
cd /opt/book-translate/app
sudo -u translator git pull
sudo -u translator .venv/bin/pip install -r requirements.txt
sudo -u translator bash -c "cd ui && npm ci && npm run build"
sudo systemctl restart book-translate
```

If Playwright was upgraded, also run `sudo -u translator .venv/bin/python -m playwright install chromium`.

### Docker

```bash
git pull && docker build -t book-translate . && docker rm -f book-translate
```

then the same `docker run` command as in [DEPLOYMENT.md](DEPLOYMENT.md#c-docker-example).

## 3. After updating

1. Open the app; interrupted jobs resume by themselves.
2. Open one book → **Steps → Health check**: everything should be green.
3. Optional: `python -m pytest tests` (14 tests, no API calls, about 10 seconds).

**Data compatibility.** Each book's `state.db` is upgraded automatically: new tables are created
when the app opens it, and existing translations, edits, glossaries and scores are kept. An
update never re-translates anything by itself.

**Do I need to redo anything?** Only if the changelog says an improvement applies to a stage you
want re-run:

| Improvement in | To apply it to an existing book |
|---|---|
| PDF extraction | **Settings → Redo extract** (resets that book's translations: costs a full run) |
| Translation or review prompts | **Settings → Redo translate** or **Redo review** (costs tokens) |
| Quality check | **Quality → Run check** (cheap) |
| Typesetting (layout, fonts, glossary pages) | **Steps → Typeset** (free, no model calls) |

## 4. Roll back

```powershell
git log --oneline -10
```
```powershell
git checkout <previous-commit-or-tag>
```

then repeat the install and build steps of [section 2](#2-update-the-application). If a newer
version changed a book's data in a way the older one does not understand, restore that book's
`work/<book>/` folder from your backup. Return to the latest version with `git checkout main`.

## 5. Updating models, prices and providers

No application update is needed for any of these; they are settings.

| Task | Where |
|---|---|
| Change the default models for new books | `config.yaml → stages` |
| Change models for one book | book → **Settings → Models** → **Save settings** |
| Add backup models | **Fallbacks** field per stage (used automatically if the main model is unavailable) |
| Refresh prices | **Pricing → Import prices** (re-run whenever your provider changes prices) |
| Add or change a provider, rotate an API key | **Providers → Edit** (leave the key empty to keep the current one) |
| Change quality-check sample or cap | `config.yaml → qa.sample_rate`, `qa.max_usd_per_run` |

After changing `config.yaml`, restart the app. Changes made in the web interface apply immediately.

## 6. Updating a finished book

| You want to | Do this |
|---|---|
| Fix a few paragraphs | **Translation** → Edit → then **Steps → Typeset** |
| Change a term everywhere | **Glossary** → edit → **Save**; then **Settings → Redo review** to apply it in the text, and **Steps → Typeset** |
| Improve weak paragraphs | **Quality → Run check** → **Apply all safe fixes** or **Re-translate** → **Steps → Typeset** |
| Change title page or translator name | **Settings → Title page** → **Save** → **Steps → Typeset** |
| Change page size or fonts | `config.yaml → render` → restart → **Steps → Typeset** |
| Re-translate with a better model | **Settings → Models** → Save → **Redo translate** (also redoes the review) → **Translate whole book** |

Manual edits survive **Redo translate**, **Redo review** and every quality-check action; they always win over model output. **Redo extract** is the exception: it re-reads the PDF and deletes all of that book's translations and edits.

## 7. For developers: making a release

1. Make the change on a branch.
2. Run the checks:

   ```powershell
   python -m pytest tests
   ```
   ```powershell
   cd ui; npx tsc -b; npm run build; cd ..
   ```
3. If the change affects existing books, describe what users must do in `CHANGELOG.md` under
   **Action needed** (for example "Redo extract to get the new chapter detection").
4. Update the version in `CHANGELOG.md` and `ui/package.json`, commit, merge to `main`, and tag:

   ```powershell
   git tag -a v1.1.0 -m "v1.1.0"
   ```
   ```powershell
   git push origin main --tags
   ```

Database changes must stay backward compatible: add tables or columns with
`CREATE TABLE IF NOT EXISTS` / guarded `ALTER TABLE`, never rename or drop existing ones, so
`state.db` files from older versions keep working.
