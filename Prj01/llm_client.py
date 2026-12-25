"""OpenAI 兼容 LLM 客户端：支持重试、超时、用量日志。"""
from __future__ import annotations

import time
from datetime import datetime

from openai import OpenAI


class LLMClient:
    """OpenAI 兼容 chat 客户端。"""

    def __init__(
        self,
        api_key: str,
        base_url: str,
        model: str,
        max_retries: int = 3,
        timeout: int = 60,
    ):
        if not api_key:
            raise ValueError("LLM_API_KEY 未设置")
        self.api_key = api_key
        self.base_url = base_url
        self.model = model
        self.max_retries = max_retries
        self.timeout = timeout
        self.client = OpenAI(api_key=api_key, base_url=base_url)
        self.logs: list[dict] = []

    def chat(
        self,
        messages: list[dict],
        temperature: float = 0.3,
        max_tokens: int = 2500,
    ) -> tuple[str, dict]:
        """调用 chat completions，带指数退避重试。返回 (content, usage)。"""
        delays = [2, 4, 8]
        last_err: Exception | None = None

        for attempt in range(self.max_retries + 1):
            try:
                resp = self.client.chat.completions.create(
                    model=self.model,
                    messages=messages,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    timeout=self.timeout,
                )
                content = ""
                try:
                    content = resp.choices[0].message.content or ""
                except Exception:
                    content = ""
                usage = {
                    "prompt_tokens": 0,
                    "completion_tokens": 0,
                }
                try:
                    if resp.usage is not None:
                        usage["prompt_tokens"] = int(resp.usage.prompt_tokens or 0)
                        usage["completion_tokens"] = int(
                            resp.usage.completion_tokens or 0
                        )
                except Exception:
                    pass

                self.logs.append(
                    {
                        "time": datetime.now().isoformat(),
                        "model": self.model,
                        "messages_count": len(messages),
                        "usage": usage,
                    }
                )
                return content, usage
            except Exception as e:
                last_err = e
                if attempt < self.max_retries:
                    delay = delays[attempt] if attempt < len(delays) else delays[-1]
                    print(
                        f"  [LLM] 调用失败（第 {attempt+1}/{self.max_retries} 次重试），"
                        f"{delay} 秒后重试: {e}"
                    )
                    time.sleep(delay)
                else:
                    print(f"  [LLM] 重试耗尽，最后一次错误: {e}")

        raise last_err if last_err else RuntimeError("LLM 调用失败（未知错误）")