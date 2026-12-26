# Datasheet Extractor

![tests](https://github.com/sahil-ladola/datasheet-extractor/actions/workflows/ci.yml/badge.svg)

Machine builders keep hundreds of component datasheets as PDFs, and nothing in
them can be searched or compared. This tool reads those PDFs, pulls out a fixed
set of specifications, checks them, and shows the result in a table you can
filter, so a question like "which of our sensors work below -20 °C" takes one
click instead of an afternoon.

![Dashboard showing extracted sensor records with filters and a temperature-range chart](docs/screenshot.png)

## Demo

Short animated overview. The scenes are animated, the results are real.


https://github.com/user-attachments/assets/37e3fc8d-a5e8-4576-a12e-96522de8fdcb


## Run it

You need Python 3.12 and a free Google AI Studio key. Copy `.env.example` to
`.env` and paste the key after `GOOGLE_API_KEY=`. Then, from the project folder:

```bash
pip install -r requirements.txt
```

```bash
python -m datasheet_extractor.pipeline datasheets/
```

```bash
python -m datasheet_extractor.dashboard
```

The first command installs the four libraries the tool uses. The second reads
every PDF in the `datasheets` folder and writes what it finds to
`datasheets.db`, printing one line per file. The third opens the dashboard at
http://127.0.0.1:8050. Run the second command again whenever you add PDFs;
files it has already seen are skipped for free.

## How it works

Each PDF passes through four small components, each with one job:

1. **Loader** turns the PDF into plain text, one string per page. A PDF with
   no text layer, which usually means a scanned image, is reported as skipped.
2. **Extractor** sends the text to a language model with a list of the fields
   to find, and turns the reply into a dictionary. Before sending, a small
   page-selection step keeps only the pages that look like specification
   tables and caps the total size, because most of a datasheet is marketing
   copy and drawings and the free tier is rate-limited. Note that this step
   sends the selected text to Google's API, so do not run it on confidential
   documents unless that is acceptable to you.
3. **Validator** checks the dictionary: required fields present, units
   converted to one canonical unit per field (°F to °C, kg to g), values
   inside a plausible range, and enum and pattern rules. Anything wrong is
   recorded as a problem with a plain-language message. Suspicious values are
   flagged, not thrown away.
4. **Store** writes the result to a SQLite database with duplicate handling,
   so a revised datasheet updates its record and a reprocessed file never
   creates a second one.

The list of fields lives in one JSON file, [schemas/sensor.json](schemas/sensor.json).
It drives the prompt, the parsing and the validation, so a new field starts
there. The dashboard column and the tests are updated separately. Motors and
bearings would each get their own schema file.

The dashboard reads only from the database. It never touches PDFs or the
model, so it can be opened while the pipeline is running.

**The model is pluggable.** The extractor talks to a one-method interface,
`LLMClient`, and the shipped implementation uses Google Gemini. Supporting
another provider means writing one small class; nothing else changes. The
model name can be overridden with the `GEMINI_MODEL` environment variable.

## Ask Claude (MCP server)

[`mcp_server.py`](datasheet_extractor/mcp_server.py) is a small MCP server that
lets Claude search the database. Run the pipeline first, then connect the
server to Claude Code from the project folder:

```bash
claude mcp add --scope project datasheets -- python -m datasheet_extractor.mcp_server
```

Now you can ask "Which sensors work below -20 °C?". The server has one tool,
`find_sensors`, which compares one field with a value. If the field name is
wrong, Claude gets the list of valid names. The server runs on your own
computer, but the records it finds are sent to Claude.

## Check the accuracy

The validator catches impossible values, not plausible wrong ones. To count
those, compare the database with values you have read from the PDFs yourself:

```bash
python -m datasheet_extractor.accuracy --template 5
```

This writes an empty table for five random datasheets to `accuracy/truth.csv`.
Fill in the `value` column from the PDFs, with `none` where a datasheet does
not give the value. Then run the comparison, which needs no model request:

```bash
python -m datasheet_extractor.accuracy
```

It prints how many values are correct, in total and per field, and lists every
mistake.

**Result on 26 December 2026: 45 of 52 values correct (86.5%), five random
datasheets.** Claude located the values in the PDFs and I checked each one
against the page. The table is in [`accuracy/truth.csv`](accuracy/truth.csv).
What is behind the number:

- Four of the seven mistakes are differences in wording, such as "IP67, IP66"
  instead of "IP67; IP66". They still count as mistakes.
- One value is missing because the page with the sensing range was not sent to
  the model.
- The other two come from a 95-page catalogue. The pages with the right sensor
  were not sent, so the model described a different one. Eight more values from
  this file count as correct, but only because both sensors share them.
- Eight cells are empty and not counted, because the datasheet gives different
  values for different versions of the product.

Five datasheets are a small sample, so this is an indication, not a guarantee.

## Limitations

- **Scanned PDFs are skipped.** There is no OCR. A datasheet whose pages are
  images is recorded as skipped with a reason, and shows up nowhere else.
- **Page selection is a keyword heuristic and can miss.** It keeps pages
  containing phrases like "technical data" or "operating voltage", up to a
  character cap. A long datasheet with unusual wording, or with the
  specifications beyond the cap, comes back with most fields missing. In
  testing, a 20-page temperature transmitter datasheet lost its voltage and
  temperature fields this way. Such records are stored with errors so they
  are visible, not silently dropped.
- **Catalogues do not work.** The tool stores one record per PDF and sends only
  a few pages to the model. For a catalogue with many products, those can be the
  wrong pages, and the record then describes a different sensor.
- **Multi-product datasheets confuse the part number.** A sheet covering a
  whole product family yields one record, and the model may pick one variant
  or list several in the part-number field.
- **Measuring range is stored as text**, not numbers, because its unit
  depends on the sensor type (bar, mm, °C). You can read and search it but not
  filter it numerically.
- **The model can be wrong.** Extraction is a language-model reading text, and
  it occasionally misreads a table or reports a value from the wrong column.
  The validator catches impossible values, not plausible wrong ones. Treat
  the output as a starting point and check anything that matters.
- **The free tier is small.** At the time of writing, Google's free tier
  allows about 20 requests per day per model, so roughly 20 new datasheets a
  day. The pipeline stops early when the quota is hit and picks up where it
  left off on the next run.

## Development

```bash
pip install -r requirements.txt -r requirements-dev.txt
```

```bash
pytest
```

The suite has 43 tests and runs offline in well under a second. The model is
replaced by a fake client that returns scripted replies, so no API key or
network is needed, and the same suite runs in GitHub Actions on every push.
The two fixture PDFs under `tests/fixtures` are built by a standard-library
script so they can be regenerated anywhere.

## Working with Claude Code

I built this project with Claude Code as my coding assistant. Five files in
this repository control what it does here:

- [`CLAUDE.md`](CLAUDE.md) gives it the commands, the architecture and the
  testing rules. For example, the test suite must stay offline.
- [`.claude/settings.json`](.claude/settings.json) lets it run `pytest`
  without asking and stops it from reading `.env`, where the API key is kept.
- [`.claude/hooks/protect_files.py`](.claude/hooks/protect_files.py) runs
  before each file edit. It blocks changes to `.env`, database files, the
  `schemas` folder and the checked values in `accuracy/truth.csv`.
- [`.claude/skills/add-sensor-field`](.claude/skills/add-sensor-field/SKILL.md)
  is a skill with the steps for adding a new field. It stops and waits while I
  edit the schema myself.
- [`.claude/skills/check-accuracy`](.claude/skills/check-accuracy/SKILL.md)
  is a skill that runs the accuracy check and looks for the cause of each
  mistake.

The hook covers Claude Code's edit and write tools, not shell commands. I do
all pushes myself.

## License

MIT, see [LICENSE](LICENSE).
