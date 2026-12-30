# Page check — first consent form, web page against the paper

**Form:** `advanced-systemic-mastocytosis-avapritinib` — "Patient agreement to systemic anti-cancer
therapy (SACT) — Avapritinib", Cancer Research UK, 5 pages (the first form in the library).
**Date:** 24 December 2026
**Checked by:** Gemini 4 Hydrogen (vision), one page at a time, paper page against web page.

This is the web-form mirror: a normal web page with sections, check boxes, text fields, signature
pads, a "Tick all side effects" button and yes/no radios — mirroring the printed form's own
sections, headings, wording and order. (The earlier PDF-canvas prototype was rejected: the tool is
a web form that then writes onto the PDF, not a PDF viewer.)

## What was built

- `prototype/mirror.html?id=<form-id>` — renders one form as a web page, page by page.
- `tools/mirror_page.py` — reads the printed PDF page by page and emits the web page's content:
  headings, paragraphs, tick boxes (with the wording printed beside each box), choice rows,
  write-in fields and signature areas, in the paper's reading order (left column, then right
  column on two-column areas; the paper's own footer columns kept separate).
- `prototype/data/<id>.mirror.json` — the content model for this form.

Open it (serve the repository root on 8096):

```
python -m http.server 8096 --bind 127.0.0.1
http://127.0.0.1:8096/prototype/mirror.html?id=advanced-systemic-mastocytosis-avapritinib
```

Screenshots and the paper renders used for the check:
`target/page-check/advanced-systemic-mastocytosis-avapritinib/` (`paper-pN.png`, `web-pN.png`).

## What the web page contains (counts)

| Page | Sections | Printed tick boxes | Web check boxes | Write-in fields / pads |
|---|---|---|---|---|
| 1 | Title/regimen; Hospital/NHS Trust/NHS Board; Responsible consultant; Patient details; Name of proposed course of treatment; Where will I have treatment?; Statement of health professional; The intended benefits | 12 (11 empty + 1 pre-ticked instruction) | 12 | Hospital (textarea); Name; Job title; surname/family name; first name(s); date of birth; NHS number; special requirements; Other: |
| 2 | Statement of health professional; Common side effects (6); Occasional side effects (11); Other risks (8) | 25 | 25 | — ("Tick all side effects" button) |
| 3 | Statement of health professional; Any other risks and information; 5 statements; Protocol compliant (Yes/No/Not available); written information (4); Health professional details; Statement of interpreter | 12 | 12 | Any other risks (textarea); please write details; If No reason; Other, please state; interpreter booking reference; 4 health-professional fields (Signed pad, Date, Name, Job title); 4 interpreter fields (Signed pad, Date, Name, Job title) |
| 4 | Statement of patient; 2 statements; witness block; Copy accepted by patient (yes/no); Confirmation of consent; Important notes; Further information for patients; Contact details | 4 | 4 | Patient signature pad, Name, Date; witness signature pad, Name, Date; Contact details (textarea); Confirmation Signed pad, Date, Name, Job title; Important notes Signed pad, Date; yes/no radios |
| 5 | Guidance for health professionals (text only) | 0 | 0 | — |
| **Total** | | **52 empty + 1 pre-ticked** | **52** | |

The old `forms/<id>.json` bundle carried only 35 of the 52 printed boxes. The 17 it lacked — all
present on the web page because they are read from the PDF itself:

- Page 1: Outpatient, Day unit/case, Inpatient, Other: (Where will I have treatment?); Prolong
  survival; Disease control … (The intended benefits)
- Page 3: Yes, No, Not available; Information leaflet for Avapritinib; 24 hour alert card …; SACT
  treatment record …; Other, please state:
- Page 4: "I have had enough time…"; "I agree to the course of treatment…"; "See also advance
  decision to refuse treatment"; "Patient has withdrawn consent…"

## Hydrogen check

Each page was checked separately: the Hydrogen reviewer was given the paper page render and the
web page screenshot and asked to report section order, tick boxes (count and wording), fill-in
areas, wording differences, and a PASS/FAIL.

### Round 1 — three pages failed, on real defects

| Page | Verdict | Defects found |
|---|---|---|
| 1 | FAIL | Missing input under "Hospital/NHS Trust/NHS Board:"; web page put Patient details before the hospital/consultant (paper reads left column first, then the patient-details box); trailing colons dropped on field labels and "Other:"; footer columns run together |
| 2 | PASS | (minor) stray space before a full stop in Occasional item 11 |
| 3 | FAIL | Missing write-in under "Any other risks and information:"; trailing colons dropped; "Interpreter booking reference (if applicable):" had no input |
| 4 | FAIL | Missing write-in under "Contact details (if patient wishes to discuss options later):"; footer columns run together; four info paragraphs merged |
| 5 | FAIL | "Patient identifier/label" inserted mid-sentence; footer columns run together |

### Fixes applied

- Paper reading order: left column first, then right (title → hospital → consultant → patient
  details on page 1).
- A bare printed rule under a heading now becomes a write-in field named by that heading
  (Hospital/NHS Trust/NHS Board; Any other risks and information; Contact details).
- A label ending in a colon with no rule ("Interpreter booking reference (if applicable):")
  becomes a field.
- Trailing colons kept on field labels and on write-in options ("Other:").
- Footer read as its own two columns, kept separate.
- Wrapped lines rejoined: hyphenated words put back together, no space before `.,;`.
- "Patient identifier/label" kept at the top as a note.
- Paragraphs no longer merge across column or stream boundaries.

### Round 2 — all pages pass

| Page | Paper vs web content | Tick boxes | Fill-in areas | Hydrogen verdict |
|---|---|---|---|---|
| 1 | identical order and wording | 12 / 12, all labels verbatim | all present in place | **PASS** |
| 2 | identical; 3 groups, 25 side effects | 25 / 25, verbatim | — | **PASS** (after the full-stop fix) |
| 3 | identical order and wording | 12 / 12, verbatim | all present in place | **PASS** |
| 4 | identical order and wording | 4 / 4, verbatim | all present in place | **PASS** |
| 5 | all 7 headings and text, left then right column | none on paper, none added | — | **PASS** |

## Round 3 — print through the source PDF, and page fixes (24 Dec 2026)

**Page fixes (from the user's screenshots)**
- Blue bar: `Stays in this browser · erased when you close the page · nothing sent` (short version, agreed);
  and the reminder `Nothing is saved — print before you leave` appears once a detail
  field is typed in or a signature is drawn.
- "Tick all side effects" is now a state-showing toggle: empty (none), partly marked
  (some), ticked (all 25); its label never changes. Checked via the browser: 0 → one box →
  indeterminate; toggle → 25 checked; toggle again → 0 checked.
- Detail fields (Hospital, consultant, patient details, HP details, interpreter,
  signatures) are each a separate lined box with a light blue-grey tint and left accent,
  distinct from the white tick rows.

**Printing — the data goes onto the real source PDF**
`prototype/print.js` (pdf-lib) builds one PDF from the publisher's own `forms/<id>.pdf`:

- Ticked boxes → the same three-point pen tick the last version drew (1.1 pt stroke), placed
  at the printed box centre for every ticked box (all 52 boxes, not just the old bundle's 35).
- Typed details → drawn on the printed write-in line for that field (positions captured
  from the PDF's own underscore rules when the page is read).
- Drawn signatures → the canvas strokes cropped to the ink and scaled to fill the printed
  signature line (up to 24 pt tall, pen proportions kept; the first attempt scaled the
  whole pad and came out tiny — fixed 24 Dec 2026).
- Write-ins ("Other:", "Other, please state:") → drawn on their printed rules.
- Copy 1 = source PDF + answers. Copy 2 = the same, plus the last version's vertical
  outlined stamp **PATIENT COPY - FOR YOUR REFERENCE** down the left edge (box x 7–34 pt,
  centred, Helvetica-Bold 10 pt, rotated bottom-to-top), on every page.
- Both copies are merged into one PDF: pages 1–5 (file copy) then pages 6–10 (patient copy).

Test: `target/page-check/print-test.cjs` fills the page like a clinician (patient details,
consultant, hospital, 35 ticked boxes incl. all 25 side effects, HP details + signature,
patient signature, confirmation of consent, contact details) and saves
`target/print-test/printed.pdf` (10 pages, 237 KB).

**Hydrogen checks on the printed PDF — all PASS**

| Check | Result |
|---|---|
| Copy 1 page 1 vs blank page 1 | PASS — source PDF unchanged; the 4 ticks in the right boxes; all 8 typed entries on their correct lines |
| Copy 1 page 3 vs blank page 3 | PASS — 3 ticks in the right boxes; "No known drug allergies", "Discussed fertility", "Reason: not applicable" on their lines; HP Signed squiggle, Date, Name, Job title on their lines; interpreter block blank |
| Copy 1 page 4 vs blank page 4 | PASS — 3 ticks; patient signature, Name, Date, confirmation fields and contact details on their lines; witness and Important-notes Signed/Date left blank |
| Copy 2 page 1 vs copy 1 page 1 | PASS — copy 2 identical plus the vertical left-edge PATIENT COPY mark; mark absent from copy 1; covers no wording |

Programmatic check: pages 1–5 contain no "PATIENT COPY" text; pages 6–10 all do.

## Notes and limits

- This is a prototype page for review (`prototype/`), not yet the Yew app (`src/`). The
  print drawing is done in the prototype in browser JavaScript (pdf-lib); in the app it
  belongs in the existing Rust `overlay.rs`/`document.rs` path, which already draws ticks,
  text, signatures and the same patient-copy stamp with lopdf.
- The page model and field positions are read from the PDF automatically for the CRUK SACT
  layout. Only this first form has been built and checked; the other 519 SACT forms and the
  26 radiotherapy forms are not done.
- Not printed for now: the interpreter booking reference (no printed rule on the paper);
  the "Copy accepted by patient: yes / no (please circle)" choice is a web radio, not
  marked on the PDF; the CRUK logo is not shown on the web page (the PDF has it).
- Layout-only differences Hydrogen accepted: page 5 bullet/numbered lists render inline;
  Other risks item 1's two sub-bullets render inline.
- Nothing committed yet.
