"""Check finished form pages with Gemini 4 Hydrogen through the Batch API (half price).

For each form the mirror-page screenshots (paper page and web page, page by page) are put
into one self-contained request: the prompt plus the images, with a forced JSON answer
{"verdict": "PASS" | "FAIL", "defects": [...]}. All requests go in one JSONL file, which
is uploaded and run as a single batch job; the results come back in one file.

    python tools/check_batch.py submit <form-id> [<form-id> ...]
    python tools/check_batch.py status
    python tools/check_batch.py collect
    python tools/check_batch.py report

State lives in target/batch/ (jobs.json, results/) and docs/page-checks/<id>.json.
The key is read from GEMINI_API_KEY (or from a local .env) and never printed.
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import os
import pathlib
import re
import sys
from datetime import UTC, datetime

from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parent.parent
CHECK_DIR = ROOT / "target" / "page-check"
BATCH_DIR = ROOT / "target" / "batch"
LEDGER_DIR = ROOT / "docs" / "page-checks"

MODEL = "gemini-4-hydrogen"
IMAGE_WIDTH = 768
JPEG_QUALITY = 82

ENV_FILES = [
    pathlib.Path(r"C:\Users\dpsri\Projects\Educational webpage project\FRCR 1 page\.env"),
    pathlib.Path(r"C:\Users\dpsri\Projects\Obsidian Project\.env"),
]

PROMPT = """You are checking a web form page against the printed UK cancer consent form it must mirror.

The web page is a normal web form (headings, check boxes, text fields, signature pads) - NOT a facsimile of the paper layout. Different typography, spacing and layout are expected and are NOT defects. What must match is CONTENT AND ORDER: every printed section heading, paragraph, tick box with its printed wording, fill-in line and signature area must appear on the web page, in the same order as on the paper, with the same wording. Nothing may be invented, re-ordered, missing or duplicated.

On the web page, ignore page chrome: "Page N of M", the blue bar, and buttons such as "Print both copies", "Clear" and "Tick all side effects". A dashed "Patient identifier/label" note on the web page represents the paper's dashed Patient identifier/label box - that is fine.

The form is "{name}" ({form_id}), {pages} page(s). The images are, in order: page 1 paper form, page 1 web page, page 2 paper form, page 2 web page, and so on to page {pages}.

Check EVERY page and answer in JSON:
- "verdict": "PASS" only if every page passes; otherwise "FAIL".
- "defects": list of concrete defects; each item starts with the page number and says what is missing, extra, out of order or worded differently. Use an empty list when PASS.
"""

SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "verdict": {"type": "STRING", "enum": ["PASS", "FAIL"]},
        "defects": {"type": "ARRAY", "items": {"type": "STRING"}},
    },
    "required": ["verdict", "defects"],
}


def find_key() -> str:
    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if key:
        return key
    for path in ENV_FILES:
        if path.exists():
            for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                match = re.match(r"^\s*(GEMINI_API_KEY|GOOGLE_API_KEY)\s*=\s*(.+?)\s*$", line)
                if match:
                    return match.group(2).strip("'\"")
    raise SystemExit("no GEMINI_API_KEY found in the environment or the local .env files")


def client():
    from google import genai

    return genai.Client(api_key=find_key())


def jpeg_base64(path: pathlib.Path) -> str:
    image = Image.open(path).convert("RGB")
    if image.width > IMAGE_WIDTH:
        height = round(image.height * IMAGE_WIDTH / image.width)
        image = image.resize((IMAGE_WIDTH, height), Image.LANCZOS)
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=JPEG_QUALITY)
    return base64.b64encode(buffer.getvalue()).decode("ascii")


def form_name(form_id: str) -> str:
    mirror = ROOT / "prototype" / "data" / f"{form_id}.mirror.json"
    if mirror.exists():
        data = json.loads(mirror.read_text(encoding="utf-8"))
        return data.get("name") or form_id
    return form_id


def build_request(form_id: str) -> dict | None:
    folder = CHECK_DIR / form_id
    papers = sorted(folder.glob("paper-p*.png"), key=lambda p: int(re.search(r"(\d+)\.png$", p.name).group(1)))
    webs = sorted(folder.glob("web-p*.png"), key=lambda p: int(re.search(r"(\d+)\.png$", p.name).group(1)))
    if not papers or len(papers) != len(webs):
        print(f"  {form_id}: missing screenshots (paper {len(papers)}, web {len(webs)}) - skipped")
        return None
    parts: list[dict] = [
        {"text": PROMPT.format(name=form_name(form_id), form_id=form_id, pages=len(papers))}
    ]
    for paper, web in zip(papers, webs):
        parts.append({"inline_data": {"mime_type": "image/jpeg", "data": jpeg_base64(paper)}})
        parts.append({"inline_data": {"mime_type": "image/jpeg", "data": jpeg_base64(web)}})
    return {
        "key": form_id,
        "request": {
            "contents": [{"role": "user", "parts": parts}],
            "generation_config": {
                "response_mime_type": "application/json",
                "response_schema": SCHEMA,
                "thinking_config": {"thinking_level": "MEDIUM"},
            },
        },
    }


def load_jobs() -> list[dict]:
    path = BATCH_DIR / "jobs.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return []


def save_jobs(jobs: list[dict]) -> None:
    BATCH_DIR.mkdir(parents=True, exist_ok=True)
    (BATCH_DIR / "jobs.json").write_text(json.dumps(jobs, indent=1) + "\n", encoding="utf-8")


def cmd_submit(args: argparse.Namespace) -> int:
    from google.genai import types

    forms = list(args.forms)
    lines: list[str] = []
    for form_id in forms:
        request = build_request(form_id)
        if request is None:
            continue
        lines.append(json.dumps(request, ensure_ascii=False))
    if not lines:
        print("nothing to submit")
        return 1

    BATCH_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    jsonl = BATCH_DIR / f"requests-{stamp}.jsonl"
    jsonl.write_text("\n".join(lines) + "\n", encoding="utf-8")
    size_mb = jsonl.stat().st_size / (1024 * 1024)
    submitted = [json.loads(line)["key"] for line in lines]
    print(f"  {jsonl.name}: {len(lines)} form(s), {size_mb:.1f} MB")

    api = client()
    uploaded = api.files.upload(
        file=str(jsonl),
        config=types.UploadFileConfig(display_name=f"consent-page-check-{stamp}", mime_type="application/json"),
    )
    job = api.batches.create(model=MODEL, src=uploaded.name)
    jobs = load_jobs()
    jobs.append(
        {
            "name": job.name,
            "state": str(job.state),
            "forms": submitted,
            "submitted": stamp,
            "jsonl": jsonl.name,
            "collected": False,
        }
    )
    save_jobs(jobs)
    print(f"  batch job {job.name} state {job.state} forms {len(submitted)}")
    return 0


def cmd_status(_: argparse.Namespace) -> int:
    jobs = load_jobs()
    if not jobs:
        print("no batch jobs yet")
        return 0
    api = client()
    for entry in jobs:
        if entry.get("collected"):
            print(f"  {entry['name']}: collected ({len(entry['forms'])} forms)")
            continue
        job = api.batches.get(name=entry["name"])
        entry["state"] = str(job.state)
        dest = getattr(job, "dest", None)
        print(f"  {entry['name']}: {entry['state']}  {len(entry['forms'])} form(s)  dest={getattr(dest, 'file_name', None)}")
    save_jobs(jobs)
    return 0


def parse_response(row: dict) -> tuple[str, str | None, list[str], str | None]:
    key = row.get("key", "?")
    response = row.get("response") or {}
    if "error" in row:
        return key, None, [], json.dumps(row["error"])[:400]
    candidates = response.get("candidates") or []
    text = None
    if candidates:
        parts = (candidates[0].get("content") or {}).get("parts") or []
        text = "".join(part.get("text", "") for part in parts)
    if text is None:
        return key, None, [], "no text in response: " + json.dumps(response)[:300]
    try:
        parsed = json.loads(text)
        return key, parsed.get("verdict"), list(parsed.get("defects") or []), None
    except json.JSONDecodeError:
        return key, None, [], "unparseable answer: " + text[:300]


def cmd_collect(_: argparse.Namespace) -> int:
    jobs = load_jobs()
    api = client()
    forms = [e["forms"] for e in jobs if not e.get("collected")]
    if not forms:
        print("nothing to collect")
        return 0
    LEDGER_DIR.mkdir(parents=True, exist_ok=True)
    BATCH_DIR.joinpath("results").mkdir(parents=True, exist_ok=True)
    for entry in jobs:
        if entry.get("collected"):
            continue
        job = api.batches.get(name=entry["name"])
        entry["state"] = str(job.state)
        if "SUCCEEDED" not in entry["state"]:
            print(f"  {entry['name']}: not ready ({entry['state']})")
            continue
        dest = getattr(job, "dest", None)
        file_name = getattr(dest, "file_name", None)
        if not file_name:
            print(f"  {entry['name']}: no result file")
            continue
        data = api.files.download(file=file_name)
        raw_path = BATCH_DIR / "results" / f"{entry['submitted']}.jsonl"
        raw_path.write_bytes(data)
        text = data.decode("utf-8", errors="replace")
        verdicts = []
        for line in text.splitlines():
            if not line.strip():
                continue
            key, verdict, defects, error = parse_response(json.loads(line))
            record = {
                "form": key,
                "verdict": verdict,
                "defects": defects,
                "error": error,
                "checked": datetime.now(UTC).date().isoformat(),
                "model": MODEL,
                "batch": entry["name"],
            }
            (LEDGER_DIR / f"{key}.json").write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            verdicts.append((key, verdict, len(defects), error))
        entry["collected"] = True
        entry["results"] = raw_path.name
        for key, verdict, count, error in verdicts:
            note = error or ("PASS" if verdict == "PASS" else f"{verdict} ({count} defects)")
            print(f"  {key}: {note}")
    save_jobs(jobs)
    return 0


def cmd_report(_: argparse.Namespace) -> int:
    files = sorted(LEDGER_DIR.glob("*.json")) if LEDGER_DIR.exists() else []
    passed = [f for f in files if json.loads(f.read_text(encoding="utf-8")).get("verdict") == "PASS"]
    failed = [f for f in files if json.loads(f.read_text(encoding="utf-8")).get("verdict") != "PASS"]
    print(f"checked {len(files)} forms: {len(passed)} PASS, {len(failed)} FAIL")
    for path in failed:
        record = json.loads(path.read_text(encoding="utf-8"))
        print(f"  FAIL {record['form']}:")
        for defect in record.get("defects") or []:
            print(f"    - {defect}")
        if record.get("error"):
            print(f"    ! {record['error']}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    submit = sub.add_parser("submit")
    submit.add_argument("forms", nargs="+")
    submit.set_defaults(func=cmd_submit)
    for name, func in (("status", cmd_status), ("collect", cmd_collect), ("report", cmd_report)):
        child = sub.add_parser(name)
        child.set_defaults(func=func)
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
