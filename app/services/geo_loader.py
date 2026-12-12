"""Read the original Rajasthan shapefile and apply the approved crosswalk in memory."""

from __future__ import annotations
from dataclasses import dataclass
import csv
import math
from pathlib import Path
import struct
@dataclass(frozen=True)
class GeoFeature:
    feature_id: int
    original_district_name: str
    standardized_district_name: str
    shape_type: int
    part_count: int
    point_count: int
    is_structurally_valid: bool
    geometry_issues: tuple[str, ...]
    xy_parts: tuple[tuple[tuple[float, float], ...], ...]
@dataclass(frozen=True)
class GeoData:
    shapefile_path: Path
    crs_wkt: str
    features: tuple[GeoFeature, ...]
def load_crosswalk(crosswalk_path: str | Path) -> list[dict[str, str]]:
    with open(crosswalk_path, newline="", encoding="utf-8") as source:
        return list(csv.DictReader(source))
def _dbf_records(dbf_path: Path) -> list[dict[str, str]]:
    with open(dbf_path, "rb") as source:
        header = source.read(32)
        count = struct.unpack("<I", header[4:8])[0]
        header_length = struct.unpack("<H", header[8:10])[0]
        record_length = struct.unpack("<H", header[10:12])[0]
        fields = []
        while source.tell() < header_length - 1:
            descriptor = source.read(32)
            if not descriptor or descriptor[0] == 13:
                break
            fields.append((descriptor[:11].split(b"\0")[0].decode("ascii"), descriptor[16]))
        source.seek(header_length)
        records = []
        for _ in range(count):
            record = source.read(record_length)
            if not record or record[:1] == b"*":
                continue
            position = 1
            values = {}
            for field, width in fields:
                values[field] = record[position:position + width].decode("cp1252").rstrip(" ")
                position += width
            records.append(values)
    return records
def _shape_records(shapefile_path: Path) -> list[dict[str, object]]:
    records = []
    with open(shapefile_path, "rb") as source:
        source.read(100)
        while header := source.read(8):
            feature_id, length_words = struct.unpack(">2I", header)
            content = source.read(length_words * 2)
            shape_type = struct.unpack("<i", content[:4])[0]
            if shape_type not in (5, 15, 25) or len(content) < 44:
                records.append({"feature_id": feature_id, "shape_type": shape_type, "parts": [], "points": [], "issues": ("Unsupported or truncated polygon geometry.",)})
                continue
            part_count, point_count = struct.unpack("<2i", content[36:44])
            parts = list(struct.unpack("<" + "i" * part_count, content[44:44 + 4 * part_count]))
            point_offset = 44 + 4 * part_count
            points = [struct.unpack("<2d", content[point_offset + index * 16:point_offset + (index + 1) * 16]) for index in range(point_count)]
            issues = []
            if not parts or parts[0] != 0 or any(a >= b for a, b in zip(parts, parts[1:])) or parts[-1] >= point_count:
                issues.append("Invalid polygon part index sequence.")
            else:
                for index, start in enumerate(parts):
                    end = parts[index + 1] if index + 1 < len(parts) else point_count
                    ring = points[start:end]
                    if len(ring) < 4 or ring[0] != ring[-1]:
                        issues.append(f"Invalid ring at part {index}.")
                    if any(not math.isfinite(value) for point in ring for value in point):
                        issues.append(f"Non-finite coordinate at part {index}.")
            records.append({"feature_id": feature_id, "shape_type": shape_type, "parts": parts, "points": points, "issues": tuple(issues)})
    return records
def load_geo_data(shapefile_path: str | Path, crosswalk_path: str | Path) -> GeoData:
    """Load attributes/geometries without altering the shapefile; validity is structural without Shapely."""
    path = Path(shapefile_path)
    mapping = {row["gis_original_name"]: row["standardized_name"] for row in load_crosswalk(crosswalk_path)}
    attributes = _dbf_records(path.with_suffix(".dbf"))
    geometries = _shape_records(path)
    if len(attributes) != len(geometries):
        raise ValueError("Shapefile geometry and attribute record counts differ.")
    features = []
    for attribute, geometry in zip(attributes, geometries):
        original = attribute["DISTRICT"]
        if original not in mapping:
            raise ValueError(f"No approved crosswalk entry for GIS district {original!r}.")
        parts = geometry["parts"]
        points = geometry["points"]
        xy_parts = tuple(
            tuple((float(x), float(y)) for x, y in points[start:parts[index + 1] if index + 1 < len(parts) else len(points)])
            for index, start in enumerate(parts)
        )
        features.append(GeoFeature(int(geometry["feature_id"]), original, mapping[original], int(geometry["shape_type"]), len(parts), len(points), not geometry["issues"], tuple(geometry["issues"]), xy_parts))
    return GeoData(path, path.with_suffix(".prj").read_text(encoding="utf-8").strip(), tuple(features))


def to_geojson(geo_data: GeoData) -> dict[str, object]:
    """Return Leaflet-ready GeoJSON from original PolygonZ XY coordinates.

    Z values are intentionally omitted because Leaflet consumes geographic XY coordinates.
    Each shapefile part is retained as a GeoJSON polygon member.
    """
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {
                    "feature_id": feature.feature_id,
                    "district_name": feature.standardized_district_name,
                    "original_gis_name": feature.original_district_name,
                },
                "geometry": {
                    "type": "MultiPolygon",
                    "coordinates": [[[[x, y] for x, y in part]] for part in feature.xy_parts],
                },
            }
            for feature in geo_data.features
        ],
    }
