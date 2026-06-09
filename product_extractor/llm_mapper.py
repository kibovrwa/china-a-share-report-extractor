from __future__ import annotations

import json
import hashlib
import time
from pathlib import Path
from typing import Any

import requests

from .config import LLMConfig
from .models import CandidateTable


SYSTEM_PROMPT = """你是上市公司年报/季报分产品经营数据抽取专家。
只抽分产品或产品经营维度的数据。不要抽分行业、分地区、销售模式，除非表格明确没有分产品而该行明显代表产品。
目标指标只包括 revenue, cost, gross_margin, revenue_yoy, cost_yoy, sales_volume, production_volume, inventory, capacity。
数字必须来自输入表格原文，不要计算、不要猜。没有披露就不要输出。
产品名称不标准时，product_raw_name 保留原文，product_standard_name 给出简短归一化名称。
返回严格 JSON，不要 Markdown。"""


def build_user_prompt(candidate: CandidateTable) -> str:
    return f"""请从下面候选表格中抽取分产品经营指标。

报告信息:
- stock_code: {candidate.report.stock_code}
- company_name: {candidate.report.company_name}
- report_year: {candidate.report.report_year}
- report_type: {candidate.report.report_type}
- page: {candidate.page}
- table_kind_hint: {candidate.table_kind_hint}

返回 JSON 格式:
{{
  "is_target_table": true,
  "table_type": "product_revenue_cost|product_volume_capacity|other",
  "confidence": 0.0,
  "reason": "判断理由",
  "rows": [
    {{
      "product_raw_name": "原文产品名",
      "product_standard_name": "标准产品名",
      "metrics": [
        {{"metric_name": "revenue", "value": "原文数字", "unit": "元", "evidence": "包含该数字的原文行"}},
        {{"metric_name": "cost", "value": "原文数字", "unit": "元", "evidence": "包含该数字的原文行"}}
      ]
    }}
  ]
}}

页面上下文:
{candidate.page_context[:1800]}

表格:
{candidate.table_text[:6000]}
"""


def extract_json(text: str) -> dict[str, Any]:
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        text = text.replace("json\n", "", 1)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start >= 0 and end > start:
            return json.loads(text[start : end + 1])
        raise


def extract_response_content(data: dict[str, Any]) -> str:
    choices = data.get("choices")
    if choices:
        message = choices[0].get("message") or {}
        content = message.get("content")
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts = []
            for item in content:
                if isinstance(item, dict):
                    parts.append(str(item.get("text") or item.get("content") or ""))
                else:
                    parts.append(str(item))
            return "".join(parts)

    for key in ("reply", "content", "output_text", "text"):
        value = data.get(key)
        if isinstance(value, str):
            return value

    output = data.get("output")
    if isinstance(output, dict):
        for key in ("text", "content"):
            value = output.get(key)
            if isinstance(value, str):
                return value

    raise KeyError("choices/reply/content")


class MiniMaxMapper:
    def __init__(self, config: LLMConfig):
        self.config = config

    def map_candidate(self, candidate: CandidateTable) -> dict[str, Any]:
        user_prompt = build_user_prompt(candidate)
        cache_payload = {
            "model": self.config.model,
            "system": SYSTEM_PROMPT,
            "user": user_prompt,
        }
        cache_key = hashlib.sha256(
            json.dumps(cache_payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()
        cache_path = Path(self.config.cache_dir) / f"{cache_key}.json"
        if cache_path.exists():
            return json.loads(cache_path.read_text(encoding="utf-8"))

        endpoint = "text/chatcompletion_v2" if self.config.endpoint_mode == "text" else "chat/completions"
        url = f"{self.config.base_url}/{endpoint}"
        payload = {
            "model": self.config.model,
            "temperature": self.config.temperature,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            "response_format": {"type": "json_object"},
        }
        headers = {
            "Authorization": f"Bearer {self.config.api_key}",
            "Content-Type": "application/json",
        }

        last_error: Exception | None = None
        for attempt in range(1, self.config.max_retries + 1):
            try:
                response = requests.post(url, headers=headers, json=payload, timeout=90)
                response.raise_for_status()
                data = response.json()
                content = extract_response_content(data)
                parsed = extract_json(content)
                cache_path.parent.mkdir(parents=True, exist_ok=True)
                cache_path.write_text(json.dumps(parsed, ensure_ascii=False, indent=2), encoding="utf-8")
                return parsed
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                time.sleep(min(2 * attempt, 8))
        raise RuntimeError(f"MiniMax mapping failed: {last_error}")
