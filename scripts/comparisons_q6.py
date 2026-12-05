"""Question 6 comparisons of algorithms and sample scopes."""

from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


YEARS = list(range(2019, 2025))
METRICS = ["revenue", "profit_margin_calc", "asset_liability_ratio_calc", "revenue_per_employee_calc"]
METRIC_LABELS = {
    "revenue": "营业收入",
    "profit_margin_calc": "利润率",
    "asset_liability_ratio_calc": "资产负债率",
    "revenue_per_employee_calc": "人均营业收入",
}


def industry_margin_comparison(qualified: pd.DataFrame) -> pd.DataFrame:
    frame = qualified.loc[
        qualified["industry"].replace("", np.nan).notna()
        & qualified["industry"].ne("未知")
        & qualified["profit_margin_calc"].notna()
    ].copy()
    grouped = (
        frame.groupby(["report_year", "industry"], dropna=False)
        .agg(
            firm_years=("firm_id", "size"),
            arithmetic_mean=("profit_margin_calc", "mean"),
            net_profit_sum=("net_profit", "sum"),
            revenue_sum=("revenue", "sum"),
        )
        .reset_index()
    )
    grouped["aggregate_ratio"] = grouped["net_profit_sum"] / grouped["revenue_sum"]
    grouped["difference"] = grouped["aggregate_ratio"] - grouped["arithmetic_mean"]
    grouped["absolute_difference"] = grouped["difference"].abs()
    return grouped.rename(
        columns={"report_year": "year", "industry": "industry_group"}
    )


def adjacent_revenue_comparison(qualified: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for previous_year, current_year in zip(YEARS[:-1], YEARS[1:]):
        previous = qualified.loc[
            qualified["report_year"].eq(previous_year)
            & qualified["revenue"].notna(),
            ["firm_id", "revenue"],
        ].rename(columns={"revenue": "previous_revenue"})
        current = qualified.loc[
            qualified["report_year"].eq(current_year)
            & qualified["revenue"].notna(),
            ["firm_id", "revenue"],
        ].rename(columns={"revenue": "current_revenue"})
        balanced = previous.merge(current, on="firm_id", how="inner")

        rows.append(
            {
                "pair": f"{previous_year}→{current_year}",
                "previous_year": previous_year,
                "current_year": current_year,
                "full_previous_n": len(previous),
                "full_current_n": len(current),
                "full_previous_mean": previous["previous_revenue"].mean(),
                "full_current_mean": current["current_revenue"].mean(),
                "full_difference": (
                    current["current_revenue"].mean()
                    - previous["previous_revenue"].mean()
                ),
                "balanced_n": len(balanced),
                "balanced_previous_mean": balanced["previous_revenue"].mean(),
                "balanced_current_mean": balanced["current_revenue"].mean(),
                "balanced_difference": (
                    balanced["current_revenue"].mean()
                    - balanced["previous_revenue"].mean()
                ),
            }
        )
    return pd.DataFrame(rows)


def unknown_identity_counts(qualified: pd.DataFrame) -> pd.DataFrame:
    frame = qualified.copy()
    frame["industry_unknown"] = (
        frame["industry"].isna()
        | frame["industry"].eq("")
        | frame["industry"].eq("未知")
    )
    frame["key_unknown"] = frame["is_key"].eq("未知")
    frame["either_unknown"] = frame["industry_unknown"] | frame["key_unknown"]
    return (
        frame.groupby("report_year")[["industry_unknown", "key_unknown", "either_unknown"]]
        .sum()
        .reset_index()
    )


def key_enterprise_comparison(qualified: pd.DataFrame) -> pd.DataFrame:
    frame = qualified.loc[
        qualified["industry"].replace("", np.nan).notna()
        & qualified["industry"].ne("未知")
        & qualified["is_key"].isin(["是", "否"])
    ].copy()
    complete_base = (
        frame[
            [
                "revenue",
                "net_profit",
                "assets",
                "liabilities",
                "equity",
                "employees",
                "industry",
                "district",
                "enterprise_type",
            ]
        ]
        .notna()
        .all(axis=1)
    )
    rows: list[dict[str, object]] = []
    for (year, industry, is_key), group in frame.groupby(
        ["report_year", "industry", "is_key"]
    ):
        for scope, scoped in [
            ("逐项有效样本", group),
            ("信息完整样本", group.loc[complete_base.loc[group.index]]),
        ]:
            row = {
                "year": year,
                "industry_group": industry,
                "is_key": is_key,
                "scope": scope,
            }
            for metric in METRICS:
                values = scoped[metric].dropna()
                row[f"{metric}_n"] = len(values)
                row[f"{metric}_mean"] = values.mean() if len(values) else np.nan
            rows.append(row)
    return pd.DataFrame(rows)


def select_comparison_case(comparison: pd.DataFrame) -> pd.DataFrame:
    valid_groups = comparison.groupby(["year", "industry_group"])["is_key"].nunique()
    candidates = valid_groups[valid_groups == 2].index
    if len(candidates) == 0:
        raise ValueError("No year-industry group contains both key and non-key firms")
    scores = []
    for year, industry in candidates:
        subset = comparison.loc[
            comparison["year"].eq(year)
            & comparison["industry_group"].eq(industry)
            & comparison["scope"].eq("信息完整样本")
        ]
        scores.append((subset["revenue_n"].sum(), year, industry))
    _, year, industry = max(scores)
    selected = comparison.loc[
        comparison["year"].eq(year)
        & comparison["industry_group"].eq(industry)
    ].copy()
    return selected[
        [
            "year",
            "industry_group",
            "is_key",
            "scope",
            *[f"{metric}_{suffix}" for metric in METRICS for suffix in ["n", "mean"]],
        ]
    ]


def plot_adjacent_revenue_changes(
    comparison: pd.DataFrame, path: Path
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    plt.rcParams["font.sans-serif"] = [
        "Microsoft YaHei",
        "SimHei",
        "Arial Unicode MS",
        "DejaVu Sans",
    ]
    plt.rcParams["axes.unicode_minus"] = False
    fig, ax = plt.subplots(figsize=(10, 5.6))
    x = np.arange(len(comparison))
    ax.plot(x, comparison["full_difference"], marker="o", label="全样本")
    ax.plot(x, comparison["balanced_difference"], marker="s", label="平衡样本")
    ax.axhline(0, color="#666666", linewidth=1, linestyle="--")
    ax.set_xticks(x, comparison["pair"])
    ax.set_ylabel("本年平均营业收入 − 上年平均营业收入（万元）")
    ax.set_title("相邻年份平均营业收入变化：全样本与平衡样本")
    ax.legend(frameon=False)
    ax.grid(axis="y", alpha=0.25)
    fig.tight_layout()
    fig.savefig(path, dpi=180, bbox_inches="tight")
    plt.close(fig)
    return path


def save_q6_workbook(
    industry: pd.DataFrame,
    revenue: pd.DataFrame,
    unknown_counts: pd.DataFrame,
    key_comparison: pd.DataFrame,
    selected_case: pd.DataFrame,
    path: Path,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        industry.to_excel(writer, sheet_name="行业利润率算法", index=False)
        revenue.to_excel(writer, sheet_name="相邻年份收入变化", index=False)
        unknown_counts.to_excel(writer, sheet_name="未知身份计数", index=False)
        key_comparison.to_excel(writer, sheet_name="重点企业全部分组", index=False)
        selected_case.to_excel(writer, sheet_name="指定比较案例", index=False)
        for worksheet in writer.sheets.values():
            worksheet.freeze_panes = "A2"
            worksheet.auto_filter.ref = worksheet.dimensions
            for cell in worksheet[1]:
                cell.font = cell.font.copy(name="Microsoft YaHei", bold=True)
