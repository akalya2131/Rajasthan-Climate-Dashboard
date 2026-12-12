"""
Annual rainfall-index calculations for the Rajasthan Climate Dashboard.

The implementation follows Rainfall_indices_with_calculating_threshold.m,
adapted from grid-point columns to Date + district columns.

Important:
- Rainfall units are not assumed; the source workbook's units are unconfirmed.
- R95p/R99p thresholds use every daily value (including zeroes) in the
  inclusive reference period, with NumPy's "hazen" method matching MATLAB prctile.
- Rlight (2.5-7.5), Rmod (7.5-64.5), and Rheavy (>= 64.5) preserve MATLAB's
  inclusive boundaries: 7.5 is counted in both Rlight and Rmod, and 64.5 is
  counted in both Rmod and Rheavy.
- CWD/CDD return the actual run length. The MATLAB loop undercounts each
  non-singleton run by one; this is a documented correction.
- Rx3day/Rx5day windows are restricted to each calendar year.
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Tuple

import numpy as np
import pandas as pd

from app.services.geo_loader import load_crosswalk


DEFAULT_CROSSWALK_PATH = Path(__file__).resolve().parents[2] / "data" / "reference" / "district_name_crosswalk.csv"


INDEX_NAMES = (
    "PRCP", "Rx1day", "Rx3day", "Rx5day", "RD", "SDII",
    "Rheavy", "Rmod", "Rlight", "R95p", "R99p", "CWD", "CDD",
)

WET_DAY_THRESHOLD = 2.5
HEAVY_THRESHOLD = 64.5
MODERATE_THRESHOLD = 7.5


def _max_consecutive(mask: np.ndarray) -> int:
    """Return the longest consecutive True run; return zero if none."""
    best = current = 0
    for value in mask:
        if bool(value):
            current += 1
            if current > best:
                best = current
        else:
            current = 0
    return int(best)


def _max_rolling_sum(values: np.ndarray, window: int) -> float:
    """Return the maximum full-window consecutive sum within a single calendar year."""
    if len(values) < window:
        return float("nan")
    windows = np.lib.stride_tricks.sliding_window_view(values, window)
    return float(windows.sum(axis=1).max())


def calculate_single_index(
    values: np.ndarray,
    index_code: str,
    p95: float = 0.0,
    p99: float = 0.0,
) -> float | int:
    """Calculate one annual rainfall index from a single calendar year's sorted daily array."""
    if index_code == "PRCP":
        return float(values[values >= WET_DAY_THRESHOLD].sum())
    if index_code == "Rx1day":
        return float(values.max())
    if index_code == "Rx3day":
        return _max_rolling_sum(values, 3)
    if index_code == "Rx5day":
        return _max_rolling_sum(values, 5)
    if index_code == "RD":
        return int((values >= WET_DAY_THRESHOLD).sum())
    if index_code == "SDII":
        wet = values >= WET_DAY_THRESHOLD
        wet_count = int(wet.sum())
        return float(values[wet].sum() / wet_count) if wet_count else np.nan
    if index_code == "Rheavy":
        return int((values >= HEAVY_THRESHOLD).sum())
    if index_code == "Rmod":
        return int(((values >= MODERATE_THRESHOLD) & (values <= HEAVY_THRESHOLD)).sum())
    if index_code == "Rlight":
        return int(((values >= WET_DAY_THRESHOLD) & (values <= MODERATE_THRESHOLD)).sum())
    if index_code == "R95p":
        return float(values[values >= p95].sum())
    if index_code == "R99p":
        return float(values[values >= p99].sum())
    if index_code == "CWD":
        return _max_consecutive(values >= WET_DAY_THRESHOLD)
    if index_code == "CDD":
        return _max_consecutive(values < WET_DAY_THRESHOLD)
    raise ValueError(f"Unsupported rainfall index: {index_code!r}.")


def _standardize_district_columns(
    frame: pd.DataFrame,
    date_column: str,
    crosswalk_path: str | Path,
) -> pd.DataFrame:
    if date_column not in frame.columns:
        raise ValueError(f"Missing date column: {date_column!r}")

    raw_districts = [column for column in frame.columns if column != date_column]
    if len(raw_districts) != len(set(raw_districts)):
        duplicates = sorted({col for col in raw_districts if raw_districts.count(col) > 1})
        raise ValueError(f"Duplicate district columns found in input: {duplicates}")

    crosswalk_rows = load_crosswalk(crosswalk_path)
    approved = {
        row["excel_original_name"]: row["standardized_name"]
        for row in crosswalk_rows
        if row.get("approval_status", "").strip().lower() == "approved"
    }
    unexpected = [column for column in raw_districts if column not in approved]
    if unexpected:
        raise ValueError(f"Unapproved or unexpected district columns: {unexpected}")

    standardized = [approved[column] for column in raw_districts]
    if len(standardized) != len(set(standardized)):
        duplicates = sorted({name for name in standardized if standardized.count(name) > 1})
        raise ValueError(
            f"Duplicate standardized district names after crosswalk mapping: {duplicates}"
        )

    renamed = frame.copy()
    renamed.columns = [
        date_column if column == date_column else approved[column]
        for column in frame.columns
    ]
    return renamed


def _validate_input(
    frame: pd.DataFrame,
    date_column: str,
) -> Tuple[pd.DataFrame, list[str]]:
    if date_column not in frame.columns:
        raise ValueError(f"Missing date column: {date_column!r}")

    districts = [column for column in frame.columns if column != date_column]
    if not districts:
        raise ValueError("No district rainfall columns were found.")
    if len(districts) != len(set(districts)):
        duplicates = sorted({col for col in districts if districts.count(col) > 1})
        raise ValueError(f"Duplicate district columns found: {duplicates}")

    data = frame.copy()
    data[date_column] = pd.to_datetime(data[date_column], errors="coerce")
    if data[date_column].isna().any():
        raise ValueError("The date column contains invalid or missing dates.")

    if data[date_column].duplicated().any():
        duplicates = data.loc[data[date_column].duplicated(), date_column]
        raise ValueError(f"Duplicate dates found: {duplicates.astype(str).tolist()[:5]}")

    data = data.sort_values(date_column).reset_index(drop=True)

    expected = pd.date_range(data[date_column].min(), data[date_column].max(), freq="D")
    actual = pd.DatetimeIndex(data[date_column])
    if not actual.equals(expected):
        raise ValueError("Daily dates are not continuous; consecutive-day indices cannot be safely calculated.")

    for district in districts:
        data[district] = pd.to_numeric(data[district], errors="coerce")
        if data[district].isna().any():
            raise ValueError(f"District {district!r} contains missing or non-numeric rainfall values.")
        if (data[district] < 0).any():
            raise ValueError(f"District {district!r} contains negative rainfall values.")

    return data, districts


def calculate_rainfall_indices(
    frame: pd.DataFrame,
    date_column: str = "Date",
    reference_start: int = 1951,
    reference_end: int = 1975,
    crosswalk_path: str | Path | None = None,
) -> Tuple[Dict[str, pd.DataFrame], pd.DataFrame, pd.DataFrame]:
    """
    Calculate 13 annual indices for each district.

    Returns:
        index_tables: mapping of index name to a Year + district DataFrame
        thresholds: district-wise R95p/R99p reference thresholds
        methodology: two-column methodology notes DataFrame
    """
    if reference_start > reference_end:
        raise ValueError("reference_start must be <= reference_end")

    if crosswalk_path is not None:
        frame = _standardize_district_columns(frame, date_column, crosswalk_path)

    data, districts = _validate_input(frame, date_column)
    data["Year"] = data[date_column].dt.year

    reference = data[data["Year"].between(reference_start, reference_end)]
    if reference.empty:
        raise ValueError(
            f"No observations found in reference period {reference_start}-{reference_end}."
        )

    threshold_rows = []
    threshold_values = {}
    for district in districts:
        values = reference[district].to_numpy(dtype=float)
        # MATLAB prctile uses midpoint plotting positions (Hyndman & Fan Type 5),
        # which corresponds to NumPy's "hazen" percentile method.
        p95 = float(np.percentile(values, 95, method="hazen"))
        p99 = float(np.percentile(values, 99, method="hazen"))
        threshold_values[district] = (p95, p99)
        threshold_rows.append({
            "District": district,
            "Reference_Start": reference_start,
            "Reference_End": reference_end,
            "R95p_Threshold": p95,
            "R99p_Threshold": p99,
        })

    years = sorted(data["Year"].unique().tolist())
    results = {name: [] for name in INDEX_NAMES}

    for year in years:
        yearly = data[data["Year"] == year]
        expected_days = 366 if pd.Timestamp(year=year, month=12, day=31).is_leap_year else 365
        if len(yearly) != expected_days:
            raise ValueError(
                f"Year {year} has {len(yearly)} daily rows; expected {expected_days}. "
                "A complete calendar year is required."
            )

        for district in districts:
            values = yearly[district].to_numpy(dtype=float)
            p95, p99 = threshold_values[district]
            for name in INDEX_NAMES:
                value = calculate_single_index(values, name, p95=p95, p99=p99)
                results[name].append({"Year": year, "District": district, "Value": value})

    index_tables: Dict[str, pd.DataFrame] = {}
    for name in INDEX_NAMES:
        long_frame = pd.DataFrame(results[name])
        wide = long_frame.pivot(index="Year", columns="District", values="Value")
        wide = wide.reindex(index=years, columns=districts)
        wide.index.name = "Year"
        index_tables[name] = wide.reset_index()

    thresholds = pd.DataFrame(threshold_rows)
    methodology = pd.DataFrame([
        ("Source methodology", "Adapted from Rainfall_indices_with_calculating_threshold.m."),
        ("Rainfall units", "MATLAB thresholds are specified in mm (2.5, 7.5, 64.5); however, the source workbook does not explicitly confirm its unit. Unit assignment requires source confirmation."),
        ("Wet-day threshold", "Rainfall >= 2.5 (source MATLAB threshold)."),
        ("PRCP", "Sum of rainfall on wet days (>= 2.5), matching MATLAB."),
        ("Rx1day", "Maximum daily rainfall within each calendar year."),
        ("Rx3day / Rx5day", "Maximum rolling 3-day / 5-day sum, restricted to each calendar year."),
        ("SDII", "Wet-day rainfall sum divided by wet-day count; NaN when there are no wet days."),
        ("Rheavy", "Count of days >= 64.5. The inclusive 64.5 boundary overlaps Rmod, so 64.5 is counted in both Rmod and Rheavy."),
        ("Rmod", "Count of days >= 7.5 and <= 64.5. The inclusive 7.5 and 64.5 boundaries overlap Rlight and Rheavy respectively."),
        ("Rlight", "Count of days >= 2.5 and <= 7.5. The inclusive 7.5 boundary overlaps Rmod, so 7.5 is counted in both Rlight and Rmod."),
        ("R95p / R99p", f"District-specific 95th / 99th percentile (NumPy method='hazen', matching MATLAB prctile) of all daily values, including zeroes, in {reference_start}-{reference_end}; annual sum of values >= threshold."),
        ("CWD", "Maximum actual run length of consecutive days within a calendar year with rainfall >= 2.5 (wet days). Runs are not joined across calendar-year boundaries."),
        ("CDD", "Maximum actual run length of consecutive days within a calendar year with rainfall < 2.5 (dry days). Runs are not joined across calendar-year boundaries."),
        ("CWD / CDD correction", "In the supplied MATLAB script, comments above CWD and CDD have swapped labels, though variable assignments match wet (>= 2.5) to CWD and dry (< 2.5) to CDD. The MATLAB gap counter returns (run length - 1) and can yield 0 for single-day runs; Python returns the actual run length (1 for a single day, k for k consecutive days, 0 if none), including runs touching the start or end of a year."),
        ("Date validation", "Duplicate dates, missing dates, incomplete calendar years, missing rainfall and negative values are rejected."),
        ("District adaptation", "MATLAB grid-point columns are replaced by the 41 district columns in the Rajasthan workbook."),
        ("District standardization", "Excel district headers are standardized using the approved district_name_crosswalk.csv mapping (e.g., 'Jodhpur ' -> 'Jodhpur')."),
    ], columns=["Topic", "Description"])

    return index_tables, thresholds, methodology


def calculate_from_excel(
    input_path: str | Path,
    output_path: str | Path,
    date_column: str = "Date",
    reference_start: int = 1951,
    reference_end: int = 1975,
    crosswalk_path: str | Path | None = DEFAULT_CROSSWALK_PATH,
) -> Path:
    """Read the source workbook, calculate all indices, and write an Excel workbook."""
    input_path = Path(input_path)
    output_path = Path(output_path)
    if not input_path.exists():
        raise FileNotFoundError(f"Input workbook not found: {input_path}")

    frame = pd.read_excel(input_path, engine="openpyxl")
    index_tables, thresholds, methodology = calculate_rainfall_indices(
        frame,
        date_column=date_column,
        reference_start=reference_start,
        reference_end=reference_end,
        crosswalk_path=crosswalk_path,
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(output_path, engine="openpyxl") as writer:
        for name, table in index_tables.items():
            table.to_excel(writer, sheet_name=name, index=False)
        thresholds.to_excel(writer, sheet_name="Thresholds", index=False)
        methodology.to_excel(writer, sheet_name="Methodology", index=False)

    return output_path


if __name__ == "__main__":
    project_root = Path(__file__).resolve().parents[2]
    source = project_root / "data" / "raw" / "Complete_RJ_Districtwise_rainfall_1951-2025 (1).xlsx"
    destination = project_root / "data" / "processed" / "Rajasthan_Rainfall_Indices_1951_2025.xlsx"
    created = calculate_from_excel(source, destination)
    print(f"Created: {created}")
