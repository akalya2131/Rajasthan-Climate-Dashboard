"""Cross-source validation for the Rajasthan rainfall processing foundation."""
from __future__ import annotations
from dataclasses import dataclass
from app.services.geo_loader import GeoData, load_crosswalk
from app.services.rainfall_loader import RainfallData
@dataclass(frozen=True)
class ValidationReport:
    excel_district_count: int
    gis_feature_count: int
    date_minimum: str | None
    date_maximum: str | None
    invalid_date_count: int
    missing_rainfall_value_count: int
    duplicate_dates: tuple[str, ...]
    duplicate_standardized_excel_names: tuple[str, ...]
    duplicate_standardized_gis_names: tuple[str, ...]
    standardized_sets_match: bool
    invalid_geometry_feature_ids: tuple[int, ...]
    crs_available: bool
    unexpected_excel_columns: tuple[str, ...]
def _duplicates(values: list[str]) -> tuple[str, ...]:
    return tuple(sorted({value for value in values if values.count(value) > 1}))
def validate_data(rainfall: RainfallData, geo: GeoData, crosswalk_path: str) -> ValidationReport:
    crosswalk = load_crosswalk(crosswalk_path)
    excel_mapping = {row["excel_original_name"]: row["standardized_name"] for row in crosswalk}
    standardized_excel = [excel_mapping.get(name, name) for name in rainfall.district_columns]
    standardized_gis = [feature.standardized_district_name for feature in geo.features]
    valid_dates = [record.date for record in rainfall.records if record.date is not None]
    date_values = [record.date.isoformat() for record in rainfall.records if record.date is not None]
    return ValidationReport(
        excel_district_count=len(rainfall.district_columns),
        gis_feature_count=len(geo.features),
        date_minimum=min(valid_dates).date().isoformat() if valid_dates else None,
        date_maximum=max(valid_dates).date().isoformat() if valid_dates else None,
        invalid_date_count=len(rainfall.invalid_dates),
        missing_rainfall_value_count=sum(rainfall.missing_values_by_district.values()),
        duplicate_dates=_duplicates(date_values),
        duplicate_standardized_excel_names=_duplicates(standardized_excel),
        duplicate_standardized_gis_names=_duplicates(standardized_gis),
        standardized_sets_match=set(standardized_excel) == set(standardized_gis),
        invalid_geometry_feature_ids=tuple(feature.feature_id for feature in geo.features if not feature.is_structurally_valid),
        crs_available=bool(geo.crs_wkt),
        unexpected_excel_columns=tuple(name for name in rainfall.district_columns if name not in excel_mapping),
    )
