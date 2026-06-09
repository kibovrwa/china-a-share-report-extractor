from __future__ import annotations

import hashlib
import csv
import json
from dataclasses import asdict
from pathlib import Path
from typing import Callable

from tqdm import tqdm

from .config import get_llm_config, load_product_taxonomy
from .exporter import export_outputs
from .llm_mapper import MiniMaxMapper
from .models import MetricRecord
from .pdf_reader import extract_candidate_tables
from .rule_mapper import apply_taxonomy as apply_rule_taxonomy
from .rule_mapper import map_by_rules
from .utils import iter_pdf_paths
from .validator import apply_taxonomy as apply_llm_taxonomy
from .validator import records_from_llm


def checkpoint_path(out_dir: Path, pdf: Path) -> Path:
    digest = hashlib.sha1()
    digest.update(str(pdf.resolve()).encode("utf-8"))
    try:
        stat = pdf.stat()
        digest.update(str(stat.st_size).encode("utf-8"))
        with pdf.open("rb") as file:
            head = file.read(1024 * 1024)
            digest.update(head)
            if stat.st_size > 1024 * 1024:
                file.seek(max(stat.st_size - 1024 * 1024, 0))
                digest.update(file.read(1024 * 1024))
    except OSError:
        pass
    key = digest.hexdigest()
    return out_dir / "_checkpoints" / f"{key}.json"


def load_checkpoint(path: Path) -> dict | None:
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if payload.get("status") != "complete":
        return None
    return payload


def record_from_payload(row: dict) -> MetricRecord:
    data = dict(row)
    data["confidence"] = float(data.get("confidence") or 0)
    review_required = data.get("review_required", True)
    if isinstance(review_required, str):
        review_required = review_required.lower() in {"1", "true", "yes", "是"}
    data["review_required"] = bool(review_required)
    return MetricRecord(**data)


def load_manual_corrections(out_dir: Path) -> dict[tuple[str, str, str], str]:
    paths = [Path("manual_corrections.csv"), out_dir / "manual_corrections.csv", out_dir / "manual_correction_template.csv"]
    corrections: dict[tuple[str, str, str], str] = {}
    for path in paths:
        if not path.exists():
            continue
        with path.open(encoding="utf-8-sig", newline="") as file:
            for row in csv.DictReader(file):
                enabled = (row.get("enabled") or "").strip().lower()
                if enabled not in {"1", "true", "yes", "是", "y"}:
                    continue
                corrected = (row.get("corrected_product_standard_name") or "").strip()
                if not corrected:
                    continue
                key = (
                    (row.get("stock_code") or "").strip(),
                    (row.get("source_table_title") or "").strip(),
                    (row.get("product_raw_name") or "").strip(),
                )
                corrections[key] = corrected
    return corrections


def apply_manual_corrections(records: list[MetricRecord], out_dir: Path) -> list[MetricRecord]:
    corrections = load_manual_corrections(out_dir)
    if not corrections:
        return records
    for record in records:
        key = (record.stock_code, record.source_table_title, record.product_raw_name)
        corrected = corrections.get(key)
        if corrected:
            record.product_standard_name = corrected
    return records


def save_checkpoint(
    out_dir: Path,
    pdf: Path,
    records: list[MetricRecord],
    review_rows: list[dict[str, str]],
    candidate_rows: list[dict[str, str]],
    candidate_count: int,
    llm_call_count: int,
) -> None:
    path = checkpoint_path(out_dir, pdf)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "status": "complete",
        "source_file": str(pdf),
        "candidate_count": candidate_count,
        "llm_call_count": llm_call_count,
        "record_count": len(records),
        "review_count": len(review_rows),
        "records": [asdict(record) for record in records],
        "review_rows": review_rows,
        "candidate_rows": candidate_rows,
    }
    tmp_path = path.with_suffix(".tmp")
    tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp_path.replace(path)


def should_call_llm(candidate) -> bool:
    text = candidate.table_text
    context = candidate.page_context
    if candidate.table_kind_hint == "unknown_candidate":
        return False
    has_revenue_cost = "营业收入" in text and ("营业成本" in text or "成本" in text)
    has_product = any(word in text or word in context for word in ["分产品", "分品种", "品种情况"])
    has_volume = any(word in text for word in ["销售量", "销量", "生产量", "产量", "产能", "设计产能"])
    has_volume_shape = "项目" in text and ("单位" in text or "2025年" in text or "本期" in text)
    return (has_product and has_revenue_cost) or (has_volume and has_volume_shape)


def should_review_candidate(candidate) -> bool:
    if candidate.table_kind_hint == "unknown_candidate":
        text = candidate.table_text
        return any(word in text for word in ["分产品", "分品种", "品种情况"]) or any(
            word in text for word in ["销售量", "生产量", "产量", "产能", "设计产能"]
        )
    return should_call_llm(candidate)


def dedupe_records(records: list[MetricRecord]) -> list[MetricRecord]:
    seen: set[tuple[str, str, str, str, str, str, str, str]] = set()
    unique: list[MetricRecord] = []
    for record in records:
        key = (
            record.source_file,
            record.source_page,
            record.product_raw_name,
            record.product_standard_name,
            record.metric_name,
            record.metric_value,
            record.metric_unit,
            record.source_table_title,
        )
        if key in seen:
            continue
        seen.add(key)
        unique.append(record)
    return unique


def run_pipeline(
    pdf_inputs: list[str],
    year: str,
    report_type: str,
    out_dir: Path,
    use_llm: bool = True,
    max_llm_tables_per_pdf: int = 4,
    precision: str = "balanced",
    verbose: bool = True,
    resume: bool = True,
    export_interval: int = 10,
    progress_callback: Callable[[dict], None] | None = None,
) -> tuple[int, int, int, int]:
    pdfs = iter_pdf_paths(pdf_inputs)
    if not pdfs:
        raise SystemExit("No PDF files found.")

    llm_config = get_llm_config()
    taxonomy = load_product_taxonomy()
    mapper = MiniMaxMapper(llm_config) if use_llm and llm_config.usable else None

    records: list[MetricRecord] = []
    review_rows: list[dict[str, str]] = []
    candidate_rows: list[dict[str, str]] = []
    candidate_count = 0
    llm_call_count = 0
    skipped_count = 0

    total_pdfs = len(pdfs)
    for pdf_index, pdf in enumerate(tqdm(pdfs, desc="pdfs"), start=1):
        saved = load_checkpoint(checkpoint_path(out_dir, pdf)) if resume else None
        if saved is not None:
            skipped_count += 1
            saved_records = [record_from_payload(row) for row in saved.get("records", [])]
            saved_review_rows = saved.get("review_rows", [])
            saved_candidate_rows = saved.get("candidate_rows", [])
            records.extend(saved_records)
            review_rows.extend(saved_review_rows)
            candidate_rows.extend(saved_candidate_rows)
            candidate_count += int(saved.get("candidate_count") or 0)
            llm_call_count += int(saved.get("llm_call_count") or 0)
            if progress_callback:
                progress_callback(
                    {
                        "event": "pdf_skipped_resume",
                        "pdf_index": pdf_index,
                        "pdf_total": total_pdfs,
                        "pdf_name": pdf.name,
                        "records": len(records),
                        "llm_calls": llm_call_count,
                        "skipped": skipped_count,
                    }
                )
            if verbose:
                print(f"\nSkipping completed PDF: {pdf.name}", flush=True)
            continue

        if progress_callback:
            progress_callback(
                {
                    "event": "pdf_start",
                    "pdf_index": pdf_index,
                    "pdf_total": total_pdfs,
                    "pdf_name": pdf.name,
                    "records": len(records),
                    "llm_calls": llm_call_count,
                }
            )
        if verbose:
            print(f"\nProcessing PDF: {pdf.name}", flush=True)
        candidates = extract_candidate_tables(pdf, year, report_type)
        if progress_callback:
            progress_callback(
                {
                    "event": "candidates_found",
                    "pdf_index": pdf_index,
                    "pdf_total": total_pdfs,
                    "pdf_name": pdf.name,
                    "candidate_total": len(candidates),
                    "records": len(records),
                    "llm_calls": llm_call_count,
                }
            )
        if verbose:
            print(f"Candidate tables found: {len(candidates)}", flush=True)
        candidate_count += len(candidates)
        pdf_records: list[MetricRecord] = []
        pdf_review_rows: list[dict[str, str]] = []
        pdf_candidate_rows: list[dict[str, str]] = []
        pdf_llm_call_count = 0
        llm_calls_for_pdf = 0
        for idx, candidate in enumerate(candidates, start=1):
            if progress_callback:
                progress_callback(
                    {
                        "event": "table_start",
                        "pdf_index": pdf_index,
                        "pdf_total": total_pdfs,
                        "pdf_name": pdf.name,
                        "table_index": idx,
                        "candidate_total": len(candidates),
                        "page": candidate.page,
                        "kind": candidate.table_kind_hint,
                        "records": len(records),
                        "llm_calls": llm_call_count,
                    }
                )
            if verbose:
                print(
                    f"  table {idx}/{len(candidates)} page={candidate.page} kind={candidate.table_kind_hint}",
                    flush=True,
                )
            candidate_records = apply_rule_taxonomy(map_by_rules(candidate), taxonomy)
            rule_record_count = len(candidate_records)
            if verbose and candidate_records:
                print(f"    rule records: {len(candidate_records)}", flush=True)
            call_llm_for_precision = precision == "high" and should_call_llm(candidate)
            target_for_llm = should_call_llm(candidate)
            llm_called = False
            llm_record_count = 0
            candidate_reason = ""
            can_call_llm = (
                mapper is not None
                and target_for_llm
                and (not candidate_records or call_llm_for_precision)
                and llm_calls_for_pdf < max_llm_tables_per_pdf
            )
            if can_call_llm:
                try:
                    llm_called = True
                    llm_calls_for_pdf += 1
                    pdf_llm_call_count += 1
                    llm_call_count += 1
                    if progress_callback:
                        progress_callback(
                            {
                                "event": "llm_call",
                                "pdf_index": pdf_index,
                                "pdf_total": total_pdfs,
                                "pdf_name": pdf.name,
                                "table_index": idx,
                                "candidate_total": len(candidates),
                                "page": candidate.page,
                                "kind": candidate.table_kind_hint,
                                "records": len(records),
                                "llm_calls": llm_call_count,
                            }
                        )
                    if verbose:
                        print(f"    MiniMax call {llm_calls_for_pdf}/{max_llm_tables_per_pdf}", flush=True)
                    payload = mapper.map_candidate(candidate)
                    mapped, review = records_from_llm(candidate, payload)
                    mapped = apply_llm_taxonomy(mapped, taxonomy)
                    if mapped:
                        llm_record_count = len(mapped)
                        candidate_records = mapped
                        if verbose:
                            print(f"    MiniMax records: {len(mapped)}", flush=True)
                    if review is not None:
                        review_rows.append(review)
                        pdf_review_rows.append(review)
                except Exception as exc:  # noqa: BLE001
                    llm_called = True
                    candidate_reason = f"llm_error: {exc}"
                    row = {
                        "source_file": candidate.report.source_file,
                        "stock_code": candidate.report.stock_code,
                        "company_name": candidate.report.company_name,
                        "report_year": candidate.report.report_year,
                        "report_type": candidate.report.report_type,
                        "page": str(candidate.page),
                        "table_no": str(candidate.table_no),
                        "reason": f"llm_error: {exc}",
                        "evidence": candidate.table_text[:1000],
                    }
                    review_rows.append(row)
                    pdf_review_rows.append(row)
            if not candidate_records:
                if should_review_candidate(candidate):
                    if not candidate_reason:
                        candidate_reason = "target_like_candidate_not_extracted"
                    row = {
                        "source_file": candidate.report.source_file,
                        "stock_code": candidate.report.stock_code,
                        "company_name": candidate.report.company_name,
                        "report_year": candidate.report.report_year,
                        "report_type": candidate.report.report_type,
                        "page": str(candidate.page),
                        "table_no": str(candidate.table_no),
                        "reason": "target_like_candidate_not_extracted",
                        "evidence": candidate.table_text[:1000],
                    }
                    review_rows.append(row)
                    pdf_review_rows.append(row)
            records.extend(candidate_records)
            pdf_records.extend(candidate_records)
            if candidate_records:
                status = "extracted"
            elif should_review_candidate(candidate):
                status = "llm_error" if candidate_reason.startswith("llm_error") else "needs_review"
            else:
                status = "ignored"
                candidate_reason = "not_target_candidate"
            candidate_row = {
                "source_file": candidate.report.source_file,
                "stock_code": candidate.report.stock_code,
                "company_name": candidate.report.company_name,
                "report_year": candidate.report.report_year,
                "report_type": candidate.report.report_type,
                "page": str(candidate.page),
                "table_no": str(candidate.table_no),
                "table_kind_hint": candidate.table_kind_hint,
                "target_for_llm": "true" if target_for_llm else "false",
                "rule_record_count": str(rule_record_count),
                "llm_called": "true" if llm_called else "false",
                "llm_record_count": str(llm_record_count),
                "final_record_count": str(len(candidate_records)),
                "status": status,
                "reason": candidate_reason,
                "evidence_preview": candidate.table_text[:500],
            }
            candidate_rows.append(candidate_row)
            pdf_candidate_rows.append(candidate_row)
        save_checkpoint(out_dir, pdf, pdf_records, pdf_review_rows, pdf_candidate_rows, len(candidates), pdf_llm_call_count)
        if export_interval > 0 and pdf_index % export_interval == 0:
            export_outputs(out_dir, apply_manual_corrections(dedupe_records(records), out_dir), review_rows, candidate_rows)
        if progress_callback:
            progress_callback(
                {
                    "event": "pdf_done",
                    "pdf_index": pdf_index,
                    "pdf_total": total_pdfs,
                    "pdf_name": pdf.name,
                    "records": len(records),
                    "llm_calls": llm_call_count,
                    "skipped": skipped_count,
                }
            )

    records = apply_manual_corrections(dedupe_records(records), out_dir)
    export_outputs(out_dir, records, review_rows, candidate_rows)
    if progress_callback:
        progress_callback(
            {
                "event": "done",
                "pdf_index": total_pdfs,
                "pdf_total": total_pdfs,
                "records": len(records),
                "llm_calls": llm_call_count,
                "candidate_total": candidate_count,
            }
        )
    return len(pdfs), candidate_count, len(records), llm_call_count
