from __future__ import annotations

import argparse
from pathlib import Path

import requests

from .config import get_llm_config
from .llm_mapper import extract_response_content
from .pipeline import run_pipeline


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Extract product-level operating metrics from listed-company PDFs.")
    parser.add_argument("--pdf-dir", action="append", help="Directory containing annual/quarterly PDFs")
    parser.add_argument("--pdf", action="append", help="Single PDF file")
    parser.add_argument("--year", required=True, help="Report year, for example 2025")
    parser.add_argument(
        "--report-type",
        required=True,
        choices=["annual", "q1", "half", "q3"],
        help="Report type",
    )
    parser.add_argument("--out-dir", help="Output directory. Default: data/product_metrics/<year>_<report-type>")
    parser.add_argument("--no-llm", action="store_true", help="Disable MiniMax and use rule extraction only")
    parser.add_argument(
        "--precision",
        choices=["fast", "balanced", "high"],
        default="balanced",
        help="fast=rules only unless --no-llm omitted but minimal calls; balanced=rules first, MiniMax for ambiguous tables; high=MiniMax verifies all target tables.",
    )
    parser.add_argument(
        "--max-llm-tables-per-pdf",
        type=int,
        default=4,
        help="Maximum ambiguous candidate tables sent to MiniMax per PDF. Default: 4",
    )
    parser.add_argument("--quiet", action="store_true", help="Hide per-PDF and per-table progress logs")
    parser.add_argument("--check-llm", action="store_true", help="Send a tiny MiniMax request and exit")
    parser.add_argument("--no-resume", action="store_true", help="Ignore existing PDF checkpoints and rerun all PDFs")
    parser.add_argument(
        "--export-interval",
        type=int,
        default=10,
        help="Rewrite summary CSV after every N PDFs while running. Default: 10",
    )
    return parser.parse_args()


def check_llm() -> int:
    cfg = get_llm_config()
    print(f"provider: {cfg.provider}")
    print(f"model: {cfg.model}")
    print(f"base_url: {cfg.base_url}")
    print(f"endpoint_mode: {cfg.endpoint_mode}")
    key_ok = bool(cfg.api_key and cfg.api_key != "replace_with_your_minimax_api_key")
    print(f"key_present: {key_ok}")
    if not key_ok:
        print("MiniMax key is missing. Edit .env first.")
        return 2

    endpoint = "text/chatcompletion_v2" if cfg.endpoint_mode == "text" else "chat/completions"
    url = f"{cfg.base_url}/{endpoint}"
    payload = {
        "model": cfg.model,
        "temperature": 0,
        "messages": [
            {"role": "system", "content": "Return JSON only."},
            {"role": "user", "content": "Return {\"ok\": true}"},
        ],
        "response_format": {"type": "json_object"},
    }
    headers = {
        "Authorization": f"Bearer {cfg.api_key}",
        "Content-Type": "application/json",
    }
    try:
        response = requests.post(url, headers=headers, json=payload, timeout=30)
    except Exception as exc:  # noqa: BLE001
        print(f"request_error: {type(exc).__name__}: {exc}")
        return 3

    print(f"status: {response.status_code}")
    if response.status_code >= 400:
        print(response.text[:1000])
        return 4
    try:
        data = response.json()
        content = extract_response_content(data)
    except Exception as exc:  # noqa: BLE001
        print(f"parse_error: {type(exc).__name__}: {exc}")
        print(response.text[:1000])
        return 5
    print(f"reply: {content[:300]}")
    print("MiniMax check passed.")
    return 0


def main() -> int:
    args = parse_args()
    if args.check_llm:
        return check_llm()
    inputs = []
    if args.pdf_dir:
        inputs.extend(args.pdf_dir)
    if args.pdf:
        inputs.extend(args.pdf)
    if not inputs:
        raise SystemExit("Pass --pdf-dir or --pdf.")

    out_dir = Path(args.out_dir or f"data/product_metrics/{args.year}_{args.report_type}")
    use_llm = not args.no_llm and args.precision != "fast"
    max_llm_tables = args.max_llm_tables_per_pdf
    if args.precision == "high" and max_llm_tables == 4:
        max_llm_tables = 12

    pdf_count, candidate_count, record_count, llm_call_count = run_pipeline(
        pdf_inputs=inputs,
        year=args.year,
        report_type=args.report_type,
        out_dir=out_dir,
        use_llm=use_llm,
        max_llm_tables_per_pdf=max_llm_tables,
        precision=args.precision,
        verbose=not args.quiet,
        resume=not args.no_resume,
        export_interval=args.export_interval,
    )
    print(f"PDFs: {pdf_count}")
    print(f"Candidate tables: {candidate_count}")
    print(f"MiniMax calls: {llm_call_count}")
    print(f"Metric records: {record_count}")
    print(f"Output: {out_dir}")
    return 0
