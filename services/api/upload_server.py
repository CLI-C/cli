from __future__ import annotations

import cgi
import json
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from services.pipeline.upload_analyzer import (
    analyze_invoice_payloads,
    parse_uploaded_file,
    save_analysis_json,
)


DEFAULT_DATASET_DIR = Path("data/synthetic/batch_20260429_133631")
LAST_REPORT_PATH = Path("data/processed/upload_analysis_latest.json")


def _html_page(
    message: str = "",
    report: dict | None = None,
    dataset_dir: str = str(DEFAULT_DATASET_DIR),
    file_stats: list[dict[str, Any]] | None = None,
    parse_errors: list[str] | None = None,
) -> str:
    stats_html = ""
    rows_html = ""
    file_rows_html = ""
    error_rows_html = ""
    file_stats = file_stats or []
    parse_errors = parse_errors or []
    if report:
        dist = report["decision_distribution"]
        stats_html = f"""
        <div class="stats">
          <div class="card"><div class="k">总票据数</div><div class="v">{report['total_invoices']}</div></div>
          <div class="card"><div class="k">自动入账</div><div class="v">{dist.get('auto_post', 0)}</div></div>
          <div class="card"><div class="k">人工复核</div><div class="v">{dist.get('manual_review', 0)}</div></div>
          <div class="card"><div class="k">拒绝入账</div><div class="v">{dist.get('reject', 0)}</div></div>
          <div class="card"><div class="k">自动化率</div><div class="v">{report['automation_rate'] * 100:.1f}%</div></div>
        </div>
        """
        for item in report["results"][:50]:
            inv = item["invoice"]
            rows_html += (
                "<tr>"
                f"<td>{inv['invoice_no']}</td>"
                f"<td>{inv['supplier_name']}</td>"
                f"<td>{item['decision']}</td>"
                f"<td>{item.get('exception_type') or '-'}</td>"
                f"<td>{item['reason']}</td>"
                "</tr>"
            )

    for fs in file_stats:
        file_rows_html += (
            "<tr>"
            f"<td>{fs.get('file_name', '-')}</td>"
            f"<td>{fs.get('parsed_count', 0)}</td>"
            f"<td>{fs.get('status', '-')}</td>"
            f"<td>{fs.get('note', '-')}</td>"
            "</tr>"
        )
    for err in parse_errors:
        error_rows_html += f"<li>{err}</li>"

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>票据上传分析</title>
  <style>
    :root {{
      --bg:#eef2f7;
      --panel:#ffffff;
      --line:#d7deea;
      --text:#1d2430;
      --muted:#5c6878;
      --accent:#0f766e;
      --warn:#b45309;
      --danger:#b91c1c;
    }}
    * {{ box-sizing:border-box; }}
    body {{ font-family:"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif; margin:0; background:linear-gradient(180deg,#edf3fb,#f8fbff); color:var(--text); }}
    .shell {{ max-width:1200px; margin:0 auto; padding:18px; }}
    .hero {{ display:flex; align-items:center; justify-content:space-between; gap:12px; margin-bottom:14px; }}
    .hero h1 {{ margin:0; font-size:24px; }}
    .hero .sub {{ color:var(--muted); font-size:13px; }}
    .panel {{ background:var(--panel); border:1px solid var(--line); border-radius:8px; padding:16px; margin-bottom:12px; }}
    .panel h2,.panel h3 {{ margin-top:0; }}
    .grid2 {{ display:grid; grid-template-columns: 1.2fr 1fr; gap:12px; }}
    .stats {{ display:grid; grid-template-columns: repeat(5, minmax(0,1fr)); gap:10px; margin-top:10px; }}
    .card {{ background:#fff; border:1px solid var(--line); border-radius:8px; padding:10px; }}
    .k {{ color:var(--muted); font-size:12px; }}
    .v {{ font-size:22px; font-weight:700; margin-top:4px; }}
    .v.ok {{ color:var(--accent); }}
    .v.warn {{ color:var(--warn); }}
    .v.err {{ color:var(--danger); }}
    table {{ width:100%; border-collapse:collapse; font-size:13px; }}
    th, td {{ border-bottom:1px solid var(--line); text-align:left; padding:8px 6px; vertical-align:top; }}
    th {{ color:var(--muted); }}
    .hint {{ color:var(--muted); font-size:12px; }}
    .msg {{ color:var(--accent); font-weight:600; }}
    .toolbar {{ display:flex; flex-wrap:wrap; gap:8px; align-items:center; }}
    input[type="text"] {{ height:34px; border:1px solid var(--line); border-radius:6px; padding:0 10px; min-width:380px; }}
    input[type="file"] {{ max-width:380px; }}
    button {{ height:34px; border:0; border-radius:6px; background:var(--accent); color:#fff; padding:0 14px; cursor:pointer; }}
    .link-btn {{ display:inline-flex; align-items:center; border:1px solid var(--line); background:#fff; color:var(--text); text-decoration:none; padding:7px 10px; border-radius:6px; }}
    .error-box {{ background:#fff7f7; border:1px solid #f3cccc; border-radius:8px; padding:10px; }}
    .error-box h4 {{ margin:0 0 6px; color:var(--danger); }}
    @media (max-width:1100px) {{
      .stats {{ grid-template-columns: repeat(2, minmax(0,1fr)); }}
      .grid2 {{ grid-template-columns: 1fr; }}
      input[type="text"] {{ min-width:0; width:100%; }}
    }}
  </style>
</head>
<body>
  <div class="shell">
  <div class="hero">
    <div>
      <h1>RPA + AI Agent 票据分析台</h1>
      <div class="sub">上传票据文件后自动完成规则校验、异常归因和统计输出</div>
    </div>
    <a class="link-btn" href="/last-report" target="_blank">下载最近报告(JSON)</a>
  </div>
  <div class="panel">
    <h2>上传并分析</h2>
    <p class="hint">支持 <code>.txt</code>（单票据）与 <code>.csv</code>（批量票据）。</p>
    <form method="post" enctype="multipart/form-data">
      <div class="toolbar">
        <input type="file" name="files" multiple />
        <input type="text" name="dataset_dir" value="{dataset_dir}" />
        <button type="submit">开始分析</button>
      </div>
    </form>
    <p class="msg">{message}</p>
  </div>
  {stats_html}
  <div class="grid2">
  <div class="panel">
    <h3>文件处理结果</h3>
    <table>
      <thead><tr><th>文件名</th><th>解析条数</th><th>状态</th><th>说明</th></tr></thead>
      <tbody>{file_rows_html}</tbody>
    </table>
  </div>
  <div class="panel">
    <h3>解析错误</h3>
    <div class="error-box">
      <h4>错误列表</h4>
      <ul>{error_rows_html}</ul>
    </div>
  </div>
  </div>
  <div class="panel">
    <h3>分析明细（最多展示50条）</h3>
    <table>
      <thead><tr><th>发票号</th><th>供应商</th><th>决策</th><th>异常类型</th><th>原因</th></tr></thead>
      <tbody>{rows_html}</tbody>
    </table>
  </div>
  </div>
</body>
</html>"""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/last-report":
            if not LAST_REPORT_PATH.exists():
                self.send_error(HTTPStatus.NOT_FOUND, "No report yet")
                return
            payload = LAST_REPORT_PATH.read_bytes()
            self.send_response(HTTPStatus.OK.value)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        if self.path != "/":
            self.send_error(HTTPStatus.NOT_FOUND, "Not found")
            return
        self._send_html(_html_page(dataset_dir=str(DEFAULT_DATASET_DIR)))

    def do_POST(self) -> None:  # noqa: N802
        if self.path != "/":
            self.send_error(HTTPStatus.NOT_FOUND, "Not found")
            return

        form = cgi.FieldStorage(
            fp=self.rfile,
            headers=self.headers,
            environ={"REQUEST_METHOD": "POST", "CONTENT_TYPE": self.headers["Content-Type"]},
        )
        file_fields = form["files"] if "files" in form else []
        if not isinstance(file_fields, list):
            file_fields = [file_fields]

        dataset_dir_raw = form.getvalue("dataset_dir", str(DEFAULT_DATASET_DIR))
        dataset_dir = Path(dataset_dir_raw)
        if not dataset_dir.exists():
            self._send_html(
                _html_page(
                    message=f"主数据目录不存在：{dataset_dir}",
                    dataset_dir=dataset_dir_raw,
                    file_stats=[],
                    parse_errors=["dataset_dir path not found"],
                )
            )
            return

        payloads = []
        file_stats: list[dict[str, Any]] = []
        parse_errors: list[str] = []
        for item in file_fields:
            if not getattr(item, "filename", None):
                continue
            content = item.file.read()
            try:
                parsed = parse_uploaded_file(item.filename, content)
                payloads.extend(parsed)
                file_stats.append(
                    {
                        "file_name": item.filename,
                        "parsed_count": len(parsed),
                        "status": "success",
                        "note": "ok",
                    }
                )
            except Exception as exc:  # noqa: BLE001
                parse_errors.append(f"{item.filename}: {exc}")
                file_stats.append(
                    {
                        "file_name": item.filename,
                        "parsed_count": 0,
                        "status": "failed",
                        "note": str(exc),
                    }
                )

        if not payloads:
            self._send_html(
                _html_page(
                    message="未检测到可解析文件，请上传 txt 或 csv 票据文件。",
                    dataset_dir=dataset_dir_raw,
                    file_stats=file_stats,
                    parse_errors=parse_errors,
                )
            )
            return

        report = analyze_invoice_payloads(payloads, dataset_dir=dataset_dir)
        report["source_files"] = file_stats
        report["parse_errors"] = parse_errors
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        output = save_analysis_json(report, Path(f"data/processed/upload_analysis_{ts}.json"))
        save_analysis_json(report, LAST_REPORT_PATH)
        self._send_html(
            _html_page(
                message=f"分析完成，结果已保存：{output}",
                report=report,
                dataset_dir=dataset_dir_raw,
                file_stats=file_stats,
                parse_errors=parse_errors,
            )
        )

    def _send_html(self, html: str) -> None:
        body = html.encode("utf-8")
        self.send_response(HTTPStatus.OK.value)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt: str, *args) -> None:  # noqa: ANN001
        return


def run_server(host: str = "127.0.0.1", port: int = 8020) -> None:
    with ThreadingHTTPServer((host, port), Handler) as server:
        print(f"Upload analyzer started: http://{host}:{port}")
        server.serve_forever()


if __name__ == "__main__":
    run_server()
