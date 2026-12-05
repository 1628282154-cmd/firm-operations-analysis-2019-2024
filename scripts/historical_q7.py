"""Question 7 historical-cutoff panel rebuild and comparisons."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from scripts.metrics_q4 import (
    calculate_operating_metrics,
    check_asset_liability_ratio,
    calculate_roe_reference,
    calculate_roe_selected_prior,
    finalize_qualified_panel,
)
from scripts.panel_build import build_q3


METRICS = [
    "profit_margin_calc",
    "asset_liability_ratio_calc",
    "revenue_per_employee_calc",
    "revenue_growth_calc",
]
ORIGINAL_INDICATORS = [
    "original_asset_liability_ratio",
    "original_roe",
    "original_current_ratio",
    "original_quick_ratio",
]
ROE_FIELDS = [
    "roe_reference_recalc",
    "prior_reference_report_id",
    "roe_selected_recalc",
    "prior_selected_report_id",
]


@dataclass
class HistoricalSnapshot:
    cutoff: pd.Timestamp
    q3: object
    qualified: pd.DataFrame
    rejected: pd.DataFrame


def build_snapshot(
    cleaned_tables: dict[str, pd.DataFrame],
    identity_rejections: pd.DataFrame,
    cutoff: str | pd.Timestamp,
) -> HistoricalSnapshot:
    cutoff = pd.Timestamp(cutoff)
    q3 = build_q3(cleaned_tables, identity_rejections, cutoff)
    panel = calculate_operating_metrics(q3.panel)
    panel = check_asset_liability_ratio(panel)
    panel = calculate_roe_reference(panel, q3.reconciliation.reports)
    panel = calculate_roe_selected_prior(panel)
    qualified, rejected = finalize_qualified_panel(panel)
    metadata = q3.reconciliation.reports[
        ["report_id", "supersedes_report_id"]
    ].drop_duplicates("report_id")
    qualified = qualified.merge(metadata, on="report_id", how="left")
    return HistoricalSnapshot(cutoff, q3, qualified, rejected)


def _both_missing(left: pd.Series, right: pd.Series) -> pd.Series:
    return left.isna() & right.isna()


def _change_status(
    left: pd.Series,
    right: pd.Series,
    *,
    numeric_tolerance: float | None = None,
) -> pd.Series:
    both_missing = _both_missing(left, right)
    left_missing = left.isna() & right.notna()
    right_missing = left.notna() & right.isna()
    if numeric_tolerance is None:
        same = left.astype(str).eq(right.astype(str))
    else:
        same = np.isclose(
            left.astype(float),
            right.astype(float),
            rtol=0,
            atol=numeric_tolerance,
            equal_nan=False,
        )
    return pd.Series(
        np.select(
            [both_missing, left_missing, right_missing, same],
            ["both_missing", "only_early", "only_base", "same"],
            default="changed",
        ),
        index=left.index,
    )


def compare_target_years(
    early: HistoricalSnapshot,
    base_qualified: pd.DataFrame,
    target_year: int,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    early_year = early.qualified.loc[
        early.qualified["report_year"].eq(target_year)
    ].copy()
    base_year = base_qualified.loc[
        base_qualified["report_year"].eq(target_year)
    ].copy()
    common = early_year.merge(
        base_year,
        on="firm_id",
        how="inner",
        suffixes=("_early", "_base"),
    )
    comparison_fields = [
        "report_id",
        *METRICS,
        "industry",
        "district",
        "enterprise_type",
        "is_key",
        "profile_record_id",
        "profile_version",
        "profile_published_date",
        "profile_valid_from",
        "profile_valid_to",
        "list_record_id",
        "list_version",
        "list_published_date",
        *ORIGINAL_INDICATORS,
        *ROE_FIELDS,
        "roe_reference_check",
        "roe_selected_check",
        "indicator_published_date",
    ]
    for field in comparison_fields:
        if field == "report_id":
            common[f"{field}_change"] = _change_status(
                common[f"{field}_early"], common[f"{field}_base"]
            )
        elif field in [*METRICS, *ORIGINAL_INDICATORS, *ROE_FIELDS[:1], *ROE_FIELDS[2:3]]:
            common[f"{field}_change"] = _change_status(
                common[f"{field}_early"],
                common[f"{field}_base"],
                numeric_tolerance=1e-8,
            )
        else:
            common[f"{field}_change"] = _change_status(
                common[f"{field}_early"], common[f"{field}_base"]
            )
    common["report_directly_supersedes_early"] = (
        common["report_id_change"].eq("changed")
        & common["supersedes_report_id_base"].fillna("").eq(common["report_id_early"])
    )
    both_ids = set(early_year["firm_id"]) & set(base_year["firm_id"])
    early_only_ids = set(early_year["firm_id"]) - set(base_year["firm_id"])
    base_only_ids = set(base_year["firm_id"]) - set(early_year["firm_id"])
    scope_frames = []
    if early_only_ids:
        scope_frames.append(
            early_year.loc[
                early_year["firm_id"].isin(early_only_ids),
                ["firm_id", "report_id"],
            ].assign(target_year=target_year, scope="only_early")
        )
    if base_only_ids:
        scope_frames.append(
            base_year.loc[
                base_year["firm_id"].isin(base_only_ids),
                ["firm_id", "report_id"],
            ].assign(target_year=target_year, scope="only_base")
        )
    return common, pd.concat(scope_frames, ignore_index=True)


def scope_summary(
    early: HistoricalSnapshot,
    base_qualified: pd.DataFrame,
    target_year: int,
) -> pd.DataFrame:
    early_year = early.qualified.loc[
        early.qualified["report_year"].eq(target_year)
    ]
    base_year = base_qualified.loc[
        base_qualified["report_year"].eq(target_year)
    ]
    early_ids = set(early_year["firm_id"])
    base_ids = set(base_year["firm_id"])
    return pd.DataFrame(
        [
            {
                "target_year": target_year,
                "early_cutoff": early.cutoff,
                "early_panel_rows": len(early.qualified),
                "early_panel_firms": early.qualified["firm_id"].nunique(),
                "base_panel_rows": len(base_qualified),
                "base_panel_firms": base_qualified["firm_id"].nunique(),
                "target_early_firms": len(early_ids),
                "target_base_firms": len(base_ids),
                "both": len(early_ids & base_ids),
                "only_early": len(early_ids - base_ids),
                "only_base": len(base_ids - early_ids),
            }
        ]
    )


def report_revision_summary(common: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    summary = (
        common.groupby("report_year_base")["report_id_change"]
        .value_counts()
        .unstack(fill_value=0)
        .reset_index()
    )
    changed = common.loc[
        common["report_id_change"].eq("changed"),
        [
            "firm_id",
            "report_year_base",
            "report_id_early",
            "report_id_base",
            "supersedes_report_id_base",
            "report_directly_supersedes_early",
            "revenue_early",
            "revenue_base",
        ],
    ].copy()
    return summary, changed


def indicator_change_summary(
    common: pd.DataFrame,
    early_cutoff: str | pd.Timestamp,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    early_cutoff = pd.Timestamp(early_cutoff)
    summary_rows: list[dict[str, object]] = []
    for field in ORIGINAL_INDICATORS:
        counts = common[f"{field}_change"].value_counts()
        summary_rows.append(
            {
                "target_year": int(common["report_year_base"].iloc[0]),
                "field": field,
                "same": int(counts.get("same", 0)),
                "changed": int(counts.get("changed", 0)),
                "only_early": int(counts.get("only_early", 0)),
                "only_base": int(counts.get("only_base", 0)),
                "both_missing": int(counts.get("both_missing", 0)),
            }
        )
    summary = pd.DataFrame(summary_rows)
    same_report = common.loc[common["report_id_change"].eq("same")].copy()
    late_indicator = same_report.loc[
        same_report["indicator_published_date_early"].isna()
        & same_report["indicator_published_date_base"].notna()
        & same_report["indicator_published_date_base"].gt(early_cutoff)
    ].copy()
    return summary, late_indicator, same_report


def attribute_change_summary(common: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    def classify(early: pd.Series, base: pd.Series, unknown_values: set[str]) -> pd.Series:
        early_known = early.notna() & ~early.isin(unknown_values)
        base_known = base.notna() & ~base.isin(unknown_values)
        same = early.astype(str).eq(base.astype(str))
        return pd.Series(
            np.select(
                [
                    ~early_known & base_known,
                    early_known & ~base_known,
                    early_known & base_known & ~same,
                    ~early_known & ~base_known,
                    same,
                ],
                [
                    "unknown_to_known",
                    "known_to_unknown",
                    "known_changed",
                    "both_unknown",
                    "same",
                ],
                default="other_change",
            ),
            index=early.index,
        )

    common = common.copy()
    common["industry_change_class"] = classify(
        common["industry_early"],
        common["industry_base"],
        {"", "未知"},
    )
    common["key_change_class"] = classify(
        common["is_key_early"],
        common["is_key_base"],
        {"", "未知"},
    )
    summary = pd.concat(
        [
            common.groupby("industry_change_class").size().rename("industry"),
            common.groupby("key_change_class").size().rename("key"),
        ],
        axis=1,
    ).fillna(0).astype(int).reset_index().rename(columns={"index": "change_class"})
    changed = common.loc[
        ~common["industry_change_class"].isin(["same", "both_unknown"])
        | ~common["key_change_class"].isin(["same", "both_unknown"]),
        [
            "firm_id",
            "report_year_base",
            "industry_early",
            "industry_base",
            "industry_change_class",
            "profile_record_id_early",
            "profile_record_id_base",
            "profile_version_base",
            "profile_published_date_base",
            "is_key_early",
            "is_key_base",
            "key_change_class",
            "list_record_id_early",
            "list_record_id_base",
            "list_version_base",
            "list_published_date_base",
        ],
    ].copy()
    return summary, changed


def roe_change_summary(common: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    rows: list[dict[str, object]] = []
    for field in ROE_FIELDS:
        counts = common[f"{field}_change"].value_counts()
        rows.append(
            {
                "target_year": int(common["report_year_base"].iloc[0]),
                "field": field,
                "same": int(counts.get("same", 0)),
                "changed": int(counts.get("changed", 0)),
                "only_early": int(counts.get("only_early", 0)),
                "only_base": int(counts.get("only_base", 0)),
                "both_missing": int(counts.get("both_missing", 0)),
            }
        )
    summary = pd.DataFrame(rows)
    candidate = common.loc[
        common["prior_reference_report_id_change"].eq("changed")
        | common["prior_selected_report_id_change"].eq("changed")
        | common["roe_reference_recalc_change"].eq("changed")
        | common["roe_selected_recalc_change"].eq("changed")
    ].copy()
    return summary, candidate


def save_q7_workbook(
    summary: pd.DataFrame,
    only_changes: pd.DataFrame,
    report_summary: pd.DataFrame,
    report_changes: pd.DataFrame,
    indicator_summary: pd.DataFrame,
    late_indicator: pd.DataFrame,
    attribute_summary: pd.DataFrame,
    attribute_changes: pd.DataFrame,
    roe_summary: pd.DataFrame,
    roe_changes: pd.DataFrame,
    path: Path,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        summary.to_excel(writer, sheet_name="范围汇总", index=False)
        only_changes.to_excel(writer, sheet_name="单边企业", index=False)
        report_summary.to_excel(writer, sheet_name="报告变化汇总", index=False)
        report_changes.to_excel(writer, sheet_name="报告变化明细", index=False)
        indicator_summary.to_excel(writer, sheet_name="指标变化汇总", index=False)
        late_indicator.to_excel(writer, sheet_name="晚公布指标", index=False)
        attribute_summary.to_excel(writer, sheet_name="属性变化汇总", index=False)
        attribute_changes.to_excel(writer, sheet_name="属性变化明细", index=False)
        roe_summary.to_excel(writer, sheet_name="ROE变化汇总", index=False)
        roe_changes.to_excel(writer, sheet_name="ROE变化明细", index=False)
        for worksheet in writer.sheets.values():
            worksheet.freeze_panes = "A2"
            worksheet.auto_filter.ref = worksheet.dimensions
            for cell in worksheet[1]:
                cell.font = cell.font.copy(name="Microsoft YaHei", bold=True)
