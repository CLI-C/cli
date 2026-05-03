from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path

from services.runtime import RunStore


def export_queue(db_path: Path, output_dir: Path, status: str = "open", limit: int = 100000) -> Path:
    store = RunStore(db_path)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_path = output_dir / f"exception_queue_{status}_{ts}.csv"
    return store.export_exceptions_csv(output_path=output_path, status=status, limit=limit)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Export exception queue from SQLite to CSV.")
    parser.add_argument("--db-path", default="data/processed/run_logs.db", help="SQLite database path.")
    parser.add_argument("--output-dir", default="data/exception", help="CSV output directory.")
    parser.add_argument("--status", default="open", help="Queue status filter.")
    parser.add_argument("--limit", default=100000, type=int, help="Max rows to export.")
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    out = export_queue(
        db_path=Path(args.db_path),
        output_dir=Path(args.output_dir),
        status=args.status,
        limit=args.limit,
    )
    print(f"Exception queue exported: {out.resolve()}")

