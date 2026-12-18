"""真实模型的配置入口。离线练习无需 .env。"""

import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import dotenv_values


ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


@dataclass(frozen=True)
class ModelConfig:
    model: str
    api_key: str = field(repr=False)
    base_url: str = field(repr=False)


def load_model_config() -> ModelConfig:
    """优先读进程环境，再读项目根目录的 .env。其他服务的变量留在文件里。"""
    local = dotenv_values(ENV_FILE, encoding="utf-8-sig")

    def read(*names: str) -> str:
        for source in (os.environ, local):
            for name in names:
                value = (source.get(name) or "").strip()
                if value:
                    return value
        return ""

    model = read("OPENAI_MODEL_ID", "OPENAI_MODEL")
    api_key = read("OPENAI_API_KEY")
    base_url = read("OPENAI_BASE_URL") or "https://api.openai.com/v1"
    if not api_key or not model:
        missing = []
        if not api_key:
            missing.append("OPENAI_API_KEY")
        if not model:
            missing.append("OPENAI_MODEL_ID（也支持 OPENAI_MODEL）")
        raise ValueError("请在环境变量或项目根目录 .env 中设置 " + "、".join(missing))

    parsed = urlsplit(base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("OPENAI_BASE_URL 需要包含 http:// 或 https:// 和服务地址")
    return ModelConfig(model=model, api_key=api_key, base_url=base_url.rstrip("/"))
