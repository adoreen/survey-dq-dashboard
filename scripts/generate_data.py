"""Generate the synthetic household survey with planted errors.

Examples (from the project root, with the virtual environment active)::

    python scripts/generate_data.py                       # 5,000 records, all formats
    python scripts/generate_data.py --n 1000 --seed 7
    python scripts/generate_data.py --formats csv dta --out data/raw
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from dq_dashboard.synthetic import (  # noqa: E402
    SUPPORTED_FORMATS, GeneratorConfig, SurveyExporter, SyntheticSurveyGenerator,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--n", type=int, default=5000, help="number of records (default 5000)")
    parser.add_argument("--seed", type=int, default=42, help="random seed (default 42)")
    parser.add_argument("--weak", type=int, default=3, help="number of weak enumerators")
    parser.add_argument("--formats", nargs="+", default=list(SUPPORTED_FORMATS),
                        choices=SUPPORTED_FORMATS)
    parser.add_argument("--out", type=Path, default=ROOT / "data" / "synthetic")
    parser.add_argument("--name", default="household_survey", help="output file basename")
    args = parser.parse_args(argv)

    t0 = time.perf_counter()
    survey = SyntheticSurveyGenerator(
        GeneratorConfig(n_records=args.n, seed=args.seed, n_weak_enumerators=args.weak)
    ).generate()
    written = SurveyExporter(args.out, args.name).export(survey, tuple(args.formats))

    print(survey.summary())
    print("\nFiles written:")
    for path in written.values():
        print(f"  {path.relative_to(ROOT) if path.is_relative_to(ROOT) else path}")
    print(f"\nDone in {time.perf_counter() - t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
