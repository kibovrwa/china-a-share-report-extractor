from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def load_dotenv(path: Path = Path(".env")) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def clean_api_key(value: str) -> str:
    value = value.strip().strip('"').strip("'")
    if " #" in value:
        value = value.split(" #", 1)[0].strip()
    if value.lower().startswith("bearer "):
        value = value[7:].strip()
    return value


@dataclass
class LLMConfig:
    enabled: bool
    provider: str
    api_key: str
    base_url: str
    model: str
    endpoint_mode: str
    temperature: float
    max_retries: int
    cache_dir: str

    @property
    def usable(self) -> bool:
        return self.enabled and self.provider in {"minimax", "kimi"} and bool(self.api_key)


def get_llm_config() -> LLMConfig:
    load_dotenv()
    enabled = os.getenv("LLM_ENABLED", "true").lower() in {"1", "true", "yes", "on"}
    provider = os.getenv("LLM_PROVIDER", "minimax").lower()
    if provider == "kimi":
        api_key = clean_api_key(os.getenv("KIMI_API_KEY", ""))
        base_url = os.getenv("KIMI_BASE_URL", "https://api.moonshot.ai/v1").rstrip("/")
        model = os.getenv("KIMI_MODEL", "kimi-k2.6")
        endpoint_mode = "openai"
    else:
        provider = "minimax"
        api_key = clean_api_key(os.getenv("MINIMAX_API_KEY", ""))
        base_url = os.getenv("MINIMAX_BASE_URL", "https://api.minimax.io/v1").rstrip("/")
        model = os.getenv("MINIMAX_MODEL", "MiniMax-M2.7-highspeed")
        endpoint_mode = os.getenv("MINIMAX_ENDPOINT_MODE", "text").lower()
    return LLMConfig(
        enabled=enabled,
        provider=provider,
        api_key=api_key,
        base_url=base_url,
        model=model,
        endpoint_mode=endpoint_mode,
        temperature=float(os.getenv("LLM_TEMPERATURE", "0")),
        max_retries=int(os.getenv("LLM_MAX_RETRIES", "3")),
        cache_dir=os.getenv("LLM_CACHE_DIR", "data/product_metrics/_llm_cache"),
    )


def load_product_taxonomy(path: Path = Path("product_taxonomy.csv")) -> dict[str, str]:
    if not path.exists():
        return {}
    import csv

    mapping: dict[str, str] = {}
    with path.open(encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file):
            pattern = (row.get("product_raw_pattern") or "").strip()
            standard = (row.get("product_standard_name") or "").strip()
            if pattern and standard:
                mapping[pattern] = standard
    return mapping


def load_company_mapping(path: Path = Path("company_mapping.csv")) -> tuple[dict[str, str], dict[str, tuple[str, str]]]:
    if not path.exists():
        return {}, {}
    import csv

    by_code: dict[str, str] = {}
    by_alias: dict[str, tuple[str, str]] = {}
    with path.open(encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file):
            code = (row.get("stock_code") or "").strip()
            name = (row.get("company_name") or "").strip()
            if not code or not name:
                continue
            by_code[code] = name
            aliases = [name]
            aliases.extend((row.get("aliases") or "").replace("；", ";").split(";"))
            for alias in aliases:
                alias = alias.strip()
                if alias:
                    by_alias[alias] = (code, name)
    return by_code, by_alias
