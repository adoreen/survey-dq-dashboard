"""Plotly figure builders for the dashboard.

Colour rules: one series is slot-1 accent blue (matching the app theme); the weakest enumerators are highlighted in
slot-2 orange with everything else in muted grey; magnitude uses a single-hue blue ramp.
Both colours were checked with the dataviz palette validator, in light (surface #fafaf8)
and dark (surface #14161c) mode: all six checks pass.
Every chart has a table twin in the app, so no value depends on hover alone.
"""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

THEMES = {
    "light": {
        "series1": "#3d62b5", "series2": "#eb6834", "muted_mark": "#c9c9d3",
        "ink": "#1a1a2e", "ink2": "#3d3d5c", "muted": "#6b6b8a",
        "grid": "#e8e8e2", "axis": "#d0d0da", "surface": "#fafaf8",
        "ramp": ["#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5", "#256abf", "#184f95", "#0d366b"],
    },
    "dark": {
        "series1": "#6d8fd6", "series2": "#d95926", "muted_mark": "#454a58",
        "ink": "#ecedf2", "ink2": "#c5c7d4", "muted": "#9a9db0",
        "grid": "#262a33", "axis": "#343946", "surface": "#14161c",
        # near-zero recedes toward the dark surface
        "ramp": ["#1d2a3a", "#104281", "#1c5cab", "#2a78d6", "#5598e7", "#86b6ef", "#cde2fb"],
    },
}
FONT = 'Inter, system-ui, -apple-system, "Segoe UI", sans-serif'
CHECK_LABELS = {
    "range": "Out of range", "missing": "Missing value", "consistency": "Inconsistent answers",
    "skip_logic": "Skip-logic error", "duration": "Interview duration",
    "timeliness": "Late upload", "duplicate": "Duplicate", "outlier": "Outlier", "isolation_forest": "Unusual combination",
}


def label_check(rule_type: str) -> str:
    return CHECK_LABELS.get(rule_type, rule_type.replace("_", " ").capitalize())


def _layout(fig: go.Figure, mode: str, height: int, **extra) -> go.Figure:
    t = THEMES[mode]
    settings = dict(
        height=height, margin=dict(l=8, r=16, t=8, b=8),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family=FONT, size=13, color=t["ink2"]),
        hoverlabel=dict(bgcolor=t["surface"], bordercolor=t["axis"],
                        font=dict(family=FONT, color=t["ink"])),
        barcornerradius=4, bargap=0.35, showlegend=False)
    fig.update_layout(**{**settings, **extra})
    axis = dict(gridcolor=t["grid"], linecolor=t["axis"], zerolinecolor=t["axis"],
                tickfont=dict(color=t["muted"]), title_font=dict(color=t["ink2"]),
                automargin=True, title_standoff=8)
    fig.update_xaxes(**axis)
    fig.update_yaxes(**axis)
    return fig


def issues_by_check(issues: pd.DataFrame, mode: str = "light") -> go.Figure:
    """Horizontal ranked bars: number of issues per check type."""
    counts = issues["rule_type"].map(label_check).value_counts().sort_values()
    fig = go.Figure(go.Bar(
        x=counts.values, y=counts.index, orientation="h",
        marker_color=THEMES[mode]["series1"],
        hovertemplate="<b>%{y}</b><br>%{x:,} issues<extra></extra>"))
    fig = _layout(fig, mode, height=max(220, 44 * len(counts) + 40))
    fig.update_xaxes(title="Issues", showgrid=True)
    fig.update_yaxes(showgrid=False)
    return fig


def daily_flag_rate(records: pd.DataFrame, mode: str = "light") -> go.Figure:
    """Line: share of each day's submissions that have at least one issue."""
    data = records.dropna(subset=["start_time"]).assign(
        day=lambda d: pd.to_datetime(d["start_time"]).dt.normalize(),
        flagged=lambda d: d["n_issues"] > 0)
    daily = data.groupby("day").agg(submissions=("record_id", "size"), flagged=("flagged", "sum"))
    daily["rate"] = daily["flagged"] / daily["submissions"]
    fig = go.Figure(go.Scatter(
        x=daily.index, y=daily["rate"], mode="lines+markers",
        line=dict(color=THEMES[mode]["series1"], width=2),
        marker=dict(size=8, color=THEMES[mode]["series1"],
                    line=dict(width=2, color=THEMES[mode]["surface"])),
        customdata=daily[["flagged", "submissions"]],
        hovertemplate="<b>%{x|%d %b %Y}</b><br>%{y:.1%} flagged"
                      "<br>%{customdata[0]:,} of %{customdata[1]:,} submissions<extra></extra>"))
    fig = _layout(fig, mode, height=300, hovermode="x")
    fig.update_yaxes(title="Submissions flagged", tickformat=".0%", rangemode="tozero")
    fig.update_xaxes(showgrid=False, showspikes=True, spikemode="across", spikethickness=1,
                     spikedash="solid", spikecolor=THEMES[mode]["axis"])
    return fig


def enumerator_flag_rates(enumerators: pd.DataFrame, weakest: list[str],
                          mode: str = "light") -> go.Figure:
    """Ranked bars of flag rate per enumerator; the weakest are highlighted."""
    t = THEMES[mode]
    data = enumerators.sort_values("flag_rate")
    fig = go.Figure()
    for name, mask, colour in (("Other enumerators", ~data["enumerator_id"].isin(weakest), t["muted_mark"]),
                               (f"Weakest {len(weakest)}", data["enumerator_id"].isin(weakest), t["series2"])):
        part = data[mask]
        fig.add_bar(
            x=part["flag_rate"], y=part["enumerator_id"], orientation="h", name=name,
            marker_color=colour,
            customdata=part[["region", "submissions", "flagged", "score"]],
            hovertemplate="<b>%{y}</b> · %{customdata[0]}<br>%{x:.1%} of submissions flagged"
                          "<br>%{customdata[2]:,} of %{customdata[1]:,}"
                          "<br>Quality score %{customdata[3]:.1f}<extra></extra>")
    fig = _layout(fig, mode, height=max(300, 26 * len(data) + 80), showlegend=True, barmode="overlay",
                  legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0, font=dict(color=t["ink2"])))
    fig.update_yaxes(categoryorder="array", categoryarray=data["enumerator_id"].tolist(), showgrid=False)
    fig.update_xaxes(title="Submissions with at least one issue", tickformat=".0%")
    return fig


def region_flag_rates(regions: pd.DataFrame, mode: str = "light") -> go.Figure:
    data = regions.sort_values("flag_rate")
    fig = go.Figure(go.Bar(
        x=data["flag_rate"], y=data["region"], orientation="h",
        marker_color=THEMES[mode]["series1"],
        customdata=data[["submissions", "flagged", "score"]],
        hovertemplate="<b>%{y}</b><br>%{x:.1%} flagged (%{customdata[1]:,} of %{customdata[0]:,})"
                      "<br>Quality score %{customdata[2]:.1f}<extra></extra>"))
    fig = _layout(fig, mode, height=max(220, 50 * len(data) + 60))
    fig.update_xaxes(title="Submissions with at least one issue", tickformat=".0%")
    fig.update_yaxes(showgrid=False)
    return fig


def region_check_heatmap(issues: pd.DataFrame, records: pd.DataFrame,
                         mode: str = "light") -> go.Figure:
    """Issues per 100 submissions, region × check type (single-hue ramp)."""
    table = issues_per_100(issues, records)
    fig = go.Figure(go.Heatmap(
        z=table.values, x=table.columns, y=table.index,
        colorscale=[[i / (len(THEMES[mode]["ramp"]) - 1), c]
                    for i, c in enumerate(THEMES[mode]["ramp"])],
        zmin=0, xgap=2, ygap=2, texttemplate="%{z:.1f}",
        colorbar=dict(title=dict(text="per 100", font=dict(color=THEMES[mode]["ink2"])),
                      tickfont=dict(color=THEMES[mode]["muted"]), thickness=12, outlinewidth=0),
        hovertemplate="<b>%{y}</b> · %{x}<br>%{z:.1f} issues per 100 submissions<extra></extra>"))
    fig = _layout(fig, mode, height=max(220, 56 * len(table) + 90))
    fig.update_xaxes(showgrid=False, side="top")
    fig.update_yaxes(showgrid=False, autorange="reversed")
    return fig


def issues_per_100(issues: pd.DataFrame, records: pd.DataFrame) -> pd.DataFrame:
    """Region × check-type table of issues per 100 submissions (the heatmap's table view)."""
    per_region = records.groupby("region")["record_id"].size()
    merged = issues.merge(records[["record_id", "region"]], on="record_id", how="left")
    counts = pd.crosstab(merged["region"], merged["rule_type"].map(label_check))
    counts = counts.reindex(per_region.index, fill_value=0)
    return (counts.div(per_region, axis=0) * 100).round(1)


def daily_submissions(records: pd.DataFrame, mode: str = "light") -> go.Figure:
    """Bars: interviews collected per day. A falling tail means fieldwork is slowing."""
    data = records.dropna(subset=["start_time"])
    daily = (pd.to_datetime(data["start_time"]).dt.normalize().value_counts().sort_index())
    fig = go.Figure(go.Bar(
        x=daily.index, y=daily.values, marker_color=THEMES[mode]["series1"],
        hovertemplate="<b>%{x|%d %b %Y}</b><br>%{y:,} interviews<extra></extra>"))
    fig = _layout(fig, mode, height=280, bargap=0.25)
    fig.update_yaxes(title="Interviews", rangemode="tozero")
    fig.update_xaxes(showgrid=False)
    return fig
