"""Dynamic daily rainfall loader, validator, and index calculation service."""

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
    INDEX_NAMES,
    _standardize_district_columns,
    _validate_input,
    calculate_single_index,
)
from app.services.rainfall_indices_loader import (
    INDEX_METADATA,
    UNIT_CONFIRMATION_NOTE,
)


RAW_WORKBOOK_RELATIVE = Path("data") / "raw" / "Complete_RJ_Districtwise_rainfall_1951-2025 (1).xlsx"
CROSSWALK_RELATIVE = Path("data") / "reference" / "district_name_crosswalk.csv"
REFERENCE_START = 1951
REFERENCE_END = 1975
EXPECTED_DISTRICT_COUNT = 41
PRECIPITATION_COUNT_INDICES = frozenset({"RD", "Rheavy", "Rmod", "Rlight", "CWD", "CDD"})


@dataclass
class DailyRainfallDataset:
    workbook_path: Path
    years: tuple[int, ...]
    districts: tuple[str, ...]
    yearly_arrays: dict[int, dict[str, np.ndarray]]
    thresholds: dict[str, tuple[float, float]]
    reference_start: int
    reference_end: int
    _annual_cache: dict[tuple[str, int], dict[str, float | int | None]] = field(
        default_factory=dict, repr=False
    )
    _cache_lock: threading.Lock = field(default_factory=threading.Lock, repr=False)


def _file_signature(path: Path) -> tuple[int, int]:
    if not path.exists():
        raise FileNotFoundError(f"Required source file not found: {path}")
    stat = path.stat()
    return (int(stat.st_mtime_ns), int(stat.st_size))


def _read_daily_excel_frame(workbook_path: Path) -> pd.DataFrame:
    workbook = openpyxl.load_workbook(workbook_path, read_only=True, data_only=True)
    try:
        worksheet = workbook.worksheets[0]
        row_iter = worksheet.iter_rows(values_only=True)
        raw_header = next(row_iter, None)
        if raw_header is None:
            raise ValueError("Daily rainfall workbook contains no worksheet rows.")

        header_list = list(raw_header)
        while header_list and header_list[-1] is None:
            header_list.pop()
        if not header_list:
            raise ValueError("Daily rainfall workbook contains an empty header row.")

        headers = [str(cell) if cell is not None else "" for cell in header_list]
        if len(headers) != len(set(headers)):
            duplicates = sorted({name for name in headers if headers.count(name) > 1})
            raise ValueError(f"Daily rainfall workbook contains duplicate column headers: {duplicates}")

        width = len(headers)
        rows = []
        for raw_row in row_iter:
            padded = tuple(raw_row[:width]) + (None,) * max(0, width - len(raw_row))
            if any(cell is not None for cell in padded):
                rows.append(padded)
        if not rows:
            raise ValueError("Daily rainfall workbook contains no observation rows.")
        return pd.DataFrame(rows, columns=headers)
    finally:
        workbook.close()


def load_daily_rainfall_from_paths(
    workbook_path: str | Path,
    crosswalk_path: str | Path,
    reference_start: int = REFERENCE_START,
    reference_end: int = REFERENCE_END,
) -> DailyRainfallDataset:
    """Load, standardize, and validate the daily rainfall workbook for dynamic index computation."""
    wb_path = Path(workbook_path)
    cw_path = Path(crosswalk_path)
    if not wb_path.exists():
        raise FileNotFoundError(f"Daily rainfall workbook not found: {wb_path}")
    if not cw_path.exists():
        raise FileNotFoundError(f"District crosswalk file not found: {cw_path}")
    if reference_start > reference_end:
        raise ValueError("reference_start must be <= reference_end")

    crosswalk_rows = load_crosswalk(cw_path)
    approved_districts = tuple(
        row["standardized_name"]
        for row in crosswalk_rows
        if row.get("approval_status", "").strip().lower() == "approved"
    )
    if len(approved_districts) != EXPECTED_DISTRICT_COUNT or len(set(approved_districts)) != EXPECTED_DISTRICT_COUNT:
        raise ValueError(f"Crosswalk must contain exactly {EXPECTED_DISTRICT_COUNT} unique approved districts.")

    raw_frame = _read_daily_excel_frame(wb_path)
    date_matches = [col for col in raw_frame.columns if col.strip().lower() == "date"]
    if len(date_matches) != 1:
        raise ValueError("Daily rainfall workbook must contain exactly one 'Date' column.")
    date_column = date_matches[0]

    standardized_frame = _standardize_district_columns(raw_frame, date_column, cw_path)
    data, districts = _validate_input(standardized_frame, date_column)
    if len(districts) != EXPECTED_DISTRICT_COUNT or set(districts) != set(approved_districts):
        raise ValueError(
            f"Daily rainfall workbook must contain all {EXPECTED_DISTRICT_COUNT} approved districts."
        )

    data["Year"] = data[date_column].dt.year
    years = tuple(sorted(int(year) for year in data["Year"].unique().tolist()))

    yearly_arrays: dict[int, dict[str, np.ndarray]] = {}
    for year in years:
        yearly = data[data["Year"] == year]
        expected_days = 366 if pd.Timestamp(year=year, month=12, day=31).is_leap_year else 365
        if len(yearly) != expected_days:
            raise ValueError(
                f"Year {year} has {len(yearly)} daily rows; expected {expected_days}. "
                "Complete calendar-year observations are required."
            )
        yearly_arrays[year] = {
            district: yearly[district].to_numpy(dtype=float)
            for district in approved_districts
        }

    missing_ref_years = [
        year for year in range(reference_start, reference_end + 1) if year not in yearly_arrays
    ]
    if missing_ref_years:
        raise ValueError(
            f"Source dataset does not contain complete {reference_start}-{reference_end} "
            f"reference-period observations (missing years: {missing_ref_years[:5]})."
        )

    thresholds: dict[str, tuple[float, float]] = {}
    for district in approved_districts:
        ref_values = np.concatenate(
            [yearly_arrays[year][district] for year in range(reference_start, reference_end + 1)]
        )
        if len(ref_values) == 0 or not np.isfinite(ref_values).all():
            raise ValueError(
                f"Insufficient valid reference-period observations for district {district!r}."
            )
        p95 = float(np.percentile(ref_values, 95, method="hazen"))
        p99 = float(np.percentile(ref_values, 99, method="hazen"))
        thresholds[district] = (p95, p99)

    return DailyRainfallDataset(
        workbook_path=wb_path,
        years=years,
        districts=approved_districts,
        yearly_arrays=yearly_arrays,
        thresholds=thresholds,
        reference_start=reference_start,
        reference_end=reference_end,
    )


@lru_cache(maxsize=4)
def _load_daily_rainfall_cached(
    workbook_path_str: str,
    crosswalk_path_str: str,
    workbook_sig: tuple[int, int],
    crosswalk_sig: tuple[int, int],
    reference_start: int,
    reference_end: int,
) -> DailyRainfallDataset:
    return load_daily_rainfall_from_paths(
        workbook_path_str,
        crosswalk_path_str,
        reference_start=reference_start,
        reference_end=reference_end,
    )


def load_daily_rainfall_dataset(
    project_root: str,
    reference_start: int = REFERENCE_START,
    reference_end: int = REFERENCE_END,
) -> DailyRainfallDataset:
    """Load and cache the daily rainfall dataset, refreshing automatically if source files change."""
    root = Path(project_root)
    wb_path = root / RAW_WORKBOOK_RELATIVE
    cw_path = root / CROSSWALK_RELATIVE
    return _load_daily_rainfall_cached(
        str(wb_path.resolve()),
        str(cw_path.resolve()),
        _file_signature(wb_path),
        _file_signature(cw_path),
        reference_start,
        reference_end,
    )


load_daily_rainfall_dataset.cache_clear = _load_daily_rainfall_cached.cache_clear
load_daily_rainfall_dataset.cache_info = _load_daily_rainfall_cached.cache_info


def _get_annual_index_values(
    dataset: DailyRainfallDataset,
    index_code: str,
    year: int,
) -> dict[str, float | int | None]:
    cache_key = (index_code, year)
    with dataset._cache_lock:
        cached = dataset._annual_cache.get(cache_key)
    if cached is not None:
        return cached

    computed: dict[str, float | int | None] = {}
    year_data = dataset.yearly_arrays[year]
    for district in dataset.districts:
        p95, p99 = dataset.thresholds[district]
        raw_val = calculate_single_index(year_data[district], index_code, p95=p95, p99=p99)
        if isinstance(raw_val, (int, np.integer)):
            computed[district] = int(raw_val)
        else:
            numeric = float(raw_val)
            computed[district] = numeric if math.isfinite(numeric) else None

    with dataset._cache_lock:
        dataset._annual_cache.setdefault(cache_key, computed)
        return dataset._annual_cache[cache_key]


def calculate_dynamic_rainfall_indices(
    dataset: DailyRainfallDataset,
    index_code: str,
    start_year: int,
    end_year: int,
    district: str | None = None,
) -> dict[str, object]:
    """Dynamically calculate the requested index across [start_year, end_year] from daily rainfall."""
    if not isinstance(index_code, str) or index_code not in INDEX_NAMES:
        raise ValueError(f"Unsupported rainfall index: {index_code!r}.")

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
        year: _get_annual_index_values(dataset, index_code, year)
        for year in requested_years
    }

    values: dict[str, float | None] = {}
    valid_counts: dict[str, int] = {}
    for dist in dataset.districts:
        valid_values = [
            float(annual_by_year[year][dist])
            for year in requested_years
            if annual_by_year[year][dist] is not None
        ]
        count = len(valid_values)
        valid_counts[dist] = count
        if count == 0:
            values[dist] = None
        else:
            mean_value = float(sum(valid_values) / count)
            values[dist] = mean_value if math.isfinite(mean_value) else None

    time_series = None
    if district is not None:
        time_series = [
            {
                "year": int(year),
                "value": None if annual_by_year[year][district] is None else float(annual_by_year[year][district]),
            }
            for year in requested_years
        ]

    meta = INDEX_METADATA[index_code]
    return {
        "category": "precipitation",
        "index": index_code,
        "label": meta["label"],
        "display_label": meta["display_label"],
        "unit": meta["unit"],
        "is_count": index_code in PRECIPITATION_COUNT_INDICES,
        "unit_confirmed": False,
        "unit_note": UNIT_CONFIRMATION_NOTE,
        "start_year": start_year,
        "end_year": end_year,
        "selected_years": end_year - start_year + 1,
        "total_dataset_years": len(dataset.years),
        "reference_period": f"{dataset.reference_start}-{dataset.reference_end}",
        "aggregation": "arithmetic_mean",
        "source": "daily_rainfall_workbook",
        "district": district,
        "districts": list(dataset.districts),
        "values": values,
        "valid_counts": valid_counts,
        "time_series": time_series,
    }
