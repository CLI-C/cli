from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path


def wait_for_server(base_url: str, timeout: float = 10.0) -> None:
    deadline = time.time() + timeout
    last_error: Exception | None = None
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(base_url + "/", timeout=1) as resp:
                if resp.status == 200:
                    return
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            time.sleep(0.2)
    raise RuntimeError(f"server did not start: {last_error}")


def build_multipart(files: dict[str, bytes]) -> tuple[bytes, str]:
    boundary = "----codex-demo-boundary"
    chunks: list[bytes] = []
    for filename, content in files.items():
        chunks.append(f"--{boundary}\r\n".encode())
        chunks.append(
            (
                'Content-Disposition: form-data; name="files"; '
                f'filename="{filename}"\r\n'
                "Content-Type: text/csv\r\n\r\n"
            ).encode()
        )
        chunks.append(content)
        chunks.append(b"\r\n")
    chunks.append(f"--{boundary}--\r\n".encode())
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def post(base_url: str, path: str, body: bytes = b"", content_type: str | None = None) -> bytes:
    headers = {}
    if content_type:
        headers["Content-Type"] = content_type
    req = urllib.request.Request(base_url + path, data=body, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=10) as resp:
        if resp.status != 200:
            raise RuntimeError(f"POST {path} returned HTTP {resp.status}")
        return resp.read()


def get_json(base_url: str, path: str) -> dict:
    with urllib.request.urlopen(base_url + path, timeout=10) as resp:
        if resp.status != 200:
            raise RuntimeError(f"GET {path} returned HTTP {resp.status}")
        return json.loads(resp.read().decode("utf-8"))


def run_smoke(root: Path, port: int, use_llm: bool) -> dict:
    base_url = f"http://127.0.0.1:{port}"
    python_exe = root / ".venv" / "Scripts" / "python.exe"
    if not python_exe.exists():
        python_exe = Path(sys.executable)

    log_dir = root / "logs"
    log_dir.mkdir(exist_ok=True)
    stdout = (log_dir / "recon_demo_stdout.log").open("wb")
    stderr = (log_dir / "recon_demo_stderr.log").open("wb")
    env = None
    if not use_llm:
        env = {**dict(os.environ), "DEEPSEEK_ENABLE_LLM": "0"}

    proc = subprocess.Popen(
        [
            str(python_exe),
            "-c",
            f"from services.api.recon_server import run_server; run_server(port={port})",
        ],
        cwd=str(root),
        stdout=stdout,
        stderr=stderr,
        env=env,
    )

    try:
        wait_for_server(base_url)
        sample_dir = root / "data" / "recon_samples"
        files = {
            "orders.csv": (sample_dir / "orders.csv").read_bytes(),
            "payments.csv": (sample_dir / "payments.csv").read_bytes(),
            "logistics.csv": (sample_dir / "logistics.csv").read_bytes(),
        }
        payload, content_type = build_multipart(files)
        post(base_url, "/reconcile", payload, content_type)
        report = get_json(base_url, "/last-report")
        post(base_url, "/dispatch")
        tickets = get_json(base_url, "/last-tickets")

        if report.get("total_orders") != 4:
            raise AssertionError(f"expected 4 demo orders, got {report.get('total_orders')}")
        if tickets.get("ticket_total", 0) < 1:
            raise AssertionError("expected at least one demo ticket")
        if tickets.get("failed_total") != 0:
            raise AssertionError(f"expected no ticket failures, got {tickets.get('failed_total')}")

        first_ticket = tickets["tickets"][0]
        return {
            "server": base_url,
            "llm_enabled": use_llm,
            "agent_mode": tickets.get("agent_mode"),
            "total_orders": report.get("total_orders"),
            "decision_distribution": report.get("decision_distribution"),
            "exception_distribution": report.get("exception_distribution"),
            "automation_rate": report.get("automation_rate"),
            "ticket_total": tickets.get("ticket_total"),
            "failed_total": tickets.get("failed_total"),
            "retry_total": tickets.get("retry_total"),
            "first_ticket_source": first_ticket.get("agent_source"),
            "first_ticket_fallback_reason": first_ticket.get("fallback_reason"),
            "first_ticket_title": first_ticket.get("ticket_title"),
            "last_report": "data/processed/recon_latest.json",
            "last_tickets": "data/processed/recon_latest_tickets.json",
        }
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        stdout.close()
        stderr.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the ecommerce reconciliation demo smoke test.")
    parser.add_argument("--port", type=int, default=18030)
    parser.add_argument("--llm", action="store_true", help="Enable DeepSeek function-calling during ticket dispatch.")
    args = parser.parse_args()

    root = Path(__file__).resolve().parents[1]
    summary = run_smoke(root=root, port=args.port, use_llm=args.llm)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
