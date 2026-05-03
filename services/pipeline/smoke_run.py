from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from services.pipeline.process_inbox_batch import process_batch


def limit_inbox(inbox_dir: Path, limit: int) -> Path:
    if limit <= 0:
        return inbox_dir
    limited_dir = inbox_dir.parent / f"{inbox_dir.name}_top{limit}"
    limited_dir.mkdir(parents=True, exist_ok=True)
    for path in sorted([p for p in inbox_dir.iterdir() if p.is_dir() and p.name.startswith("mail_")])[:limit]:
        target = limited_dir / path.name
        if not target.exists():
            target.mkdir(parents=True, exist_ok=True)
        for sub in path.iterdir():
            if sub.is_dir():
                sub_target = target / sub.name
                sub_target.mkdir(parents=True, exist_ok=True)
                for f in sub.iterdir():
                    (sub_target / f.name).write_bytes(f.read_bytes())
            else:
                (target / sub.name).write_bytes(sub.read_bytes())
    return limited_dir


def run_smoke(inbox_dir: Path, dataset_dir: Path, top_n: int) -> dict[str, object]:
    active_inbox = limit_inbox(inbox_dir, top_n)
    summary = process_batch(
        inbox_dir=active_inbox,
        dataset_dir=dataset_dir,
        run_id="run_smoke_top" + str(top_n),
    )
    return summary


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run a quick smoke test for first N inbox items.")
    parser.add_argument("--inbox-dir", required=True, help="Inbox batch directory.")
    parser.add_argument("--dataset-dir", required=True, help="Synthetic dataset directory.")
    parser.add_argument("--top-n", type=int, default=5, help="How many mails to process.")
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    result = run_smoke(
        inbox_dir=Path(args.inbox_dir),
        dataset_dir=Path(args.dataset_dir),
        top_n=args.top_n,
    )
    print(json.dumps(result, ensure_ascii=True, indent=2))

