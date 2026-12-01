# Plan — patient details and signatures on the device

Status: **built and proven on radiotherapy; SACT still gated off.** The default app stays as it
was: no patient data. A clinician who chooses to can switch the details mode on.

## Why this is a separate mode

Today the app's strongest property is that no patient data is ever entered, which is what makes
it easy to approve on a hospital PC. Nothing here changes that by default. A clinician who wants
to hand-write the details still does, exactly as now.

The new mode is opt-in, labelled, and stores nothing.

## What was built (1 Dec 2026)

| Piece | Where |
|---|---|
| Bundle carries `fields`, `initials`, `signature`, `details_verified` | `tools/import_rt.py`, `src/forms.rs` |
| Details, strokes and the opt-in flag in memory only, zeroed on purge | `src/model.rs` |
| Text, pen strokes and the completion stamp drawn into the PDF | `src/overlay.rs` |
| The panel: six fields, signature pad, initials pad, guards | `src/app.rs` |
| The two pads, drawn with pointer events | `PenPad` in `src/app.rs` |

**Rulings made while building**

1. **`fields`, not a new `details` key.** SACT bundles already carried `fields` with the printed
   position of each patient line, so RT reuses that shape and one overlay serves both libraries.
2. **A `details_verified` flag per bundle.** Only forms whose patient block has been *looked at*
   get `true` (all 26 RT forms). The app hides the panel elsewhere, so no SACT form can be typed
   into until its positions are proven. SACT text positions are still unverified.
3. **Strokes are vector paths, not an embedded image.** Sharper in print, smaller in the PDF, and
   the same code path as the ticks.
4. **The code is a fingerprint of the answers, not of the file.** The stamp changes the file after
   it is built, so hashing the finished PDF would make the printed code self-contradictory. The
   code hashes the form id, every ticked index, the details and the stroke coordinates; it is
   printed under the signature and used in the download filename.
5. **The PATIENT COPY banner is now vertical, down the left edge.** A horizontal banner crossed
   the printed "Patient name / unique identifier" line on every statement page, because those
   pages have no top margin (content reaches y=819 of 842). The left margin below x=34 is empty on
   every page of every form, in both libraries.

## Two font sizes, on purpose

| Where | Type | Size |
|---|---|---|
| Entry fields on screen | Inter, the app's own face (`.control`) | 13.5 px, same as every other field |
| Text drawn into the printed PDF | Helvetica, the form's own body face | 9.5 pt on RT, the bundle's own size elsewhere, shrunk to fit the printed line |

Filling a form by hand does not make the printout look like a web page. Matching the form's
body size is what makes it read as part of the document.

## Where it prints

| Item | Position | Proven how |
|---|---|---|
| Six patient details | page 1, on each printed rule | drawn on the rendered page and looked at, all 26 RT forms |
| Signature | the "Signature:" band on the statement page | same, plus the stroke path rendered |
| Initials | the white box beside "Patient initials", every page that prints one | same |
| Completion stamp | y=46, left column of the statement page — clear of every form's text, rules and panels | measured across all 26, then looked at |

## Guarded behaviour

- The signature and initials pads stay disabled until at least one side effect is ticked, so a
  signature cannot predate the discussion being recorded.
- Turning the mode off erases what was typed and drawn.
- Switching form, changing site or purging clears details, signature and initials.
- Nothing is written to storage: no localStorage, IndexedDB, cookie or session.

## Still to do

- **SACT.** The mechanism works; the positions have not been looked at. Verify per form, then set
  `details_verified` in the SACT importer. SACT also splits the name into surname and given names,
  which needs a decision (currently only `name`-style keys are filled, so a SACT name line is left
  blank rather than guessed).
- **Governance note.** A one-page DPIA note: simple electronic signature, no trusted timestamp,
  no audit trail, in-memory only.
- **RCR e-consent position statement.** Read it and record its position in the same doc.

