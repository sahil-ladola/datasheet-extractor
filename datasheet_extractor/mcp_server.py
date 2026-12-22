"""MCP server that lets Claude search the extracted sensor records.

Claude starts this file as a separate process and talks to it through
stdin and stdout. For that reason nothing in here may use ``print``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from datasheet_extractor.schema import load_schema
from datasheet_extractor.store import Store

# Full paths, so the server also works when it is started from another folder.
PROJECT_DIR = Path(__file__).resolve().parents[1]
DB_PATH = PROJECT_DIR / "datasheets.db"
SCHEMA_PATH = PROJECT_DIR / "schemas" / "sensor.json"

mcp = MCPServer("datasheets")


@mcp.tool()
def find_sensors(
    field_name: str,
    operator: Literal["=", "!=", "<", "<=", ">", ">="],
    value: float | str,
) -> list[dict[str, Any]]:
    """Find sensors whose field matches a condition.

    Example: field_name="operating_temp_min", operator="<", value=-20 finds
    sensors that work below -20 degrees Celsius.

    Temperatures are in C, voltages in V, response time in ms, weight in g.
    """
    known_fields = load_schema(SCHEMA_PATH).field_names
    if field_name not in known_fields:
        raise ToolError(f"Unknown field {field_name!r}. Use one of: {', '.join(known_fields)}")

    with Store(DB_PATH) as store:
        records = store.find(field_name, operator, value)

    return [
        {
            "manufacturer": record.manufacturer,
            "part_number": record.part_number,
            "status": record.status,
            "problems": [problem.message for problem in record.problems],
            field_name: record.data[field_name],
        }
        for record in records
    ]


if __name__ == "__main__":
    mcp.run(transport="stdio")