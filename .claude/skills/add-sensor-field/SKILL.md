---
name: add-sensor-field
description: Add a new field to the sensor schema and update the validator, dashboard, MCP server and tests to match.
argument-hint: "[field name and unit, e.g. cable_length in mm]"
disable-model-invocation: true
---

Add this field to the sensor schema: $ARGUMENTS

## 1. Get the details

You need the name (snake_case), the type (`string`, `number` or `enum`) and a
one-line description. A number also needs a unit and a plausible range. An enum
needs its list of values. Ask for anything that is missing. Do not guess a range.

New fields are optional (`"required": false`) unless the user says otherwise.
A required field marks every datasheet without it as an error, and
`tests/fixtures/llm_good.json` then needs a value for it too.

## 2. Let the owner edit the schema

`schemas/` is protected by a hook. Print the JSON entry for
`schemas/sensor.json`, say where it goes, and stop until the user has pasted it.
Never get around the hook with a shell command.

Then check that it loads:

```bash
python -c "from datasheet_extractor.schema import load_schema; print(load_schema('schemas/sensor.json').field_names)"
```

## 3. Update the code

- `validator.py`: a number's unit must be a key in `UNIT_CONVERSIONS`. If it is
  missing, add it with the spellings a datasheet would use, in lower case.
- `dashboard.py`: add the field to `COLUMNS`, with the unit in the header. Add
  numbers to `NUMERIC_COLUMNS` as well.
- `mcp_server.py`: if the field has a unit, name it in the `find_sensors`
  docstring. Claude reads that text to pick the right value.
- `selection.py`: add a keyword to `DEFAULT_KEYWORDS` only if the field is
  usually printed on a page that the current keywords miss.

## 4. Test it

Add one test to `tests/test_validator.py`. For a number, check one unit
conversion and one value outside the range. For an enum, check a value that is
not in the list. For a string with a pattern, check one that does not match.

Run `pytest`. The suite must stay offline. Then update the test count in the
Development section of `README.md`.

## 5. Report

List the changed files and show the test result. Do not commit until the user
has read the diff.

Tell the user that records already in `datasheets.db` do not have the new field.
Until they are extracted again, a search for it finds nothing. Extracting again
needs `--force`, which uses one or more Gemini requests per PDF from a small
daily quota. Do not run it yourself.