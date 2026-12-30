"""Build the web-page content for one consent form, from the printed PDF page by page.

The page must mirror the paper: the form's own headings, wording, order and every printed
tick box, page 1 to the last page. This reads each PDF page, follows its columns
(vertical rules, and the two side-effect columns where the paper has no rule), and emits
an ordered list of blocks per page:

    title / heading / para / ticks / choice_row / instruction / field / footer

The web page prototype (prototype/mirror.html) renders those blocks with real controls:
check boxes, write-in fields and a "Tick all" for the side-effect block.

    python tools/mirror_page.py <form-id>
    # writes prototype/data/<form-id>.mirror.json and prints a summary
"""

from __future__ import annotations

import html
import json
import pathlib
import re
import sys

import pdfplumber
from form_page import page_boxes
from visibility import filter_hidden

ROOT = pathlib.Path(__file__).resolve().parent.parent
FORMS = ROOT / "forms"
OUT = ROOT / "prototype" / "data"

ROW_TOLERANCE = 2.5
BOLD_MARKERS = ("-b", "bold", "semibold", "medi", "black", "heavy", "demi")
HEADING_SIZE = 12.0
TITLE_SIZE = 20.0
SECTION_WORDS = re.compile(r"(side[\s-]?effects?|risks?|continued)", re.IGNORECASE)


def is_bold(font: str) -> bool:
    lowered = font.lower()
    if any(marker in lowered for marker in BOLD_MARKERS):
        return True
    # Weight-named families (e.g. MuseoSansRounded-500/-700, OpenSans-600) are bold from
    # 500 upward; headings in those families are set at 12 pt or more, so regular 500
    # body text at 10 pt is not mistaken for a heading.
    return bool(re.search(r"(?:[-_ ]|^)(?:5|6|7|8|9)00\b", lowered))


def is_box_word(word: dict) -> bool:
    return "webding" in word["fontname"].lower() and word["text"].strip().lower() in ("c", "o")


def is_instruction_word(word: dict) -> bool:
    return "wingdings" in word["fontname"].lower()


def drop_overlapped_marks(words: list[dict]) -> list[dict]:
    """Drop a stray single alphanumeric glyph printed on top of another word."""
    drop: set[int] = set()
    for word in words:
        text = word["text"].strip()
        if len(text) != 1 or not text.isalnum():
            continue
        area = (word["x1"] - word["x0"]) * (word["bottom"] - word["top"])
        if area <= 0:
            continue
        for other in words:
            if other is word or len(other["text"].strip()) <= 1:
                continue
            overlap_x = min(word["x1"], other["x1"]) - max(word["x0"], other["x0"])
            overlap_y = min(word["bottom"], other["bottom"]) - max(
                word["top"], other["top"]
            )
            if overlap_x > 0 and overlap_y > 0 and overlap_x * overlap_y > area * 0.5:
                drop.add(id(word))
                break
    return [word for word in words if id(word) not in drop]


def rows_of(words: list[dict]) -> list[dict]:
    rows: list[dict] = []
    for word in sorted(words, key=lambda item: item["top"]):
        previous_top = max((w["top"] for w in rows[-1]["words"]), default=word["top"]) if rows else None
        if rows and abs(word["top"] - previous_top) <= ROW_TOLERANCE:
            # Some PDFs draw the same word twice at the same spot (an overprinted column):
            # keep one.
            if any(
                existing["text"] == word["text"]
                and abs(existing["x0"] - word["x0"]) < 4.0
                and abs(existing["top"] - word["top"]) < 3.0
                for existing in rows[-1]["words"]
            ):
                continue
            rows[-1]["words"].append(word)
            rows[-1]["top"] = min(rows[-1]["top"], word["top"])
            rows[-1]["bottom"] = max(rows[-1]["bottom"], word["bottom"])
        else:
            rows.append({"top": word["top"], "bottom": word["bottom"], "words": [word]})
    for row in rows:
        row["words"].sort(key=lambda item: item["x0"])
        merged: list[dict] = []
        for word in row["words"]:
            if (
                merged
                and word["x0"] - merged[-1]["x1"] <= 0.6
                and not is_bare_rule(word["text"].strip())
                and not is_bare_rule(merged[-1]["text"].strip())
                and (
                    len(word["text"]) == 1
                    or len(merged[-1]["text"]) == 1
                    or any(ord(ch) > 127 for ch in word["text"])
                    or any(ord(ch) > 127 for ch in merged[-1]["text"])
                    or word["fontname"]
                    != merged[-1].get("_last_font", merged[-1]["fontname"])
                )
            ):
                prev = merged[-1]
                merged[-1] = {
                    **prev,
                    "text": prev["text"] + word["text"],
                    "x1": max(prev["x1"], word["x1"]),
                    "top": min(prev["top"], word["top"]),
                    "bottom": max(prev["bottom"], word["bottom"]),
                    "_last_font": word["fontname"],
                }
            else:
                merged.append(dict(word))
        row["words"] = merged
    # A lone punctuation mark (e.g. an enlarged ":" suffix) can sit a few points off the
    # line it belongs to: attach it to the horizontally adjacent neighbouring row.
    cleaned: list[dict] = []
    index = 0
    while index < len(rows):
        row = rows[index]
        text = "".join(w["text"] for w in row["words"]).strip()
        is_punct = 0 < len(text) <= 2 and all(ch in ":;,.!?" for ch in text)
        if is_punct:
            x0 = min(w["x0"] for w in row["words"])
            attached = False
            for neighbour in (index + 1, index - 1):
                if neighbour < 0 or neighbour >= len(rows):
                    continue
                other = rows[neighbour]
                if any(
                    abs(row["top"] - word["top"]) <= 10
                    and -2 <= x0 - word["x1"] <= 8
                    for word in other["words"]
                ):
                    other["words"].extend(row["words"])
                    other["words"].sort(key=lambda item: item["x0"])
                    other["top"] = min(other["top"], row["top"])
                    other["bottom"] = max(other["bottom"], row["bottom"])
                    attached = True
                    break
            if attached:
                index += 1
                continue
        cleaned.append(row)
        index += 1
    # Invisible form-field underlines from a neighbouring column can land on top of a line
    # of text: drop any bare rule that overlaps real words on the same row.
    for row in cleaned:
        text_words = [
            word for word in row["words"] if not is_bare_rule(word["text"].strip())
        ]
        if not text_words:
            continue
        row["words"] = [
            word
            for word in row["words"]
            if not (
                is_bare_rule(word["text"].strip())
                and any(
                    min(word["x1"], other["x1"]) - max(word["x0"], other["x0"]) > 2.0
                    for other in text_words
                )
            )
        ]
    return cleaned


def tidy(text: str) -> str:
    """A full stop or comma extracted as its own word sits tight against the word before."""
    return re.sub(r"\s+([.,;])", r"\1", text)


def row_text(words: list[dict]) -> str:
    parts: list[str] = []
    previous: dict | None = None
    for word in sorted(words, key=lambda item: item["x0"]):
        # A glyph whose font changes mid-word ("P" + "atient", "Waldenstr" + "ö" + "m's")
        # touches its neighbour: keep it inside the word. Ordinary words that merely
        # touch across a column boundary ("made" + "4.") keep their space.
        if previous is not None:
            touching = word["x0"] - previous["x1"] <= 0.6
            glue = touching and (
                len(word["text"]) == 1
                or len(previous["text"]) == 1
                or any(ord(ch) > 127 for ch in word["text"])
                or any(ord(ch) > 127 for ch in previous["text"])
                or word.get("fontname", "") != previous.get("fontname", "")
            )
            if not glue:
                parts.append(" ")
        parts.append(word["text"])
        previous = word
    return tidy("".join(parts))


def footer_top_for(rows: list[dict], page_height: float) -> float:
    """Where the small-print footer begins: the row printing "To be retained" or "Date of
    issue" near the bottom, else the first small-type row near the bottom."""
    anchored = [
        row["top"]
        for row in rows
        if row["top"] > page_height * 0.8
        and (
            "to be retained" in row_text(row["words"]).lower()
            or "date of issue" in row_text(row["words"]).lower()
        )
    ]
    if anchored:
        return min(anchored)
    small = []
    for row in rows:
        if row["top"] <= page_height * 0.85:
            continue
        sizes = sorted(word["size"] for word in row["words"])
        median = sizes[len(sizes) // 2]
        if median <= 9.9 and not re.search(r"\d+\s+of\s+\d+$", row_text(row["words"]).strip()):
            small.append(row["top"])
    return min(small) if small else page_height * 0.9


def has_heading(row: dict, min_size: float = HEADING_SIZE) -> bool:
    return any(is_bold(word["fontname"]) and word["size"] >= min_size for word in row["words"])


def core_words(words: list[dict]) -> list[dict]:
    """Drop the words that print the 'Patient identifier/label' sticker label, even
    when they are interleaved with a neighbouring text line."""
    drop: set[int] = set()
    for index, word in enumerate(words):
        lower = word["text"].lower()
        if "identifier" in lower and "label" in lower:
            drop.add(index)
            for back in range(index - 1, -1, -1):
                if words[back]["text"].strip() == "Patient":
                    drop.add(back)
                    break
    return [word for index, word in enumerate(words) if index not in drop]


def is_subheading(row: dict) -> bool:
    """A short all-bold line in smaller type ("Before surgery:", "Commonly, …:"): a
    sub-heading inside a section, not a tick option."""
    words = row["words"]
    if not words or len(words) > 8:
        return False
    if any(is_box_word(w) or is_instruction_word(w) for w in words):
        return False
    if not all(is_bold(w["fontname"]) for w in words):
        return False
    text = row_text(words).strip()
    if len(text) > 60:
        return False
    if text.endswith(":"):
        return text.count(":") == 1
    return (
        ":" not in text
        and len(text) <= 50
        and len(words) <= 5
        and text[:1].isupper()
        and (text[-1:].isalnum() or text.endswith(")"))
    )


def vertical_rules(page) -> list[dict]:
    words = page.extract_words()
    rules = []
    for line in page.lines:
        if abs(line["x0"] - line["x1"]) < 1.5 and abs(line["bottom"] - line["top"]) > 60:
            x = (line["x0"] + line["x1"]) / 2.0
            top, bottom = line["top"], line["bottom"]
            # A real column divider has text on both sides; a box border does not.
            left = any(w["x1"] < x for w in words if top <= w["top"] <= bottom)
            right = any(w["x0"] > x for w in words if top <= w["top"] <= bottom)
            if left and right:
                rules.append({"x": x, "top": top, "bottom": bottom})
    merged: list[dict] = []
    for rule in sorted(rules, key=lambda item: item["top"]):
        twin = None
        for existing in merged:
            if (
                abs(existing["x"] - rule["x"]) < 12.0
                and rule["top"] < existing["bottom"]
                and rule["bottom"] > existing["top"]
            ):
                twin = existing
                break
        if twin is not None:
            twin["x"] = (twin["x"] + rule["x"]) / 2.0
            twin["top"] = min(twin["top"], rule["top"])
            twin["bottom"] = max(twin["bottom"], rule["bottom"])
        else:
            merged.append(dict(rule))
    return sorted(merged, key=lambda rule: rule["top"])


def graphic_rule_words(page, words: list[dict]) -> list[dict]:
    """Some templates print write-in lines as drawn rules rather than underscore text.
    On a page with no underscore rule words at all, every free-standing horizontal rule
    (not the edge of a box or table) becomes a rule word. On a page that does use
    underscore rules, only a short drawn rule printed inline between words on one line
    (e.g. "Every ____ weeks") becomes a rule word."""
    has_underscores = any(is_bare_rule(word["text"].strip()) for word in words)
    verticals = [
        line
        for line in page.lines
        if abs(line["x0"] - line["x1"]) < 1.5 and line["bottom"] - line["top"] > 4
    ]
    segments: list[tuple[float, float, float]] = []
    for line in page.lines:
        if abs(line["bottom"] - line["top"]) < 1.5 and line["x1"] - line["x0"] >= 20:
            segments.append((line["x0"], line["x1"], (line["top"] + line["bottom"]) / 2.0))
    for rect in page.rects:
        if rect["bottom"] - rect["top"] < 2.5 and rect["x1"] - rect["x0"] >= 20:
            segments.append((rect["x0"], rect["x1"], (rect["top"] + rect["bottom"]) / 2.0))
    out: list[dict] = []
    seen: set[tuple[int, int, int]] = set()

    def footer_rule(x0: float, x1: float, y: float) -> bool:
        if y <= page.height - 75.0:
            return False
        row_segments = sorted(
            (sx0, sx1) for sx0, sx1, sy in segments if abs(sy - y) <= 2.0
        )
        groups: list[list[float]] = []
        for sx0, sx1 in row_segments:
            if groups and sx0 - groups[-1][1] <= 15.0:
                groups[-1][1] = max(groups[-1][1], sx1)
            else:
                groups.append([sx0, sx1])
        return any(
            group[0] <= x0 + 1.0
            and group[1] >= x1 - 1.0
            and group[1] - group[0] > page.width * 0.75
            for group in groups
        )

    for x0, x1, y in segments:
        if x1 - x0 < 25:
            continue
        if footer_rule(x0, x1, y):
            continue
        key = (round(x0), round(x1), round(y))
        if key in seen:
            continue
        seen.add(key)
        touches = any(
            vertical["top"] - 4 <= y <= vertical["bottom"] + 4
            and (
                abs(vertical["x0"] - x0) <= 3.8
                or abs(vertical["x0"] - x1) <= 3.8
                or x0 - 1.0 <= vertical["x0"] <= x1 + 1.0
            )
            for vertical in verticals
        )
        if touches:
            continue
        if has_underscores:
            left: dict | None = None
            right: dict | None = None
            for word in words:
                if (
                    is_bare_rule(word["text"].strip())
                    or is_box_word(word)
                    or is_instruction_word(word)
                ):
                    continue
                if not (word["top"] - 2 <= y <= word["bottom"] + 5):
                    continue
                if -1.0 <= x0 - word["x1"] <= 14.0 and (
                    left is None or word["x1"] > left["x1"]
                ):
                    left = word
                if -1.0 <= word["x0"] - x1 <= 14.0 and (
                    right is None or word["x0"] < right["x0"]
                ):
                    right = word
            if left is None or right is None:
                continue
            top = min(left["top"], right["top"])
            bottom = max(left["bottom"], right["bottom"])
        else:
            # An underline drawn under printed words (e.g. a hyperlink) is not a
            # write-in line.
            overlaps_text = any(
                not is_bare_rule(word["text"].strip())
                and not is_box_word(word)
                and word["top"] - 2.0 <= y <= word["bottom"] + 5.0
                and min(x1, word["x1"]) - max(x0, word["x0"]) > 8.0
                for word in words
            )
            if overlaps_text:
                continue
            top = y
            bottom = y + 2.0
        out.append(
            {
                "text": "____________________",
                "x0": x0,
                "x1": x1,
                "top": top,
                "bottom": bottom,
                "fontname": "GraphicRule",
                "size": 8.0,
            }
        )
    return out


def clean_boundary(rows: list[dict], page_width: float) -> float | None:
    """A vertical x near the middle of the page that the fewest words cross; the middle
    of the widest run of such x. A stray footer word may cross, so a few crossings are
    tolerated when nothing cleaner exists."""
    low, high = int(page_width * 0.40), int(page_width * 0.70)
    counts: list[tuple[int, int]] = []
    for boundary in range(low, high):
        crossing = sum(
            1 for row in rows for word in row["words"] if word["x0"] < boundary < word["x1"]
        )
        counts.append((boundary, crossing))
    if not counts:
        return None
    minimum = min(count for _, count in counts)
    if minimum > 3:
        return None
    best_run: list[int] = []
    run: list[int] = []
    for boundary, count in counts:
        if count == minimum:
            run.append(boundary)
            if len(run) > len(best_run):
                best_run = run[:]
        else:
            run = []
    return (best_run[0] + best_run[-1]) / 2.0


def split_row(row: dict, boundary: float) -> tuple[list[dict], list[dict]]:
    left_words = [w for w in row["words"] if (w["x0"] + w["x1"]) / 2.0 < boundary]
    right_words = [w for w in row["words"] if (w["x0"] + w["x1"]) / 2.0 >= boundary]
    return left_words, right_words


def split_rows(rows: list[dict], boundary: float) -> tuple[list[dict], list[dict]]:
    left: list[dict] = []
    right: list[dict] = []
    for row in rows:
        left_words = [w for w in row["words"] if w["x0"] < boundary]
        right_words = [w for w in row["words"] if w["x0"] >= boundary]
        if left_words:
            left.append({"top": row["top"], "bottom": row["bottom"], "words": left_words})
        if right_words:
            right.append({"top": row["top"], "bottom": row["bottom"], "words": right_words})
    return left, right


def heading_size(row: dict) -> float:
    sizes = [w["size"] for w in row["words"] if is_bold(w["fontname"])]
    return max(sizes) if sizes else 0.0


def sort_boxes(boxes: list[dict], x: float) -> tuple[list[dict], list[dict]]:
    left = [b for b in boxes if (b["x0"] + b["x1"]) / 2.0 < x]
    right = [b for b in boxes if (b["x0"] + b["x1"]) / 2.0 >= x]
    return left, right


def _column_index(rule_xs: list[float], cx: float) -> int:
    return max(0, sum(1 for value in rule_xs if value <= cx) - 1)


def rt_matrix_page_streams(page, rows: list[dict], boxes: list[dict]) -> list[dict] | None:
    """Radiotherapy side-effect tables: item labels in a left column and four or five
    tick-box columns (Expected / Common / Less common / Rare / Not applicable) divided
    by vertical rules. Built as one matrix block; text above the table is read first."""
    footer_top = footer_top_for(rows, page.height)
    column_boxes = [
        box
        for box in boxes
        if box["top"] < footer_top and (box["x0"] + box["x1"]) / 2.0 > page.width * 0.25
    ]
    if len(column_boxes) < 8:
        return None
    centers_sorted = sorted((box["x0"] + box["x1"]) / 2.0 for box in column_boxes)
    clusters: list[list[float]] = []
    for center in centers_sorted:
        if clusters and center - clusters[-1][-1] <= 25.0:
            clusters[-1].append(center)
        else:
            clusters.append([center])
    if len(clusters) < 4 or len(clusters) > 6:
        return None
    cluster_centers = [sum(cluster) / len(cluster) for cluster in clusters]
    gaps = [
        cluster_centers[index + 1] - cluster_centers[index]
        for index in range(len(cluster_centers) - 1)
    ]
    if min(gaps) < 40.0:
        return None
    boundaries = [
        (cluster_centers[index] + cluster_centers[index + 1]) / 2.0
        for index in range(len(cluster_centers) - 1)
    ]
    left_edge = 2.0 * cluster_centers[0] - boundaries[0]
    right_edge = 2.0 * cluster_centers[-1] - boundaries[-1]
    edges = [left_edge, *boundaries, right_edge]
    if left_edge < page.width * 0.25:
        return None
    first_box_top = min(box["top"] for box in column_boxes)
    header_rows = [
        row
        for row in rows
        if row["top"] < min(first_box_top, footer_top) - 1.0
        and row["top"] >= first_box_top - 140.0
        and [
            word for word in row["words"] if not is_bare_rule(word["text"].strip())
        ]
        and all(
            (word["x0"] + word["x1"]) / 2.0 >= left_edge - 12.0
            for word in row["words"]
            if not is_bare_rule(word["text"].strip())
        )
    ]
    if not header_rows:
        return None
    header_rows.sort(key=lambda row: row["top"])
    matrix_start = header_rows[0]["top"] - 4.0
    column_count = len(cluster_centers)

    def column_for(cx: float) -> int:
        for index in range(column_count):
            if cx < edges[index + 1]:
                return index
        return column_count - 1
    labels: list[list[str]] = [[] for _ in range(column_count)]
    notes: list[list[str]] = [[] for _ in range(column_count)]
    for row_index, row in enumerate(header_rows):
        for word in row["words"]:
            if is_bare_rule(word["text"].strip()):
                continue
            cx = (word["x0"] + word["x1"]) / 2.0
            if cx < left_edge - 12.0:
                continue
            column = column_for(cx)
            target = labels if row_index == 0 else notes
            target[column].append(word["text"].strip())
    columns = []
    for column in range(column_count):
        label = " ".join(labels[column]).strip()
        note = " ".join(notes[column]).strip()
        if note and label and note[:1].islower():
            label = (label + " " + note).strip()
            note = ""
        columns.append({"label": label, "note": note})
    header_ids = {id(row) for row in header_rows}
    aligned_left_x: list[float] = []
    for row in rows:
        if row["top"] < matrix_start or row["top"] >= footer_top or id(row) in header_ids:
            continue
        left_words = [
            word
            for word in row["words"]
            if (word["x0"] + word["x1"]) / 2.0 < left_edge - 2.0
            and not is_box_word(word)
            and not is_instruction_word(word)
            and not is_bare_rule(word["text"].strip())
        ]
        if not left_words:
            continue
        row_middle = (row["top"] + row["bottom"]) / 2.0
        if any(
            box["top"] < footer_top
            and abs(
                (box["top"] + box.get("bottom", box["top"] + 9.0)) / 2.0 - row_middle
            )
            <= 8.0
            for box in boxes
        ):
            aligned_left_x.append(min(word["x0"] for word in left_words))
    item_indent = min(aligned_left_x) if aligned_left_x else 43.5
    last_box_top = max(box["top"] for box in column_boxes)
    matrix_end = last_box_top + 20.0
    matrix_rows: list[dict] = []
    item_rows: list[dict] = []
    current: dict | None = None
    current_is_group = False
    previous_left_top = 0.0
    for row in rows:
        if (
            row["top"] < matrix_start
            or row["top"] >= footer_top
            or row["top"] > matrix_end
            or id(row) in header_ids
        ):
            continue
        left_words = [
            word
            for word in row["words"]
            if (word["x0"] + word["x1"]) / 2.0 < left_edge - 2.0
            and not is_box_word(word)
            and not is_instruction_word(word)
            and not is_bare_rule(word["text"].strip())
        ]
        if not left_words:
            continue
        text = row_text(left_words).strip()
        x0 = min(word["x0"] for word in left_words)
        gap = row["top"] - previous_left_top
        row_middle = (row["top"] + row["bottom"]) / 2.0
        has_near_box = any(
            box["top"] < footer_top
            and abs(
                (box["top"] + box.get("bottom", box["top"] + 9.0)) / 2.0 - row_middle
            )
            <= 8.0
            for box in boxes
        )
        is_group = (
            not has_near_box
            and (x0 < item_indent - 4.0 or (text.endswith(":") and gap > 13.0))
        )
        if is_group:
            if current_is_group and matrix_rows and gap <= 16.0:
                matrix_rows[-1]["text"] = join_lines(matrix_rows[-1]["text"], text)
                matrix_rows[-1]["bottom"] = max(matrix_rows[-1]["bottom"], row["bottom"])
            else:
                matrix_rows.append(
                    {
                        "group": True,
                        "text": text,
                        "top": row["top"],
                        "bottom": row["bottom"],
                    }
                )
            current = None
            current_is_group = True
            previous_left_top = row["top"]
            continue
        if current is None or current_is_group or gap > 13.0:
            current = {
                "text": text,
                "cells": [None] * column_count,
                "top": row["top"],
                "bottom": row["bottom"],
            }
            matrix_rows.append(current)
            item_rows.append(current)
        else:
            current["text"] = join_lines(current["text"], text)
            current["bottom"] = max(current["bottom"], row["bottom"])
        current_is_group = False
        previous_left_top = row["top"]
    if not item_rows:
        return None
    for box in boxes:
        if box["top"] >= footer_top:
            continue
        cx = (box["x0"] + box["x1"]) / 2.0
        if cx < left_edge - 5.0:
            continue
        y = (box["top"] + box.get("bottom", box["top"] + 9.0)) / 2.0
        best: dict | None = None
        best_distance = 1e9
        for item in item_rows:
            low = item["top"] - 4.0
            high = item["bottom"] + 6.0
            distance = 0.0 if low <= y <= high else min(abs(y - low), abs(y - high))
            if distance < best_distance:
                best_distance = distance
                best = item
        if best is None or best_distance > 12.0:
            continue
        column = column_for(cx)
        if best["cells"][column] is None:
            best["cells"][column] = {"id": box["id"]}
    assigned = {
        cell["id"]
        for entry in matrix_rows
        for cell in entry.get("cells", [])
        if cell is not None
    }
    orphan_groups: dict[int, list[dict]] = {}
    for box in boxes:
        if (
            box["top"] < matrix_start
            or box["top"] >= footer_top
            or box["top"] > matrix_end
            or box["id"] in assigned
        ):
            continue
        cx = (box["x0"] + box["x1"]) / 2.0
        if cx < left_edge - 5.0:
            continue
        key = round(box["top"] / 6.0) * 6
        orphan_groups.setdefault(key, []).append(box)
    for key in sorted(orphan_groups):
        group_boxes = orphan_groups[key]
        cells: list[dict | None] = [None] * column_count
        top = min(box["top"] for box in group_boxes)
        for box in sorted(group_boxes, key=lambda b: (b["x0"] + b["x1"]) / 2.0):
            cx = (box["x0"] + box["x1"]) / 2.0
            column = column_for(cx)
            if cells[column] is None:
                cells[column] = {"id": box["id"]}
        matrix_rows.append({"text": "", "cells": cells, "top": top, "bottom": top + 10.0})
    for entry in matrix_rows:
        if not entry.get("group") and not any(entry.get("cells", [])):
            entry["group"] = True
            entry.pop("cells", None)
    matrix_rows.sort(key=lambda entry: entry.get("top", 0.0))
    merged_matrix_rows: list[dict] = []
    row_index = 0
    while row_index < len(matrix_rows):
        entry = matrix_rows[row_index]
        if (
            entry.get("group")
            and not any(entry.get("cells", []))
            and row_index + 1 < len(matrix_rows)
            and any(matrix_rows[row_index + 1].get("cells", []))
            and (
                (entry.get("text") or "").rstrip().endswith(":")
                or (matrix_rows[row_index + 1].get("text") or "")[:1].islower()
            )
        ):
            nxt = dict(matrix_rows[row_index + 1])
            nxt["text"] = join_lines(
                entry.get("text", "").strip(), (nxt.get("text") or "").strip()
            ).strip()
            merged_matrix_rows.append(nxt)
            row_index += 2
            continue
        merged_matrix_rows.append(entry)
        row_index += 1
    matrix_rows = merged_matrix_rows
    page_number = getattr(page, "page_number", 0)
    left_rules: list[dict] = []
    for obj in list(page.lines) + list(page.rects):
        width = obj["x1"] - obj["x0"]
        height = obj["bottom"] - obj["top"]
        if (
            height <= 2.5
            and width >= 20.0
            and obj["x0"] < left_edge - 5.0
            and obj["x1"] <= left_edge + 5.0
            and matrix_start < obj["top"] < footer_top
        ):
            left_rules.append(
                {
                    "x0": obj["x0"],
                    "x1": obj["x1"],
                    "top": obj["top"],
                    "bottom": obj["bottom"],
                }
            )
    for seg in sorted(left_rules, key=lambda s: s["top"]):
        candidates = [
            entry
            for entry in matrix_rows
            if any(entry.get("cells", []))
            and entry.get("top", 0.0) <= seg["top"] + 2.0
        ]
        if not candidates:
            continue
        item = max(candidates, key=lambda entry: entry.get("top", 0.0))
        if seg["top"] - item.get("top", 0.0) > 120.0:
            continue
        item_text = item.get("text") or ""
        if item_text.rstrip().endswith(":") or "specifically" in item_text.lower():
            item["write_in"] = True
            item["pos"] = rule_pos(seg, page.height, page_number)
            item["write_key"] = f"matrix-p{page_number}-{round(item['top'])}"
    for entry in matrix_rows:
        entry.pop("top", None)
        entry.pop("bottom", None)
    block = {"kind": "matrix", "columns": columns, "rows": matrix_rows}
    streams: list[dict] = []
    pre_rows = [row for row in rows if row["top"] < matrix_start]
    pre_boxes = [box for box in boxes if box["top"] < matrix_start]
    if pre_rows:
        streams.append({"rows": pre_rows, "boxes": pre_boxes})
    streams.append({"rows": [], "boxes": [], "special_block": block})
    post_rows = [row for row in rows if row["top"] > matrix_end]
    post_boxes = [box for box in boxes if box["top"] > matrix_end]
    if post_rows:
        confirm_text = ""
        has_initials = False
        other_rows = []
        for row in post_rows:
            if row["top"] >= footer_top:
                continue
            text = row_text(row["words"]).strip()
            lower = text.lower()
            tokens = [w["text"].strip().lower() for w in row["words"]]
            if "confirm that i have had" in lower:
                confirm_text = text
            elif tokens and all(tok in ("patient", "initials") for tok in tokens) and max(
                w["x0"] for w in row["words"]
            ) > page.width * 0.6:
                has_initials = True
            elif "confirm that i have had" not in lower and not (
                tokens and all(tok in ("patient", "initials") for tok in tokens)
            ):
                other_rows.append(row)
        if confirm_text and has_initials:
            page_number = getattr(page, "page_number", 0)
            if other_rows:
                streams.append({"rows": other_rows, "boxes": post_boxes})
                heading_text = ""
                for row in other_rows:
                    row_text_value = row_text(row["words"]).strip()
                    if "specific risks" in row_text_value.lower():
                        heading_text = join_lines(heading_text, row_text_value)
                if heading_text:
                    streams.append(
                        {
                            "rows": [],
                            "boxes": [],
                            "special_block": {
                                "kind": "field",
                                "key": f"rt-field-p{page_number}-specific",
                                "label": heading_text,
                                "form": "text",
                                "multiline": True,
                                "hide_label": True,
                                "pos": {
                                    "page": page_number,
                                    "x": 40.0,
                                    "y": round(
                                        page.height
                                        - (
                                            max(r["bottom"] for r in other_rows)
                                            + 20.0
                                        ),
                                        2,
                                    ),
                                    "w": round(page.width - 80.0, 2),
                                },
                            },
                        }
                    )
            streams.append(
                {"rows": [], "boxes": [], "special_block": {"kind": "para", "text": confirm_text}}
            )
            rects = [
                rect
                for rect in page.rects
                if rect["x0"] > page.width * 0.6
                and rect["top"] > footer_top - 100
                and rect["x1"] - rect["x0"] > 25
            ]
            pos = None
            if rects:
                rect = max(rects, key=lambda item: item["x0"])
                pos = {
                    "page": page_number,
                    "x": round(rect["x0"], 2),
                    "y": round(page.height - rect["bottom"], 2),
                    "w": round(rect["x1"] - rect["x0"], 2),
                }
            field = {
                "kind": "field",
                "key": f"rt-field-p{page_number}-initials",
                "label": "Patient initials",
                "form": "text",
            }
            if pos:
                field["pos"] = pos
            streams.append({"rows": [], "boxes": [], "special_block": field})
        else:
            streams.append({"rows": post_rows, "boxes": post_boxes})
    return streams


def rt_bands_page_streams(page, rows: list[dict], boxes: list[dict]) -> list[dict] | None:
    """Radiotherapy frequency-band lists: frequency labels (Expected 50%–100%,
    Common 10%–50%, ...) in a narrow left column behind one vertical rule, tick-box
    items in the right column. Rebuilt as one group per frequency band."""
    rules = [rule for rule in vertical_rules(page) if rule["bottom"] - rule["top"] > 180]
    if len(rules) != 1:
        return None
    rule_x = rules[0]["x"]
    if not (page.width * 0.15 <= rule_x <= page.width * 0.32):
        return None
    footer_top = footer_top_for(rows, page.height)
    boxes = [box for box in boxes if box["top"] < footer_top]
    left_boxes = [b for b in boxes if (b["x0"] + b["x1"]) / 2.0 < rule_x]
    right_boxes = [b for b in boxes if (b["x0"] + b["x1"]) / 2.0 >= rule_x]
    if left_boxes or len(right_boxes) < 3:
        return None
    centers = [(b["x0"] + b["x1"]) / 2.0 for b in right_boxes]
    if max(centers) - min(centers) > 25.0:
        return None
    keywords = {
        "expected",
        "definite",
        "very common",
        "common",
        "less common",
        "uncommon",
        "occasional",
        "rare",
    }
    keyword_tops: list[float] = []
    for row in rows:
        if row["top"] >= footer_top:
            continue
        left = [
            w
            for w in row["words"]
            if (w["x0"] + w["x1"]) / 2.0 < rule_x and not is_box_word(w)
        ]
        text = row_text(left).strip().lower().rstrip(":")
        if text in keywords:
            keyword_tops.append(row["top"])
    if not keyword_tops:
        return None
    region_start = min(min(keyword_tops), min(box["top"] for box in right_boxes)) - 3.0
    pre_rows = [row for row in rows if row["top"] < region_start]
    pre_boxes = [box for box in boxes if box["top"] < region_start]
    region_boxes = [box for box in boxes if box["top"] >= region_start]
    region_rows = [row for row in rows if region_start <= row["top"] < footer_top]
    row_boxes_map: dict[int, list[dict]] = {id(row): [] for row in region_rows}
    for box in region_boxes:
        nearest = min(region_rows, key=lambda row: abs(row["top"] - box["top"]), default=None)
        if nearest is not None and abs(nearest["top"] - box["top"]) <= 12.0:
            row_boxes_map[id(nearest)].append(box)
    bands: list[dict] = []
    items: list[dict] = []
    leftover_rows: list[dict] = []
    trailing_start: float | None = None
    for row in rows:
        if row["top"] < region_start or row["top"] >= footer_top:
            continue
        if trailing_start is not None and row["top"] >= trailing_start - 1.0:
            continue
        left_words = [
            w
            for w in row["words"]
            if (w["x0"] + w["x1"]) / 2.0 < rule_x
            and not is_box_word(w)
            and not is_instruction_word(w)
            and not is_bare_rule(w["text"].strip())
        ]
        right_words = [
            w
            for w in row["words"]
            if (w["x0"] + w["x1"]) / 2.0 >= rule_x
            and not is_box_word(w)
            and not is_instruction_word(w)
            and not is_bare_rule(w["text"].strip())
        ]
        row_boxes = row_boxes_map.get(id(row), [])
        left_text = row_text(left_words).strip()
        if (
            left_text
            and bands
            and "%" not in left_text
            and left_text.lower().rstrip(":") not in keywords
        ):
            trailing_start = row["top"]
            continue
        if left_text:
            lower = left_text.lower().rstrip(":")
            if (
                lower in keywords
                or not bands
                or not bands[-1]["note"]
                and row["top"] - bands[-1]["top"] > 25.0
            ):
                bands.append({"label": left_text, "note": "", "top": row["top"]})
            elif not bands[-1]["note"]:
                bands[-1]["note"] = left_text
            else:
                bands.append({"label": left_text, "note": "", "top": row["top"]})
        right_text = row_text(right_words).strip()
        if row_boxes and right_text:
            items.append(
                {
                    "top": row["top"],
                    "last_top": row["top"],
                    "text": right_text,
                    "box": row_boxes[0],
                }
            )
            for extra in row_boxes[1:]:
                items.append(
                    {"top": row["top"], "last_top": row["top"], "text": "", "box": extra}
                )
        elif right_text and items and row["top"] - items[-1]["last_top"] <= 17.0:
            if items[-1]["text"].rstrip().endswith(":") and any(
                is_bold(w["fontname"]) and w["size"] >= 10.5 for w in row["words"]
            ):
                items[-1].setdefault("subitems", []).append((row["top"], right_text))
            else:
                items[-1]["text"] = join_lines(items[-1]["text"], right_text)
            items[-1]["last_top"] = row["top"]
        elif right_text and bands:
            bands[-1]["intro"] = (
                join_lines(bands[-1]["intro"], right_text)
                if bands[-1].get("intro")
                else right_text
            )
        elif right_text:
            leftover_rows.append(row)
    if not bands or not items:
        return None
    band_groups: list[list[dict]] = [[] for _ in bands]
    band_tops = [band["top"] for band in bands]
    for item in items:
        index = 0
        for spot, top in enumerate(band_tops):
            if top <= item["top"] + 10.0:
                index = spot
        band_groups[index].append(item)
    streams: list[dict] = []
    if pre_rows:
        streams.append({"rows": pre_rows, "boxes": pre_boxes})
    trailing_labels: list[str] = []
    for band, group in zip(bands, band_groups):
        keyword = band["label"].lower().rstrip(":") in keywords
        if not group and not keyword:
            trailing_labels.append((band["label"] + " " + band["note"]).strip())
            continue
        if group:
            heading_top = min(band["top"], group[0]["box"]["top"] - 12.0)
        else:
            heading_top = band["top"]
        heading_words = [
            {
                "text": band["label"],
                "x0": 40.0,
                "x1": 40.0 + max(20.0, 6.0 * len(band["label"])),
                "top": heading_top,
                "bottom": heading_top + 12.0,
                "fontname": "Arial-BoldMT",
                "size": 12.0,
            }
        ]
        if band["note"]:
            next_x = heading_words[0]["x1"] + 8.0
            heading_words.append(
                {
                    "text": band["note"],
                    "x0": next_x,
                    "x1": next_x + max(20.0, 6.0 * len(band["note"])),
                    "top": heading_top,
                    "bottom": heading_top + 11.0,
                    "fontname": "ArialMT",
                    "size": 10.0,
                }
            )
        stream_rows = [
            {"top": heading_top, "bottom": heading_top + 12.0, "words": heading_words}
        ]
        if band.get("intro"):
            intro_top = heading_top + 14.0
            intro_text = band["intro"]
            stream_rows.append(
                {
                    "top": intro_top,
                    "bottom": intro_top + 9.0,
                    "words": [
                        {
                            "text": intro_text,
                            "x0": 40.0,
                            "x1": 40.0 + max(20.0, 5.2 * len(intro_text)),
                            "top": intro_top,
                            "bottom": intro_top + 9.0,
                            "fontname": "ArialMT",
                            "size": 10.0,
                        }
                    ],
                }
            )
        stream_boxes = []
        for item in group:
            box = item["box"]
            top = box["top"]
            text_word = {
                "text": item["text"],
                "x0": box["x1"] + 5.0,
                "x1": box["x1"] + 5.0 + max(10.0, 5.2 * len(item["text"])),
                "top": top,
                "bottom": top + 9.0,
                "fontname": "ArialMT",
                "size": 11.0,
            }
            stream_rows.append({"top": top, "bottom": top + 9.0, "words": [text_word]})
            stream_boxes.append(box)
            for sub_top, sub_text in item.get("subitems", []):
                sub_word = {
                    "text": sub_text,
                    "x0": box["x1"] + 10.0,
                    "x1": box["x1"] + 10.0 + max(10.0, 5.2 * len(sub_text)),
                    "top": sub_top,
                    "bottom": sub_top + 9.0,
                    "fontname": "Arial-BoldMT",
                    "size": 12.0,
                }
                stream_rows.append(
                    {"top": sub_top, "bottom": sub_top + 9.0, "words": [sub_word]}
                )
        streams.append({"rows": stream_rows, "boxes": stream_boxes})
    if trailing_labels:
        text = ""
        for label in trailing_labels:
            text = join_lines(text, label)
        streams.append(
            {"rows": [], "boxes": [], "special_block": {"kind": "heading", "text": text, "hint": ""}}
        )
    if trailing_start is not None:
        left_items: list[tuple[float, str]] = []
        post_right_rows: list[dict] = []
        for row in rows:
            if row["top"] < trailing_start - 1.0 or row["top"] >= footer_top:
                continue
            row_text_all = row_text(row["words"]).strip()
            lower = row_text_all.lower()
            tokens = [w["text"].strip().lower() for w in row["words"]]
            if "confirm that i have had" in lower or (
                tokens
                and all(tok in ("patient", "initials") for tok in tokens)
                and max(w["x0"] for w in row["words"]) > page.width * 0.6
            ):
                leftover_rows.append(row)
                continue
            left_words = [
                w
                for w in row["words"]
                if (w["x0"] + w["x1"]) / 2.0 < rule_x
                and not is_box_word(w)
                and not is_instruction_word(w)
                and not is_bare_rule(w["text"].strip())
            ]
            right_words = [
                w
                for w in row["words"]
                if (w["x0"] + w["x1"]) / 2.0 >= rule_x
                and not is_box_word(w)
                and not is_instruction_word(w)
                and not is_bare_rule(w["text"].strip())
            ]
            left_line = row_text(left_words).strip()
            if left_line:
                left_items.append((row["top"], left_line))
            if right_words:
                post_right_rows.append(
                    {"top": row["top"], "bottom": row["bottom"], "words": right_words}
                )
        groups: list[dict] = []
        for top, line in left_items:
            if groups and top - groups[-1]["last_top"] <= 35.0:
                groups[-1]["lines"].append(line)
                groups[-1]["last_top"] = top
            else:
                groups.append({"top": top, "last_top": top, "lines": [line]})
        if not groups and post_right_rows:
            groups.append(
                {"top": trailing_start, "last_top": trailing_start, "lines": []}
            )
        for group_index, group in enumerate(groups):
            group_end = (
                groups[group_index + 1]["top"] - 1.0
                if group_index + 1 < len(groups)
                else footer_top
            )
            if group["lines"]:
                text = ""
                for line in group["lines"]:
                    text = join_lines(text, line)
                streams.append(
                    {
                        "rows": [],
                        "boxes": [],
                        "special_block": {"kind": "heading", "text": text, "hint": ""},
                    }
                )
            group_rows = [
                row
                for row in post_right_rows
                if group["top"] - 1.0 <= row["top"] < group_end
            ]
            if group_rows:
                group_boxes = [
                    b
                    for b in boxes
                    if group["top"] - 1.0 <= b["top"] < group_end
                ]
                streams.append({"rows": group_rows, "boxes": group_boxes})
                for row in group_rows:
                    row_text_value = row_text(row["words"]).strip()
                    if row_text_value.lower() != "other":
                        continue
                    if any(abs(b["top"] - row["top"]) <= 6.0 for b in group_boxes):
                        continue
                    page_number = getattr(page, "page_number", 0)
                    word_x0 = min(w["x0"] for w in row["words"])
                    streams.append(
                        {
                            "rows": [],
                            "boxes": [],
                            "special_block": {
                                "kind": "field",
                                "key": f"rt-field-p{page_number}-other-{group_index}",
                                "label": row_text_value,
                                "form": "text",
                                "multiline": True,
                                "hide_label": True,
                                "pos": {
                                    "page": page_number,
                                    "x": round(word_x0 + 5.0, 2),
                                    "y": round(page.height - (row["bottom"] + 20.0), 2),
                                    "w": round(page.width - word_x0 - 15.0, 2),
                                },
                            },
                        }
                    )
            elif group["lines"]:
                page_number = getattr(page, "page_number", 0)
                heading_text = ""
                for line in group["lines"]:
                    heading_text = join_lines(heading_text, line)
                streams.append(
                    {
                        "rows": [],
                        "boxes": [],
                        "special_block": {
                            "kind": "field",
                            "key": f"rt-field-p{page_number}-specific-{group_index}",
                            "label": heading_text,
                            "form": "text",
                            "multiline": True,
                            "hide_label": True,
                            "pos": {
                                "page": page_number,
                                "x": round(rule_x + 5.0, 2),
                                "y": round(page.height - (group["top"] + 22.0), 2),
                                "w": round(page.width - rule_x - 10.0, 2),
                            },
                        },
                    }
                )
    if leftover_rows:
        confirm_text = ""
        has_initials = False
        for row in leftover_rows:
            text = row_text(row["words"]).strip()
            lower = text.lower()
            if "confirm that i have had" in lower:
                confirm_text = text
            elif lower.replace(" ", "") in ("patient", "initials", "patientinitials"):
                has_initials = True
        if confirm_text and has_initials:
            streams.append(
                {"rows": [], "boxes": [], "special_block": {"kind": "para", "text": confirm_text}}
            )
            page_number = getattr(page, "page_number", 0)
            rects = [
                rect
                for rect in page.rects
                if rect["x0"] > page.width * 0.6
                and rect["top"] > footer_top - 100
                and rect["x1"] - rect["x0"] > 25
            ]
            pos = None
            if rects:
                rect = max(rects, key=lambda item: item["x0"])
                pos = {
                    "page": page_number,
                    "x": round(rect["x0"], 2),
                    "y": round(page.height - rect["bottom"], 2),
                    "w": round(rect["x1"] - rect["x0"], 2),
                }
            field = {
                "kind": "field",
                "key": f"rt-field-p{page_number}-initials",
                "label": "Patient initials",
                "form": "text",
            }
            if pos:
                field["pos"] = pos
            streams.append({"rows": [], "boxes": [], "special_block": field})
        else:
            streams.append({"rows": leftover_rows, "boxes": []})
    return streams


def make_streams(page, rows: list[dict], boxes: list[dict]) -> list[dict]:
    """Rows and boxes in reading order: full-width parts, and each column separately where
    the page is laid out in two columns."""
    rules = [
        rule
        for rule in vertical_rules(page)
        if rule["bottom"] - rule["top"] > 155
        or (rule["bottom"] - rule["top"] > 140 and rule["top"] > 60)
    ]
    rt_streams = rt_matrix_page_streams(page, rows, boxes)
    if rt_streams is not None:
        return rt_streams
    rt_streams = rt_bands_page_streams(page, rows, boxes)
    if rt_streams is not None:
        return rt_streams
    if rules:
        streams: list[dict] = []
        cursor = -1e9
        rules_footer = footer_top_for(rows, page.height)
        for rule in rules:
            top, bottom, x = rule["top"] - 20.0, rule["bottom"] + 2.0, rule["x"]
            if top <= cursor:
                continue
            for extra in rows:
                if extra["top"] < bottom or extra["top"] >= rules_footer:
                    continue
                if extra["top"] - bottom > 45.0:
                    break
                if has_heading(extra, 13.0):
                    break
                if is_bare_rule(row_text(extra["words"]).strip()):
                    break
                centers = [(w["x0"] + w["x1"]) / 2.0 for w in extra["words"]]
                if not centers:
                    continue
                if all(c < x for c in centers) or all(c >= x for c in centers):
                    bottom = extra["top"] + 6.0
                else:
                    break
            above_rows = [row for row in rows if cursor < row["top"] < top]
            above_boxes = [b for b in boxes if cursor < b["top"] < top]
            if above_rows or above_boxes:
                streams.append({"rows": above_rows, "boxes": above_boxes})
            span_rows = [row for row in rows if top <= row["top"] <= bottom]
            span_boxes = [b for b in boxes if top <= b["top"] <= bottom]
            left_rows, right_rows = split_rows(span_rows, x)
            left_boxes, right_boxes = sort_boxes(span_boxes, x)
            if left_rows or left_boxes:
                streams.append({"rows": left_rows, "boxes": left_boxes})
            if right_rows or right_boxes:
                streams.append({"rows": right_rows, "boxes": right_boxes})
            cursor = bottom
        below_rows = [row for row in rows if row["top"] > cursor]
        below_boxes = [b for b in boxes if b["top"] > cursor]
        if below_rows or below_boxes:
            # The area below a rule can itself be two text columns (the side-effect
            # page of some templates keeps a rule at the top only): split it when its rows
            # leave a clean gap and boxes sit on both sides.
            boundary_below = None
            if below_boxes and below_rows:
                probe_below = [row for row in below_rows if not has_heading(row)]
                boundary_below = clean_boundary(probe_below, page.width)
            left_below, right_below = (
                sort_boxes(below_boxes, boundary_below)
                if boundary_below is not None
                else ([], [])
            )
            if boundary_below is not None and left_below and right_below:
                left_rows_b, right_rows_b = split_rows(below_rows, boundary_below)
                if left_rows_b:
                    streams.append({"rows": left_rows_b, "boxes": left_below})
                if right_rows_b:
                    streams.append({"rows": right_rows_b, "boxes": right_below})
            else:
                streams.append({"rows": below_rows, "boxes": below_boxes})
        return [stream for stream in streams if stream["rows"]]

    if not boxes:
        return [{"rows": stream, "boxes": []} for stream in text_streams(page, rows)]

    # Two text columns with no printed rule (side-effect pages, and the title/patient block
    # at the top of page 1): find the gutter that leaves the most rows printed as a left
    # part plus a right part, then read each paired block column by column. Rows that
    # cross the gutter (full-width headings, side-by-side tick option rows such as
    # "c Outpatient c Day unit/case c Inpatient c Other:") stay full width.
    footer_top = footer_top_for(rows, page.height)
    content = [row for row in rows if row["top"] < footer_top]
    footer = [row for row in rows if row["top"] >= footer_top]

    # Side-effect pages print two columns of tick-box items; the tick boxes sit in a left
    # and a right column with an empty gutter between them. When the boxes clearly show
    # those two columns, split the text at the gutter: left column first, then right.
    def box_columns_boundary() -> float | None:
        middle = page.width / 2.0
        valid_left: list[dict] = []
        valid_right: list[dict] = []
        for row in content:
            on_row = [b for b in boxes if abs(b["top"] - row["top"]) <= 5.0]
            left_on = [b for b in on_row if (b["x0"] + b["x1"]) / 2.0 < middle]
            right_on = [b for b in on_row if (b["x0"] + b["x1"]) / 2.0 >= middle]
            if len(left_on) <= 1 and len(right_on) <= 1:
                valid_left.extend(left_on)
                valid_right.extend(right_on)
        if len(valid_left) < 3 or len(valid_right) < 3:
            return None
        left_min = min(b["top"] for b in valid_left)
        left_max = max(b["top"] for b in valid_left)
        right_min = min(b["top"] for b in valid_right)
        right_max = max(b["top"] for b in valid_right)
        if min(left_max, right_max) - max(left_min, right_min) <= 0:
            return None
        boundary = min(b["x0"] for b in valid_right) - 4.0
        if not (page.width * 0.35 <= boundary <= page.width * 0.72):
            return None
        return boundary

    column_boundary = box_columns_boundary()
    if column_boundary is not None:
        right_margin = (
            min(
                (
                    b["x0"]
                    for b in boxes
                    if (b["x0"] + b["x1"]) / 2.0 >= column_boundary
                ),
                default=column_boundary + 4.0,
            )
            - 1.0
        )

        def column_words(row: dict) -> tuple[list[dict], list[dict]]:
            left_side = [
                w for w in row["words"] if (w["x0"] + w["x1"]) / 2.0 < column_boundary
            ]
            right_side = [
                w for w in row["words"] if (w["x0"] + w["x1"]) / 2.0 >= column_boundary
            ]
            return left_side, right_side

        def row_is_paired(row: dict) -> bool:
            left_side, right_side = column_words(row)
            if not left_side or not right_side:
                return False
            if any(w["x0"] < column_boundary < w["x1"] for w in row["words"]):
                return False
            gap = min(w["x0"] for w in right_side) - max(w["x1"] for w in left_side)
            return gap >= 20.0

        def row_crosses_gutter(row: dict) -> bool:
            left_side, right_side = column_words(row)
            if not left_side or not right_side:
                return False
            if row_is_choice(row):
                return False
            if min(w["x0"] for w in right_side) < right_margin:
                return True
            gap = min(w["x0"] for w in right_side) - max(w["x1"] for w in left_side)
            return gap < 8.0

        def row_is_choice(row: dict) -> bool:
            on_row = [b for b in boxes if abs(b["top"] - row["top"]) <= 5.0]
            left_on = sum(
                1 for b in on_row if (b["x0"] + b["x1"]) / 2.0 < column_boundary
            )
            return left_on > 1 or len(on_row) - left_on > 1

        start = None
        first_right_box = None
        for i, row in enumerate(content):
            if any(
                abs(b["top"] - row["top"]) <= 5.0
                and (b["x0"] + b["x1"]) / 2.0 >= column_boundary
                for b in boxes
            ):
                first_right_box = i
                break
        if first_right_box is not None:
            start = first_right_box
            probe = first_right_box - 1
            while probe >= 0:
                row = content[probe]
                left_side, right_side = column_words(row)
                if not left_side and not right_side:
                    break
                if row_crosses_gutter(row) or row_is_choice(row):
                    break
                if content[probe + 1]["top"] - row["top"] > 28.0:
                    break
                start = probe
                probe -= 1
        if start is None:
            for i, row in enumerate(content):
                if row_is_paired(row):
                    start = i
                    break
        if start is not None:
            stream_specs: list[dict] = []
            row_specs: list[tuple[int, int]] = [(-1, -1)] * len(content)
            if start > 0:
                stream_specs.append({"rows": content[:start], "side": None})
                target = len(stream_specs) - 1
                for idx in range(start):
                    row_specs[idx] = (target, target)

            def emit_columns(
                left_rows: list[dict],
                left_idx: list[int],
                right_rows: list[dict],
                right_idx: list[int],
            ) -> None:
                li = ri = -1
                if left_rows:
                    stream_specs.append({"rows": left_rows, "side": "L"})
                    li = len(stream_specs) - 1
                if right_rows:
                    stream_specs.append({"rows": right_rows, "side": "R"})
                    ri = len(stream_specs) - 1
                for idx in left_idx:
                    row_specs[idx] = (li if li >= 0 else ri, -1)
                for idx in right_idx:
                    if row_specs[idx][0] >= 0:
                        row_specs[idx] = (row_specs[idx][0], ri if ri >= 0 else li)
                    else:
                        row_specs[idx] = (li if li >= 0 else ri, ri if ri >= 0 else li)

            left_rows: list[dict] = []
            right_rows: list[dict] = []
            left_idx: list[int] = []
            right_idx: list[int] = []
            for i in range(start, len(content)):
                row = content[i]
                if row_is_choice(row) or row_crosses_gutter(row):
                    emit_columns(left_rows, left_idx, right_rows, right_idx)
                    left_rows, right_rows, left_idx, right_idx = [], [], [], []
                    stream_specs.append({"rows": [row], "side": None})
                    target = len(stream_specs) - 1
                    row_specs[i] = (target, target)
                    continue
                left_side, right_side = column_words(row)
                if left_side:
                    left_rows.append(
                        {"top": row["top"], "bottom": row["bottom"], "words": left_side}
                    )
                    left_idx.append(i)
                if right_side:
                    right_rows.append(
                        {"top": row["top"], "bottom": row["bottom"], "words": right_side}
                    )
                    right_idx.append(i)
            emit_columns(left_rows, left_idx, right_rows, right_idx)
            for spec in stream_specs:
                spec["boxes"] = []
            for box in boxes:
                if box["top"] >= footer_top:
                    continue
                nearest = min(
                    range(len(content)), key=lambda i: abs(content[i]["top"] - box["top"])
                )
                if (
                    abs(content[nearest]["top"] - box["top"]) <= 6.0
                    and row_specs[nearest][0] == row_specs[nearest][1]
                    and row_specs[nearest][0] >= 0
                ):
                    si = row_specs[nearest][0]
                else:
                    side = "L" if (box["x0"] + box["x1"]) / 2.0 < column_boundary else "R"
                    candidates = [
                        index
                        for index, spec in enumerate(stream_specs)
                        if spec["side"] == side
                    ]
                    si = min(
                        candidates,
                        key=lambda index: min(
                            abs(row["top"] - box["top"]) for row in stream_specs[index]["rows"]
                        ),
                        default=-1,
                    )
                if si >= 0:
                    stream_specs[si]["boxes"].append(box)
            footer_boxes = [b for b in boxes if b["top"] >= footer_top]
            if footer or footer_boxes:
                stream_specs.append({"rows": footer, "boxes": footer_boxes, "side": None})
            for spec in stream_specs:
                spec["boxes"].sort(key=lambda b: -b["y"])
            return [
                {"rows": spec["rows"], "boxes": spec["boxes"]}
                for spec in stream_specs
                if spec["rows"]
            ]

    def row_state(row: dict, x: float) -> str:
        words = row["words"]
        if len(words) == 1 and is_bare_rule(words[0]["text"].strip()):
            # A printed rule that runs across the page is a full-width row; a short
            # continuation rule stays with the column it sits in.
            if words[0]["x0"] < x < words[0]["x1"]:
                return "full"
            return "left" if words[0]["x1"] <= x else "right"
        left_words = [w for w in words if (w["x0"] + w["x1"]) / 2.0 < x]
        right_words = [w for w in words if (w["x0"] + w["x1"]) / 2.0 >= x]
        if not left_words:
            return "right"
        if not right_words:
            return "left"
        row_boxes = [b for b in boxes if abs(b["top"] - row["top"]) <= 5.0]
        left_boxes = sum(1 for b in row_boxes if (b["x0"] + b["x1"]) / 2.0 < x)
        right_boxes = len(row_boxes) - left_boxes
        if left_boxes > 1 or right_boxes > 1:
            return "full"
        gap = min(w["x0"] for w in right_words) - max(w["x1"] for w in left_words)
        spans = any(w["x0"] < x < w["x1"] for w in row["words"])
        if gap < -0.5:
            # Two columns printed slightly over each other (overlapping headings).
            return "paired"
        if gap < 18.0 or spans:
            return "full"
        return "paired"

    best: tuple[tuple[int, int, int], list[int]] | None = None
    for candidate in range(int(page.width * 0.40), int(page.width * 0.70)):
        states = [row_state(row, float(candidate)) for row in content]
        paired = states.count("paired")
        crossing = sum(
            1
            for row, state in zip(content, states)
            if state == "full"
            and any((w["x0"] + w["x1"]) / 2.0 < candidate for w in row["words"])
            and any((w["x0"] + w["x1"]) / 2.0 >= candidate for w in row["words"])
        )
        # Cutting through a word (except a full-width printed rule) is a bad gutter.
        cuts = sum(
            1
            for row in content
            if not (
                len(row["words"]) == 1 and is_bare_rule(row["words"][0]["text"].strip())
            )
            and any(w["x0"] < candidate < w["x1"] for w in row["words"])
        )
        key = (-cuts, paired, -crossing)
        if best is None or key > best[0]:
            best = (key, [candidate])
        elif key == best[0]:
            best[1].append(candidate)
    if best is None or best[0][1] < 1:
        return [{"rows": rows, "boxes": boxes}]
    boundary = (best[1][0] + best[1][-1]) / 2.0
    states = [row_state(row, boundary) for row in content]

    stream_specs: list[dict] = []
    row_specs: list[tuple[int, int]] = [(0, 0)] * len(content)

    def add_full(rows_slice: list[dict], indices: list[int]) -> None:
        if not rows_slice:
            return
        if stream_specs and stream_specs[-1]["side"] is None:
            target = len(stream_specs) - 1
            stream_specs[-1]["rows"].extend(rows_slice)
        else:
            stream_specs.append({"rows": list(rows_slice), "side": None})
            target = len(stream_specs) - 1
        for idx in indices:
            row_specs[idx] = (target, target)

    segments: list[tuple[int, int]] = []
    start = 0
    for index in range(len(content) + 1):
        if index == len(content) or states[index] == "full":
            if index > start:
                segments.append((start, index))
            if index < len(content):
                segments.append((index, index + 1))
            start = index + 1

    for seg_start, seg_end in segments:
        if states[seg_start] == "full":
            add_full(content[seg_start:seg_end], list(range(seg_start, seg_end)))
            continue
        last_mixed = -1
        for i in range(seg_start, seg_end):
            if states[i] in ("paired", "right"):
                last_mixed = i
        if last_mixed < 0:
            add_full(content[seg_start:seg_end], list(range(seg_start, seg_end)))
            continue
        # A wide vertical gap after the columns marks the next full-width section (for
        # example "Statement of interpreter" under a two-column leaflets/signatures block).
        region_end = seg_end
        left_margin = None
        for index in range(seg_start, last_mixed + 1):
            left_positions = [
                word["x0"]
                for word in content[index]["words"]
                if (word["x0"] + word["x1"]) / 2.0 < boundary
            ]
            if left_positions:
                smallest = min(left_positions)
                left_margin = smallest if left_margin is None else min(left_margin, smallest)
        k = last_mixed + 1
        while k < seg_end:
            row_x0 = min(word["x0"] for word in content[k]["words"])
            if (
                content[k]["top"] - content[k - 1]["top"] > 32.0
                or (left_margin is not None and row_x0 < left_margin - 4.0)
                or has_heading(content[k], 13.0)
            ):
                region_end = k
                break
            k += 1
        region_states = states[seg_start:region_end]
        paired_n = region_states.count("paired")
        left_n = region_states.count("left") + paired_n
        right_n = region_states.count("right") + paired_n
        left_tops = [
            content[i]["top"]
            for i in range(seg_start, region_end)
            if states[i] in ("paired", "left")
        ]
        right_tops = [
            content[i]["top"]
            for i in range(seg_start, region_end)
            if states[i] in ("paired", "right")
        ]
        overlap = 0.0
        if left_tops and right_tops:
            overlap = min(max(left_tops), max(right_tops)) - max(
                min(left_tops), min(right_tops)
            )
        if not (paired_n >= 3 or (left_n >= 4 and right_n >= 4 and overlap > 0)):
            add_full(content[seg_start:seg_end], list(range(seg_start, seg_end)))
            continue
        first, last = seg_start, region_end
        left_rows: list[dict] = []
        right_rows: list[dict] = []
        for i in range(first, last):
            row = content[i]
            left_words = [w for w in row["words"] if (w["x0"] + w["x1"]) / 2.0 < boundary]
            right_words = [w for w in row["words"] if (w["x0"] + w["x1"]) / 2.0 >= boundary]
            if left_words:
                left_rows.append(
                    {"top": row["top"], "bottom": row["bottom"], "words": left_words}
                )
            if right_words:
                right_rows.append(
                    {"top": row["top"], "bottom": row["bottom"], "words": right_words}
                )
        li = -1
        ri = -1
        if left_rows:
            stream_specs.append({"rows": left_rows, "side": "L"})
            li = len(stream_specs) - 1
        if right_rows:
            stream_specs.append({"rows": right_rows, "side": "R"})
            ri = len(stream_specs) - 1
        for i in range(first, last):
            row_specs[i] = (
                li if li >= 0 else ri,
                ri if ri >= 0 else li,
            )
        add_full(content[last:seg_end], list(range(last, seg_end)))

    for spec in stream_specs:
        spec["boxes"] = []
    for box in boxes:
        if box["top"] >= footer_top:
            continue
        nearest = min(range(len(content)), key=lambda i: abs(content[i]["top"] - box["top"]))
        side = 0 if (box["x0"] + box["x1"]) / 2.0 < boundary else 1
        si = row_specs[nearest][side]
        if si >= 0:
            stream_specs[si]["boxes"].append(box)
    footer_boxes = [b for b in boxes if b["top"] >= footer_top]
    if footer or footer_boxes:
        stream_specs.append({"rows": footer, "boxes": footer_boxes, "side": None})
    for spec in stream_specs:
        spec["boxes"].sort(key=lambda b: -b["y"])
    return [
        {"rows": spec["rows"], "boxes": spec["boxes"]}
        for spec in stream_specs
        if spec["rows"]
    ]


def underline_split(text: str) -> tuple[str, str] | None:
    match = re.search(r"_{4,}", text)
    if not match:
        return None
    label = text[: match.start()].strip()
    return label, text[match.start():].strip()


def is_bare_rule(text: str) -> bool:
    return bool(re.fullmatch(r"[_\s]+", text))


def looks_like_label(text: str) -> bool:
    """A fill-in label such as 'Patient's surname/family name:' or 'Special requirements:',
    not a sentence that happens to end in a colon."""
    stripped = text.strip()
    return (
        stripped.endswith(":")
        and len(stripped) <= 60
        and ". " not in stripped
        and stripped[:1].isupper()
    )


def join_lines(first: str, second: str) -> str:
    """Join a wrapped line; a word broken across lines with a hyphen is put back together,
    and closing punctuation never starts with a space."""
    if not first:
        return second
    if not second:
        return first
    if first.endswith("-"):
        return first + second
    if second[:1] in ".,;:)":
        return first + second
    return first + " " + second


def rows_from_words(words: list[dict]) -> list[dict]:
    rows: list[dict] = []
    for word in sorted(words, key=lambda item: item["top"]):
        if rows and abs(word["top"] - rows[-1]["top"]) <= ROW_TOLERANCE:
            rows[-1]["words"].append(word)
            rows[-1]["top"] = min(rows[-1]["top"], word["top"])
            rows[-1]["bottom"] = max(rows[-1]["bottom"], word["bottom"])
        else:
            rows.append({"top": word["top"], "bottom": word["bottom"], "words": [word]})
    for row in rows:
        row["words"].sort(key=lambda item: item["x0"])
    return rows


def text_streams(page, rows: list[dict]) -> list[list[dict]]:
    """A page with no tick boxes: read the left column, then the right one; a row that
    runs across the page stays whole, in its place in the order."""
    footer_top = footer_top_for(rows, page.height)
    footer = [row for row in rows if row["top"] >= footer_top]
    body_rows = [row for row in rows if row["top"] < footer_top]
    words = [word for row in body_rows for word in row["words"]]
    if not words:
        return [rows]
    low, high = int(page.width * 0.42), int(page.width * 0.68)
    counts: list[tuple[int, int]] = []
    for boundary in range(low, high):
        crossings = sum(1 for word in words if word["x0"] < boundary < word["x1"])
        counts.append((boundary, crossings))
    if not counts:
        return [rows]
    minimum = min(count for _, count in counts)
    threshold = minimum + (1 if minimum > 0 else 0)
    best_run: list[int] = []
    run: list[int] = []
    for boundary, count in counts:
        if count <= threshold:
            run.append(boundary)
            if len(run) > len(best_run):
                best_run = run[:]
        else:
            run = []
    boundary = (best_run[0] + best_run[-1]) / 2.0

    streams: list[list[dict]] = []
    left: list[dict] = []
    right: list[dict] = []
    seen_left = False
    seen_right = False

    def flush() -> None:
        if left:
            streams.append(list(left))
            left.clear()
        if right:
            streams.append(list(right))
            right.clear()

    for row in body_rows:
        proper_left = any(w["x1"] <= boundary for w in row["words"])
        proper_right = any(w["x0"] >= boundary for w in row["words"])
        if proper_left and not proper_right:
            seen_left = True
            left.append(row)
            continue
        if proper_right and not proper_left:
            seen_right = True
            right.append(row)
            continue
        left_words = [w for w in row["words"] if (w["x0"] + w["x1"]) / 2.0 < boundary]
        right_words = [w for w in row["words"] if (w["x0"] + w["x1"]) / 2.0 >= boundary]
        if left_words and right_words:
            gap = min(w["x0"] for w in right_words) - max(w["x1"] for w in left_words)
            if gap >= 12.0 or gap <= 0.6:
                seen_left = seen_right = True
                left.append({"top": row["top"], "bottom": row["bottom"], "words": left_words})
                right.append({"top": row["top"], "bottom": row["bottom"], "words": right_words})
            else:
                flush()
                streams.append([row])
        elif left_words:
            seen_left = True
            left.append(row)
        elif right_words:
            seen_right = True
            right.append(row)
        else:
            flush()
            streams.append([row])
    flush()
    if not (seen_left and seen_right):
        return [rows]
    if footer:
        streams.append(footer)
    return [stream for stream in streams if stream]


def field_labels(text: str) -> list[str]:
    """Every label on a fill-in row: 'Name (PRINT): ____ Date: ____' -> ['Name (PRINT)',
    'Date']. A row of bare rules has no labels."""
    runs = [(m.start(), m.end()) for m in re.finditer(r"_{4,}", text)]
    labels: list[str] = []
    previous_end = 0
    for start, end in runs:
        labels.append(text[previous_end:start].strip())
        previous_end = end
    return labels if any(labels) else []


def unclosed_paren(text: str) -> bool:
    return text.count("(") > text.count(")")


def rule_words(words: list[dict]) -> list[dict]:
    """The printed write-in rules (runs of underscores) among a row's words."""
    return [w for w in words if re.fullmatch(r"_{4,}", w["text"].strip())]


def rule_pos(rule: dict, page_height: float, page_number: int) -> dict:
    """Where a printed rule lies, in PDF points from the bottom-left of its page."""
    return {
        "page": page_number,
        "x": round(rule["x0"], 2),
        "y": round(page_height - rule["bottom"], 2),
        "w": round(rule["x1"] - rule["x0"], 2),
    }


def next_rule(stream: list[dict], start: int) -> dict | None:
    """The first bare rule row at or just after `start` (a write-in line printed below)."""
    rules = below_rules(stream, start)
    return rules[0] if rules else None


def below_rules(stream: list[dict], start: int) -> list[dict]:
    """Every rule word on the first bare rule row at or just after `start`."""
    for spot in range(start, min(start + 3, len(stream))):
        words = stream[spot]["words"]
        if is_bare_rule(row_text(words).strip()):
            rules = rule_words(words)
            if rules:
                return rules
    return []


def tick_segments(
    token_rows: list[list[dict]], page_height: float, page_number: int
) -> list[dict] | None:
    """An option's printed text split around its write-in rules: text pieces and blank
    pieces (each blank carries its printed rule position)."""
    segments: list[dict] = []
    text = ""
    blank_index = 0

    def close_text() -> None:
        nonlocal text
        if text.strip():
            segments.append({"text": text.strip()})
        text = ""

    for words in token_rows:
        previous = None
        for word in words:
            if is_box_word(word) or is_instruction_word(word):
                continue
            raw = word["text"].strip()
            if not raw:
                continue
            if is_bare_rule(raw):
                close_text()
                segments.append(
                    {
                        "blank": {
                            "index": blank_index,
                            "pos": rule_pos(word, page_height, page_number),
                        }
                    }
                )
                blank_index += 1
                previous = word
                continue
            if text:
                if previous is None:
                    text = join_lines(text, raw)
                elif word["x0"] - previous["x1"] > 0.6:
                    text += " " + raw
                else:
                    text += raw
            else:
                text = raw
            previous = word
    close_text()
    if blank_index == 0:
        return None
    return segments


def split_label_row(row_words: list[dict]) -> list[list[dict]]:
    """Labels printed on one row as words ending in ':' (e.g. 'Signed:  Date:')."""
    groups: list[list[dict]] = []
    current: list[dict] = []
    for word in row_words:
        current.append(word)
        if word["text"].rstrip().endswith(":"):
            groups.append(current)
            current = []
    return groups


def build(form_id: str) -> dict:
    bundle = json.loads((FORMS / f"{form_id}.json").read_text(encoding="utf-8"))
    pages_out = []
    field_count = 0

    with pdfplumber.open(FORMS / f"{form_id}.pdf") as pdf:
        for number, page in enumerate(pdf.pages, start=1):
            words = page.extract_words(extra_attrs=["fontname", "size"])
            words.extend(graphic_rule_words(page, words))
            # Tick-box glyphs (Webdings "c") are drawn as boxes by page_boxes; keeping the
            # glyph word would leave stray "c" letters when a row is split into columns.
            words = [
                word
                for word in words
                if not is_box_word(word)
                and word["text"].strip() != "§"
                and word["x0"] >= -1.0
                and word["x1"] <= page.width + 1.0
                and word["top"] >= -1.0
                and word["bottom"] <= page.height + 1.0
                and not (
                    word["text"].strip().isdigit()
                    and word["x0"] > page.width - 15.0
                    and word["top"] < page.height * 0.25
                )
            ]
            words = drop_overlapped_marks(words)
            boxes = page_boxes(page)
            for ordinal, box in enumerate(boxes, start=1):
                box["id"] = f"p{number}-{ordinal:02d}"
                box["page"] = number
            words, boxes = filter_hidden(form_id, number, words, boxes, page)
            rows = rows_of(words)
            footer_top = footer_top_for(rows, page.height)
            heading_min = HEADING_SIZE if boxes else 10.0
            page_rules = [word for row in rows for word in rule_words(row["words"])]
            blocks: list[dict] = []

            def heading_entry(title: str, hint: str, row_words: list[dict]) -> dict:
                return {
                    "kind": "heading",
                    "text": title,
                    "hint": hint,
                    "_x0": round(min(w["x0"] for w in row_words), 2) if row_words else 0.0,
                    "_x1": round(max(w["x1"] for w in row_words), 2) if row_words else 0.0,
                }

            rt_blocks = None
            if form_id.startswith("rt-"):
                from rt_pages import build_rt_page

                rt_blocks = build_rt_page(
                    number, page, words, boxes, rows, footer_top
                )
            if rt_blocks is not None:
                blocks.extend(rt_blocks)
            stream_no = 0
            for stream_info in ([] if rt_blocks is not None else make_streams(page, rows, boxes)):
                if "special_block" in stream_info:
                    blocks.append(stream_info["special_block"])
                    continue
                stream = stream_info["rows"]
                stream_boxes = stream_info["boxes"]
                # Each tick box belongs to the one row it sits on (nearest row top): a rule
                # line close by must not claim the same box a second time.
                box_row_index: dict[str, int] = {}
                if stream:
                    for box in stream_boxes:
                        nearest = min(
                            range(len(stream)),
                            key=lambda i: abs(stream[i]["top"] - box["top"]),
                        )
                        if abs(stream[nearest]["top"] - box["top"]) <= 5.0:
                            box_row_index[box["id"]] = nearest
                box_row_positions = set(box_row_index.values())
                index = 0
                stream_no += 1
                while index < len(stream):
                    row = stream[index]
                    row_words = core_words(row["words"])
                    if not row_words:
                        index += 1
                        continue
                    text = row_text(row_words).strip()

                    # Footer rows are collected separately below, so the paper's two footer
                    # columns are read as columns rather than run together line by line.
                    if row["top"] >= footer_top:
                        index += 1
                        continue

                    if any(is_instruction_word(word) for word in row_words):
                        after = row_text([w for w in row_words if not is_instruction_word(w)]).strip()
                        if not after and index + 1 < len(stream):
                            nxt = stream[index + 1]
                            if nxt["top"] - row["bottom"] <= 8.0:
                                after = row_text(nxt["words"]).strip()
                                index += 1
                        blocks.append({"kind": "instruction", "text": after, "ticked": True})
                        index += 1
                        continue

                    boxes_in_row = [
                        box for box in stream_boxes if box_row_index.get(box["id"]) == index
                    ]
                    if boxes_in_row:
                        if len(boxes_in_row) >= 2:
                            options = []
                            trailing: list[str] = []
                            ordered = sorted(boxes_in_row, key=lambda box: box["x0"])
                            for position, box in enumerate(ordered):
                                limit = ordered[position + 1]["x0"] if position + 1 < len(ordered) else 1e9
                                option_words = [
                                    w for w in row_words if box["x1"] - 1.0 <= w["x0"] < limit
                                ]
                                # Words set apart from the option on the same row (by a wide
                                # gap) are the next thing printed, not part of the option.
                                cut = len(option_words)
                                for spot in range(1, len(option_words)):
                                    if option_words[spot]["x0"] - option_words[spot - 1]["x1"] >= 12.0:
                                        cut = spot
                                        break
                                if cut < len(option_words):
                                    trailing = [row_text(option_words[cut:]).strip()]
                                    option_words = option_words[:cut]
                                option_text = row_text(option_words).strip()
                                split = underline_split(option_text)
                                entry = {"id": box["id"], "text": option_text}
                                if split is not None:
                                    entry["text"], entry["write_in"] = split[0], True
                                    rules = rule_words(option_words)
                                    if rules:
                                        entry["pos"] = rule_pos(rules[0], page.height, number)
                                options.append(entry)
                            if (
                                options
                                and not options[-1].get("write_in")
                                and options[-1]["text"].rstrip().endswith(":")
                                and index + 1 < len(stream)
                                and is_bare_rule(row_text(stream[index + 1]["words"]).strip())
                                and stream[index + 1]["top"] - row["top"] <= 30.0
                            ):
                                rules_below = rule_words(stream[index + 1]["words"])
                                if rules_below:
                                    options[-1]["write_in"] = True
                                    options[-1]["pos"] = rule_pos(
                                        rules_below[-1], page.height, number
                                    )
                                    index += 1
                            blocks.append({"kind": "choice_row", "items": options})
                            for tail in trailing:
                                labels = field_labels(tail)
                                if not labels and looks_like_label(tail):
                                    labels = [tail.strip()]
                                if labels:
                                    tail_rule = next_rule(stream, index + 1)
                                    for label in labels:
                                        if not label:
                                            continue
                                        field_count += 1
                                        block = {
                                            "kind": "field",
                                            "key": f"field-{field_count}",
                                            "label": label,
                                            "form": "text",
                                        }
                                        if tail_rule is not None:
                                            block["pos"] = rule_pos(tail_rule, page.height, number)
                                        elif row_words:
                                            # No printed rule after the label: write on the
                                            # space that follows it.
                                            last_word = row_words[-1]
                                            x = last_word["x1"] + 4.0
                                            width = max(50.0, min(180.0, page.width - 30.0 - x))
                                            block["pos"] = {
                                                "page": number,
                                                "x": round(x, 2),
                                                "y": round(page.height - last_word["bottom"], 2),
                                                "w": round(width, 2),
                                            }
                                        blocks.append(block)
                                elif tail:
                                    blocks.append({"kind": "para", "text": tail})
                            index += 1
                            continue

                        box = boxes_in_row[0]
                        primary_words = [
                            w
                            for w in row_words
                            if w["x0"] >= box["x1"] - 1.0
                            and not is_box_word(w)
                            and not is_instruction_word(w)
                        ]
                        after = row_text(primary_words).strip()
                        parts = [after] if after else []
                        token_rows: list[list[dict]] = [primary_words]
                        row_rules = rule_words(row_words)
                        look = index + 1
                        previous_top = row["top"]
                        while look < len(stream):
                            nxt = stream[look]
                            nxt_text = row_text(nxt["words"]).strip()
                            if nxt["top"] >= footer_top:
                                break
                            if re.match(
                                r"(?i)^(continue|continued|please turn|turn over|go to|see next)\b",
                                nxt_text,
                            ):
                                break
                            if any(is_box_word(w) or is_instruction_word(w) for w in nxt["words"]):
                                break
                            if has_heading(nxt, heading_min) or is_subheading(nxt):
                                # A small bold continuation line in lower case ("straight
                                # away if:") continues the option's sentence; a new heading
                                # does not.
                                continues = (
                                    not has_heading(nxt, heading_min)
                                    and is_subheading(nxt)
                                    and nxt_text[:1].islower()
                                    and bool(parts)
                                    and parts[-1].rstrip()[-1:] not in ".!?"
                                )
                                if not continues:
                                    break
                            same_box_row = abs(box["top"] - nxt["top"]) <= 5.0
                            if any(
                                box_row_index.get(b["id"]) == look and b["id"] != box["id"]
                                for b in stream_boxes
                            ):
                                break
                            # Wrapped wording continues the same item; a larger gap, or a
                            # fill-in line, starts something else.
                            if nxt["top"] - previous_top > 18.0:
                                break
                            if underline_split(nxt_text) is not None and not same_box_row:
                                break
                            if re.match(
                                r"(?i)^(signed|date|name(?: \(print\))?|job title|patient[’']?s? signature)\b",
                                nxt_text,
                            ) and not same_box_row:
                                break
                            if not row_rules:
                                row_rules = rule_words(nxt["words"])
                            parts.append(nxt_text)
                            token_rows.append(nxt["words"])
                            previous_top = nxt["top"]
                            look += 1
                        option_text = ""
                        for part in parts:
                            option_text = join_lines(option_text, part)
                        below_write_rule = None
                        # A tick option ending in a colon ("Other, please state:") can have
                        # its write-in rule printed on the row just below instead of inline.
                        if look < len(stream) and stream[look]["top"] - row["top"] <= 30.0:
                            below = stream[look]
                            below_text = row_text(below["words"]).strip()
                            if option_text.endswith(":") and is_bare_rule(below_text):
                                if not row_rules:
                                    row_rules = rule_words(below["words"])
                                option_text = join_lines(option_text, below_text)
                                token_rows.append(below["words"])
                                look += 1
                            elif not option_text.endswith(":") and re.fullmatch(
                                r"[_\s]+[.,;:]?", below_text
                            ):
                                rule_candidates = [
                                    word
                                    for word in below["words"]
                                    if re.fullmatch(r"[_\s]+[.,;:]?", word["text"].strip())
                                ]
                                if rule_candidates:
                                    below_write_rule = rule_candidates[0]
                                    look += 1
                        segments = tick_segments(token_rows, page.height, number)
                        entry = {"id": box["id"], "text": option_text}
                        if segments is not None:
                            blanks = [seg for seg in segments if "blank" in seg]
                            texts = [seg["text"] for seg in segments if "text" in seg]
                            if len(blanks) == 1 and segments and "blank" in segments[-1]:
                                entry["text"] = " ".join(texts).strip()
                                entry["write_in"] = True
                                entry["pos"] = blanks[0]["blank"]["pos"]
                            else:
                                entry["text"] = option_text.replace("_", "").strip()
                                entry["parts"] = segments
                        else:
                            split = underline_split(option_text)
                            if split is not None:
                                entry["text"], entry["write_in"] = split[0], True
                                if row_rules:
                                    entry["pos"] = rule_pos(row_rules[0], page.height, number)
                        if below_write_rule is not None:
                            entry["text"] = option_text.replace("_", "").strip()
                            entry["write_in"] = True
                            entry["pos"] = rule_pos(below_write_rule, page.height, number)
                        if blocks and blocks[-1]["kind"] == "ticks":
                            blocks[-1]["items"].append(entry)
                        else:
                            blocks.append({"kind": "ticks", "items": [entry]})
                        index = look
                        continue

                    row_is_heading = has_heading(row, heading_min)
                    if (
                        not boxes
                        and row_is_heading
                        and (
                            not all(is_bold(w["fontname"]) for w in row_words)
                            or len(text) > 70
                        )
                    ):
                        # Guidance pages have no tick boxes: only a short all-bold line is
                        # a heading (an inline bold URL inside a paragraph is not).
                        row_is_heading = False
                    if (
                        not row_is_heading
                        and not boxes
                        and len(text) <= 60
                        and row_words
                        and all(is_bold(w["fontname"]) for w in row_words)
                        and text.isupper()
                    ):
                        row_is_heading = True
                    if (
                        not row_is_heading
                        and not boxes
                        and len(text) <= 60
                        and 0 < len(row_words) <= 9
                        and not text.startswith(("•", "·", "▪"))
                        and not text.endswith((".", ";", ":", ",", "!", "?"))
                        and index + 1 < len(stream)
                        and max(w["size"] for w in stream[index + 1]["words"])
                        > max(w["size"] for w in row_words) + 0.05
                    ):
                        # Some templates set guidance sub-headings in the regular face,
                        # a hair smaller than the paragraph text below them.
                        row_is_heading = True
                    if row_is_heading or is_subheading(row):
                        title_words = [
                            w
                            for w in row_words
                            if is_bold(w["fontname"]) and (w["size"] >= heading_min or not row_is_heading)
                        ]
                        if row_is_heading and not title_words:
                            title_words = [
                                w for w in row_words if is_bold(w["fontname"])
                            ] or list(row_words)
                        rule_set = rule_words(row_words)
                        hint_words = [
                            w for w in row_words if w not in title_words and w not in rule_set
                        ]
                        title = row_text(title_words).strip()
                        size = heading_size(row)
                        hint = row_text(hint_words).strip()
                        look = index + 1
                        # A heading printed over two lines ("Further information for /
                        # patients") is one heading; its second line starts in lower case.
                        # A new heading that ends in a colon ("Common side effects:") is a
                        # different heading, not a continuation.
                        while look < len(stream) and not hint:
                            nxt = stream[look]
                            nxt_core = core_words(nxt["words"])
                            nxt_row = {**nxt, "words": nxt_core}
                            if not nxt_core:
                                # The sticker label row can sit between two lines of a
                                # heading ("Statement of health / patient identifier/label /
                                # professional continued"): look past it.
                                if look + 1 >= len(stream):
                                    break
                                after = stream[look + 1]
                                after_core = core_words(after["words"])
                                after_row = {**after, "words": after_core}
                                if (
                                    after_core
                                    and has_heading(after_row, heading_min)
                                    and all(is_bold(w["fontname"]) for w in after_core)
                                    and abs(heading_size(after_row) - size) <= 1.5
                                    and after["top"] - nxt["top"] <= 30.0
                                ):
                                    title = (title + " " + row_text(after_core).strip()).strip()
                                    look += 2
                                    continue
                                break
                            nxt_text = row_text(nxt_core).strip()
                            if not has_heading(nxt_row, heading_min) and not (
                                nxt_text[:1].islower()
                                and all(is_bold(w["fontname"]) for w in nxt_core)
                                and abs(heading_size(nxt_row) - size) <= 1.5
                                and nxt["top"] - stream[look - 1]["top"] <= 18.0
                            ):
                                break
                            if not nxt_text[:1].islower() and not (
                                title.isupper()
                                and nxt_text.isupper()
                                and not nxt_text.rstrip().endswith(":")
                            ):
                                # "Common side effects:" is a new group heading, not the
                                # second line of the heading before it.
                                break
                            if not all(is_bold(w["fontname"]) for w in nxt_core):
                                break
                            if abs(heading_size(nxt_row) - size) > 1.5:
                                break
                            if nxt["top"] - stream[look - 1]["top"] > 30.0:
                                break
                            title = (title + " " + nxt_text).strip()
                            look += 1
                        if (
                            not hint
                            and look < len(stream)
                            and not has_heading(stream[look], heading_min)
                        ):
                            hint_parts = [
                                word
                                for word in core_words(stream[look]["words"])
                                if not is_bare_rule(word["text"].strip())
                            ]
                            hint_text = row_text(hint_parts).strip()
                            if hint_text.startswith("("):
                                hint = hint_text
                                look += 1
                        while (
                            unclosed_paren(hint)
                            and look < len(stream)
                            and not has_heading(stream[look], heading_min)
                        ):
                            hint = (hint + " " + row_text(stream[look]["words"]).strip()).strip()
                            look += 1
                        if hint.startswith("(") and unclosed_paren(hint):
                            hint = hint.rstrip() + ")"
                        if hint.startswith("(") and hint.rstrip().endswith(":"):
                            # A bold label followed by something printed: when tick boxes
                            # come next ("Clinical management guideline/Protocol compliant
                            # (please tick):") it is a heading; when a rule follows
                            # ("Contact details (if patient wishes…):") or nothing does
                            # ("Interpreter booking reference (if applicable):"), it is a
                            # write-in of its own.
                            next_has_ticks = any(
                                spot in box_row_positions
                                or any(is_instruction_word(w) for w in stream[spot]["words"])
                                for spot in range(look, min(look + 3, len(stream)))
                            )
                            if next_has_ticks:
                                blocks.append(heading_entry(title, hint, title_words or row_words))
                            else:
                                field_count += 1
                                block = {
                                    "kind": "field",
                                    "key": f"field-{field_count}",
                                    "label": (title + " " + hint).strip(),
                                    "form": "text",
                                }
                                below = next_rule(stream, look)
                                if below is not None:
                                    block["pos"] = rule_pos(below, page.height, number)
                                blocks.append(block)
                        else:
                            if hint == ":":
                                # A colon printed in regular type after a bold heading.
                                title = title + ":"
                                hint = ""
                                hint_words = []
                            blocks.append(heading_entry(title, hint, title_words or row_words))
                            if (
                                hint_words
                                and looks_like_label(hint)
                                and not hint.startswith("(")
                            ):
                                # A label printed beside a heading (older CRUK template:
                                # the title on the left, "PATIENT'S FIRST NAME(S):" on the
                                # right of the same line).
                                last = hint_words[-1]
                                x = last["x1"] + 4.0
                                width = max(50.0, min(180.0, page.width - 30.0 - x))
                                field_count += 1
                                lowered = hint.lower()
                                if "sign" in lowered:
                                    form = "signature"
                                elif lowered.startswith("date"):
                                    form = "date"
                                else:
                                    form = "text"
                                blocks.append(
                                    {
                                        "kind": "field",
                                        "key": f"field-{field_count}",
                                        "label": hint.strip(),
                                        "form": form,
                                        "pos": {
                                            "page": number,
                                            "x": round(x, 2),
                                            "y": round(page.height - last["bottom"], 2),
                                            "w": round(width, 2),
                                        },
                                    }
                                )
                        index = look
                        continue

                    labels = field_labels(text)
                    # A blank inside running text ("be ____%.", "treatment side effect to
                    # be ____") starts lowercase: it is a blank in a sentence, not a field.
                    labels = [
                        label
                        for label in labels
                        if label[:1].isupper() or label[:1].isdigit() or label[:1] in "("
                    ]
                    line_looks_label = looks_like_label(text) and not any(
                        ch.isdigit() or ch == "%" for ch in text
                    )
                    if not line_looks_label and ":" in text and text[:1].isupper():
                        head, tail = text.split(":", 1)
                        if (
                            "(" in tail
                            and len(head) <= 50
                            and len(text) <= 100
                            and ". " not in head
                            and below_rules(stream, index + 1)
                        ):
                            line_looks_label = True
                    label_groups: list[list[dict]] = []
                    if not labels and line_looks_label:
                        groups = split_label_row(row_words)
                        if len(groups) > 1:
                            labels = [row_text(group).strip() for group in groups]
                            label_groups = groups
                    if labels or line_looks_label:
                        rules = rule_words(row_words)
                        below_list = below_rules(stream, index + 1) if not rules else []
                        if labels or rules or below_list:
                            if not labels:
                                label_groups = [row_words]
                            for spot, label in enumerate(labels or [text.strip()]):
                                if not label:
                                    continue
                                field_count += 1
                                lowered = label.lower()
                                if "sign" in lowered:
                                    form = "signature"
                                elif lowered.startswith("date"):
                                    form = "date"
                                else:
                                    form = "text"
                                block = {
                                    "kind": "field",
                                    "key": f"field-{field_count}",
                                    "label": label,
                                    "form": form,
                                }
                                if spot < len(rules):
                                    block["pos"] = rule_pos(rules[spot], page.height, number)
                                elif below_list:
                                    if spot < len(label_groups) and len(label_groups) > 1:
                                        group_words = label_groups[spot]
                                        gx0 = min(w["x0"] for w in group_words)
                                        gx1 = max(w["x1"] for w in group_words)
                                        pick = min(
                                            below_list,
                                            key=lambda rule: (
                                                0
                                                if min(gx1, rule["x1"])
                                                - max(gx0, rule["x0"])
                                                > 0
                                                else 1,
                                                abs(rule["x0"] - gx0),
                                            ),
                                        )
                                    else:
                                        pick = below_list[min(spot, len(below_list) - 1)]
                                    block["pos"] = rule_pos(pick, page.height, number)
                                if "pos" not in block:
                                    # The printed rule may sit in a column stream of its
                                    # own (two-column signature blocks): find it by position.
                                    group_words = (
                                        label_groups[spot]
                                        if label_groups and spot < len(label_groups)
                                        else row_words
                                    )
                                    gx0 = min(w["x0"] for w in group_words)
                                    gx1 = max(w["x1"] for w in group_words)
                                    candidates = []
                                    for rule in page_rules:
                                        if not (
                                            row["bottom"] - 4.0
                                            <= rule["top"]
                                            <= row["bottom"] + 55.0
                                        ):
                                            continue
                                        if rule["x0"] > gx1 + 45.0:
                                            continue
                                        overlap = min(gx1 + 25.0, rule["x1"]) - max(
                                            gx0, rule["x0"]
                                        )
                                        if overlap <= 0 and abs(rule["x0"] - gx1) > 25.0:
                                            continue
                                        candidates.append((rule["top"], -overlap, rule))
                                    if candidates:
                                        candidates.sort(key=lambda item: (item[0], item[1]))
                                        block["pos"] = rule_pos(
                                            candidates[0][2], page.height, number
                                        )
                                blocks.append(block)
                        elif (
                            text.endswith(":")
                            and split_label_row(row_words)
                            and not any(ch.isdigit() or ch == "%" for ch in text)
                        ):
                            # Section headings ending in a colon ("Enfortumab vedotin common
                            # side effects:", "Other risks continued:") are headings, not
                            # write-ins.
                            if SECTION_WORDS.search(text):
                                blocks.append(heading_entry(text.strip(), "", row_words))
                            else:
                                # Labels printed without a rule (older CRUK template:
                                # "Signed: Date:") are still fields: write on the space
                                # after the label.
                                groups = split_label_row(row_words)
                                for spot, group in enumerate(groups):
                                    label = row_text(group).strip()
                                    if not label or not label[:1].isupper():
                                        continue
                                    last = group[-1]
                                    x = last["x1"] + 4.0
                                    if spot + 1 < len(groups):
                                        width = groups[spot + 1][0]["x0"] - 4.0 - x
                                    else:
                                        width = min(180.0, page.width - 30.0 - x)
                                    width = max(width, 50.0)
                                    field_count += 1
                                    lowered = label.lower()
                                    if "sign" in lowered:
                                        form = "signature"
                                    elif lowered.startswith("date"):
                                        form = "date"
                                    else:
                                        form = "text"
                                    blocks.append(
                                        {
                                            "kind": "field",
                                            "key": f"field-{field_count}",
                                            "label": label,
                                            "form": form,
                                            "pos": {
                                                "page": number,
                                                "x": round(x, 2),
                                                "y": round(page.height - last["bottom"], 2),
                                                "w": round(width, 2),
                                            },
                                        }
                                    )
                        else:
                            # A section heading such as "Common side effects:", not a field.
                            blocks.append(heading_entry(text.strip(), "", row_words))
                        index += 1
                        continue

                    if is_bare_rule(text):
                        # A printed write-in line: when it sits under a heading the heading
                        # names the field ("Hospital/NHS Trust/NHS Board:", "Any other
                        # risks and information", "Contact details …").
                        if (
                            blocks
                            and blocks[-1]["kind"] == "heading"
                            and not blocks[-1].get("_has_writein")
                            and (
                                blocks[-1].get("_x0") is None
                                or min(
                                    max(w["x1"] for w in row_words),
                                    blocks[-1]["_x1"],
                                )
                                - max(
                                    min(w["x0"] for w in row_words),
                                    blocks[-1]["_x0"],
                                )
                                > 5.0
                            )
                        ):
                            heading_block = blocks[-1]
                            heading_block["_has_writein"] = True
                            field_count += 1
                            label = heading_block["text"]
                            if heading_block.get("hint"):
                                label = (label + " " + heading_block["hint"]).strip()
                            rules = rule_words(row_words)
                            block = {
                                "kind": "field",
                                "key": f"field-{field_count}",
                                "label": label,
                                "form": "text",
                                "multiline": False,
                                "hide_label": True,
                                "_from_heading": True,
                            }
                            if rules:
                                block["pos"] = rule_pos(rules[0], page.height, number)
                            blocks.append(block)
                        elif (
                            blocks
                            and blocks[-1]["kind"] == "para"
                            and not blocks[-1].get("_has_writein")
                            and blocks[-1].get("text", "").rstrip().endswith(":")
                        ):
                            para_block = blocks[-1]
                            para_block["_has_writein"] = True
                            field_count += 1
                            rules = rule_words(row_words)
                            block = {
                                "kind": "field",
                                "key": f"field-{field_count}",
                                "label": para_block["text"],
                                "form": "text",
                                "multiline": True,
                                "hide_label": True,
                            }
                            if rules:
                                block["pos"] = rule_pos(rules[0], page.height, number)
                            blocks.append(block)
                        elif blocks and blocks[-1].get("_from_heading"):
                            # A second blank line under the same heading means a multi-line
                            # write-in area; a single line stays a single-line field.
                            blocks[-1]["multiline"] = True
                        index += 1
                        continue

                    # Plain wording: join lines of the same paragraph.
                    if (
                        blocks
                        and blocks[-1]["kind"] == "para"
                        and blocks[-1].get("_stream") == stream_no
                        and row["top"] - blocks[-1].get("_bottom", 0.0) <= 16.0
                        and not text.startswith(("•", "·", "▪"))
                        and not re.match(r"^\d+[.)]\s", text)
                        and not (
                            blocks[-1]["text"].lstrip().startswith(("•", "·", "▪"))
                            and text[:1].isupper()
                            and blocks[-1]["text"].rstrip()[-1:] in ".)"
                        )
                        and (
                            blocks[-1].get("_size") is None
                            or abs(
                                max(w["size"] for w in row_words)
                                - blocks[-1]["_size"]
                            )
                            <= 0.6
                        )
                    ):
                        blocks[-1]["text"] = join_lines(blocks[-1]["text"], text)
                    else:
                        blocks.append({"kind": "para", "text": text})
                    blocks[-1]["_bottom"] = row["bottom"]
                    blocks[-1]["_stream"] = stream_no
                    blocks[-1]["_size"] = max(w["size"] for w in row_words)
                    index += 1

            # The footer, read as its own columns.
            raw_footer_rows = [row for row in rows if row["top"] >= footer_top]
            footer_rows = []
            for row in raw_footer_rows:
                row_x0 = min(w["x0"] for w in row["words"])
                row_x1 = max(w["x1"] for w in row["words"])
                row_width = max(1.0, row_x1 - row_x0)
                hidden = any(
                    other is not row
                    and abs(other["top"] - row["top"]) < 7.0
                    and (
                        max(w["x1"] for w in other["words"])
                        - min(w["x0"] for w in other["words"])
                        > 1.25 * row_width
                    )
                    and min(row_x1, max(w["x1"] for w in other["words"]))
                    - max(row_x0, min(w["x0"] for w in other["words"]))
                    > 0.5 * row_width
                    for other in raw_footer_rows
                )
                if not hidden:
                    footer_rows.append(row)
            footer_lines: list[dict] = []
            page_number = None
            for row in footer_rows:
                row_words_text = row_text(row["words"]).strip()
                if re.search(r"^\d+\s+of\s+\d+$", row_words_text):
                    page_number = row_words_text
                else:
                    footer_lines.append(row)
            if footer_lines:
                boundary = clean_boundary(footer_lines, page.width)
                if boundary is not None:
                    left_lines = []
                    right_lines = []
                    for row in footer_lines:
                        left_words, right_words = split_row(row, boundary)
                        if left_words:
                            line = row_text(left_words).strip()
                            line = re.sub(r"^\d\s+(?=To be retained)", "", line)
                            left_lines.append(line)
                        if right_words:
                            right_lines.append(row_text(right_words).strip())
                    if left_lines and right_lines:
                        blocks.append({"kind": "footer", "columns": [left_lines, right_lines]})
                    else:
                        blocks.append(
                            {"kind": "footer", "columns": [left_lines + right_lines]}
                        )
                else:
                    blocks.append(
                        {
                            "kind": "footer",
                            "columns": [[row_text(row["words"]).strip() for row in footer_lines]],
                        }
                    )
            if page_number:
                blocks.append({"kind": "page_number", "text": page_number})

            # "Patient identifier/label" is the sticker area at the top of the printed page:
            # keep the note at the top of the web page, just after its heading, whether it
            # came out as a paragraph or was absorbed into a heading merge.
            has_identifier = any(
                "Patient identifier/label" in row_text(row["words"])
                or (
                    any(w["text"].strip() == "Patient" for w in row["words"])
                    and any(
                        "identifier" in w["text"].lower()
                        and "label" in w["text"].lower()
                        for w in row["words"]
                    )
                )
                for row in rows
            )
            if has_identifier:
                for block in blocks:
                    for key in ("text", "hint"):
                        value = block.get(key)
                        if isinstance(value, str) and "Patient identifier/label" in value:
                            cleaned = value.replace("Patient identifier/label", "").strip(" ·-")
                            if cleaned:
                                block[key] = cleaned
                            elif key == "hint":
                                block[key] = ""
                            else:
                                block["_drop"] = True
                    for item in block.get("items", []) if block["kind"] in ("ticks", "choice_row") else []:
                        if "Patient identifier/label" in item.get("text", ""):
                            item["text"] = item["text"].replace("Patient identifier/label", "").strip(" ·-")
                blocks[:] = [block for block in blocks if not block.get("_drop")]
                position = 0
                for offset, earlier in enumerate(blocks):
                    if earlier["kind"] == "heading":
                        position = offset + 1
                        break
                blocks.insert(position, {"kind": "note", "text": "Patient identifier/label"})

            # "(please circle)" printed on its own row belongs to the "Copy accepted by
            # patient: yes / no" heading above it.
            for block in blocks:
                if block["kind"] == "para" and block.get("text", "").strip() == "(please circle)":
                    for earlier in blocks:
                        if earlier["kind"] == "heading" and earlier["text"].startswith("Copy accepted by patient"):
                            earlier["hint"] = (earlier.get("hint", "") + " (please circle)").strip()
                            block["_drop"] = True
                            break
            blocks[:] = [block for block in blocks if not block.get("_drop")]

            # Side-by-side fields in one visual row are read left to right.
            ordered_blocks: list[dict] = []
            block_index = 0
            while block_index < len(blocks):
                if blocks[block_index]["kind"] == "field" and blocks[block_index].get("pos"):
                    run_end = block_index
                    while (
                        run_end < len(blocks)
                        and blocks[run_end]["kind"] == "field"
                        and blocks[run_end].get("pos")
                    ):
                        run_end += 1
                    groups: list[list[dict]] = []
                    for entry in blocks[block_index:run_end]:
                        if (
                            groups
                            and abs(entry["pos"]["y"] - groups[-1][0]["pos"]["y"]) <= 7.0
                        ):
                            groups[-1].append(entry)
                        else:
                            groups.append([entry])
                    for group in groups:
                        ordered_blocks.extend(
                            sorted(group, key=lambda item: item["pos"]["x"])
                        )
                    block_index = run_end
                else:
                    ordered_blocks.append(blocks[block_index])
                    block_index += 1
            blocks[:] = ordered_blocks
            # A tick item can continue across a two-column page break: the second
            # column starts with a "... continued" heading and a lowercase paragraph.
            for block_index, block in enumerate(blocks):
                if (
                    block.get("kind") == "heading"
                    and block.get("text", "").strip().lower().endswith("continued")
                    and block_index + 1 < len(blocks)
                    and blocks[block_index + 1].get("kind") == "para"
                    and blocks[block_index + 1].get("text", "")[:1].islower()
                ):
                    for back in range(block_index - 1, -1, -1):
                        if blocks[back].get("kind") == "ticks" and blocks[back].get("items"):
                            item = blocks[back]["items"][-1]
                            item["text"] = join_lines(
                                item.get("text", ""), blocks[block_index + 1]["text"]
                            )
                            blocks[block_index + 1]["_drop"] = True
                            break
            blocks[:] = [block for block in blocks if not block.get("_drop")]
            # Leaflet checklists are laid out as two side-by-side columns on the paper
            # (standard leaflets on the left, "Other, please state:" on the right):
            # keep the standard boxes together and put "Other" last.
            leaflet_index = 0
            while leaflet_index < len(blocks):
                block = blocks[leaflet_index]
                heading_text = (block.get("text") or "").lower()
                if block.get("kind") == "heading" and "leaflet" in heading_text and "provided" in heading_text:
                    collected = []
                    continuation_lines: list[str] = []
                    end = leaflet_index + 1
                    while end < len(blocks) and blocks[end].get("kind") in (
                        "choice_row",
                        "ticks",
                        "para",
                    ):
                        section_block = blocks[end]
                        if section_block.get("kind") == "para":
                            continuation_lines.append(
                                (section_block.get("text") or "").strip()
                            )
                        else:
                            collected.extend(section_block.get("items", []))
                        end += 1
                    if len(collected) >= 2:
                        others = [
                            item
                            for item in collected
                            if re.match(
                                r"^other\b", (item.get("text") or "").strip().lower()
                            )
                        ]
                        standards = [
                            item
                            for item in collected
                            if not re.match(
                                r"^other\b", (item.get("text") or "").strip().lower()
                            )
                        ]
                        if others and standards:
                            if continuation_lines and standards:
                                first_other = next(
                                    (
                                        spot
                                        for spot, item in enumerate(collected)
                                        if re.match(
                                            r"^other\b",
                                            (item.get("text") or "").strip().lower(),
                                        )
                                    ),
                                    len(collected),
                                )
                                before_other = [
                                    item
                                    for item in collected[:first_other]
                                    if not re.match(
                                        r"^other\b",
                                        (item.get("text") or "").strip().lower(),
                                    )
                                ]
                                target_item = (
                                    before_other[-1] if before_other else standards[0]
                                )
                                for line in continuation_lines:
                                    if line:
                                        target_item["text"] = join_lines(
                                            target_item.get("text", ""), line
                                        )
                            for item in standards:
                                item.pop("write_in", None)
                                item.pop("pos", None)
                            for item in others:
                                item["write_in"] = True
                            blocks[leaflet_index + 1 : end] = [
                                {"kind": "choice_row", "items": standards + others}
                            ]
                            leaflet_index += 2
                            continue
                leaflet_index += 1

            for block in blocks:
                for private in ("_bottom", "_stream", "_has_writein", "_from_heading", "_size"):
                    block.pop(private, None)
            pages_out.append({"number": number, "blocks": blocks})

    return {
        "id": form_id,
        "name": bundle.get("regimen_name") or form_id,
        "therapy": bundle.get("therapy")
        or ("sact" if not form_id.startswith("rt-") else "radiotherapy"),
        "pages": pages_out,
    }


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    OUT.mkdir(parents=True, exist_ok=True)
    for form_id in sys.argv[1:]:
        data = build(form_id)
        target = OUT / f"{form_id}.mirror.json"
        target.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        for page in data["pages"]:
            kinds: dict[str, int] = {}
            for block in page["blocks"]:
                kinds[block["kind"]] = kinds.get(block["kind"], 0) + 1
            print(f"  {form_id} page {page['number']}: {kinds}")
        print(f"  {html.escape(str(target))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
