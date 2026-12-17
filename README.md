# Deal Pipeline CRM Lite

<!-- INLINE VIDEO URL -->

[![Preview of the Deal Pipeline CRM Lite dashboard](docs/media/demo-preview.gif)](docs/media/demo.mp4)

[▶ Watch the full demo with narration and captions (MP4, 1 min 15 sec)](docs/media/demo.mp4)

*See which businesses are still in the running, who needs a call and what has changed since Monday.*

![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-245777)
[![MIT licence](https://img.shields.io/badge/licence-MIT-00786e)](LICENSE)
[![Tests](https://github.com/uwaysm/deal-pipeline-crm-lite/actions/workflows/tests.yml/badge.svg)](https://github.com/uwaysm/deal-pipeline-crm-lite/actions/workflows/tests.yml)

## What it does

A search fund, private equity firm or adviser may be speaking to dozens of business owners at once. Deal Pipeline CRM Lite keeps track of each business the team is considering buying, from the first approach through to a completed deal. When an owner calls back, an analyst can look up the last conversation, record the reply and set a date to follow up. For the weekly partners' meeting, the team can download an Excel report showing which businesses are new, which deals changed stage and what needs attention next.

## Why it matters

- **Helps prioritise calls.** The dashboard flags overdue tasks and businesses where the team has recorded no activity for 30 days.
- **Makes handovers easier.** The next analyst can see who is responsible for the deal, what was discussed and when the next step is due.
- **Shows where deals slow down.** Partners can see how long businesses have been at each stage and what share moved on to the next one.
- **Saves time before the weekly meeting.** The report draws on the same records the team updates after each call or meeting.

## Screenshots

**The dashboard shows where the 40 businesses came from and how far each deal has progressed.**

![Dashboard showing 30 active targets, 2 deals at the letter of intent stage, 8 overdue actions and 3 stale targets above charts by stage and source](docs/img/dashboard.png)

**The team can see which follow-ups are overdue and who is responsible for each business that has gone quiet.**

![Eight overdue tasks with due dates, three businesses with their last activity, analyst and priority, and a summary by stage](docs/img/follow-ups.png)

**After seven days at Contacted, Sample Silvergum Fabrication is ready to move to Responded.**

![Stage history for the Bayswater business showing the move from Sourced to Contacted, with Responded selected as the next stage](docs/img/detail.png)

**The weekly report lists new businesses and stage changes together with Excel and CSV downloads.**

![Report for 14–17 December 2026 showing Sample Duskrail Maintenance as a new target and a dated list of stage changes](docs/img/weekly-report.png)

## Results at a glance

Figures from the bundled sample of **40 fictional Australian businesses** as at **17 December 2026**, before the changes shown in the demo. All amounts are in Australian dollars.

| | Sample pipeline |
| --- | ---: |
| Businesses tracked | 40 |
| Businesses still under consideration | 30 |
| Combined asking price of those 30 businesses | A$118,392,000 |
| Deals at the letter of intent stage | 2 |
| New businesses added from 14 to 17 December | 1 |
| Stage changes from 14 to 17 December | 13 |
| Overdue actions | 8 |
| Open actions due from 17 to 24 December | 14 |
| Active businesses with no recorded activity for at least 30 days | 3 |

One of the two deals at the letter of intent stage, Sample Saltfern Recycling, had gone 42 days without any recorded activity.

*The sample businesses and all their figures are fictional and for demonstration only.*

## Key features

- **Find a business** by name or filter by stage, industry, state, source and priority.
- **Review the figures** for each business, including revenue, earnings before interest, tax, depreciation and amortisation (EBITDA), and asking price.
- **Keep a record of conversations** with owners, brokers and advisers alongside their contact records.
- **Plan follow-ups** with due dates, mark tasks as done and choose how many days without activity should trigger a flag.
- **Trace each deal** through its stage history, including the reason the team stopped pursuing it.
- **Download the pipeline and weekly report** as CSV files or a formatted Excel workbook with five sheets.
- **Works offline** with no accounts, API keys or paid services.

---

## For developers

### Quickstart

Use Python 3.11 or newer and run these commands from the repository root.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
pytest -q
deal-pipeline init --db data/pipeline.sqlite --seed data/sample/sample_pipeline.csv
deal-pipeline report --db data/pipeline.sqlite --week 2026-12-14 --out exports/weekly_pipeline.xlsx
streamlit run app/streamlit_app.py
```

Run `init --seed` once on an empty pipeline. If you start Streamlit first, it creates and seeds `data/pipeline.sqlite` when the file is missing.

### Command line

```bash
deal-pipeline list --db data/pipeline.sqlite --stage Contacted
deal-pipeline move --db data/pipeline.sqlite --target 18 --stage Responded
deal-pipeline note --db data/pipeline.sqlite --target 18 --text "Owner offered a Friday site visit. Confirm the time."
deal-pipeline report --db data/pipeline.sqlite --week 2026-12-14 --out exports/weekly_pipeline.xlsx
deal-pipeline export --db data/pipeline.sqlite --format csv --out exports/pipeline.csv
```

The move and note commands update Sample Silvergum Fabrication, as in the demo. Use `--reason` when moving a business to Declined or Dead. For CSV output, `report` writes the weekly report and `export` writes the current pipeline. Both commands write the full workbook for Excel output.

### Sample data

[`data/sample/sample_pipeline.csv`](data/sample/sample_pipeline.csv) has one row per business with its ID, name, industry, state, suburb, revenue, EBITDA, asking price, source, responsible analyst, priority, date sourced and stage. Use whole Australian dollars and dates in `YYYY-MM-DD` format.

The importer also reads `sample_contacts.csv`, `sample_activities.csv`, `sample_actions.csv` and `sample_history.csv` from the same directory when present. Each file links to the business by `target_id`.

### Reporting conventions

- The latest stage change on or before the report date determines each business's stage. Closed, Declined and Dead are inactive.
- Average time in a stage includes only businesses at that stage on the report date. Of all the businesses that entered a stage, conversion measures the share that moved directly to the next one. Each business counts once.
- An active business is stale after 30 days by default. The clock starts on the sourcing date and resets on a note, stage change, task creation or task completion.
- `--week` accepts any date in the chosen week. Reports start on Monday and end on Sunday, or today for the current week.
- Open actions due before the report date are overdue. Upcoming actions include the report date and the following seven days.

To reproduce the figures above on another day, run `weekly(db, day, today=day)` from `deal_pipeline.reports` with a freshly seeded connection and `day = date(2026, 12, 17)`.

### Excel export

The five sheets are Pipeline, Stage summary, Weekly report, Next actions and Stage history. Each has a frozen header row and filters, with amounts in AUD and dates formatted for Excel.

### Project layout

```
src/deal_pipeline/   SQLite database, records, stages, CSV import, reports, exports and CLI
app/                 Streamlit dashboard
data/sample/         fictional businesses, contacts, activities, actions and stage history
scripts/             demo recorder and screenshot capture
tests/               pytest suite
```

### Tests and CI

```bash
pytest -q
```

25 offline tests cover the database, sample import, stage changes, conversion rates, time in stage, follow-ups, weekly reports, CSV and Excel exports, the CLI, the dashboard and the demo. Two demo tests skip if Playwright is unavailable. GitHub Actions runs the suite on Python 3.11 and 3.12.

### Demo video

`python scripts/record_demo.py` records the narrated walkthrough to `docs/media/demo.mp4` and `docs/media/demo-preview.gif`. It uses Playwright with Chromium, Pillow, Piper with a local voice model and FFmpeg. `python scripts/capture_screenshots.py <app-url>` refreshes the screenshots from a running sample app.

## Licence

[MIT licence](LICENSE) © 2026 Uways Minty · [Project on GitHub](https://github.com/uwaysm/deal-pipeline-crm-lite)
