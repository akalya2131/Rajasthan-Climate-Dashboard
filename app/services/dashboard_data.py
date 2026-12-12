"""Cached, validated data access for the dashboard presentation layer."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.services.data_validation import ValidationReport, validate_data
from app.services.geo_loader import load_crosswalk, load_geo_data, to_geojson
from app.services.rainfall_loader import load_rainfall_workbook


@dataclass(frozen=True)
class DashboardData:
    coverage_start: str
    coverage_end: str
    years: tuple[int, ...]
    district_count: int
    district_names: tuple[str, ...]
    geojson: dict[str, object]
    validation: ValidationReport


def _file_signature(path: Path) -> tuple[int, int]:
    stat = path.stat()
    return (int(stat.st_mtime_ns), int(stat.st_size))


@lru_cache(maxsize=4)
def _load_dashboard_data_cached(
    project_root: str,
    workbook_sig: tuple[int, int],
    shapefile_sig: tuple[int, int],
    crosswalk_sig: tuple[int, int],
) -> DashboardData:
    """Load and validate original project data once per file-signature state."""
    root = Path(project_root)
    workbook = root / "data" / "raw" / "Complete_RJ_Districtwise_rainfall_1951-2025 (1).xlsx"
    shapefile = root / "data" / "geo" / "Final_RJ_411_Districts_GCS.shp" / "Final_RJ_41_Districts_GCS.shp"
    crosswalk = root / "data" / "reference" / "district_name_crosswalk.csv"
    approved_excel_names = tuple(row["excel_original_name"] for row in load_crosswalk(crosswalk))
    rainfall = load_rainfall_workbook(workbook, approved_excel_names)
    geo = load_geo_data(shapefile, crosswalk)
    report = validate_data(rainfall, geo, str(crosswalk))
    if report.invalid_date_count or report.unexpected_excel_columns or not report.standardized_sets_match:
        raise ValueError("Dashboard data validation did not pass.")
    valid_dates = [record.date for record in rainfall.records if record.date is not None]
    start, end = min(valid_dates).date().isoformat(), max(valid_dates).date().isoformat()
    return DashboardData(start, end, tuple(range(min(date.year for date in valid_dates), max(date.year for date in valid_dates) + 1)), len(geo.features), tuple(sorted(feature.standardized_district_name for feature in geo.features)), to_geojson(geo), report)


def load_dashboard_data(project_root: str) -> DashboardData:
    """Load and validate original project data, invalidating automatically if source files change."""
    root = Path(project_root)
    workbook = root / "data" / "raw" / "Complete_RJ_Districtwise_rainfall_1951-2025 (1).xlsx"
    shapefile = root / "data" / "geo" / "Final_RJ_411_Districts_GCS.shp" / "Final_RJ_41_Districts_GCS.shp"
    crosswalk = root / "data" / "reference" / "district_name_crosswalk.csv"
    return _load_dashboard_data_cached(
        str(root.resolve()),
        _file_signature(workbook),
        _file_signature(shapefile),
        _file_signature(crosswalk),
    )


load_dashboard_data.cache_clear = _load_dashboard_data_cached.cache_clear
load_dashboard_data.cache_info = _load_dashboard_data_cached.cache_info
