# Roadmap

> **Paused — 30 Dec 2026.** Product work is paused after sign-off of the mirror prototype
> (`prototype/mirror.html`). See `docs/status-2026-12-30.md` for the current state and
> `docs/paywall-and-licensing.md` for the commercial model and the RCR/CRUK permission blocker.
> The paywall work must not start until written permission is obtained.

## Next version — what hospitals need to say yes

Two deliverables, both aimed at the same person: the trust's IT/information-governance team who
will be asked "can we use this website?".

### 1. An IT summary page

A single page, linked from the app and from the homepage, that a clinician can print or email to
their IT department. It should answer, in their language, and with evidence rather than claims:

| Their question | What the page shows |
|---|---|
| What data leaves the browser? | Nothing. No backend, no analytics, no storage. A network panel capture showing zero outbound requests while a form is filled in and printed. |
| How do we verify that? | The page's own CSP header (`default-src 'none'`), the build is open source, and the switch to disable JavaScript verification is unnecessary — the app cannot call out. |
| Where does the PDF come from? | Cancer Research UK / Royal College of Radiologists, downloaded from the national sites, unmodified except for the ticks. |
| Is it a medical device? | It reproduces the national form and draws ticks; it makes no clinical decision. State this plainly and let their team judge. |
| What about the signed-copy mode? | Not enabled by default; if used, still nothing is stored and nothing leaves the device. Simple electronic signature, no audit trail. |
| How is it maintained? | A named maintainer, the update checker, and the verification harness with its five checks. |

### 2. A downloadable package for intranet installation

For a trust that will not allow an external website. The app is already static files: a folder
they can drop on any web server.

- A zip containing `consent.html`, `consent/` (JS, WASM, CSS, fonts, and all 546 form bundles and
  PDFs), roughly 80 MB.
- A `README-INSTALL.txt` for their web team: unzip to a directory, serve as static files, the only
  requirement is that `.wasm` is served as `application/wasm`.
- A SHA-256 of the zip, published on the download page so they can verify what they received.
- The same page notes it can run from a shared drive or a USB stick with no web server at all, if
  they prefer, because there is no backend.
- Updated with each release; the version is printed in the app footer so they can confirm which
  build they installed.

### Why this matters

Several trusts block external sites outright. A small, verifiable, self-hosted package removes
that objection without changing the privacy story — the same files, served from inside.

## Parked

- Patient details and signatures on the device — see `plan-patient-details.md`.
- The two generic SACT forms (blank templates) — need the table gutter handled in the importer.
