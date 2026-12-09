"""Run the full local pipeline end to end (no AI required).

Usage:
    python run_pipeline.py                 # local only: generate -> clean -> database -> metrics -> report -> tests
    python run_pipeline.py --databricks    # also upload to Databricks and run the job
    python run_pipeline.py --validate      # also re-run validation against captured Genie results (needs Databricks)
    python run_pipeline.py --excel         # also rebuild the Excel workbook (Windows + desktop Excel)
"""
from __future__ import annotations

import argparse
import subprocess
import sys

PY = sys.executable
STEPS = [
    ("generate synthetic data", [PY, "-m", "src.generate_data"]),
    ("profile, clean, validate", [PY, "-m", "src.clean_data"]),
    ("build DuckDB database", [PY, "-m", "src.build_database"]),
    ("data dictionary", [PY, "-m", "src.data_dictionary"]),
    ("metrics, charts, report", [PY, "-m", "src.generate_report"]),
    ("sample extract", [PY, "-m", "src.make_sample"]),
]


def run(name: str, cmd: list[str]) -> None:
    print(f"\n=== {name}: {' '.join(cmd[1:])}", flush=True)
    r = subprocess.run(cmd)
    if r.returncode != 0:
        sys.exit(f"step failed: {name} (exit {r.returncode})")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--databricks", action="store_true")
    ap.add_argument("--validate", action="store_true")
    ap.add_argument("--excel", action="store_true")
    args = ap.parse_args()
    for name, cmd in STEPS:
        run(name, cmd)
    if args.excel:
        run("Excel feed", [PY, "-m", "src.export_excel_feed"])
        run("Excel workbook", [PY, "excel/build_workbook.py"])
    if args.databricks:
        run("Databricks upload + job", [PY, "databricks/setup.py"])
    if args.validate:
        run("independent validation", [PY, "-m", "src.validate_results"])
    run("tests", [PY, "-m", "pytest"])


if __name__ == "__main__":
    main()
