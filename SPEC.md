# SPEC.md: Deal Pipeline CRM Lite

## Purpose
A simple pipeline tracker for search funds and boutique M&A teams. It tracks target businesses, their owners, brokers and intermediaries, outreach status, follow-up dates and stage history, and produces a weekly pipeline report for partners. It shows CRM discipline and pipeline reporting.

Portfolio project by Uways Minty, aimed at search fund (ETA), private equity and boutique M&A analyst and intern roles.

## Stack
- Python 3.11+
- SQLite (standard library sqlite3) as the database
- pandas for tables and reports
- openpyxl for Excel export
- Streamlit (with Plotly) for the dashboard
- pytest

## Repository layout
```
Pyproject.toml
.gitignore
README.md
LICENSE
AGENTS.md
SPEC.md
.github/workflows/tests.yml
Data/sample/sample_pipeline.csv     # fictional targets
Data/sample/sample_contacts.csv
Data/sample/sample_activities.csv
Src/deal_pipeline/
  __init__.py
  db.py            # schema, migrations, connection
  repository.py    # CRUD for targets, contacts, notes, next actions
  stages.py        # stage definitions and transitions
  reports.py       # pipeline metrics and weekly report
  export.py        # CSV and Excel export
  cli.py
App/streamlit_app.py
Tests/
```

## Common engineering requirements
- `pyproject.toml`: package `deal_pipeline`, Python >= 3.11, dependencies, `dev` extra with pytest, console script `deal-pipeline`.
- `src/deal_pipeline/`: package modules with type hints.
- `app/streamlit_app.py`: Streamlit UI.
- `.github/workflows/tests.yml`: on push and pull_request, Python 3.11 and 3.12 matrix, `pip install -e ".[dev]"`, `pytest`.
- `tests/`: pytest, fast, offline.
- `.gitignore` already ignores `.venv/`, caches, `exports/`.
- Minimal `README.md` already exists; keep it minimal.

## Sample data (fictional, AUD)
Create fictional sample data with about 40 target businesses across Australia (Perth/WA weighted), spread over all stages. Tables/files:
- Targets: id, business name (fictional), industry, state, suburb, revenue (A$), EBITDA (A$), asking price (A$), source (proprietary outreach, broker, inbound, referral), stage, owner/priority, date sourced.
- Contacts: name (fictional, e.g. "Owner A"), role (owner, broker, adviser), linked target. No email addresses or phone numbers.
- Activities/notes: dated call notes, emails-sent notes (text only), meetings.
- Next actions: description, due date, done flag.
- Stage history: each stage change with timestamp.
Include a few overdue next actions and some stale targets so the dashboard has something to flag.

All sample data must be clearly fictional and labelled as sample data.

## Functional requirements
1. **Stages.** Default stages in order: Sourced, Contacted, Responded, NDA, CIM received, Management meeting, IOI, LOI, Due diligence, Closed, plus terminal stages Declined / Dead. Store stage order and allow configuration.
2. **Targets.** Create, read, update, delete. Fields as in the sample data. Search and filter by stage, industry, state, source, priority.
3. **Contacts.** Linked to targets, with role.
4. **Notes / activity log.** Timestamped notes per target, with activity type.
5. **Next actions.** Due dates, mark done, overdue detection.
6. **Stage history.** Every stage change recorded with from-stage, to-stage and time; show a timeline per target. Record a reason when a target is moved to Declined / Dead.
7. **Pipeline metrics.** Count and total EBITDA by stage, conversion between stages, average days in stage, targets with no activity in N days (stale), overdue actions, deals by source.
8. **Weekly pipeline report.** New targets this week, stage changes this week, upcoming and overdue actions, stage summary, stale targets.
9. **Import/export.** Seed from CSV; export targets, pipeline and report to CSV and Excel.
10. Use parameterised SQL only; use foreign keys and transactions.

## Interfaces

### CLI (`deal-pipeline`)
```bash
Deal-pipeline init --db data/pipeline.sqlite --seed data/sample/sample_pipeline.csv
Deal-pipeline list --db data/pipeline.sqlite --stage NDA
Deal-pipeline move --db data/pipeline.sqlite --target 12 --stage LOI
Deal-pipeline note --db data/pipeline.sqlite --target 12 --text "Call with owner, sent NDA"
Deal-pipeline report --db data/pipeline.sqlite --week 2026-12-14 --out exports/weekly_pipeline.xlsx
Deal-pipeline export --db data/pipeline.sqlite --format csv --out exports/pipeline.csv
```
Clear error messages for unknown targets or invalid stages. `init` creates the schema and optionally seeds sample data.

### Streamlit UI (`app/streamlit_app.py`)
- Dashboard: pipeline funnel or bar chart by stage, KPI cards (active targets, LOIs, overdue actions, stale targets).
- Pipeline table with filters; select a target to see details, contacts, notes timeline and stage history.
- Forms to add a target, log a note, add a next action, and move a target to another stage.
- Weekly report view with a date selector.
- Download buttons for CSV and Excel.
- Works offline; database stored locally (create and seed on first run if missing).

### Excel export
Formatted workbook with sheets: Pipeline (all targets), Stage summary, Weekly report, Next actions, Stage history. Bold headers with fill, AUD formats, date formats, frozen header, autofilter, sensible column widths.

## Tests (pytest)
- Schema creation and seeding.
- CRUD for targets, contacts, notes and next actions.
- Stage transitions recorded in history; invalid stage rejected.
- Overdue and stale detection with fixed reference dates.
- Metrics: counts by stage, conversion rates, days in stage.
- Weekly report contents for a known week.
- CSV and Excel export (open with openpyxl and check sheets).
- CLI smoke tests using a temporary database.
- Optional: Streamlit AppTest loads the app.

Tests must be fast and need no network.

## Acceptance criteria
- `pip install -e ".[dev]"` works and `pytest -q` passes.
- The CLI and Streamlit UI run offline on the sample data.
- - Moving a target through stages, logging notes and producing the weekly report works end to end.
- Excel export contains the pipeline and weekly report.
- CI workflow passes on GitHub Actions.
- No secrets, emails, phone numbers or 0X Technologies figures anywhere.
