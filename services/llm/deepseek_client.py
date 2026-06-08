from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable

# NOTE: env loading is handled by services.core.config — do NOT add load_dotenv() here.


class DeepSeekClientError(RuntimeError):
    """Raised when the DeepSeek API cannot complete a tool-calling request."""


@dataclass(frozen=True)
class DeepSeekConfig:
    api_key: str
    base_url: str = "https://api.deepseek.com"
    model: str = "deepseek-v4-flash"
    timeout_seconds: float = 15.0


def deepseek_enabled() -> bool:
    from services.core.config import deepseek as ds_cfg
    return ds_cfg.enabled


class DeepSeekClient:
    def __init__(self, config: DeepSeekConfig) -> None:
        self.config = config

    @classmethod
    def from_env(cls) -> "DeepSeekClient":
        from services.core.config import deepseek as ds_cfg
        if not ds_cfg.api_key:
            raise DeepSeekClientError("DEEPSEEK_API_KEY is not configured.")
        return cls(
            DeepSeekConfig(
                api_key=ds_cfg.api_key,
                base_url=ds_cfg.base_url.rstrip("/"),
                model=ds_cfg.model,
                timeout_seconds=ds_cfg.timeout_seconds,
            )
        )

    def run_tool_call(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        tool_name: str,
        execute_tool: Callable[[dict[str, Any]], dict[str, Any]],
        *,
        max_tokens: int | None = None,
        temperature: float = 0.2,
        include_summary: bool = True,
        summary_max_tokens: int | None = None,
    ) -> tuple[dict[str, Any], str | None]:
        first_max_tokens = max_tokens if isinstance(max_tokens, int) and max_tokens > 0 else _env_int("DEEPSEEK_TOOL_MAX_TOKENS", 900)
        first = self._chat_completion(
            {
                "model": self.config.model,
                "messages": messages,
                "tools": tools,
                # Keep Function Calling enabled, but avoid forcing a strict
                # tool_choice mode that some DeepSeek model routes reject.
                "tool_choice": "auto",
                "temperature": temperature,
                "max_tokens": first_max_tokens,
            }
        )
        message = self._first_message(first)
        tool_calls = message.get("tool_calls") or []
        if not tool_calls:
            raise DeepSeekClientError("DeepSeek response did not include tool_calls.")

        tool_call = tool_calls[0]
        function = tool_call.get("function") or {}
        if function.get("name") != tool_name:
            raise DeepSeekClientError(f"Unexpected tool call: {function.get('name')}")

        try:
            arguments = json.loads(function.get("arguments") or "{}")
        except json.JSONDecodeError as exc:
            raise DeepSeekClientError("DeepSeek tool arguments were not valid JSON.") from exc
        if not isinstance(arguments, dict):
            raise DeepSeekClientError("DeepSeek tool arguments must be a JSON object.")

        tool_result = execute_tool(arguments)
        if not include_summary:
            return tool_result, None

        final_max_tokens = (
            summary_max_tokens
            if isinstance(summary_max_tokens, int) and summary_max_tokens > 0
            else _env_int("DEEPSEEK_SUMMARY_MAX_TOKENS", 300)
        )
        followup_messages = [
            *messages,
            message,
            {
                "role": "tool",
                "tool_call_id": tool_call.get("id"),
                "content": json.dumps(tool_result, ensure_ascii=False),
            },
        ]
        final_content: str | None = None
        try:
            final = self._chat_completion(
                {
                    "model": self.config.model,
                    "messages": followup_messages,
                    "temperature": temperature,
                    "max_tokens": final_max_tokens,
                }
            )
            final_message = self._first_message(final)
            content = final_message.get("content")
            final_content = content if isinstance(content, str) and content.strip() else None
        except DeepSeekClientError:
            final_content = None
        return tool_result, final_content

    def _chat_completion(self, payload: dict[str, Any]) -> dict[str, Any]:
        url = f"{self.config.base_url}/chat/completions"
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(
            url,
            data=data,
            method="POST",
            headers={
                "Authorization": f"Bearer {self.config.api_key}",
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=self.config.timeout_seconds) as response:
                body = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise DeepSeekClientError(f"DeepSeek API HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise DeepSeekClientError(f"DeepSeek API request failed: {exc.reason}") from exc
        except TimeoutError as exc:
            raise DeepSeekClientError("DeepSeek API request timed out.") from exc

        try:
            parsed = json.loads(body)
        except json.JSONDecodeError as exc:
            raise DeepSeekClientError("DeepSeek API returned invalid JSON.") from exc
        if not isinstance(parsed, dict):
            raise DeepSeekClientError("DeepSeek API response must be a JSON object.")
        return parsed

    def chat_completion(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str = "auto",
        max_tokens: int = 1000,
        temperature: float = 0.2,
    ) -> dict[str, Any]:
        """Low-level chat completion call. Used by the Agent core for multi-turn tool calling.

        Returns the raw API response dict (with choices, message, tool_calls, etc.).
        """
        payload: dict[str, Any] = {
            "model": self.config.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = tool_choice
        return self._chat_completion(payload)

    def _first_message(self, response: dict[str, Any]) -> dict[str, Any]:
        choices = response.get("choices") or []
        if not choices:
            raise DeepSeekClientError("DeepSeek API response did not include choices.")
        message = choices[0].get("message") if isinstance(choices[0], dict) else None
        if not isinstance(message, dict):
            raise DeepSeekClientError("DeepSeek API response did not include a message.")
        return message


def _env_int(name: str, default: int) -> int:
    value = os.getenv(name, "").strip()
    if not value:
        return default
    try:
        parsed = int(value)
    except ValueError:
        return default
    return parsed if parsed > 0 else default
