# Deal Pipeline CRM Lite

An offline SQLite deal tracker with a Streamlit dashboard and weekly CSV and Excel reports in AUD.

## Run with Python 3.11+

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
pytest -q
streamlit run app/streamlit_app.py
```

The app seeds fictional sample data on first launch. For CLI-only use, run the first command once on an empty database.

```bash
deal-pipeline init --db data/pipeline.sqlite --seed data/sample/sample_pipeline.csv
deal-pipeline report --db data/pipeline.sqlite --week 2026-12-14 --out exports/weekly_pipeline.xlsx
```
