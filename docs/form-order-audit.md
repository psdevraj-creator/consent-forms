# Form-order audit

**Date:** 5 December 2026
**Question:** why does the on-screen form not follow the printed form?
**Short answer:** the screen was built as a fixed set of panels the app invented, and whole printed
sections were never imported. Both halves have to be fixed; reordering alone is not enough.

This audit was produced by the senior review pass (DeepSeek V4 Pro) and then checked against the
repository. Where the review was wrong, the correction is marked **[corrected]**.

---

## 1. The requirement

> "The webpage should be EXACTLY like the pdf — the instruction was that simple — WHY THE
> INVENTION?"

The screen must present the form's own sections, in the form's own printed order, page by page,
top to bottom, with the form's own headings verbatim. No invented headings, no functional
regrouping, no reordering. The patient-details block, the treatment-description options, the
"Where will I have treatment?" choices, "The intended benefits", the side-effect tables, the
remaining declarations, the patient's statement and the signature panels each appear where the
paper prints them.

## 2. What the code does today

- `src/app.rs:190-213` splits `statements[]` into `early` / `late` by the **first side-effect
  page**.
- `src/app.rs:404-433` renders a fixed sequence:

  ```
  SideEffectsBlock ("Side effects discussed")
  DeclarationsBlock("Statements on page 1", early)
  DetailsBlock ("Patient details and signature")
  DeclarationsBlock("Statements and choices later in this form", late)
  PrintBlock ("Print and complete")
  ```

- Neither `"Statements on page 1"` nor `"Statements and choices later in this form"` appears on
  any printed form.
- `src/app.rs:1038-1049` additionally invents a sub-heading by splitting each statement's text on
  `:` when the prefix is under 60 characters.

## 3. Evidence — printed order versus rendered order

`y` is PDF space, origin bottom-left. Top-to-bottom is therefore **page ascending, `y`
descending**.

### `breast-abemaciclib` (SACT)

| Printed section | Page | In the bundle | On screen today |
|---|---|---|---|
| Patient details (surname, names, DOB, NHS) | 1 | `fields`, page 1 | middle of the screen, after side effects |
| Hospital / consultant | 1 | `fields`, page 1 | same |
| **Name of proposed course of treatment** (6 options) | 1 | `statements[0..4]`, y 456→360 | under "Statements on page 1", after side effects |
| **Where will I have treatment?** (4 options) | 1 | **absent** | **missing** |
| **Statement of health professional** (capacity, explained) | 1 | `statements[5..6]` | after side effects |
| **The intended benefits** (4 options) | 1 | **absent** | **missing** |
| Side effects — Common / Occasional / Other risks | 2 | `side_effects[0..18]` | shown **first** |
| Declarations ("I have discussed…") | 3 | `statements[7..11]` | under "…later in this form" |
| Yes / No / Not available, protocol compliant | 3 | **absent** | **missing** |
| Written information provided (leaflets, alert card, record) | 3 | **absent** | **missing** |
| **Statement of patient** ("I have had enough time…", "I agree to the course of treatment…") | 4 | **absent** | **missing** |
| Signature / name (print) / consent date | 4 | `signature`, `fields` | middle of the screen |

Counted directly: **50 printed boxes on the form, 31 in the bundle — 19 missing.**

### Four SACT forms checked

| Form | Statements (page) | Side effects (page) |
|---|---|---|
| `breast-abemaciclib` | 0–6 → p1, 7–11 → p3 | p2 |
| `breast-ac-docetaxel` | 0–3 → p1, 4–8 → p4 | p2–p3 |
| `lymphoma-matrix` | 0–6 → p1, 7–11 → p4 | p2–p3 |
| `lung-osimertinib` | 0–4 → p1, 5–9 → p3 | p2 |

Same defect class in all four, across three page counts.

### Radiotherapy

- 26 RT bundles: `statements[]` carry `index, page, x, y, text`; `groups[]` carry
  `{heading, items}` and **no page or `y`**.
- RT has **no separate side-effects page**: its bands are interleaved with the consent statements.
  The SACT-shaped split is wrong for every RT form by construction.
- `tools/rt_statements.py:207` already computes a `group`/`label` per statement, but
  `tools/import_rt.py:179-188` discards it; the heading survives only as a `"heading: option"`
  prefix inside `text`.
- `forms/rt-breast.json` page 1: 28 printed boxes, 20 statements — **8 missing**.
- `tools/rt_statements.py:217` sorts by `(x, -y)`, confirming the top-to-bottom = `y` descending
  convention. Nothing in the UI sorts by `y` at all.

## 4. Root causes

1. **Fixed panel order with a SACT-shaped split** — `app.rs:190-213`, `app.rs:404-433`.
2. **Invented headings** — `app.rs:412`, `app.rs:429`, and the `:` split at `app.rs:1038-1049`.
3. **Headings recorded, then thrown away** — `tools/draft_form_fields.py:591-699` walks the rows
   and stops on regexes (`:138-154`, `:670-676`) but never stores the headings; RT drops the
   `group` field in `import_rt.py:179-188`.
4. **Side-effect groups carry no geometry** — `src/forms.rs:8-14` has no `page`/`y`.
5. **Whole sections never imported** — "Where will I have treatment?", "The intended benefits",
   the Yes/No row, the leaflets, and the patient's statement are outside the importer's patterns.
6. **No `y` sort anywhere**, so a naive fix could sort ascending and render every page upside
   down. The sort must be `(page asc, y desc)`.

The PDF overlay is **not** affected by reordering: `src/overlay.rs` draws each tick at
`side_effects[].page/box_y` and `statements[].page/y` using the same indexes, so the printed
positions of the ticks that do exist remain correct.

## 5. What the bundles already allow, and what is missing

**Present:** statements (page, x, y, text), side-effect ticks (page, box_x, box_y), `fields` as a
map of key → `{page,x,y,size,max_width}` **[corrected: both libraries use the same map shape, not
a list of strings]**, `signature`, `signatures`, `initials`, `stamp`, `free_text`, `headers`.

**Missing:**

1. `sections[]` — every printed heading with `{page, y, title}`.
2. `groups[].page` and `groups[].y` — where each side-effect band prints.
3. The skipped sections as tickable items with page/y (see §3).
4. Section membership per statement (SACT knows it during import; RT computes it then drops it).
5. An anchor for the patient-details block, so it lands at the top of page 1.

**Correction to the review:** it states that `details_verified` is false for all 520 SACT forms.
That is wrong — all **546** bundles carry `details_verified: true` (checked directly).

## 6. Design

1. Importer: add `sections[]`, `groups[].page/y`, restore per-statement section/group, and import
   the skipped sections as tickable statements.
2. Renderer: build one list of items tagged `(page, y, kind)` — details, statement,
   side-effect band, signature — sort by **(page asc, y desc)**, and emit the form's own heading
   when a section boundary is crossed. Page breaks are separators, not groupings.
3. Keep the regimen picker above the form and the print panel below it; they are not part of the
   form.
4. `overlay.rs` is untouched.

## 7. Verification that would have caught this

1. **Heading sequence:** extract the printed headings in order from the PDF and assert the
   rendered sequence equals it exactly, for all 546 forms. Today only ~5 forms are read by eye.
2. **Box census:** count printed boxes per form (Webding glyphs for CRUK, small rectangles for RCR)
   and assert the bundle contains every one. This is the check that was missing: `verify_boxes.py`
   only proves each bundle box lands on a printed box, never the reverse.
3. **Monotonic order test** in Rust: every bundle's items are monotonic under `(page, y desc)`.
4. **No invented headings:** assert no rendered panel title is absent from the bundle's sections.

## 8. Smallest first slice

One SACT form (`breast-abemaciclib`) and one RT form (`rt-breast`), re-imported with positioned
headings and every printed box, then rendered from the sorted list. Compare side by side with the
PDFs before touching the other 544.

## 9. Status at close

- Audit: done (this file).
- Prototype `tools/prototype_order.py`: renders the true printed order and flags boxes missing
  from the bundle (19 on `breast-abemaciclib`, 1 on `rt-breast` after matching side effects).
  **Unfinished:** boxes printed side by side share one line of text, and two-column areas merge.
- No production code has been changed to fix the order defect.
