# Import requirements from Excel

`tools/excel_requirements_to_json.py` converts stakeholder requirement rows from an Excel workbook
into a reviewable JSON batch. It does not edit the workbook or repository models, dispatch a GitHub
workflow, or push changes.

## Setup

The importer uses `openpyxl`, which is optional and is not added to ECLIPSE's normal dependencies.
Install it in the Python environment you use to run the importer:

```powershell
python -m pip install openpyxl
```

## Convert a workbook

From the repository root, run:

```powershell
python tools/excel_requirements_to_json.py "path\to\stakeholder_requirements.xlsx" `
  --output "outputs\imports\stakeholder_requirements.json"
```

The importer reads visible worksheets by default and treats row 1 as the header row. It recognizes
common headings such as `Requirement`, `Parent ID`, `Source`, `Module`, and `Constraint Value`.
Use `--header-row 3` if the headings are on another row. Select a worksheet with `--sheet "Sheet1"`
(repeat the option to select more than one), or add `--include-hidden` to process hidden worksheets.
Use `--system LSP1` to choose the default system part.

If the workbook uses different headings, provide a JSON mapping file. Each key is an importer field
and each value is a heading or list of headings, for example:

```json
{
  "text": ["Shall statement"],
  "parent": ["Parent requirement"],
  "constraint_attribute": ["Measured property"],
  "constraint_value": ["Threshold"]
}
```

Then add `--mapping "path\to\column_mapping.json"` to the command.

## Use the local ScenarioIndex button

To upload an Excel workbook from the browser, start the loopback-only server from the repository
root:

```powershell
python tools/excel_requirements_local_server.py
```

Open `http://127.0.0.1:8000/ScenarioIndex.html`, go to **Build Requirements**, and choose
**Import requirements**. Set the header row and default system if needed, then choose the workbook.
The page shows each row's source location, requirement fields, constraint, and any issues. Choose
**Download batch JSON** to save the reviewable batch. The workbook is held in temporary
storage only while it is parsed, and the import preview does not call GitHub or modify SysML.

Stop the local server with Ctrl+C. Submitting approved requirements to the current GitHub workflow
is a separate step; this local import panel does not do that.

## Review the batch

The JSON includes a `requirements` array. Each entry contains:

- `source_record`: workbook, worksheet, row number, and stakeholder ID when supplied;
- `workflow_input`: the fields accepted by the current single-requirement workflow;
- `ready_for_workflow`: whether the row passed the importer's checks;
- `review_issues`: messages for fields that need attention;
- `source_fields`: the non-empty source cells from the Excel row.

Review the ready rows and resolve every issue before submitting anything. `verification_method`,
`acceptance_criteria`, and other extra columns are preserved in the batch for review, but the current
add-requirement workflow does not write those fields into SysML. ECLIPSE assigns its own requirement
IDs, so keep the batch JSON as the cross-reference to stakeholder IDs.

The existing GitHub workflow accepts one requirement per dispatch. This batch file does not dispatch
that workflow; approved rows must be handled individually unless batch support is added later.

Formula cells are read from Excel's cached values when available. If a formula has no cached value,
the importer flags it and preserves the formula text for review.
