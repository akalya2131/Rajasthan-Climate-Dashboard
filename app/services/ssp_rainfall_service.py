"""Load and calculate annual rainfall indices for no-leap SSP projections."""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
import math
from pathlib import Path
import threading

import numpy as np
import openpyxl
import pandas as pd

from app.services.geo_loader import load_crosswalk
from app.services.rainfall_indices import (
    HEAVY_THRESHOLD,
    INDEX_NAMES,
    MODERATE_THRESHOLD,
    WET_DAY_THRESHOLD,
    _max_consecutive,
)
from app.services.rainfall_indices_loader import INDEX_METADATA


PROJECTION_START = 2026
PROJECTION_END = 2100
EXPECTED_DISTRICT_COUNT = 41
PROJECTION_UNIT = "mm/day"
PROJECTION_CALENDAR = "365_day_no_leap"
CROSSWALK_RELATIVE = Path("data") / "reference" / "district_name_crosswalk.csv"
THRESHOLD_RELATIVE = Path("data") / "projections" / "rainfall" / "Rainfall_Threshold_R99_R95_2001-2025_districtwise.xlsx"
SCENARIO_WORKBOOKS = {
    "ssp245": Path("data") / "projections" / "rainfall" / "SSP245_Daily_Ensemble_Rainfall_Lumped_2026_2100.xlsx",
    "ssp585": Path("data") / "projections" / "rainfall" / "SSP585_Daily_Ensemble_Rainfall_Lumped_2026_2100.xlsx",
}


@dataclass
class SspRainfallDataset:
    scenario: str
    workbook_path: Path
    years: tuple[int, ...]
    districts: tuple[str, ...]
    yearly_arrays: dict[int, dict[str, np.ndarray]]
    thresholds: dict[str, tuple[float, float]]
    unit: str = PROJECTION_UNIT
    calendar: str = PROJECTION_CALENDAR
    threshold_reference_period: str = "2001-2025"
    _annual_cache: dict[tuple[str, int], dict[str, float | int | None]] = field(default_factory=dict, repr=False)
    _cache_lock: threading.Lock = field(default_factory=threading.Lock, repr=False)


def _normalise_district_name(value: object) -> str:
    return " ".join(str(value).strip().casefold().split())


def _file_signature(path: Path) -> tuple[int, int]:
    if not path.exists():
        raise FileNotFoundError(f"Required SSP source file not found: {path}")
    stat = path.stat()
    return int(stat.st_mtime_ns), int(stat.st_size)


def _approved_districts(crosswalk_path: Path) -> tuple[str, ...]:
    rows = load_crosswalk(crosswalk_path)
    districts = tuple(
        row["standardized_name"]
        for row in rows
        if row.get("approval_status", "").strip().casefold() == "approved"
    )
    if len(districts) != EXPECTED_DISTRICT_COUNT or len(set(districts)) != EXPECTED_DISTRICT_COUNT:
        raise ValueError(f"Crosswalk must contain exactly {EXPECTED_DISTRICT_COUNT} unique approved districts.")
    return districts


def _read_worksheet(path: Path, sheet_name: str) -> pd.DataFrame:
    workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        if sheet_name not in workbook.sheetnames:
            raise ValueError(f"Workbook {path.name!r} is missing required sheet {sheet_name!r}.")
        rows = workbook[sheet_name].iter_rows(values_only=True)
        header = next(rows, None)
        if not header:
            raise ValueError(f"Workbook {path.name!r} has an empty header row.")
        headers = ["" if value is None else str(value).strip() for value in header]
        if len(headers) != len(set(headers)):
            raise ValueError(f"Workbook {path.name!r} contains duplicate column headers.")
        body = [row[:len(headers)] for row in rows if any(value is not None for value in row[:len(headers)])]
    finally:
        workbook.close()
    if not body:
        raise ValueError(f"Workbook {path.name!r} contains no rainfall observations.")
    return pd.DataFrame(body, columns=headers)


def _load_thresholds(path: Path, districts: tuple[str, ...]) -> dict[str, tuple[float, float]]:
    frame = _read_worksheet(path, "Threshold")
    required = {"District", "R95p_Threshold", "R99p_Threshold"}
    if not required.issubset(frame.columns):
        raise ValueError("Threshold workbook must contain District, R95p_Threshold, and R99p_Threshold columns.")

    approved_by_key = {_normalise_district_name(name): name for name in districts}
    thresholds: dict[str, tuple[float, float]] = {}
    for row in frame.loc[:, ["District", "R95p_Threshold", "R99p_Threshold"]].itertuples(index=False):
        key = _normalise_district_name(row.District)
        if key not in approved_by_key:
            raise ValueError(f"Threshold workbook contains unknown district {row.District!r}.")
        district = approved_by_key[key]
        if district in thresholds:
            raise ValueError(f"Threshold workbook contains duplicate district {district!r}.")
        p95, p99 = float(row.R95p_Threshold), float(row.R99p_Threshold)
        if not math.isfinite(p95) or not math.isfinite(p99) or p95 < 0 or p99 < p95:
            raise ValueError(f"Threshold values for {district!r} must be finite, non-negative, and ordered p95 <= p99.")
        thresholds[district] = p95, p99
    if set(thresholds) != set(districts):
        missing = sorted(set(districts) - set(thresholds))
        raise ValueError(f"Threshold workbook must contain all approved districts; missing: {missing}")
    return thresholds


def _expected_no_leap_dates(year: int) -> pd.DatetimeIndex:
    dates = pd.date_range(f"{year}-01-01", f"{year}-12-31", freq="D")
    return dates[~((dates.month == 2) & (dates.day == 29))]


def load_ssp_rainfall_from_paths(
    scenario: str,
    workbook_path: str | Path,
    threshold_path: str | Path,
    crosswalk_path: str | Path,
) -> SspRainfallDataset:
    """Load one SSP workbook using the confirmed mm/day, 365-day calendar contract."""
    scenario_key = scenario.strip().casefold()
    if scenario_key not in SCENARIO_WORKBOOKS:
        raise ValueError(f"Unsupported SSP rainfall scenario: {scenario!r}.")
    workbook, threshold_file, crosswalk = Path(workbook_path), Path(threshold_path), Path(crosswalk_path)
    for path in (workbook, threshold_file, crosswalk):
        _file_signature(path)

    districts = _approved_districts(crosswalk)
    thresholds = _load_thresholds(threshold_file, districts)
    frame = _read_worksheet(workbook, "District_Lumped_Rain")
    date_columns = [column for column in frame.columns if column.casefold() == "date"]
    if len(date_columns) != 1:
        raise ValueError("SSP rainfall workbook must contain exactly one Date column.")
    date_column = date_columns[0]
    raw_districts = [column for column in frame.columns if column != date_column]
    if len(raw_districts) != EXPECTED_DISTRICT_COUNT:
        raise ValueError(f"SSP rainfall workbook must contain exactly {EXPECTED_DISTRICT_COUNT} district columns.")

    approved_by_key = {_normalise_district_name(name): name for name in districts}
    mapped = []
    for raw_name in raw_districts:
        key = _normalise_district_name(raw_name)
        if key not in approved_by_key:
            raise ValueError(f"Unapproved SSP district column: {raw_name!r}.")
        mapped.append(approved_by_key[key])
    if len(set(mapped)) != EXPECTED_DISTRICT_COUNT or set(mapped) != set(districts):
        raise ValueError("SSP rainfall workbook district columns do not map one-to-one to all approved districts.")
    frame = frame.rename(columns=dict(zip(raw_districts, mapped)))

    dates = pd.to_datetime(frame[date_column], format="%d-%b-%Y", errors="coerce")
    if dates.isna().any() or dates.duplicated().any():
        raise ValueError("SSP rainfall dates must be valid and unique DD-Mon-YYYY values.")
    frame[date_column] = dates
    years = tuple(sorted(int(year) for year in dates.dt.year.unique()))
    if years != tuple(range(PROJECTION_START, PROJECTION_END + 1)):
        raise ValueError(f"SSP rainfall coverage must be {PROJECTION_START}-{PROJECTION_END}.")

    yearly_arrays: dict[int, dict[str, np.ndarray]] = {}
    for year in years:
        yearly = frame.loc[frame[date_column].dt.year == year].sort_values(date_column)
        expected_dates = _expected_no_leap_dates(year)
        if not pd.DatetimeIndex(yearly[date_column]).equals(expected_dates):
            raise ValueError(f"SSP year {year} does not follow the required 365-day no-leap calendar.")
        district_arrays: dict[str, np.ndarray] = {}
        for district in districts:
            values = pd.to_numeric(yearly[district], errors="coerce").to_numpy(dtype=float)
            if not np.isfinite(values).all() or (values < 0).any():
                raise ValueError(f"SSP rainfall for {district!r} must contain finite, non-negative {PROJECTION_UNIT} values.")
            district_arrays[district] = values
        yearly_arrays[year] = district_arrays

    return SspRainfallDataset(scenario_key, workbook, years, districts, yearly_arrays, thresholds)


@lru_cache(maxsize=2)
def _load_ssp_rainfall_cached(
    project_root: str, scenario: str, workbook_sig: tuple[int, int], threshold_sig: tuple[int, int], crosswalk_sig: tuple[int, int]
) -> SspRainfallDataset:
    root = Path(project_root)
    return load_ssp_rainfall_from_paths(
        scenario,
        root / SCENARIO_WORKBOOKS[scenario],
        root / THRESHOLD_RELATIVE,
        root / CROSSWALK_RELATIVE,
    )


def load_ssp_rainfall_dataset(project_root: str, scenario: str) -> SspRainfallDataset:
    scenario_key = scenario.strip().casefold()
    if scenario_key not in SCENARIO_WORKBOOKS:
        raise ValueError(f"Unsupported SSP rainfall scenario: {scenario!r}.")
    root = Path(project_root)
    return _load_ssp_rainfall_cached(
        str(root.resolve()), scenario_key,
        _file_signature(root / SCENARIO_WORKBOOKS[scenario_key]),
        _file_signature(root / THRESHOLD_RELATIVE),
        _file_signature(root / CROSSWALK_RELATIVE),
    )


load_ssp_rainfall_dataset.cache_clear = _load_ssp_rainfall_cached.cache_clear
load_ssp_rainfall_dataset.cache_info = _load_ssp_rainfall_cached.cache_info


def calculate_ssp_single_index(values: np.ndarray, index_code: str, p95: float, p99: float) -> float | int:
    """Calculate one annual index using the supplied MATLAB reference definitions."""
    if index_code not in INDEX_NAMES:
        raise ValueError(f"Unsupported rainfall index: {index_code!r}.")
    wet = values >= WET_DAY_THRESHOLD
    if index_code == "PRCP": return float(values[wet].sum())
    if index_code == "Rx1day": return float(values.max())
    if index_code == "Rx3day": return float(_matlab_moving_sum(values, 3).max())
    if index_code == "Rx5day": return float(_matlab_moving_sum(values, 5).max())
    if index_code == "RD": return int(wet.sum())
    if index_code == "SDII": return float(values[wet].sum() / wet.sum()) if wet.any() else float("nan")
    if index_code == "Rheavy": return int((values >= HEAVY_THRESHOLD).sum())
    if index_code == "Rmod": return int(((values >= MODERATE_THRESHOLD) & (values <= HEAVY_THRESHOLD)).sum())
    if index_code == "Rlight": return int(((values >= WET_DAY_THRESHOLD) & (values <= MODERATE_THRESHOLD)).sum())
    if index_code == "R95p": return float(values[values >= p95].sum())
    if index_code == "R99p": return float(values[values >= p99].sum())
    if index_code == "CWD": return _max_consecutive(wet)
    return _max_consecutive(values < WET_DAY_THRESHOLD)  # CDD


def _matlab_moving_sum(values: np.ndarray, width: int) -> np.ndarray:
    """Equivalent to MATLAB ``movsum(values, width)`` with endpoint truncation."""
    return np.convolve(values, np.ones(width, dtype=float), mode="same")


def _annual_values(dataset: SspRainfallDataset, index_code: str, year: int) -> dict[str, float | int | None]:
    cache_key = index_code, year
    with dataset._cache_lock:
        cached = dataset._annual_cache.get(cache_key)
    if cached is not None:
        return cached
    calculated: dict[str, float | int | None] = {}
    for district in dataset.districts:
        p95, p99 = dataset.thresholds[district]
        value = calculate_ssp_single_index(dataset.yearly_arrays[year][district], index_code, p95, p99)
        calculated[district] = None if not math.isfinite(float(value)) else (int(value) if isinstance(value, (int, np.integer)) else float(value))
    with dataset._cache_lock:
        dataset._annual_cache.setdefault(cache_key, calculated)
        return dataset._annual_cache[cache_key]


def generate_annual_ssp_results(dataset: SspRainfallDataset) -> dict[str, dict[int, dict[str, float | int | None]]]:
    """Generate all 13 annual district-wise index tables for one scenario."""
    return {index_code: {year: _annual_values(dataset, index_code, year) for year in dataset.years} for index_code in INDEX_NAMES}


def calculate_ssp_rainfall_indices(
    dataset: SspRainfallDataset,
    index_code: str,
    start_year: int,
    end_year: int,
    district: str | None = None,
) -> dict[str, object]:
    """Return dashboard-compatible aggregate values and optional annual district series."""
    if index_code not in INDEX_NAMES:
        raise ValueError(f"Unsupported rainfall index: {index_code!r}.")
    if isinstance(start_year, bool) or isinstance(end_year, bool) or not isinstance(start_year, int) or not isinstance(end_year, int):
        raise ValueError("start_year and end_year must be integers.")
    if start_year < dataset.years[0] or end_year > dataset.years[-1]:
        raise ValueError(f"Years must fall within {dataset.years[0]}-{dataset.years[-1]}.")
    if start_year > end_year:
        raise ValueError("start_year must be less than or equal to end_year.")
    if district is not None and district not in dataset.districts:
        raise ValueError(f"Unknown district: {district!r}.")

    requested_years = range(start_year, end_year + 1)
    annual_by_year = {year: _annual_values(dataset, index_code, year) for year in requested_years}
    values: dict[str, float | None] = {}
    valid_counts: dict[str, int] = {}
    for name in dataset.districts:
        valid = [float(annual_by_year[year][name]) for year in requested_years if annual_by_year[year][name] is not None]
        valid_counts[name] = len(valid)
        values[name] = float(sum(valid) / len(valid)) if valid else None

    time_series = None if district is None else [
        {"year": year, "value": annual_by_year[year][district]}
        for year in requested_years
    ]
    metadata = INDEX_METADATA[index_code]
    return {
        "category": "precipitation",
        "index": index_code,
        "label": metadata["label"],
        "display_label": metadata["display_label"],
        "unit": metadata["unit"],
        "is_count": index_code in {"RD", "Rheavy", "Rmod", "Rlight", "CWD", "CDD"},
        "unit_confirmed": True,
        "unit_note": "SSP ensemble rainfall input is confirmed as mm/day.",
        "start_year": start_year,
        "end_year": end_year,
        "selected_years": end_year - start_year + 1,
        "total_dataset_years": len(dataset.years),
        "reference_period": dataset.threshold_reference_period,
        "aggregation": "arithmetic_mean",
        "source": "ssp_daily_ensemble_rainfall",
        "scenario": dataset.scenario,
        "calendar": dataset.calendar,
        "district": district,
        "districts": list(dataset.districts),
        "values": values,
        "valid_counts": valid_counts,
        "time_series": time_series,
    }
