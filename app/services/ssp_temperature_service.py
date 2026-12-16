"""Validated 365-day SSP temperature projection loading and annual indices."""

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
from app.services.temperature_indices import (
    TEMPERATURE_COUNT_INDICES,
    TEMPERATURE_INDEX_METADATA,
    TEMPERATURE_INDEX_NAMES,
    calculate_single_temperature_index,
)


PROJECTION_START = 2026
PROJECTION_END = 2100
EXPECTED_DISTRICT_COUNT = 41
PROJECTION_UNIT = "°C"
PROJECTION_CALENDAR = "365_day_no_leap"
CROSSWALK_RELATIVE = Path("data") / "reference" / "district_name_crosswalk.csv"
THRESHOLD_RELATIVE = Path("data") / "temperature" / "Temperature_Percentile_Thresholds_2001_2025.xlsx"
SCENARIO_WORKBOOKS = {
    "ssp245": {
        "tmax": Path("data") / "temperature" / "SSP245_Daily_Ensemble_Tmax_Lumped_2026_2100.xlsx",
        "tmin": Path("data") / "temperature" / "SSP245_Daily_Ensemble_Tmin_Lumped_2026_2100.xlsx",
    },
    "ssp585": {
        "tmax": Path("data") / "temperature" / "SSP585_Daily_Ensemble_Tmax_Lumped_2026_2100.xlsx",
        "tmin": Path("data") / "temperature" / "SSP585_Daily_Ensemble_Tmin_Lumped_2026_2100.xlsx",
    },
}


@dataclass
class SspTemperatureDataset:
    scenario: str
    tmax_path: Path
    tmin_path: Path
    years: tuple[int, ...]
    districts: tuple[str, ...]
    yearly_tmax: dict[int, dict[str, np.ndarray]]
    yearly_tmin: dict[int, dict[str, np.ndarray]]
    yearly_months: dict[int, np.ndarray]
    thresholds: dict[str, tuple[float, float]]
    unit: str = PROJECTION_UNIT
    calendar: str = PROJECTION_CALENDAR
    threshold_reference_period: str = "2001-2025"
    _annual_cache: dict[tuple[str, int], dict[str, float | int | None]] = field(default_factory=dict, repr=False)
    _cache_lock: threading.Lock = field(default_factory=threading.Lock, repr=False)


def _name_key(value: object) -> str:
    return " ".join(str(value).strip().casefold().split())


def _file_signature(path: Path) -> tuple[int, int]:
    if not path.exists():
        raise FileNotFoundError(f"Required SSP temperature source file not found: {path}")
    stat = path.stat()
    return int(stat.st_mtime_ns), int(stat.st_size)


def _approved_districts(crosswalk_path: Path) -> tuple[str, ...]:
    districts = tuple(
        row["standardized_name"]
        for row in load_crosswalk(crosswalk_path)
        if row.get("approval_status", "").strip().casefold() == "approved"
    )
    if len(districts) != EXPECTED_DISTRICT_COUNT or len(set(districts)) != EXPECTED_DISTRICT_COUNT:
        raise ValueError(f"Crosswalk must contain exactly {EXPECTED_DISTRICT_COUNT} unique approved districts.")
    return districts


def _read_workbook(path: Path, sheet_name: str) -> pd.DataFrame:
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
        raise ValueError(f"Workbook {path.name!r} contains no observations.")
    return pd.DataFrame(body, columns=headers)


def _expected_no_leap_dates(year: int) -> pd.DatetimeIndex:
    dates = pd.date_range(f"{year}-01-01", f"{year}-12-31", freq="D")
    return dates[~((dates.month == 2) & (dates.day == 29))]


def _prepare_projection_frame(frame: pd.DataFrame, path: Path, districts: tuple[str, ...]) -> pd.DataFrame:
    date_columns = [column for column in frame.columns if column.casefold() == "date"]
    if len(date_columns) != 1:
        raise ValueError(f"SSP temperature workbook {path.name} must contain exactly one Date column.")
    date_column = date_columns[0]
    raw_districts = [column for column in frame.columns if column != date_column]
    if len(raw_districts) != EXPECTED_DISTRICT_COUNT:
        raise ValueError(f"SSP temperature workbook {path.name} must contain exactly {EXPECTED_DISTRICT_COUNT} district columns.")
    approved = {_name_key(name): name for name in districts}
    rename: dict[str, str] = {}
    for raw_name in raw_districts:
        mapped = approved.get(_name_key(raw_name))
        if mapped is None:
            raise ValueError(f"SSP temperature workbook {path.name} contains unapproved district {raw_name!r}.")
        rename[raw_name] = mapped
    if len(set(rename.values())) != EXPECTED_DISTRICT_COUNT or set(rename.values()) != set(districts):
        raise ValueError(f"SSP temperature workbook {path.name} district mapping is not one-to-one.")

    prepared = frame.rename(columns=rename).copy()
    parsed = pd.to_datetime(prepared[date_column], format="%d-%b-%Y", errors="coerce")
    if parsed.isna().any() or parsed.duplicated().any() or not parsed.is_monotonic_increasing:
        raise ValueError(f"SSP temperature workbook {path.name} dates must be valid, unique, and chronological DD-Mon-YYYY values.")
    prepared["Date"] = parsed
    prepared = prepared.loc[:, ["Date", *districts]]
    for district in districts:
        numeric = pd.to_numeric(prepared[district], errors="coerce")
        if numeric.isna().any() or not np.isfinite(numeric.to_numpy(dtype=float)).all():
            raise ValueError(f"SSP temperature workbook {path.name} contains missing, non-numeric, or infinite values for {district!r}.")
        prepared[district] = numeric.to_numpy(dtype=float)
    years = tuple(sorted(int(year) for year in prepared["Date"].dt.year.unique()))
    if years != tuple(range(PROJECTION_START, PROJECTION_END + 1)):
        raise ValueError(f"SSP temperature workbook {path.name} coverage must be {PROJECTION_START}-{PROJECTION_END}.")
    for year in years:
        actual = pd.DatetimeIndex(prepared.loc[prepared["Date"].dt.year == year, "Date"])
        if not actual.equals(_expected_no_leap_dates(year)):
            raise ValueError(f"SSP temperature workbook {path.name} year {year} must follow the 365-day no-leap calendar.")
    return prepared


def _load_thresholds(path: Path, districts: tuple[str, ...]) -> dict[str, tuple[float, float]]:
    frame = _read_workbook(path, "Thresholds")
    required = {"District", "T90_Threshold", "T10_Threshold"}
    if not required.issubset(frame.columns):
        raise ValueError("Temperature threshold workbook must contain District, T90_Threshold, and T10_Threshold columns.")
    approved = {_name_key(name): name for name in districts}
    thresholds: dict[str, tuple[float, float]] = {}
    for row in frame.loc[:, ["District", "T90_Threshold", "T10_Threshold"]].itertuples(index=False):
        district = approved.get(_name_key(row.District))
        if district is None:
            raise ValueError(f"Temperature threshold workbook contains unknown district {row.District!r}.")
        if district in thresholds:
            raise ValueError(f"Temperature threshold workbook contains duplicate district {district!r}.")
        t90, t10 = float(row.T90_Threshold), float(row.T10_Threshold)
        if not math.isfinite(t90) or not math.isfinite(t10) or t90 < t10:
            raise ValueError(f"Temperature thresholds for {district!r} must be finite and satisfy T90 >= T10.")
        thresholds[district] = t90, t10
    if set(thresholds) != set(districts):
        raise ValueError(f"Temperature threshold workbook is missing districts: {sorted(set(districts) - set(thresholds))}")
    return thresholds


def load_ssp_temperature_from_paths(
    scenario: str, tmax_path: str | Path, tmin_path: str | Path, threshold_path: str | Path, crosswalk_path: str | Path
) -> SspTemperatureDataset:
    """Load one scenario and validate its complete no-leap Tmax/Tmin inputs."""
    scenario_key = scenario.strip().casefold()
    if scenario_key not in SCENARIO_WORKBOOKS:
        raise ValueError(f"Unsupported SSP temperature scenario: {scenario!r}.")
    tmax_file, tmin_file, threshold_file, crosswalk = map(Path, (tmax_path, tmin_path, threshold_path, crosswalk_path))
    for path in (tmax_file, tmin_file, threshold_file, crosswalk):
        _file_signature(path)
    districts = _approved_districts(crosswalk)
    thresholds = _load_thresholds(threshold_file, districts)
    tmax = _prepare_projection_frame(_read_workbook(tmax_file, "District_Lumped_Rain"), tmax_file, districts)
    tmin = _prepare_projection_frame(_read_workbook(tmin_file, "District_Lumped_Rain"), tmin_file, districts)
    if not np.array_equal(tmax["Date"].to_numpy(dtype="datetime64[D]"), tmin["Date"].to_numpy(dtype="datetime64[D]")):
        raise ValueError("SSP Tmax and Tmin date sequences do not match.")

    years = tuple(range(PROJECTION_START, PROJECTION_END + 1))
    yearly_tmax: dict[int, dict[str, np.ndarray]] = {}
    yearly_tmin: dict[int, dict[str, np.ndarray]] = {}
    yearly_months: dict[int, np.ndarray] = {}
    for year in years:
        mask = tmax["Date"].dt.year == year
        yearly_months[year] = tmax.loc[mask, "Date"].dt.month.to_numpy(dtype=np.int16)
        yearly_tmax[year] = {}
        yearly_tmin[year] = {}
        for district in districts:
            max_values = tmax.loc[mask, district].to_numpy(dtype=float)
            min_values = tmin.loc[mask, district].to_numpy(dtype=float)
            if not np.all(max_values > min_values):
                raise ValueError(f"SSP Tmax must be greater than Tmin for every {district!r} observation in {year}.")
            yearly_tmax[year][district] = max_values
            yearly_tmin[year][district] = min_values
    return SspTemperatureDataset(scenario_key, tmax_file, tmin_file, years, districts, yearly_tmax, yearly_tmin, yearly_months, thresholds)


@lru_cache(maxsize=2)
def _load_ssp_temperature_cached(project_root: str, scenario: str, tmax_sig: tuple[int, int], tmin_sig: tuple[int, int], threshold_sig: tuple[int, int], crosswalk_sig: tuple[int, int]) -> SspTemperatureDataset:
    root = Path(project_root)
    files = SCENARIO_WORKBOOKS[scenario]
    return load_ssp_temperature_from_paths(scenario, root / files["tmax"], root / files["tmin"], root / THRESHOLD_RELATIVE, root / CROSSWALK_RELATIVE)


def load_ssp_temperature_dataset(project_root: str, scenario: str) -> SspTemperatureDataset:
    scenario_key = scenario.strip().casefold()
    if scenario_key not in SCENARIO_WORKBOOKS:
        raise ValueError(f"Unsupported SSP temperature scenario: {scenario!r}.")
    root = Path(project_root)
    files = SCENARIO_WORKBOOKS[scenario_key]
    return _load_ssp_temperature_cached(str(root.resolve()), scenario_key, _file_signature(root / files["tmax"]), _file_signature(root / files["tmin"]), _file_signature(root / THRESHOLD_RELATIVE), _file_signature(root / CROSSWALK_RELATIVE))


load_ssp_temperature_dataset.cache_clear = _load_ssp_temperature_cached.cache_clear
load_ssp_temperature_dataset.cache_info = _load_ssp_temperature_cached.cache_info


def _annual_values(dataset: SspTemperatureDataset, index_code: str, year: int) -> dict[str, float | int | None]:
    if index_code not in TEMPERATURE_INDEX_NAMES:
        raise ValueError(f"Unsupported temperature index: {index_code!r}.")
    cache_key = index_code, year
    with dataset._cache_lock:
        cached = dataset._annual_cache.get(cache_key)
    if cached is not None:
        return cached
    values: dict[str, float | int | None] = {}
    for district in dataset.districts:
        t90, t10 = dataset.thresholds[district]
        result = calculate_single_temperature_index(dataset.yearly_tmax[year][district], dataset.yearly_tmin[year][district], dataset.yearly_months[year], index_code, t90, t10)
        values[district] = int(result) if isinstance(result, (int, np.integer)) else float(result)
    with dataset._cache_lock:
        dataset._annual_cache.setdefault(cache_key, values)
        return dataset._annual_cache[cache_key]


def generate_annual_ssp_temperature_results(dataset: SspTemperatureDataset) -> dict[str, dict[int, dict[str, float | int | None]]]:
    """Generate all ten annual, district-wise temperature index outputs for one SSP scenario."""
    return {index_code: {year: _annual_values(dataset, index_code, year) for year in dataset.years} for index_code in TEMPERATURE_INDEX_NAMES}


def calculate_ssp_temperature_indices(
    dataset: SspTemperatureDataset,
    index_code: str,
    start_year: int,
    end_year: int,
    district: str | None = None,
) -> dict[str, object]:
    """Return a dashboard-compatible SSP temperature aggregate and annual series."""
    if index_code not in TEMPERATURE_INDEX_NAMES:
        raise ValueError(f"Unsupported temperature index: {index_code!r}.")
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
    is_count = index_code in TEMPERATURE_COUNT_INDICES
    values: dict[str, float | int | None] = {}
    valid_counts: dict[str, int] = {}
    for name in dataset.districts:
        valid = [annual_by_year[year][name] for year in requested_years if annual_by_year[year][name] is not None]
        valid_counts[name] = len(valid)
        if not valid:
            values[name] = None
        elif start_year == end_year and is_count:
            values[name] = int(valid[0])
        else:
            values[name] = float(sum(float(value) for value in valid) / len(valid))
    time_series = None if district is None else [
        {"year": year, "value": annual_by_year[year][district]} for year in requested_years
    ]
    metadata = TEMPERATURE_INDEX_METADATA[index_code]
    return {
        "category": "temperature", "index": index_code, "label": metadata["label"],
        "display_label": metadata["display_label"], "unit": metadata["unit"],
        "is_count": bool(metadata["is_count"]), "unit_confirmed": True,
        "unit_note": "SSP ensemble temperature input is confirmed in °C.",
        "start_year": start_year, "end_year": end_year, "selected_years": end_year - start_year + 1,
        "total_dataset_years": len(dataset.years), "reference_period": dataset.threshold_reference_period,
        "aggregation": "average", "source": "ssp_daily_ensemble_temperature", "scenario": dataset.scenario,
        "calendar": dataset.calendar, "district": district, "districts": list(dataset.districts),
        "values": values, "valid_counts": valid_counts, "time_series": time_series,
    }
