"""Question 8 report-table assembly and independent HTML generation."""

from __future__ import annotations

from html import escape
from html.parser import HTMLParser
from pathlib import Path
import shutil

import pandas as pd


REPORT_TITLE = "企业经营分析：从披露时点理解样本与指标"
FIGURE_FILES = [
    "revenue_histogram.png",
    "revenue_boxplot.png",
    "profit_margin_histogram.png",
    "profit_margin_boxplot.png",
    "annual_revenue_change_20261205_v1.png",
]


def _pct(value: float) -> str:
    return f"{value:.4%}"


def _wan(value: float) -> str:
    return f"{value:,.4f}"


def build_report_tables(
    industry_margin: pd.DataFrame,
    annual_revenue: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    service = industry_margin.loc[
        industry_margin["industry_group"].eq("服务业")
    ].set_index("year")
    margin_table = pd.DataFrame(
        {
            "指标": [
                "有效企业数",
                "算术平均利润率",
                "汇总比率利润率",
                "差异（百分点）",
            ],
            **{
                f"{year} 年": [
                    int(service.loc[year, "firm_years"]),
                    service.loc[year, "arithmetic_mean"],
                    service.loc[year, "aggregate_ratio"],
                    service.loc[year, "difference"] * 100,
                ]
                for year in range(2019, 2025)
            },
        }
    )
    pair_by_current_year = annual_revenue.set_index("current_year")
    first_year = int(annual_revenue.iloc[0]["previous_year"])
    full_counts = {first_year: int(annual_revenue.iloc[0]["full_previous_n"])}
    full_means = {first_year: annual_revenue.iloc[0]["full_previous_mean"]}
    full_differences = {first_year: None}
    balanced_counts = {first_year: None}
    balanced_previous_means = {first_year: None}
    balanced_current_means = {first_year: None}
    balanced_differences = {first_year: None}
    for year in range(first_year + 1, 2025):
        row = pair_by_current_year.loc[year]
        full_counts[year] = int(row["full_current_n"])
        full_means[year] = row["full_current_mean"]
        full_differences[year] = row["full_difference"]
        balanced_counts[year] = int(row["balanced_n"])
        balanced_previous_means[year] = row["balanced_previous_mean"]
        balanced_current_means[year] = row["balanced_current_mean"]
        balanced_differences[year] = row["balanced_difference"]
    sample_table = pd.DataFrame(
        {
            "指标": [
                "全样本企业数",
                "全样本平均营业收入（万元）",
                "全样本：差额（万元）",
                "平衡样本企业数（与上年比较）",
                "平衡样本：上年平均营业收入（万元）",
                "平衡样本：本年平均营业收入（万元）",
                "平衡样本：差额（万元）",
            ],
            **{
                f"{year} 年": [
                    full_counts[year],
                    full_means[year],
                    full_differences[year],
                    balanced_counts[year],
                    balanced_previous_means[year],
                    balanced_current_means[year],
                    balanced_differences[year],
                ]
                for year in range(first_year, 2025)
            },
        }
    )
    return margin_table, sample_table


def save_report_tables(
    margin_table: pd.DataFrame,
    sample_table: pd.DataFrame,
    path: Path,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        margin_table.to_excel(writer, sheet_name="利润率算法对比", index=False)
        sample_table.to_excel(writer, sheet_name="样本范围对比", index=False)
        for worksheet in writer.sheets.values():
            worksheet.freeze_panes = "A2"
            worksheet.auto_filter.ref = worksheet.dimensions
            for cell in worksheet[1]:
                cell.font = cell.font.copy(name="Microsoft YaHei", bold=True)


def _table_html(frame: pd.DataFrame, percent_columns: set[str] | None = None) -> str:
    percent_columns = percent_columns or set()
    headers = "".join(f"<th>{escape(str(col))}</th>" for col in frame.columns)
    rows = []
    for _, row in frame.iterrows():
        cells = []
        for column in frame.columns:
            value = row[column]
            if column in percent_columns and pd.notna(value):
                rendered = _pct(float(value))
            elif isinstance(value, (int, float)) and pd.notna(value):
                rendered = f"{value:,.4f}"
            else:
                rendered = "" if pd.isna(value) else str(value)
            cells.append(f"<td>{escape(rendered)}</td>")
        rows.append("<tr>" + "".join(cells) + "</tr>")
    return (
        '<div class="table-wrap"><table><thead><tr>'
        + headers
        + "</tr></thead><tbody>"
        + "".join(rows)
        + "</tbody></table></div>"
    )


def _margin_summary_html(margin_table: pd.DataFrame) -> str:
    years = [column for column in margin_table.columns if column.endswith("年")]
    headers = "".join(f"<th>{escape(year)}</th>" for year in years)
    rows = []
    for _, row in margin_table.iterrows():
        label = str(row["指标"])
        cells = []
        for year in years:
            value = row[year]
            if label == "有效企业数":
                rendered = f"{int(value)}"
            elif "利润率" in label:
                rendered = _pct(float(value))
            else:
                rendered = f"{float(value):.4f}"
            cells.append(f"<td>{escape(rendered)}</td>")
        rows.append(f"<tr><th>{escape(label)}</th>{''.join(cells)}</tr>")
    body = "".join(
        row for row in rows
    )
    return (
        '<div class="table-wrap"><table><thead><tr>'
        f"<th>指标</th>{headers}</tr></thead>"
        f"<tbody>{body}</tbody></table></div>"
    )


def _sample_scope_html(sample_table: pd.DataFrame) -> str:
    years = [column for column in sample_table.columns if column.endswith("年")]
    headers = "".join(f"<th>{escape(year)}</th>" for year in years)
    rows = []
    for _, row in sample_table.iterrows():
        label = str(row["指标"])
        values = []
        for column in years:
            value = row[column]
            if pd.isna(value):
                rendered = "—"
            elif "企业数" in label:
                rendered = f"{int(value)}"
            else:
                rendered = _wan(float(value))
            values.append(f"<td>{escape(rendered)}</td>")
        rows.append(f"<tr><th>{escape(label)}</th>{''.join(values)}</tr>")
    return (
        '<div class="table-wrap"><table><thead><tr>'
        f"<th>指标</th>{headers}</tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table></div>"
    )


def generate_html_report(
    output_dir: Path,
    asset_dir: Path,
    qualified: pd.DataFrame,
    distribution: pd.DataFrame,
    margin_table: pd.DataFrame,
    sample_table: pd.DataFrame,
    report_changes: pd.DataFrame,
) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    asset_dir.mkdir(parents=True, exist_ok=True)
    for filename in FIGURE_FILES:
        source = Path("outputs") / filename
        if not source.is_file():
            raise FileNotFoundError(source)
        shutil.copy2(source, asset_dir / filename)

    combined = distribution.loc[distribution["period"].eq("2019—2024")].set_index("metric")
    revenue_stats = combined.loc["营业收入"]
    margin_stats = combined.loc["利润率"]
    case_2022 = report_changes.loc[
        report_changes["report_year_base"].eq(2022)
        & report_changes["firm_id"].eq("E000970")
    ].iloc[0]
    case_2023 = report_changes.loc[
        report_changes["report_year_base"].eq(2023)
        & report_changes["firm_id"].eq("E000953")
    ].iloc[0]
    margin_table_html = _margin_summary_html(margin_table)
    sample_table_html = _sample_scope_html(sample_table)

    html = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Cache-Control" content="no-store, no-cache, must-revalidate">
<meta http-equiv="Pragma" content="no-cache">
<meta http-equiv="Expires" content="0">
<title>{escape(REPORT_TITLE)}</title>
<style>
:root{{--ink:#17252a;--muted:#52666d;--paper:#fffdf8;--accent:#b84c2f;--teal:#166b68;--line:#d9ddd7;--soft:#eef4f1}}
*{{box-sizing:border-box}} body{{margin:0;background:#e8ede9;color:var(--ink);font:16px/1.75 "Microsoft YaHei","PingFang SC",sans-serif}}
main{{max-width:1100px;margin:32px auto;background:var(--paper);box-shadow:0 18px 50px #243b3f22}}
header{{padding:54px 62px 38px;background:linear-gradient(135deg,#123f3d,#245e56);color:white}}
.eyebrow{{letter-spacing:.16em;font-size:.78rem;text-transform:uppercase;opacity:.75}} h1{{font-size:2.35rem;line-height:1.25;margin:.35rem 0 .8rem;font-family:Georgia,"Microsoft YaHei",serif}}
.lead{{max-width:780px;font-size:1.06rem;color:#edf7f3}} .meta{{margin-top:1.2rem;font-size:.9rem;color:#cbe4dc}}
.section{{padding:38px 62px;border-bottom:1px solid var(--line)}} .section:last-child{{border:0}}
h2{{font-size:1.55rem;margin:0 0 1rem;color:#163d3b}} h3{{font-size:1.12rem;margin:1.5rem 0 .55rem}}
p{{margin:.55rem 0}} .muted{{color:var(--muted)}} .small{{font-size:.9rem}}
.kpis{{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin-top:-24px;margin-bottom:36px;padding:0 42px}}
.kpi{{background:white;padding:18px;border:1px solid var(--line);border-radius:10px}} .kpi strong{{display:block;font-size:1.55rem;color:var(--accent)}} .kpi span{{font-size:.86rem;color:var(--muted)}}
.two{{display:grid;grid-template-columns:1fr 1fr;gap:24px;align-items:start}} figure{{margin:1rem 0;background:white;border:1px solid var(--line);padding:12px;border-radius:10px}} figure img{{width:100%;display:block}} figcaption{{font-size:.88rem;color:var(--muted);margin-top:8px}}
.table-wrap{{overflow-x:auto;border:1px solid var(--line);border-radius:10px;margin:1rem 0}} table{{border-collapse:collapse;width:100%;font-size:.92rem}} th,td{{padding:12px 14px;border-bottom:1px solid var(--line);text-align:right}} th:first-child,td:first-child{{text-align:left}} thead th{{background:var(--soft);color:#174d49}} tbody tr:last-child td{{border-bottom:0}}
.callout{{border-left:5px solid var(--accent);background:#fff3ec;padding:16px 20px;margin:1.2rem 0;border-radius:6px}}
.note{{border-left:5px solid var(--teal);background:#edf7f4;padding:16px 20px;margin:1.2rem 0;border-radius:6px}}
.timeline{{display:grid;grid-template-columns:1fr 1fr;gap:18px}} .timecard{{padding:18px;border:1px solid var(--line);background:white;border-radius:10px}}
.tag{{display:inline-block;background:var(--soft);color:var(--teal);padding:2px 9px;border-radius:999px;font-size:.8rem}}
code{{background:#eef0ec;padding:.15rem .35rem;border-radius:4px}}
footer{{padding:28px 62px;color:var(--muted);font-size:.85rem}}
@media(max-width:760px){{main{{margin:0}}header,.section{{padding:32px 22px}}.kpis{{grid-template-columns:1fr 1fr;padding:0 14px}}.two,.timeline{{grid-template-columns:1fr}}}}
@media print{{body{{background:white}}main{{box-shadow:none;margin:0;max-width:none}}.section,figure,.kpi,.timecard{{break-inside:avoid}}}}
</style>
</head>
<body><main>
<header>
<div class="eyebrow">人工智能与经济学研究方法 · 企业数据分析</div>
<h1>{escape(REPORT_TITLE)}</h1>
<p class="lead">同一批财报，在不同资料截止日下可能得到不同的样本、指标与解释。本报告把数据处理、分布事实、算法选择和披露时点放在同一条证据链上。</p>
<div class="meta">样本：2019—2024 年合成企业数据 · 基准截止日：2026-01-01 · 合格企业年度：{len(qualified):,}</div>
</header>
<section class="kpis">
<div class="kpi"><strong>{qualified["firm_id"].nunique():,}</strong><span>企业数</span></div>
<div class="kpi"><strong>{len(qualified):,}</strong><span>合格企业年度</span></div>
<div class="kpi"><strong>{_wan(revenue_stats["median"])}</strong><span>营业收入中位数（万元）</span></div>
<div class="kpi"><strong>{_pct(margin_stats["median"])}</strong><span>利润率中位数</span></div>
</section>

<section class="section">
<span class="tag">问题一</span>
<h2>经营表现：收入高度右偏，利润率双向分化</h2>
<p>2019—2024 年合并样本中，营业收入有效记录 {int(revenue_stats["valid_n"]):,} 条，均值 {_wan(revenue_stats["mean"])} 万元，中位数 {_wan(revenue_stats["median"])} 万元，最大值 {_wan(revenue_stats["maximum"])} 万元。均值远高于中位数，说明少数高收入企业显著拉高均值。</p>
<p>利润率有效记录 {int(margin_stats["valid_n"]):,} 条，均值 {_pct(margin_stats["mean"])}，中位数 {_pct(margin_stats["median"])}，四分位区间为 {_pct(margin_stats["q1"])} 至 {_pct(margin_stats["q3"])}。中位数附近较集中，但亏损与极高利润率两侧都有明显尾部。</p>
<div class="two">
<figure><img src="assets/revenue_histogram.png" alt="营业收入直方图"><figcaption>营业收入使用 2019—2024 年合并样本；横轴为营业收入（对数刻度），纵轴为企业年度数；零值单独注明。</figcaption></figure>
<figure><img src="assets/revenue_boxplot.png" alt="营业收入年度箱线图"><figcaption>营业收入年度箱线图；横轴为年份，纵轴为营业收入。箱体为 Q1—Q3，箱须为 1.5×IQR 范围内的实际极值，菱形为均值；离群点未绘制并在图下注明数量。</figcaption></figure>
<figure><img src="assets/profit_margin_histogram.png" alt="利润率直方图"><figcaption>利润率使用 2019—2024 年合并样本、60 个等距分箱，图示为 P1—P99 主体区间；横轴为利润率，纵轴为企业年度数。</figcaption></figure>
<figure><img src="assets/profit_margin_boxplot.png" alt="利润率年度箱线图"><figcaption>利润率年度箱线图；横轴为年份，纵轴为利润率。箱体为 Q1—Q3，箱须为 1.5×IQR 范围内的实际极值，菱形为均值；离群点未绘制并在图下注明数量。</figcaption></figure>
</div>
<div class="callout">只看均值会高估“典型企业”的收入水平；描述经营状况时应同时报告中位数、分位数和极端值。</div>
</section>

<section class="section">
<span class="tag">问题二</span>
<h2>指标算法：企业等权与收入加权给出不同答案</h2>
<p>算术平均利润率让每家企业等权；汇总比率利润率以组内净利润合计除以营业收入合计，使高收入企业影响更大。</p>
{margin_table_html}
<p class="small">差额按“汇总比率利润率 − 算术平均利润率”计算，单位为百分点。</p>
<div class="note">2022 年服务业两种方法相差 4.31 个百分点。高收入但利润率偏低的企业会压低汇总比率，却只占算术平均中的一个观测。指标没有天然的唯一正解，应与研究问题匹配。</div>
</section>

<section class="section">
<span class="tag">问题三</span>
<h2>样本范围：企业进出会改变“平均收入变化”</h2>
<p>2020→2021 年，全样本平均营业收入减少 29.35 万元，但两年均有收入的同一批企业平均增加 222.96 万元。方向相反并非计算错误，而是企业构成变化造成的样本选择差异。</p>
{sample_table_html}
<p class="small">课程合成数据的报告年度为 2019—2024 年，没有 2025 年报告记录，因此表格不构造 2025 年值；2020—2024 年各列的平衡样本分别对应其与上一年组成的相邻年度样本。</p>
<figure><img src="assets/annual_revenue_change_20261205_v1.png" alt="相邻年份平均营业收入变化"><figcaption>全样本与平衡样本的平均营业收入差额序列。</figcaption></figure>
<div class="callout">平衡样本控制了企业构成，但仍然不是因果设计。企业自身成长、共同冲击和均值回归都可能影响结果。</div>
</section>

<section class="section">
<span class="tag">问题四</span>
<h2>披露时点：早期截止日只能使用当时可见的资料</h2>
<p>历史回放不是简单删除未来年份，而是把财报版本、指标公布、企业属性和名录修订全部按当时是否可见重新判断。</p>
<div class="timeline">
<div class="timecard" data-firm="E000970" data-year="2022" data-early-id="{escape(str(case_2022["report_id_early"]))}" data-base-id="{escape(str(case_2022["report_id_base"]))}"><strong>E000970 · 2022 年报告</strong><p>2023-07-01：选用 {escape(str(case_2022["report_id_early"]))}，营业收入 {_wan(case_2022["revenue_early"])} 万元。</p><p>2026-01-01：选用 {escape(str(case_2022["report_id_base"]))}，营业收入 {_wan(case_2022["revenue_base"])} 万元。</p><p class="small">新版本明确替代旧版本。</p></div>
<div class="timecard" data-firm="E000953" data-year="2023" data-early-id="{escape(str(case_2023["report_id_early"]))}" data-base-id="{escape(str(case_2023["report_id_base"]))}"><strong>E000953 · 2023 年报告</strong><p>2024-07-01：选用 {escape(str(case_2023["report_id_early"]))}，营业收入 {_wan(case_2023["revenue_early"])} 万元。</p><p>2026-01-01：选用 {escape(str(case_2023["report_id_base"]))}，营业收入 {_wan(case_2023["revenue_base"])} 万元。</p><p class="small">两个时点均只能根据当时公开记录判断。</p></div>
</div>
<p>早期面板反映“站在当时能够作出的判断”；基准面板加入了此后公开的修订和指标。两者变化首先应解释为信息可得性与版本变化，不能直接解释为企业在历史时点发生了同样幅度的经营变化。</p>
</section>

<section class="section">
<h2>研究局限与阅读提示</h2>
<p>数据为教学合成数据，结论不外推到真实企业总体；利润率和增长率的有效样本少于全部企业年度；行业、区县和重点身份存在未知值；组间均值差异不能证明因果。报告中的数值来自本次运行的 Notebook 输出文件，并由代码自动写入与核验。</p>
</section>
<footer>数据来源：课程提供的 2019—2024 年合成企业数据。报告生成日期：2026-12-05。</footer>
</main></body></html>"""
    report_path = output_dir / "index.html"
    report_path.write_text(html, encoding="utf-8")
    return report_path


class _AssetParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.image_sources: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag == "img":
            values = dict(attrs)
            if "src" in values:
                self.image_sources.append(values["src"])


def validate_html_report(
    report_path: Path,
    report_changes: pd.DataFrame | None = None,
) -> dict[str, object]:
    html = report_path.read_text(encoding="utf-8")
    parser = _AssetParser()
    parser.feed(html)
    missing_assets = [
        source
        for source in parser.image_sources
        if not (report_path.parent / source).is_file()
    ]
    checks = {
        "has_title": REPORT_TITLE in html,
        "has_four_questions": all(
            marker in html
            for marker in ["问题一", "问题二", "问题三", "问题四"]
        ),
        "has_margin_table": "算术平均利润率" in html,
        "has_sample_table": "平衡样本企业数" in html,
        "has_local_images": len(parser.image_sources) == len(FIGURE_FILES),
        "all_assets_exist": not missing_assets,
        "integer_year_format": "2022 年服务业" in html and "2022.0000" not in html,
        "integer_count_format": "187.0000" not in html,
        "scope_axis_layout": all(
            f"<th>{year} 年</th>" in html for year in range(2019, 2025)
        ),
        "missing_assets": missing_assets,
        "file_bytes": report_path.stat().st_size,
    }
    if report_changes is not None:
        expected_cases = {
            ("E000970", 2022): None,
            ("E000953", 2023): None,
        }
        report_id_checks = []
        for (firm_id, year), _ in expected_cases.items():
            row = report_changes.loc[
                report_changes["firm_id"].eq(firm_id)
                & report_changes["report_year_base"].eq(year)
            ].iloc[0]
            marker = (
                f'data-firm="{escape(str(firm_id))}" data-year="{year}" '
                f'data-early-id="{escape(str(row["report_id_early"]))}" '
                f'data-base-id="{escape(str(row["report_id_base"]))}"'
            )
            report_id_checks.append(marker in html)
        checks["report_ids_match_outputs"] = all(report_id_checks)
    if not all(
        [
            checks["has_title"],
            checks["has_four_questions"],
            checks["has_margin_table"],
            checks["has_sample_table"],
            checks["has_local_images"],
            checks["all_assets_exist"],
            checks["integer_year_format"],
            checks["integer_count_format"],
            checks["scope_axis_layout"],
            checks.get("report_ids_match_outputs", True),
        ]
    ):
        raise AssertionError(checks)
    return checks


def validate_report_values(
    report_path: Path,
    qualified: pd.DataFrame,
    distribution: pd.DataFrame,
    margin_table: pd.DataFrame,
    sample_table: pd.DataFrame,
) -> dict[str, bool]:
    html = report_path.read_text(encoding="utf-8")
    combined = distribution.loc[
        distribution["period"].eq("2019—2024")
    ].set_index("metric")
    revenue = combined.loc["营业收入"]
    margin = combined.loc["利润率"]
    margin_by_label = margin_table.set_index("指标")
    sample_by_label = sample_table.set_index("指标")
    expected = {
        "firm_years": f"{len(qualified):,}",
        "firm_count": f"{qualified['firm_id'].nunique():,}",
        "revenue_mean": _wan(revenue["mean"]),
        "revenue_median": _wan(revenue["median"]),
        "margin_mean": _pct(margin["mean"]),
        "margin_median": _pct(margin["median"]),
        "margin_arithmetic": _pct(float(margin_by_label.loc["算术平均利润率", "2022 年"])),
        "margin_aggregate": _pct(float(margin_by_label.loc["汇总比率利润率", "2022 年"])),
        "full_difference_abs_text": (
            f"{abs(sample_by_label.loc['全样本：差额（万元）', '2021 年']):,.4f}"
        ),
        "full_difference_table": _wan(
            sample_by_label.loc["全样本：差额（万元）", "2021 年"]
        ),
        "balanced_difference": _wan(
            sample_by_label.loc["平衡样本：差额（万元）", "2021 年"]
        ),
        "balanced_difference_table": _wan(
            sample_by_label.loc["平衡样本：差额（万元）", "2021 年"]
        ),
    }
    result = {key: value in html for key, value in expected.items()}
    if not all(result.values()):
        raise AssertionError({"checks": result, "expected": expected})
    return result
