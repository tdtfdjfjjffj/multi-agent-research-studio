"""双模式大模型适配层：离线确定性仿真引擎 (Mock) + OpenAI 兼容在线接口."""

from __future__ import annotations

import hashlib
import json
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

from .config import RuntimeConfig


@dataclass
class LLMResponse:
    """统一的 LLM 调用返回值，记录真实或仿真 Token 统计."""

    content: str
    prompt_tokens: int
    completion_tokens: int
    latency_ms: float
    provider: str
    model: str
    is_mock: bool

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens


def estimate_tokens(text: str) -> int:
    """中英混合文本的轻量 Token 估算器（无需 tiktoken 依赖）."""
    if not text:
        return 0
    cjk_chars = len(re.findall(r"[\u4e00-\u9fff]", text))
    latin_words = len(re.findall(r"[A-Za-z0-9_]+", text))
    punct = max(0, len(text) - cjk_chars - sum(len(w) for w in re.findall(r"[A-Za-z0-9_]+", text)))
    return max(1, int(round(cjk_chars * 1.15 + latin_words * 1.3 + punct * 0.25)))


class OpenAICompatibleProvider:
    """使用标准库 urllib 调用任意 OpenAI 兼容 /chat/completions 端点."""

    def __init__(self, config: RuntimeConfig) -> None:
        self.config = config

    def chat(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.2,
        max_tokens: int = 1800,
    ) -> LLMResponse:
        if not self.config.api_key.strip() and "localhost" not in self.config.api_base and "127.0.0.1" not in self.config.api_base:
            raise RuntimeError(
                "在线模式未配置 API Key。请在右上角设置抽屉中填入兼容 OpenAI 的 API Key，或切换回离线仿真模式。"
            )
        base = self.config.api_base.rstrip("/")
        url = f"{base}/chat/completions"
        payload = {
            "model": self.config.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        headers = {
            "Content-Type": "application/json",
        }
        if self.config.api_key.strip():
            headers["Authorization"] = f"Bearer {self.config.api_key.strip()}"

        req = urllib.request.Request(
            url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        t0 = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=self.config.request_timeout) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:400]
            raise RuntimeError(f"模型 API 返回 HTTP {exc.code}：{detail}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"无法连接模型端点 {url}：{exc.reason}") from exc

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        choices = raw.get("choices") or []
        if not choices:
            raise RuntimeError("模型 API 返回结果中缺少 choices 字段。")
        content = choices[0].get("message", {}).get("content", "")
        usage = raw.get("usage") or {}
        p_tok = int(usage.get("prompt_tokens") or estimate_tokens(system_prompt + user_prompt))
        c_tok = int(usage.get("completion_tokens") or estimate_tokens(content))
        return LLMResponse(
            content=content,
            prompt_tokens=p_tok,
            completion_tokens=c_tok,
            latency_ms=round(elapsed_ms, 2),
            provider="openai",
            model=str(raw.get("model") or self.config.model),
            is_mock=False,
        )


def deterministic_jitter(seed: int, key: str, spread: float = 0.0) -> float:
    """确定性伪随机偏移，保证离线实验完全可复现."""
    digest = hashlib.sha256(f"{seed}:{key}".encode("utf-8")).digest()
    val = int.from_bytes(digest[:4], "big") / 0xFFFFFFFF  # [0, 1]
    return (val - 0.5) * 2.0 * spread


def build_mock_response(
    role: str,
    prompt_text: str,
    structured_payload: dict[str, Any],
    seed: int = 42,
    simulate_delay: bool = False,
) -> LLMResponse:
    """离线仿真响应构造器：输出真实结构化 JSON 与确定性 Token 统计."""
    content = json.dumps(structured_payload, ensure_ascii=False)
    p_tok = estimate_tokens(prompt_text)
    c_tok = estimate_tokens(content)
    # 仿真延迟基于角色与输出规模，仅在 Web 演示时可选 sleep 营造协作节奏
    base_ms = {"planner": 320.0, "researcher": 460.0, "writer": 580.0, "reviewer": 360.0, "single": 520.0}.get(role, 350.0)
    latency_ms = round(base_ms + c_tok * 0.42 + deterministic_jitter(seed, f"{role}:lat", 45.0), 2)
    if simulate_delay:
        time.sleep(max(0.18, min(0.85, latency_ms / 1100.0)))
    return LLMResponse(
        content=content,
        prompt_tokens=p_tok,
        completion_tokens=c_tok,
        latency_ms=latency_ms,
        provider="mock",
        model="mars-sim-engine-v1",
        is_mock=True,
    )
