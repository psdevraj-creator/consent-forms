# Handover

## PROJECT PAUSED — 30 Dec 2026

The project is shelved at the user's request after sign-off of the working product. The current
product is the browser **mirror prototype** at `prototype/mirror.html` (all 546 forms mirrored
page-for-page, printed order; see `docs/status-2026-12-30.md` for verification evidence and run
instructions). Do not judge the current prototype by the 5 Dec STOP note below — that note
describes the earlier Rust/Yew app in `src/`.

A paid launch is on hold pending **written permission from RCR and CRUK**; the commercial model,
architecture decisions and public licensing terms found are recorded in
`docs/paywall-and-licensing.md`. No paywall, billing or store licensing work has been built.

## STOP — the on-screen form does not follow the printed form (5 Dec 2026)

The web page is a set of panels the app invented — *Side effects discussed*, *Statements on
page 1*, *Patient details and signature*, *Statements and choices later in this form* — in that
fixed order. The paper prints a different sequence on every form, and the app ignores it. The
user's requirement is one line: **the screen must be exactly the printed form, page by page, in
the printed order, with the form's own headings and wording.** It is not, on any of the 546 forms.

Two separate failures, both proven on `breast-abemaciclib` (SACT) and `rt-breast` (RT):

1. **Order.** `src/app.rs` splits statements into `early`/`late` by *the first side-effect page*
   (`app.rs:190-213`) and renders a fixed sequence (`app.rs:404-433`). So the page-2 side effects
   appear *before* the page-1 statements, and the patient-details block lands in the middle of the
   page. The headings "Statements on page 1" and "Statements and choices later in this form" are
   invented; neither appears on any printed form.
2. **Missing content — the worse half.** Whole printed sections were never imported. On
   `breast-abemaciclib`, **19 of the 50 printed boxes are absent from the bundle**: the four
   *Where will I have treatment?* options, all four *The intended benefits* options, the
   Yes/No/Not-available row, the written-information leaflets, and the entire **Statement of
   patient** on page 4 ("I have had enough time…", "I agree to the course of treatment…"). A
   form-filler that cannot tick those cannot fill the form.

Consequence: the earlier claim in this file that "every printed checkbox is ticked" is **wrong**.
`verify_boxes.py` proves only that every box *in the bundle* lands on a printed box; it never
counted the printed boxes the bundle does not contain. The printed output for every form is
therefore incomplete as well as the screen being out of order.

**What a fix needs** (see `docs/form-order-audit.md` for the full audit):

- the importer must capture **every** printed box with its page and `y`, and the printed section
  headings with their page and `y` (`sections[]`), plus `groups[].page/y` for side-effect bands;
- the renderer must be one list sorted by **(page ascending, `y` descending — never ascending,
  or the page renders upside down)** and must emit the form's headings verbatim;
- no per-library assumptions: the 26 RT forms interleave side effects with their consent
  statements and have no separate side-effects page.

A prototype of the printed-order page exists (`tools/prototype_order.py`, output in
`target/prototype/`). It already renders the true order and flags the missing boxes in red. It is
**not** finished: boxes printed side by side still share one line of text, and two-column areas
(patient details, other risks) merge. Do not ship it.

**Do not upload `site/` as a release until this is fixed and checked page by page.**

## Start here — current state (1 Dec 2026, afternoon)

Read this before anything else. The rest of the file is history and detail.

**Finished and shipped**

- **520 CRUK SACT forms** and **26 RCR radiotherapy forms**, tick positions verified for every box
  the bundles contain: 546/546 forms render, 20 907 ticks land on a printed box. **This does not
  mean the forms are complete** — see the STOP section above: whole printed sections are missing
  from the bundles, so the screen and the printed output omit them.
- Licence, NOTICE and the privacy model are in place; repo is
  `github.com/psdevraj-creator/consent-forms` (Apache-2.0, forms excluded and attributed).
- Packaged build in `site/`; footer reads `build 2026-12-05`. Microsoft Store package built and
  proven in `store/` (see the Store section below).

**Patient details and signatures: built, and proven on all 26 radiotherapy forms**

A clinician can switch on *Complete on this device*. Six (RT) or five (SACT) typed lines, a
signature pad and — where the form prints one — an initials pad. The signature cannot be drawn
until at least one side effect is ticked. Nothing is stored; turning the mode off erases it.

| Piece | Where |
|---|---|
| position finding for RT | `tools/rt_details.py`, `rt_details_scan.py`, `rt_details_one.py` |
| bundle gains `fields`, `initials`, `signature`, `stamp`, `details_verified` | `tools/import_rt.py` |
| state (details, strokes, zeroed on drop) | `src/model.rs` |
| drawing text, pen strokes and the stamp | `src/overlay.rs` |
| the panel and the two pads | `src/app.rs` |

**Radiotherapy is signed off.** All 26 forms were looked at with real values drawn in: details on
their printed lines, signature inside the consent band, initials in the pink box, stamp clear of
the form's own printing. Proofs live in `target/signed/`, one image per form in `target/sweep/`,
made by `python tools/rt_signed_sweep.py <id>`.

**SACT is mid-sweep.** The mechanism works, but each of the 520 forms has to be looked at before
its positions are trusted. The ledger is `docs/sact-details-verified.txt` — a form is added only
after its image has been looked at.

```
python tools/sact_sweep.py --proof <id>     # draws details + signature + stamp, writes target/sact-sweep/<id>.png
python tools/sact_sweep.py --verify <id>    # record it in the ledger, after looking
python tools/sact_sweep.py --check          # how many done, and the next id
python tools/sact_sweep.py --apply          # write stamp + details_verified into the ledger's bundles
```

**Two versions, chosen on the landing page**

| Version | What is filled on screen | What is left for the pen |
|---|---|---|
| **Basic** (default) | every tick, statement and choice the form prints | patient details, signatures |
| **Full** (opt-in, behind a responsibility statement) | the same, plus patient details, signatures and initials | nothing |

Both versions run entirely in the browser and store nothing.

**Where the Full version stands**

Complete on **all 546 forms** — every bundle carries `details_verified`. Page-1 patient details,
the patient's name and identifier on later pages, the health professional's name, job title,
signature and date, the patient's signature, name and date, the initials pad and the confirmation
panel are all placed from the printed form and looked at on rendered pages. The interpreter and
witness block is deliberately left blank: it belongs to whoever is in the room, not to the
clinician's screen.

**Statements and choices (the Basic version's completeness)**

Every tickable box outside the side-effect table is now extracted for the 26 RT forms — 589 of
them — and they print in their own printed boxes. `tools/rt_statements.py` finds them; the panel
groups them under the form's own headings.

Known limitation: the *wording* of a multi-option line is approximate. The tick positions are
exact — verified against the printed boxes — but on lines that print several boxes side by side
the label can come out clipped or awkward ("Concurrent systemic Yes with anti-cancer therapy: No",
then a stray "anti-cancer therapy: No"). The page groups options under the form's own headings,
so the list is readable, but this needs one more pass before release: the reliable fix is to read
each printed line as a whole and render its options inline, rather than reconstructing labels
box by box.

**Next task, in this order**

1. **Fix the form order and the missing sections** — see the STOP section at the top and
   `docs/form-order-audit.md`. Nothing else matters until the screen follows the printed form.
2. **After that**, reserve the Store name and pack (`store/msix/build_msix.py`); the package
   itself is built and proven, but it must not be submitted while the page omits whole sections.

**Windows Store package — built and proven (5 Dec 2026)**

`store/` holds a Tauri v2 shell around the same page, an MSIX manifest, the packing
script, the full icon set (drawn from geometry by `store/assets/generate_icons.py`), the
listing text, the privacy policy and the certification notes. The shell adds only what a
packaged app cannot get from a browser tab: `show_pdf` writes the two-copy PDF into the
app's own folder and opens it in the machine's PDF viewer, `save_pdf` writes it to
Downloads under a unique name, and a `--cleanup` helper deletes the printing copy the
moment the viewer lets go of it.

Verified end to end on this machine: unpacked and as an installed MSIX — landing page,
regimen load, ticks, print (10 pages: file copy then PATIENT COPY, ticks drawn on page 2),
save, a second print with the first still open, and the cleanup after the viewer closed.
`makeappx` unpack, `signtool` verify and `Add-AppxPackage` all pass. The shell is built
with a static C runtime so it starts without the Visual C++ redistributable.

**Defect found while capturing Store screenshots — fixed (5 Dec 2026)**

The tally above "Statements and choices later in this form" counted **every** declaration
in the form while showing only that panel's total, so it read "2 of 5 confirmed" when the
two confirmed statements were on the earlier page. It now counts only the panel's own
declarations. Caught by looking at a screenshot with two ticks set; it had passed the
previous visual checks because those were done before any statement was ticked.

**SACT declaration wording — solved (5 Dec 2026)**

`tools/sact_statements.py` now re-reads every declaration from the page itself: the verified box
position anchors a rectangular region that runs from that line down to the line above the next
declaration and across the full printed width, and `extract_text` returns whole lines — no
per-word filtering, no continuation rules. The last declaration on a page stops at the next
printed heading. Applied to all 520 bundles and checked by eye on `breast-ac-docetaxel` and
`lung-erlotinib` against the rendered page; the text matches word for word. Tick positions were
untouched: `verify_boxes` still passes 546/546 with 20 907 ticks.

**Open defects found by the sweep (do not mark these forms good until fixed)**

- ~~`gynaecological-gemcitabine-8498ba` date over its label~~ — fixed: the signature line is now
  clamped so it stops before the printed date, and 59 forms of the same compact layout were
  corrected at the same time.
- **Older CRUK template family** ("HOSPITAL NAME/STAMP", "RESPONSIBLE HEALTH PROFESSIONAL",
  MALE/FEMALE): the bundle carries no `hospital` or `consultant` line for these, so the Full
  version leaves those two blank. The labels exist, so they can be added to the SACT field finder
  (`responsible health professional` → consultant, `hospital name/stamp` → hospital), then those
  forms re-imported and re-checked.

**Done: all 520 chemotherapy forms and all 26 radiotherapy forms**, recorded in
`docs/sact-details-verified.txt`. The Full version is therefore switched on for both libraries
(every bundle carries `details_verified: true`).

Two findings from the sweep so far, both benign: thirteen forms print no consultant line in the
patient block (the only "Consultant:" on them is the footer), so the app correctly offers none;
and `melanoma-skin-nivolumab-with-relatlimab` prints its patient block as underscored text, so its
bundle carries only three lines — the clinician handwrites the rest there.

Until `--apply` runs, every SACT form keeps `details_verified: false`, so the app hides the panel
and no SACT form can be typed into. That gate is deliberate: nothing is written into a form from a
position that has not been looked at.

**Two rules learned the hard way in this feature**

1. A pad's in-progress stroke must live in a ref, not in re-render state — otherwise the first
   pointer move is ignored and the pad emits a one-point stroke that draws nothing.
2. The patient-copy stamp is vertical down the left edge. A horizontal banner crossed the printed
   "Patient name / unique identifier" line on every statement page: those pages have no top
   margin (content reaches y=819 of 842). The left margin below x=34 is clear on every page of
   all 546 forms — checked, not assumed.

**Working rules for this project, non-negotiable**

1. **One form at a time.** Look at the rendered page; do not verify by arithmetic alone.
2. **Never** claim a form is correct from coordinates or counts. The worst defects in this
   project were invisible to the numbers and obvious to the eye.
3. Re-import after any change to the extractors: `python tools/import_all.py --force` (SACT) or
   `python tools/import_rt.py` (RT), then regenerate proofs and re-run the checks.
4. Nothing is written into a PDF from a position that has not been looked at on that form.

## What this is

A single-page consent-form builder in Rust/Yew compiled to WebAssembly. The clinician picks a
therapy (SACT or radiotherapy), a tumour site and a regimen; the side effects are loaded from the
national consent form; they tick what was discussed, and the app **writes those ticks into the
official PDF** and opens it for printing — two copies, the second stamped PATIENT COPY.

Patient details and hand signatures are **not** typed into the app today: they are written by hand
after printing. An opt-in mode to capture them on screen is planned, not built.

Nothing leaves the browser: no backend, no API, no analytics, no storage.


## Run it

**For a restricted machine, ship the single file:**

```powershell
python tools/bundle_single_file.py     # -> dist/DPSOncconsent.html (about 2.8 MB)
```

That one file contains the HTML, CSS, JS and the wasm (base64), so it opens by
double-click from a USB stick with **no server, no install, no Python at runtime** and no
network request of any kind. Verified from `file://`: app loads, ticking, declarations,
signature, PDF download and "Open filled form" all work.

**Or serve the normal Trunk output:**

```powershell
python tools/serve_dist.py --port 8080     # serves dist/ with the right wasm MIME type
```

A server instance was left running at <http://127.0.0.1:8080> while this was written.
Stop it with `Get-Process python | Stop-Process`.

Rebuild after changes:

```powershell
$env:Path = "$env:USERPROFILE\.cargo\bin;$env:Path"
cargo test
trunk build --release
```

`trunk serve` also works, but it rebuilds the dev profile and the CSP blocks its
autoreload websocket, so the static server above is the quicker loop.

## Verified in a browser (Playwright, release build)

- Landing → SACT → Breast → AC-Docetaxel loads 29 side effects in the form's own
  three headings, tally "0 of 29 ticked".
- Ticking three items updates the tally, reveals a note box per ticked row, and
  "Still blank: …" updates as fields are filled.
- The **Health professional statement** block lists the form's own declarations
  (2 on CRUK page 1, 5 on CRUK page 4, 3 on RCR), tickable, with a "3 of 7 confirmed"
  tally; each tick prints beside the matching statement.
- Rendered-pixel check of the filled PDF confirms each page gained ink: page 1 +1850
  (details and two declarations), page 2 +1510 (side-effect boxes and ticks), page 3 +324,
  page 4 +350 (declaration and notes), page 5 +952 (signature), page 6 unchanged.
- NHS number checksum and date-of-birth age hints appear as you type.
- Signature: pointer strokes register (2 SVG paths, 915 painted pixels), the Email button
  unlocks only once a stroke exists.
- **Open filled form** opens the filled PDF in a new tab (blob URL).
- **Email PDF copy** downloads `DPSOncconsent-ac-docetaxel-2026-10-26-v4.pdf` and opens
  the mail client with subject and body prefilled.
- Preview pane removed: the form opens with **Open filled form**, in a new tab. Ticks and
  declarations are drawn as ticks only — no boxes, no per-row note fields — on the text
  baseline, over the form's own bullet. Measured on the Temozolomide form: four ticks all
  at x = 60–69 pt with **0.0 pt spread**, 8 pt tall.
- The free-text box only appears for forms that actually have a free-text area on the
  paper form; the RCR forms say so explicitly instead of offering a field that goes nowhere.
- Rendered-pixel check of the filled PDF vs the original: page 1 +1530 dark pixels
  (patient details), page 2 +1638 (checkboxes and ticks), page 3 +324, page 4 +874
  (free text), page 5 +948 (signature), page 6 unchanged.

## How the filling works

| Piece | Where |
|---|---|
| Original PDFs, compiled in | `sources/pdf/*.pdf` via `include_bytes!` in `src/overlay.rs` |
| **Per-form coordinate files** | `assets/form_fields/<id>.json` — one per form, no shared rules |
| Drafter for those files | `tools/draft_form_fields.py` |
| Overlay engine | `src/overlay.rs` (lopdf content streams) |
| Open / email | `src/email.rs` |

Coordinates are deliberately per form. The tick **x belongs to a column**, not to each
item, so every tick on a page shares one gutter; the drafter checks that gutter against
every word on the page and pulls it left until nothing collides. A unit test
(`no_tick_can_reach_the_text`) then asserts, for all eight forms, that no tick's right edge
comes within 1 pt of the printed text.

The map is built by locating printed labels ("Date of birth:", "Patient's signature:")
with pdfplumber and writing on the printed rule beside them. Ticks are located by matching
the first few words of each side effect.

Two PDF quirks cost real time and are worth remembering:

1. **Pages 2–6 of every CRUK form leave an unbalanced `q` in their content stream**, so
   anything appended inherits a leftover clip and vanishes. The fix is to emit several
   `Q` operators before drawing — see `operations_for`.
2. **Resources are a mix of direct and indirect objects.** Appending a `/Fapp` entry to
   the existing dictionary works on some pages and not others; rebuilding the resources
   as owned dictionaries (`ensure_font`) works everywhere.

## Known approximations

- **CRUK page 1 is narrow.** The patient block is a right-hand column with ~60–140 pt
  cells, so values are written at 6.8–8 pt. The full name goes on the "first name(s)"
  rule; the surname cell is left blank.
- **RCR forms have no "other risks" area**, so free text is written above the signature.
- **The margin checkboxes are ours, not theirs.** Every side effect gets an 8 pt box in
  the margin; only discussed ones are ticked. CRUK and RCR print bullets, not boxes.
- **11 items in the LDR brachytherapy form get no box** (long items wrap and the
  first-four-words match fails). Everything else matched.
- **No dual-copy PDF.** The form is A4 and lays itself out; two copies are the print
  dialog's job. The old labelled "record copy / patient copy" pages were removed when the
  real form became the output.
- **Email cannot attach automatically.** `mailto:` has no attachment mechanism, so the
  PDF is saved to Downloads and the mail client opens for the clinician to attach it.

## Data and provenance

8 forms, 246 side effects, transcribed by hand from the PDFs into
`sources/content.json` and merged with URL/SHA-256/version by `tools/build_dataset.py`.

To update a form: `python tools/fetch_forms.py --force`, read `sources/clean/<id>.txt`,
edit `sources/content.json`, `python tools/build_dataset.py`,
`python tools/build_form_maps.py`, then `cargo test`.

## Not done

- Not committed to git (working agreement: no commits without asking).
- No automated test for the browser flow — the Playwright pass above was run by hand.
- The print CSS now hides the app and prints a one-line instruction, because printing the
  app would no longer produce the form.

## Update — 27 Oct 2026, late

**Chemotherapy only.** All four radiotherapy forms are out of the app: `build_dataset.py`
filters on `therapy == "sact"`, and the app skips the landing screen when one library is
present. Their PDFs, coordinate files and content stay on disk; delete the filter to
bring them back.

**Single-file delivery.** `python tools/bundle_single_file.py` writes
`dist/DPSOncconsent.html` (~2.8 MB): HTML, CSS, JS and the wasm base64-encoded, with
`connect-src 'none'`. Verified from `file://` — it opens by double-click with no server,
no install and no Python, and the PDF still downloads with the expected name.

**Ticks now sit inside the form's own checkbox.** The CRUK "checkbox" is not a vector
rectangle, it is a symbol-font glyph at the start of each line (11 pt wide at x = 48).
The drafter now anchors on that glyph and centres the tick in it:

| Form | Side effects | Ticks placed in the printed box |
|---|---|---|
| AC-Docetaxel | 29 | 29 |
| EC (Epirubicin-Cyclophosphamide) | 23 | 23 |
| Temozolomide | 30 | 30 |
| Docetaxel with Prednisolone | 27 | 27 |

Two bugs found on the way, both now fixed: rows were being grouped across the full page
width, so the last item in the left column merged with the footer ("Continue on to the next
page"); and an item's fallback match could steal a line that a later item needed, so the
exact pass now runs over every item before any fallback runs.

## Update — 30 Oct 2026 — library complete and proven

**520 forms**, served on demand. Five independent checks, all green:

| Check | Tool | Result |
|---|---|---|
| structure, wording, position | `verify_forms.py` | 520 / 520 |
| every tick sits on a printed checkbox | `verify_boxes.py` | 18 748 ticks, 520 / 520 |
| every printed checkbox is ticked | `verify_all_ticked.py` | 13 871 boxes, 520 / 520 |
| ink lands inside the box, nothing stray | `verify_renders.py` | 520 / 520 |
| word-for-word coverage | `verify_coverage.py` | 98.6 % |

`verify_all_ticked` is the mechanical form of the eye test: the proofs tick every side effect, so
any printed box left empty means a side effect the app does not know about. Run it before every
release — it is what caught a stray full stop being read as a checkbox.

**Statement extraction on the legacy forms.** Fifteen older forms print the declaration on one
line and its box on the next, and print a ✓ inside the prose ("CURATIVE ✓ to give you the best
possible chance"). Both were being read as declarations, producing four phantom rows per form.
`build_statements()` now ignores inline tick marks, attaches a box on the following line to the
sentence above it, stops at "Where the treatment will be given", and reads vector boxes as boxes
rather than dropping the first word of the line.

**Declarations were cut at the first line.** Every declaration wraps over three or four printed
lines, and only the line carrying the checkbox was being captured, so the app showed
"I have discussed the intended benefit and risks" and stopped. A declaration is now taken as the
block of lines that runs from its box to the next box, staying in the same column — the words
are complete, and the number of declarations per form is unchanged.

**Upload.** `site/consent.html` plus the whole `site/consent/` folder (77 MB, 520 bundles and
520 PDFs). Nothing else changes on the server.


**All CRUK SACT forms imported.** 517 bundles + PDFs (about 75 MB) served on demand from
`consent/forms/<id>.{json,pdf}`; nothing is embedded in the wasm.

**Keyword search.** A `Search` panel under the regimen picker matches drug names, regimen
names and tumour sites. Every result is labelled `filed under <site>` and clicking one sets
both the tumour-site and regimen selectors, so a search jumps straight to the form.

**Three extraction bugs, all found by the verifier rather than by eye:**

1. **Two-letter words were being deleted.** The printed checkbox extracts as the letter `c`,
   so the drafter treated *any* word of two characters or fewer at the start of a line as a
   tick box and dropped it. "of", "to", "by", "in", "or", "if" vanished from the side-effect
   text — 500+ losses in the first 40 forms. The test now requires the token to contain no
   letter or digit once the `c` is removed.
2. **Wrapped lines became phantom side effects.** A continuation line starting with a glyph
   ("nurse.", "temporary.)") was promoted to its own entry; it now folds into the previous
   side effect.
3. **A section could swallow the document.** One form produced 380 items from a lost heading;
   sections now cap at 60 entries and stop at the next heading.

**The importer resumes.** `import_all.py` skips any bundle already on disk unless `--force`
is passed, so a fix to the drafter silently applies to *new* forms only. After changing
`draft_form_fields.py`, delete `forms/*.json` (the PDF cache under `forms/*.pdf` and
`sources/forms/` is kept) before re-running, or the new code never touches old bundles.

## Update — 1 Dec 2026 — patient details, field positions

Half-built feature, tracked here so it resumes cleanly. The plan is `docs/plan-patient-details.md`;
what exists is the **position finding**, not the writing of text.

| Tool | Purpose |
|---|---|
| `tools/rt_details.py` | locates the six patient fields on page 1 (label → the rule under it) |
| `tools/rt_details_one.py` | draws those fields and the initials box on every page of one form, to be looked at |
| `tools/rt_details_scan.py` | the initials writing box in the bottom-right corner |

Two faults were found by looking, both fixed: the detector first boxed the pink **"Patient
initials" label** rather than the white writing area beside it; then on the statement page it
boxed the whole consent **panel**, because there the writing area is filled white and a fill test
is useless. It now takes the rightmost small rectangle in that corner.

**Verified field positions (page 1, looked at):** rt-anal, rt-benign-skin-cancer, rt-bladder,
rt-brachytherapy, rt-brain-tumours, rt-gynaecologic-ebrt, rt-gynaecologic-vaginal-vault.

**Verified initials box:** rt-anal (pages 2–4), rt-benign-skin-cancer (page 2).

**Still to check:** the remaining 19 forms' page 1, and the initials box wherever a form prints one.

**Not built:** drawing the values and the signature into the PDF, the on-screen pads, the hash
stamp. Deliberately after the positions are proven on all 26.

## Update — 1 Dec 2026 — radiotherapy added

The Royal College of Radiologists' national site-specific radiotherapy forms are now in the app
alongside the CRUK SACT library: **26 English forms** (Welsh editions and the project documents —
implementation report, acknowledgements, summary letter — are deliberately excluded). The landing
screen now asks "Which consent are you taking?" and offers both libraries; 520 SACT + 26 RT.

**A different layout, a different reader.** `tools/rt_extract.py` handles two RCR layouts:

- **list** (21 forms): band label at x≈40, checkbox at x≈141, wording at x≈155. Read like the
  CRUK forms, with the band as the group heading.
- **matrix** (5 forms: brain, lymphoma, palliative, sarcoma ×2): one symptom per row and four or
  five frequency columns, each with its own box. Rows are found from the table's rules, subdivided
  by box rows when a rule spans a group; wording is the text between them.

`tools/import_rt.py` writes the same bundle shape as SACT, so the same overlay, the same two-copy
print and the same PATIENT COPY banner apply unchanged.

**Verification** (`tools/verify_rt.py`): 1 623 side effects, 1 623 ticks, 1 644 printed boxes,
26/26 pass. Boxes in blank write-in rows are exempt — the form prints them for handwriting and
there is no symptom beside them. `verify_renders.py` passes 546/546 across both libraries.

**Three defects the visual pass found, none of which the numbers caught:**

1. A blank write-in row was being ticked on the palliative form, because the table's closing line
   ("I confirm that I have had the above side-effects explained") was captured as a symptom.
2. The last row on sarcoma-cap page 4 ("Oesophageal stricture…") had **five unticked boxes** — it
   sat below a footer cut-off set too high.
3. Items and ticks were numbered in different orders on matrix forms (items grouped by heading,
   ticks in page order), so tick *n* was on a different box from item *n*. The app pairs them by
   index, so this would have printed ticks under the wrong wording.

**Visual pass, one form at a time, all boxes ticked in the proof:** all 26 forms checked on
every side-effect page. Clean, after the three fixes above.

## Update — 30 Oct 2026, evening — why the ticks were invisible

Two hospital PCs printed blank forms while a home PC printed ticks. Both engines available here
(PDFium, MuPDF) drew every tick, so the fault was in how the PDF was written, not in the data.

1. **Popping an empty graphics stack.** The overlay always emitted eight `Q` operators before
   drawing, on the assumption that CRUK pages leave that many states open. Measured, most pages
   leave none or one; the rest were being popped from an empty stack, which is invalid and which
   a strict reader may answer by ignoring everything that follows. The count is now computed
   per page (`open_states()`), so the proof's balance matches its source exactly.
2. **Fill colour set, stroke colour not.** Ticks are stroked (`S`), so they take the stroke
   colour; the code set only `g` (fill). A page that left a pale stroke colour active drew a
   pale — effectively invisible — tick. Both `g` and `G` are now set to black.

`tools/check_gstate.py` reports the `q`/`Q` balance of a page, and
`tools/verify_second_engine.py` renders the same proof with MuPDF as well as PDFium: a PDF only
one engine can draw is now caught here rather than in clinic.

**Print interface.** One primary action — "Print both copies" — with a quiet link underneath,
"Save a copy to this computer instead". When the blank-form option is on the button says so
("Print blank copies — no ticks"). The notice after printing states what was printed ("19 side
effects and 0 declarations ticked"), and the app refuses to open a PDF that came out smaller
than the form itself, which is the signature of nothing having been drawn.

**Build stamp.** The page footer shows `build YYYY-MM-DDx`. When two machines behave
differently, compare that line first: a cached `consent.html` is the usual cause.

**Generic (blank) forms — not included yet.** CRUK publishes two generic forms (Generic SACT,
Generic checkpoint inhibitor immunotherapy) alongside the regimen library. They are a two-column
*table* laid out at x ≈ 50 and x ≈ 220, both left of the page midline, so the column splitter
merges the two columns into one nonsense row. `page_rows()` now takes `split_x`, and
`extract_side_effects()`/`build_statements()` pass it through, so the groundwork is in; what is
missing is choosing the gutter per page and adding the two entries to the import list
(`SKIP_TITLE` no longer excludes them).


**Verification harness** — four independent checks, because each catches a different fault:
| Check | Tool | What it proves |
|---|---|---|
| A structure | `tools/verify_forms.py` | groups, one tick per side effect, indexes, statements |
| B fidelity | `tools/verify_forms.py` | every item is verbatim in the PDF; every printed bullet is in the bundle; no duplicates; no mangled characters |
| C position | `tools/verify_forms.py` | each tick lies on the row whose wording is that side effect's |
| D render | `tools/verify_renders.py` | the ink actually lands inside the printed box (pixel proof per tick) |
| E box exists | `tools/verify_boxes.py` | a checkbox is really printed at that exact coordinate — a tick on blank paper fails |
| F human eyes | `tools/contact_sheets.py` | every form's side-effect page on a contact sheet, for review by a person |

**Bullet characters.** A bullet that marks a sub-item inside a wrapped line extracts as "•"
and used to land mid-sentence: "unwell (even with a • normal temperature)". `clean_text()`
in `import_all.py` now drops it, and `tools/clean_bundles.py` repairs bundles written before
that fix without re-parsing the PDFs.

**Two-column pages and the verifier.** The position check compared a tick against the
nearest row on the page, which on a two-column page can be the *other* column's row at
almost the same height — a correct tick was reported as being on the wrong line. The
comparison is now restricted to the tick's own column.

**Vector checkboxes.** A handful of older forms draw the tick box as a small square instead
of using the symbol font (Bexarotene, Interferon alfa-2a). Rows without a glyph now take the
nearest small square to their left, level with the wording. `page_rows()` is the single
source of truth: `import_all.py`, `draft_form_fields.py` and `verify_forms.py` all call it.

**Print a blank form.** A checkbox on the landing screen (and again in the print panel)
prints the form with nothing drawn on it — `document::build_blank_with_patient_copy()` returns
the original bytes untouched and stamps the second copy. Two unit tests hold it: the blank
print must equal the original byte for byte, and must still produce two copies.

**Keyword search.** A `Search` panel under the regimen picker matches drug names, regimen
names and tumour sites; every result is labelled `filed under <site>` and opening one sets
both selectors.

**Library: 519 forms.** Four regimens that the first import dropped are back — Bexarotene,
Interferon alfa-2a, Ipilimumab and Ipilimumab-Nivolumab — after two further template
discoveries: some older forms draw the tick box as a *vector square* rather than a symbol
glyph, and the immunotherapy forms list side effects under a single lead-in ("You may have
one or more of the side effects listed") instead of the usual three headings. Two documents
remain out on purpose: `open-to-read-faqs-in-this-document` is a FAQ page, not a consent
form, and `children-and-young-people-all-in-...` is an index of children's forms rather than
a single regimen.

**Targeted re-import.** `python tools/import_all.py --only <id fragment>` re-imports just the
matching forms and merges them into the existing catalogue, so a single fix no longer costs a
90-minute full pass.

**The bug only the eye found (30 Oct).** Looking at rendered pages — not just the pixel diff —
showed side effects missing from the right-hand column of two-column forms. Rows are read
column by column, so the left column's footer ("To be retained in patient notes", "Checked by
…") arrived *before* the right column's text; it was treated as the end of the section and
everything printed to its right was dropped, silently. Every automated check shared that blind
spot, because they all walked the same row order. Rows in the bottom 95 pt of a page are now
ignored as page furniture, in both the importer and the verifier. Only a human — or a vision
pass over rendered pages — catches a fault that the model of the document itself gets wrong.


