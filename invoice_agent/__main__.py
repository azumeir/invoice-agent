# Dependencies

import argparse
from pathlib import Path

from .pipeline import process, to_csv

# Command


def main() -> None:
    parser = argparse.ArgumentParser(prog="invoice_agent", description="Check a folder of invoice and purchase order PDFs.")
    parser.add_argument("folder", type=Path)
    parser.add_argument("output", type=Path, help="CSV file to write")
    args = parser.parse_args()
    rows = process((path.name, path.read_bytes()) for path in sorted(args.folder.glob("*.pdf")))
    args.output.write_text(to_csv(rows), encoding="utf-8-sig", newline="")
    for row in rows:
        print(f"{row.decision:8} {row.file}  {row.reasons}")


if __name__ == "__main__":
    main()
