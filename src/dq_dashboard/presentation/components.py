"""Small Streamlit building blocks shared by the dashboard pages (tiles, pills, banners, tables)."""

from __future__ import annotations

import html
import re

import pandas as pd
import streamlit as st

from . import charts
from .theme import TONES, TOKENS


def esc(text: object) -> str:
    return html.escape(str(text))


def safe_key(text: str) -> str:
    """Streamlit keys double as CSS class names, so keep them to letters, digits and _."""
    return re.sub(r"[^A-Za-z0-9_]", "_", str(text))


def page_header(title: str, subtitle: str = "") -> None:
    sub = f"<p>{esc(subtitle)}</p>" if subtitle else ""
    st.html(f"<div class='dq-page-head'><h1>{esc(title)}</h1>{sub}</div>")


def section(title: str, subtitle: str = "") -> None:
    sub = f"<div class='dq-section-sub'>{esc(subtitle)}</div>" if subtitle else ""
    st.html(f"<div class='dq-section'>{esc(title)}</div>{sub}")


def pill(text: str, kind: str | None = None) -> str:
    """HTML label. ``kind`` defaults to the text (critical / major / minor)."""
    return f"<span class='dq-pill dq-pill-{esc(kind or text)}'>{esc(text)}</span>"


def banner(body_html: str, kind: str = "warn") -> None:
    """Coloured notice. ``body_html`` must already be escaped where it holds user data."""
    st.html(f"<div class='dq-banner dq-banner-{kind}'>{body_html}</div>")


def tile(key: str, value: str, label: str, hint: str, *, tone: str = "ink", mode: str = "light",
         link: str | None = None) -> bool:
    """A KPI tile: big number, label, a plain-language hint, and an optional link button.

    Returns True when the link was clicked.
    """
    colour = TOKENS[mode][TONES[tone]]
    with st.container(key=f"tile_{safe_key(key)}"):
        st.html(f"<div class='dq-num' style='color:{colour}'>{esc(value)}</div>"
                f"<div class='dq-lbl'>{esc(label)}</div><div class='dq-hint'>{esc(hint)}</div>")
        if link:
            return st.button(link, key=f"tilebtn_{safe_key(key)}", type="tertiary")
    return False


ISSUE_COLUMN_CONFIG = {
    "record_id": "Record", "severity": "Severity", "check": "Check",
    "message": st.column_config.TextColumn("Issue", width="large"),
    "enumerator_id": "Enumerator", "region": "Region", "district": "District",
    "start_time": st.column_config.DatetimeColumn("Interview start", format="D MMM YYYY, HH:mm"),
    "field": "Field", "rule_id": "Rule",
    "score": st.column_config.NumberColumn("Record score", format="%.0f"),
}

RECORD_COLUMN_CONFIG = {
    "record_id": "Record",
    "badge": st.column_config.TextColumn("Quality", help="Issues on this record, by severity"),
    "checks": st.column_config.TextColumn("Checks failed", width="medium"),
    "n_issues": None, "critical": None,
    "enumerator_id": "Enumerator", "region": "Region", "district": "District",
    "start_time": st.column_config.DatetimeColumn("Interview start", format="D MMM YYYY, HH:mm"),
    "score": st.column_config.ProgressColumn("Record score", min_value=0, max_value=100, format="%.0f",
                                             help="100 minus 50 per critical, 25 per major and "
                                                  "10 per minor issue"),
}


def show_issues(table: pd.DataFrame, drop: tuple[str, ...] = (), **kwargs) -> None:
    """Issue table with the columns a supervisor reads first on the left."""
    order = ["record_id", "severity", "check", "message", "enumerator_id", "region", "district",
             "start_time", "field", "rule_id", "score"]
    shown = table.assign(check=table["rule_type"].map(charts.label_check))
    st.dataframe(shown[[c for c in order if c not in drop]], hide_index=True, width="stretch",
                 column_config=ISSUE_COLUMN_CONFIG, **kwargs)


def selected_row(event) -> int | None:
    """Index of the row picked in a selectable st.dataframe, or None."""
    try:
        rows = event.selection.rows
    except AttributeError:
        return None
    return rows[0] if rows else None
