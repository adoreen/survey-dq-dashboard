"""Table builders for the dashboard. Pure pandas, so they are unit-tested without Streamlit."""

from __future__ import annotations

import pandas as pd

from .charts import label_check

SEVERITY_ORDER = ["critical", "major", "minor"]


def quality_badge(critical: int, major: int, minor: int) -> str:
    """Compact per-record summary, for example ``"1 critical · 2 major"`` or ``"✓ clean"``."""
    parts = [f"{n} {name}" for n, name in ((critical, "critical"), (major, "major"), (minor, "minor"))
             if n]
    return " · ".join(parts) if parts else "✓ clean"


def record_summary(issues: pd.DataFrame, records: pd.DataFrame) -> pd.DataFrame:
    """One row per flagged record: badge, the checks it failed, and who collected it.

    Sorted worst first (lowest score, then most critical issues).
    """
    if issues.empty:
        return pd.DataFrame(columns=["record_id", "badge", "checks", "n_issues", "enumerator_id",
                                     "region", "district", "start_time", "score", "critical"])
    issues = issues[["record_id", "severity", "rule_type"]]
    counts = pd.crosstab(issues["record_id"], issues["severity"]).reindex(
        columns=SEVERITY_ORDER, fill_value=0)
    checks = (issues.assign(check=issues["rule_type"].map(label_check))
              .groupby("record_id")["check"].agg(lambda s: ", ".join(dict.fromkeys(s)))
              .rename("checks"))
    table = counts.join(checks).reset_index()
    table["badge"] = [quality_badge(c, j, m) for c, j, m in
                      zip(table["critical"], table["major"], table["minor"])]
    table["n_issues"] = table[SEVERITY_ORDER].sum(axis=1)
    context = records[["record_id", "enumerator_id", "region", "district", "start_time", "score"]]
    table = table.merge(context, on="record_id", how="left")
    table = table.sort_values(["score", "critical", "record_id"], ascending=[True, False, True])
    return table[["record_id", "badge", "checks", "n_issues", "enumerator_id", "region",
                  "district", "start_time", "score", "critical"]].reset_index(drop=True)


def top_checks(issues: pd.DataFrame, rules: list, n: int = 8) -> pd.DataFrame:
    """The rules failing most often: what is systematically wrong, before any single record.

    ``rules`` is ``ValidationResult.rules_run`` (for descriptions and severities).
    """
    columns = ["rank", "rule_id", "check", "description", "severity", "issues", "records"]
    if issues.empty:
        return pd.DataFrame(columns=columns)
    info = {r.rule_id: (r.description, r.severity.value) for r in rules}
    grouped = issues.groupby("rule_id")
    table = pd.DataFrame({
        "rule_type": grouped["rule_type"].first(),
        "issues": grouped.size(),
        "records": grouped["record_id"].nunique(),
    }).reset_index()
    table["check"] = table["rule_type"].map(label_check)
    table["description"] = table["rule_id"].map(lambda r: info.get(r, ("", ""))[0])
    table["severity"] = table["rule_id"].map(lambda r: info.get(r, ("", "major"))[1])
    table = table.sort_values(["records", "issues", "rule_id"], ascending=[False, False, True]).head(n)
    table["rank"] = range(1, len(table) + 1)
    return table[columns].reset_index(drop=True)


def filter_issues(table: pd.DataFrame, *, rules: list[str] | None = None,
                  severity: str | None = None, search: str = "") -> pd.DataFrame:
    """Narrow an issue table (as from ReportGenerator.issues_table) for the records page."""
    if rules:
        table = table[table["rule_id"].isin(rules)]
    if severity:
        table = table[table["severity"] == severity]
    if search:
        hit = table.astype(str).apply(lambda c: c.str.contains(search, case=False, regex=False))
        table = table[hit.any(axis=1)]
    return table
