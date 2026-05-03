from __future__ import annotations

import argparse
import html
from datetime import datetime
from pathlib import Path

from services.runtime import RunStore


def pct(value: float) -> str:
    return f"{value * 100:.1f}%"


def render_table_rows(rows: list[dict[str, object]], columns: list[str]) -> str:
    if not rows:
        return '<tr><td colspan="%d">暂无数据</td></tr>' % len(columns)
    html_rows = []
    for row in rows:
        cells = "".join(
            f"<td>{html.escape(str(row.get(col, '')))}</td>"
            for col in columns
        )
        html_rows.append(f"<tr>{cells}</tr>")
    return "\n".join(html_rows)


def build_dashboard(db_path: Path, output_html: Path) -> Path:
    store = RunStore(db_path)
    metrics = store.get_global_metrics()
    runs = store.list_recent_runs(limit=20)
    dist = store.list_exception_distribution(limit=20)
    open_exceptions = store.list_exceptions(status="open", limit=20)

    dist_rows = [
        {
            "exception_type": row["exception_type"],
            "case_count": row["case_count"],
        }
        for row in dist
    ]

    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    html_content = f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>应付自动化看板</title>
  <style>
    :root {{
      --bg: #f3f6f9;
      --panel: #ffffff;
      --line: #d6dde6;
      --text: #1f2a37;
      --muted: #526170;
      --accent: #0f766e;
      --warn: #b45309;
      --danger: #b91c1c;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: "Segoe UI", Arial, sans-serif;
      color: var(--text);
      background: linear-gradient(180deg, #edf2f7, #f8fafc);
      padding: 18px;
    }}
    h1, h2 {{ margin: 0 0 10px; }}
    .meta {{ color: var(--muted); margin-bottom: 14px; }}
    .cards {{
      display: grid;
      grid-template-columns: repeat(5, minmax(0, 1fr));
      gap: 10px;
      margin-bottom: 14px;
    }}
    .card {{
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 12px;
    }}
    .k {{ color: var(--muted); font-size: 12px; }}
    .v {{ font-size: 22px; font-weight: 700; margin-top: 4px; }}
    .sections {{
      display: grid;
      grid-template-columns: 1.2fr 1fr;
      gap: 12px;
    }}
    .panel {{
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 12px;
      overflow: auto;
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
      font-size: 13px;
    }}
    th, td {{
      border-bottom: 1px solid var(--line);
      text-align: left;
      padding: 7px 6px;
      vertical-align: top;
    }}
    th {{
      color: var(--muted);
      font-weight: 600;
      white-space: nowrap;
    }}
    .badge-ok {{ color: var(--accent); font-weight: 600; }}
    .badge-warn {{ color: var(--warn); font-weight: 600; }}
    .badge-danger {{ color: var(--danger); font-weight: 600; }}
    @media (max-width: 1100px) {{
      .cards {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
      .sections {{ grid-template-columns: 1fr; }}
    }}
  </style>
</head>
<body>
  <h1>应付自动化看板</h1>
  <div class="meta">生成时间：{html.escape(generated_at)} | 数据库：{html.escape(str(db_path.resolve()))}</div>

  <section class="cards">
    <div class="card"><div class="k">总处理量</div><div class="v">{metrics["total_cases"]}</div></div>
    <div class="card"><div class="k">自动入账</div><div class="v badge-ok">{metrics["auto_post_cases"]}</div></div>
    <div class="card"><div class="k">人工复核</div><div class="v badge-warn">{metrics["manual_review_cases"]}</div></div>
    <div class="card"><div class="k">拒绝入账</div><div class="v badge-danger">{metrics["reject_cases"]}</div></div>
    <div class="card"><div class="k">平均耗时</div><div class="v">{metrics["avg_duration_ms"]} ms</div></div>
  </section>

  <section class="cards">
    <div class="card"><div class="k">自动化率</div><div class="v">{pct(float(metrics["automation_rate"]))}</div></div>
    <div class="card"><div class="k">异常率</div><div class="v">{pct(float(metrics["exception_rate"]))}</div></div>
  </section>

  <section class="sections">
    <div class="panel">
      <h2>最近运行批次</h2>
      <table>
        <thead>
          <tr>
            <th>运行ID</th>
            <th>来源批次</th>
            <th>总量</th>
            <th>自动</th>
            <th>人工</th>
            <th>拒绝</th>
            <th>平均耗时(ms)</th>
            <th>更新时间</th>
          </tr>
        </thead>
        <tbody>
          {render_table_rows(runs, ["run_id", "source_batch", "total_cases", "auto_post_cases", "manual_review_cases", "reject_cases", "avg_duration_ms", "updated_at"])}
        </tbody>
      </table>
    </div>

    <div class="panel">
      <h2>异常分布</h2>
      <table>
        <thead>
          <tr>
            <th>异常类型</th>
            <th>数量</th>
          </tr>
        </thead>
        <tbody>
          {render_table_rows(dist_rows, ["exception_type", "case_count"])}
        </tbody>
      </table>
    </div>
  </section>

  <section class="panel" style="margin-top: 12px;">
    <h2>待处理异常队列</h2>
    <table>
      <thead>
        <tr>
          <th>运行ID</th>
          <th>样本ID</th>
          <th>发票号</th>
          <th>异常类型</th>
          <th>风险等级</th>
          <th>原因</th>
          <th>创建时间</th>
        </tr>
      </thead>
      <tbody>
        {render_table_rows(open_exceptions, ["run_id", "sample_id", "invoice_no", "exception_type", "risk_level", "reason", "created_at"])}
      </tbody>
    </table>
  </section>
</body>
</html>
"""

    output_html.parent.mkdir(parents=True, exist_ok=True)
    output_html.write_text(html_content, encoding="utf-8")
    return output_html


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build static dashboard from run_logs.db")
    parser.add_argument("--db-path", default="data/processed/run_logs.db", help="SQLite database path.")
    parser.add_argument("--output-html", default="dashboards/ap_dashboard.html", help="Output html path.")
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    out = build_dashboard(db_path=Path(args.db_path), output_html=Path(args.output_html))
    print(f"Dashboard generated: {out.resolve()}")
