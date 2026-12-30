import csv
import json
import struct
import threading
import zlib
from collections import OrderedDict
from pathlib import Path

import mercantile
import numpy as np
import rasterio
from flask import Flask, Response, jsonify, render_template, request
from rasterio.enums import Resampling
from rasterio.features import bounds as geom_bounds
from rasterio.features import rasterize
from rasterio.transform import from_bounds
from rasterio.warp import reproject, transform_bounds, transform_geom

DASHBOARD_DIR = Path(__file__).resolve().parent
DATA_DIR = DASHBOARD_DIR / "data"
GEOJSON_PATH = DATA_DIR / "rajasthan_41_districts.geojson"
RASTERS_3857_DIR = DATA_DIR / "rasters_3857"
AREA_STATS_CSV = DASHBOARD_DIR.parent / "Output" / "04_Area_Statistics" / "district_class_area_wide.csv"

# Fixed server-side allowlist of the 18 available observation years (2019-20 absent)
EXPECTED_YEAR_CODES = (
    "0506", "0607", "0708", "0809", "0910", "1011",
    "1112", "1213", "1314", "1415", "1516", "1617",
    "1718", "1819", "2021", "2122", "2223", "2324",
)
YEAR_LABELS = {
    "0506": "2005-06", "0607": "2006-07", "0708": "2007-08", "0809": "2008-09",
    "0910": "2009-10", "1011": "2010-11", "1112": "2011-12", "1213": "2012-13",
    "1314": "2013-14", "1415": "2014-15", "1516": "2015-16", "1617": "2016-17",
    "1718": "2017-18", "1819": "2018-19", "2021": "2020-21", "2122": "2021-22",
    "2223": "2022-23", "2324": "2023-24",
}
YEAR_RASTER_ALLOWLIST = {
    ycode: RASTERS_3857_DIR / f"Rajasthan_{ycode}_3857.tif"
    for ycode in EXPECTED_YEAR_CODES
}
EXPECTED_NODATA_BY_YEAR = {
    **{y: 255 for y in EXPECTED_YEAR_CODES[:14]},
    **{y: 0 for y in EXPECTED_YEAR_CODES[14:]},
}

LULC_CLASSES = [
    {"value": 1, "name": "Built-up", "color": "#FF1A1A", "rgba": (255, 26, 26, 255)},
    {"value": 2, "name": "Agriculture", "color": "#FFF44F", "rgba": (255, 244, 79, 255)},
    {"value": 3, "name": "Forest", "color": "#00A83B", "rgba": (0, 168, 59, 255)},
    {"value": 4, "name": "Grassland", "color": "#A8FF3E", "rgba": (168, 255, 62, 255)},
    {"value": 5, "name": "Wasteland", "color": "#FF2DAA", "rgba": (255, 45, 170, 255)},
    {"value": 6, "name": "Waterbody", "color": "#00BFFF", "rgba": (0, 191, 255, 255)},
]

# 256-entry RGBA lookup table: classes 1..6 are opaque; 0 and 255 are transparent
RGBA_LUT = np.zeros((256, 4), dtype=np.uint8)
for cls_info in LULC_CLASSES:
    RGBA_LUT[cls_info["value"]] = cls_info["rgba"]

TILE_SIZE = 256
MIN_ZOOM = 0
MAX_ZOOM = 14
MAX_CACHE_TILES = 512

app = Flask(__name__)


def encode_rgba_png(rgba_array):
    """Encode a (256, 256, 4) uint8 RGBA array into PNG bytes."""
    height, width, _ = rgba_array.shape
    raw_rows = b"".join(b"\x00" + rgba_array[r].tobytes() for r in range(height))
    compressed = zlib.compress(raw_rows, level=6)

    def png_chunk(chunk_type, data):
        chunk = chunk_type + data
        return (
            struct.pack(">I", len(data))
            + chunk
            + struct.pack(">I", zlib.crc32(chunk) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + png_chunk(b"IHDR", ihdr)
        + png_chunk(b"IDAT", compressed)
        + png_chunk(b"IEND", b"")
    )


EMPTY_TILE_PNG = encode_rgba_png(
    np.zeros((TILE_SIZE, TILE_SIZE, 4), dtype=np.uint8)
)

TILE_CACHE = OrderedDict()
CACHE_LOCK = threading.Lock()
DISTRICT_LOCK = threading.Lock()
_CACHED_GEOJSON = None
_CACHED_DISTRICT_REGISTRY = None
_CACHED_AREA_STATS = None
_AREA_STATS_LOCK = threading.Lock()


def load_district_assets():
    """
    Load and validate the 41-district GeoJSON once into memory, precomputing
    EPSG:3857 geometries and bounds for fast per-tile district masking.
    """
    global _CACHED_GEOJSON, _CACHED_DISTRICT_REGISTRY
    if _CACHED_GEOJSON is not None and _CACHED_DISTRICT_REGISTRY is not None:
        return _CACHED_GEOJSON, _CACHED_DISTRICT_REGISTRY

    with DISTRICT_LOCK:
        if _CACHED_GEOJSON is not None and _CACHED_DISTRICT_REGISTRY is not None:
            return _CACHED_GEOJSON, _CACHED_DISTRICT_REGISTRY

        if not GEOJSON_PATH.is_file():
            raise FileNotFoundError("District GeoJSON asset not found.")

        with open(GEOJSON_PATH, "r", encoding="utf-8") as gf:
            geojson_data = json.load(gf)

        features = geojson_data.get("features")
        if geojson_data.get("type") != "FeatureCollection" or not isinstance(features, list):
            raise ValueError("Invalid district GeoJSON FeatureCollection.")

        registry = {}
        for feat in features:
            props = feat.get("properties") or {}
            d_name = props.get("district_name")
            geom = feat.get("geometry")
            if not isinstance(d_name, str) or not d_name.strip() or not geom:
                raise ValueError("District feature missing district_name or geometry.")
            if d_name in registry:
                raise ValueError(f"Duplicate district_name in GeoJSON: {d_name}")
            geom_3857 = transform_geom("EPSG:4326", "EPSG:3857", geom)
            registry[d_name] = {
                "geom_3857": geom_3857,
                "bounds_3857": geom_bounds(geom_3857),
            }

        if len(registry) != 41:
            raise ValueError(
                f"Expected 41 Rajasthan districts, found {len(registry)}."
            )

        _CACHED_GEOJSON = geojson_data
        _CACHED_DISTRICT_REGISTRY = registry
        return _CACHED_GEOJSON, _CACHED_DISTRICT_REGISTRY


def cache_get(key):
    with CACHE_LOCK:
        if key in TILE_CACHE:
            TILE_CACHE.move_to_end(key)
            return TILE_CACHE[key]
    return None


def cache_put(key, png_bytes):
    with CACHE_LOCK:
        TILE_CACHE[key] = png_bytes
        TILE_CACHE.move_to_end(key)
        if len(TILE_CACHE) > MAX_CACHE_TILES:
            TILE_CACHE.popitem(last=False)


def render_xyz_tile(raster_path, expected_nodata, z, x, y, district_entry=None):
    """
    Reproject `raster_path` (read-only) into the exact 256x256 EPSG:3857 XYZ
    tile grid using Resampling.nearest and return RGBA PNG bytes.
    When `district_entry` is provided, pixels outside the district geometry
    (all_touched=False) are masked to transparent.
    """
    tile_bounds = mercantile.xy_bounds(x, y, z)

    if district_entry is not None:
        d_bounds = district_entry["bounds_3857"]
        if (
            d_bounds[2] <= tile_bounds.left
            or d_bounds[0] >= tile_bounds.right
            or d_bounds[3] <= tile_bounds.bottom
            or d_bounds[1] >= tile_bounds.top
        ):
            return EMPTY_TILE_PNG

    dst_transform = from_bounds(
        tile_bounds.left,
        tile_bounds.bottom,
        tile_bounds.right,
        tile_bounds.top,
        TILE_SIZE,
        TILE_SIZE,
    )

    district_mask = None
    if district_entry is not None:
        district_mask = rasterize(
            [(district_entry["geom_3857"], 1)],
            out_shape=(TILE_SIZE, TILE_SIZE),
            transform=dst_transform,
            fill=0,
            dtype=np.uint8,
            all_touched=False,
        )
        if not np.any(district_mask):
            return EMPTY_TILE_PNG

    with rasterio.open(raster_path, "r") as src:
        src_bounds_3857 = transform_bounds(
            src.crs, "EPSG:3857", *src.bounds, densify_pts=8
        )
        if (
            src_bounds_3857[2] <= tile_bounds.left
            or src_bounds_3857[0] >= tile_bounds.right
            or src_bounds_3857[3] <= tile_bounds.bottom
            or src_bounds_3857[1] >= tile_bounds.top
        ):
            return EMPTY_TILE_PNG

        dst_arr = np.full((TILE_SIZE, TILE_SIZE), expected_nodata, dtype=np.uint8)
        reproject(
            source=rasterio.band(src, 1),
            destination=dst_arr,
            src_transform=src.transform,
            src_crs=src.crs,
            src_nodata=expected_nodata,
            dst_transform=dst_transform,
            dst_crs="EPSG:3857",
            dst_nodata=expected_nodata,
            resampling=Resampling.nearest,
        )

    if district_mask is not None:
        dst_arr[district_mask == 0] = expected_nodata

    if np.all((dst_arr == 0) | (dst_arr == 255)):
        return EMPTY_TILE_PNG

    return encode_rgba_png(RGBA_LUT[dst_arr])


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/config")
def api_config():
    return jsonify(
        {
            "years": [
                {"code": y, "label": YEAR_LABELS[y]} for y in EXPECTED_YEAR_CODES
            ],
            "default_year": EXPECTED_YEAR_CODES[-1],
            "classes": [
                {"value": c["value"], "name": c["name"], "color": c["color"]}
                for c in LULC_CLASSES
            ],
        }
    )


@app.route("/api/districts")
def api_districts():
    try:
        geojson_data, _ = load_district_assets()
    except FileNotFoundError:
        return jsonify({"error": "District GeoJSON asset not found."}), 404
    except Exception:
        app.logger.exception("Failed to load district GeoJSON asset.")
        return jsonify({"error": "Failed to load district boundaries."}), 500
    return jsonify(geojson_data)


def validate_tile_request(year, z, x, y):
    if year not in YEAR_RASTER_ALLOWLIST:
        return None, (jsonify({"error": "Invalid year code."}), 404)
    if z < MIN_ZOOM or z > MAX_ZOOM:
        return None, (jsonify({"error": "Zoom level out of range."}), 400)
    max_coord = (1 << z) - 1
    if x < 0 or x > max_coord or y < 0 or y > max_coord:
        return None, (jsonify({"error": "XYZ tile coordinates out of range."}), 400)

    raster_path = YEAR_RASTER_ALLOWLIST[year]
    if not raster_path.is_file():
        return None, (jsonify({"error": "Raster asset not found for requested year."}), 404)
    return raster_path, None


@app.route("/tiles/<year>/<int:z>/<int:x>/<int:y>.png")
def serve_xyz_tile(year, z, x, y):
    raster_path, err_resp = validate_tile_request(year, z, x, y)
    if err_resp is not None:
        return err_resp

    cache_key = ("state", year, z, x, y)
    cached = cache_get(cache_key)
    if cached is not None:
        return Response(cached, mimetype="image/png")

    try:
        png_bytes = render_xyz_tile(
            raster_path, EXPECTED_NODATA_BY_YEAR[year], z, x, y
        )
    except Exception:
        app.logger.exception("Failed to render tile for year=%s z=%s x=%s y=%s", year, z, x, y)
        return jsonify({"error": "Failed to render requested tile."}), 500

    cache_put(cache_key, png_bytes)
    return Response(png_bytes, mimetype="image/png")


@app.route("/tiles/<year>/district/<district_name>/<int:z>/<int:x>/<int:y>.png")
def serve_district_xyz_tile(year, district_name, z, x, y):
    raster_path, err_resp = validate_tile_request(year, z, x, y)
    if err_resp is not None:
        return err_resp

    try:
        _, district_registry = load_district_assets()
    except FileNotFoundError:
        return jsonify({"error": "District GeoJSON asset not found."}), 404
    except Exception:
        app.logger.exception("Failed to load district registry for tile request.")
        return jsonify({"error": "Failed to render requested tile."}), 500

    if district_name not in district_registry:
        return jsonify({"error": "Invalid district name."}), 404

    cache_key = ("district", year, district_name, z, x, y)
    cached = cache_get(cache_key)
    if cached is not None:
        return Response(cached, mimetype="image/png")

    try:
        png_bytes = render_xyz_tile(
            raster_path,
            EXPECTED_NODATA_BY_YEAR[year],
            z,
            x,
            y,
            district_entry=district_registry[district_name],
        )
    except Exception:
        app.logger.exception(
            "Failed to render district tile for year=%s district=%s z=%s x=%s y=%s",
            year,
            district_name,
            z,
            x,
            y,
        )
        return jsonify({"error": "Failed to render requested tile."}), 500

    cache_put(cache_key, png_bytes)
    return Response(png_bytes, mimetype="image/png")



def load_area_statistics():
    """Load and validate the existing Phase 4 district area statistics CSV once."""
    global _CACHED_AREA_STATS

    if _CACHED_AREA_STATS is not None:
        return _CACHED_AREA_STATS

    with _AREA_STATS_LOCK:
        if _CACHED_AREA_STATS is not None:
            return _CACHED_AREA_STATS

        if not AREA_STATS_CSV.is_file():
            raise FileNotFoundError("Phase 4 area statistics CSV not found.")

        area_fields = {
            "built_up_area_km2", "agriculture_area_km2",
            "forest_area_km2", "grassland_area_km2",
            "wasteland_area_km2", "waterbody_area_km2",
            "total_classified_area_km2",
        }
        count_fields = {
            "built_up_count", "agriculture_count", "forest_count",
            "grassland_count", "wasteland_count", "waterbody_count",
            "total_classified_pixels", "valid_zero_pixels",
            "nodata_pixels", "total_pixels",
        }
        required = {
            "year_code", "district_name",
            *area_fields, *count_fields,
        }

        records = {}

        with AREA_STATS_CSV.open("r", encoding="utf-8-sig", newline="") as csv_file:
            reader = csv.DictReader(csv_file)

            if not reader.fieldnames or not required.issubset(reader.fieldnames):
                raise ValueError("Area statistics CSV is missing required columns.")

            for row in reader:
                year = row["year_code"].strip()
                district = row["district_name"].strip()

                if year not in EXPECTED_YEAR_CODES:
                    raise ValueError(f"Unexpected year in area statistics CSV: {year}")
                if not district:
                    raise ValueError("Area statistics CSV contains an empty district name.")

                key = (year, district)
                if key in records:
                    raise ValueError(f"Duplicate area statistics record: {key}")

                parsed = {"year_code": year, "district_name": district}

                for field in area_fields:
                    parsed[field] = float(row[field])

                for field in count_fields:
                    parsed[field] = int(row[field])

                if any(value < 0 for field, value in parsed.items()
                       if field in area_fields or field in count_fields):
                    raise ValueError(f"Negative statistics value found for {key}.")

                records[key] = parsed

        expected_count = len(EXPECTED_YEAR_CODES) * 41
        if len(records) != expected_count:
            raise ValueError(
                f"Expected {expected_count} district-year records, found {len(records)}."
            )

        for year in EXPECTED_YEAR_CODES:
            year_records = [
                record for (record_year, _), record in records.items()
                if record_year == year
            ]
            if len(year_records) != 41:
                raise ValueError(
                    f"Expected 41 district records for {year}, found {len(year_records)}."
                )

        _CACHED_AREA_STATS = records
        return _CACHED_AREA_STATS


@app.route("/api/statistics/<year>")
def api_statistics(year):
    if year not in EXPECTED_YEAR_CODES:
        return jsonify({"error": "Invalid year code."}), 404

    district = request.args.get("district", "").strip()

    try:
        records = load_area_statistics()

        if district:
            selected = records.get((year, district))
            if selected is None:
                return jsonify({"error": "Invalid district name."}), 404
            selected_records = [selected]
            scope = district
        else:
            selected_records = [
                record for (record_year, _), record in records.items()
                if record_year == year
            ]
            scope = "Rajasthan"

        total_area = sum(r["total_classified_area_km2"] for r in selected_records)
        total_pixels = sum(r["total_classified_pixels"] for r in selected_records)

        class_fields = [
            ("Built-up", "built_up_area_km2", "built_up_count"),
            ("Agriculture", "agriculture_area_km2", "agriculture_count"),
            ("Forest", "forest_area_km2", "forest_count"),
            ("Grassland", "grassland_area_km2", "grassland_count"),
            ("Wasteland", "wasteland_area_km2", "wasteland_count"),
            ("Waterbody", "waterbody_area_km2", "waterbody_count"),
        ]

        classes = []
        for name, area_field, count_field in class_fields:
            area = sum(r[area_field] for r in selected_records)
            count = sum(r[count_field] for r in selected_records)
            classes.append({
                "name": name,
                "pixel_count": count,
                "area_km2": round(area, 4),
                "percentage": round((area / total_area) * 100, 2)
                    if total_area > 0 else 0,
            })

        return jsonify({
            "year_code": year,
            "year_label": YEAR_LABELS[year],
            "scope": scope,
            "district_count": len(selected_records),
            "total_classified_pixels": total_pixels,
            "total_classified_area_km2": round(total_area, 4),
            "classes": classes,
        })

    except FileNotFoundError as exc:
        return jsonify({"error": str(exc)}), 404
    except Exception:
        app.logger.exception("Failed to load area statistics for year=%s", year)
        return jsonify({"error": "Failed to load area statistics."}), 500



@app.route("/api/comparison/<year1>/<year2>")
def api_comparison(year1, year2):
    if year1 not in EXPECTED_YEAR_CODES or year2 not in EXPECTED_YEAR_CODES:
        return jsonify({"error": "Invalid comparison year."}), 404

    district = request.args.get("district", "").strip()

    try:
        records = load_area_statistics()

        if district:
            record1 = records.get((year1, district))
            record2 = records.get((year2, district))

            if record1 is None or record2 is None:
                return jsonify({"error": "Invalid district name."}), 404

            records1 = [record1]
            records2 = [record2]
            scope = district
        else:
            records1 = [
                record for (year, _), record in records.items()
                if year == year1
            ]
            records2 = [
                record for (year, _), record in records.items()
                if year == year2
            ]
            scope = "Rajasthan"

        total1 = sum(r["total_classified_area_km2"] for r in records1)
        total2 = sum(r["total_classified_area_km2"] for r in records2)

        class_fields = [
            ("Built-up", "built_up_area_km2"),
            ("Agriculture", "agriculture_area_km2"),
            ("Forest", "forest_area_km2"),
            ("Grassland", "grassland_area_km2"),
            ("Wasteland", "wasteland_area_km2"),
            ("Waterbody", "waterbody_area_km2"),
        ]

        classes = []

        for name, area_field in class_fields:
            area1 = sum(r[area_field] for r in records1)
            area2 = sum(r[area_field] for r in records2)

            percentage1 = (area1 / total1) * 100 if total1 > 0 else 0
            percentage2 = (area2 / total2) * 100 if total2 > 0 else 0

            classes.append({
                "name": name,
                "year1_area_km2": round(area1, 4),
                "year1_percentage": round(percentage1, 2),
                "year2_area_km2": round(area2, 4),
                "year2_percentage": round(percentage2, 2),
                "difference_area_km2": round(area2 - area1, 4),
                "difference_percentage": round(percentage2 - percentage1, 2),
            })

        return jsonify({
            "scope": scope,
            "year1_code": year1,
            "year1_label": YEAR_LABELS[year1],
            "year2_code": year2,
            "year2_label": YEAR_LABELS[year2],
            "difference_definition": "Year 2 minus Year 1",
            "percentage_difference_unit": "percentage points",
            "classes": classes,
        })

    except FileNotFoundError as exc:
        return jsonify({"error": str(exc)}), 404
    except Exception:
        app.logger.exception(
            "Failed to compare years %s and %s", year1, year2
        )
        return jsonify({"error": "Failed to load comparison statistics."}), 500


@app.route("/api/trend")
def api_trend():
    class_name = request.args.get("class", "").strip()
    district = request.args.get("district", "").strip()
    start_year = request.args.get("start_year", "").strip()
    end_year = request.args.get("end_year", "").strip()

    class_fields = {
        "Built-up": "built_up_area_km2",
        "Agriculture": "agriculture_area_km2",
        "Forest": "forest_area_km2",
        "Grassland": "grassland_area_km2",
        "Wasteland": "wasteland_area_km2",
        "Waterbody": "waterbody_area_km2",
    }

    if class_name not in class_fields:
        return jsonify({"error": "Invalid LULC class."}), 400

    if start_year not in EXPECTED_YEAR_CODES:
        return jsonify({"error": "Invalid starting year."}), 400

    if end_year not in EXPECTED_YEAR_CODES:
        return jsonify({"error": "Invalid ending year."}), 400

    start_index = EXPECTED_YEAR_CODES.index(start_year)
    end_index = EXPECTED_YEAR_CODES.index(end_year)

    if start_index > end_index:
        return jsonify({
            "error": "Starting year must not be later than ending year."
        }), 400

    try:
        records = load_area_statistics()

        if not district:
            return jsonify({"error": "Please select a district."}), 400

        selected_records = []

        for year in EXPECTED_YEAR_CODES[start_index:end_index + 1]:
            record = records.get((year, district))

            if record is None:
                return jsonify({"error": "Invalid district name."}), 404

            selected_records.append({
                "year_code": year,
                "year_label": YEAR_LABELS[year],
                "area_km2": round(record[class_fields[class_name]], 4),
            })

        return jsonify({
            "class": class_name,
            "district": district,
            "start_year": YEAR_LABELS[start_year],
            "end_year": YEAR_LABELS[end_year],
            "unit": "km2",
            "points": selected_records,
        })

    except FileNotFoundError as exc:
        return jsonify({"error": str(exc)}), 404
    except Exception:
        app.logger.exception(
            "Failed to load trend data for class=%s district=%s",
            class_name, district
        )
        return jsonify({"error": "Failed to load trend data."}), 500


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
