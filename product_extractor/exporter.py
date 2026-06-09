from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path

from .models import MetricRecord


WIDE_METRICS = [
    "revenue",
    "cost",
    "gross_margin",
    "revenue_yoy",
    "cost_yoy",
    "sales_volume",
    "production_volume",
    "inventory",
    "capacity",
]

ANALYSIS_COLUMNS = [
    "stock_code",
    "company_name",
    "report_year",
    "report_type",
    "product_standard_name",
    "product_raw_name",
    "source_table_title",
    "revenue",
    "revenue_unit",
    "cost",
    "cost_unit",
    "gross_margin",
    "revenue_yoy",
    "cost_yoy",
    "sales_volume",
    "sales_volume_unit",
    "production_volume",
    "production_volume_unit",
    "inventory",
    "inventory_unit",
    "capacity",
    "capacity_unit",
    "source_pages",
    "confidence_min",
    "review_required",
    "review_reason",
    "source_file",
]

SOURCE_TABLE_LABELS = {
    "revenue_cost_candidate": "分产品收入成本表",
    "volume_capacity_candidate": "产销量/产能表",
    "unknown_candidate": "其他候选表",
}

REPORT_TYPE_LABELS = {
    "annual": "年报",
    "q1": "一季报",
    "half": "半年报",
    "q3": "三季报",
}

METRIC_LABELS = {
    "revenue": "营业收入",
    "cost": "营业成本",
    "gross_margin": "毛利率",
    "revenue_yoy": "营业收入同比增减",
    "cost_yoy": "营业成本同比增减",
    "sales_volume": "销售量",
    "production_volume": "生产量",
    "inventory": "库存量",
    "capacity": "产能",
}

CHINESE_WIDE_COLUMNS = [
    "股票代码",
    "公司名称",
    "报告年度",
    "报告类型",
    "来源表类型",
    "产品/项目原文名称",
    "产品标准名称",
    "营业收入",
    "营业收入单位",
    "营业成本",
    "营业成本单位",
    "毛利率",
    "营业收入同比增减",
    "营业成本同比增减",
    "销售量",
    "销售量单位",
    "生产量",
    "生产量单位",
    "库存量",
    "库存量单位",
    "产能",
    "产能单位",
    "PDF页码",
    "置信度",
    "是否需要复核",
    "复核原因",
    "PDF文件",
]

CHINESE_LONG_COLUMNS = [
    "股票代码",
    "公司名称",
    "报告年度",
    "报告类型",
    "来源表类型",
    "产品/项目原文名称",
    "产品标准名称",
    "指标名称",
    "指标值",
    "指标单位",
    "PDF页码",
    "证据原文",
    "置信度",
    "是否需要复核",
    "复核原因",
    "PDF文件",
]


def write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    fieldnames: list[str] = []
    for row in rows:
        for key in row:
            if key not in fieldnames:
                fieldnames.append(key)
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def to_wide_rows(records: list[MetricRecord]) -> list[dict[str, str]]:
    grouped: dict[tuple[str, ...], dict[str, str]] = {}
    evidence: dict[tuple[str, ...], list[str]] = defaultdict(list)
    pages: dict[tuple[str, ...], set[str]] = defaultdict(set)

    for record in records:
        key = (
            record.source_file,
            record.stock_code,
            record.company_name,
            record.report_year,
            record.report_type,
            record.source_table_title,
            record.product_raw_name,
            record.product_standard_name,
        )
        row = grouped.setdefault(
            key,
            {
                "source_file": record.source_file,
                "stock_code": record.stock_code,
                "company_name": record.company_name,
                "report_year": record.report_year,
                "report_type": record.report_type,
                "source_table_title": record.source_table_title,
                "product_raw_name": record.product_raw_name,
                "product_standard_name": record.product_standard_name,
                "review_required": "false",
                "review_reason": "",
                "confidence_min": "1.00",
            },
        )
        row[record.metric_name] = record.metric_value
        row[f"{record.metric_name}_unit"] = record.metric_unit
        if record.source_page:
            pages[key].add(record.source_page)
        if record.evidence_text:
            evidence[key].append(record.evidence_text)
        if record.review_required:
            row["review_required"] = "true"
            reasons = set(filter(None, row["review_reason"].split(";")))
            if record.review_reason:
                reasons.add(record.review_reason)
            row["review_reason"] = ";".join(sorted(reasons))
        try:
            row["confidence_min"] = f"{min(float(row['confidence_min']), record.confidence):.2f}"
        except Exception:
            row["confidence_min"] = f"{record.confidence:.2f}"

    rows = []
    for key, row in grouped.items():
        row["source_pages"] = ";".join(sorted(pages[key], key=lambda x: int(x) if x.isdigit() else 0))
        row["evidence_text"] = " | ".join(evidence[key][:6])
        for metric in WIDE_METRICS:
            row.setdefault(metric, "")
            row.setdefault(f"{metric}_unit", "")
        rows.append(row)
    return rows


def source_label(value: str) -> str:
    return SOURCE_TABLE_LABELS.get(value, value)


def report_type_label(value: str) -> str:
    return REPORT_TYPE_LABELS.get(value, value)


def bool_label(value: str) -> str:
    return "是" if str(value).lower() == "true" else "否"


def to_chinese_wide_rows(wide_rows: list[dict[str, str]]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for row in wide_rows:
        rows.append(
            {
                "股票代码": row.get("stock_code", ""),
                "公司名称": row.get("company_name", ""),
                "报告年度": row.get("report_year", ""),
                "报告类型": report_type_label(row.get("report_type", "")),
                "来源表类型": source_label(row.get("source_table_title", "")),
                "产品/项目原文名称": row.get("product_raw_name", ""),
                "产品标准名称": row.get("product_standard_name", ""),
                "营业收入": row.get("revenue", ""),
                "营业收入单位": row.get("revenue_unit", ""),
                "营业成本": row.get("cost", ""),
                "营业成本单位": row.get("cost_unit", ""),
                "毛利率": row.get("gross_margin", ""),
                "营业收入同比增减": row.get("revenue_yoy", ""),
                "营业成本同比增减": row.get("cost_yoy", ""),
                "销售量": row.get("sales_volume", ""),
                "销售量单位": row.get("sales_volume_unit", ""),
                "生产量": row.get("production_volume", ""),
                "生产量单位": row.get("production_volume_unit", ""),
                "库存量": row.get("inventory", ""),
                "库存量单位": row.get("inventory_unit", ""),
                "产能": row.get("capacity", ""),
                "产能单位": row.get("capacity_unit", ""),
                "PDF页码": row.get("source_pages", ""),
                "置信度": row.get("confidence_min", ""),
                "是否需要复核": bool_label(row.get("review_required", "")),
                "复核原因": row.get("review_reason", ""),
                "PDF文件": row.get("source_file", ""),
            }
        )
    return rows


def to_chinese_metric_rows(records: list[MetricRecord]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for record in records:
        rows.append(
            {
                "股票代码": record.stock_code,
                "公司名称": record.company_name,
                "报告年度": record.report_year,
                "报告类型": report_type_label(record.report_type),
                "来源表类型": source_label(record.source_table_title),
                "产品/项目原文名称": record.product_raw_name,
                "产品标准名称": record.product_standard_name,
                "指标名称": METRIC_LABELS.get(record.metric_name, record.metric_name),
                "指标值": record.metric_value,
                "指标单位": record.metric_unit,
                "PDF页码": record.source_page,
                "证据原文": record.evidence_text,
                "置信度": f"{record.confidence:.2f}",
                "是否需要复核": "是" if record.review_required else "否",
                "复核原因": record.review_reason,
                "PDF文件": record.source_file,
            }
        )
    return rows


def write_evidence_files(out_dir: Path, wide_rows: list[dict[str, str]]) -> None:
    evidence_dir = out_dir / "evidence"
    evidence_dir.mkdir(parents=True, exist_ok=True)
    for idx, row in enumerate(wide_rows, start=1):
        stock_code = row.get("stock_code") or "unknown"
        product = row.get("product_standard_name") or row.get("product_raw_name") or "product"
        safe_product = "".join(ch if ch.isalnum() else "_" for ch in product)[:40]
        path = evidence_dir / f"{idx:05d}_{stock_code}_{safe_product}.txt"
        lines = [
            f"source_file: {row.get('source_file', '')}",
            f"stock_code: {row.get('stock_code', '')}",
            f"company_name: {row.get('company_name', '')}",
            f"report_year: {row.get('report_year', '')}",
            f"report_type: {row.get('report_type', '')}",
            f"product_raw_name: {row.get('product_raw_name', '')}",
            f"product_standard_name: {row.get('product_standard_name', '')}",
            f"source_pages: {row.get('source_pages', '')}",
            "",
            "metrics:",
        ]
        for metric in WIDE_METRICS:
            value = row.get(metric, "")
            if value:
                lines.append(f"- {metric}: {value} {row.get(metric + '_unit', '')}".rstrip())
        lines.extend(["", "evidence:", row.get("evidence_text", "")])
        path.write_text("\n".join(lines), encoding="utf-8")


def write_summary(out_dir: Path, records: list[MetricRecord], wide_rows: list[dict[str, str]], review_rows: list[dict[str, str]]) -> None:
    summary = {
        "metric_records": len(records),
        "wide_rows": len(wide_rows),
        "review_rows": len(review_rows) + len([record for record in records if record.review_required]),
        "metrics": WIDE_METRICS,
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")


def to_chinese_candidate_rows(candidate_rows: list[dict[str, str]]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    status_labels = {
        "extracted": "已抽取",
        "needs_review": "需复核",
        "ignored": "已忽略",
        "llm_error": "模型失败",
    }
    for row in candidate_rows:
        rows.append(
            {
                "股票代码": row.get("stock_code", ""),
                "公司名称": row.get("company_name", ""),
                "报告年度": row.get("report_year", ""),
                "报告类型": report_type_label(row.get("report_type", "")),
                "PDF页码": row.get("page", ""),
                "表格序号": row.get("table_no", ""),
                "候选表类型": source_label(row.get("table_kind_hint", "")),
                "是否目标候选": bool_label(row.get("target_for_llm", "")),
                "规则抽取指标数": row.get("rule_record_count", ""),
                "是否调用大模型": bool_label(row.get("llm_called", "")),
                "大模型抽取指标数": row.get("llm_record_count", ""),
                "最终指标数": row.get("final_record_count", ""),
                "处理状态": status_labels.get(row.get("status", ""), row.get("status", "")),
                "原因": row.get("reason", ""),
                "证据预览": row.get("evidence_preview", ""),
                "PDF文件": row.get("source_file", ""),
            }
        )
    return rows


def write_manual_correction_template(out_dir: Path, wide_rows: list[dict[str, str]]) -> None:
    rows: list[dict[str, str]] = []
    seen: set[tuple[str, str, str, str]] = set()
    for row in wide_rows:
        key = (
            row.get("stock_code", ""),
            row.get("company_name", ""),
            row.get("source_table_title", ""),
            row.get("product_raw_name", ""),
        )
        if key in seen:
            continue
        seen.add(key)
        rows.append(
            {
                "enabled": "false",
                "stock_code": row.get("stock_code", ""),
                "company_name": row.get("company_name", ""),
                "source_table_title": row.get("source_table_title", ""),
                "product_raw_name": row.get("product_raw_name", ""),
                "current_product_standard_name": row.get("product_standard_name", ""),
                "corrected_product_standard_name": "",
                "notes": "",
            }
        )
    write_csv(out_dir / "manual_correction_template.csv", rows)


def export_outputs(
    out_dir: Path,
    records: list[MetricRecord],
    review_rows: list[dict[str, str]],
    candidate_rows: list[dict[str, str]] | None = None,
) -> None:
    long_rows = [record.long_row() for record in records]
    wide_rows = to_wide_rows(records)
    analysis_rows = [{key: row.get(key, "") for key in ANALYSIS_COLUMNS} for row in wide_rows]
    chinese_wide_rows = to_chinese_wide_rows(wide_rows)
    chinese_metric_rows = to_chinese_metric_rows(records)
    candidate_rows = candidate_rows or []
    review_from_records = [record.long_row() for record in records if record.review_required]
    write_csv(out_dir / "metrics_long.csv", long_rows)
    write_csv(out_dir / "metrics_wide.csv", wide_rows)
    write_csv(out_dir / "analysis_summary.csv", analysis_rows)
    write_csv(out_dir / "analysis_summary_cn.csv", chinese_wide_rows)
    write_csv(out_dir / "metric_details_cn.csv", chinese_metric_rows)
    write_csv(out_dir / "candidate_report.csv", candidate_rows)
    write_csv(out_dir / "candidate_report_cn.csv", to_chinese_candidate_rows(candidate_rows))
    write_csv(out_dir / "review.csv", review_rows + review_from_records)
    write_manual_correction_template(out_dir, wide_rows)
    write_evidence_files(out_dir, wide_rows)
    write_summary(out_dir, records, wide_rows, review_rows)
