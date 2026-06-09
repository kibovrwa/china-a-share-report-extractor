from __future__ import annotations

from .models import CandidateTable, MetricRecord
from .utils import clean_text, looks_like_number


SECTION_LABELS = {"分行业", "分产品", "分品种", "分地区", "销售模式", "分销售模式"}
EXCLUDED_PRODUCT_LABELS = {
    "合计",
    "总计",
    "小计",
    "其它",
    "其他",
    "内部抵消数",
    "内部抵销数",
    "抵消",
    "抵销",
}
VOLUME_MAP = {
    "销售量": "sales_volume",
    "销量": "sales_volume",
    "生产量": "production_volume",
    "产量": "production_volume",
    "库存量": "inventory",
    "产能": "capacity",
    "设计产能": "capacity",
}


def split_table(table_text: str) -> list[list[str]]:
    rows: list[list[str]] = []
    for line in table_text.splitlines():
        row = [clean_text(cell) for cell in line.split("|")]
        if any(row):
            rows.append(row)
    return rows


def compact_row(row: list[str]) -> list[str]:
    return [cell for cell in row if cell]


def row_contains(row: list[str], words: list[str]) -> bool:
    joined = "".join(row)
    return any(word in joined for word in words)


def find_col(headers: list[str], words: list[str]) -> int | None:
    for word in words:
        for idx, header in enumerate(headers):
            if word in header:
                return idx
    return None


def is_excluded_product(label: str) -> bool:
    label = clean_text(label)
    return label in EXCLUDED_PRODUCT_LABELS or label.endswith("合计")


def looks_like_unit(value: str) -> bool:
    value = clean_text(value)
    if not value or len(value) > 12:
        return False
    return any(unit in value for unit in ["吨", "头", "只", "台", "片", "平方米", "瓦", "Wh", "度", "千克"])


def section_from_row(row: list[str]) -> str | None:
    label = "".join(row[:2])
    if not label:
        return None
    if "分产品" in label or "产品情况" in label or "分品种" in label or "品种情况" in label:
        return "product"
    if "分行业" in label or "行业情况" in label:
        return "industry"
    if "分地区" in label or "地区情况" in label:
        return "region"
    if "销售模式" in label:
        return "sales_mode"
    return None


def make_record(
    candidate: CandidateTable,
    product: str,
    metric_name: str,
    value: str,
    unit: str,
    evidence: str,
    confidence: float,
    reason: str,
    product_standard_name: str | None = None,
) -> MetricRecord:
    return MetricRecord(
        source_file=candidate.report.source_file,
        stock_code=candidate.report.stock_code,
        company_name=candidate.report.company_name,
        report_year=candidate.report.report_year,
        report_type=candidate.report.report_type,
        product_raw_name=product,
        product_standard_name=product_standard_name or product,
        metric_name=metric_name,
        metric_value=value,
        metric_unit=unit,
        source_page=str(candidate.page),
        source_table_title=candidate.table_kind_hint,
        evidence_text=evidence,
        confidence=confidence,
        review_required=confidence < 0.8,
        review_reason="" if confidence >= 0.8 else reason,
    )


def map_revenue_cost(candidate: CandidateTable) -> list[MetricRecord]:
    rows = split_table(candidate.table_text)
    header_idx = next(
        (idx for idx, row in enumerate(rows) if row_contains(row, ["营业收入"]) and row_contains(row, ["营业成本"])),
        None,
    )
    if header_idx is None:
        return []
    headers = rows[header_idx]
    revenue_idx = find_col(headers, ["营业收入"])
    cost_idx = find_col(headers, ["营业成本"])
    gross_idx = find_col(headers, ["毛利率"])
    revenue_yoy_idx = find_col(headers, ["营业收入比上年同期增减", "营业收入同比"])
    cost_yoy_idx = find_col(headers, ["营业成本比上年同期增减", "营业成本同比"])
    if revenue_idx is None or cost_idx is None or revenue_idx == cost_idx:
        return []
    money_unit = "万元" if "单位：万元" in candidate.table_text or "单位：万元" in candidate.page_context else "元"

    records: list[MetricRecord] = []
    in_product = section_from_row(headers) == "product"
    for row in rows[header_idx + 1 :]:
        section = section_from_row(row)
        if section is not None:
            in_product = section == "product"
            continue
        if not in_product:
            continue
        max_idx = max(idx for idx in [revenue_idx, cost_idx, gross_idx, revenue_yoy_idx, cost_yoy_idx] if idx is not None)
        if len(row) <= max_idx:
            continue
        product = row[0]
        if not product or is_excluded_product(product) or not looks_like_number(row[revenue_idx]):
            continue
        evidence = " | ".join(row)
        records.append(make_record(candidate, product, "revenue", row[revenue_idx], money_unit, evidence, 0.9, "rule_product_revenue_cost"))
        records.append(make_record(candidate, product, "cost", row[cost_idx], money_unit, evidence, 0.9, "rule_product_revenue_cost"))
        if gross_idx is not None and gross_idx < len(row) and row[gross_idx]:
            records.append(make_record(candidate, product, "gross_margin", row[gross_idx], "%", evidence, 0.88, "rule_product_revenue_cost"))
        if revenue_yoy_idx is not None and revenue_yoy_idx < len(row) and row[revenue_yoy_idx]:
            records.append(make_record(candidate, product, "revenue_yoy", row[revenue_yoy_idx], "%", evidence, 0.86, "rule_product_revenue_cost"))
        if cost_yoy_idx is not None and cost_yoy_idx < len(row) and row[cost_yoy_idx]:
            records.append(make_record(candidate, product, "cost_yoy", row[cost_yoy_idx], "%", evidence, 0.86, "rule_product_revenue_cost"))
    return records


def map_volume_capacity(candidate: CandidateTable) -> list[MetricRecord]:
    rows = [compact_row(row) for row in split_table(candidate.table_text)]
    rows = [row for row in rows if row]
    header_idx = next(
        (idx for idx, row in enumerate(rows) if row_contains(row, ["项目"]) and row_contains(row, ["单位"])),
        None,
    )
    if header_idx is None:
        return []
    headers = rows[header_idx]
    product_idx = find_col(headers, ["行业分类", "产品", "类别"])
    if product_idx is None:
        product_idx = 0
    item_idx = find_col(headers, ["项目"])
    unit_idx = find_col(headers, ["单位"])
    value_idx = find_col(headers, [candidate.report.report_year, "本期", "本报告期"])
    if item_idx is None or unit_idx is None or value_idx is None:
        return []

    current_product = ""
    records: list[MetricRecord] = []
    for row in rows[header_idx + 1 :]:
        if not row:
            continue
        if row[0] in VOLUME_MAP and current_product:
            item = row[0]
            unit = row[1] if len(row) > 1 else ""
            value = row[2] if len(row) > 2 else ""
        else:
            if len(row) <= max(product_idx, item_idx, unit_idx, value_idx):
                continue
            if row[product_idx]:
                current_product = row[product_idx]
            item = row[item_idx]
            unit = row[unit_idx]
            value = row[value_idx]
        metric_name = VOLUME_MAP.get(item, "")
        if not current_product or not metric_name or not looks_like_number(value):
            continue
        evidence = " | ".join(row)
        records.append(
            make_record(
                candidate,
                current_product,
                metric_name,
                value,
                unit,
                evidence,
                0.86,
                "rule_product_volume_capacity",
            )
        )
    return records


def map_horizontal_volume_capacity(candidate: CandidateTable) -> list[MetricRecord]:
    rows = [compact_row(row) for row in split_table(candidate.table_text)]
    rows = [row for row in rows if row]
    header_idx = next(
        (
            idx
            for idx, row in enumerate(rows)
            if row_contains(row, ["主要产品", "产品名称", "主要厂区", "主要产品或服务"])
            and row_contains(row, ["单位"])
            and row_contains(row, ["生产量", "销售量", "库存量"])
        ),
        None,
    )
    if header_idx is None:
        return []

    headers = rows[header_idx]
    product_idx = find_col(headers, ["主要产品", "产品名称", "主要产品或服务"]) or 0
    unit_idx = find_col(headers, ["单位"])
    metric_indexes = {
        "production_volume": find_col(headers, ["生产量", "产量"]),
        "sales_volume": find_col(headers, ["销售量", "销量"]),
        "inventory": find_col(headers, ["库存量"]),
    }
    if unit_idx is None or all(idx is None for idx in metric_indexes.values()):
        return []

    records: list[MetricRecord] = []
    for row in rows[header_idx + 1 :]:
        if len(row) <= max(product_idx, unit_idx):
            continue
        product = row[product_idx]
        unit = row[unit_idx]
        if not product or is_excluded_product(product) or "情况说明" in product or not looks_like_unit(unit):
            continue
        evidence = " | ".join(row)
        for metric_name, idx in metric_indexes.items():
            if idx is None or idx >= len(row):
                continue
            value = row[idx]
            if not looks_like_number(value):
                continue
            records.append(
                make_record(
                    candidate,
                    product,
                    metric_name,
                    value,
                    unit,
                    evidence,
                    0.86,
                    "rule_horizontal_product_volume_capacity",
                )
            )
    return records


def map_horizontal_capacity(candidate: CandidateTable) -> list[MetricRecord]:
    rows = [compact_row(row) for row in split_table(candidate.table_text)]
    rows = [row for row in rows if row]
    header_idx = next(
        (
            idx
            for idx, row in enumerate(rows)
            if row_contains(row, ["设计产能"])
            and row_contains(row, ["主要厂区", "主要产品", "项目"])
        ),
        None,
    )
    if header_idx is None:
        return []

    headers = rows[header_idx]
    product_idx = find_col(headers, ["主要厂区", "主要产品", "项目"]) or 0
    capacity_idx = find_col(headers, ["设计产能"])
    if capacity_idx is None:
        return []

    records: list[MetricRecord] = []
    for row in rows[header_idx + 1 :]:
        if len(row) <= max(product_idx, capacity_idx):
            continue
        product = row[product_idx]
        value = row[capacity_idx]
        if not product or is_excluded_product(product) or not value:
            continue
        records.append(
            make_record(
                candidate,
                product,
                "capacity",
                value,
                "",
                " | ".join(row),
                0.82,
                "rule_horizontal_capacity",
            )
        )
    return records


def map_by_rules(candidate: CandidateTable) -> list[MetricRecord]:
    return (
        map_revenue_cost(candidate)
        + map_volume_capacity(candidate)
        + map_horizontal_volume_capacity(candidate)
        + map_horizontal_capacity(candidate)
    )


def apply_taxonomy(records: list[MetricRecord], taxonomy: dict[str, str]) -> list[MetricRecord]:
    if not taxonomy:
        return records
    for record in records:
        for pattern, standard in taxonomy.items():
            if pattern and pattern in record.product_raw_name:
                record.product_standard_name = standard
                break
    return records
