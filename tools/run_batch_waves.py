"""Run the Hydrogen page checks in waves: prepare screenshots, submit a batch, wait,
collect, repeat — until every clean form has a verdict in docs/page-checks/.

    python tools/run_batch_waves.py --wave-size 25
    python tools/run_batch_waves.py --wave-size 5 --forms id1 id2 ...

Forms that the free census (tools/page_census.py) flagged are not submitted here: they
need fixing first. Already-checked forms (docs/page-checks/<id>.json with a verdict) are
skipped.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import shutil
import subprocess
import sys
import time
import urllib.request
from datetime import UTC, datetime

ROOT = pathlib.Path(__file__).resolve().parent.parent
CHECK = ROOT / "target" / "page-check"
BATCH = ROOT / "target" / "batch"
LEDGER = ROOT / "docs" / "page-checks"
LOG = BATCH / "wave-log.txt"
SHOOT_MANY = CHECK / "shoot-many.cjs"


def log(message: str) -> None:
    line = f"[{datetime.now(UTC).strftime('%H:%M:%S')}] {message}"
    print(line, flush=True)
    BATCH.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")


def ensure_server() -> subprocess.Popen | None:
    try:
        urllib.request.urlopen("http://127.0.0.1:8096/prototype/mirror.html", timeout=3)
        return None
    except Exception:  # noqa: BLE001
        proc = subprocess.Popen(
            [sys.executable, "-m", "http.server", "8096", "--bind", "127.0.0.1"],
            cwd=str(ROOT),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        time.sleep(2.0)
        return proc


def render_papers(form_id: str) -> int:
    import pypdfium2 as pdfium

    out = CHECK / form_id
    out.mkdir(parents=True, exist_ok=True)
    doc = pdfium.PdfDocument(str(ROOT / "forms" / f"{form_id}.pdf"))
    for old in out.glob("paper-p*.png"):
        old.unlink()
    for number in range(len(doc)):
        doc[number].render(scale=1.6).to_pil().save(out / f"paper-p{number + 1}.png")
    return len(doc)


def shoot_webs(ids: list[str]) -> dict:
    BATCH.mkdir(parents=True, exist_ok=True)
    ids_file = BATCH / "shoot-ids.json"
    ids_file.write_text(json.dumps(ids), encoding="utf-8")
    npm = shutil.which("npm.cmd") or shutil.which("npm") or "npm"
    npm_root = subprocess.run(
        [npm, "root", "-g"], capture_output=True, text=True, check=False
    ).stdout.strip()
    node = shutil.which("node") or "node"
    env = {**os.environ, "NODE_PATH": npm_root}
    result = subprocess.run(
        [node, str(SHOOT_MANY), str(ids_file)],
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=60 * 60,
    )
    log("  shoot: " + (result.stdout.strip() or result.stderr.strip())[:300])
    report_path = CHECK / "shoot-many.json"
    if report_path.exists():
        return json.loads(report_path.read_text(encoding="utf-8"))
    return {}


def prepare(wave: list[str], census: dict) -> list[str]:
    """Render the paper pages and screenshot the web pages for a wave; return ready forms."""
    ensure_server()
    for form_id in wave:
        render_papers(form_id)
    shoot = shoot_webs(wave)
    ready = []
    for form_id in wave:
        folder = CHECK / form_id
        papers = sorted(folder.glob("paper-p*.png"))
        webs = sorted(folder.glob("web-p*.png"))
        info = shoot.get(form_id, {})
        record = census.get(form_id, {})
        expected_pages = record.get("pages") or len(papers)
        expected_boxes = sum(record.get("web", [])) if record.get("web") else info.get("boxes")
        ok = (
            not info.get("error")
            and len(papers) == len(webs) == expected_pages
            and info.get("boxes") == expected_boxes
            and not info.get("problems")
        )
        if ok:
            ready.append(form_id)
        else:
            log(f"  NOT READY {form_id}: paper {len(papers)} web {len(webs)} shoot {info}")
    return ready


def wait_for_job(job_name: str, timeout_minutes: int = 60) -> str:
    from google import genai

    api = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    deadline = time.time() + timeout_minutes * 60
    last = ""
    while time.time() < deadline:
        job = api.batches.get(name=job_name)
        state = str(job.state)
        if state != last:
            log(f"  job {job_name}: {state}")
            last = state
        if "SUCCEEDED" in state:
            return "SUCCEEDED"
        if any(word in state for word in ("FAILED", "CANCELLED", "EXPIRED")):
            return state
        time.sleep(20)
    return "TIMEOUT"


def run_wave(wave: list[str], census: dict) -> None:
    log(f"wave of {len(wave)} forms: {wave[0]} .. {wave[-1]}")
    ready = prepare(wave, census)
    if not ready:
        log("  nothing ready in this wave")
        return
    jobs_path = BATCH / "jobs.json"
    known = {
        entry["name"]
        for entry in json.loads(jobs_path.read_text(encoding="utf-8"))
    } if jobs_path.exists() else set()
    submitted = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "check_batch.py"), "submit", *ready],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    if submitted.returncode != 0:
        detail = (submitted.stderr or submitted.stdout or "").strip().splitlines()
        log("  submit FAILED: " + (detail[-1][:300] if detail else "no output"))
        return
    log("  submit: " + (submitted.stdout.strip().splitlines() or [""])[-1])
    jobs = json.loads(jobs_path.read_text(encoding="utf-8"))
    job_name = jobs[-1]["name"]
    if job_name in known:
        log("  submit did not create a new batch job; stopping")
        raise SystemExit(1)
    state = wait_for_job(job_name)
    log(f"  job finished: {state}")
    if state == "SUCCEEDED":
        collected = subprocess.run(
            [sys.executable, str(ROOT / "tools" / "check_batch.py"), "collect"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        for line in (collected.stdout or "").strip().splitlines()[-max(1, len(wave) + 2):]:
            log("  " + line)
    else:
        log("  collect skipped (job did not succeed)")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--wave-size", type=int, default=25)
    parser.add_argument("--forms", nargs="*")
    parser.add_argument("--max-waves", type=int, default=0)
    args = parser.parse_args()

    census_path = ROOT / "target" / "page-census.json"
    census_list = json.loads(census_path.read_text(encoding="utf-8")) if census_path.exists() else []
    census = {record["id"]: record for record in census_list}
    catalogue = json.loads((ROOT / "assets" / "catalogue.json").read_text(encoding="utf-8"))
    order = [entry["id"] for entry in catalogue["forms"]]

    if args.forms:
        todo = list(args.forms)
    else:
        todo = []
        for form_id in order:
            record = census.get(form_id)
            if not record or record.get("error") or not record.get("boxes_match") or record.get("no_pos"):
                continue
            ledger = LEDGER / f"{form_id}.json"
            if ledger.exists():
                verdict = {}
                try:
                    verdict = json.loads(ledger.read_text(encoding="utf-8"))
                except Exception as error:  # noqa: BLE001
                    log(f"  unreadable ledger {ledger.name}: {error}")
                if verdict.get("verdict") == "PASS":
                    continue
            todo.append(form_id)

    log(f"to check: {len(todo)} forms; wave size {args.wave_size}")
    if not todo:
        return 0

    if not SHOOT_MANY.exists():
        raise SystemExit(f"missing {SHOOT_MANY}")

    waves = 0
    while todo:
        wave = todo[: args.wave_size]
        todo = todo[args.wave_size:]
        run_wave(wave, census)
        waves += 1
        if args.max_waves and waves >= args.max_waves:
            break
    log("all waves done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
