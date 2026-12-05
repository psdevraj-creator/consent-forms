"""Write the IT-facing page and the intranet package into the upload folder.

    site/it/index.html                          the page an IT department is pointed at
    site/it/consent-forms-intranet-<build>.zip  the whole app, ready to drop on a static server
    site/it/SHA256SUMS.txt                      the zip's checksum, so they can prove it arrived

Run after `python tools/package_site.py`:

    trunk build --release
    python tools/package_site.py
    python tools/build_it_page.py
"""

from __future__ import annotations

import hashlib
import html
import pathlib
import re
import zipfile
from datetime import UTC, datetime

ROOT = pathlib.Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
IT = SITE / "it"
MAIN_RS = ROOT / "src" / "main.rs"

# Where this page lives once uploaded, so IT can come back to it for a newer build.
PUBLIC_IT_URL = "https://www.dpsoncology.com/consent/it/"


def build_id() -> str:
    text = MAIN_RS.read_text(encoding="utf-8")
    match = re.search(r'BUILD: &str = "([^"]+)"', text)
    return match.group(1) if match else "unknown"


PAGE = """<!DOCTYPE html>
<html lang="en-GB">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Consent forms — information for IT departments</title>
<style>
  :root {
    --ink: #0b2537;
    --ink-2: #33475b;
    --ink-3: #62798c;
    --line: #d8e0e7;
    --surface: #ffffff;
    --sunken: #f4f7f9;
    --accent: #005eb8;
    --warn-bg: #fffbeb;
    --warn-line: #f59e0b;
    --warn-ink: #92400e;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    background: var(--sunken);
    color: var(--ink);
    font-family: Inter, "Segoe UI", system-ui, -apple-system, Arial, sans-serif;
    font-size: 16px;
    line-height: 1.6;
  }
  header {
    background: var(--accent);
    color: #fff;
    padding: 28px 24px;
  }
  header .wrap { max-width: 860px; margin: 0 auto; }
  header h1 { margin: 0 0 6px; font-size: 26px; line-height: 1.25; color: #ffffff; }
  header p { margin: 0; font-size: 15px; color: #ffffff; opacity: 0.92; }
  main { max-width: 860px; margin: 0 auto; padding: 28px 24px 60px; }
  section {
    background: var(--surface);
    border: 1px solid var(--line);
    border-radius: 8px;
    padding: 22px 24px;
    margin-bottom: 20px;
  }
  h2 { font-size: 18px; margin: 0 0 12px; }
  h3 { font-size: 15px; margin: 18px 0 6px; }
  p, li { color: var(--ink-2); }
  ul { margin: 8px 0 0; padding-left: 20px; }
  li { margin-bottom: 6px; }
  code {
    font-family: ui-monospace, "Cascadia Mono", Consolas, monospace;
    font-size: 13.5px;
    background: var(--sunken);
    border: 1px solid var(--line);
    border-radius: 4px;
    padding: 1px 5px;
  }
  .caveat {
    border-left: 4px solid var(--warn-line);
    background: var(--warn-bg);
    border-radius: 6px;
    padding: 16px 18px;
    margin-bottom: 20px;
  }
  .caveat strong { color: var(--warn-ink); }
  .caveat p { color: var(--warn-ink); margin: 6px 0 0; }
  table { width: 100%; border-collapse: collapse; margin-top: 10px; }
  th, td {
    text-align: left;
    padding: 9px 10px;
    border-bottom: 1px solid var(--line);
    font-size: 14.5px;
    vertical-align: top;
  }
  th { color: var(--ink-3); font-weight: 600; font-size: 13px; letter-spacing: 0.03em; text-transform: uppercase; }
  .muted { color: var(--ink-3); font-size: 14px; }
  footer {
    max-width: 860px;
    margin: 0 auto;
    padding: 0 24px 40px;
    color: var(--ink-3);
    font-size: 13px;
  }
  a { color: var(--accent); }
</style>
</head>
<body>
<header>
  <div class="wrap">
    <h1>Consent forms — information for IT departments</h1>
    <p>Fills national consent forms on the clinician's own machine. No patient data leaves the browser.</p>
  </div>
</header>

<main>
  <div class="caveat">
    <strong>This copy does not update itself.</strong>
    <p>
      Nothing on this page changes once it is on your network — no new forms, no corrections.
      Come back to <a href="{public_url}">{public_url}</a> to check for a newer build and download
      it again. The build you are running is shown in the footer of the app and in
      <a href="VERSION.txt">VERSION.txt</a>.
    </p>
  </div>

  <section>
    <h2>What this is</h2>
    <p>
      A single-page tool that fills national consent forms from Cancer Research UK (systemic
      anti-cancer therapy) and the Royal College of Radiologists (radiotherapy). The clinician
      chooses the regimen, ticks what was discussed with the patient, and prints two copies — one
      for the notes and one stamped for the patient.
    </p>
    <p>
      It runs entirely in the browser. There is no server-side component, no database, no
      account, no analytics and no storage of any kind.
    </p>
  </section>

  <section>
    <h2>Checking for updates</h2>
    <p>
      Each build has an identifier, printed in the footer of the app and recorded in
      <a href="VERSION.txt">VERSION.txt</a>. Compare the identifier on this page with the one you
      deployed; if they differ, download the current package and replace the files.
    </p>
    <table>
      <tr>
        <th>What you have</th>
        <th>How to update it</th>
      </tr>
      <tr>
        <td><strong>This page</strong> — <a href="{public_url}">{public_url}</a></td>
        <td>The authoritative copy. Revisit it, download the current package, redeploy.</td>
      </tr>
      <tr>
        <td><strong>What you pasted on your own server</strong></td>
        <td>
          It stays exactly as you deployed it until you replace the files yourself. There is no
          automatic update, and no call home.
        </td>
      </tr>
    </table>
  </section>

  <section>
    <h2>Deploying the intranet copy</h2>
    <ol>
      <li>
        Download <a href="{zip_name}">{zip_name}</a> and check it against
        <a href="SHA256SUMS.txt">SHA256SUMS.txt</a>.
      </li>
      <li>
        Unzip it into a folder on a static web server. The folder must contain
        <code>consent.html</code> and a <code>consent/</code> directory beside it, exactly as
        packaged. No server-side runtime, no database, no write access is needed.
      </li>
      <li>
        Serve it over HTTPS. The pages are ordinary static files; the only thing fetched at run
        time is the form catalogue and the individual form PDFs from your own server.
      </li>
      <li>
        Point clinicians at <code>https://your-host/consent.html</code>. The footer shows the
        build id, which is how you tell one deployment from another.
      </li>
    </ol>
    <h3>Requirements</h3>
    <ul>
      <li>A modern browser with WebAssembly (Edge, Chrome, Firefox, Safari — all current versions).</li>
      <li>
        No outbound internet access is required at run time: forms are served from the same host
        as the page.
      </li>
      <li>Roughly {size} MB of disk for the application and its {count} bundled forms.</li>
    </ul>
  </section>

  <section>
    <h2>What it does not do</h2>
    <ul>
      <li>No patient data is sent anywhere. There is no backend to send it to.</li>
      <li>No cookies, no localStorage, no IndexedDB, no session storage, no analytics.</li>
      <li>
        Patient details and signatures are optional and, when used, are held in the page's memory
        only — they are drawn into the PDF the clinician prints or saves, then gone when the page
        is closed.
      </li>
      <li>No accounts, no login, no licence server, no telemetry.</li>
    </ul>
  </section>

  <section>
    <h2>Licence and the forms themselves</h2>
    <p>
      The software is © 2026 Dr Dev Srinivasan and released free of charge under the Apache
      License, Version 2.0. Copyright remains with the author.
    </p>
    <p>
      The consent forms are not covered by that licence. The systemic anti-cancer therapy forms
      are © Cancer Research UK; the radiotherapy forms are © The Royal College of Radiologists.
      They are the publishers' documents and are reproduced inside this package for use in
      consenting patients. This project is not affiliated with, or endorsed by, either
      organisation.
    </p>
  </section>

  <section id="privacy">
    <h2>Privacy</h2>
    <p>
      The app collects nothing and sends nothing: no account, no analytics, no telemetry, no
      update check. The consent forms are inside the package, and the page makes no request
      to any other origin.
    </p>
    <p>
      Patient details, ticks and signatures exist only in the open window. Choosing another
      form, or using the purge button, discards them and overwrites the memory that held
      them.
    </p>
    <p>
      A PDF is written only when someone asks for one. <strong>Save a copy</strong> writes it
      to that computer's Downloads folder. <strong>Print both copies</strong> writes it to a
      private folder inside the app's local data area so the PDF viewer can print it; that
      copy is deleted when the app closes, or, if the viewer still has it open, the moment
      the viewer releases it.
    </p>
    <p>
      If you install the packaged app from a store, the store handles the installation and
      any purchase under its own privacy statement. The author receives nothing from either
      version.
    </p>
    <p>
      Contact:
      <a href="mailto:dev.srinivasan@dpsoncology.com">dev.srinivasan@dpsoncology.com</a>.
    </p>
  </section>

  <section>
    <h2>Build</h2>
    <p class="muted">
      Build <code>{build}</code>, packaged {date}. The package is <code>{zip_name}</code>.
      If a clinician reports a problem, this build id and the form's name are what to quote.
    </p>
    <p class="muted">
      Every build is listed in <a href="VERSION.txt">VERSION.txt</a>, so you can compare what you
      are running with what is here.
    </p>
  </section>
</main>

<footer>
  <p>
    Dr Dev Srinivasan · dpsoncology.com ·
    Apache-2.0 software licence · consent forms © Cancer Research UK / The Royal College of
    Radiologists
  </p>
</footer>
</body>
</html>
"""


def main() -> None:
    IT.mkdir(parents=True, exist_ok=True)
    build = build_id()

    page = SITE / "consent.html"
    if not page.exists():
        raise SystemExit("site/consent.html missing - run: python tools/package_site.py")

    zip_name = f"consent-forms-intranet-{build}.zip"
    target = IT / zip_name
    if target.exists():
        target.unlink()

    forms = list((SITE / "consent" / "forms").glob("*.pdf"))
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.write(page, "consent.html")
        for path in sorted((SITE / "consent").rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(SITE).as_posix())

    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    size_mb = target.stat().st_size / (1024 * 1024)
    (IT / "SHA256SUMS.txt").write_text(f"{digest}  {zip_name}\n", encoding="utf-8")

    today = datetime.now(UTC).date().isoformat()
    write_version_file(build, today, zip_name, digest, size_mb, len(forms))

    (IT / "index.html").write_text(
        PAGE.replace("{zip_name}", zip_name)
        .replace("{build}", html.escape(build))
        .replace("{date}", today)
        .replace("{public_url}", PUBLIC_IT_URL)
        .replace("{size}", f"{size_mb:.0f}")
        .replace("{count}", str(len(forms))),
        encoding="utf-8",
    )

    print(f"  {IT / 'index.html'}")
    print(f"  {IT / 'VERSION.txt'}")
    print(f"  {target} ({size_mb:.1f} MB)")
    print(f"  sha256 {digest[:16]}…")


def write_version_file(
    build: str,
    today: str,
    zip_name: str,
    digest: str,
    size_mb: float,
    forms: int,
) -> None:
    """Keep one running record of every build, and ship the current copy with the package.

    `docs/build-history.txt` accumulates across builds; `site/VERSION.txt` is what a webmaster
    reads to see which build is on the server and which builds came before it.
    """
    history = ROOT / "docs" / "build-history.txt"
    entry = (
        f"build {build}  {today}  {forms} forms  {size_mb:.1f} MB  "
        f"sha256 {digest}  {zip_name}"
    )
    lines = []
    if history.exists():
        lines = [line for line in history.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not any(line.startswith(f"build {build} ") for line in lines):
        lines.append(entry)
        history.parent.mkdir(parents=True, exist_ok=True)
        history.write_text("\n".join(lines) + "\n", encoding="utf-8")

    current = [
        "Consent forms - version record",
        "",
        f"Current build : {build}",
        f"Packaged      : {today}",
        f"Forms         : {forms}",
        f"Package       : {zip_name}",
        f"Package size  : {size_mb:.1f} MB",
        f"Package sha256: {digest}",
        "",
        "The build id is printed in the footer of the app (build <id>), so you can tell which",
        "copy a machine is running. To update, download the current package from",
        f"{PUBLIC_IT_URL} and replace the files on your server.",
        "",
        "Every build so far:",
        "",
    ]
    (IT / "VERSION.txt").write_text(
        "\n".join(current + list(reversed(lines))) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
