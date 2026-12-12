"""Overview shell, precipitation/temperature index API, and CSV export for the Rajasthan dashboard."""

import csv
import io
import re

from flask import Blueprint, Response, current_app, jsonify, render_template, request

from app.services.dashboard_data import load_dashboard_data
from app.services.dynamic_rainfall_service import (
    PRECIPITATION_COUNT_INDICES,
    calculate_dynamic_rainfall_indices,
    load_daily_rainfall_dataset,
)
from app.services.dynamic_temperature_service import (
    calculate_dynamic_temperature_indices,
    load_daily_temperature_dataset,
)
from app.services.rainfall_indices_loader import (
    DISPLAY_INDEX_ORDER,
    INDEX_METADATA,
)
from app.services.temperature_indices import (
    TEMPERATURE_DISPLAY_ORDER,
    TEMPERATURE_INDEX_METADATA,
)


overview = Blueprint("overview", __name__)
SUPPORTED_CATEGORIES = ("precipitation", "temperature")


@overview.get("/")
def index():
    dashboard = load_dashboard_data(str(current_app.config["PROJECT_ROOT"]))
    index_options = [
        {**INDEX_METADATA[code], "is_count": code in PRECIPITATION_COUNT_INDICES}
        for code in DISPLAY_INDEX_ORDER
    ]
    temperature_index_options = [
        TEMPERATURE_INDEX_METADATA[code] for code in TEMPERATURE_DISPLAY_ORDER
    ]
    index_catalog = {
        "precipitation": index_options,
        "temperature": temperature_index_options,
    }
    return render_template(
        "overview.html",
        dashboard=dashboard,
        index_options=index_options,
        index_catalog=index_catalog,
    )


def _parse_year_param(raw_value: str | None, default: int, name: str) -> int:
    if raw_value is None:
        return default
    cleaned = raw_value.strip()
    if not cleaned:
        raise ValueError(f"{name} must be an integer.")
    try:
        return int(cleaned)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer.") from exc


def _parse_indices_request(
    default_category: str = "precipitation",
    forced_category: str | None = None,
):
    raw_period = request.args.get("time_period")
    time_period = "historical" if raw_period is None else raw_period.strip().lower()
    if time_period != "historical":
        raise ValueError(f"Unsupported time_period: {raw_period!r}. Only 'historical' is supported.")

    raw_category = request.args.get("category")
    category = (
        forced_category
        if forced_category is not None
        else (default_category if raw_category is None else raw_category.strip().lower())
    )
    if forced_category is not None and raw_category is not None and raw_category.strip().lower() != forced_category:
        raise ValueError(
            f"Unsupported category {raw_category!r} for this endpoint; expected {forced_category!r}."
        )
    if category not in SUPPORTED_CATEGORIES:
        raise ValueError(
            f"Unsupported category: {raw_category!r}. Expected 'precipitation' or 'temperature'."
        )

    raw_district = request.args.get("district")
    cleaned_district = raw_district.strip() if raw_district is not None else ""
    district = None if not cleaned_district or cleaned_district == "All Rajasthan" else cleaned_district

    project_root = str(current_app.config["PROJECT_ROOT"])
    raw_index = request.args.get("index")

    if category == "temperature":
        index_code = "Tmax" if raw_index is None else raw_index.strip()
        dataset = load_daily_temperature_dataset(project_root)
        start_year = _parse_year_param(request.args.get("start_year"), dataset.years[0], "start_year")
        end_year = _parse_year_param(request.args.get("end_year"), dataset.years[-1], "end_year")
        payload = calculate_dynamic_temperature_indices(
            dataset,
            index_code=index_code,
            start_year=start_year,
            end_year=end_year,
            district=district,
        )
    else:
        index_code = "PRCP" if raw_index is None else raw_index.strip()
        dataset = load_daily_rainfall_dataset(project_root)
        start_year = _parse_year_param(request.args.get("start_year"), dataset.years[0], "start_year")
        end_year = _parse_year_param(request.args.get("end_year"), dataset.years[-1], "end_year")
        payload = calculate_dynamic_rainfall_indices(
            dataset,
            index_code=index_code,
            start_year=start_year,
            end_year=end_year,
            district=district,
        )

    payload["category"] = category
    payload["time_period"] = time_period
    return payload


def _format_export_value(
    value: float | int | None,
    *,
    category: str,
    is_count: bool,
    is_annual_value: bool,
) -> str:
    if value is None:
        return ""
    if is_count and is_annual_value:
        return str(int(round(float(value))))
    decimals = 2 if category == "temperature" else 1
    return f"{float(value):.{decimals}f}"


def _build_csv_export_response(payload: dict[str, object]) -> Response:
    category = str(payload.get("category", "precipitation"))
    index_code = str(payload["index"])
    start_year = int(payload["start_year"])
    end_year = int(payload["end_year"])
    district = payload["district"]
    is_count = bool(payload.get("is_count", False))
    is_single_year = start_year == end_year
    period = f"{start_year}" if is_single_year else f"{start_year}_{end_year}"

    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)

    if category == "temperature":
        if district is None:
            writer.writerow(
                ["District", "Category", "Index", "Start_Year", "End_Year", "Average_Value", "Valid_Observation_Count"]
            )
            for dist in payload["districts"]:
                value = payload["values"][dist]
                writer.writerow([
                    dist,
                    "Temperature",
                    index_code,
                    start_year,
                    end_year,
                    _format_export_value(
                        value,
                        category=category,
                        is_count=is_count,
                        is_annual_value=is_single_year,
                    ),
                    payload["valid_counts"][dist],
                ])
            filename = f"rajasthan_temperature_{index_code}_all_districts_{period}.csv"
        else:
            writer.writerow(["Year", "District", "Category", "Index", "Value"])
            for entry in payload["time_series"]:
                writer.writerow([
                    entry["year"],
                    district,
                    "Temperature",
                    index_code,
                    _format_export_value(
                        entry["value"],
                        category=category,
                        is_count=is_count,
                        is_annual_value=True,
                    ),
                ])
            district_slug = re.sub(r"[^a-z0-9]+", "_", str(district).lower()).strip("_")
            filename = f"rajasthan_temperature_{index_code}_{district_slug}_{period}.csv"
    else:
        if district is None:
            writer.writerow(["District", "Index", "Start_Year", "End_Year", "Aggregated_Value", "Valid_Observation_Count"])
            for dist in payload["districts"]:
                value = payload["values"][dist]
                writer.writerow([
                    dist,
                    index_code,
                    start_year,
                    end_year,
                    _format_export_value(
                        value,
                        category=category,
                        is_count=is_count,
                        is_annual_value=is_single_year,
                    ),
                    payload["valid_counts"][dist],
                ])
            filename = f"rajasthan_{index_code}_all_districts_{period}.csv"
        else:
            writer.writerow(["Year", "District", "Index", "Value"])
            for entry in payload["time_series"]:
                writer.writerow([
                    entry["year"],
                    district,
                    index_code,
                    _format_export_value(
                        entry["value"],
                        category=category,
                        is_count=is_count,
                        is_annual_value=True,
                    ),
                ])
            district_slug = re.sub(r"[^a-z0-9]+", "_", str(district).lower()).strip("_")
            filename = f"rajasthan_{index_code}_{district_slug}_{period}.csv"

    return Response(
        buffer.getvalue(),
        status=200,
        mimetype="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


def _handle_indices_json(default_category: str = "precipitation", forced_category: str | None = None):
    try:
        payload = _parse_indices_request(
            default_category=default_category,
            forced_category=forced_category,
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except FileNotFoundError as exc:
        return jsonify({"error": str(exc)}), 500
    return jsonify(payload), 200


def _handle_indices_export(default_category: str = "precipitation", forced_category: str | None = None):
    try:
        payload = _parse_indices_request(
            default_category=default_category,
            forced_category=forced_category,
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except FileNotFoundError as exc:
        return jsonify({"error": str(exc)}), 500
    return _build_csv_export_response(payload)


@overview.get("/api/rainfall-indices")
def get_rainfall_indices():
    return _handle_indices_json(default_category="precipitation")


@overview.get("/api/rainfall-indices/export")
def export_rainfall_indices_csv():
    return _handle_indices_export(default_category="precipitation")


@overview.get("/api/temperature-indices")
def get_temperature_indices():
    return _handle_indices_json(default_category="temperature", forced_category="temperature")


@overview.get("/api/temperature-indices/export")
def export_temperature_indices_csv():
    return _handle_indices_export(default_category="temperature", forced_category="temperature")


@overview.get("/api/climate-indices")
def get_climate_indices():
    return _handle_indices_json(default_category="precipitation")


@overview.get("/api/climate-indices/export")
def export_climate_indices_csv():
    return _handle_indices_export(default_category="precipitation")
