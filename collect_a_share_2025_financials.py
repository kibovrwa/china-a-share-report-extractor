#!/usr/bin/env python3
"""Collect A-share financial statement data with AkShare.

Default scope: fiscal year 2025 annual reports, report date 2025-12-31.
"""

from __future__ import annotations

import argparse
import concurrent.futures as futures
import json
import random
import re
import sys
import time
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterable


REPORT_TYPES = {
    "balance": "资产负债表",
    "income": "利润表",
    "cashflow": "现金流量表",
}

PERIODS = {
    "annual": {"label": "年报", "date_suffix": "1231"},
    "q1": {"label": "一季报", "date_suffix": "0331"},
    "half": {"label": "半年报", "date_suffix": "0630"},
    "q3": {"label": "三季报", "date_suffix": "0930"},
}


@dataclass
class Failure:
    code: str
    name: str
    report_type: str
    error: str


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Collect all A-share financial statements from AkShare."
    )
    parser.add_argument("--year", type=int, default=2025, help="Fiscal year, default 2025")
    parser.add_argument(
        "--period",
        choices=sorted(PERIODS),
        default="annual",
        help="Report period: annual, q1, half, q3. Default annual.",
    )
    parser.add_argument(
        "--out-dir",
        default="data/a_share_financials_2025",
        help="Output directory",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=4,
        help="Parallel workers. Use 1-4 to reduce rate-limit risk.",
    )
    parser.add_argument("--retries", type=int, default=3, help="Retries per request")
    parser.add_argument(
        "--sleep-min",
        type=float,
        default=0.2,
        help="Minimum random sleep before each company/report request",
    )
    parser.add_argument(
        "--sleep-max",
        type=float,
        default=0.8,
        help="Maximum random sleep before each company/report request",
    )
    parser.add_argument(
        "--codes",
        nargs="*",
        help="Optional stock codes for a small test run, for example: 600519 000001",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Skip company/report pairs already saved in per-company cache files",
    )
    parser.add_argument(
        "--finalize-only",
        action="store_true",
        help="Only rebuild final CSV/Parquet files from the v2 cache; do not download.",
    )
    parser.add_argument(
        "--csv-only",
        action="store_true",
        help="Write CSV only. By default the script also writes Parquet when pyarrow is available.",
    )
    return parser.parse_args()


def normalize_code(code: str) -> str:
    digits = re.sub(r"\D", "", str(code))
    if len(digits) > 6:
        digits = digits[-6:]
    return digits.zfill(6)


def sina_symbol(code: str) -> str:
    """Convert a 6-digit A-share code to the symbol expected by Sina endpoints."""
    code = normalize_code(code)
    if code.startswith(("600", "601", "603", "605", "688", "689", "900")):
        return f"sh{code}"
    if code.startswith(("000", "001", "002", "003", "200", "300", "301")):
        return f"sz{code}"
    if code.startswith(("430", "8", "920")):
        return f"bj{code}"
    return code


def ensure_akshare():
    global pd
    global tqdm

    try:
        import akshare as ak  # type: ignore
        import pandas as pd_module  # type: ignore
        from tqdm import tqdm as tqdm_module  # type: ignore
    except ModuleNotFoundError as exc:
        raise SystemExit(
            "AkShare is not installed. Run: python3 -m pip install -r requirements.txt"
        ) from exc
    pd = pd_module
    tqdm = tqdm_module
    return ak


def normalize_stock_list(stocks: pd.DataFrame, codes: Iterable[str] | None = None) -> pd.DataFrame:
    stocks.columns = [str(col).strip() for col in stocks.columns]

    code_col = next((col for col in stocks.columns if col in {"code", "证券代码", "股票代码"}), None)
    name_col = next((col for col in stocks.columns if col in {"name", "证券简称", "股票简称"}), None)
    if code_col is None or name_col is None:
        raise RuntimeError(f"Unexpected stock list columns: {list(stocks.columns)}")

    stocks = stocks.rename(columns={code_col: "code", name_col: "name"})[["code", "name"]]
    stocks["code"] = stocks["code"].map(normalize_code)
    stocks["name"] = stocks["name"].astype(str)

    if codes:
        wanted = {normalize_code(code) for code in codes}
        stocks = stocks[stocks["code"].isin(wanted)].copy()

    stocks = stocks.drop_duplicates("code").sort_values("code").reset_index(drop=True)
    if stocks.empty:
        raise RuntimeError("No stocks matched the requested codes.")
    return stocks


def load_stock_list(ak, out_dir: Path, codes: Iterable[str] | None = None) -> pd.DataFrame:
    local_path = out_dir / "a_share_stock_list.csv"
    try:
        stocks = ak.stock_info_a_code_name()
        return normalize_stock_list(stocks, codes)
    except Exception as exc:  # noqa: BLE001 - remote stock-list endpoints can fail transiently
        if not local_path.exists():
            raise
        print(
            f"Online stock list failed, using local {local_path}: {exc}",
            file=sys.stderr,
        )
        stocks = pd.read_csv(local_path, dtype={"code": str})
        return normalize_stock_list(stocks, codes)


def find_report_date_column(df: pd.DataFrame) -> str:
    candidates = [
        "报告日",
        "报表日期",
        "报告日期",
        "截止日期",
        "日期",
        "REPORT_DATE",
        "report_date",
    ]
    for col in candidates:
        if col in df.columns:
            return col
    for col in df.columns:
        text = str(col)
        if "报告" in text and "日" in text:
            return col
    raise RuntimeError(f"Cannot find report date column in: {list(df.columns)}")


def report_date_for(year: int, period: str) -> str:
    return f"{year}{PERIODS[period]['date_suffix']}"


def filter_period_report(df: pd.DataFrame, year: int, period: str) -> pd.DataFrame:
    if df.empty:
        return df
    date_col = find_report_date_column(df)
    target = report_date_for(year, period)
    dates = (
        df[date_col]
        .astype(str)
        .str.replace(r"\D", "", regex=True)
        .str.slice(0, 8)
    )
    return df[dates == target].copy()


def fetch_one(
    ak,
    code: str,
    name: str,
    report_type: str,
    year: int,
    period: str,
    retries: int,
    sleep_min: float,
    sleep_max: float,
) -> tuple[str, pd.DataFrame | None, Failure | None]:
    symbol = sina_symbol(code)
    for attempt in range(1, retries + 1):
        try:
            time.sleep(random.uniform(sleep_min, sleep_max))
            df = ak.stock_financial_report_sina(stock=symbol, symbol=REPORT_TYPES[report_type])
            df = filter_period_report(df, year, period)
            if not df.empty:
                df.insert(0, "stock_code", code)
                df.insert(1, "stock_name", name)
                df.insert(2, "sina_symbol", symbol)
                df.insert(3, "report_type", report_type)
                df.insert(4, "fiscal_year", year)
                df.insert(5, "period", period)
                df.insert(6, "period_label", PERIODS[period]["label"])
                df.insert(7, "collected_at", datetime.now().isoformat(timespec="seconds"))
            return report_type, df, None
        except Exception as exc:  # noqa: BLE001 - collect failures and continue batch
            if attempt == retries:
                return report_type, None, Failure(code, name, report_type, repr(exc))
            time.sleep(1.5 * attempt + random.random())
    return report_type, None, Failure(code, name, report_type, "unknown error")


def read_cached_codes(cache_dir: Path, report_type: str) -> set[str]:
    report_dir = cache_dir / report_type
    if not report_dir.exists():
        return set()
    return {path.stem for path in report_dir.glob("*.csv")}


def cache_path_for(cache_dir: Path, report_type: str, code: str) -> Path:
    return cache_dir / report_type / f"{normalize_code(code)}.csv"


def write_cache_frame(path: Path, df: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False, encoding="utf-8-sig")


def write_parquet_if_possible(path: Path, df: pd.DataFrame, csv_only: bool) -> None:
    if csv_only:
        return
    try:
        df.astype("string").to_parquet(path, index=False)
    except Exception as exc:  # noqa: BLE001 - parquet is an optional convenience output
        print(f"Skipped parquet output for {path.name}: {exc}", file=sys.stderr)


def load_cached_report_frames(cache_dir: Path, report_type: str) -> list:
    report_dir = cache_dir / report_type
    if not report_dir.exists():
        return []

    frames = []
    for path in sorted(report_dir.glob("*.csv")):
        try:
            frames.append(pd.read_csv(path, dtype={"stock_code": str}, low_memory=False))
        except Exception as exc:  # noqa: BLE001 - keep good files and report bad ones
            print(f"Skipped unreadable cache file {path}: {exc}", file=sys.stderr)
    return frames


def rebuild_final_outputs(out_dir: Path, cache_dir: Path, year: int, period: str, csv_only: bool) -> None:
    for report_type in REPORT_TYPES:
        frames = load_cached_report_frames(cache_dir, report_type)
        if not frames:
            continue

        final_csv = out_dir / f"{year}_{period}_{report_type}.csv"
        final_parquet = out_dir / f"{year}_{period}_{report_type}.parquet"
        df = pd.concat(frames, ignore_index=True, sort=False).drop_duplicates()
        if "stock_code" in df.columns:
            df["stock_code"] = df["stock_code"].map(normalize_code)
            df = df.sort_values(["stock_code"]).reset_index(drop=True)
        df.to_csv(final_csv, index=False, encoding="utf-8-sig")
        write_parquet_if_possible(final_parquet, df, csv_only)


def main() -> int:
    args = parse_args()
    ak = ensure_akshare()

    out_dir = Path(args.out_dir)
    cache_dir = out_dir / f"_cache_v2_{args.period}"
    cache_dir.mkdir(parents=True, exist_ok=True)

    stocks = load_stock_list(ak, out_dir, args.codes)
    stocks.to_csv(out_dir / "a_share_stock_list.csv", index=False, encoding="utf-8-sig")

    report_date_digits = report_date_for(args.year, args.period)
    report_date = f"{report_date_digits[:4]}-{report_date_digits[4:6]}-{report_date_digits[6:]}"
    metadata = {
        "scope": "A-share financial statements from AkShare/Sina",
        "fiscal_year": args.year,
        "period": args.period,
        "period_label": PERIODS[args.period]["label"],
        "report_date": report_date,
        "report_types": REPORT_TYPES,
        "stock_count": int(len(stocks)),
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "note": "This collects structured statement tables, not full original XBRL/PDF annual-report attachments or notes.",
    }
    (out_dir / "metadata.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    if args.finalize_only:
        rebuild_final_outputs(out_dir, cache_dir, args.year, args.period, args.csv_only)
        print(f"Done. Output: {out_dir}")
        return 0

    failures: list[Failure] = []
    tasks: list[tuple[str, str, str]] = []
    completed_by_type = {
        report_type: read_cached_codes(cache_dir, report_type) if args.resume else set()
        for report_type in REPORT_TYPES
    }

    for row in stocks.itertuples(index=False):
        for report_type in REPORT_TYPES:
            if row.code in completed_by_type[report_type]:
                continue
            tasks.append((row.code, row.name, report_type))

    with futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as executor:
        pending = [
            executor.submit(
                fetch_one,
                ak,
                code,
                name,
                report_type,
                args.year,
                args.period,
                args.retries,
                args.sleep_min,
                args.sleep_max,
            )
            for code, name, report_type in tasks
        ]

        for job in tqdm(futures.as_completed(pending), total=len(pending), desc="collecting"):
            report_type, df, failure = job.result()
            if failure is not None:
                failures.append(failure)
                continue
            if df is not None and not df.empty:
                code = normalize_code(str(df["stock_code"].iloc[0]))
                write_cache_frame(cache_path_for(cache_dir, report_type, code), df)

    rebuild_final_outputs(out_dir, cache_dir, args.year, args.period, args.csv_only)

    failure_path = out_dir / "failures.csv"
    if failures:
        pd.DataFrame([asdict(item) for item in failures]).to_csv(
            failure_path, index=False, encoding="utf-8-sig"
        )
    elif failure_path.exists():
        failure_path.unlink()

    print(f"Done. Output: {out_dir}")
    if failures:
        print(f"Failures: {len(failures)}. See {failure_path}")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
