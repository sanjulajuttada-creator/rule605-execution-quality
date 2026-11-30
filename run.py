"""
Rule 605 retail execution-quality pipeline.

    python run.py organize              # copy data/incoming -> data/raw, write manifest
    python run.py parse                 # raw payloads -> typed parquet (+ rejects)
    python run.py build                 # DuckDB model, validation, metrics, Tableau CSVs
    python run.py analyze               # bootstrap rank confidence intervals
    python run.py all                   # everything, in order

Options:
    --incoming PATH   folder with downloaded files (default: data/incoming)
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT / "src"))

from rule605.build_db import build          # noqa: E402
from rule605.organize_raw import organize   # noqa: E402
from rule605.parse import parse_all         # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["organize", "parse", "build", "analyze", "all"])
    ap.add_argument("--incoming", default=str(PROJECT / "data" / "incoming"))
    ap.add_argument("--draws", type=int, default=2000)
    args = ap.parse_args()

    steps = ["organize", "parse", "build", "analyze"] if args.step == "all" else [args.step]
    for step in steps:
        print(f"\n===== {step} =====")
        if step == "organize":
            organize(Path(args.incoming), PROJECT / "data" / "raw", PROJECT / "config" / "firms.csv")
        elif step == "parse":
            parse_all(PROJECT / "data" / "raw", PROJECT / "data" / "clean", PROJECT / "data" / "rejects")
        elif step == "build":
            build(PROJECT)
        elif step == "analyze":
            subprocess.run([sys.executable, str(PROJECT / "analysis" / "bootstrap_ranks.py"),
                            "--draws", str(args.draws)], check=True)


if __name__ == "__main__":
    main()
