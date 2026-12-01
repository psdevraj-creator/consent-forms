# Plan — patient details and signatures on the device

Status: **proposed**, not started. The default app stays exactly as it is: no patient data.

## Why this is a separate mode

Today the app's strongest property is that no patient data is ever entered, which is what makes
it easy to approve on a hospital PC. Nothing here changes that by default. A clinician who wants
to hand-write the details still does, exactly as now.

The new mode is opt-in, clearly labelled, and stores nothing.

## Two font sizes, on purpose

| Where | Type | Size |
|---|---|---|
| Entry fields on screen | Inter, the app's own face (`.control`) | 14 px, same as every other field |
| Text drawn into the printed PDF | Helvetica, the form's own body face | ~9.5 pt, matched per form so the print looks native |

Filling a form by hand does not make the printout look like a web page. Matching the form's
body size is what makes it read as part of the document. If the opposite is wanted — printed
text that looks like the app — that is a one-line change to the overlay, and worth deciding
explicitly.

## Phases

### 1. Data model
- Bundle gains `details`: a map of field name → printed position, produced by the importer per
  form (name, unique identifier, date of birth, hospital, consultant, special requirements).
- Bundle gains `initials`: the boxes on each page, and `signature`: the patient signature box.
- SACT bundles already carry `fields` and `signature`; the same shape is reused so one overlay
  serves both libraries.
- Rust: `FormData` gains `details` and `initials`; nothing else changes.

### 2. Importer
- `tools/rt_extract.py` (or a sibling) locates the patient block and the initials boxes using
  the same rule-based approach as the side-effect table.
- Every form's positions are proven by rendering the page with the fields drawn in, and looking
  at it — 26 forms, one at a time, as with the side-effect sweep.
- Acceptance: on every RT form the drawn name sits on its printed line, and the initials box is
  the form's own pink box.

### 3. UI
- Intro screen: a secondary link, *"Complete patient details and sign on this device"*, off by
  default.
- When on, an amber strip: **"Nothing is saved. If you close this page the details are lost.
  Print or download before you leave."**
- A panel with the fields, styled with the app's existing `.control` (Inter, 14 px), and a
  signature pad (pointer events, smoothing, clear button) plus an initials pad.
- Guard: the signature pad is disabled until at least one side effect is ticked, so a signature
  cannot predate the discussion being recorded.

### 4. PDF
- Text drawn with `Mark::Text` at the field positions; signature and initials drawn as vector
  paths converted to an image at the box size, so they stay sharp in print.
- Footer stamp added to every signed copy:
  `Signed electronically <date> · code <first 8 of SHA-256> · build <id>`
- The same two-copy printing applies, so the patient copy carries the banner as it does now.

### 5. Verification
- Extend `verify_rt.py` and the SACT checks: a signed proof must contain the text at the expected
  position, the signature box must be inside its printed area, and the hash stamp must match the
  file's own SHA-256.
- Visual check per form: tick all, type sample details, sign, render, look. Same discipline as
  the side-effect sweep.

### 6. Governance before any pilot
- One-page DPIA note in `docs/`: what is processed (patient identifiers + signature), where
  (in memory only, never persisted), lawful basis rests with the clinical team, retention is the
  printed/downloaded copy.
- Read the RCR e-consent position statement and record its position in the same doc.
- State plainly in the app: this is a *simple electronic signature*, not a qualified one, and it
  carries no independent timestamp or audit trail.

## What this deliberately does not do

- No storage of any kind (no localStorage, no IndexedDB, no cookies).
- No identity verification, no trusted timestamp, no audit trail — those require a server and
  would change both the product and its approval path.
- No automatic filling of "Site and side" or "Aim of treatment": those are clinical decisions the
  clinician should make deliberately, and get wrong most visibly if automated.

## Effort

| Phase | Estimate |
|---|---|
| Data model + importer | 1 day |
| UI (fields, pads, guards, wording) | 1 day |
| PDF drawing + hash stamp | 0.5 day |
| Verification and the visual pass over 26 forms | 1 day |
| Governance note | 0.5 day |

Roughly **3–4 working days**, most of it the per-form visual check.
