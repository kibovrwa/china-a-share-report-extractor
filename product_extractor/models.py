from __future__ import annotations

from dataclasses import dataclass, field


METRIC_NAMES = {
    "revenue",
    "cost",
    "gross_margin",
    "revenue_yoy",
    "cost_yoy",
    "sales_volume",
    "production_volume",
    "inventory",
    "capacity",
}


@dataclass
class SourceReport:
    source_file: str
    stock_code: str
    company_name: str
    report_year: str
    report_type: str


@dataclass
class CandidateTable:
    report: SourceReport
    page: int
    table_no: int
    table_text: str
    page_context: str
    table_kind_hint: str


@dataclass
class MetricRecord:
    source_file: str
    stock_code: str
    company_name: str
    report_year: str
    report_type: str
    product_raw_name: str
    product_standard_name: str
    metric_name: str
    metric_value: str
    metric_unit: str = ""
    source_page: str = ""
    source_table_title: str = ""
    evidence_text: str = ""
    confidence: float = 0.0
    review_required: bool = True
    review_reason: str = ""

    def long_row(self) -> dict[str, str]:
        return {
            "source_file": self.source_file,
            "stock_code": self.stock_code,
            "company_name": self.company_name,
            "report_year": self.report_year,
            "report_type": self.report_type,
            "product_raw_name": self.product_raw_name,
            "product_standard_name": self.product_standard_name,
            "metric_name": self.metric_name,
            "metric_value": self.metric_value,
            "metric_unit": self.metric_unit,
            "source_page": self.source_page,
            "source_table_title": self.source_table_title,
            "evidence_text": self.evidence_text,
            "confidence": f"{self.confidence:.2f}",
            "review_required": "true" if self.review_required else "false",
            "review_reason": self.review_reason,
        }


@dataclass
class ExtractionResult:
    records: list[MetricRecord] = field(default_factory=list)
    review_rows: list[dict[str, str]] = field(default_factory=list)
