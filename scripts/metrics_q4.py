"""Question 4 operating metrics and source-value checks."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd


DATE_COLUMNS = [
    "established_date",
    "exit_date",
    "code_reference_date",
    "report_published_date",
    "registry_published_date",
    "profile_published_date",
    "profile_valid_from",
    "profile_valid_to",
    "list_published_date",
    "indicator_published_date",
]


def calculate_operating_metrics(panel: pd.DataFrame) -> pd.DataFrame:
    result = panel.copy()
    result["profit_margin_calc"] = np.where(
        result["revenue"].gt(0),
        result["net_profit"] / result["revenue"],
        np.nan,
    )
    result["asset_liability_ratio_calc"] = np.where(
        result["assets"].gt(0),
        result["liabilities"] / result["assets"],
        np.nan,
    )
    result["revenue_per_employee_calc"] = np.where(
        result["employees"].gt(0),
        result["revenue"] / result["employees"],
        np.nan,
    )
    prior = result[
        ["firm_id", "report_year", "revenue"]
    ].copy()
    prior["report_year"] = prior["report_year"] + 1
    prior = prior.rename(
        columns={
            "revenue": "prior_selected_revenue",
            "report_id": "prior_selected_report_id",
        }
    )
    result = result.merge(
        prior[["firm_id", "report_year", "prior_selected_revenue"]],
        on=["firm_id", "report_year"],
        how="left",
    )
    result["revenue_growth_calc"] = np.where(
        result["prior_selected_revenue"].gt(0),
        result["revenue"] / result["prior_selected_revenue"] - 1,
        np.nan,
    )
    return result


def check_asset_liability_ratio(panel: pd.DataFrame) -> pd.DataFrame:
    result = panel.copy()
    original = result["original_asset_liability_ratio"]
    calculated = result["asset_liability_ratio_calc"]
    both = original.notna() & calculated.notna()
    difference = (calculated - original).abs()
    reject = both & difference.gt(1e-8)
    result["asset_liability_ratio_difference"] = difference
    result["asset_liability_ratio_check"] = np.select(
        [
            reject,
            both,
            original.isna() & calculated.notna(),
            original.notna() & calculated.isna(),
            original.isna() & calculated.isna(),
        ],
        [
            "difference_exceeds",
            "consistent",
            "original_missing",
            "calculation_unavailable",
            "both_missing",
        ],
        default="unclassified",
    )
    result["_alr_reject"] = reject
    return result


def calculate_roe_reference(
    panel: pd.DataFrame,
    canonical_reports: pd.DataFrame,
) -> pd.DataFrame:
    result = panel.copy()
    reference = canonical_reports[
        [
            "report_id",
            "firm_id",
            "report_year",
            "published_date",
            "equity",
        ]
    ].rename(
        columns={
            "report_id": "prior_reference_report_id",
            "firm_id": "prior_reference_firm_id",
            "report_year": "prior_reference_year",
            "published_date": "prior_reference_published_date",
            "equity": "prior_reference_equity",
        }
    )
    result = result.merge(
        reference,
        left_on="roe_prior_report_id",
        right_on="prior_reference_report_id",
        how="left",
    )
    current_equity = result["equity"]
    current_profit = result["net_profit"]
    prior_equity = result["prior_reference_equity"]
    average_equity = (current_equity + prior_equity) / 2
    reference_present = result["roe_prior_report_id"].map(
        lambda value: bool(str(value).strip())
    )
    reference_identity_valid = (
        reference_present
        & result["prior_reference_report_id"].notna()
        & result["prior_reference_firm_id"].eq(result["firm_id"])
        & result["prior_reference_year"].eq(result["report_year"] - 1)
        & result["prior_reference_published_date"].le(
            result["indicator_published_date"]
        )
        & result["report_published_date"].le(result["indicator_published_date"])
    )
    valid_fields = (
        reference_identity_valid
        &
        current_profit.notna()
        & current_equity.notna()
        & prior_equity.notna()
        & average_equity.gt(0)
    )
    result["roe_reference_recalc"] = np.where(
        valid_fields,
        current_profit / average_equity,
        np.nan,
    )
    original = result["original_roe"]
    both = original.notna() & result["roe_reference_recalc"].notna()
    difference = (result["roe_reference_recalc"] - original).abs()
    reject = both & difference.gt(1e-8)
    result["roe_reference_difference"] = difference

    conditions = [
        condition.fillna(False).astype(bool)
        for condition in [
            ~reference_present,
            result["prior_reference_report_id"].isna(),
            result["prior_reference_firm_id"].ne(result["firm_id"]),
            result["prior_reference_year"].ne(result["report_year"] - 1),
            result["prior_reference_published_date"].gt(result["indicator_published_date"]),
            result["report_published_date"].gt(result["indicator_published_date"]),
            current_profit.isna() | current_equity.isna(),
            prior_equity.isna(),
            average_equity.le(0),
        ]
    ]
    choices = [
        "reference_missing",
        "reference_unavailable_after_conflict_dedup",
        "prior_firm_mismatch",
        "prior_year_mismatch",
        "prior_publication_after_indicator",
        "current_publication_after_indicator",
        "current_fields_missing",
        "prior_equity_missing",
        "nonpositive_average_equity",
    ]
    status = np.select(
        conditions,
        choices,
        default=np.where(
            reject,
            "difference_exceeds",
            np.where(both, "consistent", "original_missing"),
        ),
    )
    result["roe_reference_check"] = status
    result["_roe_reference_reject"] = reject
    return result


def calculate_roe_selected_prior(panel: pd.DataFrame) -> pd.DataFrame:
    result = panel.copy()
    prior = result[
        ["firm_id", "report_year", "report_id", "equity"]
    ].copy()
    prior["report_year"] = prior["report_year"] + 1
    prior = prior.rename(
        columns={
            "report_id": "prior_selected_report_id",
            "equity": "prior_selected_equity",
        }
    )
    result = result.merge(
        prior[["firm_id", "report_year", "prior_selected_report_id", "prior_selected_equity"]],
        on=["firm_id", "report_year"],
        how="left",
    )
    average_equity = (result["equity"] + result["prior_selected_equity"]) / 2
    valid_fields = (
        result["net_profit"].notna()
        & result["equity"].notna()
        & result["prior_selected_equity"].notna()
        & average_equity.gt(0)
    )
    result["roe_selected_recalc"] = np.where(
        valid_fields,
        result["net_profit"] / average_equity,
        np.nan,
    )
    result["roe_recalc_difference"] = (
        result["roe_selected_recalc"] - result["roe_reference_recalc"]
    )
    result["roe_selected_check"] = np.select(
        [
        condition.fillna(False).astype(bool)
        for condition in [
            result["prior_selected_report_id"].isna(),
            result["net_profit"].isna() | result["equity"].isna(),
            result["prior_selected_equity"].isna(),
            average_equity.le(0),
        ]
        ],
        [
            "prior_selected_report_missing",
            "current_fields_missing",
            "prior_selected_equity_missing",
            "nonpositive_average_equity",
        ],
        default="computed",
    )
    return result


def finalize_qualified_panel(panel: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    rejected = panel.loc[
        panel["_alr_reject"] | panel["_roe_reference_reject"]
    ].copy()
    qualified = panel.loc[
        ~(panel["_alr_reject"] | panel["_roe_reference_reject"])
    ].drop(
        columns=["_alr_reject", "_roe_reference_reject"],
        errors="ignore",
    )
    return qualified.reset_index(drop=True), rejected.reset_index(drop=True)


def save_qualified_panel(qualified: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        qualified.to_excel(writer, sheet_name="企业年度表", index=False)
        worksheet = writer.sheets["企业年度表"]
        worksheet.freeze_panes = "A2"
        worksheet.auto_filter.ref = worksheet.dimensions
        for cell in worksheet[1]:
            cell.font = cell.font.copy(name="Microsoft YaHei", bold=True)
        for column_cells in worksheet.columns:
            width = min(
                max(len(str(cell.value)) if cell.value is not None else 0 for cell in column_cells) + 2,
                32,
            )
            worksheet.column_dimensions[column_cells[0].column_letter].width = width
        for column in DATE_COLUMNS:
            if column not in qualified.columns:
                continue
            index = qualified.columns.get_loc(column) + 1
            for cell in worksheet.iter_cols(
                min_col=index,
                max_col=index,
                min_row=2,
                max_row=worksheet.max_row,
            ):
                for item in cell:
                    if item.value is not None:
                        item.number_format = "yyyy-mm-dd"
        for column in [
            "profit_margin_calc",
            "asset_liability_ratio_calc",
            "original_asset_liability_ratio",
            "original_roe",
            "roe_reference_recalc",
            "roe_selected_recalc",
            "revenue_growth_calc",
        ]:
            if column not in qualified.columns:
                continue
            index = qualified.columns.get_loc(column) + 1
            for column_cells in worksheet.iter_cols(
                min_col=index,
                max_col=index,
                min_row=2,
                max_row=worksheet.max_row,
            ):
                for item in column_cells:
                    item.number_format = "0.00%"
