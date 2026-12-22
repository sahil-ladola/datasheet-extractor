"""Tests for the MCP tool, called as a normal Python function."""

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from datasheet_extractor import mcp_server
from datasheet_extractor.store import Record, Store


@pytest.fixture
def database(tmp_path, monkeypatch):
    """A temporary database with two sensors: one for -40 °C, one for -10 °C."""
    path = tmp_path / "test.db"
    with Store(path) as store:
        for part_number, lowest_temp in (("COLD-1", -40), ("WARM-1", -10)):
            store.upsert(
                Record(
                    component_type="sensor",
                    manufacturer="ifm",
                    part_number=part_number,
                    source_file=f"{part_number}.pdf",
                    source_hash=part_number,
                    status="ok",
                    data={"operating_temp_min": lowest_temp},
                )
            )
    monkeypatch.setattr(mcp_server, "DB_PATH", path)


def test_finds_only_the_matching_sensor(database):
    result = mcp_server.find_sensors("operating_temp_min", "<", -20)

    assert [sensor["part_number"] for sensor in result] == ["COLD-1"]
    assert result[0]["problems"] == []


def test_wrong_field_name_gives_a_clear_error(database):
    with pytest.raises(ToolError, match="Unknown field"):
        mcp_server.find_sensors("temperature", "<", -20)