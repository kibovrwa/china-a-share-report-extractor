from __future__ import annotations

import re
from pathlib import Path


def clean_text(value) -> str:
    if value is None:
        return ""
    return re.sub(r"\s+", "", str(value).strip())


def clean_loose_text(value) -> str:
    if value is None:
        return ""
    return re.sub(r"[ \t]+", " ", str(value).strip())


def looks_like_number(value: str) -> bool:
    return bool(re.search(r"-?\d[\d,]*(?:\.\d+)?%?", clean_text(value)))


def infer_stock_code(path: Path) -> str:
    match = re.search(r"(?<!\d)([036]\d{5}|[48]\d{5}|9\d{5})(?:\.(?:SZ|SH|BJ))?", path.name, re.I)
    return match.group(1) if match else ""


def infer_company_name(path: Path) -> str:
    stem = path.stem
    parts = re.split(r"[-_]", stem)
    if len(parts) == 2 and re.match(r"^\d{6}$", parts[0]) and re.match(r"^\d{4}$", parts[1]):
        return ""
    for part in reversed(parts):
        if not part:
            continue
        if re.match(r"^\d{4}$", part):
            continue
        if re.match(r"^\d{6}", part):
            continue
        if "年报" in part or "年度报告" in part or "annual" in part.lower():
            continue
        return part
    return ""


def iter_pdf_paths(paths: list[str]) -> list[Path]:
    pdfs: list[Path] = []
    for item in paths:
        path = Path(item).expanduser()
        if path.is_dir():
            pdfs.extend(sorted(path.rglob("*.pdf")))
            pdfs.extend(sorted(path.rglob("*.PDF")))
        elif path.suffix.lower() == ".pdf":
            pdfs.append(path)
    return sorted(dict.fromkeys(pdfs))


def table_to_text(rows: list[list[str]]) -> str:
    return "\n".join(" | ".join(clean_loose_text(cell) for cell in row) for row in rows)


def parse_float_confidence(value, default: float = 0.0) -> float:
    try:
        number = float(value)
    except Exception:
        return default
    if number > 1:
        number = number / 100
    return max(0.0, min(1.0, number))
