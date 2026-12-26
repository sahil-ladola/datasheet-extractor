"""Tests for the comparison with hand-read values. No PDFs, no model."""

import pytest

from datasheet_extractor import accuracy
from datasheet_extractor.accuracy import TruthError
from datasheet_extractor.store import Record, Store


def make_record(name, **data):
    return Record(
        component_type="sensor",
        manufacturer="ifm",
        part_number=name,
        source_file=f"datasheets\\{name}.pdf",
        source_hash=name,
        status="ok",
        data=data,
    )


def write_truth(path, *rows):
    path.write_text("source_file;field;unit;value\n" + "\n".join(rows), encoding="utf-8")
    return path


def test_each_kind_of_result_is_counted(tmp_path, sensor_schema):
    record = make_record(
        "A", operating_temp_min=-25, operating_temp_max=80, response_time=None, weight=120, ip_rating=None
    )
    path = write_truth(
        tmp_path / "truth.csv",
        "A.pdf;operating_temp_min;C;-25",
        "A.pdf;operating_temp_max;C;70",
        "A.pdf;response_time;ms;5",
        "A.pdf;weight;g;none",
        "A.pdf;ip_rating;;none",
        "A.pdf;supply_voltage_min;V;",
    )

    checks, not_stored = accuracy.compare(
        accuracy.read_truth(path, sensor_schema), [record], sensor_schema
    )

    assert [c.outcome for c in checks] == ["correct", "wrong", "missed", "invented", "correct"]
    assert not_stored == []
    assert "2 of 5 values correct (40.0%), 1 datasheet(s)" in accuracy.report(
        checks, not_stored, sensor_schema
    )


@pytest.mark.parametrize(
    ("field", "written", "stored", "same"),
    [
        ("supply_voltage_max", "10,5", 10.5, True),
        ("operating_temp_min", "\u221240", -40, True),
        ("weight", "120", 121, False),
        ("ip_rating", "IP 67", "IP67", True),
        ("measuring_range", "-50 to 150 °C", "-50...150 C", True),
        ("measuring_range", "0...10 bar", "0...16 bar", False),
        ("output_signal", "pnp", "PNP", True),
    ],
)
def test_writing_style_does_not_count_as_a_mistake(
    tmp_path, sensor_schema, field, written, stored, same
):
    path = write_truth(tmp_path / "truth.csv", f"A.pdf;{field};;{written}")
    truths = accuracy.read_truth(path, sensor_schema)

    checks, _ = accuracy.compare(truths, [make_record("A", **{field: stored})], sensor_schema)

    assert (checks[0].outcome == "correct") is same


@pytest.mark.parametrize(
    ("row", "message"),
    [
        ("A.pdf;weight;g;120 g", "line 2.*needs a number in g"),
        ("A.pdf;colour;;red", "unknown field"),
        ("A.pdf;output_signal;;analog", "must be one of"),
        ("A.pdf;weight;g;1\nA.pdf;weight;g;2", "line 3.*twice"),
    ],
)
def test_a_typing_mistake_in_the_table_is_reported(tmp_path, sensor_schema, row, message):
    path = write_truth(tmp_path / "truth.csv", row)

    with pytest.raises(TruthError, match=message):
        accuracy.read_truth(path, sensor_schema)


def test_datasheet_without_a_record_is_shown_and_not_counted(tmp_path, sensor_schema):
    path = write_truth(tmp_path / "truth.csv", "B.pdf;weight;g;120")

    checks, not_stored = accuracy.compare(accuracy.read_truth(path, sensor_schema), [], sensor_schema)

    assert checks == []
    assert "not counted: B.pdf" in accuracy.report(checks, not_stored, sensor_schema)


def test_template_hides_stored_values_and_is_never_overwritten(tmp_path, capsys):
    database, truth = tmp_path / "test.db", tmp_path / "accuracy" / "truth.csv"
    with Store(database) as store:
        for name in ("A", "B", "C"):
            store.upsert(make_record(name, weight=98765))
    command = ["--db", str(database), "--truth", str(truth), "--template", "2"]

    assert accuracy.main(command) == 0
    text = truth.read_text(encoding="utf-8-sig")
    assert "98765" not in text
    assert text.count(";weight;g;\n") == 2

    assert accuracy.main(command) == 2
    assert "already exists" in capsys.readouterr().err
    assert accuracy.main(command[:4]) == 0
    assert "No values to compare yet" in capsys.readouterr().out
