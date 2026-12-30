"""LULC data loading, validation, statistics, and XYZ raster tile rendering service."""

from __future__ import annotations

import csv
import json
import struct
import threading
import zlib
from collections import OrderedDict
from pathlib import Path
from io import BytesIO

import matplotlib
matplotlib.use('Agg')
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.patches import Rectangle

import mercantile
import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.features import bounds as geom_bounds
from rasterio.features import geometry_mask, geometry_window
from rasterio.features import rasterize
from rasterio.transform import from_bounds
from rasterio.transform import array_bounds
from rasterio.windows import Window
from rasterio.warp import reproject, transform_bounds, transform_geom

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
for _cls_info in LULC_CLASSES:
    RGBA_LUT[_cls_info["value"]] = _cls_info["rgba"]

TILE_SIZE = 256
MIN_ZOOM = 0
MAX_ZOOM = 14
MAX_CACHE_TILES = 512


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
_CACHED_DISTRICT_ASSETS = {}
_CACHED_AREA_STATS = {}
_AREA_STATS_LOCK = threading.Lock()


def get_lulc_data_paths(project_root: str | Path) -> dict[str, Path]:
    """Resolve confirmed LULC data paths relative to PROJECT_ROOT."""
    root = Path(project_root).resolve()
    data_dir = root / "modules" / "lulc" / "data"
    return {
        "geojson": data_dir / "geojson" / "rajasthan_41_districts.geojson",
        "rasters_dir": data_dir / "rasters_3857",
        "area_stats_csv": data_dir / "statistics" / "district_class_area_wide.csv",
    }


def load_district_assets(project_root: str | Path):
    """
    Load and validate the 41-district GeoJSON once into memory, precomputing
    EPSG:3857 geometries and bounds for fast per-tile district masking.
    """
    root_key = str(Path(project_root).resolve())
    cached = _CACHED_DISTRICT_ASSETS.get(root_key)
    if cached is not None:
        return cached

    with DISTRICT_LOCK:
        cached = _CACHED_DISTRICT_ASSETS.get(root_key)
        if cached is not None:
            return cached

        geojson_path = get_lulc_data_paths(root_key)["geojson"]
        if not geojson_path.is_file():
            raise FileNotFoundError("District GeoJSON asset not found.")

        with open(geojson_path, "r", encoding="utf-8") as gf:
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

        _CACHED_DISTRICT_ASSETS[root_key] = (geojson_data, registry)
        return _CACHED_DISTRICT_ASSETS[root_key]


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


def validate_tile_request(project_root: str | Path, year: str, z: int, x: int, y: int):
    """Validate year code, zoom level, XYZ bounds, and raster file existence."""
    if year not in EXPECTED_YEAR_CODES:
        return None, ({"error": "Invalid year code."}, 404)
    if z < MIN_ZOOM or z > MAX_ZOOM:
        return None, ({"error": "Zoom level out of range."}, 400)
    max_coord = (1 << z) - 1
    if x < 0 or x > max_coord or y < 0 or y > max_coord:
        return None, ({"error": "XYZ tile coordinates out of range."}, 400)

    rasters_dir = get_lulc_data_paths(project_root)["rasters_dir"]
    raster_path = rasters_dir / f"Rajasthan_{year}_3857.tif"
    if not raster_path.is_file():
        return None, ({"error": "Raster asset not found for requested year."}, 404)
    return raster_path, None


def get_state_tile_bytes(project_root: str | Path, year: str, z: int, x: int, y: int) -> bytes:
    """Return cached or freshly rendered PNG bytes for a state-wide XYZ tile."""
    root_key = str(Path(project_root).resolve())
    raster_path, err = validate_tile_request(root_key, year, z, x, y)
    if err is not None:
        raise _TileValidationError(err[0], err[1])

    cache_key = (root_key, "state", year, z, x, y)
    cached = cache_get(cache_key)
    if cached is not None:
        return cached

    png_bytes = render_xyz_tile(
        raster_path, EXPECTED_NODATA_BY_YEAR[year], z, x, y
    )
    cache_put(cache_key, png_bytes)
    return png_bytes


def get_district_tile_bytes(
    project_root: str | Path, year: str, district_name: str, z: int, x: int, y: int
) -> bytes:
    """Return cached or freshly rendered PNG bytes for a district-masked XYZ tile."""
    root_key = str(Path(project_root).resolve())
    raster_path, err = validate_tile_request(root_key, year, z, x, y)
    if err is not None:
        raise _TileValidationError(err[0], err[1])

    _, district_registry = load_district_assets(root_key)
    if district_name not in district_registry:
        raise _TileValidationError({"error": "Invalid district name."}, 404)

    cache_key = (root_key, "district", year, district_name, z, x, y)
    cached = cache_get(cache_key)
    if cached is not None:
        return cached

    png_bytes = render_xyz_tile(
        raster_path,
        EXPECTED_NODATA_BY_YEAR[year],
        z,
        x,
        y,
        district_entry=district_registry[district_name],
    )
    cache_put(cache_key, png_bytes)
    return png_bytes


class _TileValidationError(Exception):
    """Internal validation error carrying JSON payload and HTTP status code."""

    def __init__(self, payload: dict, status_code: int):
        super().__init__(payload.get("error", "Invalid tile request."))
        self.payload = payload
        self.status_code = status_code


def load_area_statistics(project_root: str | Path):
    """Load and validate the existing Phase 4 district area statistics CSV once."""
    root_key = str(Path(project_root).resolve())
    cached = _CACHED_AREA_STATS.get(root_key)
    if cached is not None:
        return cached

    with _AREA_STATS_LOCK:
        cached = _CACHED_AREA_STATS.get(root_key)
        if cached is not None:
            return cached

        area_stats_csv = get_lulc_data_paths(root_key)["area_stats_csv"]
        if not area_stats_csv.is_file():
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

        with area_stats_csv.open("r", encoding="utf-8-sig", newline="") as csv_file:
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

                if any(
                    value < 0
                    for field, value in parsed.items()
                    if field in area_fields or field in count_fields
                ):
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

        _CACHED_AREA_STATS[root_key] = records
        return _CACHED_AREA_STATS[root_key]


def get_config_payload() -> dict:
    """Return LULC years, default year, and class metadata."""
    return {
        "years": [
            {"code": y, "label": YEAR_LABELS[y]} for y in EXPECTED_YEAR_CODES
        ],
        "default_year": EXPECTED_YEAR_CODES[-1],
        "classes": [
            {"value": c["value"], "name": c["name"], "color": c["color"]}
            for c in LULC_CLASSES
        ],
    }


def get_statistics_payload(project_root: str | Path, year: str, district: str = "") -> dict:
    """Compute state-wide or district-level LULC area statistics for one year."""
    records = load_area_statistics(project_root)

    if district:
        selected = records.get((year, district))
        if selected is None:
            raise KeyError("Invalid district name.")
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
    nodata_pixels = sum(r["nodata_pixels"] for r in selected_records)
    total_raster_pixels = sum(r["total_pixels"] for r in selected_records)
    total_inside_area = total_raster_pixels * 0.003136
    nodata_area = nodata_pixels * 0.003136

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
            "percentage": round((area / total_inside_area) * 100, 2)
            if total_inside_area > 0 else 0,
        })

    classes.append({
        "name": "NoData",
        "pixel_count": nodata_pixels,
        "area_km2": round(nodata_area, 4),
        "percentage": round((nodata_area / total_inside_area) * 100, 2)
        if total_inside_area > 0 else 0,
    })

    return {
        "year_code": year,
        "year_label": YEAR_LABELS[year],
        "scope": scope,
        "district_count": len(selected_records),
        "total_classified_pixels": total_pixels,
        "total_classified_area_km2": round(total_area, 4),
        "total_area_including_nodata_km2": round(total_area + nodata_area, 4),
        "classes": classes,
    }


def get_comparison_payload(
    project_root: str | Path, year1: str, year2: str, district: str = ""
) -> dict:
    """Compare class-wise LULC area and share between two observation years."""
    records = load_area_statistics(project_root)

    if district:
        record1 = records.get((year1, district))
        record2 = records.get((year2, district))

        if record1 is None or record2 is None:
            raise KeyError("Invalid district name.")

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

    return {
        "scope": scope,
        "year1_code": year1,
        "year1_label": YEAR_LABELS[year1],
        "year2_code": year2,
        "year2_label": YEAR_LABELS[year2],
        "difference_definition": "Year 2 minus Year 1",
        "percentage_difference_unit": "percentage points",
        "classes": classes,
    }


def get_trend_payload(
    project_root: str | Path,
    class_name: str,
    district: str,
    start_year: str,
    end_year: str,
) -> dict:
    """Return available observation points for one LULC class and district."""
    class_fields = {
        "Built-up": "built_up_area_km2",
        "Agriculture": "agriculture_area_km2",
        "Forest": "forest_area_km2",
        "Grassland": "grassland_area_km2",
        "Wasteland": "wasteland_area_km2",
        "Waterbody": "waterbody_area_km2",
    }

    if class_name not in class_fields:
        raise ValueError("Invalid LULC class.")

    if start_year not in EXPECTED_YEAR_CODES:
        raise ValueError("Invalid starting year.")

    if end_year not in EXPECTED_YEAR_CODES:
        raise ValueError("Invalid ending year.")

    start_index = EXPECTED_YEAR_CODES.index(start_year)
    end_index = EXPECTED_YEAR_CODES.index(end_year)

    if start_index > end_index:
        raise ValueError("Starting year must not be later than ending year.")

    records = load_area_statistics(project_root)

    if not district:
        raise ValueError("Please select a district.")

    selected_records = []
    for year in EXPECTED_YEAR_CODES[start_index:end_index + 1]:
        record = records.get((year, district))
        if record is None:
            raise KeyError("Invalid district name.")

        selected_records.append({
            "year_code": year,
            "year_label": YEAR_LABELS[year],
            "area_km2": round(record[class_fields[class_name]], 4),
        })

    return {
        "class": class_name,
        "district": district,
        "start_year": YEAR_LABELS[start_year],
        "end_year": YEAR_LABELS[end_year],
        "unit": "km2",
        "points": selected_records,
    }




def generate_lulc_map_png(
    project_root: str | Path,
    year: str,
    district_name: str = "",
) -> bytes:
    """Generate a publication-style LULC map PNG using Matplotlib."""

    if year not in EXPECTED_YEAR_CODES:
        raise ValueError("Invalid observation year.")

    paths = get_lulc_data_paths(project_root)
    raster_path = paths["rasters_dir"] / f"Rajasthan_{year}_3857.tif"

    if not raster_path.is_file():
        raise FileNotFoundError("Raster asset not found for requested year.")

    district_geometry = None

    if district_name:
        _, district_registry = load_district_assets(project_root)

        if district_name not in district_registry:
            raise KeyError("Invalid district name.")

        district_geometry = district_registry[district_name]["geom_3857"]

    with rasterio.open(raster_path) as src:
        if src.crs is None:
            raise ValueError("Raster CRS is missing.")

        if district_geometry is not None:
            window = geometry_window(src, [district_geometry])
            window = window.intersection(
                Window(0, 0, src.width, src.height)
            )
        else:
            window = Window(0, 0, src.width, src.height)

        if window.width <= 0 or window.height <= 0:
            raise ValueError("Selected geography does not overlap the raster.")

        # Preserve the raster's natural proportions while limiting memory use.
        max_dimension = 2400
        scale = min(
            1.0,
            max_dimension / max(window.width, window.height),
        )

        output_width = max(1, round(window.width * scale))
        output_height = max(1, round(window.height * scale))

        raster = src.read(
            1,
            window=window,
            out_shape=(output_height, output_width),
            resampling=Resampling.nearest,
        )

        output_transform = (
            src.window_transform(window)
            * rasterio.transform.Affine.scale(
                window.width / output_width,
                window.height / output_height,
            )
        )

        if district_geometry is not None:
            district_mask = geometry_mask(
                [district_geometry],
                out_shape=raster.shape,
                transform=output_transform,
                invert=True,
                all_touched=False,
            )
            raster = raster.copy()
            raster[~district_mask] = EXPECTED_NODATA_BY_YEAR[year]

        left, bottom, right, top = array_bounds(
            output_height,
            output_width,
            output_transform,
        )

    # Mask nodata and any unexpected class values.
    valid = np.isin(raster, [item["value"] for item in LULC_CLASSES])
    display_raster = np.ma.masked_where(~valid, raster)

    from matplotlib.colors import BoundaryNorm, ListedColormap
    from matplotlib.patches import Patch

    class_colors = [item["color"] for item in LULC_CLASSES]

    cmap = ListedColormap(class_colors)
    cmap.set_bad("#FFFFFF")
    norm = BoundaryNorm(
        np.arange(0.5, 7.5, 1),
        cmap.N,
    )

    location_label = district_name if district_name else "Rajasthan"

    # Portrait-oriented white publication sheet.
    figure = Figure(
        figsize=(10, 10),
        dpi=300,
        facecolor="white",
    )
    canvas = FigureCanvasAgg(figure)

    figure.text(
        0.5,
        0.955,
        f"Land Use / Land Cover – {location_label}",
        ha="center",
        va="center",
        fontsize=17,
        fontweight="bold",
        color="#171717",
    )

    figure.text(
        0.5,
        0.925,
        f"{YEAR_LABELS[year]}",
        ha="center",
        va="center",
        fontsize=13,
        fontweight="medium",
        color="#333333",
    )

    # Large, centred Rajasthan map.
    map_ax = figure.add_axes([0.02, 0.19, 0.96, 0.72])
    map_ax.imshow(
        display_raster,
        cmap=cmap,
        norm=norm,
        extent=(left, right, bottom, top),
        origin="upper",
        interpolation="nearest",
        aspect="equal",
    )
    map_ax.margins(0)
    map_ax.set_axis_off()

    # Horizontal legend along the bottom.
    legend_ax = figure.add_axes([0.035, 0.065, 0.93, 0.105])
    legend_ax.set_axis_off()

    legend_ax.text(
        0.5,
        0.95,
        "INDEX",
        fontsize=9,
        fontweight="bold",
        color="#171717",
        ha="center",
        va="top",
        transform=legend_ax.transAxes,
    )

    for index, class_info in enumerate(LULC_CLASSES):
        x_position = 0.015 + index * 0.165

        legend_ax.add_patch(
            Rectangle(
                (x_position, 0.30),
                0.025,
                0.25,
                facecolor=class_info["color"],
                edgecolor="none",
                transform=legend_ax.transAxes,
            )
        )

        legend_ax.text(
            x_position + 0.035,
            0.425,
            class_info["name"],
            fontsize=9,
            color="#222222",
            ha="left",
            va="center",
            transform=legend_ax.transAxes,
        )
    figure.text(
        0.5,
        0.025,
        "Source: Original Rajasthan Land Use / Land Cover raster data",
        ha="center",
        va="center",
        fontsize=7,
        color="#555555",
    )

    output = BytesIO()
    canvas.print_png(output)
    figure.clear()

    return output.getvalue()







