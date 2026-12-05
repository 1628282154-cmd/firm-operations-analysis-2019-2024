"""Table-by-table cleaning and diagnostics for question 2 only."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import re
import unicodedata

import numpy as np
import pandas as pd
from openpyxl import load_workbook


DATA_DIR = Path("data")
MISSING_TEXT = {"", "NA", "N/A", "NULL", "--"}
FINANCIAL_COLUMNS = ["revenue", "net_profit", "assets", "liabilities", "equity"]


def text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and np.isnan(value):
        return ""
    result = unicodedata.normalize("NFKC", str(value))
    return result.replace("\ufeff", "").replace("\u200b", "").strip()


def missing(value: object) -> bool:
    return text(value).upper() in MISSING_TEXT


def column_name(value: object) -> str:
    result = text(value)
    if result.startswith("来源_"):
        result = result[3:]
    return result


def read_csv(filename: str, encoding: str, separator: str) -> pd.DataFrame:
    frame = pd.read_csv(
        DATA_DIR / filename,
        dtype=str,
        encoding=encoding,
        sep=separator,
        keep_default_na=False,
    )
    frame.columns = [column_name(col) for col in frame.columns]
    frame.insert(0, "source_row", np.arange(2, len(frame) + 2))
    frame.insert(0, "source_file", filename)
    return frame.map(text)


def read_excel(filename: str) -> pd.DataFrame:
    workbook = load_workbook(DATA_DIR / filename, read_only=True, data_only=False)
    worksheet = workbook["data"]
    rows = list(worksheet.iter_rows(values_only=True))
    workbook.close()
    header = list(rows[2])
    header[0] = "excel_serial_index"
    columns = [
        "excel_serial_index" if index == 0 else column_name(value)
        for index, value in enumerate(header)
    ]
    frame = pd.DataFrame(rows[3:], columns=columns)
    frame.insert(0, "source_row", np.arange(4, len(frame) + 4))
    frame.insert(0, "source_file", filename)
    return frame.map(text)


def raw_tables() -> dict[str, pd.DataFrame]:
    return {
        "registry": read_csv("enterprise_registry.csv", "gb18030", ";"),
        "profile": read_excel("enterprise_profile_history.xlsx"),
        "crosswalk": read_csv("entity_crosswalk.csv", "utf-8", ","),
        "batch1": read_csv("financial_batch_1.csv", "gb18030", ";"),
        "batch2": read_excel("financial_batch_2.xlsx"),
        "key": read_excel("key_enterprise_history.xlsx"),
        "indicators": read_csv("financial_indicators.csv", "gb18030", ";"),
    }


def date_status(value: object) -> tuple[pd.Timestamp, str]:
    value_text = text(value)
    if value_text == "" or value_text.upper() in MISSING_TEXT:
        return pd.NaT, "empty"
    if re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}", value_text):
        return pd.NaT, "ambiguous_day_month"
    if re.fullmatch(r"\d{5}(?:\.0+)?", value_text):
        return (
            pd.Timestamp("1899-12-30") + pd.to_timedelta(float(value_text), unit="D"),
            "excel_serial",
        )
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value_text):
        status = "iso"
    elif re.fullmatch(r"\d{4}/\d{2}/\d{2}", value_text):
        status = "slash"
    else:
        status = "invalid"
    try:
        return pd.Timestamp(value_text).normalize(), status
    except (ValueError, TypeError):
        return pd.NaT, "invalid"


def convert_dates(
    frame: pd.DataFrame, columns: list[str]
) -> tuple[pd.DataFrame, dict[str, dict[str, int]], pd.DataFrame]:
    result = frame.copy()
    audit: dict[str, dict[str, int]] = {}
    detail_rows: list[pd.DataFrame] = []
    for column in columns:
        parsed_status = [date_status(value) for value in result[column]]
        result[column] = [item[0] for item in parsed_status]
        statuses = pd.Series([item[1] for item in parsed_status], index=result.index)
        result[f"_{column}_was_empty"] = statuses.eq("empty")
        result[f"_{column}_unparseable"] = statuses.isin(
            ["ambiguous_day_month", "invalid"]
        )
        audit[column] = statuses.value_counts().to_dict()
        bad = statuses.isin(["ambiguous_day_month", "invalid"])
        if bad.any():
            detail_rows.append(
                result.loc[
                    bad,
                    ["source_file", "source_row", column],
                ].assign(date_column=column, issue=statuses[bad])
            )
    details = (
        pd.concat(detail_rows, ignore_index=True)
        if detail_rows
        else pd.DataFrame(columns=["source_file", "source_row", "date_column", "issue"])
    )
    return result, audit, details


def number_status(value: object) -> tuple[float, str]:
    value_text = text(value)
    if value_text == "" or value_text.upper() in MISSING_TEXT:
        return np.nan, "empty"
    negative = value_text.startswith("(") and value_text.endswith(")")
    core = value_text[1:-1] if negative else value_text
    currency = "￥" in core or "¥" in core
    core = core.replace("￥", "").replace("¥", "").replace(" ", "")
    if re.fullmatch(r"-?\d+", core):
        status = "integer"
        parsed = float(core)
    elif re.fullmatch(r"-?\d+,\d+", core):
        status = "comma_decimal"
        parsed = float(core.replace(",", "."))
    elif re.fullmatch(r"-?\d+\.\d+", core):
        status = "dot_decimal"
        parsed = float(core)
    elif "," in core and "." in core and re.fullmatch(
        r"-?\d{1,3}(,\d{3})+(\.\d+)?", core
    ):
        status = "currency_thousands" if currency else "mixed_grouping"
        parsed = float(core.replace(",", ""))
    else:
        return np.nan, "invalid"
    if negative:
        parsed = -parsed
        status = "parentheses_negative"
    return parsed, status


def ratio_status(value: object, unit: object) -> tuple[float, str]:
    value_text = text(value)
    if value_text == "" or value_text.upper() in MISSING_TEXT:
        return np.nan, "empty"
    had_percent = "%" in value_text
    parsed, status = number_status(value_text.replace("%", ""))
    if np.isnan(parsed):
        return np.nan, "invalid"
    if had_percent or text(unit).lower() in {"percent", "%", "百分比"}:
        parsed /= 100
    return parsed, "percent" if had_percent else status


def clean_base(raw: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, int], int, pd.DataFrame]:
    frame = raw.copy()
    business_columns = [
        col
        for col in frame.columns
        if col not in {"source_file", "source_row"}
    ]
    header_values = set(business_columns)
    blank = frame[business_columns].apply(
        lambda row: all(value == "" for value in row), axis=1
    )
    repeated = frame[business_columns].apply(
        lambda row: any(value in header_values for value in row), axis=1
    )
    summary = frame[business_columns].apply(
        lambda row: any(
            "合计" in value or "小计" in value or value in {"合计", "小计", "总计"}
            for value in row
        ),
        axis=1,
    )
    nonbusiness = blank | repeated | summary
    examples = frame.loc[nonbusiness].copy()
    frame = frame.loc[~nonbusiness].drop(
        columns=["export_batch_note", "excel_serial_index"],
        errors="ignore",
    )
    business_columns = [
        col
        for col in frame.columns
        if col not in {"source_file", "source_row"}
    ]
    duplicate_mask = frame.duplicated(subset=business_columns, keep="first")
    duplicate_examples = frame.loc[duplicate_mask].copy()
    frame = frame.loc[~duplicate_mask].copy()
    return (
        frame,
        {
            "blank": int(blank.sum()),
            "repeated_header": int(repeated.sum()),
            "summary": int(summary.sum()),
        },
        int(duplicate_mask.sum()),
        pd.concat([examples, duplicate_examples], ignore_index=True),
    )


def key_summary(frame: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    rows = []
    for column in columns:
        if column not in frame:
            continue
        values = frame[column].map(text)
        nonempty = values[values != ""]
        rows.append(
            {
                "column": column,
                "missing": int((values == "").sum()),
                "duplicated_rows": int(nonempty.duplicated(keep=False).sum()),
                "unique_nonempty": int(nonempty.nunique()),
            }
        )
    return pd.DataFrame(rows)


def conversion_audit(raw: pd.DataFrame, clean: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for column in raw.columns:
        if column in {"source_file", "source_row"}:
            continue
        before = raw[column]
        before_missing = before.map(missing).sum()
        if column in clean:
            after_missing = clean[column].isna().sum()
            after_type = str(clean[column].dtype)
        else:
            after_missing = "剔除"
            after_type = "剔除"
        rows.append(
            {
                "column": column,
                "before_type": "文本",
                "before_missing": int(before_missing),
                "after_type": after_type,
                "after_missing": after_missing,
            }
        )
    return pd.DataFrame(rows)


@dataclass
class TablePrep:
    name: str
    raw: pd.DataFrame
    clean: pd.DataFrame
    nonbusiness: dict[str, int]
    duplicate_count: int
    date_audit: dict[str, dict[str, int]]
    key_audit: pd.DataFrame
    extra: dict[str, object] = field(default_factory=dict)
    examples: pd.DataFrame = field(default_factory=pd.DataFrame)


def _prepare_simple(
    name: str,
    raw: pd.DataFrame,
    date_columns: list[str],
    key_columns: list[str],
    integer_columns: list[str] | None = None,
) -> TablePrep:
    frame, nonbusiness, duplicate_count, examples = clean_base(raw)
    frame, date_audit, date_examples = convert_dates(frame, date_columns)
    for column in integer_columns or []:
        frame[column] = pd.to_numeric(frame[column], errors="coerce").astype("Int64")
    key_audit = key_summary(frame, key_columns)
    if "source_code" in frame and "source_code" not in key_columns:
        key_audit = pd.concat(
            [
                key_audit,
                key_summary(frame, ["source_code"]).assign(
                    column=lambda d: "source_code（允许一码多期）"
                ),
            ],
            ignore_index=True,
        )
    return TablePrep(
        name=name,
        raw=raw,
        clean=frame,
        nonbusiness=nonbusiness,
        duplicate_count=duplicate_count,
        date_audit=date_audit,
        key_audit=key_audit,
        examples=pd.concat([examples, date_examples], ignore_index=True),
    )


def prepare_registry(raw: pd.DataFrame) -> TablePrep:
    prep = _prepare_simple(
        "enterprise_registry",
        raw,
        ["published_date", "established_date", "exit_date", "code_reference_date"],
        ["registry_record_id", "supersedes_record_id"],
        ["version"],
    )
    bad = (
        prep.clean["published_date"].notna()
        & prep.clean["established_date"].notna()
        & prep.clean["published_date"].lt(prep.clean["established_date"])
    )
    prep.clean.loc[bad, "published_date"] = pd.NaT
    prep.extra["published_before_established"] = int(bad.sum())
    prep.extra["exit_date_empty"] = int(prep.clean["_exit_date_was_empty"].sum())
    return prep


def prepare_profile(raw: pd.DataFrame) -> TablePrep:
    prep = _prepare_simple(
        "enterprise_profile_history",
        raw,
        ["published_date", "valid_from", "valid_to", "code_reference_date"],
        ["profile_record_id", "supersedes_record_id"],
        ["version"],
    )
    prep.extra["valid_to_empty"] = int(
        prep.clean["_valid_to_was_empty"].sum()
    )
    prep.extra["valid_to_unparseable"] = int(
        prep.clean["_valid_to_unparseable"].sum()
    )
    return prep


def prepare_crosswalk(raw: pd.DataFrame) -> TablePrep:
    prep = _prepare_simple(
        "entity_crosswalk",
        raw,
        ["published_date", "valid_from", "valid_to"],
        ["source_code", "firm_id"],
    )
    prep.extra["valid_to_empty"] = int(
        prep.clean["_valid_to_was_empty"].sum()
    )
    prep.extra["valid_to_unparseable"] = int(
        prep.clean["_valid_to_unparseable"].sum()
    )
    return prep


def prepare_key(raw: pd.DataFrame) -> TablePrep:
    prep = _prepare_simple(
        "key_enterprise_history",
        raw,
        ["published_date", "code_reference_date"],
        ["list_record_id", "supersedes_record_id"],
        ["version", "list_year"],
    )
    prep.extra["is_key_counts"] = prep.clean["is_key"].value_counts(dropna=False).to_dict()
    prep.extra["rating_counts"] = prep.clean["rating"].replace("", np.nan).value_counts(dropna=False).to_dict()
    prep.extra["remark_nonmissing"] = int((~prep.clean["remark"].map(missing)).sum())
    return prep


def prepare_financial(raw: pd.DataFrame, name: str) -> TablePrep:
    frame, nonbusiness, duplicate_count, examples = clean_base(raw)
    frame, date_audit, date_examples = convert_dates(
        frame, ["published_date", "code_reference_date"]
    )
    frame["version"] = pd.to_numeric(frame["version"], errors="coerce").astype("Int64")
    frame["report_year"] = pd.to_numeric(
        frame["report_year"], errors="coerce"
    ).astype("Int64")

    numeric_statuses: dict[str, dict[str, int]] = {}
    numeric_examples: list[pd.DataFrame] = []
    for column in [*FINANCIAL_COLUMNS, "employees"]:
        status = [number_status(value) for value in frame[column]]
        frame[column] = [item[0] for item in status]
        flags = pd.Series([item[1] for item in status], index=frame.index)
        numeric_statuses[column] = flags.value_counts().to_dict()
        invalid = flags.eq("invalid") & ~frame[column].notna()
        if invalid.any():
            numeric_examples.append(
                frame.loc[
                    invalid,
                    ["source_file", "source_row", column],
                ].assign(column=column, issue="invalid_numeric")
            )

    invalid_nonnegative = {}
    invalid_nonnegative_examples: list[pd.DataFrame] = []
    employee_examples: list[pd.DataFrame] = []
    for column in ["revenue", "assets", "liabilities"]:
        invalid = frame[column].notna() & frame[column].lt(0)
        invalid_nonnegative[column] = int(invalid.sum())
        if invalid.any():
            invalid_nonnegative_examples.append(
                frame.loc[
                    invalid,
                    ["source_file", "source_row", column],
                ].assign(issue=f"negative_{column}")
            )
        frame.loc[invalid, column] = np.nan
    invalid_employees = frame["employees"].notna() & (
        frame["employees"].lt(0)
        | ~frame["employees"].map(lambda value: float(value).is_integer())
    )
    if invalid_employees.any():
        employee_examples.append(
            frame.loc[
                invalid_employees,
                ["source_file", "source_row", "employees"],
            ].assign(issue="employees_not_nonnegative_integer")
        )
    frame.loc[invalid_employees, "employees"] = np.nan

    missing_unit = frame["amount_unit"].map(missing)
    factors = frame["amount_unit"].map({"元": 1 / 10_000, "万元": 1.0, "百万元": 100.0})
    for column in FINANCIAL_COLUMNS:
        frame[column] = frame[column] * factors
        frame.loc[missing_unit | factors.isna(), column] = np.nan

    negative_profit = int(frame["net_profit"].lt(0).sum())
    negative_equity = int(frame["equity"].lt(0).sum())
    complete = frame[["assets", "liabilities", "equity"]].notna().all(axis=1)
    difference = frame["assets"] - frame["liabilities"] - frame["equity"]
    identity_reject = complete & difference.abs().gt(0.03)
    identity_examples = frame.loc[
        identity_reject,
        ["report_id", "published_date", "assets", "liabilities", "equity", "source_file", "source_row"],
    ].copy()
    identity_examples["identity_difference"] = difference[identity_reject]
    frame = frame.loc[~identity_reject].copy()

    if len(frame):
        highest_index = frame["revenue"].idxmax()
        highest = frame.loc[highest_index]
        highest_raw = raw.loc[
            raw["source_file"].eq(highest["source_file"])
            & raw["source_row"].eq(highest["source_row"])
        ]
    else:
        highest = None
        highest_raw = pd.DataFrame()
    key_audit = pd.concat(
        [
            key_summary(frame, ["report_id", "supersedes_report_id"]),
            key_summary(frame, ["source_code"]).assign(
                column=lambda d: "source_code（允许一码多期）"
            ),
        ],
        ignore_index=True,
    )
    prep = TablePrep(
        name=name,
        raw=raw,
        clean=frame,
        nonbusiness=nonbusiness,
        duplicate_count=duplicate_count,
        date_audit=date_audit,
        key_audit=key_audit,
        extra={
            "numeric_statuses": numeric_statuses,
            "invalid_nonnegative": invalid_nonnegative,
            "invalid_employees": int(invalid_employees.sum()),
            "missing_amount_unit": int(missing_unit.sum()),
            "negative_profit_before_identity": negative_profit,
            "negative_equity_before_identity": negative_equity,
            "identity_rejected": int(identity_reject.sum()),
            "identity_examples": identity_examples,
            "highest_revenue_record": highest,
            "highest_revenue_raw": highest_raw,
        },
        examples=pd.concat(
            [
                examples,
                date_examples,
                *numeric_examples,
                *invalid_nonnegative_examples,
                *employee_examples,
            ],
            ignore_index=True,
        ),
    )
    return prep


def prepare_indicators(raw: pd.DataFrame) -> TablePrep:
    prep = _prepare_simple(
        "financial_indicators",
        raw,
        ["published_date"],
        ["report_id", "roe_prior_report_id"],
    )
    ratio_columns = [
        "asset_liability_ratio",
        "roe",
        "current_ratio",
        "quick_ratio",
    ]
    ratio_audit = {}
    indicator_examples: list[pd.DataFrame] = []
    for column in ratio_columns:
        parsed = [
            ratio_status(value, unit)
            for value, unit in zip(prep.clean[column], prep.clean["ratio_unit"])
        ]
        parsed_status = pd.Series(
            [item[1] for item in parsed], index=prep.clean.index
        )
        invalid = parsed_status.eq("invalid")
        if invalid.any():
            indicator_examples.append(
                prep.clean.loc[
                    invalid,
                    ["source_file", "source_row", column],
                ].assign(issue=f"invalid_{column}")
            )
        prep.clean[column] = [item[0] for item in parsed]
        ratio_audit[column] = parsed_status.value_counts().to_dict()
    prep.clean["total_asset_turnover"] = np.nan
    prep.extra["ratio_statuses"] = ratio_audit
    prep.extra["total_asset_turnover_nonmissing"] = int(
        (~prep.raw["total_asset_turnover"].map(missing)).sum()
    )
    prep.examples = pd.concat(
        [prep.examples, *indicator_examples], ignore_index=True
    )
    return prep


def prepare_all_tables() -> dict[str, TablePrep]:
    raw = raw_tables()
    return {
        "registry": prepare_registry(raw["registry"]),
        "profile": prepare_profile(raw["profile"]),
        "crosswalk": prepare_crosswalk(raw["crosswalk"]),
        "batch1": prepare_financial(raw["batch1"], "financial_batch_1"),
        "batch2": prepare_financial(raw["batch2"], "financial_batch_2"),
        "key": prepare_key(raw["key"]),
        "indicators": prepare_indicators(raw["indicators"]),
    }


def display_prep(prep: TablePrep) -> None:
    print(f"### {prep.name}")
    print(f"原始读取行数: {len(prep.raw)}")
    print(f"清洗后业务行数: {len(prep.clean)}")
    print(f"非业务行: {prep.nonbusiness}")
    print(f"完整重复记录: {prep.duplicate_count}")
    print("\n原始读取前 10 行")
    display(prep.raw.head(10))
    print(f"原始行列数: {prep.raw.shape}")
    print("\n原始空值概况")
    display(
        prep.raw.drop(columns=["source_file", "source_row"], errors="ignore")
        .map(missing)
        .sum()
        .to_frame("missing_count")
    )
    print("\n逐列清洗前后类型与空值数")
    display(conversion_audit(prep.raw, prep.clean))
    print("\n日期解析概况")
    display(pd.DataFrame(prep.date_audit).T.fillna(0).astype(int))
    print("\n业务标识与引用诊断")
    display(prep.key_audit)
    print("\n异常或非业务原因计数")
    display(pd.Series(prep.nonbusiness, name="count").to_frame())
    if len(prep.examples):
        print("\n代表性异常或非业务核查记录（最多前 10 行）")
        display(prep.examples.head(10))
    for key, value in prep.extra.items():
        if isinstance(value, (pd.DataFrame, pd.Series)):
            print(f"\n{key}")
            display(value)
        else:
            print(f"{key}: {value}")
    print("\n清洗后的前 10 行")
    display(prep.clean.head(10))


def display_financial_examples(prep: TablePrep) -> None:
    print("会计恒等式超限记录")
    display(prep.extra["identity_examples"])
    print("营业收入最高的清洗后记录")
    display(prep.extra["highest_revenue_record"].to_frame().T)
    print("营业收入最高记录对应的原始值")
    display(prep.extra["highest_revenue_raw"])
