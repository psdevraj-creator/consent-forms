# Screenshots for the Store listing

Partner Center asks for at least one screenshot of the app running on a desktop; the
smallest accepted is 1366 × 768. These are captured at 1440 × 900, which is comfortably
above it and is the shape the app is designed for.

Capture them from the app itself (the Electron-free desktop window or the web page, which
is the same page), with the **Basic version** and no patient details typed, so no clinical
data appears:

1. `01-choose-version.png` — the first screen with the two cards, Basic version and Full
   version.
2. `02-side-effects.png` — a form's side-effect list with a few boxes ticked.
3. `03-statements.png` — the statements and choices panel, grouped under the form's own
   headings.
4. `04-two-copies.png` — the printed PDF open in a viewer, showing the file copy and the
   PATIENT COPY copy.

To recapture them:

```powershell
python -m http.server 8099          # in site/
# then drive http://127.0.0.1:8099/consent.html with Playwright and save into this folder
```

Do not capture the Full version with details filled in: patient details, real or invented,
must not appear in the Store listing. The Basic version shows what the app does without
any of that.
