"""Local deal workspace. Run from the repository root with Streamlit."""

import os
import sqlite3
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from deal_pipeline import repository as repo
from deal_pipeline.db import connect
from deal_pipeline.export import MONEY, csv_bytes, report_csv, workbook
from deal_pipeline.reports import Snapshot, snapshot, weekly
from deal_pipeline.seed import seed
from deal_pipeline.stages import TERMINAL, move, stages

ROOT = Path(__file__).resolve().parents[1]
DB = Path(os.getenv("DEAL_PIPELINE_DB", ROOT / "data/pipeline.sqlite"))
TODAY = date.today()

st.set_page_config(
    page_title="Deal Pipeline", layout="wide", page_icon=":material/account_tree:"
)


def table(rows: list[repo.Record], fields: list[str] | None = None) -> None:
    if not rows:
        st.caption("No records to show.")
        return
    data = pd.DataFrame(rows, columns=fields)
    for col in MONEY:
        if col in data:
            data[col] = data[col].map(lambda n: f"A${n:,}")
    if "conversion" in data:
        data["conversion"] = data["conversion"].map(
            lambda n: "—" if pd.isna(n) else f"{n:.1%}"
        )
    data.columns = [
        k.replace("_", " ").capitalize().replace("Ebitda", "EBITDA") for k in data
    ]
    st.dataframe(data, hide_index=True, width="stretch")


def saved(message: str) -> None:
    st.session_state["notice"] = message
    st.rerun()


def dashboard(snap: Snapshot) -> None:
    active = [r for r in snap.pipeline if r["stage"] not in TERMINAL]
    for col, (label, count) in zip(
        st.columns(4),
        [
            ("Active targets", len(active)),
            ("LOIs", sum(r["stage"] == "LOI" for r in active)),
            ("Overdue actions", len(snap.overdue)),
            ("Stale targets", len(snap.stale)),
        ],
    ):
        col.metric(label, count, border=True)
    left, right = st.columns([1.6, 1])
    with left.container(border=True):
        st.subheader("Targets by stage")
        chart = go.Figure(
            go.Bar(
                x=[s["count"] for s in snap.summary],
                y=[s["stage"] for s in snap.summary],
                orientation="h",
                texttemplate="%{x}",
                textposition="outside",
                cliponaxis=False,
                marker_color=[
                    "#9eaaa9" if s["stage"] in TERMINAL else "#087d70"
                    for s in snap.summary
                ],
                hovertemplate="%{y} · %{x} targets<extra></extra>",
            )
        )
        chart.update_yaxes(autorange="reversed")
        chart.update_xaxes(visible=False)
        chart.update_layout(
            height=370, bargap=0.38, margin={"l": 0, "r": 30, "t": 4, "b": 4}
        )
        st.plotly_chart(chart, config={"displayModeBar": False})
    with right.container(border=True):
        st.subheader("Deal sources")
        if snap.sources:
            pie = go.Figure(
                go.Pie(
                    labels=[r["source"] for r in snap.sources],
                    values=[r["count"] for r in snap.sources],
                    hole=0.66,
                    textinfo="value",
                    marker_colors=["#087d70", "#e7a34f", "#365879", "#8bc7bb"],
                )
            )
            pie.update_layout(
                height=370,
                margin={"l": 12, "r": 12, "t": 8, "b": 8},
                annotations=[
                    {
                        "text": str(len(snap.pipeline)),
                        "showarrow": False,
                        "font_size": 28,
                    }
                ],
                legend={"orientation": "h", "x": 0.5, "xanchor": "center", "y": -0.05},
            )
            st.plotly_chart(pie, config={"displayModeBar": False})
        else:
            st.info("Add a target to start tracking sources.")
    st.subheader("Overdue actions")
    table(snap.overdue, ["name", "description", "due_date"])
    st.subheader("Stale targets")
    table(snap.stale, ["name", "stage", "last_activity", "owner", "priority"])
    st.subheader("Stage summary")
    st.caption(
        "Conversion counts distinct entrants who moved directly to the next stage. Average days measures time in the current stage."
    )
    table(snap.summary)


def target_form(db: sqlite3.Connection, row: repo.Record | None = None) -> None:
    item = row or {}
    with st.form(f"target-{item.get('id', 'new')}", clear_on_submit=not row):
        name = st.text_input("Business name", item.get("name", ""))
        a, b, c = st.columns(3)
        industry = a.text_input("Industry", item.get("industry", ""))
        state = b.text_input("State", item.get("state", "WA"))
        suburb = c.text_input("Suburb", item.get("suburb", ""))
        money = {
            k: col.number_input(
                label + " (A$)",
                value=item.get(k, 0),
                step=1000,
                min_value=None if k == "ebitda" else 0,
            )
            for k, label, col in zip(
                MONEY, ["Revenue", "EBITDA", "Asking price"], st.columns(3)
            )
        }
        a, b, c = st.columns(3)
        source = a.selectbox(
            "Source",
            repo.SOURCES,
            index=repo.SOURCES.index(item.get("source", repo.SOURCES[0])),
        )
        owner = b.text_input("Owner", item.get("owner", "Unassigned"))
        priority = c.selectbox(
            "Priority",
            repo.PRIORITIES,
            index=repo.PRIORITIES.index(item.get("priority", "Medium")),
        )
        sourced = st.date_input(
            "Date sourced",
            value=date.fromisoformat(item["date_sourced"]) if row else TODAY,
            max_value=TODAY,
        )
        if st.form_submit_button(
            "Save changes" if row else "Add target", type="primary"
        ):
            values = dict(
                name=name,
                industry=industry,
                state=state.upper(),
                suburb=suburb,
                source=source,
                owner=owner,
                priority=priority,
                date_sourced=sourced,
                **money,
            )
            if row:
                repo.update(db, "targets", item["id"], **values)
                saved("Target updated")
            else:
                repo.add_target(db, **values)
                saved("Target added to Sourced")


def detail(db: sqlite3.Connection, row: repo.Record) -> None:
    key = row["id"]
    st.subheader(row["name"])
    st.caption(
        f"{row['stage']}  ·  {row['days_in_stage']} days in stage  ·  {row['owner']}  ·  {row['suburb']}, {row['state']}"
    )
    with st.expander("Target details and editing"):
        target_form(db, row)
        if st.checkbox(
            "Delete this target and all its records", key=f"confirm-{key}"
        ) and st.button("Confirm deletion", key=f"delete-{key}"):
            repo.delete(db, "targets", key)
            saved("Target deleted")
    notes, actions, contacts, history = st.tabs(
        ["Activity", "Next actions", "Contacts", "Stage history"]
    )
    with notes:
        with st.form(f"note-{key}", clear_on_submit=True):
            kind = st.selectbox(
                "Activity type", ["Note", "Call", "Email sent", "Meeting"]
            )
            text = st.text_area("Activity notes")
            if st.form_submit_button("Log note"):
                repo.add_note(db, key, text, kind)
                saved("Note logged")
        for note in repo.related(db, "notes", key):
            st.caption(
                f"{note['logged_at'].replace('T', ' ')} · {note['activity_type']}"
            )
            st.text(note["text"])
    with actions:
        with st.form(f"action-{key}", clear_on_submit=True):
            task = st.text_input("Description")
            due = st.date_input("Due date", TODAY + timedelta(days=1))
            if st.form_submit_button("Add next action"):
                repo.add_action(db, key, task, due)
                saved("Action added")
        for action in repo.related(db, "actions", key):
            a, b = st.columns([4, 1])
            a.text(f"{action['due_date']} · {action['description']}")
            if action["done"]:
                b.caption("Done")
            elif b.button("Mark done", key=f"done-{key}-{action['id']}"):
                repo.update(db, "actions", action["id"], completed_on=TODAY)
                saved("Action completed")
    with contacts:
        table(repo.related(db, "contacts", key), ["name", "role"])
        with st.form(f"contact-{key}", clear_on_submit=True):
            name = st.text_input("Contact name")
            role = st.selectbox("Role", ["Owner", "Broker", "Adviser", "Intermediary"])
            if st.form_submit_button("Add contact"):
                repo.add_contact(db, key, name, role)
                saved("Contact added")
    with history:
        if row["stage"] not in TERMINAL:
            with st.form(f"move-{key}-{row['stage']}"):
                choices = [s for s in stages(db) if s != row["stage"]]
                stage = st.selectbox(
                    "New stage", choices, index=stages(db).index(row["stage"])
                )
                reason = st.text_input("Reason (required for Declined or Dead)")
                if st.form_submit_button("Move target"):
                    move(db, key, stage, reason)
                    saved(f"Moved to {stage}")
        table(
            repo.related(db, "history", key),
            ["changed_at", "from_stage", "to_stage", "reason"],
        )


def pipeline(db: sqlite3.Connection, snap: Snapshot) -> None:
    with st.expander("Add a target"):
        target_form(db)
    search = st.text_input("Search businesses", placeholder="Business name")
    filters = {}
    for col, field in zip(
        st.columns(5), ["stage", "industry", "state", "source", "priority"]
    ):
        options = (
            stages(db)
            if field == "stage"
            else sorted({r[field] for r in snap.pipeline})
        )
        selected = col.selectbox(
            field.capitalize(),
            options,
            index=None,
            placeholder="All",
            key="filter-" + field,
        )
        if selected:
            filters[field] = selected
    filtered = {r["id"] for r in repo.targets(db, search, **filters)}
    rows = {r["id"]: r for r in snap.pipeline if r["id"] in filtered}
    st.caption(f"{len(rows)} of {len(snap.pipeline)} targets")
    table(
        list(rows.values()),
        [
            "name",
            "stage",
            "priority",
            "ebitda",
            "asking_price",
            "industry",
            "state",
            "owner",
            "last_activity",
        ],
    )
    if rows:
        st.download_button(
            "Filtered pipeline CSV",
            csv_bytes(list(rows.values())),
            "pipeline.csv",
            "text/csv",
        )
        key = st.selectbox(
            "Select a target",
            list(rows),
            format_func=lambda i: f"{i} · {rows[i]['name']}",
        )
        detail(db, rows[key])


def report(db: sqlite3.Connection, days: int) -> None:
    week = st.date_input("Week containing", TODAY, max_value=TODAY)
    snap, sections = weekly(db, week, days)
    start = week - timedelta(days=week.weekday())
    st.caption(
        f"{start:%d %b %Y} – {snap.as_of:%d %b %Y} · Upcoming actions include the report date and the next seven days."
    )
    a, b, c = st.columns(3)
    a.download_button(
        "Excel workbook",
        workbook(db, week, days),
        "weekly_pipeline.xlsx",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        type="primary",
    )
    b.download_button(
        "Weekly report CSV", report_csv(db, week, days), "weekly.csv", "text/csv"
    )
    c.download_button(
        "Pipeline CSV", csv_bytes(snap.pipeline), "pipeline.csv", "text/csv"
    )
    for title, rows in sections.items():
        st.subheader(title)
        table(rows)


def main() -> None:
    first = not DB.exists()
    with closing(connect(DB)) as db:
        if first:
            seed(db, ROOT / "data/sample/sample_pipeline.csv")
        with st.sidebar:
            st.header("Deal Pipeline")
            page = st.radio(
                "Workspace",
                ["Dashboard", "Pipeline", "Weekly report"],
                label_visibility="collapsed",
            )
            st.divider()
            days = st.number_input("Stale after (days)", min_value=1, value=30)
            st.caption(
                "Activity includes notes, stage changes and actions. Closed, Declined and Dead targets are inactive."
            )
            st.caption("Local SQLite · AUD · Fictional sample data on first launch")
        st.title(page)
        if "notice" in st.session_state:
            st.success(st.session_state.pop("notice"))
        if page == "Weekly report":
            report(db, days)
        elif page == "Pipeline":
            pipeline(db, snapshot(db, TODAY, days))
        else:
            st.caption(f"{TODAY:%A, %d %B %Y}  ·  All values in Australian dollars")
            dashboard(snapshot(db, TODAY, days))


try:
    main()
except (ValueError, sqlite3.Error) as error:
    st.error(str(error))
