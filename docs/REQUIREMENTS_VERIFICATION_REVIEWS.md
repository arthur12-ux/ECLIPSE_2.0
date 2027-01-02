# Requirements verification report updates

The requirements checker writes the current report to
`outputs/scenarios/<scenario>/requirements_check.json` and appends each DES run to
`outputs/scenarios/<scenario>/requirements_check_history.json`. Reports record the DES run ID,
configuration hash, and requirements hash. History entries are keyed by the DES `written_at` value,
so rerunning the same request still creates a separate entry.

## Manual reviews

For requirements that have a declared `verified_by` method but no machine-readable constraints,
provide an optional JSON file keyed by requirement ID:

```json
{
  "REQ-123": {
    "outcome": "pass",
    "reviewer": "Reviewer Name",
    "evidence": ["Test report section 4", "https://example.com/evidence"],
    "note": "The cited test evidence meets the requirement."
  }
}
```

Each review needs a `pass` or `fail` outcome, a reviewer, at least one evidence reference, and a
rationale. Invalid or missing reviews remain `not_ready`. Reviews do not override requirements
that already have machine-readable constraints; those continue to use the DES checker.

Run the checker with the review file:

```powershell
python -m S24.sysml.requirements_check --scenario ECLIPSE_Project --reviews path\to\reviews.json
```

The report includes manual review details, and the browser requirements view displays them in the
requirement detail tooltip. Keep review files under version control if the evidence decisions need
to be shared with the team.
