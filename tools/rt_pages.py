"""Dedicated page builders for the Royal College of Radiologists radiotherapy consent
template: page 1 (patient details + Details of radiotherapy table) and the final
statements/confirmation page. Other pages (side-effect tables) stay on the generic path."""
from __future__ import annotations

import mirror_page as M


def _text_words(words: list[dict]) -> list[dict]:
    return [
        w
        for w in words
        if w.get("fontname") != "GraphicRule"
        and not M.is_bare_rule(w["text"].strip())
        and w["text"].strip()
    ]


def _is_bold_word(word: dict) -> bool:
    return M.is_bold(word.get("fontname", ""))


def _line_segments(page) -> list[dict]:
    out: list[dict] = []
    for obj in list(page.lines) + list(page.rects):
        width = obj["x1"] - obj["x0"]
        height = obj["bottom"] - obj["top"]
        if height <= 2.5 and width >= 15:
            out.append(
                {
                    "x0": obj["x0"],
                    "x1": obj["x1"],
                    "top": (obj["top"] + obj["bottom"]) / 2.0,
                    "bottom": obj["bottom"],
                }
            )
    out.sort(key=lambda s: (round(s["top"], 1), s["x0"]))
    deduped: list[dict] = []
    for seg in out:
        if any(
            abs(seg["top"] - old["top"]) < 1.2
            and abs(seg["x0"] - old["x0"]) < 2.0
            and abs(seg["x1"] - old["x1"]) < 2.0
            for old in deduped
        ):
            continue
        deduped.append(seg)
    return deduped


def _pos(seg: dict, page, number: int) -> dict:
    return {
        "page": number,
        "x": round(seg["x0"], 2),
        "y": round(page.height - seg["bottom"], 2),
        "w": round(seg["x1"] - seg["x0"], 2),
    }


def _field_block(key: str, label: str, pos: dict | None = None) -> dict:
    lowered = label.strip().lower()
    if "sign" in lowered:
        form = "signature"
    elif lowered.startswith("date"):
        form = "date"
    else:
        form = "text"
    block = {"kind": "field", "key": key, "label": label, "form": form}
    if pos:
        block["pos"] = pos
    return block


def _fields_from_rules(
    rows: list[dict],
    segments: list[dict],
    page,
    number: int,
    key_prefix: str,
    max_gap: float = 45.0,
) -> list[dict]:
    """Match bold label rows to the horizontal rule below them."""
    fields: dict[int, list[str]] = {}
    for row in rows:
        text_words = [w for w in row["words"] if not _is_bold_word(w) or True]
        if not text_words:
            continue
        groups: list[list[dict]] = []
        for word in sorted(text_words, key=lambda w: w["x0"]):
            if groups and word["x0"] - max(w["x1"] for w in groups[-1]) <= 14.0:
                groups[-1].append(word)
            else:
                groups.append([word])
        for group in groups:
            gx0 = min(w["x0"] for w in group)
            gx1 = max(w["x1"] for w in group)
            candidates = [
                (idx, seg)
                for idx, seg in enumerate(segments)
                if 0 < seg["top"] - row["top"] <= max_gap
                and min(gx1, seg["x1"]) - max(gx0, seg["x0"]) > 4.0
            ]
            if not candidates:
                continue
            idx, _ = min(candidates, key=lambda item: item[1]["top"] - row["top"])
            label = M.row_text(group).strip()
            if label:
                fields.setdefault(idx, []).append(label)
    blocks: list[dict] = []
    for out_index, idx in enumerate(sorted(fields, key=lambda i: (segments[i]["top"], segments[i]["x0"]))):
        label = " ".join(fields[idx]).strip()
        blocks.append(
            _field_block(
                f"{key_prefix}-{out_index + 1}",
                label,
                _pos(segments[idx], page, number),
            )
        )
    return blocks


def _detect_tables(page) -> list[dict]:
    verticals: list[dict] = []
    for line in page.lines:
        if abs(line["x0"] - line["x1"]) < 1.5 and line["bottom"] - line["top"] > 10:
            verticals.append(
                {
                    "x": (line["x0"] + line["x1"]) / 2.0,
                    "top": line["top"],
                    "bottom": line["bottom"],
                }
            )
    for rect in page.rects:
        if rect["x1"] - rect["x0"] < 1.5 and rect["bottom"] - rect["top"] > 10:
            verticals.append(
                {
                    "x": (rect["x0"] + rect["x1"]) / 2.0,
                    "top": rect["top"],
                    "bottom": rect["bottom"],
                }
            )
    verticals = [
        item
        for item in verticals
        if page.width * 0.12 <= item["x"] <= page.width * 0.45
    ]
    verticals.sort(key=lambda item: item["top"])
    segments = _line_segments(page)
    tables: list[dict] = []
    for item in verticals:
        if any(
            abs(item["x"] - old["x"]) < 2.0
            and abs(item["top"] - old["top"]) < 3.0
            and abs(item["bottom"] - old["bottom"]) < 3.0
            for old in tables
        ):
            continue
        tables.append({**item, "segments": segments})
    return tables


def _join_lines(texts: list[str]) -> str:
    out = ""
    for text in texts:
        out = M.join_lines(out, text) if out else text
    return out


def _cell_heading(words: list[dict]) -> dict | None:
    text_words = _text_words(words)
    if not text_words:
        return None
    rows = M.rows_of(text_words)
    entries: list[tuple[str, bool, float]] = []
    for row in rows:
        words_row = sorted(row["words"], key=lambda w: w["x0"])
        line = M.row_text(words_row).strip()
        if not line:
            continue
        entries.append(
            (
                line,
                all(_is_bold_word(w) for w in words_row),
                max(w["size"] for w in words_row),
            )
        )
    if not entries:
        return None
    label_lines = [entries[0][0]]
    index = 1
    last_top = rows[0]["top"]
    if entries[0][1] and entries[0][2] >= 10.5:
        while index < len(entries) and entries[index][1] and entries[index][2] >= 10.5:
            if rows[index]["top"] - last_top > 12.5:
                break
            label_lines.append(entries[index][0])
            last_top = rows[index]["top"]
            index += 1
    hint_lines = [entry[0] for entry in entries[index:]]
    return {
        "kind": "heading",
        "text": _join_lines(label_lines),
        "hint": _join_lines(hint_lines),
    }


def _rowwise_blocks(
    number: int,
    page,
    right_words: list[dict],
    right_boxes: list[dict],
    y0: float,
    y1: float,
    write_segments: list[dict],
    key_prefix: str,
) -> list[dict]:
    rows = M.rows_of(right_words) if right_words else []
    blocks: list[dict] = []
    first_box_top = min(b["top"] for b in right_boxes)
    for row in rows:
        if row["top"] < first_box_top - 6.0:
            line = M.row_text(row["words"]).strip()
            if line:
                blocks.append({"kind": "para", "text": line})
    ordered = sorted(right_boxes, key=lambda b: (b["top"], b["x0"]))
    groups: list[list[dict]] = []
    for box in ordered:
        if groups and abs(box["top"] - groups[-1][0]["top"]) <= 4.0:
            groups[-1].append(box)
        else:
            groups.append([box])
    items: list[dict] = []
    for group_index, group in enumerate(groups):
        group_sorted = sorted(group, key=lambda b: b["x0"])
        row_top = group_sorted[0]["top"]
        next_group_top = (
            groups[group_index + 1][0]["top"] if group_index + 1 < len(groups) else y1
        )
        row_words = sorted(
            [
                w
                for row in rows
                if abs(row["top"] - row_top) <= 7.0
                for w in row["words"]
            ],
            key=lambda w: w["x0"],
        )
        assigned: dict[str, list[dict]] = {box["id"]: [] for box in group_sorted}
        for spot in range(len(group_sorted) + 1):
            prev_box = group_sorted[spot - 1] if spot > 0 else None
            next_box = group_sorted[spot] if spot < len(group_sorted) else None
            left_edge = prev_box["x1"] if prev_box else -1e9
            right_edge = next_box["x0"] if next_box else 1e9
            segment = [
                w
                for w in row_words
                if left_edge - 0.5 <= (w["x0"] + w["x1"]) / 2.0 <= right_edge + 0.5
                and not (prev_box and w["x0"] < prev_box["x1"] - 0.5)
                and not (next_box and w["x1"] > next_box["x0"] + 0.5)
            ]
            if not segment:
                continue
            gap_prev = (segment[0]["x0"] - prev_box["x1"]) if prev_box else 1e9
            gap_next = (next_box["x0"] - segment[-1]["x1"]) if next_box else 1e9
            if prev_box and gap_prev <= 12.0 and gap_prev <= gap_next:
                target = prev_box
            elif next_box and gap_next <= 12.0:
                target = next_box
            elif prev_box and next_box:
                target = prev_box if gap_prev <= gap_next else next_box
            elif prev_box:
                target = prev_box
            else:
                target = next_box
            if target is not None:
                assigned[target["id"]].extend(segment)
        for idx, box in enumerate(group_sorted):
            option_words = sorted(assigned[box["id"]], key=lambda w: w["x0"])
            text = M.row_text(option_words).strip()
            entry = {"id": box["id"], "text": text}
            if text.rstrip().endswith(":"):
                entry["write_in"] = True
            min_write_x = (
                box["x0"] - 5.0
                if "specify" in text.lower()
                else box["x1"] - 5.0
            )
            candidates = [
                seg
                for seg in write_segments
                if box["top"] - 1.0
                <= seg["top"]
                <= min(box["top"] + 45.0, next_group_top - 1.0, y1)
                and seg["x0"] >= min_write_x
            ]
            if candidates:
                seg = min(candidates, key=lambda s: abs(s["top"] - box["top"]))
                entry["write_in"] = True
                entry["pos"] = _pos(seg, page, number)
            items.append(entry)
    if items:
        blocks.append({"kind": "ticks", "items": items})
    for row in rows:
        if row["top"] < first_box_top - 6.0:
            continue
        if any(abs(b["top"] - row["top"]) <= 6.0 for b in right_boxes):
            continue
        line = M.row_text(row["words"]).strip()
        if line:
            blocks.append({"kind": "para", "text": line})
    return blocks


def _column_blocks(
    number: int,
    page,
    col_words: list[dict],
    col_boxes: list[dict],
    slab_top: float,
    slab_bottom: float,
    write_segments: list[dict],
    key_prefix: str,
) -> list[dict]:
    text_words = _text_words(col_words)
    if not col_boxes:
        rows = M.rows_of(text_words) if text_words else []
        if not rows:
            return []
        texts = [M.row_text(r["words"]).strip() for r in rows if M.row_text(r["words"]).strip()]
        joined = _join_lines(texts)
        return [{"kind": "para", "text": joined}] if joined else []
    boxes = sorted(col_boxes, key=lambda b: (b["top"], b["x0"]))
    rows = M.rows_of(text_words) if text_words else []
    blocks: list[dict] = []
    first_box_top = boxes[0]["top"]
    for leading_index, row in enumerate(rows):
        if row["top"] < first_box_top - 6.0:
            line = M.row_text(row["words"]).strip()
            if not line:
                continue
            row_x0 = min(w["x0"] for w in row["words"])
            row_x1 = max(w["x1"] for w in row["words"])
            below = [
                seg
                for seg in write_segments
                if row["top"] < seg["top"] <= row["top"] + 55.0
                and seg["top"] > row["bottom"] - 2.0
                and seg["x0"] >= row_x1 - 5.0
                and seg["x0"] > row_x0
            ]
            if below:
                seg = min(below, key=lambda s: s["top"])
                blocks.append(
                    _field_block(
                        f"{key_prefix}-lead-{leading_index}",
                        line,
                        _pos(seg, page, number),
                    )
                )
            elif all(_is_bold_word(w) for w in row["words"]):
                blocks.append({"kind": "heading", "text": line, "hint": ""})
            else:
                blocks.append({"kind": "para", "text": line})
    used_rows: set[int] = set()
    items: list[dict] = []
    for box in boxes:
        end_top = slab_bottom
        next_boxes = [b["top"] for b in boxes if b["top"] > box["top"] + 4.0]
        if next_boxes:
            end_top = min(next_boxes) - 5.0
        option_rows: list[dict] = []
        for row in rows:
            if row["top"] < box["top"] - 6.0 or row["top"] >= end_top:
                continue
            option_rows.append(row)
        label_row = None
        for row in option_rows:
            if abs(row["top"] - box["top"]) <= 6.0:
                label_row = row
                break
        if label_row is None:
            continue
        label_words = [
            w
            for w in sorted(label_row["words"], key=lambda w: w["x0"])
            if w["x0"] >= box["x1"] - 1.0
        ]
        label_text = M.row_text(label_words).strip()
        label_x0 = min((w["x0"] for w in label_words), default=box["x1"] + 5.0)
        label_size = max((w["size"] for w in label_words), default=11.0)
        end_size = (
            max(label_words, key=lambda w: w["x0"])["size"]
            if label_words
            else label_size
        )
        parts = [label_text] if label_text else []
        last_top = label_row["top"]
        for row in option_rows:
            if row is label_row or row["top"] <= label_row["top"]:
                continue
            row_text = M.row_text(row["words"]).strip()
            if not row_text:
                continue
            row_size = max(w["size"] for w in row["words"])
            row_x0 = min(w["x0"] for w in row["words"])
            if (
                row["top"] - last_top <= 17.0
                and abs(row_size - end_size) <= 1.2
                and row_x0 >= label_x0 - 2.0
            ):
                parts.append(row_text)
                last_top = row["top"]
                used_rows.add(id(row))
        option_text = _join_lines(parts).strip()
        entry = {"id": box["id"], "text": option_text}
        if option_text.rstrip().endswith(":"):
            entry["write_in"] = True
        # An underline just below/after the label is a write-in.
        rule_right = max((w["x1"] for w in label_words), default=box["x1"])
        next_box_top = min(
            (b["top"] for b in boxes if b["top"] > box["top"] + 4.0),
            default=slab_bottom,
        )
        is_specify = "specify" in option_text.lower()
        min_x = (box["x0"] - 5.0) if is_specify else (rule_right - 8.0)
        max_dy = 50.0 if is_specify else 30.0
        candidates = [
            seg
            for seg in write_segments
            if box["top"] + 1.0
            <= seg["top"]
            <= min(box["top"] + max_dy, next_box_top + 0.5)
            and seg["x0"] >= min_x
            and seg["x1"] <= page.width + 1.0
        ]
        if candidates:
            seg = min(candidates, key=lambda s: abs(s["top"] - box["top"]))
            entry["write_in"] = True
            entry["pos"] = _pos(seg, page, number)
        items.append(entry)
        pending_rows = [
            row
            for row in sorted(option_rows, key=lambda r: r["top"])
            if row is not label_row
            and row["top"] > label_row["top"]
            and id(row) not in used_rows
            and M.row_text(row["words"]).strip()
        ]
        if pending_rows:
            if items:
                blocks.append({"kind": "ticks", "items": items})
                items = []
            p_index = 0
            while p_index < len(pending_rows):
                prow = pending_rows[p_index]
                used_rows.add(id(prow))
                pline = M.row_text(prow["words"]).strip()
                if pline.rstrip().endswith(":"):
                    px0 = min(w["x0"] for w in prow["words"])
                    field = _field_block(
                        f"{key_prefix}-gap-{box['id']}-{p_index}",
                        pline,
                        {
                            "page": number,
                            "x": round(px0, 2),
                            "y": round(page.height - (prow["bottom"] + 14.0), 2),
                            "w": round(page.width - px0 - 10.0, 2),
                        },
                    )
                    field["multiline"] = True
                    blocks.append(field)
                    p_index += 1
                    continue
                para = pline
                base_size = max(w["size"] for w in prow["words"])
                last_top = prow["top"]
                p_index += 1
                while p_index < len(pending_rows):
                    nxt = pending_rows[p_index]
                    nline = M.row_text(nxt["words"]).strip()
                    if (
                        nline.rstrip().endswith(":")
                        or nxt["top"] - last_top > 17.0
                        or abs(max(w["size"] for w in nxt["words"]) - base_size) > 1.2
                    ):
                        break
                    used_rows.add(id(nxt))
                    para = M.join_lines(para, nline)
                    last_top = nxt["top"]
                    p_index += 1
                blocks.append({"kind": "para", "text": para})
    if items:
        blocks.append({"kind": "ticks", "items": items})
    for row in rows:
        if id(row) in used_rows:
            continue
        if any(abs(row["top"] - box["top"]) <= 6.0 for box in boxes):
            continue
        if row["top"] < first_box_top - 6.0:
            continue
        line = M.row_text(row["words"]).strip()
        if line:
            blocks.append({"kind": "para", "text": line})
    return blocks


def _extra_table_blocks(
    number: int,
    page,
    table: dict,
    text_words: list[dict],
    boxes: list[dict],
    table_index: int,
) -> list[dict]:
    blocks: list[dict] = []
    table_x = table["x"]
    boundaries = [table["top"]]
    for seg in sorted(table["segments"], key=lambda s: s["top"]):
        if (
            table["top"] + 2.0 < seg["top"] < table["bottom"] + 2.0
            and seg["x1"] - seg["x0"] >= page.width * 0.7
            and seg["x0"] <= table_x - 5.0
            and abs(seg["top"] - boundaries[-1]) > 2.0
        ):
            boundaries.append(seg["top"])
    if abs(table["bottom"] - boundaries[-1]) > 2.0:
        boundaries.append(table["bottom"])
    else:
        boundaries[-1] = max(boundaries[-1], table["bottom"])
    write_segments = [
        seg
        for seg in table["segments"]
        if table["top"] < seg["top"] < table["bottom"]
        and seg["x0"] >= table_x - 1.0
    ]
    for idx in range(len(boundaries) - 1):
        y0, y1 = boundaries[idx], boundaries[idx + 1]
        if y1 - y0 <= 4.0:
            continue
        slab_words = [
            w for w in text_words if y0 - 1.5 <= w["top"] < y1 - 1.5
        ]
        slab_boxes = [b for b in boxes if y0 - 2.0 <= b["top"] < y1 - 1.5]
        left_words = [
            w for w in slab_words if (w["x0"] + w["x1"]) / 2.0 < table_x
        ]
        right_words = [
            w for w in slab_words if (w["x0"] + w["x1"]) / 2.0 >= table_x
        ]
        heading = _cell_heading(left_words)
        if heading:
            blocks.append(heading)
        right_boxes = [
            b
            for b in slab_boxes
            if (b["x0"] + b["x1"]) / 2.0 >= table_x
        ]
        if (
            heading
            and heading["text"].strip().endswith(":")
            and not right_words
            and not right_boxes
        ):
            field = _field_block(
                f"rt-p{number}-s{idx}-blank",
                heading["text"].strip(),
                {
                    "page": number,
                    "x": round(table_x + 5.0, 2),
                    "y": round(page.height - (y0 + 16.0), 2),
                    "w": round(page.width - table_x - 12.0, 2),
                },
            )
            field["hide_label"] = True
            field["multiline"] = True
            blocks.append(field)
        blocks.extend(
            _column_blocks(
                number,
                page,
                right_words,
                right_boxes,
                y0,
                y1,
                write_segments,
                f"rt-p{number}-t{table_index}-s{idx}",
            )
        )
    return blocks


def _prose_blocks(rows: list[dict]) -> list[dict]:
    rows = [row for row in rows if M.row_text(row["words"]).strip()]
    if not rows:
        return []
    texts = [M.row_text(row["words"]).strip() for row in rows]
    first_bold = all(_is_bold_word(w) for w in rows[0]["words"])
    if first_bold:
        blocks = [{"kind": "heading", "text": texts[0], "hint": ""}]
        if len(texts) > 1:
            blocks.append({"kind": "para", "text": _join_lines(texts[1:])})
        return blocks
    return [{"kind": "para", "text": _join_lines(texts)}]


def build_details_page(
    number: int,
    page,
    words: list[dict],
    boxes: list[dict],
    rows: list[dict],
    footer_top: float,
) -> list[dict] | None:
    text_words = _text_words(words)
    all_rows = M.rows_of(text_words)
    table_heading_row = None
    for row in all_rows:
        if M.row_text(row["words"]).strip().lower().startswith("details of radiotherapy"):
            table_heading_row = row
            break
    tables = _detect_tables(page)
    if table_heading_row is None or not tables:
        return None
    patient_heading_row = None
    for row in all_rows:
        if M.row_text(row["words"]).strip().lower() == "patient details":
            patient_heading_row = row
            break
    if patient_heading_row is None:
        return None
    blocks: list[dict] = []
    above = [row for row in all_rows if row["top"] < patient_heading_row["top"]]
    title_rows = [row for row in above if any(w["size"] >= 18.0 for w in row["words"])]
    intro_rows = [row for row in above if row not in title_rows]
    if title_rows:
        blocks.append(
            {
                "kind": "heading",
                "text": _join_lines([M.row_text(r["words"]).strip() for r in title_rows]),
                "hint": "",
            }
        )
    if intro_rows:
        blocks.append(
            {
                "kind": "para",
                "text": _join_lines([M.row_text(r["words"]).strip() for r in intro_rows]),
            }
        )
    blocks.append({"kind": "heading", "text": "Patient details", "hint": ""})
    field_rows = [
        row
        for row in all_rows
        if patient_heading_row["bottom"] < row["top"] < table_heading_row["top"] - 1.0
    ]
    segments = [
        seg
        for seg in tables[0]["segments"]
        if patient_heading_row["bottom"] < seg["top"] < table_heading_row["top"]
        and seg["x1"] <= page.width + 1.0
    ]
    blocks.extend(_fields_from_rules(field_rows, segments, page, number, f"rt-p{number}-f"))
    blocks.append(
        {
            "kind": "heading",
            "text": M.row_text(table_heading_row["words"]).strip(),
            "hint": "",
        }
    )
    blocks.extend(
        _prose_blocks(
            [
                row
                for row in all_rows
                if table_heading_row["bottom"] < row["top"] < tables[0]["top"] - 3.0
                and row["top"] < footer_top
            ]
        )
    )
    table = tables[0]
    table_x = table["x"]
    next_table_top = tables[1]["top"] if len(tables) > 1 else footer_top
    extra_lines = sorted(
        {
            round(seg["top"], 2)
            for seg in table["segments"]
            if table["bottom"] + 1.0 < seg["top"] < next_table_top
            and seg["x1"] - seg["x0"] >= page.width * 0.7
            and seg["x0"] <= table_x - 5.0
        }
    )
    if extra_lines and any(
        table["bottom"] < box["top"] < extra_lines[0] for box in boxes
    ):
        table = {**table, "bottom": extra_lines[0]}
    boundaries = [table["top"]]
    for seg in sorted(table["segments"], key=lambda s: s["top"]):
        if (
            table["top"] + 2.0 < seg["top"] < table["bottom"] + 2.0
            and seg["x1"] - seg["x0"] >= page.width * 0.7
            and seg["x0"] <= table_x - 5.0
            and abs(seg["top"] - boundaries[-1]) > 2.0
        ):
            boundaries.append(seg["top"])
    if abs(table["bottom"] - boundaries[-1]) > 2.0:
        boundaries.append(table["bottom"])
    else:
        boundaries[-1] = max(boundaries[-1], table["bottom"])
    write_segments = [
        seg
        for seg in table["segments"]
        if table["top"] < seg["top"] < table["bottom"]
        and seg["x0"] >= table_x - 1.0
    ]
    for idx in range(len(boundaries) - 1):
        y0, y1 = boundaries[idx], boundaries[idx + 1]
        if y1 - y0 <= 4.0:
            continue
        slab_words = [
            w
            for w in text_words
            if y0 - 1.5 <= w["top"] < y1 - 1.5
        ]
        slab_boxes = [b for b in boxes if y0 - 2.0 <= b["top"] < y1 - 1.5]
        left_words = [
            w for w in slab_words if (w["x0"] + w["x1"]) / 2.0 < table_x
        ]
        right_words = [
            w for w in slab_words if (w["x0"] + w["x1"]) / 2.0 >= table_x
        ]
        heading = _cell_heading(left_words)
        if heading:
            blocks.append(heading)
        right_boxes = [
            b
            for b in slab_boxes
            if (b["x0"] + b["x1"]) / 2.0 >= table_x
        ]
        if (
            heading
            and heading["text"].strip().endswith(":")
            and not right_words
            and not right_boxes
        ):
            field = _field_block(
                f"rt-p{number}-s{idx}-blank",
                heading["text"].strip(),
                {
                    "page": number,
                    "x": round(table_x + 5.0, 2),
                    "y": round(page.height - (y0 + 16.0), 2),
                    "w": round(page.width - table_x - 12.0, 2),
                },
            )
            field["hide_label"] = True
            field["multiline"] = True
            blocks.append(field)
        if right_boxes:
            sorted_by_center = sorted(
                right_boxes, key=lambda b: (b["x0"] + b["x1"]) / 2.0
            )
            box_clusters: list[list[dict]] = []
            last_center = None
            for box in sorted_by_center:
                center = (box["x0"] + box["x1"]) / 2.0
                if (
                    box_clusters
                    and last_center is not None
                    and center - last_center <= 20.0
                ):
                    box_clusters[-1].append(box)
                else:
                    box_clusters.append([box])
                last_center = center
            row_wise = False
            cluster_sizes = [len(cluster) for cluster in box_clusters]
            if (
                len(box_clusters) >= 2
                and sum(1 for size in cluster_sizes if size >= 2) == 1
                and all(size == 1 for size in cluster_sizes if size < 2)
            ):
                row_wise = True
            if len(box_clusters) >= 2 and len(set(cluster_sizes)) == 1:
                sizes = cluster_sizes[0]
                if sizes >= 2:
                    tops = [
                        [b["top"] for b in sorted(c, key=lambda b: b["top"])]
                        for c in box_clusters
                    ]
                    row_wise = all(
                        abs(tops[i][k] - tops[0][k]) <= 4.0
                        for i in range(1, len(tops))
                        for k in range(sizes)
                    )
            if row_wise:
                blocks.extend(
                    _rowwise_blocks(
                        number,
                        page,
                        right_words,
                        right_boxes,
                        y0,
                        y1,
                        write_segments,
                        f"rt-p{number}-s{idx}-rw",
                    )
                )
                continue
            if len(box_clusters) > 1:
                merged_clusters: list[list[dict]] = [box_clusters[0]]
                for cluster in box_clusters[1:]:
                    previous_center = sum(
                        (b["x0"] + b["x1"]) / 2.0 for b in merged_clusters[-1]
                    ) / len(merged_clusters[-1])
                    current_center = sum(
                        (b["x0"] + b["x1"]) / 2.0 for b in cluster
                    ) / len(cluster)
                    if current_center - previous_center <= 100.0:
                        merged_clusters[-1].extend(cluster)
                    else:
                        merged_clusters.append(cluster)
                box_clusters = merged_clusters
            if len(box_clusters) == 1:
                col_bounds = [(table_x, page.width)]
            else:
                split_points = [
                    min(b["x0"] for b in box_clusters[i + 1]) - 2.0
                    for i in range(len(box_clusters) - 1)
                ]
                col_bounds = []
                start = table_x
                for split_point in split_points:
                    col_bounds.append((start, split_point))
                    start = split_point
                col_bounds.append((start, page.width))
            for ci, (cx0, cx1) in enumerate(col_bounds):
                col_boxes = [
                    b
                    for b in right_boxes
                    if cx0 <= (b["x0"] + b["x1"]) / 2.0 < cx1
                ]
                col_words = [
                    w
                    for w in right_words
                    if cx0 <= (w["x0"] + w["x1"]) / 2.0 < cx1
                ]
                col_write_segments = [
                    seg
                    for seg in write_segments
                    if cx0 - 2.0 <= seg["x0"] < cx1
                ]
                tops = sorted(b["top"] for b in col_boxes)
                has_multi = any(
                    sum(1 for t in tops if abs(t - top) <= 4.0) > 1
                    for top in tops
                )
                if has_multi:
                    blocks.extend(
                        _rowwise_blocks(
                            number,
                            page,
                            col_words,
                            col_boxes,
                            y0,
                            y1,
                            col_write_segments,
                            f"rt-p{number}-s{idx}-c{ci}-rw",
                        )
                    )
                else:
                    blocks.extend(
                        _column_blocks(
                            number,
                            page,
                            col_words,
                            col_boxes,
                            y0,
                            y1,
                            col_write_segments,
                            f"rt-p{number}-s{idx}-c{ci}",
                        )
                    )
        else:
            blocks.extend(
                _column_blocks(
                    number,
                    page,
                    right_words,
                    [],
                    y0,
                    y1,
                    write_segments,
                    f"rt-p{number}-s{idx}-c0",
                )
            )
    previous_bottom = table["bottom"]
    for extra_index, extra_table in enumerate(tables[1:], start=1):
        between_rows = [
            row
            for row in all_rows
            if previous_bottom + 1.0 < row["top"] < extra_table["top"] - 1.0
            and row["top"] < footer_top
        ]
        blocks.extend(_prose_blocks(between_rows))
        if between_rows:
            last_row_bottom = max(row["bottom"] for row in between_rows)
            rules_between = [
                seg
                for seg in extra_table["segments"]
                if last_row_bottom + 1.0 < seg["top"] < extra_table["top"] - 1.0
                and seg["x1"] - seg["x0"] >= page.width * 0.7
            ]
            if rules_between:
                rule = min(rules_between, key=lambda seg: seg["top"])
                field = _field_block(
                    f"rt-p{number}-contact-{extra_index}",
                    "Contact details",
                    _pos(rule, page, number),
                )
                field["hide_label"] = True
                field["multiline"] = True
                blocks.append(field)
        blocks.extend(
            _extra_table_blocks(
                number, page, extra_table, text_words, boxes, extra_index
            )
        )
        previous_bottom = extra_table["bottom"]
    below_rows = [
        row
        for row in all_rows
        if row["top"] > previous_bottom + 1.0 and row["top"] < footer_top
    ]
    blocks.extend(_prose_blocks(below_rows))
    if below_rows:
        last_row_bottom = max(row["bottom"] for row in below_rows)
        rules_below = [
            seg
            for seg in tables[-1]["segments"]
            if last_row_bottom + 1.0 < seg["top"] < footer_top
            and seg["x1"] - seg["x0"] >= page.width * 0.7
        ]
        if rules_below:
            rule = min(rules_below, key=lambda seg: seg["top"])
            field = _field_block(
                f"rt-p{number}-contact",
                "Contact details",
                _pos(rule, page, number),
            )
            field["hide_label"] = True
            blocks.append(field)
    return blocks


def _choice_from_box_row(
    row: dict, row_boxes: list[dict], key_prefix: str
) -> list[dict]:
    ordered = sorted(row_boxes, key=lambda b: b["x0"])
    words = sorted(row["words"], key=lambda w: w["x0"])
    blocks: list[dict] = []
    leading = [w for w in words if w["x1"] < ordered[0]["x0"] - 1.0]
    if leading:
        label = M.row_text(leading).strip()
        if label:
            blocks.append({"kind": "para", "text": label})
    items = []
    for idx, box in enumerate(ordered):
        limit = ordered[idx + 1]["x0"] - 1.0 if idx + 1 < len(ordered) else 1e9
        option_words = [
            w for w in words if box["x1"] - 1.0 <= w["x0"] < limit
        ]
        text = M.row_text(option_words).strip()
        entry = {"id": box["id"], "text": text}
        if "details:" in text.lower():
            entry["write_in"] = True
        items.append(entry)
    blocks.append({"kind": "choice_row", "items": items})
    return blocks


def _split_bullet_paras(rows: list[dict]) -> list[dict]:
    blocks: list[dict] = []
    current = ""
    for row in rows:
        text = M.row_text(row["words"]).strip()
        if not text:
            continue
        if text.startswith(("–", "—", "•", "-")):
            if current:
                blocks.append({"kind": "para", "text": current})
            current = text
        elif current:
            current = M.join_lines(current, text)
        else:
            current = text
    if current:
        blocks.append({"kind": "para", "text": current})
    return blocks


def _column_statement_blocks(
    number: int,
    page,
    words: list[dict],
    boxes: list[dict],
    top_limit: float,
    footer_top: float,
    segments: list[dict],
    key_prefix: str,
) -> list[dict]:
    text_words = [w for w in _text_words(words) if top_limit - 2.0 <= w["top"] < footer_top]
    rows = M.rows_of(text_words)
    boxes = sorted(
        [b for b in boxes if top_limit - 2.0 <= b["top"] < footer_top],
        key=lambda b: b["top"],
    )
    blocks: list[dict] = []
    row_index = 0
    current_items: list[dict] = []
    last_entry: dict | None = None
    last_label_x0 = 0.0
    last_size = 0.0
    last_top = 0.0
    field_start_row: int | None = None
    used_box_ids: set[str] = set()

    def flush_ticks() -> None:
        nonlocal current_items, last_entry
        if current_items:
            blocks.append({"kind": "ticks", "items": current_items})
            current_items = []
        last_entry = None

    while row_index < len(rows):
        row = rows[row_index]
        text = M.row_text(row["words"]).strip()
        if text.lower().startswith("signature:"):
            field_start_row = row_index
            break
        near_boxes = [
            b
            for b in boxes
            if b["id"] not in used_box_ids and abs(b["top"] - row["top"]) <= 6.0
        ]
        if near_boxes:
            near_sorted = sorted(near_boxes, key=lambda b: b["x0"])
            first_box = near_sorted[0]
            leading = [w for w in row["words"] if w["x1"] < first_box["x0"] - 1.0]
            if leading:
                flush_ticks()
                blocks.append({"kind": "heading", "text": M.row_text(leading).strip(), "hint": ""})
            entries = []
            for idx, box in enumerate(near_sorted):
                used_box_ids.add(box["id"])
                limit = near_sorted[idx + 1]["x0"] - 1.0 if idx + 1 < len(near_sorted) else 1e9
                option_words = [
                    w for w in sorted(row["words"], key=lambda w: w["x0"])
                    if box["x1"] - 1.0 <= w["x0"] < limit
                ]
                label_text = M.row_text(option_words).strip()
                label_x0 = min((w["x0"] for w in option_words), default=box["x1"] + 4.0)
                size = max((w["size"] for w in option_words), default=10.0)
                entry = {"id": box["id"], "text": label_text}
                entries.append(entry)
                last_entry = entry
                last_label_x0 = label_x0
                last_size = size
                last_top = row["top"]
            current_items.extend(entries)
            row_index += 1
            continue
        if (
            current_items
            and last_entry is not None
            and row["top"] - last_top <= 17.0
            and row["top"] > last_top
            and (
                (
                    row["top"] - last_top <= 6.0
                    and min(w["x0"] for w in row["words"]) >= last_label_x0 - 2.0
                )
                or (
                    abs(max(w["size"] for w in row["words"]) - last_size) <= 1.2
                    and min(w["x0"] for w in row["words"]) >= last_label_x0 - 2.0
                )
            )
        ):
            last_entry["text"] = M.join_lines(last_entry["text"], text)
            last_top = row["top"]
            row_index += 1
            continue
        flush_ticks()
        if text:
            lower = text.lower()
            if lower.startswith(("statement of patient", "tick if relevant")):
                blocks.append({"kind": "heading", "text": text, "hint": ""})
            else:
                # Join consecutive ordinary lines of a wrapped paragraph; a new bullet
                # starts a new paragraph.
                para = text
                base_size = max(w["size"] for w in row["words"])
                look = row_index + 1
                while look < len(rows):
                    nxt = rows[look]
                    nxt_text = M.row_text(nxt["words"]).strip()
                    if (
                        any(abs(b["top"] - nxt["top"]) <= 6.0 for b in boxes)
                        or not nxt_text
                        or nxt_text.startswith(("–", "—", "•"))
                        or nxt_text.lower().startswith(
                            ("signature:", "tick if relevant", "statement of patient")
                        )
                        or abs(max(w["size"] for w in nxt["words"]) - base_size) > 1.0
                        or nxt["top"] - rows[look - 1]["top"] > 17.0
                    ):
                        break
                    para = M.join_lines(para, nxt_text)
                    look += 1
                blocks.append({"kind": "para", "text": para})
                row_index = look
                continue
        row_index += 1
    flush_ticks()
    if field_start_row is not None:
        remaining_rows = rows[field_start_row:]
        # Signature is a boxed write-in area; the other labels sit above rules.
        sig_row = remaining_rows[0]
        sig_seg = None
        for rect in page.rects:
            width = rect["x1"] - rect["x0"]
            height = rect["bottom"] - rect["top"]
            if (
                width > 120
                and height > 15
                and abs(rect["top"] - sig_row["top"] + 5.0) < 25.0
            ):
                sig_seg = rect
                break
        if sig_seg is not None:
            # The red label box on the left is excluded from the write-in area.
            red_left = None
            for rect in page.rects:
                if (
                    rect["x0"] >= sig_seg["x0"] - 2
                    and rect["x1"] < sig_seg["x0"] + 100
                    and abs(rect["top"] - sig_seg["top"]) < 4
                ):
                    red_left = rect
            x0 = red_left["x1"] + 1.0 if red_left else sig_seg["x0"] + 60.0
            pos = {
                "page": number,
                "x": round(x0, 2),
                "y": round(page.height - sig_seg["bottom"], 2),
                "w": round(sig_seg["x1"] - x0 - 2.0, 2),
            }
            blocks.append(_field_block(f"{key_prefix}-sig", "Signature:", pos))
            rest = remaining_rows[1:]
            rest_words = [w for row in rest for w in row["words"]]
            if rest_words:
                rest_rows = M.rows_of(rest_words)
            else:
                rest_rows = []
        else:
            rest_rows = remaining_rows
        if rest_rows:
            blocks.extend(
                _fields_from_rules(
                    rest_rows,
                    [
                        seg
                        for seg in segments
                        if seg["top"] > sig_row["top"] - 2.0
                        and seg["top"] < footer_top
                    ],
                    page,
                    number,
                    f"{key_prefix}-tail",
                    max_gap=55.0,
                )
            )
    return blocks


def build_statement_page(
    number: int,
    page,
    words: list[dict],
    boxes: list[dict],
    rows: list[dict],
    footer_top: float,
) -> list[dict] | None:
    text_words = _text_words(words)
    all_rows = M.rows_of(text_words)
    statement_row = None
    health_row = None
    for row in all_rows:
        text = M.row_text(row["words"]).strip()
        if text.startswith("Statement of health professional") and health_row is None:
            health_row = row
        if text.startswith("Statement of patient") and statement_row is None:
            statement_row = row
    if statement_row is None or health_row is None:
        return None
    segments = _line_segments(page)
    blocks: list[dict] = []
    # Header fields (Patient name / Patient unique identifier).
    header_rows = [
        row for row in all_rows if row["top"] < health_row["top"] - 8.0
    ]
    if header_rows:
        blocks.extend(
            _fields_from_rules(
                header_rows,
                [
                    seg
                    for seg in segments
                    if seg["top"] < health_row["top"]
                ],
                page,
                number,
                f"rt-p{number}-head",
                max_gap=40.0,
            )
        )
    # Full-width health professional section.
    top_rows = [
        row
        for row in all_rows
        if health_row["top"] - 2.0 <= row["top"] < statement_row["top"] - 2.0
    ]
    bullet_index = None
    for idx, row in enumerate(top_rows):
        if M.row_text(row["words"]).strip().startswith(("–", "—")):
            bullet_index = idx
            break
    heading_rows = top_rows[:bullet_index] if bullet_index is not None else top_rows[:1]
    rest_rows = top_rows[bullet_index:] if bullet_index is not None else top_rows[1:]
    heading_text = _join_lines([M.row_text(r["words"]).strip() for r in heading_rows])
    title = heading_text
    hint = ""
    if "(" in heading_text:
        cut = heading_text.index("(")
        title = heading_text[:cut].strip()
        hint = heading_text[cut:].strip()
    blocks.append({"kind": "heading", "text": title, "hint": hint})
    bullet_rows: list[dict] = []
    choice_rows: list[dict] = []
    post_choice_rows: list[dict] = []
    seen_boxes = False
    for row in rest_rows:
        near = [b for b in boxes if abs(b["top"] - row["top"]) <= 6.0 and b["x0"] < page.width * 0.6]
        if near:
            seen_boxes = True
            choice_rows.append(row)
        elif not seen_boxes:
            bullet_rows.append(row)
        else:
            post_choice_rows.append(row)
    blocks.extend(_split_bullet_paras(bullet_rows))
    for row in choice_rows:
        near = sorted(
            [
                b
                for b in boxes
                if abs(b["top"] - row["top"]) <= 6.0 and b["x0"] < page.width * 0.6
            ],
            key=lambda b: b["x0"],
        )
        if near:
            created = _choice_from_box_row(row, near, f"rt-p{number}-choice")
            blocks.extend(created)
    # Signature / Date / Name / Job title rows below the leaflet choices.
    last_choice_top = max((r["top"] for r in choice_rows), default=health_row["top"])
    field_rows = [row for row in post_choice_rows if row["top"] > last_choice_top]
    if field_rows:
        blocks.extend(
            _fields_from_rules(
                field_rows,
                [
                    seg
                    for seg in segments
                    if seg["top"] > last_choice_top - 5.0
                    and seg["top"] < statement_row["top"]
                ],
                page,
                number,
                f"rt-p{number}-hp",
                max_gap=45.0,
            )
        )
    # Split the remainder into left main column and right sidebar.
    right_candidates = [b["x0"] for b in boxes if b["x0"] > page.width * 0.6]
    boundary = (min(right_candidates) - 5.0) if right_candidates else page.width * 0.72
    lower_words = [
        w for w in text_words if w["top"] >= statement_row["top"] - 2.0 and w["top"] < footer_top
    ]
    left_words = [w for w in lower_words if (w["x0"] + w["x1"]) / 2.0 < boundary]
    right_words = [w for w in lower_words if (w["x0"] + w["x1"]) / 2.0 >= boundary]
    left_boxes = [b for b in boxes if (b["x0"] + b["x1"]) / 2.0 < boundary and b["top"] < footer_top]
    right_boxes = [b for b in boxes if (b["x0"] + b["x1"]) / 2.0 >= boundary and b["top"] < footer_top]
    mid_candidates = [
        b
        for b in boxes
        if statement_row["top"] - 2.0 <= b["top"] < footer_top
        and page.width * 0.32 <= (b["x0"] + b["x1"]) / 2.0 < boundary - 2.0
    ]
    if mid_candidates:
        left_blocks = _build_brachy_statement_lower(
            number,
            page,
            text_words,
            boxes,
            statement_row["top"],
            footer_top,
            segments,
            boundary,
        )
    else:
        left_blocks = _column_statement_blocks(
            number,
            page,
            left_words,
            left_boxes,
            statement_row["top"],
            footer_top,
            segments,
            f"rt-p{number}-l",
        )
    blocks.extend(left_blocks)
    right_blocks = _build_sidebar_blocks(
        number, page, right_words, right_boxes, footer_top, segments, f"rt-p{number}-r"
    )
    blocks.extend(right_blocks)
    return blocks


def _build_sidebar_blocks(
    number: int,
    page,
    words: list[dict],
    boxes: list[dict],
    footer_top: float,
    segments: list[dict],
    key_prefix: str,
) -> list[dict]:
    text_words = [w for w in _text_words(words) if w["top"] < footer_top]
    rows = M.rows_of(text_words)
    boxes = sorted([b for b in boxes if b["top"] < footer_top], key=lambda b: b["top"])
    blocks: list[dict] = []
    row_index = 0
    current_items: list[dict] = []
    last_entry: dict | None = None
    last_label_x0 = 0.0
    last_size = 0.0
    last_top = 0.0
    confirmation_row_idx = None
    for idx, row in enumerate(rows):
        if M.row_text(row["words"]).strip().lower().startswith("patient confirmation"):
            confirmation_row_idx = idx
            break
    sig_row_idx = None
    for idx, row in enumerate(rows):
        if confirmation_row_idx is not None and idx >= confirmation_row_idx:
            break
        if M.row_text(row["words"]).strip().lower().startswith("signature:"):
            sig_row_idx = idx

    def flush_ticks() -> None:
        nonlocal current_items, last_entry
        if current_items:
            blocks.append({"kind": "ticks", "items": current_items})
            current_items = []
        last_entry = None

    if confirmation_row_idx is None:
        return blocks
    stop_candidates = [confirmation_row_idx]
    if sig_row_idx is not None:
        stop_candidates.append(sig_row_idx)
    stop_idx = min(stop_candidates)
    used_box_ids: set[str] = set()
    while row_index < stop_idx:
        row = rows[row_index]
        text = M.row_text(row["words"]).strip()
        near_boxes = [
            b
            for b in boxes
            if b["id"] not in used_box_ids and abs(b["top"] - row["top"]) <= 6.0
        ]
        if near_boxes:
            near_sorted = sorted(near_boxes, key=lambda b: b["x0"])
            first_box = near_sorted[0]
            leading = [w for w in row["words"] if w["x1"] < first_box["x0"] - 1.0]
            if leading:
                flush_ticks()
                blocks.append({"kind": "heading", "text": M.row_text(leading).strip(), "hint": ""})
            entries = []
            for idx, box in enumerate(near_sorted):
                used_box_ids.add(box["id"])
                limit = near_sorted[idx + 1]["x0"] - 1.0 if idx + 1 < len(near_sorted) else 1e9
                option_words = [
                    w for w in sorted(row["words"], key=lambda w: w["x0"])
                    if box["x1"] - 1.0 <= w["x0"] < limit
                ]
                label_text = M.row_text(option_words).strip()
                label_x0 = min((w["x0"] for w in option_words), default=box["x1"] + 4.0)
                size = max((w["size"] for w in option_words), default=10.0)
                entry = {"id": box["id"], "text": label_text}
                entries.append(entry)
                last_entry = entry
                last_label_x0 = label_x0
                last_size = size
                last_top = row["top"]
            current_items.extend(entries)
            row_index += 1
            continue
        if (
            current_items
            and last_entry is not None
            and row["top"] - last_top <= 17.0
            and row["top"] > last_top
            and (
                (row["top"] - last_top <= 6.0 and min(w["x0"] for w in row["words"]) >= last_label_x0 - 2.0)
                or (
                    abs(max(w["size"] for w in row["words"]) - last_size) <= 1.2
                    and min(w["x0"] for w in row["words"]) >= last_label_x0 - 2.0
                )
            )
        ):
            last_entry["text"] = M.join_lines(last_entry["text"], text)
            last_top = row["top"]
            row_index += 1
            continue
        flush_ticks()
        if text:
            if text.lower() == "or":
                blocks.append({"kind": "para", "text": text})
            elif _is_bold_word(row["words"][0]) and len(row["words"]) <= 8:
                blocks.append({"kind": "heading", "text": text, "hint": ""})
            else:
                blocks.append({"kind": "para", "text": text})
        row_index += 1
    flush_ticks()
    # Signature / Name / Date fields before the confirmation box.
    if sig_row_idx is not None:
        sig_row = rows[sig_row_idx]
        field_rows = rows[sig_row_idx:confirmation_row_idx]
        blocks.extend(
            _fields_from_rules(
                field_rows,
                [
                    seg
                    for seg in segments
                    if seg["top"] > sig_row["top"]
                    and seg["top"] < rows[confirmation_row_idx]["top"]
                ],
                page,
                number,
                f"{key_prefix}-f",
                max_gap=60.0,
            )
        )
    # Patient confirmation block.
    conf_rows = rows[confirmation_row_idx:]
    conf_heading_lines: list[str] = []
    hint_lines: list[str] = []
    para_lines: list[str] = []
    initials_rows: list[dict] = []
    date_row = None
    for row in conf_rows:
        text = M.row_text(row["words"]).strip()
        if not text:
            continue
        lower = text.lower()
        if lower.startswith("patient confirmation") or lower == "of consent":
            conf_heading_lines.append(text)
        elif lower.startswith(("(to be signed", "the start of radiotherapy")):
            hint_lines.append(text)
        elif lower.startswith("patient") or lower == "initials":
            initials_rows.append(row)
        elif lower.startswith("date:"):
            date_row = row
        else:
            para_lines.append(text)
    if conf_heading_lines:
        blocks.append(
            {
                "kind": "heading",
                "text": _join_lines(conf_heading_lines),
                "hint": _join_lines(hint_lines),
            }
        )
    if para_lines:
        blocks.append({"kind": "para", "text": _join_lines(para_lines)})
    if initials_rows:
        initials_top = min(r["top"] for r in initials_rows)
        initials_right = max(w["x1"] for r in initials_rows for w in r["words"])
        white_rect = None
        for rect in page.rects:
            fill = rect.get("non_stroking_color")
            is_white = bool(fill) and all(component > 0.95 for component in fill)
            if (
                abs(rect["top"] - (initials_top - 6.0)) < 15.0
                and rect["x0"] >= initials_right - 2.0
                and rect["x1"] - rect["x0"] > 25
                and (is_white or white_rect is None)
            ):
                white_rect = rect
        pos = None
        if white_rect is not None:
            pos = {
                "page": number,
                "x": round(white_rect["x0"], 2),
                "y": round(page.height - white_rect["bottom"], 2),
                "w": round(white_rect["x1"] - white_rect["x0"], 2),
            }
        blocks.append(_field_block(f"{key_prefix}-initials", "Patient initials", pos))
    if date_row is not None:
        date_segments = [
            seg
            for seg in segments
            if seg["top"] > date_row["top"] and seg["x0"] > boundary_floor(page)
        ]
        if date_segments:
            seg = min(date_segments, key=lambda s: s["top"])
            blocks.append(
                _field_block(
                    f"{key_prefix}-date",
                    M.row_text(date_row["words"]).strip(),
                    _pos(seg, page, number),
                )
            )
        else:
            blocks.append(
                _field_block(
                    f"{key_prefix}-date",
                    M.row_text(date_row["words"]).strip(),
                )
            )
    return blocks


def boundary_floor(page) -> float:
    return page.width * 0.55


def _signature_box_field(
    number: int, page, row: dict, key: str
) -> dict | None:
    sig_seg = None
    for rect in page.rects:
        width = rect["x1"] - rect["x0"]
        height = rect["bottom"] - rect["top"]
        if (
            width > 120
            and height > 15
            and abs(rect["top"] - row["top"] + 5.0) < 25.0
            and rect["x0"] < 100
        ):
            sig_seg = rect
            break
    if sig_seg is None:
        return None
    red_left = None
    for rect in page.rects:
        if (
            rect["x0"] >= sig_seg["x0"] - 2
            and rect["x1"] < sig_seg["x0"] + 100
            and abs(rect["top"] - sig_seg["top"]) < 4
        ):
            red_left = rect
    x0 = red_left["x1"] + 1.0 if red_left else sig_seg["x0"] + 60.0
    pos = {
        "page": number,
        "x": round(x0, 2),
        "y": round(page.height - sig_seg["bottom"], 2),
        "w": round(sig_seg["x1"] - x0 - 2.0, 2),
    }
    return _field_block(key, "Signature:", pos)


def _brachy_fullwidth_blocks(
    number: int,
    page,
    words: list[dict],
    boxes: list[dict],
    segments: list[dict],
    footer_top: float,
    key_prefix: str,
) -> list[dict]:
    rows = M.rows_of(words) if words else []
    boxes = sorted(boxes, key=lambda b: b["top"])
    blocks: list[dict] = []
    index = 0
    used_box_ids: set[str] = set()
    while index < len(rows):
        row = rows[index]
        text = M.row_text(row["words"]).strip()
        if text.lower().startswith("signature:"):
            field = _signature_box_field(number, page, row, f"{key_prefix}-sig-{index}")
            if field is not None:
                blocks.append(field)
                index += 1
                continue
        near_boxes = [
            b
            for b in boxes
            if b["id"] not in used_box_ids and abs(b["top"] - row["top"]) <= 6.0
        ]
        if near_boxes:
            near_sorted = sorted(near_boxes, key=lambda b: b["x0"])
            first_box = near_sorted[0]
            leading = [w for w in row["words"] if w["x1"] < first_box["x0"] - 1.0]
            if leading:
                blocks.append({"kind": "heading", "text": M.row_text(leading).strip(), "hint": ""})
            items = []
            for box in near_sorted:
                used_box_ids.add(box["id"])
                option_words = [
                    w
                    for w in sorted(row["words"], key=lambda w: w["x0"])
                    if w["x0"] >= box["x1"] - 1.0
                ]
                option_text = M.row_text(option_words).strip()
                label_x0 = min((w["x0"] for w in option_words), default=box["x1"] + 4.0)
                label_size = max((w["size"] for w in option_words), default=10.0)
                last_top = row["top"]
                look = index + 1
                while look < len(rows):
                    nxt = rows[look]
                    nxt_text = M.row_text(nxt["words"]).strip()
                    if (
                        any(
                            b["id"] not in used_box_ids
                            and abs(b["top"] - nxt["top"]) <= 6.0
                            for b in boxes
                        )
                        or not nxt_text
                        or nxt_text.lower().startswith("signature:")
                        or all(_is_bold_word(w) for w in nxt["words"])
                        or nxt["top"] - last_top > 15.0
                        or abs(max(w["size"] for w in nxt["words"]) - label_size) > 1.2
                        or min(w["x0"] for w in nxt["words"]) < label_x0 - 18.0
                    ):
                        break
                    option_text = M.join_lines(option_text, nxt_text)
                    last_top = nxt["top"]
                    look += 1
                items.append({"id": box["id"], "text": option_text})
                index = look - 1
            blocks.append({"kind": "ticks", "items": items})
            index += 1
            continue
        if text.lower().startswith(("patient name:", "date:")):
            seg_below = [
                seg
                for seg in segments
                if row["top"] < seg["top"] < min(row["top"] + 55.0, footer_top)
            ]
            blocks.extend(
                _fields_from_rules(
                    [row],
                    seg_below,
                    page,
                    number,
                    f"{key_prefix}-f-{index}",
                    max_gap=55.0,
                )
            )
            index += 1
            continue
        if row["words"] and all(_is_bold_word(w) for w in row["words"]):
            heading_lines = [text]
            look = index + 1
            while look < len(rows):
                nxt = rows[look]
                nxt_text = M.row_text(nxt["words"]).strip()
                if (
                    any(abs(b["top"] - nxt["top"]) <= 6.0 for b in boxes)
                    or not nxt_text
                    or not all(_is_bold_word(w) for w in nxt["words"])
                    or nxt["top"] - rows[look - 1]["top"] > 18.0
                ):
                    break
                heading_lines.append(nxt_text)
                look += 1
            blocks.append({"kind": "heading", "text": _join_lines(heading_lines), "hint": ""})
            index = look
            continue
        if text:
            para_lines = [text]
            base_size = max(w["size"] for w in row["words"])
            look = index + 1
            while look < len(rows):
                nxt = rows[look]
                nxt_text = M.row_text(nxt["words"]).strip()
                if (
                    not nxt_text
                    or any(abs(b["top"] - nxt["top"]) <= 6.0 for b in boxes)
                    or nxt_text.lower().startswith("signature:")
                    or all(_is_bold_word(w) for w in nxt["words"])
                    or nxt["top"] - rows[look - 1]["top"] > 17.0
                    or abs(max(w["size"] for w in nxt["words"]) - base_size) > 1.0
                ):
                    break
                para_lines.append(nxt_text)
                look += 1
            para_text = _join_lines(para_lines)
            blocks.append({"kind": "para", "text": para_text})
            if "do not wish to be carried out" in para_text.lower() or (
                "general/spinal anaesthesia" in para_text.lower()
            ):
                last_row = rows[look - 1]
                next_top = (
                    rows[look]["top"] - 2.0 if look < len(rows) else footer_top
                )
                rules_below = [
                    seg
                    for seg in segments
                    if last_row["bottom"] + 1.0 < seg["top"] < next_top
                    and seg["x1"] - seg["x0"] > 150.0
                ]
                if rules_below:
                    rule = min(rules_below, key=lambda seg: seg["top"])
                    field = _field_block(
                        f"{key_prefix}-note-{index}",
                        "Additional procedures you do not wish to be carried out",
                        _pos(rule, page, number),
                    )
                    field["hide_label"] = True
                    blocks.append(field)
            index = look
            continue
        index += 1
    return blocks


def _build_brachy_statement_lower(
    number: int,
    page,
    text_words: list[dict],
    boxes: list[dict],
    statement_top: float,
    footer_top: float,
    segments: list[dict],
    boundary: float,
) -> list[dict]:
    lower_words = [
        w for w in text_words if statement_top - 2.0 <= w["top"] < footer_top
    ]
    lower_boxes = [
        b for b in boxes if statement_top - 2.0 <= b["top"] < footer_top
    ]
    mid_boxes = [
        b
        for b in lower_boxes
        if page.width * 0.32 <= (b["x0"] + b["x1"]) / 2.0 < boundary - 2.0
    ]
    boundary1 = min(b["x0"] for b in mid_boxes) - 6.0
    left_main_rows = M.rows_of(
        [w for w in lower_words if (w["x0"] + w["x1"]) / 2.0 < boundary]
    )
    sig1_top = footer_top
    for row in left_main_rows:
        if M.row_text(row["words"]).strip().lower().startswith("signature:"):
            sig1_top = row["top"]
            break
    blocks: list[dict] = []
    region_a_words = [
        w for w in lower_words if w["top"] < sig1_top - 2.0
    ]
    region_a_boxes = [b for b in lower_boxes if b["top"] < sig1_top - 2.0]
    left_words_a = [
        w for w in region_a_words if (w["x0"] + w["x1"]) / 2.0 < boundary1
    ]
    mid_words_a = [
        w
        for w in region_a_words
        if boundary1 <= (w["x0"] + w["x1"]) / 2.0 < boundary
    ]
    left_boxes_a = [
        b
        for b in region_a_boxes
        if (b["x0"] + b["x1"]) / 2.0 < boundary1
    ]
    mid_boxes_a = [
        b
        for b in region_a_boxes
        if boundary1 <= (b["x0"] + b["x1"]) / 2.0 < boundary
    ]
    blocks.extend(
        _column_statement_blocks(
            number,
            page,
            left_words_a,
            left_boxes_a,
            statement_top,
            sig1_top - 1.0,
            segments,
            f"rt-p{number}-bl",
        )
    )
    blocks.extend(
        _column_statement_blocks(
            number,
            page,
            mid_words_a,
            mid_boxes_a,
            statement_top,
            sig1_top - 1.0,
            segments,
            f"rt-p{number}-bm",
        )
    )
    region_b_words = [
        w
        for w in lower_words
        if w["top"] >= sig1_top - 2.0 and (w["x0"] + w["x1"]) / 2.0 < boundary
    ]
    region_b_boxes = [
        b
        for b in lower_boxes
        if b["top"] >= sig1_top - 2.0
        and (b["x0"] + b["x1"]) / 2.0 < boundary
    ]
    blocks.extend(
        _brachy_fullwidth_blocks(
            number,
            page,
            region_b_words,
            region_b_boxes,
            segments,
            footer_top,
            f"rt-p{number}-bf",
        )
    )
    return blocks


def build_rt_page(
    number: int,
    page,
    words: list[dict],
    boxes: list[dict],
    rows: list[dict],
    footer_top: float,
) -> list[dict] | None:
    page_text = " ".join(w["text"] for w in _text_words(words)).lower()
    if "details of radiotherapy" in page_text and "patient details" in page_text:
        return build_details_page(number, page, words, boxes, rows, footer_top)
    if "statement of health professional" in page_text and "statement of patient" in page_text:
        return build_statement_page(number, page, words, boxes, rows, footer_top)
    return None
