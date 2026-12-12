"""Dynamic daily temperature loader, validator, and index calculation service."""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
import math
from pathlib import Path
import threading

import numpy as np
import pandas as pd

from app.services.temperature_indices import (
    TEMPERATURE_COUNT_INDICES,
    TEMPERATURE_INDEX_METADATA,
    TEMPERATURE_INDEX_NAMES,
    TEMPERATURE_UNIT_CONFIRMATION_NOTE,
    calculate_single_temperature_index,
    load_and_standardize_temperature_csv,
)


RAW_TMIN_RELATIVE = Path("data") / "temperature" / "Minimum_Temp_districtwise_1951_2025_Raw.csv"
RAW_TMAX_RELATIVE = Path("data") / "temperature" / "Maximum_Temp_districtwise_1951_2025_Raw.csv"
CROSSWALK_RELATIVE = Path("data") / "reference" / "district_name_crosswalk.csv"
REFERENCE_START = 1951
REFERENCE_END = 1975
EXPECTED_DISTRICT_COUNT = 41


@dataclass
class DailyTemperatureDataset:
    tmin_path: Path
    tmax_path: Path
    years: tuple[int, ...]
    districts: tuple[str, ...]
    yearly_tmax: dict[int, dict[str, np.ndarray]]
    yearly_tmin: dict[int, dict[str, np.ndarray]]
    yearly_months: dict[int, np.ndarray]
    thresholds: dict[str, tuple[float, float]]
    reference_start: int
    reference_end: int
    missing_tmin_count: int
    missing_tmax_count: int
    _annual_cache: dict[tuple[str, int], dict[str, float | int | None]] = field(
        default_factory=dict, repr=False
    )
    _cache_lock: threading.Lock = field(default_factory=threading.Lock, repr=False)


def _file_signature(path: Path) -> tuple[int, int]:
    if not path.exists():
        raise FileNotFoundError(f"Required temperature source file not found: {path}")
    stat = path.stat()
    return (int(stat.st_mtime_ns), int(stat.st_size))


def load_daily_temperature_from_paths(
    tmin_path: str | Path,
    tmax_path: str | Path,
    crosswalk_path: str | Path,
    reference_start: int = REFERENCE_START,
    reference_end: int = REFERENCE_END,
) -> DailyTemperatureDataset:
    """Load, align, validate, and prepare daily Tmin and Tmax CSV datasets for dynamic calculations."""
    if reference_start > reference_end:
        raise ValueError("reference_start must be <= reference_end")

    tmin_csv = Path(tmin_path)
    tmax_csv = Path(tmax_path)
    cw_csv = Path(crosswalk_path)

    tmin_df, districts = load_and_standardize_temperature_csv(tmin_csv, cw_csv)
    tmax_df, tmax_districts = load_and_standardize_temperature_csv(tmax_csv, cw_csv)

    if len(districts) != EXPECTED_DISTRICT_COUNT or districts != tmax_districts:
        raise ValueError("Tmin and Tmax CSV district lists do not match the 41 approved districts.")

    if not np.array_equal(
        tmin_df["Date"].to_numpy(dtype="datetime64[D]"),
        tmax_df["Date"].to_numpy(dtype="datetime64[D]"),
    ):
        raise ValueError("Minimum and maximum temperature CSV date sequences do not match.")

    dates = tmin_df["Date"]
    years_series = dates.dt.year
    months_series = dates.dt.month
    years = tuple(sorted(int(year) for year in years_series.unique().tolist()))

    yearly_tmax: dict[int, dict[str, np.ndarray]] = {}
    yearly_tmin: dict[int, dict[str, np.ndarray]] = {}
    yearly_months: dict[int, np.ndarray] = {}

    for year in years:
        mask = years_series == year
        expected_days = 366 if pd.Timestamp(year=year, month=12, day=31).is_leap_year else 365
        if int(mask.sum()) != expected_days:
            raise ValueError(
                f"Year {year} has {int(mask.sum())} daily rows; expected {expected_days}. "
                "Complete calendar-year observations are required."
            )
        yearly_months[year] = months_series.loc[mask].to_numpy(dtype=np.int16)
        tmin_slice = tmin_df.loc[mask]
        tmax_slice = tmax_df.loc[mask]
        yearly_tmin[year] = {
            district: tmin_slice[district].to_numpy(dtype=float)
            for district in districts
        }
        yearly_tmax[year] = {
            district: tmax_slice[district].to_numpy(dtype=float)
            for district in districts
        }

    missing_ref_years = [
        year for year in range(reference_start, reference_end + 1) if year not in yearly_tmax
    ]
    if missing_ref_years:
        raise ValueError(
            f"Temperature dataset does not contain complete {reference_start}-{reference_end} "
            f"reference-period observations (missing years: {missing_ref_years[:5]})."
        )

    thresholds: dict[str, tuple[float, float]] = {}
    for district in districts:
        ref_tmax = np.concatenate(
            [yearly_tmax[year][district] for year in range(reference_start, reference_end + 1)]
        )
        ref_tmin = np.concatenate(
            [yearly_tmin[year][district] for year in range(reference_start, reference_end + 1)]
        )
        finite_tmax = ref_tmax[np.isfinite(ref_tmax)]
        finite_tmin = ref_tmin[np.isfinite(ref_tmin)]
        if finite_tmax.size == 0 or finite_tmin.size == 0:
            raise ValueError(
                f"Insufficient valid reference-period observations for district {district!r}."
            )
        t90 = float(np.percentile(finite_tmax, 90, method="hazen"))
        t10 = float(np.percentile(finite_tmin, 10, method="hazen"))
        thresholds[district] = (t90, t10)

    missing_tmin_count = int(tmin_df[list(districts)].isna().sum().sum())
    missing_tmax_count = int(tmax_df[list(districts)].isna().sum().sum())

    return DailyTemperatureDataset(
        tmin_path=tmin_csv,
        tmax_path=tmax_csv,
        years=years,
        districts=districts,
        yearly_tmax=yearly_tmax,
        yearly_tmin=yearly_tmin,
        yearly_months=yearly_months,
        thresholds=thresholds,
        reference_start=reference_start,
        reference_end=reference_end,
        missing_tmin_count=missing_tmin_count,
        missing_tmax_count=missing_tmax_count,
    )


@lru_cache(maxsize=4)
def _load_daily_temperature_cached(
    tmin_path_str: str,
    tmax_path_str: str,
    crosswalk_path_str: str,
    tmin_sig: tuple[int, int],
    tmax_sig: tuple[int, int],
    crosswalk_sig: tuple[int, int],
    reference_start: int,
    reference_end: int,
) -> DailyTemperatureDataset:
    return load_daily_temperature_from_paths(
        tmin_path_str,
        tmax_path_str,
        crosswalk_path_str,
        reference_start=reference_start,
        reference_end=reference_end,
    )


def load_daily_temperature_dataset(
    project_root: str,
    reference_start: int = REFERENCE_START,
    reference_end: int = REFERENCE_END,
) -> DailyTemperatureDataset:
    """Load and cache the daily Tmin and Tmax CSV datasets, refreshing if files change."""
    root = Path(project_root)
    tmin_path = root / RAW_TMIN_RELATIVE
    tmax_path = root / RAW_TMAX_RELATIVE
    cw_path = root / CROSSWALK_RELATIVE
    return _load_daily_temperature_cached(
        str(tmin_path.resolve()),
        str(tmax_path.resolve()),
        str(cw_path.resolve()),
        _file_signature(tmin_path),
        _file_signature(tmax_path),
        _file_signature(cw_path),
        reference_start,
        reference_end,
    )


load_daily_temperature_dataset.cache_clear = _load_daily_temperature_cached.cache_clear
load_daily_temperature_dataset.cache_info = _load_daily_temperature_cached.cache_info


def _get_annual_temperature_values(
    dataset: DailyTemperatureDataset,
    index_code: str,
    year: int,
) -> dict[str, float | int | None]:
    cache_key = (index_code, year)
    with dataset._cache_lock:
        cached = dataset._annual_cache.get(cache_key)
    if cached is not None:
        return cached

    computed: dict[str, float | int | None] = {}
    months = dataset.yearly_months[year]
    tmax_year = dataset.yearly_tmax[year]
    tmin_year = dataset.yearly_tmin[year]

    for district in dataset.districts:
        t90, t10 = dataset.thresholds[district]
        raw_val = calculate_single_temperature_index(
            tmax_year[district],
            tmin_year[district],
            months,
            index_code,
            t90=t90,
            t10=t10,
        )
        if isinstance(raw_val, (int, np.integer)):
            computed[district] = int(raw_val)
        else:
            numeric = float(raw_val)
            computed[district] = numeric if math.isfinite(numeric) else None

    with dataset._cache_lock:
        dataset._annual_cache.setdefault(cache_key, computed)
        return dataset._annual_cache[cache_key]


def calculate_dynamic_temperature_indices(
    dataset: DailyTemperatureDataset,
    index_code: str,
    start_year: int,
    end_year: int,
    district: str | None = None,
) -> dict[str, object]:
    """Dynamically calculate the requested temperature index across [start_year, end_year]."""
    if not isinstance(index_code, str) or index_code not in TEMPERATURE_INDEX_NAMES:
        raise ValueError(f"Unsupported temperature index: {index_code!r}.")

    if (
        isinstance(start_year, bool)
        or isinstance(end_year, bool)
        or not isinstance(start_year, int)
        or not isinstance(end_year, int)
    ):
        raise ValueError("start_year and end_year must be integers.")

    min_year, max_year = dataset.years[0], dataset.years[-1]
    if start_year < min_year or start_year > max_year or end_year < min_year or end_year > max_year:
        raise ValueError(f"Years must fall within {min_year}-{max_year}.")
    if start_year > end_year:
        raise ValueError("start_year must be less than or equal to end_year.")

    if district is not None and district not in dataset.districts:
        raise ValueError(f"Unknown district: {district!r}.")

    requested_years = range(start_year, end_year + 1)
    annual_by_year = {
        year: _get_annual_temperature_values(dataset, index_code, year)
        for year in requested_years
    }

    is_count = index_code in TEMPERATURE_COUNT_INDICES
    values: dict[str, float | int | None] = {}
    valid_counts: dict[str, int] = {}

    for dist in dataset.districts:
        valid_values = [
            annual_by_year[year][dist]
            for year in requested_years
            if annual_by_year[year][dist] is not None
        ]
        count = len(valid_values)
        valid_counts[dist] = count
        if count == 0:
            values[dist] = None
        elif start_year == end_year and is_count:
            values[dist] = int(valid_values[0])
        else:
            mean_value = float(sum(float(v) for v in valid_values) / count)
            values[dist] = mean_value if math.isfinite(mean_value) else None

    time_series = None
    if district is not None:
        time_series = [
            {
                "year": int(year),
                "value": (
                    None
                    if annual_by_year[year][district] is None
                    else (
                        int(annual_by_year[year][district])
                        if is_count
                        else float(annual_by_year[year][district])
                    )
                ),
            }
            for year in requested_years
        ]

    meta = TEMPERATURE_INDEX_METADATA[index_code]
    return {
        "category": "temperature",
        "index": index_code,
        "label": meta["label"],
        "display_label": meta["display_label"],
        "unit": meta["unit"],
        "is_count": bool(meta["is_count"]),
        "unit_confirmed": False,
        "unit_note": TEMPERATURE_UNIT_CONFIRMATION_NOTE,
        "start_year": start_year,
        "end_year": end_year,
        "selected_years": end_year - start_year + 1,
        "total_dataset_years": len(dataset.years),
        "reference_period": f"{dataset.reference_start}-{dataset.reference_end}",
        "aggregation": "average",
        "source": "daily_temperature_csv",
        "district": district,
        "districts": list(dataset.districts),
        "values": values,
        "valid_counts": valid_counts,
        "time_series": time_series,
    }
