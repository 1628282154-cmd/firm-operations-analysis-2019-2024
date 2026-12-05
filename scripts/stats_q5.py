"""Question 5 coverage, missingness, distribution and source spot checks."""

from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.cbook import boxplot_stats
from matplotlib.ticker import PercentFormatter, StrMethodFormatter
import numpy as np
import pandas as pd

from scripts.panel_build import OPEN_END, resolve_revision_chains


YEARS = list(range(2019, 2025))
MISSING_FIELDS = [
    "firm_name",
    "established_date",
    "exit_date",
    "revenue",
    "net_profit",
    "assets",
    "liabilities",
    "equity",
    "employees",
    "district",
    "enterprise_type",
    "original_asset_liability_ratio",
    "original_roe",
    "original_current_ratio",
    "original_quick_ratio",
]


def selected_registry(matched_registry: pd.DataFrame) -> pd.DataFrame:
    selected, _ = resolve_revision_chains(
        matched_registry.loc[matched_registry["firm_id"].notna()],
        id_column="registry_record_id",
        supersedes_column="supersedes_record_id",
        group_columns=["firm_id"],
    )
    return selected


def coverage_statistics(
    qualified: pd.DataFrame,
    registry: pd.DataFrame,
    reconciliation,
) -> pd.DataFrame:
    presence = pd.concat(
        [reconciliation.reports, reconciliation.conflict_rows],
        ignore_index=True,
    )
    presence = presence.loc[
        presence["firm_id"].notna() & presence["report_year"].notna(),
        ["firm_id", "report_year"],
    ].drop_duplicates()
    report_years = set(
        zip(presence["firm_id"], presence["report_year"].astype(int))
    )
    qualified_years = set(
        zip(qualified["firm_id"], qualified["report_year"].astype(int))
    )

    rows: list[dict[str, object]] = []
    for year in YEARS:
        year_start = pd.Timestamp(f"{year}-01-01")
        year_end = pd.Timestamp(f"{year}-12-31")
        established_unknown = registry["established_date"].isna()
        exit_unparseable = registry["_exit_date_unparseable"].fillna(False)
        established_ok = (
            registry["established_date"].notna()
            & registry["established_date"].le(year_end)
        )
        exit_ok = (
            registry["exit_date"].isna()
            | registry["exit_date"].ge(year_start)
        )
        alive = established_ok & exit_ok & ~exit_unparseable
        alive_ids = set(registry.loc[alive, "firm_id"])
        qualified_ids = {firm_id for firm_id, report_year in qualified_years if report_year == year}
        reported_ids = {firm_id for firm_id, report_year in report_years if report_year == year}
        in_qualified = alive_ids & qualified_ids
        reported_not_qualified = (alive_ids & reported_ids) - qualified_ids
        no_record = alive_ids - reported_ids
        rows.append(
            {
                "year": year,
                "confirmable_surviving_firms": len(alive_ids),
                "with_qualified_report": len(in_qualified),
                "with_report_not_qualified": len(reported_not_qualified),
                "without_report": len(no_record),
                "established_unknown": int(established_unknown.sum()),
                "exit_unparseable": int(exit_unparseable.sum()),
            }
        )
    result = pd.DataFrame(rows)
    result["category_sum"] = result[
        [
            "with_qualified_report",
            "with_report_not_qualified",
            "without_report",
        ]
    ].sum(axis=1)
    result["check_equal"] = (
        result["category_sum"] == result["confirmable_surviving_firms"]
    )
    return result


def missingness_by_year_industry(qualified: pd.DataFrame) -> pd.DataFrame:
    frame = qualified.copy()
    frame["industry_group"] = (
        frame["industry"]
        .replace("", np.nan)
        .fillna("未知")
    )
    frame["registry_unmatched"] = frame["_registry_status"].eq("unmatched")
    frame["profile_unmatched"] = frame["_profile_status"].eq("unmatched")
    frame["key_unmatched"] = frame["_key_status"].eq("unmatched")
    frame["indicator_unmatched"] = frame["_indicator_status"].eq("unmatched")
    frame["is_key_unknown"] = frame["is_key"].eq("未知")
    for column in MISSING_FIELDS:
        frame[f"missing_{column}"] = frame[column].isna()

    count_columns = [
        "registry_unmatched",
        "profile_unmatched",
        "key_unmatched",
        "indicator_unmatched",
        "is_key_unknown",
        *[f"missing_{column}" for column in MISSING_FIELDS],
    ]
    grouped = (
        frame.groupby(["report_year", "industry_group"], dropna=False)[count_columns]
        .sum()
        .reset_index()
        .rename(columns={"report_year": "year", "industry_group": "industry"})
    )
    grouped["firm_years"] = (
        frame.groupby(["report_year", "industry_group"], dropna=False)
        .size()
        .reset_index(drop=True)
    )
    return grouped


def distribution_statistics(qualified: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for metric, label in [
        ("revenue", "营业收入"),
        ("profit_margin_calc", "利润率"),
    ]:
        for year, subset in [
            *[(year, qualified.loc[qualified["report_year"].eq(year)]) for year in YEARS],
            ("2019—2024", qualified),
        ]:
            values = subset[metric].dropna()
            rows.append(
                {
                    "metric": label,
                    "period": year,
                    "valid_n": len(values),
                    "mean": values.mean() if len(values) else np.nan,
                    "median": values.median() if len(values) else np.nan,
                    "sample_std": values.std(ddof=1) if len(values) >= 2 else np.nan,
                    "q1": values.quantile(0.25, interpolation="linear") if len(values) else np.nan,
                    "q3": values.quantile(0.75, interpolation="linear") if len(values) else np.nan,
                    "minimum": values.min() if len(values) else np.nan,
                    "maximum": values.max() if len(values) else np.nan,
                }
            )
    return pd.DataFrame(rows)


def create_distribution_plots(
    qualified: pd.DataFrame, output_dir: Path
) -> dict[str, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    plt.rcParams["font.sans-serif"] = [
        "Microsoft YaHei",
        "SimHei",
        "Arial Unicode MS",
        "DejaVu Sans",
    ]
    plt.rcParams["axes.unicode_minus"] = False
    paths: dict[str, Path] = {}
    specs = [
        ("revenue", "营业收入", "营业收入（万元）", "revenue"),
        ("profit_margin_calc", "利润率", "利润率", "profit_margin"),
    ]
    for column, title, xlabel, stem in specs:
        histogram_path = output_dir / f"{stem}_histogram.png"
        box_path = output_dir / f"{stem}_boxplot.png"

        values = qualified[column].dropna()
        fig, ax = plt.subplots(figsize=(9, 5.4))
        if column == "revenue":
            positive = values.loc[values.gt(0)]
            bins = np.logspace(
                np.log10(positive.min()),
                np.log10(positive.max()),
                60,
            )
            ax.hist(
                positive,
                bins=bins,
                color="#4C78A8",
                edgecolor="white",
                alpha=0.9,
            )
            ax.set_xscale("log")
            ax.set_xlabel(f"{xlabel}，对数刻度")
            zero_count = int(values.eq(0).sum())
            ax.text(
                0.99,
                0.95,
                f"零营业收入企业年度：{zero_count}",
                transform=ax.transAxes,
                ha="right",
                va="top",
                fontsize=9,
                color="#475960",
            )
        else:
            lower = float(values.quantile(0.01))
            upper = float(values.quantile(0.99))
            below = int(values.lt(lower).sum())
            above = int(values.gt(upper).sum())
            ax.hist(
                values,
                bins=60,
                range=(lower, upper),
                color="#4C78A8",
                edgecolor="white",
                alpha=0.9,
            )
            ax.text(
                0.99,
                0.95,
                f"图示范围：P1—P99\n低于 P1：{below} 个；高于 P99：{above} 个（未入图）",
                transform=ax.transAxes,
                ha="right",
                va="top",
                fontsize=9,
                color="#475960",
                bbox={"facecolor": "white", "edgecolor": "#d4dcd9", "pad": 5},
            )
            ax.set_xlabel(xlabel)
        ax.set_title(f"{title}分布直方图（2019—2024 年合并样本）")
        ax.set_ylabel("企业年度数")
        if column == "profit_margin_calc":
            ax.xaxis.set_major_formatter(PercentFormatter(1.0))
        fig.tight_layout()
        fig.savefig(histogram_path, dpi=180, bbox_inches="tight")
        plt.close(fig)
        paths[f"{stem}_histogram"] = histogram_path

        annual_values = [
            qualified.loc[qualified["report_year"].eq(year), column].dropna()
            for year in YEARS
        ]
        annual_stats = [boxplot_stats(values)[0] for values in annual_values]
        outside_counts = [len(stats["fliers"]) for stats in annual_stats]
        visible_low = min(float(stats["whislo"]) for stats in annual_stats)
        visible_high = max(float(stats["whishi"]) for stats in annual_stats)
        visible_span = visible_high - visible_low
        fig, ax = plt.subplots(figsize=(10.2, 6.2))
        box = ax.boxplot(
            annual_values,
            tick_labels=[str(year) for year in YEARS],
            patch_artist=True,
            showmeans=True,
            showfliers=False,
            meanline=False,
            medianprops={"color": "#7a2e1d", "linewidth": 2},
            meanprops={
                "marker": "D",
                "markerfacecolor": "white",
                "markeredgecolor": "#7a2e1d",
                "markersize": 5,
            },
            whiskerprops={"color": "#52666d", "linewidth": 1.15},
            capprops={"color": "#52666d", "linewidth": 1.15},
            boxprops={"edgecolor": "#415a5f", "linewidth": 1.15},
        )
        colors = ["#a9cfc7", "#91beb4", "#79aea3", "#659d93", "#528b82", "#427a73"]
        for patch, color in zip(box["boxes"], colors):
            patch.set_facecolor(color)
            patch.set_alpha(0.92)
        ax.set_title(f"{title}年度箱线图（2019—2024 年）", pad=14)
        ax.set_xlabel("年份")
        ax.set_ylabel(xlabel)
        ax.set_ylim(
            visible_low - visible_span * 0.06,
            visible_high + visible_span * 0.08,
        )
        ax.grid(axis="y", color="#b8c6c2", linewidth=0.8, alpha=0.48)
        ax.grid(axis="x", visible=False)
        ax.set_axisbelow(True)
        ax.spines[["top", "right"]].set_visible(False)
        if column == "revenue":
            ax.yaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
        else:
            ax.yaxis.set_major_formatter(PercentFormatter(1.0))
        outlier_note = "、".join(
            f"{year} 年 {count} 个" for year, count in zip(YEARS, outside_counts)
        )
        ax.text(
            0,
            -0.18,
            "箱体为 Q1—Q3，箱须为 1.5×IQR 范围内的实际极值；菱形为均值。"
            f"未显示离群点：{outlier_note}。",
            transform=ax.transAxes,
            ha="left",
            va="top",
            fontsize=9,
            color="#52666d",
        )
        fig.subplots_adjust(left=0.105, right=0.985, top=0.90, bottom=0.22)
        fig.savefig(box_path, dpi=180, bbox_inches="tight")
        plt.close(fig)
        paths[f"{stem}_boxplot"] = box_path
    return paths


def report_spot_checks(
    qualified: pd.DataFrame,
    raw_tables: dict[str, pd.DataFrame],
) -> tuple[pd.DataFrame, pd.DataFrame]:
    loss = qualified.loc[qualified["net_profit"].idxmin()]
    high_revenue = qualified.loc[qualified["revenue"].idxmax()]
    raw_all = pd.concat(raw_tables.values(), ignore_index=True)

    rows = []
    for label, selected in [
        ("亏损报告", loss),
        ("营业收入极高报告", high_revenue),
    ]:
        raw = raw_all.loc[
            raw_all["source_file"].eq(selected["source_file"])
            & raw_all["source_row"].eq(selected["source_row"])
        ].iloc[0]
        rows.append(
            {
                "case_type": label,
                "source_file": selected["source_file"],
                "source_row": int(selected["source_row"]),
                "report_id": selected["report_id"],
                "revenue_raw": raw["revenue"],
                "net_profit_raw": raw["net_profit"],
                "amount_unit_raw": raw["amount_unit"],
                "revenue_wan": selected["revenue"],
                "net_profit_wan": selected["net_profit"],
                "assets_wan": selected["assets"],
                "liabilities_wan": selected["liabilities"],
                "equity_wan": selected["equity"],
                "identity_difference_wan": (
                    selected["assets"]
                    - selected["liabilities"]
                    - selected["equity"]
                ),
                "reason": (
                    "合格样本中净利润最低"
                    if label == "亏损报告"
                    else "合格样本中营业收入最高"
                ),
            }
        )
    details = pd.DataFrame(rows)
    return details, raw_all


def save_q5_workbook(
    coverage: pd.DataFrame,
    missingness: pd.DataFrame,
    distribution: pd.DataFrame,
    path: Path,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        coverage.to_excel(writer, sheet_name="覆盖统计", index=False)
        missingness.to_excel(writer, sheet_name="匹配与缺失", index=False)
        distribution.to_excel(writer, sheet_name="分布统计", index=False)
        for worksheet in writer.sheets.values():
            worksheet.freeze_panes = "A2"
            worksheet.auto_filter.ref = worksheet.dimensions
            for cell in worksheet[1]:
                cell.font = cell.font.copy(name="Microsoft YaHei", bold=True)


def save_spot_checks(details: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        details.to_excel(writer, sheet_name="报告抽查", index=False)
        worksheet = writer.sheets["报告抽查"]
        worksheet.freeze_panes = "A2"
        worksheet.auto_filter.ref = worksheet.dimensions
        for cell in worksheet[1]:
            cell.font = cell.font.copy(name="Microsoft YaHei", bold=True)
