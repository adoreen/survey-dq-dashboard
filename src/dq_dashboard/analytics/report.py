"""ReportGenerator: downloadable issue reports (CSV and a multi-sheet Excel workbook)."""

from __future__ import annotations

import io
from datetime import datetime
from pathlib import Path

import pandas as pd

from .scoring import QualityReport

ISSUE_REPORT_COLUMNS = ["record_id", "enumerator_id", "region", "district", "start_time",
                        "rule_id", "rule_type", "severity", "field", "message", "score"]


class ReportGenerator:
    """Builds reports from a scored validation run. All outputs are bytes, ready to download."""

    def __init__(self, quality: QualityReport) -> None:
        self._quality = quality
        self._result = quality.result

    # ------------------------------------------------------------------ tables
    def issues_table(self, enumerator_id: str | None = None) -> pd.DataFrame:
        """One row per issue with the context a supervisor needs to follow it up."""
        context = self._quality.records[["record_id", "enumerator_id", "region", "district",
                                         "start_time", "score"]]
        table = self._result.issues_frame.merge(context, on="record_id", how="left")
        if enumerator_id is not None:
            table = table[table["enumerator_id"] == enumerator_id]
        severity_order = {"critical": 0, "major": 1, "minor": 2}
        return (table.assign(_s=table["severity"].map(severity_order))
                .sort_values(["enumerator_id", "_s", "record_id"])
                .drop(columns="_s")[ISSUE_REPORT_COLUMNS]
                .reset_index(drop=True))

    def summary_table(self) -> pd.DataFrame:
        q, r = self._quality, self._result
        rows = [
            ("Source file", r.dataset.source_name),
            ("Format", r.dataset.source_format),
            ("Generated", datetime.now().strftime("%Y-%m-%d %H:%M")),
            ("Records", len(r.dataset)),
            ("Records with issues", len(r.flagged_record_ids)),
            ("Share of records with issues", f"{r.flag_rate:.1%}"),
            ("Total issues", len(r.issues)),
            ("Overall quality score", round(q.overall_score, 1)),
            ("Weakest enumerators", ", ".join(q.weakest_enumerators(3))),
            ("Rules run", len(r.rules_run)),
            ("Rules skipped", len(r.skipped_rules)),
        ]
        rows += [(f"Issues: {k}", int(v)) for k, v in r.counts_by("rule_type").items()]
        return pd.DataFrame(rows, columns=["Item", "Value"])

    def rules_table(self) -> pd.DataFrame:
        rows = [(rule.rule_id, rule.rule_type, rule.severity.value, rule.description, "ran")
                for rule in self._result.rules_run]
        rows += [(rid, "", "", reason, "skipped")
                 for rid, reason in self._result.skipped_rules.items()]
        return pd.DataFrame(rows, columns=["rule_id", "type", "severity", "description", "status"])

    # ------------------------------------------------------------------ outputs
    def issues_csv(self, enumerator_id: str | None = None) -> bytes:
        return self.issues_table(enumerator_id).to_csv(index=False).encode("utf-8-sig")

    def excel(self) -> bytes:
        """Workbook: Summary, Enumerators, Regions, Issues, Flagged records, Rules."""
        frame = self._result.dataset.frame
        id_col = self._result.dataset.columns.record_id
        flagged = frame[frame[id_col].isin(self._result.flagged_record_ids)]
        sheets = {
            "Summary": self.summary_table(),
            "Enumerators": self._quality.enumerators,
            "Regions": self._quality.regions,
            "Issues": self.issues_table(),
            "Flagged records": flagged,
            "Rules": self.rules_table(),
        }
        buffer = io.BytesIO()
        with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
            for name, table in sheets.items():
                table.to_excel(writer, sheet_name=name, index=False)
                sheet = writer.sheets[name]
                sheet.freeze_panes = "A2"
                for i, col in enumerate(table.columns, start=1):
                    width = max(len(str(col)), *(len(str(v)) for v in table[col].head(200))) \
                        if len(table) else len(str(col))
                    sheet.column_dimensions[sheet.cell(1, i).column_letter].width = min(width + 2, 60)
        return buffer.getvalue()

    def write(self, out_dir: str | Path, stem: str = "dq_report") -> dict[str, Path]:
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        paths = {"csv": out / f"{stem}_issues.csv", "xlsx": out / f"{stem}.xlsx"}
        paths["csv"].write_bytes(self.issues_csv())
        paths["xlsx"].write_bytes(self.excel())
        return paths
