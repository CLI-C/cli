from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable


class DeepSeekClientError(RuntimeError):
    """Raised when the DeepSeek API cannot complete a tool-calling request."""


@dataclass(frozen=True)
class DeepSeekConfig:
    api_key: str
    base_url: str = "https://api.deepseek.com"
    model: str = "deepseek-v4-flash"
    timeout_seconds: float = 15.0


def load_dotenv(path: Path | str = ".env") -> None:
    env_path = Path(path)
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def deepseek_enabled() -> bool:
    load_dotenv()
    value = os.getenv("DEEPSEEK_ENABLE_LLM", "").strip().lower()
    return value in {"1", "true", "yes", "on"}


class DeepSeekClient:
    def __init__(self, config: DeepSeekConfig) -> None:
        self.config = config

    @classmethod
    def from_env(cls) -> "DeepSeekClient":
        load_dotenv()
        api_key = os.getenv("DEEPSEEK_API_KEY", "").strip()
        if not api_key:
            raise DeepSeekClientError("DEEPSEEK_API_KEY is not configured.")
        timeout_value = os.getenv("DEEPSEEK_TIMEOUT_SECONDS", "15").strip()
        try:
            timeout_seconds = float(timeout_value)
        except ValueError:
            timeout_seconds = 15.0
        return cls(
            DeepSeekConfig(
                api_key=api_key,
                base_url=os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com").rstrip("/"),
                model=os.getenv("DEEPSEEK_MODEL", "deepseek-v4-flash"),
                timeout_seconds=timeout_seconds,
            )
        )

    def run_tool_call(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        tool_name: str,
        execute_tool: Callable[[dict[str, Any]], dict[str, Any]],
    ) -> tuple[dict[str, Any], str | None]:
        first = self._chat_completion(
            {
                "model": self.config.model,
                "messages": messages,
                "tools": tools,
                "tool_choice": {"type": "function", "function": {"name": tool_name}},
                "temperature": 0.2,
                "max_tokens": 900,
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
                    "temperature": 0.2,
                    "max_tokens": 300,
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

    def _first_message(self, response: dict[str, Any]) -> dict[str, Any]:
        choices = response.get("choices") or []
        if not choices:
            raise DeepSeekClientError("DeepSeek API response did not include choices.")
        message = choices[0].get("message") if isinstance(choices[0], dict) else None
        if not isinstance(message, dict):
            raise DeepSeekClientError("DeepSeek API response did not include a message.")
        return message
