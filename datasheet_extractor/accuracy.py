"""Compare the stored values with values a person read from the PDFs.

The validator catches impossible values, not plausible wrong ones. This
module measures the rest: it takes a small CSV file filled in by hand and
counts how many stored values agree with it. It never calls the model.

    python -m datasheet_extractor.accuracy --template 5   # empty table
    python -m datasheet_extractor.accuracy                # result

The template picks the datasheets at random, so easy ones are not chosen
on purpose, and it leaves out the stored values, so they cannot influence
the person who fills it in. In the ``value`` column, ``none`` means "the
datasheet does not say" and an empty cell means "not checked yet".
"""

from __future__ import annotations

import argparse
import csv
import io
import math
import random
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from datasheet_extractor.schema import FieldSpec, Schema, load_schema
from datasheet_extractor.store import Record, Store

PROJECT_DIR = Path(__file__).resolve().parents[1]
DB_PATH = PROJECT_DIR / "datasheets.db"
SCHEMA_PATH = PROJECT_DIR / "schemas" / "sensor.json"
TRUTH_PATH = PROJECT_DIR / "accuracy" / "truth.csv"

HEADER = ["source_file", "field", "unit", "value"]
NOT_IN_DATASHEET = "none"

CORRECT = "correct"
WRONG = "wrong"  # both have a value, but not the same one
MISSED = "missed"  # the datasheet has a value, the database does not
INVENTED = "invented"  # the database has a value, the datasheet does not


class TruthError(ValueError):
    """The hand-filled file cannot be used as it is."""


@dataclass(frozen=True)
class Truth:
    """One value read by a person. ``value`` is None for "not in the datasheet"."""

    source_file: str
    field: str
    value: Any


@dataclass(frozen=True)
class Check:
    """One comparison between the database and the hand-read value."""

    source_file: str
    field: str
    expected: Any
    stored: Any
    outcome: str


def file_name(path: str) -> str:
    """Last part of a path, for Windows and Unix separators."""
    return re.split(r"[\\/]", path)[-1]


# -- the table to fill in --------------------------------------------------


def write_template(
    path: Path, records: Sequence[Record], schema: Schema, count: int, seed: int | None = None
) -> list[str]:
    """Write an empty table for ``count`` random datasheets, return their names.

    Semicolons and the byte order mark make a German Excel open it in columns.
    """
    if path.exists():
        raise TruthError(f"{path} already exists. Rename or move it first, so no values are lost.")
    names = sorted({file_name(r.source_file) for r in records})
    if not names:
        raise TruthError("The database has no records. Run the pipeline first.")
    chosen = sorted(random.Random(seed).sample(names, min(count, len(names))))
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle, delimiter=";")
        writer.writerow(HEADER)
        for name in chosen:
            for spec in schema.fields:
                writer.writerow([name, spec.name, spec.unit or "", ""])
    return chosen


def read_truth(path: Path, schema: Schema) -> list[Truth]:
    """Read the filled-in table. Rows with an empty value are left out."""
    if not path.exists():
        raise TruthError(f"{path} not found. Create it with --template 5.")
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:  # Excel's plain "CSV" option on Windows
        text = raw.decode("cp1252")
    delimiter = ";" if ";" in text.split("\n", 1)[0] else ","
    reader = csv.DictReader(io.StringIO(text, newline=""), delimiter=delimiter)
    absent = {"source_file", "field", "value"} - set(reader.fieldnames or ())
    if absent:
        raise TruthError(f"{path.name}: missing column(s): {', '.join(sorted(absent))}")

    truths: list[Truth] = []
    seen: set[tuple[str, str]] = set()
    for row in reader:
        written = (row["value"] or "").strip()
        if not written:
            continue
        where = f"{path.name}, line {reader.line_num}"
        source = file_name((row["source_file"] or "").strip())
        field = (row["field"] or "").strip()
        spec = schema.get(field)
        if spec is None:
            raise TruthError(f"{where}: unknown field {field!r}")
        if (source, field) in seen:
            raise TruthError(f"{where}: {source} / {field} is in the table twice")
        seen.add((source, field))
        value = None if written.lower() == NOT_IN_DATASHEET else _parse(spec, written, where)
        truths.append(Truth(source, field, value))
    return truths


def _parse(spec: FieldSpec, written: str, where: str) -> Any:
    """Turn a cell into the type the schema expects, or say what is wrong."""
    if spec.type == "number":
        # "\u2212" is the long minus sign that PDFs use; "10,5" is German for 10.5.
        try:
            number = float(written.replace("\u2212", "-").replace(",", "."))
        except ValueError:
            number = math.nan
        if not math.isfinite(number):
            raise TruthError(
                f"{where}: {spec.name} needs a number in {spec.unit} without the unit, got {written!r}"
            )
        return number
    if spec.type == "enum":
        for allowed in spec.values:
            if written.lower() == allowed.lower():
                return allowed
        raise TruthError(f"{where}: {spec.name} must be one of: {', '.join(spec.values)}")
    return written


# -- the comparison --------------------------------------------------------


def same_value(spec: FieldSpec, expected: Any, stored: Any) -> bool:
    """Equal apart from rounding, upper case, spaces and range signs."""
    if spec.type == "number":
        return isinstance(stored, (int, float)) and math.isclose(
            expected, stored, rel_tol=1e-3, abs_tol=1e-3
        )
    return _plain(expected) == _plain(stored)


def _plain(value: Any) -> str:
    text = str(value).casefold().replace("\u2212", "-").replace("\u2026", "...")
    text = re.sub(r"(?<=\d)\s*°?\s*c?\s+to\s+(?=[-+]?\d)", "...", text)
    return re.sub(r"[\s°º]", "", text)


def compare(
    truths: Sequence[Truth], records: Sequence[Record], schema: Schema
) -> tuple[list[Check], list[str]]:
    """Check every hand-read value.

    Returns:
        The checks, and the names of datasheets that have no record. Those
        are not counted, so the caller has to show them.
    """
    by_name: dict[str, Record] = {}
    for record in records:
        name = file_name(record.source_file)
        if name in by_name and any(t.source_file == name for t in truths):
            raise TruthError(f"Two records come from a file called {name}, cannot tell them apart")
        by_name[name] = record

    checks: list[Check] = []
    not_stored: list[str] = []
    for truth in truths:
        record = by_name.get(truth.source_file)
        if record is None:
            if truth.source_file not in not_stored:
                not_stored.append(truth.source_file)
            continue
        stored = record.data.get(truth.field)
        spec = schema.get(truth.field)
        if truth.value is None:
            outcome = CORRECT if stored is None else INVENTED
        elif stored is None:
            outcome = MISSED
        else:
            outcome = CORRECT if same_value(spec, truth.value, stored) else WRONG
        checks.append(Check(truth.source_file, truth.field, truth.value, stored, outcome))
    return checks, not_stored


def report(checks: Sequence[Check], not_stored: Sequence[str], schema: Schema) -> str:
    """The result as plain text: total, one line per field, then every mistake."""
    lines: list[str] = []
    if checks:
        good = sum(c.outcome == CORRECT for c in checks)
        empty = sum(c.outcome == CORRECT and c.expected is None for c in checks)
        sheets = len({c.source_file for c in checks})
        lines.append(
            f"{good} of {len(checks)} values correct ({good / len(checks):.1%}), "
            f"{sheets} datasheet(s) checked by hand"
        )
        if empty:
            lines.append(f"{empty} of the correct ones are fields the datasheet does not give")
        lines += ["", "Per field:"]
        for name in schema.field_names:
            own = [c for c in checks if c.field == name]
            if own:
                lines.append(f"  {name:<20} {sum(c.outcome == CORRECT for c in own)}/{len(own)}")
        mistakes = [c for c in checks if c.outcome != CORRECT]
        if mistakes:
            lines += ["", "Mistakes:"]
            lines += [
                f"  {c.outcome:<9} {c.source_file}  {c.field}: "
                f"datasheet {_show(c.expected)}, database {_show(c.stored)}"
                for c in mistakes
            ]
    else:
        lines.append("No values to compare yet. Fill in the value column first.")
    if not_stored:
        lines += ["", "No record in the database, not counted: " + ", ".join(not_stored)]
    return "\n".join(lines)


def _show(value: Any) -> str:
    if value is None:
        return "nothing"
    return f"{value:g}" if isinstance(value, float) else str(value)


def main(argv: Sequence[str] | None = None) -> int:
    """Command-line entry point. Returns 0, or 2 if the input cannot be used."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--db", type=Path, default=DB_PATH, help="SQLite database to check")
    parser.add_argument("--truth", type=Path, default=TRUTH_PATH, help="CSV file filled in by hand")
    parser.add_argument(
        "--template", type=int, metavar="N", help="write an empty table for N random datasheets"
    )
    args = parser.parse_args(argv)

    try:
        if args.template is not None and args.template < 1:
            raise TruthError("--template needs a number of at least 1")
        if not args.db.exists():
            raise TruthError(f"{args.db} not found. Run the pipeline first.")
        schema = load_schema(SCHEMA_PATH)
        with Store(args.db) as store:
            records = store.all_records()
        if args.template is not None:
            chosen = write_template(args.truth, records, schema, args.template)
            print(f"Wrote {args.truth} for:")
            print("\n".join(f"  {name}" for name in chosen))
            return 0
        checks, not_stored = compare(read_truth(args.truth, schema), records, schema)
    except TruthError as error:
        print(error, file=sys.stderr)
        return 2
    print(report(checks, not_stored, schema))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")  # a Windows console may lack a character
    sys.exit(main())
