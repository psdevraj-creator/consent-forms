"""Sum Hydrogen batch token usage from target/batch/results/*.jsonl.

    python tools/token_usage.py

Reports raw token counts (prompt, image, thinking, output) and an approximate spend using
the calibrated ~$0.021 per form from the original 5-page calibration form.
"""

from __future__ import annotations

import glob
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
PER_FORM_USD = 0.021  # calibrated on the first 5-page form (11.5k in + 3.4k out)


def main() -> int:
    files = sorted(glob.glob(str(ROOT / "target" / "batch" / "results" / "*.jsonl")))
    forms = 0
    prompt = 0
    thoughts = 0
    total = 0
    image_prompt = 0
    per_file: list[tuple[str, int, int, int]] = []
    for path in files:
        file_forms = 0
        file_prompt = 0
        file_thoughts = 0
        file_total = 0
        with open(path, encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                row = json.loads(line)
                response = row.get("response") or {}
                usage = response.get("usageMetadata") or {}
                if not usage:
                    continue
                file_forms += 1
                file_prompt += usage.get("promptTokenCount", 0)
                file_thoughts += usage.get("thoughtsTokenCount", 0)
                file_total += usage.get("totalTokenCount", 0)
                for detail in usage.get("promptTokensDetails", []) or []:
                    if detail.get("modality") == "IMAGE":
                        image_prompt += detail.get("tokenCount", 0)
        forms += file_forms
        prompt += file_prompt
        thoughts += file_thoughts
        total += file_total
        per_file.append((pathlib.Path(path).name, file_forms, file_prompt, file_total))
    print(f"result files: {len(files)}")
    for name, count, file_prompt, file_total in per_file[-8:]:
        print(f"  {name}: {count} forms, {file_prompt:,} prompt, {file_total:,} total tokens")
    print(f"forms checked: {forms}")
    print(f"prompt tokens: {prompt:,} (image {image_prompt:,})")
    print(f"thinking tokens: {thoughts:,}")
    print(f"total tokens: {total:,}")
    print(f"calibrated estimate: ${forms * PER_FORM_USD:,.2f} total (${PER_FORM_USD:.3f}/form)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
