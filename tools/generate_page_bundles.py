"""Write prototype/data/<id>.json box bundles for every catalogue form (parallel)."""
from __future__ import annotations

import json
import pathlib
import sys
from concurrent.futures import ProcessPoolExecutor

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))


def build_one(form_id: str) -> tuple[str, str | None]:
    import form_page

    try:
        data = form_page.build(form_id)
        target = form_page.OUT / f"{form_id}.json"
        target.write_text(
            json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
        )
        return form_id, None
    except Exception as error:  # noqa: BLE001
        return form_id, f"{type(error).__name__}: {error}"


def main() -> int:
    catalogue = json.loads((ROOT / "assets" / "catalogue.json").read_text(encoding="utf-8"))
    ids = [entry["id"] for entry in catalogue["forms"]]
    failures = []
    with ProcessPoolExecutor(max_workers=8) as pool:
        for form_id, error in pool.map(build_one, ids):
            if error:
                failures.append((form_id, error))
                print("FAIL", form_id, error)
    print(f"done: {len(ids) - len(failures)}/{len(ids)} bundles")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
