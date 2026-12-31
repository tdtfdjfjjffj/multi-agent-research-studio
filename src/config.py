"""应用配置与运行时模式管理（敏感 Key 仅驻留内存，不写入磁盘）."""

from __future__ import annotations

import os
from dataclasses import dataclass, field, asdict
from typing import Literal

ProviderMode = Literal["mock", "openai"]


@dataclass
class RuntimeConfig:
    """运行期可切换的配置对象."""

    provider: ProviderMode = "mock"
    api_base: str = field(
        default_factory=lambda: os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1")
    )
    api_key: str = field(default_factory=lambda: os.environ.get("OPENAI_API_KEY", ""))
    model: str = field(default_factory=lambda: os.environ.get("OPENAI_MODEL", "gpt-4o-mini"))
    max_revisions: int = 2
    quality_threshold: float = 0.84
    top_k_per_query: int = 3
    request_timeout: int = 60

    def __post_init__(self) -> None:
        env_provider = os.environ.get("MARS_PROVIDER", "").strip().lower()
        if env_provider in ("mock", "openai"):
            self.provider = env_provider  # type: ignore[assignment]
        elif self.api_key and env_provider == "":
            # 仅当显式指定 MARS_PROVIDER=openai 或通过界面切换时启用在线模式，
            # 默认仍保持离线可复现状态，避免意外发起外网计费请求。
            self.provider = "mock"

    def public_view(self) -> dict:
        """返回不含明文 API Key 的安全配置摘要."""
        data = asdict(self)
        data["has_api_key"] = bool(self.api_key.strip())
        if self.api_key:
            key = self.api_key.strip()
            data["api_key_masked"] = (
                f"{key[:4]}…{key[-4:]}" if len(key) > 10 else "****"
            )
        else:
            data["api_key_masked"] = ""
        data.pop("api_key", None)
        return data

    def update(self, payload: dict) -> None:
        """原地更新非空合法字段."""
        provider = str(payload.get("provider", self.provider)).strip().lower()
        if provider in ("mock", "openai"):
            self.provider = provider  # type: ignore[assignment]
        if "api_base" in payload and str(payload["api_base"]).strip():
            self.api_base = str(payload["api_base"]).strip().rstrip("/")
        if "api_key" in payload:
            new_key = str(payload["api_key"]).strip()
            # 前端传空字符串表示不覆盖已有内存 Key，传 clear_api_key=true 才会清空
            if new_key:
                self.api_key = new_key
        if payload.get("clear_api_key"):
            self.api_key = ""
        if "model" in payload and str(payload["model"]).strip():
            self.model = str(payload["model"]).strip()
        if "max_revisions" in payload:
            try:
                self.max_revisions = max(0, min(3, int(payload["max_revisions"])))
            except (TypeError, ValueError):
                pass
        if "quality_threshold" in payload:
            try:
                self.quality_threshold = max(0.5, min(0.98, float(payload["quality_threshold"])))
            except (TypeError, ValueError):
                pass
        if "top_k_per_query" in payload:
            try:
                self.top_k_per_query = max(2, min(6, int(payload["top_k_per_query"])))
            except (TypeError, ValueError):
                pass
