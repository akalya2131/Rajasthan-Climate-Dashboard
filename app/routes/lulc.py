"""LULC Blueprint routes for Rajasthan Land Use / Land Cover analysis."""

from pathlib import Path
import re

from flask import Blueprint, Response, current_app, jsonify, render_template, request, send_file

from app.services.lulc_service import (
    EXPECTED_YEAR_CODES,
    _TileValidationError,
    get_comparison_payload,
    get_config_payload,
    get_district_tile_bytes,
    get_state_tile_bytes,
    get_statistics_payload,
    get_trend_payload,
    generate_lulc_map_png,
    load_district_assets,
)

lulc = Blueprint("lulc", __name__)


@lulc.route("/")
def index():
    return render_template("lulc.html")

@lulc.route("/api/export-map/<year>.png")
def api_export_lulc_map(year):
    if year not in EXPECTED_YEAR_CODES:
        return jsonify({"error": "Invalid observation year."}), 404

    district = request.args.get("district", "").strip()
    project_root = current_app.config["PROJECT_ROOT"]

    try:
        png_bytes = generate_lulc_map_png(
            project_root,
            year,
            district,
        )
    except KeyError:
        return jsonify({"error": "Invalid district name."}), 404
    except FileNotFoundError:
        return jsonify({"error": "Raster asset not found."}), 404
    except Exception:
        current_app.logger.exception("Failed to generate LULC map PNG.")
        return jsonify({"error": "Failed to generate map export."}), 500

    location = district if district else "Rajasthan"
    safe_location = re.sub(r"[^A-Za-z0-9_-]+", "_", location)
    filename = f"LULC_Map_{safe_location}_{year}.png"

    return Response(
        png_bytes,
        mimetype="image/png",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"'
        },
    )


@lulc.route("/api/config")
def api_config():
    return jsonify(get_config_payload())


@lulc.route("/api/districts")
def api_districts():
    project_root = current_app.config["PROJECT_ROOT"]
    try:
        geojson_data, _ = load_district_assets(project_root)
    except FileNotFoundError:
        return jsonify({"error": "District GeoJSON asset not found."}), 404
    except Exception:
        current_app.logger.exception("Failed to load district GeoJSON asset.")
        return jsonify({"error": "Failed to load district boundaries."}), 500
    return jsonify(geojson_data)


@lulc.route("/tiles/<year>/<int:z>/<int:x>/<int:y>.png")
def serve_xyz_tile(year, z, x, y):
    project_root = current_app.config["PROJECT_ROOT"]
    try:
        png_bytes = get_state_tile_bytes(project_root, year, z, x, y)
    except _TileValidationError as exc:
        return jsonify(exc.payload), exc.status_code
    except Exception:
        current_app.logger.exception(
            "Failed to render tile for year=%s z=%s x=%s y=%s", year, z, x, y
        )
        return jsonify({"error": "Failed to render requested tile."}), 500

    return Response(png_bytes, mimetype="image/png")


@lulc.route("/tiles/<year>/district/<district_name>/<int:z>/<int:x>/<int:y>.png")
def serve_district_xyz_tile(year, district_name, z, x, y):
    project_root = current_app.config["PROJECT_ROOT"]
    try:
        png_bytes = get_district_tile_bytes(
            project_root, year, district_name, z, x, y
        )
    except _TileValidationError as exc:
        return jsonify(exc.payload), exc.status_code
    except FileNotFoundError:
        return jsonify({"error": "District GeoJSON asset not found."}), 404
    except Exception:
        current_app.logger.exception(
            "Failed to render district tile for year=%s district=%s z=%s x=%s y=%s",
            year,
            district_name,
            z,
            x,
            y,
        )
        return jsonify({"error": "Failed to render requested tile."}), 500

    return Response(png_bytes, mimetype="image/png")


@lulc.route("/api/statistics/<year>")
def api_statistics(year):
    if year not in EXPECTED_YEAR_CODES:
        return jsonify({"error": "Invalid year code."}), 404

    district = request.args.get("district", "").strip()
    project_root = current_app.config["PROJECT_ROOT"]

    try:
        payload = get_statistics_payload(project_root, year, district)
        return jsonify(payload)
    except KeyError as exc:
        return jsonify({"error": exc.args[0]}), 404
    except FileNotFoundError as exc:
        return jsonify({"error": str(exc)}), 404
    except Exception:
        current_app.logger.exception("Failed to load area statistics for year=%s", year)
        return jsonify({"error": "Failed to load area statistics."}), 500


@lulc.route("/api/comparison/<year1>/<year2>")
def api_comparison(year1, year2):
    if year1 not in EXPECTED_YEAR_CODES or year2 not in EXPECTED_YEAR_CODES:
        return jsonify({"error": "Invalid comparison year."}), 404

    district = request.args.get("district", "").strip()
    project_root = current_app.config["PROJECT_ROOT"]

    try:
        payload = get_comparison_payload(project_root, year1, year2, district)
        return jsonify(payload)
    except KeyError as exc:
        return jsonify({"error": exc.args[0]}), 404
    except FileNotFoundError as exc:
        return jsonify({"error": str(exc)}), 404
    except Exception:
        current_app.logger.exception(
            "Failed to compare years %s and %s", year1, year2
        )
        return jsonify({"error": "Failed to load comparison statistics."}), 500


@lulc.route("/api/trend")
def api_trend():
    class_name = request.args.get("class", "").strip()
    district = request.args.get("district", "").strip()
    start_year = request.args.get("start_year", "").strip()
    end_year = request.args.get("end_year", "").strip()
    project_root = current_app.config["PROJECT_ROOT"]

    try:
        payload = get_trend_payload(
            project_root, class_name, district, start_year, end_year
        )
        return jsonify(payload)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except KeyError as exc:
        return jsonify({"error": exc.args[0]}), 404
    except FileNotFoundError as exc:
        return jsonify({"error": str(exc)}), 404
    except Exception:
        current_app.logger.exception(
            "Failed to load trend data for class=%s district=%s",
            class_name,
            district,
        )
        return jsonify({"error": "Failed to load trend data."}), 500


@lulc.route("/api/transition-matrix", methods=["POST"])
def api_transition_matrix():
    from app.services.lulc_transition_service import generate_transition_matrix

    payload = request.get_json(silent=True)

    if not isinstance(payload, dict):
        return jsonify({"error": "A JSON request body is required."}), 400

    start_year = payload.get("start_year")
    end_year = payload.get("end_year")
    district_name = payload.get("district", "all")

    if not isinstance(start_year, str) or not isinstance(end_year, str):
        return jsonify({"error": "Both year codes must be provided as strings."}), 400

    if not isinstance(district_name, str):
        return jsonify({"error": "District selection must be a string."}), 400

    start_year = start_year.strip()
    end_year = end_year.strip()
    district_name = district_name.strip()

    if start_year not in EXPECTED_YEAR_CODES or end_year not in EXPECTED_YEAR_CODES:
        return jsonify({"error": "Invalid transition year selection."}), 400

    if EXPECTED_YEAR_CODES.index(start_year) >= EXPECTED_YEAR_CODES.index(end_year):
        return jsonify({"error": "Ending year must be later than starting year."}), 400

    if district_name.lower() in ("", "all", "rajasthan (all districts)"):
        district_name = None

    project_root = current_app.config["PROJECT_ROOT"]
    source_root = current_app.config.get("LULC_TRANSITION_SOURCE")

    try:
        if district_name is not None:
            _, district_registry = load_district_assets(project_root)
            if district_name not in district_registry:
                return jsonify({"error": "Invalid district selection."}), 400

        result = generate_transition_matrix(
            project_root,
            start_year,
            end_year,
            district_raster_root=source_root,
            district_name=district_name,
        )
        return jsonify(result)

    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    except FileNotFoundError as exc:
        return jsonify({"error": str(exc)}), 404

    except Exception:
        current_app.logger.exception(
            "Failed to generate transition matrix for %s to %s.",
            start_year,
            end_year,
        )
        return jsonify({"error": "Failed to generate transition matrix."}), 500


@lulc.route("/api/transition-matrix/image/<start_year>/<end_year>")
def api_transition_matrix_image(start_year, end_year):
    if start_year not in EXPECTED_YEAR_CODES or end_year not in EXPECTED_YEAR_CODES:
        return jsonify({"error": "Invalid transition year selection."}), 404

    if EXPECTED_YEAR_CODES.index(start_year) >= EXPECTED_YEAR_CODES.index(end_year):
        return jsonify({"error": "Invalid transition year order."}), 400

    district_name = request.args.get("district", "all").strip()

    if district_name.lower() in ("", "all", "rajasthan (all districts)"):
        district_name = None

    project_root = Path(current_app.config["PROJECT_ROOT"])

    try:
        filename_suffix = ""

        if district_name is not None:
            _, district_registry = load_district_assets(project_root)

            if district_name not in district_registry:
                return jsonify({"error": "Invalid district selection."}), 400

            filename_suffix = "_" + re.sub(
                r"[^a-z0-9]+",
                "_",
                district_name.lower(),
            ).strip("_")

        filename = f"transition_matrix_{start_year}_{end_year}{filename_suffix}.png"

        image_path = (
            project_root
            / "outputs"
            / "lulc_transition_matrix_utm43n"
            / filename
        )

        if not image_path.is_file():
            return jsonify({"error": "Transition matrix image has not been generated."}), 404

        download = request.args.get("download", "").lower() in ("1", "true", "yes")

        return send_file(
            image_path,
            mimetype="image/png",
            as_attachment=download,
            download_name=filename,
        )

    except FileNotFoundError as exc:
        return jsonify({"error": str(exc)}), 404

    except Exception:
        current_app.logger.exception(
            "Failed to retrieve transition matrix image for %s to %s.",
            start_year,
            end_year,
        )
        return jsonify({"error": "Failed to retrieve transition matrix image."}), 500


