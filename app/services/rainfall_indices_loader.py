"""Cached read-only loader and range query service for processed rainfall indices."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import math
from pathlib import Path

import pandas as pd

from app.services.geo_loader import load_crosswalk
from app.services.rainfall_indices import INDEX_NAMES


PROCESSED_WORKBOOK_RELATIVE = Path("data") / "processed" / "Rajasthan_Rainfall_Indices_1951_2025.xlsx"
CROSSWALK_RELATIVE = Path("data") / "reference" / "district_name_crosswalk.csv"
EXPECTED_YEARS = tuple(range(1951, 2026))
EXPECTED_DISTRICT_COUNT = 41
UNIT_CONFIRMATION_NOTE = (
    "Thresholds in the supplied MATLAB script are stated in mm; "
    "the source workbook does not explicitly confirm measurement units."
)

DISPLAY_INDEX_ORDER = (
    "RD",
    "PRCP",
    "SDII",
    "Rx1day",
    "Rx3day",
    "Rx5day",
    "R95p",
    "R99p",
    "Rheavy",
    "Rmod",
    "Rlight",
    "CWD",
    "CDD",
)

INDEX_METADATA: dict[str, dict[str, str]] = {
    "RD": {
        "code": "RD",
        "label": "Rainy days",
        "unit": "days",
        "display_label": "RD – Rainy days (days)",
    },
    "PRCP": {
        "code": "PRCP",
        "label": "Annual total rainfall",
        "unit": "mm",
        "display_label": "PRCP – Annual total rainfall (mm)",
    },
    "SDII": {
        "code": "SDII",
        "label": "Simple daily intensity index",
        "unit": "mm/day",
        "display_label": "SDII – Simple daily intensity index (mm/day)",
    },
    "Rx1day": {
        "code": "Rx1day",
        "label": "Maximum 1-day rainfall amount",
        "unit": "mm",
        "display_label": "Rx1day – Maximum 1-day rainfall amount (mm)",
    },
    "Rx3day": {
        "code": "Rx3day",
        "label": "Maximum 3-day rainfall amount",
        "unit": "mm",
        "display_label": "Rx3day – Maximum 3-day rainfall amount (mm)",
    },
    "Rx5day": {
        "code": "Rx5day",
        "label": "Maximum 5-day rainfall amount",
        "unit": "mm",
        "display_label": "Rx5day – Maximum 5-day rainfall amount (mm)",
    },
    "R95p": {
        "code": "R95p",
        "label": "Very wet days",
        "unit": "mm",
        "display_label": "R95p – Very wet days (mm)",
    },
    "R99p": {
        "code": "R99p",
        "label": "Extremely wet days",
        "unit": "mm",
        "display_label": "R99p – Extremely wet days (mm)",
    },
    "Rheavy": {
        "code": "Rheavy",
        "label": "Heavy rainfall days",
        "unit": "days",
        "display_label": "Rheavy – Heavy rainfall days (days)",
    },
    "Rmod": {
        "code": "Rmod",
        "label": "Moderate rainfall days",
        "unit": "days",
        "display_label": "Rmod – Moderate rainfall days (days)",
    },
    "Rlight": {
        "code": "Rlight",
        "label": "Light rainfall days",
        "unit": "days",
        "display_label": "Rlight – Light rainfall days (days)",
    },
    "CWD": {
        "code": "CWD",
        "label": "Consecutive wet days",
        "unit": "days",
        "display_label": "CWD – Consecutive wet days (days)",
    },
    "CDD": {
        "code": "CDD",
        "label": "Consecutive dry days",
        "unit": "days",
        "display_label": "CDD – Consecutive dry days (days)",
    },
}


@dataclass(frozen=True)
class RainfallIndicesDataset:
    workbook_path: Path
    years: tuple[int, ...]
    districts: tuple[str, ...]
    tables: dict[str, pd.DataFrame]


def _validate_sheet_headers(excel: pd.ExcelFile, sheet_name: str, expected_districts: set[str]) -> list[str]:
    if sheet_name in excel.book.sheetnames:
        worksheet = excel.book[sheet_name]
        raw_headers = list(next(worksheet.iter_rows(min_row=1, max_row=1, values_only=True), ()))
        while raw_headers and raw_headers[-1] is None:
            raw_headers.pop()
        headers = [str(value) if value is not None else "" for value in raw_headers]
        if len(headers) != len(set(headers)):
            duplicates = sorted({name for name in headers if headers.count(name) > 1})
            raise ValueError(f"Sheet {sheet_name!r} contains duplicate column headers: {duplicates}")
    table_headers = list(excel.parse(sheet_name, nrows=0).columns)
    if "Year" not in table_headers:
        raise ValueError(f"Sheet {sheet_name!r} is missing the required 'Year' column.")
    district_columns = [column for column in table_headers if column != "Year"]
    if len(district_columns) != len(set(district_columns)):
        raise ValueError(f"Sheet {sheet_name!r} contains duplicate district columns.")
    if len(district_columns) != EXPECTED_DISTRICT_COUNT or set(district_columns) != expected_districts:
        raise ValueError(
            f"Sheet {sheet_name!r} district columns do not match the {EXPECTED_DISTRICT_COUNT} approved districts."
        )
    return district_columns


def load_rainfall_indices_from_paths(
    workbook_path: str | Path,
    crosswalk_path: str | Path,
) -> RainfallIndicesDataset:
    """Load and validate all 13 precomputed rainfall-index sheets without recalculating."""
    wb_path = Path(workbook_path)
    cw_path = Path(crosswalk_path)
    if not wb_path.exists():
        raise FileNotFoundError(f"Processed rainfall indices workbook not found: {wb_path}")
    if not cw_path.exists():
        raise FileNotFoundError(f"District crosswalk file not found: {cw_path}")

    crosswalk_rows = load_crosswalk(cw_path)
    approved_districts = tuple(
        row["standardized_name"]
        for row in crosswalk_rows
        if row.get("approval_status", "").strip().lower() == "approved"
    )
    if len(approved_districts) != EXPECTED_DISTRICT_COUNT or len(set(approved_districts)) != EXPECTED_DISTRICT_COUNT:
        raise ValueError(f"Crosswalk must contain exactly {EXPECTED_DISTRICT_COUNT} unique approved districts.")
    expected_district_set = set(approved_districts)

    tables: dict[str, pd.DataFrame] = {}
    with pd.ExcelFile(wb_path, engine="openpyxl") as excel:
        missing_sheets = [name for name in INDEX_NAMES if name not in excel.sheet_names]
        if missing_sheets:
            raise ValueError(f"Processed workbook is missing index sheets: {missing_sheets}")

        for index_code in INDEX_NAMES:
            _validate_sheet_headers(excel, index_code, expected_district_set)
            frame = excel.parse(index_code)
            years_series = pd.to_numeric(frame["Year"], errors="coerce")
            if years_series.isna().any() or not (years_series % 1 == 0).all():
                raise ValueError(f"Sheet {index_code!r} contains invalid Year values.")
            years_int = years_series.astype(int)
            if years_int.duplicated().any():
                duplicates = sorted(years_int[years_int.duplicated()].unique().tolist())
                raise ValueError(f"Sheet {index_code!r} contains duplicate years: {duplicates}")
            if sorted(years_int.tolist()) != list(EXPECTED_YEARS):
                raise ValueError(
                    f"Sheet {index_code!r} must contain all years {EXPECTED_YEARS[0]}-{EXPECTED_YEARS[-1]}."
                )

            cleaned = frame.copy()
            cleaned["Year"] = years_int
            cleaned = cleaned.sort_values("Year").set_index("Year")
            cleaned = cleaned.reindex(index=list(EXPECTED_YEARS), columns=list(approved_districts))
            for district in approved_districts:
                cleaned[district] = pd.to_numeric(cleaned[district], errors="raise").astype(float)
            tables[index_code] = cleaned

    return RainfallIndicesDataset(
        workbook_path=wb_path,
        years=EXPECTED_YEARS,
        districts=approved_districts,
        tables=tables,
    )


@lru_cache(maxsize=2)
def load_rainfall_indices(project_root: str) -> RainfallIndicesDataset:
    """Load and cache the processed rainfall-index workbook once per project root."""
    root = Path(project_root)
    return load_rainfall_indices_from_paths(
        root / PROCESSED_WORKBOOK_RELATIVE,
        root / CROSSWALK_RELATIVE,
    )


def query_rainfall_indices(
    dataset: RainfallIndicesDataset,
    index_code: str,
    start_year: int,
    end_year: int,
    district: str | None = None,
) -> dict[str, object]:
    """Compute per-district arithmetic means across [start_year, end_year] and optional time series."""
    if not isinstance(index_code, str) or index_code not in INDEX_NAMES or index_code not in dataset.tables:
        raise ValueError(f"Unsupported rainfall index: {index_code!r}.")

    if isinstance(start_year, bool) or isinstance(end_year, bool) or not isinstance(start_year, int) or not isinstance(end_year, int):
        raise ValueError("start_year and end_year must be integers.")

    min_year, max_year = dataset.years[0], dataset.years[-1]
    if start_year < min_year or start_year > max_year or end_year < min_year or end_year > max_year:
        raise ValueError(f"Years must fall within {min_year}-{max_year}.")
    if start_year > end_year:
        raise ValueError("start_year must be less than or equal to end_year.")

    if district is not None:
        if district not in dataset.districts:
            raise ValueError(f"Unknown district: {district!r}.")

    sliced = dataset.tables[index_code].loc[start_year:end_year]
    values: dict[str, float | None] = {}
    valid_counts: dict[str, int] = {}

    for dist in dataset.districts:
        series = sliced[dist].dropna()
        count = int(len(series))
        valid_counts[dist] = count
        if count == 0:
            values[dist] = None
        else:
            mean_value = float(series.mean())
            values[dist] = mean_value if math.isfinite(mean_value) else None

    time_series = None
    if district is not None:
        time_series = [
            {
                "year": int(year),
                "value": None if pd.isna(val) or not math.isfinite(float(val)) else float(val),
            }
            for year, val in sliced[district].items()
        ]

    meta = INDEX_METADATA[index_code]
    return {
        "index": index_code,
        "label": meta["label"],
        "display_label": meta["display_label"],
        "unit": meta["unit"],
        "unit_confirmed": False,
        "unit_note": UNIT_CONFIRMATION_NOTE,
        "start_year": start_year,
        "end_year": end_year,
        "selected_years": end_year - start_year + 1,
        "total_dataset_years": len(dataset.years),
        "aggregation": "arithmetic_mean",
        "district": district,
        "districts": list(dataset.districts),
        "values": values,
        "valid_counts": valid_counts,
        "time_series": time_series,
    }
