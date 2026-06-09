from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import streamlit as st

from product_extractor.config import get_llm_config
from product_extractor.pipeline import run_pipeline


ROOT = Path(__file__).resolve().parent
DEFAULT_REPORT_DIR = ROOT / "reports" / "2025_annual"
DEFAULT_OUTPUT_DIR = ROOT / "data" / "product_metrics" / "2025_annual"
UPLOAD_ROOT = ROOT / "reports" / "_web_uploads"


def inject_styles() -> None:
    st.markdown(
        """
        <style>
        :root {
            --bg-soft: #f6f8fb;
            --ink: #1f2937;
            --muted: #667085;
            --line: #e5e7eb;
            --brand: #0f766e;
            --brand-dark: #115e59;
            --accent: #2563eb;
            --warn: #b45309;
        }

        .stApp {
            background:
                radial-gradient(circle at top left, rgba(15, 118, 110, 0.08), transparent 32rem),
                linear-gradient(180deg, #fbfcfe 0%, #f7f9fc 48%, #ffffff 100%);
        }

        [data-testid="stHeader"] {
            background: rgba(255, 255, 255, 0.78);
            backdrop-filter: blur(12px);
        }

        .block-container {
            max-width: 1280px;
            padding-top: 2.2rem;
            padding-bottom: 4rem;
        }

        .hero {
            border: 1px solid rgba(15, 118, 110, 0.18);
            background: linear-gradient(135deg, #ffffff 0%, #f2fbf9 58%, #eef4ff 100%);
            border-radius: 18px;
            padding: 28px 30px;
            margin-bottom: 22px;
            box-shadow: 0 16px 42px rgba(31, 41, 55, 0.08);
        }

        .eyebrow {
            color: var(--brand-dark);
            font-size: 13px;
            font-weight: 700;
            letter-spacing: 0;
            margin-bottom: 8px;
        }

        .hero h1 {
            color: var(--ink);
            font-size: 36px;
            line-height: 1.18;
            margin: 0 0 10px 0;
            letter-spacing: 0;
        }

        .hero p {
            color: var(--muted);
            font-size: 15px;
            line-height: 1.75;
            max-width: 860px;
            margin: 0;
        }

        .hero-badges {
            display: flex;
            flex-wrap: wrap;
            gap: 8px;
            margin-top: 18px;
        }

        .hero-badge {
            border: 1px solid rgba(15, 118, 110, 0.18);
            background: rgba(255, 255, 255, 0.72);
            color: #23423f;
            border-radius: 999px;
            padding: 6px 10px;
            font-size: 13px;
        }

        .section-title {
            color: var(--ink);
            font-size: 19px;
            font-weight: 760;
            margin: 8px 0 4px 0;
        }

        .section-caption {
            color: var(--muted);
            font-size: 13px;
            margin: 0 0 14px 0;
        }

        .guide {
            border-left: 4px solid var(--brand);
            background: #f0fdfa;
            color: #134e4a;
            border-radius: 10px;
            padding: 12px 14px;
            margin: 10px 0 18px 0;
            font-size: 14px;
        }

        .path-box {
            border: 1px solid var(--line);
            background: #ffffff;
            border-radius: 12px;
            padding: 12px 14px;
            color: var(--muted);
            font-size: 13px;
        }

        .path-box code {
            color: #0f766e;
            background: #ecfdf5;
            border-radius: 6px;
            padding: 2px 5px;
        }

        div[data-testid="stMetric"] {
            background: #ffffff;
            border: 1px solid var(--line);
            border-radius: 14px;
            padding: 16px 18px;
            box-shadow: 0 8px 24px rgba(31, 41, 55, 0.05);
        }

        div[data-testid="stMetricLabel"] p {
            color: var(--muted);
            font-size: 13px;
        }

        div[data-testid="stMetricValue"] {
            color: var(--ink);
            font-weight: 760;
        }

        div[data-testid="stTabs"] button p {
            font-weight: 650;
            font-size: 15px;
        }

        .stButton > button,
        .stDownloadButton > button {
            border-radius: 10px;
            min-height: 42px;
            font-weight: 650;
        }

        .stButton > button[kind="primary"] {
            background: var(--brand);
            border-color: var(--brand);
        }

        .stButton > button[kind="primary"]:hover {
            background: var(--brand-dark);
            border-color: var(--brand-dark);
        }

        .download-note {
            color: var(--muted);
            font-size: 13px;
            margin-top: 4px;
        }

        [data-testid="stDataFrame"] {
            border: 1px solid var(--line);
            border-radius: 12px;
            overflow: hidden;
        }

        .small-muted {
            color: var(--muted);
            font-size: 12px;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def safe_folder_name(value: str) -> str:
    value = value.strip()
    value = re.sub(r"[\\/:*?\"<>|\\s]+", "_", value)
    value = value.strip("._")
    return value or datetime.now().strftime("task_%Y%m%d_%H%M")


def count_pdfs(path: Path) -> int:
    if not path.exists() or not path.is_dir():
        return 0
    return len(list(path.rglob("*.pdf"))) + len(list(path.rglob("*.PDF")))


def read_summary(out_dir: Path) -> dict:
    path = out_dir / "summary.json"
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def file_download(label: str, path: Path) -> None:
    if not path.exists():
        st.caption(f"未生成：{path.name}")
        return
    st.download_button(
        label,
        data=path.read_bytes(),
        file_name=path.name,
        mime="text/csv",
        use_container_width=True,
    )


def run_subprocess(command: list[str]) -> tuple[int, str]:
    process = subprocess.run(
        command,
        cwd=ROOT,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )
    return process.returncode, process.stdout


def update_env(values: dict[str, str]) -> None:
    path = ROOT / ".env"
    existing: dict[str, str] = {}
    order: list[str] = []
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            existing[key] = value.strip()
            order.append(key)
    existing.update({key: value for key, value in values.items() if value != ""})
    for key in values:
        if key not in order:
            order.append(key)
    lines = [f"{key}={existing[key]}" for key in order if key in existing]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


st.set_page_config(page_title="上市公司经营数据结构化工具", layout="wide")
inject_styles()

st.markdown(
    """
    <div class="hero">
        <div class="eyebrow">Local-first financial filing extractor</div>
        <h1>上市公司经营数据结构化工具</h1>
        <p>
            在本机批量读取年报、季报 PDF，提取分产品收入、成本、毛利率、产销量和产能，
            输出可直接分析的 CSV。支持断点续跑、候选表质检、人工修正模板和 MiniMax/Kimi 辅助抽取。
        </p>
        <div class="hero-badges">
            <span class="hero-badge">本地读取 PDF</span>
            <span class="hero-badge">高精度模式</span>
            <span class="hero-badge">断点续跑</span>
            <span class="hero-badge">候选表报告</span>
            <span class="hero-badge">AkShare 三大表</span>
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)

pdf_tab, financial_tab = st.tabs(["PDF 分产品经营数据", "A股三大财报采集"])

with pdf_tab:
    st.markdown('<div class="section-title">PDF 分产品经营数据</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="section-caption">面向年报、季报 PDF 的经营数据结构化流水线。高精度模式只发送疑似目标表格文本，不上传整份 PDF。</div>',
        unsafe_allow_html=True,
    )
    st.markdown(
        '<div class="guide">推荐正式批量生产使用“高精度”；只有做速度测试或初筛时才用“快速”。</div>',
        unsafe_allow_html=True,
    )

    report_type_map = {"年报": "annual", "一季报": "q1", "半年报": "half", "三季报": "q3"}
    precision_map = {"快速": "fast", "MiniMax增强": "balanced", "高精度": "high"}

    step1, step2 = st.columns([1.1, 1])
    with step1:
        st.markdown('<div class="section-title">1. 选择 PDF</div>', unsafe_allow_html=True)
        input_mode = st.radio("输入方式", ["填写文件夹路径", "上传PDF文件"], index=0, horizontal=True)
        pdf_dir_text = st.text_input("PDF 文件夹路径", value=str(DEFAULT_REPORT_DIR), disabled=input_mode != "填写文件夹路径")
        uploaded_files = st.file_uploader(
            "选择或拖入 PDF",
            type=["pdf"],
            accept_multiple_files=True,
            disabled=input_mode != "上传PDF文件",
        )
    with step2:
        st.markdown('<div class="section-title">2. 设置报告信息</div>', unsafe_allow_html=True)
        year = st.text_input("报告年度", value="2025", key="pdf_year")
        report_type_label = st.selectbox("报告类型", ["年报", "一季报", "半年报", "三季报"], index=0, key="pdf_report_type")
        if "pdf_task_name" not in st.session_state:
            st.session_state["pdf_task_name"] = f"{year}_{report_type_label}_{datetime.now().strftime('%Y%m%d_%H%M')}"
        task_name = st.text_input(
            "任务名称/批次名称",
            key="pdf_task_name",
            help="用于区分不同批次的输出文件夹。中断续跑时保持这个名称不变。",
        )
        precision_label = st.selectbox(
            "提取模式",
            ["快速", "MiniMax增强", "高精度"],
            index=2,
            key="pdf_precision",
            help="高精度：规则抽取后让大模型复核目标表，完整性最好。MiniMax增强：只补规则没抽出的目标表。快速：完全本地。",
        )

    with st.expander("高级设置", expanded=False):
        current_llm = get_llm_config()
        provider_label = st.selectbox(
            "大模型供应商",
            ["MiniMax", "Kimi"],
            index=1 if current_llm.provider == "kimi" else 0,
            help="快速模式不会调用大模型；MiniMax增强/高精度会按这里的配置调用。",
        )
        provider = "kimi" if provider_label == "Kimi" else "minimax"
        default_model = "kimi-k2.6" if provider == "kimi" else "MiniMax-M2.7-highspeed"
        model_value = current_llm.model if current_llm.provider == provider else default_model
        model_input = st.text_input("模型名", value=model_value)
        api_key_input = st.text_input("API Key", value="", type="password", help="留空则不修改已有 key。key 只保存在本机 .env。")
        save_llm = st.button("保存大模型配置", use_container_width=True)
        if save_llm:
            values = {"LLM_PROVIDER": provider}
            if provider == "kimi":
                values.update(
                    {
                        "KIMI_MODEL": model_input,
                        "KIMI_BASE_URL": "https://api.moonshot.ai/v1",
                    }
                )
                if api_key_input.strip():
                    values["KIMI_API_KEY"] = api_key_input.strip()
            else:
                values.update(
                    {
                        "MINIMAX_MODEL": model_input,
                        "MINIMAX_BASE_URL": "https://api.minimax.io/v1",
                        "MINIMAX_ENDPOINT_MODE": "text",
                    }
                )
                if api_key_input.strip():
                    values["MINIMAX_API_KEY"] = api_key_input.strip()
            update_env(values)
            st.success(f"已保存 {provider_label} 配置。")

        default_max_llm = 12 if precision_label == "高精度" else 6
        max_llm = st.number_input(
            "每份 PDF 最多调用大模型表数",
            min_value=0,
            max_value=30,
            value=default_max_llm,
            step=1,
            help="追求完整性时建议 8-12。复杂年报可提高到 20；系统只会发送疑似目标表，不会发送整份 PDF。",
        )
        resume_pdf = st.checkbox(
            "断点续跑",
            value=True,
            help="建议保持开启。中断后重新运行同一个输出文件夹，会跳过已经完成的 PDF。",
        )
        export_interval = st.number_input(
            "运行中每隔多少份刷新一次 CSV",
            min_value=1,
            max_value=100,
            value=10,
            step=1,
            help="不影响断点续跑。数值越小，运行中越常刷新汇总表；数值越大，运行速度略好。",
        )
        use_custom_out_dir = st.checkbox("自定义输出文件夹", value=False)
        suggested_out_dir = ROOT / "data" / "product_metrics" / safe_folder_name(task_name)
        if use_custom_out_dir:
            out_dir_text = st.text_input("输出文件夹", value=str(suggested_out_dir), key="pdf_out_dir")
        else:
            out_dir_text = str(suggested_out_dir)
            st.markdown(f'<div class="path-box">输出文件夹：<code>{out_dir_text}</code></div>', unsafe_allow_html=True)
        show_events = st.checkbox("显示实时事件", value=True)
        st.caption("输出文件夹可保持默认。普通用户主要改 PDF 文件夹、年份、报告类型和任务名称。")
        check_llm = st.button("检查大模型连接", use_container_width=True)
        if check_llm:
            command = [sys.executable, "run_extract.py", "--check-llm", "--year", "2025", "--report-type", "annual"]
            returncode, output = run_subprocess(command)
            if returncode == 0:
                st.success("大模型连接正常。")
            else:
                st.warning("大模型连接未通过。快速模式不受影响。")
            st.text_area("检查结果", output, height=220)

    if input_mode == "上传PDF文件":
        pdf_dir = UPLOAD_ROOT / f"{year}_{report_type_map[report_type_label]}"
    else:
        pdf_dir = Path(pdf_dir_text).expanduser()
    out_dir = Path(out_dir_text).expanduser()
    if not pdf_dir.is_absolute():
        pdf_dir = ROOT / pdf_dir
    if not out_dir.is_absolute():
        out_dir = ROOT / out_dir

    if input_mode == "上传PDF文件" and uploaded_files:
        if pdf_dir.exists():
            shutil.rmtree(pdf_dir)
        pdf_dir.mkdir(parents=True, exist_ok=True)
        for uploaded in uploaded_files:
            target = pdf_dir / uploaded.name
            target.write_bytes(uploaded.getbuffer())

    pdf_count = len(uploaded_files or []) if input_mode == "上传PDF文件" else count_pdfs(pdf_dir)

    col1, col2, col3 = st.columns(3)
    col1.metric("PDF 数量", pdf_count)
    col2.metric("报告年度", year)
    col3.metric("模式", precision_label)

    if input_mode == "上传PDF文件" and not uploaded_files:
        st.warning("请先选择或拖入 PDF 文件。")
    elif not pdf_dir.exists():
        st.warning("PDF 文件夹不存在。请先创建目录并放入 PDF。")
    elif pdf_count == 0:
        st.warning("PDF 文件夹中没有 PDF 文件。")
    else:
        st.success("PDF 文件夹已就绪。")

    mode_help = {
        "快速": "不调用大模型，只适合初筛或速度测试。",
        "MiniMax增强": "规则先抽，规则没抽出的目标表再调用大模型。",
        "高精度": "目标表会让大模型复核，完整性最好，适合正式生产。",
    }
    st.markdown(f'<p class="small-muted">当前模式：{mode_help[precision_label]}</p>', unsafe_allow_html=True)

    run_clicked = st.button("开始提取 PDF 数据", type="primary", use_container_width=True, disabled=pdf_count == 0)

    if run_clicked:
        progress_bar = st.progress(0, text="准备开始")
        metrics_box = st.empty()
        events_box = st.empty()
        recent_events: list[str] = []

        def on_progress(event: dict) -> None:
            pdf_index = int(event.get("pdf_index") or 0)
            pdf_total = int(event.get("pdf_total") or max(pdf_count, 1))
            table_index = int(event.get("table_index") or 0)
            candidate_total = int(event.get("candidate_total") or 0)
            if candidate_total and table_index:
                fraction = ((pdf_index - 1) + table_index / candidate_total) / max(pdf_total, 1)
            else:
                fraction = (pdf_index - 1) / max(pdf_total, 1)
            if event.get("event") == "pdf_done":
                fraction = pdf_index / max(pdf_total, 1)
            if event.get("event") == "done":
                fraction = 1.0

            pdf_name = event.get("pdf_name", "")
            kind = event.get("kind", "")
            page = event.get("page", "")
            text = f"PDF {pdf_index}/{pdf_total}"
            if candidate_total:
                text += f" | 表格 {table_index}/{candidate_total}"
            if pdf_name:
                text += f" | {pdf_name}"
            progress_bar.progress(min(max(fraction, 0.0), 1.0), text=text)

            metrics_box.empty()
            with metrics_box.container():
                m1, m2, m3, m4 = st.columns(4)
                m1.metric("当前 PDF", f"{pdf_index}/{pdf_total}")
                m2.metric("候选表", f"{table_index}/{candidate_total}" if candidate_total else "-")
                m3.metric("大模型调用", event.get("llm_calls", 0))
                skipped = int(event.get("skipped") or 0)
                m4.metric("已抽指标", event.get("records", 0), delta=f"已续跑跳过 {skipped}" if skipped else None)

            status = event.get("event", "")
            message = f"{status}: {pdf_name}"
            if kind:
                message += f" | {kind}"
            if page:
                message += f" | PDF页码 {page}"
            recent_events.append(message)
            del recent_events[:-10]
            if show_events:
                events_box.text_area("最近事件", "\n".join(recent_events), height=180)

        with st.status("正在提取", expanded=True) as status:
            st.write(f"输入目录：`{pdf_dir}`")
            st.write(f"输出目录：`{out_dir}`")
            try:
                pdf_total, candidate_total, record_total, llm_total = run_pipeline(
                    pdf_inputs=[str(pdf_dir)],
                    year=year,
                    report_type=report_type_map[report_type_label],
                    out_dir=out_dir,
                    use_llm=precision_map[precision_label] != "fast",
                    max_llm_tables_per_pdf=int(max_llm),
                    precision=precision_map[precision_label],
                    verbose=False,
                    resume=resume_pdf,
                    export_interval=int(export_interval),
                    progress_callback=on_progress,
                )
            except Exception as exc:
                status.update(label="提取失败", state="error")
                st.exception(exc)
            else:
                progress_bar.progress(1.0, text="提取完成")
                status.update(label="提取完成", state="complete")
                st.success(
                    f"完成：PDF {pdf_total} 个，候选表 {candidate_total} 个，大模型调用 {llm_total} 次，指标 {record_total} 条。"
                )

    st.divider()
    st.markdown('<div class="section-title">结果</div>', unsafe_allow_html=True)
    st.markdown(f'<div class="path-box">输出文件夹：<code>{out_dir}</code></div>', unsafe_allow_html=True)

    summary = read_summary(out_dir)
    if summary:
        c1, c2, c3 = st.columns(3)
        c1.metric("指标明细", summary.get("metric_records", 0))
        c2.metric("汇总行数", summary.get("wide_rows", 0))
        c3.metric("复核候选", summary.get("review_rows", 0))

    download_cols = st.columns(3)
    with download_cols[0]:
        file_download("下载中文汇总表（推荐）", out_dir / "analysis_summary_cn.csv")
    with download_cols[1]:
        file_download("下载中文指标明细", out_dir / "metric_details_cn.csv")
    with download_cols[2]:
        file_download("下载复核候选表", out_dir / "review.csv")
    download_cols_2 = st.columns(2)
    with download_cols_2[0]:
        file_download("下载候选表报告", out_dir / "candidate_report_cn.csv")
    with download_cols_2[1]:
        file_download("下载人工修正模板", out_dir / "manual_correction_template.csv")

    st.markdown(
        '<div class="download-note">推荐先看 analysis_summary_cn.csv；如果怀疑有漏抽，再看 candidate_report_cn.csv 和 review.csv。</div>',
        unsafe_allow_html=True,
    )

    preview_path = out_dir / "analysis_summary_cn.csv"
    if preview_path.exists():
        st.markdown('<div class="section-title">中文汇总表预览</div>', unsafe_allow_html=True)
        try:
            import pandas as pd

            st.dataframe(pd.read_csv(preview_path), use_container_width=True)
        except Exception as exc:
            st.info(f"预览失败，但文件已生成：{exc}")

with financial_tab:
    st.markdown('<div class="section-title">A股三大财报采集</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="section-caption">通过 AkShare 采集 A 股结构化资产负债表、利润表、现金流量表。不包含年报 PDF 附注和经营数据。</div>',
        unsafe_allow_html=True,
    )
    st.markdown(
        '<div class="guide">推荐先填 1-2 个小样本股票代码测试。确认没问题后，清空小样本代码再跑全 A 股。</div>',
        unsafe_allow_html=True,
    )

    fin_period_map = {"年报": "annual", "一季报": "q1", "半年报": "half", "三季报": "q3"}

    fin_col1, fin_col2 = st.columns(2)
    with fin_col1:
        fin_year = st.text_input("会计年度", value="2025", key="fin_year")
        fin_period_label = st.selectbox("报告期", ["年报", "一季报", "半年报", "三季报"], index=0, key="fin_period")
    with fin_col2:
        sample_codes = st.text_input("小样本股票代码，可空；用空格分隔", value="", help="例如：600519 000001。为空时采集全 A 股。")
        workers = st.number_input("并发数", min_value=1, max_value=8, value=4, step=1)

    fin_period = fin_period_map[fin_period_label]

    with st.expander("高级设置", expanded=False):
        fin_out_dir_text = st.text_input(
            "输出文件夹",
            value=str(ROOT / "data" / f"a_share_financials_{fin_year}_{fin_period}"),
            key="fin_out_dir",
        )
        resume = st.checkbox("断点续跑", value=True)
        csv_only = st.checkbox("只输出 CSV", value=False)
        finalize_only = st.checkbox("只重新生成最终表，不下载", value=False)

    fin_out_dir = Path(fin_out_dir_text).expanduser()
    if not fin_out_dir.is_absolute():
        fin_out_dir = ROOT / fin_out_dir

    fin_run = st.button("开始采集三大财报", type="primary", use_container_width=True)
    if fin_run:
        command = [
            sys.executable,
            "collect_a_share_2025_financials.py",
            "--year",
            str(fin_year),
            "--period",
            fin_period,
            "--workers",
            str(workers),
            "--out-dir",
            str(fin_out_dir),
        ]
        if resume:
            command.append("--resume")
        if csv_only:
            command.append("--csv-only")
        if finalize_only:
            command.append("--finalize-only")
        codes = [code.strip() for code in sample_codes.split() if code.strip()]
        if codes:
            command.append("--codes")
            command.extend(codes)

        with st.status("正在采集三大财报", expanded=True) as status:
            st.code(" ".join(command), language="bash")
            returncode, output = run_subprocess(command)
            st.text_area("运行日志", output, height=320)
            if returncode in {0, 2}:
                status.update(label="采集完成", state="complete")
            else:
                status.update(label="采集失败", state="error")

    st.divider()
    st.markdown('<div class="section-title">财报采集结果</div>', unsafe_allow_html=True)
    st.markdown(f'<div class="path-box">输出文件夹：<code>{fin_out_dir}</code></div>', unsafe_allow_html=True)
    fin_cols = st.columns(3)
    with fin_cols[0]:
        file_download("下载资产负债表", fin_out_dir / f"{fin_year}_{fin_period}_balance.csv")
    with fin_cols[1]:
        file_download("下载利润表", fin_out_dir / f"{fin_year}_{fin_period}_income.csv")
    with fin_cols[2]:
        file_download("下载现金流量表", fin_out_dir / f"{fin_year}_{fin_period}_cashflow.csv")

    fin_preview = fin_out_dir / f"{fin_year}_{fin_period}_income.csv"
    if fin_preview.exists():
        st.markdown('<div class="section-title">利润表预览</div>', unsafe_allow_html=True)
        try:
            import pandas as pd

            st.dataframe(pd.read_csv(fin_preview, nrows=50), use_container_width=True)
        except Exception as exc:
            st.info(f"预览失败，但文件已生成：{exc}")
