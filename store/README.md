# Microsoft Store package

Everything needed to put the consent form builder in the Microsoft Store: the Windows
shell, the icon set, the listing text, the privacy policy, the notes the testers read,
and the script that packs the MSIX.

The web version does not need any of this. `site/` is still the thing that gets
uploaded to dpsoncology.com; this folder only builds the installable Windows app.

## What the package is

```
store/
  shell/          Tauri v2 window around the same page the website serves
    ui/           the built site, arranged for the shell (generated, not committed)
    src-tauri/    Rust shell: the window, plus show_pdf and save_pdf
  msix/           the package definition and the packing script
    identity.json Partner Center identity — placeholders until the name is reserved
    AppxManifest.xml
    build_msix.py
  assets/         every logo Windows and the Store ask for, drawn by generate_icons.py
  listing/        the words and pictures that go into Partner Center
  privacy-policy.md
  certification-notes.md
  support.md
```

The shell adds only what a packaged app cannot get from a browser tab:

- `show_pdf` writes the finished two-copy PDF into the app's own local folder and opens it
  in the PDF viewer Windows uses, where it is printed exactly as from a browser tab.
- `save_pdf` writes it to the clinician's Downloads folder, under a unique name.
- The printing copy is deleted when the app closes; if the viewer still has it open, a
  quiet helper process deletes it as soon as the viewer lets go. Nothing else is written
  anywhere, and the app makes no network request at all.

The shell is built with a static C runtime, so it starts on a clean Windows installation
without the Visual C++ redistributable.

## Build

Prerequisites: Rust (MSVC toolchain), Node, Python with Pillow, and the Windows SDK
(`makeappx.exe` ships with the Desktop C++ workload; this machine already has it).

```powershell
# 1. the page, exactly as the website gets it
trunk build --release
python tools/package_site.py

# 2. the same page, arranged for the desktop shell
python tools/package_desktop.py

# 3. the window (first build compiles Tauri, so allow 10-15 minutes)
cd store/shell
npx @tauri-apps/cli build --no-bundle
cd ../..

# 4. the package
python store/msix/build_msix.py
```

That writes `store/msix/out/ConsentForms_<version>_x64.msix` and the matching
`.msixupload`. `identity.json` must hold the real Publisher and Identity Name first —
the script refuses to pack while the placeholders are there.

The icons are regenerated from geometry whenever needed:

```powershell
python store/assets/generate_icons.py
```

## Test the package before uploading

An MSIX installs only if its signature chains to a trusted root, and Windows checks the
machine's stores even for a per-user install. A local test therefore needs a self-signed
certificate and an administrator to trust it:

```powershell
$cert = New-SelfSignedCertificate -Type Custom -Subject "CN=Consent Forms test" `
  -KeyUsage DigitalSignature -FriendlyName "Consent Forms test" `
  -CertStoreLocation "Cert:\CurrentUser\My" `
  -TextExtension @("2.5.29.37={text}1.3.6.1.5.5.7.3.3","2.5.29.19={text}")
$password = ConvertTo-SecureString -String "test-only" -Force -AsPlainText
Export-PfxCertificate -Cert $cert -FilePath "store/msix/test.pfx" -Password $password
Export-Certificate -Cert $cert -FilePath "store/msix/test.cer"

# elevated: trust it for this machine only
certutil -addstore -f Root store/msix/test.cer
certutil -addstore -f TrustedPeople store/msix/test.cer

python store/msix/build_msix.py --identity store/msix/identity.test.json `
  --sign --pfx store/msix/test.pfx --password test-only
Add-AppxPackage store/msix/out/ConsentForms_1.0.0.0_x64.msix
Start-Process "shell:AppsFolder\ConsentForms.Test_<family>!ConsentForms"
```

When finished, remove the test package and the certificate from all four stores
(`LocalMachine` and `CurrentUser`, `Root` and `TrustedPeople`), then delete `test.pfx`
and `test.cer`. None of this is needed for the Store submission: Microsoft signs the
package it distributes.

Never commit the `.pfx` or `.cer` (both are ignored). `identity.test.json` exists only so
the test package has an identity that matches the test certificate; it must never be
uploaded.

## What was verified on 5 December 2026

- **The window and the page**: the packaged build opens at `http://tauri.localhost/`, the
  landing page renders, a regimen loads, ticks register, and the console is clean — the
  page's strict content policy is widened by one token for the shell's own IPC address,
  and only in the packaged copy.
- **Print both copies**: the shell writes the two-copy PDF into its own local folder and
  opens it in the PDF viewer this machine uses (Adobe Acrobat). A 5-page SACT form
  printed as 10 pages — file copy then PATIENT COPY — with the ticks drawn on page 2. A
  second print in the same session works while the first is still open.
- **Save a copy**: written to Downloads as `consent-breast-abemaciclib.pdf`, then
  `(2)`, `(3)`, `(4)` — never overwriting.
- **Nothing left behind**: closing the app deletes the printing copy; if the viewer still
  has it open, a quiet `--cleanup` helper keeps trying and deletes the folder the moment
  the viewer lets go, then exits. Verified with the viewer open and with it closed.
- **The package**: `makeappx` unpacks it cleanly (manifest, 39 logos, block map,
  signature), `signtool` confirms the signature, `Add-AppxPackage` installs it, and the
  installed app printed and saved exactly as the unpackaged build did.

Still unverified, and only the Store can verify them: certification itself, purchase
flow, and behaviour on a machine with no WebView2 runtime.

## Submitting

1. Reserve the app name in Partner Center. Copy the **Package/Identity Name** and
   **Publisher** it shows into `store/msix/identity.json`.
2. Fill in the listing from `listing/description.md`, the screenshots from
   `listing/screenshots/`, and the privacy policy URL (below).
3. Upload `store/msix/out/ConsentForms_<version>_x64.msixupload`.
4. Paste `certification-notes.md` into the "Notes for certification" box.
5. Submit.

Use these URLs:

- Privacy policy: `https://www.dpsoncology.com/consent/it/#privacy`
- Support: `https://www.dpsoncology.com/consent/it/`
- Contact: dev.srinivasan@dpsoncology.com

The privacy policy section is part of the IT page, which is already deployed; check the
anchor is live before submitting.

## When the app changes

The Store build carries its own copy of the page, so an update is a new package:

1. Bump `version` in `store/shell/src-tauri/tauri.conf.json` (the manifest's fourth
   number is added automatically).
2. Rebuild steps 1-4.
3. Upload the new `.msixupload` in Partner Center and submit.

The page's own footer shows the build id, so a clinician can say which build they are
running.
