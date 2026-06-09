from __future__ import annotations

from typing import Any

from .models import CandidateTable, METRIC_NAMES, MetricRecord
from .utils import parse_float_confidence


def records_from_llm(candidate: CandidateTable, payload: dict[str, Any]) -> tuple[list[MetricRecord], dict[str, str] | None]:
    if not payload.get("is_target_table"):
        return [], {
            "source_file": candidate.report.source_file,
            "stock_code": candidate.report.stock_code,
            "company_name": candidate.report.company_name,
            "report_year": candidate.report.report_year,
            "report_type": candidate.report.report_type,
            "page": str(candidate.page),
            "table_no": str(candidate.table_no),
            "reason": str(payload.get("reason", "llm_not_target_table")),
            "evidence": candidate.table_text[:1000],
        }

    table_confidence = parse_float_confidence(payload.get("confidence"), 0.0)
    records: list[MetricRecord] = []
    for row in payload.get("rows", []) or []:
        product_raw = str(row.get("product_raw_name", "")).strip()
        product_standard = str(row.get("product_standard_name", "")).strip() or product_raw
        if not product_raw:
            continue
        for metric in row.get("metrics", []) or []:
            metric_name = str(metric.get("metric_name", "")).strip()
            value = str(metric.get("value", "")).strip()
            if metric_name not in METRIC_NAMES or not value:
                continue
            evidence = str(metric.get("evidence", "")).strip()
            confidence = parse_float_confidence(metric.get("confidence"), table_confidence)
            review_required = confidence < 0.85
            review_reason = "" if not review_required else "low_confidence_or_llm_mapped"
            if value not in candidate.table_text and evidence and value not in evidence:
                review_required = True
                review_reason = "value_not_found_in_table_text"

            records.append(
                MetricRecord(
                    source_file=candidate.report.source_file,
                    stock_code=candidate.report.stock_code,
                    company_name=candidate.report.company_name,
                    report_year=candidate.report.report_year,
                    report_type=candidate.report.report_type,
                    product_raw_name=product_raw,
                    product_standard_name=product_standard,
                    metric_name=metric_name,
                    metric_value=value,
                    metric_unit=str(metric.get("unit", "")).strip(),
                    source_page=str(candidate.page),
                    source_table_title=str(payload.get("table_type", candidate.table_kind_hint)),
                    evidence_text=evidence or candidate.table_text[:500],
                    confidence=confidence,
                    review_required=review_required,
                    review_reason=review_reason,
                )
            )
    return records, None


def apply_taxonomy(records: list[MetricRecord], taxonomy: dict[str, str]) -> list[MetricRecord]:
    if not taxonomy:
        return records
    for record in records:
        if record.product_standard_name and record.product_standard_name != record.product_raw_name:
            continue
        for pattern, standard in taxonomy.items():
            if pattern and pattern in record.product_raw_name:
                record.product_standard_name = standard
                break
    return records
