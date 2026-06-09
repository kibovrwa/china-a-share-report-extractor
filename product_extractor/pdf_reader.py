from __future__ import annotations

from pathlib import Path

from .config import load_company_mapping
from .models import CandidateTable, SourceReport
from .utils import clean_text, infer_company_name, infer_stock_code, table_to_text


KEYWORDS = [
    "分产品",
    "分品种",
    "品种情况",
    "营业收入",
    "营业成本",
    "毛利率",
    "销售量",
    "销量",
    "生产量",
    "产量",
    "产能",
    "设计产能",
]


def make_report(path: Path, year: str, report_type: str) -> SourceReport:
    stock_code = infer_stock_code(path)
    company_name = infer_company_name(path)
    by_code, by_alias = load_company_mapping()
    if stock_code in by_code:
        company_name = by_code[stock_code]
    elif company_name in by_alias:
        stock_code, company_name = by_alias[company_name]
    return SourceReport(
        source_file=str(path),
        stock_code=stock_code,
        company_name=company_name,
        report_year=year,
        report_type=report_type,
    )


def extract_tables_from_page(page) -> list[list[list[str]]]:
    tables: list[list[list[str]]] = []
    try:
        found = page.find_tables()
    except Exception:
        found = None

    for table in getattr(found, "tables", []) or []:
        rows = table.extract()
        cleaned = [[clean_text(cell) for cell in row] for row in rows if row]
        cleaned = [row for row in cleaned if any(row)]
        if cleaned:
            tables.append(cleaned)
    return tables


def classify_table(text: str) -> str:
    if "营业收入" in text and "营业成本" in text:
        return "revenue_cost_candidate"
    if any(word in text for word in ["销售量", "销量", "生产量", "产量", "产能", "设计产能"]):
        return "volume_capacity_candidate"
    return "unknown_candidate"


def is_number_line(value: str) -> bool:
    value = clean_text(value).replace(",", "").replace("%", "")
    if value.startswith("-"):
        value = value[1:]
    return bool(value) and value.replace(".", "", 1).isdigit()


def extract_text_fallback_tables(page_text: str) -> list[tuple[str, str]]:
    lines = [clean_text(line) for line in page_text.splitlines()]
    lines = [line for line in lines if line]
    tables: list[tuple[str, str]] = []

    try:
        header_idx = next(
            idx
            for idx in range(len(lines) - 6)
            if lines[idx] == "分产品"
            and lines[idx + 1] == "营业收入"
            and lines[idx + 2] == "营业成本"
        )
    except StopIteration:
        header_idx = -1
    if header_idx >= 0:
        rows = [
            "分产品|营业收入|营业成本|毛利率（%）|营业收入比上年增减（%）|营业成本比上年增减（%）|毛利率比上年增减（%）"
        ]
        idx = header_idx + 7
        while idx < len(lines):
            product = lines[idx]
            if product in {"其它", "其他", "内部抵消数", "内部抵销数", "合并数"} or product.startswith("主营业务分"):
                break
            if idx + 5 >= len(lines):
                break
            values = lines[idx + 1 : idx + 6]
            if all(is_number_line(value) for value in values[:5]):
                yoy = lines[idx + 6] if idx + 6 < len(lines) and "百分点" in lines[idx + 6] else ""
                rows.append("|".join([product] + values + [yoy]))
                idx += 7 if yoy else 6
            else:
                idx += 1
        if len(rows) > 1:
            unit_line = "单位：万元" if "单位：万元" in page_text else ""
            tables.append(("revenue_cost_candidate", "\n".join([unit_line] + rows if unit_line else rows)))

    try:
        volume_idx = next(
            idx
            for idx in range(len(lines) - 5)
            if lines[idx] == "主要产品"
            and lines[idx + 1] == "单位"
            and lines[idx + 2] == "生产量"
            and lines[idx + 3] == "销售量"
            and lines[idx + 4] == "库存量"
        )
    except StopIteration:
        volume_idx = -1
    if volume_idx >= 0:
        rows = ["主要产品|单位|生产量|销售量|库存量|生产量比上年增减（%）|销售量比上年增减（%）|库存量比上年增减（%）"]
        idx = volume_idx + 7
        while idx + 4 < len(lines):
            product = lines[idx]
            if product.startswith("单位：") or product.startswith("产销量情况说明") or product.startswith("4."):
                break
            unit = lines[idx + 1]
            values = lines[idx + 2 : idx + 5]
            if looks_like_text_unit(unit) and all(is_number_line(value) for value in values):
                yoy = lines[idx + 5 : idx + 8]
                rows.append("|".join([product, unit] + values + yoy))
                idx += 8
            else:
                idx += 1
        if len(rows) > 1:
            tables.append(("volume_capacity_candidate", "\n".join(rows)))

    return tables


def looks_like_text_unit(value: str) -> bool:
    return 0 < len(value) <= 12 and any(unit in value for unit in ["吨", "头", "只", "台", "片", "平方米", "千克"])


def extract_candidate_tables(pdf_path: Path, year: str, report_type: str) -> list[CandidateTable]:
    try:
        import fitz  # type: ignore
    except ModuleNotFoundError as exc:
        raise SystemExit("Missing PDF dependency. Run: python3 -m pip install -r requirements.txt") from exc

    report = make_report(pdf_path, year, report_type)
    candidates: list[CandidateTable] = []
    with fitz.open(pdf_path) as doc:
        for page_index, page in enumerate(doc, start=1):
            page_text = page.get_text("text") or ""
            if not any(word in page_text for word in KEYWORDS):
                continue
            tables = extract_tables_from_page(page)
            for table_no, rows in enumerate(tables, start=1):
                table_text = table_to_text(rows)
                if not any(word in table_text for word in KEYWORDS):
                    continue
                candidates.append(
                    CandidateTable(
                        report=report,
                        page=page_index,
                        table_no=table_no,
                        table_text=table_text,
                        page_context=page_text[:2000],
                        table_kind_hint=classify_table(table_text),
                    )
                )
            for fallback_no, (kind, table_text) in enumerate(extract_text_fallback_tables(page_text), start=1):
                candidates.append(
                    CandidateTable(
                        report=report,
                        page=page_index,
                        table_no=len(tables) + fallback_no,
                        table_text=table_text,
                        page_context=page_text[:2000],
                        table_kind_hint=kind,
                    )
                )
    return candidates
