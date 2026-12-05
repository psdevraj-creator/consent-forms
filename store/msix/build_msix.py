"""Pack the Windows build of the consent form builder as an MSIX for the Microsoft Store.

    python store/msix/build_msix.py

The shell is built first:

    npx @tauri-apps/cli build --no-bundle      (run in store/shell)

This script then stages the executable, the manifest and every logo, and calls the
Windows SDK's makeappx. It writes:

    store/msix/out/ConsentForms_<version>_x64.msix
    store/msix/out/ConsentForms_<version>_x64.msixupload    (the same package, zipped)

`identity.json` must hold the Publisher and Identity Name that Partner Center reserved
for the app. The values there are placeholders until the app name is reserved.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import re
import shutil
import subprocess
import sys
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
STORE = ROOT / "store"
HERE = pathlib.Path(__file__).resolve().parent
STAGE = HERE / "stage"
OUT = HERE / "out"
MANIFEST_TEMPLATE = HERE / "AppxManifest.xml"
IDENTITY = HERE / "identity.json"
TAURI_CONF = STORE / "shell" / "src-tauri" / "tauri.conf.json"
EXE = STORE / "shell" / "src-tauri" / "target" / "release" / "ConsentForms.exe"
ASSETS = STORE / "assets"


def makeappx() -> pathlib.Path:
    """Find makeappx.exe: on PATH, or in the newest Windows 10/11 SDK installed."""
    found = shutil.which("makeappx")
    if found:
        return pathlib.Path(found)
    for root in (
        pathlib.Path("C:/Program Files (x86)/Windows Kits/10/bin"),
        pathlib.Path("C:/Program Files/Windows Kits/10/bin"),
    ):
        if not root.exists():
            continue
        candidates = sorted(
            root.glob("*/x64/makeappx.exe"),
            key=lambda path: [int(part) for part in re.findall(r"\d+", path.parts[-3])],
        )
        if candidates:
            return candidates[-1]
    raise SystemExit(
        "makeappx.exe not found. Install the Windows SDK (Desktop C++ workload), or run "
        "this script from a Developer Command Prompt."
    )


def version() -> str:
    """The Store wants four numbers; the app carries three."""
    base = json.loads(TAURI_CONF.read_text(encoding="utf-8"))["version"]
    parts = [int(part) for part in re.findall(r"\d+", base)][:4]
    while len(parts) < 4:
        parts.append(0)
    return ".".join(str(part) for part in parts)


def manifest(identity: dict, app_version: str) -> str:
    text = MANIFEST_TEMPLATE.read_text(encoding="utf-8")
    values = {
        "identity_name": identity["identity_name"],
        "publisher": identity["publisher"],
        "publisher_display_name": identity["publisher_display_name"],
        "display_name": identity["display_name"],
        "short_name": identity["short_name"],
        "description": identity["description"],
        "background_colour": identity["background_colour"],
        "version": app_version,
    }
    for key, value in values.items():
        text = text.replace("{{" + key + "}}", str(value))
    if "{{" in text:
        raise SystemExit("the manifest still has an unfilled placeholder")
    return text


def stage_package(identity: dict, app_version: str) -> None:
    if not EXE.exists():
        raise SystemExit(
            f"{EXE} is missing. Build the shell first:\n"
            "  cd store/shell && npx @tauri-apps/cli build --no-bundle"
        )
    if "REPLACE-WITH" in identity["publisher"] or "REPLACE-WITH" in identity["identity_name"]:
        raise SystemExit(
            "store/msix/identity.json still holds the placeholder identity. Reserve the app "
            "name in Partner Center, then copy its Package/Identity Name and Publisher into "
            "that file. (A locally signed test package can use a self-signed subject instead.)"
        )

    if STAGE.exists():
        shutil.rmtree(STAGE)
    (STAGE / "Assets").mkdir(parents=True)

    shutil.copy2(EXE, STAGE / "ConsentForms.exe")
    for name in ("LICENSE", "NOTICE"):
        source = ROOT / "site" / name
        if source.exists():
            shutil.copy2(source, STAGE / name)
    for logo in sorted(ASSETS.glob("*.png")):
        if logo.name == "icon-source.png":
            continue
        shutil.copy2(logo, STAGE / "Assets" / logo.name)
    (STAGE / "AppxManifest.xml").write_text(
        manifest(identity, app_version), encoding="utf-8"
    )


def pack(app_version: str, sign: bool, pfx: str | None, password: str | None) -> pathlib.Path:
    OUT.mkdir(parents=True, exist_ok=True)
    target = OUT / f"ConsentForms_{app_version}_x64.msix"
    if target.exists():
        target.unlink()

    tool = makeappx()
    result = subprocess.run(
        [str(tool), "pack", "/d", str(STAGE), "/p", str(target), "/o"],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise SystemExit(f"makeappx failed:\n{result.stdout}\n{result.stderr}")

    if sign:
        if not pfx:
            raise SystemExit("--sign needs --pfx <certificate.pfx> and --password")
        signtool = shutil.which("signtool") or str(tool.with_name("signtool.exe"))
        signed = subprocess.run(
            [
                signtool, "sign", "/fd", "SHA256", "/f", pfx,
                "/p", password or "", "/tr", "http://timestamp.digicert.com",
                "/td", "SHA256", str(target),
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        if signed.returncode != 0:
            raise SystemExit(f"signtool failed:\n{signed.stdout}\n{signed.stderr}")
        print("  signed for local testing")

    upload = target.with_suffix(".msixupload")
    if upload.exists():
        upload.unlink()
    with zipfile.ZipFile(upload, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.write(target, target.name)
    return target


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sign", action="store_true", help="sign for local testing")
    parser.add_argument("--pfx", help="certificate file, with --sign")
    parser.add_argument("--password", help="certificate password, with --sign")
    parser.add_argument(
        "--identity",
        help="use another identity file (for a locally signed test package)",
    )
    args = parser.parse_args()

    identity_path = pathlib.Path(args.identity) if args.identity else IDENTITY
    identity = json.loads(identity_path.read_text(encoding="utf-8"))
    app_version = version()
    stage_package(identity, app_version)
    target = pack(app_version, args.sign, args.pfx, args.password)

    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    megabytes = target.stat().st_size / (1024 * 1024)
    print(f"  {target} ({megabytes:.1f} MB)")
    print(f"  {target.with_suffix('.msixupload')}")
    print(f"  sha256 {digest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
