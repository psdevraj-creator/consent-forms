"""Run the form census across parallel worker processes and merge the results."""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
TARGET = ROOT / "target"
WORKERS = int(sys.argv[1]) if len(sys.argv) > 1 else min(8, os.cpu_count() or 4)


def main() -> int:
    catalogue = json.loads((ROOT / "assets" / "catalogue.json").read_text(encoding="utf-8"))
    ids = [entry["id"] for entry in catalogue["forms"]]
    chunks = [ids[i::WORKERS] for i in range(WORKERS)]
    procs: list[tuple[int, subprocess.Popen, pathlib.Path]] = []
    for index, chunk in enumerate(chunks):
        out_path = TARGET / f"census-chunk-{index}.json"
        env = dict(os.environ)
        env["PAGE_CENSUS_OUT"] = str(out_path)
        with open(
            TARGET / f"census-chunk-{index}.log", "w", encoding="utf-8"
        ) as log:
            proc = subprocess.Popen(
                [sys.executable, str(ROOT / "tools" / "page_census.py"), *chunk],
                cwd=str(ROOT),
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
        procs.append((index, proc, out_path))
    failed = False
    for index, proc, out_path in procs:
        code = proc.wait()
        print(f"chunk {index} exit {code}", flush=True)
        if code != 0:
            failed = True
    by_id: dict[str, dict] = {}
    for _, _, out_path in procs:
        if not out_path.exists():
            continue
        for record in json.loads(out_path.read_text(encoding="utf-8")):
            by_id[record["id"]] = record
    merged = [by_id[form_id] for form_id in ids if form_id in by_id]
    (TARGET / "page-census.json").write_text(
        json.dumps(merged, indent=1) + "\n", encoding="utf-8"
    )
    bad = [
        r
        for r in merged
        if r.get("error") or not r.get("boxes_match") or r.get("no_pos")
    ]
    print(
        f"done: {len(merged)} forms, {len(merged) - len(bad)} clean, {len(bad)} to check"
    )
    for record in bad:
        print(
            record["id"],
            record.get("boxes_match"),
            record.get("printed"),
            record.get("web"),
            record.get("no_pos"),
            record.get("error"),
        )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
