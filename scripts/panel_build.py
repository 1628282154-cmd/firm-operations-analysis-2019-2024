"""Question 3 panel construction from the seven cleaned tables."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from scripts.cleaning_diagnostics import (
    FINANCIAL_COLUMNS,
    TablePrep,
    text,
)


CUTOFF = pd.Timestamp("2026-01-01")
OPEN_END = pd.Timestamp("9999-12-31")


def split_visible(
    frame: pd.DataFrame, cutoff: pd.Timestamp = CUTOFF
) -> tuple[pd.DataFrame, dict[str, int]]:
    published = pd.to_datetime(frame["published_date"], errors="coerce")
    unknown = published.isna()
    after = published.notna() & published.ge(cutoff)
    visible = frame.loc[~(unknown | after)].copy()
    return visible, {
        "visible": len(visible),
        "published_unknown": int(unknown.sum()),
        "published_on_or_after_cutoff": int(after.sum()),
    }


def add_row_key(frame: pd.DataFrame) -> pd.DataFrame:
    result = frame.copy()
    result["_row_key"] = (
        result["source_file"].astype(str) + ":" + result["source_row"].astype(str)
    )
    return result


def match_firm_ids(
    frame: pd.DataFrame, crosswalk_visible: pd.DataFrame
) -> tuple[pd.DataFrame, dict[str, int], pd.DataFrame]:
    base = add_row_key(frame)
    crosswalk = crosswalk_visible.loc[
        crosswalk_visible["valid_from"].notna()
        & (~crosswalk_visible["_valid_to_unparseable"])
        & crosswalk_visible["source_code"].ne("")
        & crosswalk_visible["firm_id"].ne("")
    ].copy()
    merged = base.merge(
        crosswalk[
            ["source_code", "firm_id", "valid_from", "valid_to"]
        ],
        on="source_code",
        how="left",
        suffixes=("", "_crosswalk"),
    )
    valid_interval = (
        merged["firm_id"].notna()
        & merged["valid_from"].le(merged["code_reference_date"])
        & (
            merged["valid_to"].isna()
            | merged["valid_to"].gt(merged["code_reference_date"])
        )
    )
    matches = merged.loc[valid_interval]
    counts = matches.groupby("_row_key")["firm_id"].nunique()
    unique_keys = counts[counts == 1].index
    assigned = (
        matches.loc[matches["_row_key"].isin(unique_keys)]
        .sort_values(["source_file", "source_row"])
        .drop_duplicates("_row_key")
        .set_index("_row_key")["firm_id"]
    )
    result = base.copy()
    result["firm_id"] = result["_row_key"].map(assigned)
    multi_keys = set(counts[counts > 1].index)
    zero_keys = set(result.loc[~result["_row_key"].isin(matches["_row_key"]), "_row_key"])
    result["_firm_match_status"] = np.select(
        [
            result["_row_key"].isin(multi_keys),
            result["firm_id"].notna(),
            result["_row_key"].isin(zero_keys),
        ],
        ["multi", "unique", "zero"],
        default="zero",
    )
    examples = result.loc[
        result["_firm_match_status"].ne("unique"),
        [
            "source_file",
            "source_row",
            "source_code",
            "code_reference_date",
            "firm_id",
            "_firm_match_status",
        ],
    ].head(10)
    return result.drop(columns=["_row_key"]), {
        "unique": int(result["firm_id"].notna().sum()),
        "zero": int(result["_firm_match_status"].eq("zero").sum()),
        "multi": int(result["_firm_match_status"].eq("multi").sum()),
    }, examples


def values_equivalent(left: object, right: object) -> bool:
    if pd.isna(left) and pd.isna(right):
        return True
    if pd.isna(left) or pd.isna(right):
        return False
    if isinstance(left, (int, float, np.integer, np.floating)) and isinstance(
        right, (int, float, np.integer, np.floating)
    ):
        return abs(float(left) - float(right)) <= 1e-8
    return text(left) == text(right)


@dataclass
class ReconcileResult:
    reports: pd.DataFrame
    duplicate_audit: pd.DataFrame
    duplicate_examples: pd.DataFrame
    conflict_rows: pd.DataFrame
    blocked_firm_years: set[tuple[str, int]]
    blocked_before_cutoff_rows: int


def reconcile_report_copies(
    reports: pd.DataFrame,
    identity_rejections: pd.DataFrame,
    cutoff: pd.Timestamp = CUTOFF,
) -> ReconcileResult:
    rejected_visible_ids = set(
        identity_rejections.loc[
            identity_rejections["published_date"].notna()
            & identity_rejections["published_date"].lt(cutoff),
            "report_id",
        ].map(text)
    )
    cross_batch_block = reports["report_id"].map(text).isin(rejected_visible_ids)
    reports = reports.loc[~cross_batch_block].copy()

    compare_columns = [
        "employees",
        *FINANCIAL_COLUMNS,
        "supersedes_report_id",
        "published_date",
        "version",
        "report_year",
        "code_reference_date",
        "source_code",
        "firm_id",
    ]
    audit_rows: list[dict[str, object]] = []
    duplicate_examples: list[pd.DataFrame] = []
    conflicts: list[pd.DataFrame] = []
    blocked: set[tuple[str, int]] = set()
    selected_rows: list[pd.Series] = []
    for report_id, group in reports.groupby("report_id", dropna=False, sort=False):
        group = group.sort_values(["source_file", "source_row"])
        report_id_text = text(report_id)
        if report_id_text == "":
            status = "missing_id"
        else:
            reference = group.iloc[0]
            equivalent = True
            for _, candidate in group.iloc[1:].iterrows():
                if any(
                    not values_equivalent(reference[column], candidate[column])
                    for column in compare_columns
                ):
                    equivalent = False
                    break
            if len(group) == 1:
                status = "unique"
            elif equivalent:
                status = "equivalent_duplicate"
            else:
                status = "conflict"
        audit_rows.append(
            {
                "report_id": report_id_text,
                "source_rows": len(group),
                "status": status,
            }
        )
        if status == "equivalent_duplicate":
            duplicate_examples.append(group)
            selected_rows.append(group.iloc[0])
        elif status == "unique":
            selected_rows.append(group.iloc[0])
        else:
            conflicts.append(group)
            for _, row in group.iterrows():
                firm_id = text(row["firm_id"])
                year = row["report_year"]
                if firm_id and pd.notna(year):
                    blocked.add((firm_id, int(year)))

    conflict_rows = (
        pd.concat(conflicts, ignore_index=True)
        if conflicts
        else reports.iloc[0:0].copy()
    )
    selected = (
        pd.DataFrame(selected_rows).reset_index(drop=True)
        if selected_rows
        else reports.iloc[0:0].copy()
    )
    return ReconcileResult(
        reports=selected,
        duplicate_audit=pd.DataFrame(audit_rows),
        duplicate_examples=(
            pd.concat(duplicate_examples, ignore_index=True)
            if duplicate_examples
            else reports.iloc[0:0].copy()
        ),
        conflict_rows=conflict_rows,
        blocked_firm_years=blocked,
        blocked_before_cutoff_rows=int(cross_batch_block.sum()),
    )


def resolve_revision_chains(
    frame: pd.DataFrame,
    id_column: str,
    supersedes_column: str,
    group_columns: list[str],
) -> tuple[pd.DataFrame, pd.DataFrame]:
    rows: list[pd.Series] = []
    audit: list[dict[str, object]] = []
    working = frame.copy()
    working["_group_key"] = working[group_columns].astype(str).agg("|".join, axis=1)
    for group_key, group in working.groupby("_group_key", sort=False):
        ids = group[id_column].map(text)
        if ids.eq("").any():
            audit.append(
                {"group_key": group_key, "status": "missing_id", "source_rows": len(group), "finals": 0}
            )
            continue
        if ids.duplicated(keep=False).any():
            audit.append(
                {"group_key": group_key, "status": "conflicting_id", "source_rows": len(group), "finals": 0}
            )
            continue
        records = group.assign(_id=ids).set_index("_id", drop=False)
        references = records[supersedes_column].map(text)
        if any(current == previous for current, previous in references.items() if previous):
            audit.append(
                {"group_key": group_key, "status": "self_reference", "source_rows": len(group), "finals": 0}
            )
            continue
        referenced_ids = {ref for ref in references if ref in records.index}
        finals = [report_id for report_id in records.index if report_id not in referenced_ids]
        if len(finals) != 1:
            audit.append(
                {
                    "group_key": group_key,
                    "status": "multiple_final" if finals else "no_final",
                    "source_rows": len(group),
                    "finals": len(finals),
                }
            )
            continue
        current = finals[0]
        visited: set[str] = set()
        while current in records.index:
            if current in visited:
                break
            visited.add(current)
            previous = text(records.loc[current, supersedes_column])
            if previous == "":
                break
            current = previous
        if visited != set(records.index):
            status = "cycle" if current in visited else "disconnected_chain"
            audit.append(
                {"group_key": group_key, "status": status, "source_rows": len(group), "finals": 1}
            )
            continue
        rows.append(records.loc[finals[0]])
        audit.append(
            {"group_key": group_key, "status": "selected", "source_rows": len(group), "finals": 1}
        )
    selected = (
        pd.DataFrame(rows).drop(columns=["_group_key"], errors="ignore").reset_index(drop=True)
        if rows
        else frame.iloc[0:0].copy()
    )
    return selected, pd.DataFrame(audit)


def select_report_versions(
    reconciliation: ReconcileResult,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    working = reconciliation.reports.copy()
    working = working.loc[working["firm_id"].notna() & working["report_year"].notna()]
    keep = [
        (text(row.firm_id), int(row.report_year)) not in reconciliation.blocked_firm_years
        for row in working.itertuples()
    ]
    working = working.loc[keep]
    return resolve_revision_chains(
        working,
        id_column="report_id",
        supersedes_column="supersedes_report_id",
        group_columns=["firm_id", "report_year"],
    )


def attach_registry(
    panel: pd.DataFrame, registry: pd.DataFrame
) -> tuple[pd.DataFrame, pd.DataFrame]:
    selected, audit = resolve_revision_chains(
        registry.loc[registry["firm_id"].notna()],
        id_column="registry_record_id",
        supersedes_column="supersedes_record_id",
        group_columns=["firm_id"],
    )
    lookup = selected[
        [
            "firm_id",
            "registry_record_id",
            "firm_name",
            "established_date",
            "exit_date",
            "published_date",
        ]
    ].rename(columns={"published_date": "registry_published_date"})
    result = panel.merge(lookup, on="firm_id", how="left")
    result["_registry_status"] = np.where(
        result["registry_record_id"].notna(), "matched_unique", "unmatched"
    )
    return result, audit


def attach_profile(
    panel: pd.DataFrame, profile: pd.DataFrame
) -> tuple[pd.DataFrame, pd.DataFrame]:
    active = profile.loc[
        profile["firm_id"].notna()
        & profile["valid_from"].notna()
        & (~profile["_valid_to_unparseable"])
    ].copy()
    superseded = set(active["supersedes_record_id"].map(text)) - {""}
    active = active.loc[
        ~active["profile_record_id"].map(text).isin(superseded)
    ].copy()
    active["_valid_to_effective"] = active["valid_to"].fillna(OPEN_END)
    left = panel[["_panel_id", "firm_id", "report_year"]].copy()
    left["year_end"] = pd.to_datetime(left["report_year"].astype(str) + "-12-31")
    candidates = left.merge(active, on="firm_id", how="left")
    valid = (
        candidates["profile_record_id"].notna()
        & candidates["valid_from"].le(candidates["year_end"])
        & candidates["_valid_to_effective"].gt(candidates["year_end"])
    )
    candidates = candidates.loc[valid].copy()
    attr_columns = ["industry", "district", "enterprise_type"]
    candidates["_attribute_key"] = (
        candidates[attr_columns].fillna("__NA__").astype(str).agg("|".join, axis=1)
    )
    distinct = candidates.groupby("_panel_id")["_attribute_key"].nunique()
    chosen = (
        candidates.loc[candidates["_panel_id"].isin(distinct[distinct == 1].index)]
        .sort_values(["profile_record_id", "source_file", "source_row"])
        .drop_duplicates("_panel_id")
        .rename(
            columns={
                "version": "profile_version",
                "published_date": "profile_published_date",
                "valid_from": "profile_valid_from",
                "valid_to": "profile_valid_to",
            }
        )
    )
    lookup_columns = [
        "_panel_id",
        "profile_record_id",
        "profile_version",
        "profile_published_date",
        "profile_valid_from",
        "profile_valid_to",
        *attr_columns,
    ]
    result = panel.merge(chosen[lookup_columns], on="_panel_id", how="left")
    result["_profile_status"] = np.select(
        [
            result["profile_record_id"].notna(),
            result["_panel_id"].isin(distinct[distinct > 1].index),
        ],
        ["matched_unique", "multiple_different_values"],
        default="unmatched",
    )
    audit = (
        result.groupby("_profile_status")
        .size()
        .rename("count")
        .reset_index()
    )
    return result, audit


def attach_key_enterprise(
    panel: pd.DataFrame, key_history: pd.DataFrame
) -> tuple[pd.DataFrame, pd.DataFrame]:
    selected, audit = resolve_revision_chains(
        key_history.loc[
            key_history["firm_id"].notna() & key_history["list_year"].notna()
        ],
        id_column="list_record_id",
        supersedes_column="supersedes_record_id",
        group_columns=["firm_id", "list_year"],
    )
    lookup = selected[
        [
            "firm_id",
            "list_year",
            "list_record_id",
            "version",
            "published_date",
            "is_key",
            "rating",
        ]
    ].rename(
        columns={"version": "list_version", "published_date": "list_published_date"}
    )
    result = panel.merge(
        lookup,
        left_on=["firm_id", "report_year"],
        right_on=["firm_id", "list_year"],
        how="left",
    )
    result["_key_status"] = np.where(
        result["list_record_id"].notna(), "matched_unique", "unmatched"
    )
    result["is_key"] = result["is_key"].replace("", np.nan).fillna("未知")
    return result.drop(columns=["list_year"]), audit


def attach_indicators(
    panel: pd.DataFrame, indicators: pd.DataFrame
) -> tuple[pd.DataFrame, pd.DataFrame]:
    ids = indicators["report_id"].map(text)
    audit = pd.DataFrame(
        [
            {"status": "missing_id", "count": int(ids.eq("").sum())},
            {
                "status": "conflicting_id",
                "count": int(ids[ids.ne("")].duplicated(keep=False).sum()),
            },
            {"status": "selected", "count": int(ids.ne("").sum())},
        ]
    )
    selected = indicators.loc[ids.ne("") & ~ids.duplicated(keep="first")].copy()
    lookup = selected[
        [
            "report_id",
            "asset_liability_ratio",
            "roe",
            "current_ratio",
            "quick_ratio",
            "roe_prior_report_id",
            "published_date",
        ]
    ].rename(
        columns={
            "asset_liability_ratio": "original_asset_liability_ratio",
            "roe": "original_roe",
            "current_ratio": "original_current_ratio",
            "quick_ratio": "original_quick_ratio",
            "published_date": "indicator_published_date",
        }
    )
    result = panel.merge(lookup, on="report_id", how="left")
    result["_indicator_status"] = np.where(
        result["indicator_published_date"].notna(), "matched", "unmatched"
    )
    return result, audit


@dataclass
class Q3Result:
    visible_tables: dict[str, pd.DataFrame]
    visibility_audit: dict[str, dict[str, int]]
    firm_match_audit: dict[str, dict[str, int]]
    firm_match_examples: dict[str, pd.DataFrame]
    identity_rejections: pd.DataFrame
    reconciliation: ReconcileResult
    selected_reports: pd.DataFrame
    report_version_audit: pd.DataFrame
    registry_audit: pd.DataFrame
    profile_audit: pd.DataFrame
    key_audit: pd.DataFrame
    indicator_audit: pd.DataFrame
    panel: pd.DataFrame
    join_checks: dict[str, object]


def build_q3(
    cleaned_tables: dict[str, pd.DataFrame],
    identity_rejections: pd.DataFrame,
    cutoff: pd.Timestamp = CUTOFF,
) -> Q3Result:
    visible_tables: dict[str, pd.DataFrame] = {}
    visibility_audit: dict[str, dict[str, int]] = {}
    for name, frame in cleaned_tables.items():
        visible_tables[name], visibility_audit[name] = split_visible(frame, cutoff)

    firm_match_audit: dict[str, dict[str, int]] = {}
    firm_match_examples: dict[str, pd.DataFrame] = {}
    crosswalk_visible = visible_tables["entity_crosswalk"]
    for name in [
        "enterprise_registry",
        "enterprise_profile_history",
        "key_enterprise_history",
        "financial_batch_1",
        "financial_batch_2",
    ]:
        visible_tables[name], firm_match_audit[name], firm_match_examples[name] = match_firm_ids(
            visible_tables[name], crosswalk_visible
        )

    reports = pd.concat(
        [
            visible_tables["financial_batch_1"],
            visible_tables["financial_batch_2"],
        ],
        ignore_index=True,
    )
    reconciliation = reconcile_report_copies(
        reports, identity_rejections, cutoff=cutoff
    )
    selected_reports, version_audit = select_report_versions(reconciliation)
    selected_reports = selected_reports.reset_index(drop=True)
    selected_reports["_panel_id"] = np.arange(len(selected_reports))

    panel = selected_reports[
        [
            "_panel_id",
            "firm_id",
            "report_year",
            "report_id",
            *FINANCIAL_COLUMNS,
            "employees",
            "published_date",
            "source_code",
            "code_reference_date",
            "source_file",
            "source_row",
            "version",
        ]
    ].rename(columns={"published_date": "report_published_date"})
    before = panel[
        ["firm_id", "report_year", "report_id", *FINANCIAL_COLUMNS, "employees"]
    ].copy()
    row_count = len(panel)
    panel, registry_audit = attach_registry(
        panel, visible_tables["enterprise_registry"]
    )
    panel, profile_audit = attach_profile(
        panel, visible_tables["enterprise_profile_history"]
    )
    panel, key_audit = attach_key_enterprise(
        panel, visible_tables["key_enterprise_history"]
    )
    panel, indicator_audit = attach_indicators(
        panel, visible_tables["financial_indicators"]
    )
    after = panel[
        ["firm_id", "report_year", "report_id", *FINANCIAL_COLUMNS, "employees"]
    ]
    numeric_unchanged = all(
        np.allclose(
            before[column].to_numpy(dtype=float),
            after[column].to_numpy(dtype=float),
            equal_nan=True,
            atol=0,
            rtol=0,
        )
        for column in [*FINANCIAL_COLUMNS, "employees"]
    )
    keys_unchanged = before[
        ["firm_id", "report_year", "report_id"]
    ].equals(after[["firm_id", "report_year", "report_id"]])
    join_checks = {
        "before_rows": row_count,
        "after_rows": len(panel),
        "unique_firm_year": not panel.duplicated(["firm_id", "report_year"]).any(),
        "financial_values_unchanged": numeric_unchanged,
        "keys_unchanged": keys_unchanged,
        "registry_unmatched": int(panel["_registry_status"].eq("unmatched").sum()),
        "profile_unmatched": int(panel["_profile_status"].eq("unmatched").sum()),
        "profile_multiple": int(
            panel["_profile_status"].eq("multiple_different_values").sum()
        ),
        "key_unmatched": int(panel["_key_status"].eq("unmatched").sum()),
        "indicator_unmatched": int(panel["_indicator_status"].eq("unmatched").sum()),
        "firms": int(panel["firm_id"].nunique()),
        "firm_years": len(panel),
    }
    assert join_checks["before_rows"] == join_checks["after_rows"]
    assert join_checks["unique_firm_year"]
    assert join_checks["financial_values_unchanged"]
    assert join_checks["keys_unchanged"]
    return Q3Result(
        visible_tables=visible_tables,
        visibility_audit=visibility_audit,
        firm_match_audit=firm_match_audit,
        firm_match_examples=firm_match_examples,
        identity_rejections=identity_rejections,
        reconciliation=reconciliation,
        selected_reports=selected_reports,
        report_version_audit=version_audit,
        registry_audit=registry_audit,
        profile_audit=profile_audit,
        key_audit=key_audit,
        indicator_audit=indicator_audit,
        panel=panel,
        join_checks=join_checks,
    )
