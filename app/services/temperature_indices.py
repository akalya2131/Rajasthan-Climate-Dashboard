"""
Annual temperature-index calculations and CSV validation for the Rajasthan Climate Dashboard.

Implements the 10 temperature indices following Final_Temp_Indices_Revised.m:
- Tmax: Annual mean of daily maximum temperature (ignoring NaNs)
- Tmin: Annual mean of daily minimum temperature (ignoring NaNs)
- Tavg: Annual mean of daily (Tmax + Tmin) / 2 (NaN if either is NaN)
- DTR: Annual mean of daily (Tmax - Tmin) (NaN if either is NaN)
- T90p: Count of days with Tmax > 90th percentile of 1951-1975 daily Tmax
- T10p: Count of days with Tmin < 10th percentile of 1951-1975 daily Tmin
- Tsumm: Mean of daily Tmax in March, April, May (ignoring NaNs)
- Twin: Mean of daily Tmin in December, January, February of the same calendar year (ignoring NaNs)
- T40D: Count of days with Tmax >= 40 (ignoring NaNs)
- T10D: Count of days with Tmin <= 10 (ignoring NaNs)

Percentile thresholds use NumPy's "hazen" method (Hyndman-Fan Type 5), matching MATLAB prctile.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Dict

import numpy as np
import pandas as pd

from app.services.geo_loader import load_crosswalk


TEMPERATURE_INDEX_NAMES = (
    "Tmax",
    "Tmin",
    "Tavg",
    "DTR",
    "T90p",
    "T10p",
    "Tsumm",
    "Twin",
    "T40D",
    "T10D",
)

TEMPERATURE_DISPLAY_ORDER = TEMPERATURE_INDEX_NAMES

TEMPERATURE_COUNT_INDICES = frozenset({"T90p", "T10p", "T40D", "T10D"})

HOT_DAY_THRESHOLD = 40.0
COLD_DAY_THRESHOLD = 10.0
SUMMER_MONTHS = (3, 4, 5)
WINTER_MONTHS = (12, 1, 2)

TEMPERATURE_UNIT_CONFIRMATION_NOTE = (
    "Thresholds (40, 10) in the supplied MATLAB methodology correspond to °C; "
    "the raw CSV headers do not explicitly state measurement units."
)

TEMPERATURE_INDEX_METADATA: dict[str, dict[str, object]] = {
    "Tmax": {
        "code": "Tmax",
        "label": "Annual average maximum temperature",
        "unit": "°C",
        "display_label": "Tmax – Annual average maximum temperature (°C)",
        "is_count": False,
    },
    "Tmin": {
        "code": "Tmin",
        "label": "Annual average minimum temperature",
        "unit": "°C",
        "display_label": "Tmin – Annual average minimum temperature (°C)",
        "is_count": False,
    },
    "Tavg": {
        "code": "Tavg",
        "label": "Annual average temperature",
        "unit": "°C",
        "display_label": "Tavg – Annual average temperature (°C)",
        "is_count": False,
    },
    "DTR": {
        "code": "DTR",
        "label": "Average daily temperature range",
        "unit": "°C",
        "display_label": "DTR – Average daily temperature range (°C)",
        "is_count": False,
    },
    "T90p": {
        "code": "T90p",
        "label": "Days with Tmax > 90th percentile",
        "unit": "days",
        "display_label": "T90p – Days with Tmax > 90th percentile (days)",
        "is_count": True,
    },
    "T10p": {
        "code": "T10p",
        "label": "Days with Tmin < 10th percentile",
        "unit": "days",
        "display_label": "T10p – Days with Tmin < 10th percentile (days)",
        "is_count": True,
    },
    "Tsumm": {
        "code": "Tsumm",
        "label": "Summer (MAM) average maximum temperature",
        "unit": "°C",
        "display_label": "Tsumm – Summer (MAM) average maximum temperature (°C)",
        "is_count": False,
    },
    "Twin": {
        "code": "Twin",
        "label": "Winter (DJF) average minimum temperature",
        "unit": "°C",
        "display_label": "Twin – Winter (DJF) average minimum temperature (°C)",
        "is_count": False,
    },
    "T40D": {
        "code": "T40D",
        "label": "Days with Tmax >= 40 °C",
        "unit": "days",
        "display_label": "T40D – Days with Tmax >= 40 °C (days)",
        "is_count": True,
    },
    "T10D": {
        "code": "T10D",
        "label": "Days with Tmin <= 10 °C",
        "unit": "days",
        "display_label": "T10D – Days with Tmin <= 10 °C (days)",
        "is_count": True,
    },
}


def _nanmean_or_nan(values: np.ndarray) -> float:
    """Return arithmetic mean of finite elements, or NaN if none are finite."""
    finite = values[np.isfinite(values)]
    if finite.size == 0:
        return float("nan")
    return float(finite.mean())


def _count_where(values: np.ndarray, predicate) -> int | float:
    """Apply predicate to finite elements; return NaN when the entire slice is missing."""
    finite = values[np.isfinite(values)]
    if finite.size == 0:
        return float("nan")
    return int(np.sum(predicate(finite)))


def calculate_single_temperature_index(
    tmax_values: np.ndarray,
    tmin_values: np.ndarray,
    months: np.ndarray,
    index_code: str,
    t90: float = 0.0,
    t10: float = 0.0,
) -> float | int:
    """Calculate one annual temperature index from sorted daily arrays for one calendar year."""
    if index_code == "Tmax":
        return _nanmean_or_nan(tmax_values)
    if index_code == "Tmin":
        return _nanmean_or_nan(tmin_values)
    if index_code == "Tavg":
        return _nanmean_or_nan((tmax_values + tmin_values) / 2.0)
    if index_code == "DTR":
        return _nanmean_or_nan(tmax_values - tmin_values)
    if index_code == "T90p":
        return _count_where(tmax_values, lambda v: v > t90)
    if index_code == "T10p":
        return _count_where(tmin_values, lambda v: v < t10)
    if index_code == "Tsumm":
        summer_mask = np.isin(months, SUMMER_MONTHS)
        return _nanmean_or_nan(tmax_values[summer_mask])
    if index_code == "Twin":
        winter_mask = np.isin(months, WINTER_MONTHS)
        return _nanmean_or_nan(tmin_values[winter_mask])
    if index_code == "T40D":
        return _count_where(tmax_values, lambda v: v >= HOT_DAY_THRESHOLD)
    if index_code == "T10D":
        return _count_where(tmin_values, lambda v: v <= COLD_DAY_THRESHOLD)
    raise ValueError(f"Unsupported temperature index: {index_code!r}.")


def load_and_standardize_temperature_csv(
    csv_path: str | Path,
    crosswalk_path: str | Path,
) -> tuple[pd.DataFrame, tuple[str, ...]]:
    """Read a raw daily temperature CSV, standardize district names via crosswalk, and validate dates/values."""
    path = Path(csv_path)
    cw_path = Path(crosswalk_path)
    if not path.exists():
        raise FileNotFoundError(f"Temperature CSV file not found: {path}")
    if not cw_path.exists():
        raise FileNotFoundError(f"District crosswalk file not found: {cw_path}")

    with path.open("r", encoding="utf-8", errors="strict", newline="") as handle:
        raw_headers = next(csv.reader(handle), None)
    if not raw_headers:
        raise ValueError(f"Temperature CSV file is empty: {path}")
    cleaned_headers = [col.strip() for col in raw_headers]
    if len(cleaned_headers) != len(set(cleaned_headers)):
        duplicates = sorted({col for col in cleaned_headers if cleaned_headers.count(col) > 1})
        raise ValueError(f"Temperature CSV {path.name} contains duplicate column headers: {duplicates}")

    raw_frame = pd.read_csv(path, dtype=str, keep_default_na=True)
    if raw_frame.empty:
        raise ValueError(f"Temperature CSV {path.name} contains no observation rows.")

    date_matches = [col for col in raw_frame.columns if col.strip().lower() == "date"]
    if len(date_matches) != 1:
        raise ValueError(f"Temperature CSV {path.name} must contain exactly one 'Date' column.")
    date_column = date_matches[0]

    crosswalk_rows = load_crosswalk(cw_path)
    approved_districts = tuple(
        row["standardized_name"]
        for row in crosswalk_rows
        if row.get("approval_status", "").strip().lower() == "approved"
    )
    casefold_lookup: Dict[str, str] = {}
    for row in crosswalk_rows:
        if row.get("approval_status", "").strip().lower() != "approved":
            continue
        std_name = row["standardized_name"]
        orig_name = row["excel_original_name"]
        casefold_lookup[std_name.strip().upper()] = std_name
        casefold_lookup[orig_name.strip().upper()] = std_name

    raw_district_cols = [col for col in raw_frame.columns if col != date_column]
    rename_map: Dict[str, str] = {}
    unmapped: list[str] = []
    for col in raw_district_cols:
        mapped = casefold_lookup.get(col.strip().upper())
        if mapped is None:
            unmapped.append(col)
        else:
            rename_map[col] = mapped
    if unmapped:
        raise ValueError(f"Temperature CSV {path.name} contains unapproved district columns: {unmapped}")

    standardized_targets = list(rename_map.values())
    if len(standardized_targets) != len(set(standardized_targets)):
        dup_targets = sorted({name for name in standardized_targets if standardized_targets.count(name) > 1})
        raise ValueError(
            f"Duplicate standardized district names in {path.name}: {dup_targets}"
        )
    if set(standardized_targets) != set(approved_districts):
        missing = sorted(set(approved_districts) - set(standardized_targets))
        raise ValueError(f"Temperature CSV {path.name} is missing districts: {missing}")

    frame = raw_frame.rename(columns=rename_map).copy()
    raw_dates = frame[date_column].astype(str).str.strip()
    if frame[date_column].isna().any() or (raw_dates == "").any():
        raise ValueError(f"Temperature CSV {path.name} contains blank Date entries.")

    parsed_dates = pd.to_datetime(raw_dates, format="%d-%b-%Y", errors="coerce")
    if parsed_dates.isna().any():
        bad_count = int(parsed_dates.isna().sum())
        raise ValueError(
            f"Temperature CSV {path.name} contains {bad_count} invalid Date values (expected %d-%b-%Y)."
        )
    if parsed_dates.duplicated().any():
        dup_dates = sorted(parsed_dates[parsed_dates.duplicated()].dt.strftime("%Y-%m-%d").unique().tolist())
        raise ValueError(f"Temperature CSV {path.name} contains duplicate dates: {dup_dates[:5]}")
    if not parsed_dates.is_monotonic_increasing:
        raise ValueError(f"Temperature CSV {path.name} dates are not strictly ordered chronologically.")

    expected_range = pd.date_range(parsed_dates.iloc[0], parsed_dates.iloc[-1], freq="D")
    if len(parsed_dates) != len(expected_range) or not np.array_equal(
        parsed_dates.to_numpy(dtype="datetime64[D]"),
        expected_range.to_numpy(dtype="datetime64[D]"),
    ):
        raise ValueError(f"Temperature CSV {path.name} dates are not continuous daily calendar records.")

    frame[date_column] = parsed_dates
    if date_column != "Date":
        frame = frame.rename(columns={date_column: "Date"})

    for district in approved_districts:
        raw_col = frame[district]
        numeric = pd.to_numeric(raw_col, errors="coerce")
        invalid_mask = raw_col.notna() & (raw_col.astype(str).str.strip() != "") & numeric.isna()
        if invalid_mask.any():
            bad_examples = raw_col[invalid_mask].astype(str).unique().tolist()[:5]
            raise ValueError(
                f"Temperature CSV {path.name} contains non-numeric values in {district!r}: {bad_examples}"
            )
        arr = numeric.to_numpy(dtype=float)
        if np.isinf(arr).any():
            raise ValueError(f"Temperature CSV {path.name} contains infinite values in {district!r}.")
        frame[district] = arr

    return frame[["Date", *approved_districts]], approved_districts
