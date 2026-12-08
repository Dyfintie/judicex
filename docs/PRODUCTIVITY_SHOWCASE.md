# Productivity tools and the Mira Sen showcase

Use **Demo showcase** in the main sidebar, then **Load Mira Sen showcase**. This creates a new fictional matter and opens **Presentation**. Choose **Start walkthrough** for an eight-step demonstration using the real tools.

Adv. Mira Sen of Cedar & Finch Demo Chambers is a fictional local profile, not a separate account or verified identity. Contact: `mira.sen@example.test`. The app retains its existing single-workspace password model. No real client information is included and no messages are sent.

The populated matter contains an original invoice, a corrected invoice, a disputed-payment email, a service agreement, three timeline events, conflicting and missing evidence, a pinned notebook entry, a typed voice note, a fictional source citation, an approved client follow-up, and pending and approved draft revisions. Dates and amounts intentionally disagree so the review workflow has something to resolve. The legal source is explicitly fictional, not legal authority.

## Where to find the additions

- **Quick switch / Ctrl+K** (Cmd+K on macOS): search tools and matters; document search covers the selected matter. Enter opens the first match. Escape closes the dialog.
- **Evidence reader**: choose a draft, then a source document or linked citation. Exact citation passages are highlighted beside the draft.
- **Resume work** in the sidebar: recently opened matters, pending reviews, and drafts that still need review.
- **Undo changes**: persistent history for timeline creation/edit/deletion and notebook creation/edit/archive/deletion. A saved-change notification opens the history. Undo refuses to overwrite newer edits; undo the newer operation first. Signed-off decisions, sent messages, uploads, and arbitrary workspace actions are not reversed by this feature.
- **Notebook**: save notes/questions and exact source excerpts, pin important notes, archive and restore. Notes are shared within the password-protected local workspace, not separate per-user private accounts.
- **Compare documents**: compare two uploaded documents or versions, with highlighted word changes. Limit: 100,000 characters per document. This compares text, not visual layout or legal effect.
- **Presentation**: guided real-tool walkthrough. **Reset with a fresh demo copy** preserves the previous rehearsal and creates another complete fictional matter.
- **Review inbox**: pending draft approvals, unresolved evidence conflicts/missing evidence, and unconfirmed extracted dates, scoped to one or all matters.
- **Export brief**: open the print-ready snapshot and select **Print / save PDF**. Choose Save as PDF in the browser dialog. Includes source links, chronology, evidence, citations, open reviews, and approved revisions. Links lead to the local workspace and require its access credentials.
- **Recovery**: unsent chat text is stored per chat in this browser; selected matter and review tab survive reload. Recent matters appear on Resume work. Recovery data clears on sign-out or backup/session invalidation. Files awaiting upload and in-flight model responses are not recovered. Browser storage must be available.

## Run locally

Use the installed Python environment for this checkout:

```bash
python -c "from judicex_memory_os.web_app import create_app; create_app(db_path='review-demo.db').run(port=5054)"
```

Then open `http://127.0.0.1:5054/workspace-home`. The showcase data is created only when requested, and is saved in the selected local database. The review preview checkout is `/home/legion/Projects/judicex-review` on the current development machine.

## Validation

```bash
python -m unittest discover -s tests -p test_review_productivity.py -v
python -m unittest discover -s tests -p test_matter_review.py -v
python -m unittest discover -s tests -p test_chat_cache_series.py -v
```

Browser scripts require Playwright and Chromium and must target a disposable local database because they create fictional fixtures:

```bash
JUDICEX_REVIEW_URL=http://127.0.0.1:5054 python scripts/test_productivity_browser.py
JUDICEX_REVIEW_URL=http://127.0.0.1:5054 python scripts/test_matter_review_browser.py
```

Set `JUDICEX_BROWSER_EXECUTABLE` if using an existing Chromium binary. The productivity browser check writes a sample PDF to `/tmp/judicex-demo-brief.pdf` and a mobile screenshot to `/tmp/judicex-productivity-mobile.png`.
