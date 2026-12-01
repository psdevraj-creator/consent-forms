"""Download the RCR national radiotherapy consent forms.

Reads the RCR index, keeps the English consent forms (dropping Welsh editions and the
project documents such as the implementation report), and stores each PDF under
`sources/rt/<id>.pdf` with a `sources/rt/index.json` describing title, url and site.

Usage:
    python tools/fetch_rt.py [--force]
"""

from __future__ import annotations

import argparse
import html
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import urllib.request

from import_all import UA

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "sources" / "rt"
INDEX = (
    "https://www.rcr.ac.uk/our-services/management-service-delivery/"
    "national-radiotherapy-consent-forms/"
)

WELSH = re.compile(r"welsh|cymraeg|_wal_", re.IGNORECASE)
NOT_A_FORM = re.compile(
    r"implementation-of|development-of|acknowledgements|summary-letter", re.IGNORECASE
)

# Filename stem -> (tumour site, readable title). Everything RCR publishes is site-specific,
# so this table is the site mapping; a new form needs one line here.
SITES: list[tuple[str, str, str]] = [
    ("prostate", "Urology-Prostate", "Prostate cancer radiotherapy"),
    ("bladder", "Urology-Bladder", "Bladder cancer radiotherapy"),
    ("anal", "Gastrointestinal", "Anal cancer radiotherapy"),
    ("rectal", "Gastrointestinal", "Rectal cancer radiotherapy"),
    ("oesophageal", "Oesophago-gastric", "Oesophageal cancer radiotherapy"),
    ("pancreatic", "Hepato Pancreato Biliary (HPB)", "Pancreatic cancer radiotherapy"),
    ("breast", "Breast", "Breast cancer radiotherapy"),
    ("lung-sabr", "Lung", "Lung cancer SABR"),
    ("lung-factioned", "Lung", "Lung cancer radiotherapy (fractionated)"),
    ("gynaecologic-ebrt", "Gynaecological", "Gynaecological cancer EBRT"),
    ("gynaecologic-vaginal-vault", "Gynaecological", "Vaginal vault radiotherapy"),
    ("brachytherapy", "Gynaecological", "Gynaecological brachytherapy"),
    ("low-dose-rate-brachytherapy", "Urology-Prostate", "Prostate low dose rate brachytherapy"),
    ("high-dose-rate-brachytherapy", "Urology-Prostate", "Prostate high dose rate brachytherapy"),
    ("srssrt-brain-tumours", "Brain/CNS", "SRS/SRT brain tumours"),
    ("srssrt-vestibular", "Brain/CNS", "SRS/SRT vestibular schwannoma"),
    ("brain-tumours", "Brain/CNS", "Brain tumours radiotherapy"),
    ("hn-upper", "Head and Neck", "Head and neck cancer (upper) radiotherapy"),
    ("hn-lower", "Head and Neck", "Head and neck cancer (lower) radiotherapy"),
    ("lymphoma", "Lymphoma", "Lymphoma radiotherapy"),
    ("sarcoma-hn", "Sarcoma", "Sarcoma head and neck radiotherapy"),
    ("sarcoma-cap", "Sarcoma", "Sarcoma chest wall / abdomen / pelvis radiotherapy"),
    ("sarcoma-extremity", "Sarcoma", "Sarcoma extremity radiotherapy"),
    ("benign-skin-cancer", "Skin", "Benign skin cancer radiotherapy"),
    ("skin-cancer", "Skin", "Skin cancer radiotherapy"),
    ("palliative", "Palliative", "Palliative radiotherapy"),
    ("generic", "Generic", "Generic radiotherapy consent form"),
]


def fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers=UA)
    return urllib.request.urlopen(request, timeout=120).read()


def anchor_pairs(html_text: str) -> list[tuple[str, str]]:
    """(href, link text) for every PDF anchor, with the <a> body stripped of tags."""
    pairs: list[tuple[str, str]] = []
    for match in re.finditer(
        r'<a[^>]+href="(/media/[^"]+\.pdf)"[^>]*>(.*?)</a>', html_text, re.IGNORECASE | re.DOTALL
    ):
        href, body = match.groups()
        text = re.sub(r"<[^>]+>", " ", body)
        text = html.unescape(re.sub(r"\s+", " ", text)).strip()
        pairs.append((href, text))
    return pairs


def slug_from_filename(url: str) -> str:
    name = url.rsplit("/", 1)[-1].lower()
    return re.sub(r"[^a-z0-9]+", "-", name).strip("-")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)
    page = fetch(INDEX).decode("utf-8", "replace")
    pairs = anchor_pairs(page)
    print(f"index: {len(pairs)} PDF links")

    entries: list[dict] = []
    for href, _text in pairs:
        if WELSH.search(href) or NOT_A_FORM.search(href):
            continue
        stem = slug_from_filename(href)
        # The most specific matching name wins, so "low-dose-rate-brachytherapy" is not
        # swallowed by "brachytherapy" and "srssrt-brain" is not swallowed by "brain-tumours".
        candidates = [entry for entry in SITES if entry[0] in stem]
        match = max(candidates, key=lambda entry: len(entry[0])) if candidates else None
        if match is None:
            print(f"  UNMAPPED {stem}")
            continue
        site, title = match[1], match[2]
        form_id = f"rt-{match[0]}"
        target = OUT / f"{form_id}.pdf"
        if args.force or not target.exists():
            try:
                target.write_bytes(fetch("https://www.rcr.ac.uk" + href))
            except Exception as error:  # noqa: BLE001
                print(f"  FETCH FAIL {form_id}: {error}")
                continue
        entries.append(
            {
                "id": form_id,
                "title": title,
                "tumour_site": site,
                "therapy": "rt",
                "url": "https://www.rcr.ac.uk" + href,
                "file": target.name,
                "bytes": target.stat().st_size,
            }
        )

    entries.sort(key=lambda entry: entry["id"])
    (OUT / "index.json").write_text(
        json.dumps({"forms": entries}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    total_mb = sum(entry["bytes"] for entry in entries) / (1024 * 1024)
    print(f"\n{len(entries)} English consent forms, {total_mb:.1f} MB")
    for entry in entries:
        print(f"   {entry['id']:36s} {entry['tumour_site']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
