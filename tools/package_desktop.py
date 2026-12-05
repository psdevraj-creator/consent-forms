"""Arrange the built web app as the desktop shell's front end.

The page fetches `consent/forms/<id>.json` and `consent/forms/<id>.pdf` relative to
itself, so the shell's entry point has to sit next to a `consent/` folder.

    python tools/package_site.py        # first: builds site/ from dist/
    python tools/package_desktop.py     # then: builds store/shell/ui/
"""

from __future__ import annotations

import pathlib
import shutil

ROOT = pathlib.Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
UI = ROOT / "store" / "shell" / "ui"


def main() -> int:
    if not (SITE / "consent.html").exists():
        print("site/consent.html is missing - run: python tools/package_site.py")
        return 1

    if UI.exists():
        shutil.rmtree(UI)
    UI.mkdir(parents=True)

    # Tauri's entry point is index.html; the page itself is unchanged.
    shutil.copy2(SITE / "consent.html", UI / "index.html")
    shutil.copytree(SITE / "consent", UI / "consent")
    for name in ("LICENSE", "NOTICE"):
        if (SITE / name).exists():
            shutil.copy2(SITE / name, UI / name)

    # The shell answers the page over its own local address, which the strict policy has
    # to name or the call is blocked. It is a name Windows resolves inside the app only:
    # nothing leaves the machine, and the web copy keeps the stricter policy.
    page = UI / "index.html"
    text = page.read_text(encoding="utf-8")
    if "connect-src 'self';" not in text and "ipc.localhost" not in text:
        print("index.html no longer has the expected connect-src - update this script")
        return 1
    if "ipc.localhost" not in text:
        page.write_text(
            text.replace("connect-src 'self';", "connect-src 'self' http://ipc.localhost;"),
            encoding="utf-8",
        )

    forms = len(list((UI / "consent" / "forms").glob("*.pdf")))
    megabytes = sum(path.stat().st_size for path in UI.rglob("*") if path.is_file()) / (
        1024 * 1024
    )
    print(f"  {UI} - {forms} forms, {megabytes:.1f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
