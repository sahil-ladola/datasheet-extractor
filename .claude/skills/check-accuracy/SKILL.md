---
name: check-accuracy
description: Compare the stored sensor values with values the owner has checked against the PDFs, and explain each mistake.
argument-hint: "[number of datasheets for a new table, e.g. 5]"
disable-model-invocation: true
---

Measure how many stored values are correct. Argument, if any: $ARGUMENTS

The checked values are in `accuracy/truth.csv`. Only the owner changes them.
Never write a value into that file, never suggest one, and do not open a PDF to
"help" with it. A model checking its own reading proves nothing. A hook blocks
edits to the file; do not get around it with a shell command.

## 1. Is there a table?

If `accuracy/truth.csv` does not exist, create it. Use the number from the
argument, or 5:

```bash
python -m datasheet_extractor.accuracy --template 5
```

Name the chosen datasheets, explain the rules below in short, and stop. Do not
show any stored value, because it would influence the reading.

- Read each value from the PDF itself, not from the dashboard.
- Numbers go in without the unit, converted to the unit in the `unit` column.
- `none` means the datasheet does not give this value.
- An empty cell is left out of the result. Leave it empty if the value differs
  between versions of the product.

## 2. Compare

```bash
python -m datasheet_extractor.accuracy
```

If it reports a problem in the table, name the line and let the owner fix it.

## 3. Find the cause of each mistake

Show the page text the model was given (this makes no model request):

```bash
python -c "import sys; from datasheet_extractor.loader import DocumentLoader; from datasheet_extractor.selection import select_pages; sys.stdout.reconfigure(errors='replace'); print(select_pages(DocumentLoader().load(sys.argv[1]).pages))" datasheets/NAME.pdf
```

Sort each mistake into one of these groups:

- **Page selection:** the value is in the PDF but not in this text.
- **Reading:** the value is in this text, but the model took another one or none.
- **Several products:** the sheet covers a family, and the model used a
  different variant than the owner.
- **Wording only:** both mean the same, for example "ifm" and "ifm electronic
  gmbh". Say so, but leave it counted as a mistake.
- **Table:** the hand-read value looks wrong. Quote the line from the text and
  ask the owner to look at the PDF again. Do not change it.

If you cannot tell, say so.

## 4. Report

Give the total with the number of datasheets ("X of Y values, N datasheets"),
the weakest fields, and the mistakes with their groups. Always say that a few
datasheets are a small sample.

Suggest at most one change to the code, for the group with the most mistakes,
and wait for the owner's decision. Never change the comparison rules in
`accuracy.py` to get a better number. Do not run the pipeline with `--force`:
it uses the small daily Gemini quota.
