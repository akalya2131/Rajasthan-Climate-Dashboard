"""Export the original 41-district Rajasthan shapefile to validated GeoJSON for 3D rendering.

Reads the source shapefile and approved district name crosswalk in memory via
``app.services.geo_loader`` without modifying any source data files.

Usage (from repository root):
    python scripts/export_rajasthan_3d_geo.py
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import math
from pathlib import Path
import sys
from typing import Sequence

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.services.geo_loader import GeoFeature, load_crosswalk, load_geo_data  # noqa: E402

Point = tuple[float, float]
Ring = list[Point]
BBox = tuple[float, float, float, float]

DEFAULT_SHAPEFILE = (
    PROJECT_ROOT
    / "data"
    / "geo"
    / "new_41_districts"
    / "Final_RJ_411_Districts_GCS_new.shp"
)
DEFAULT_CROSSWALK = PROJECT_ROOT / "data" / "reference" / "district_name_crosswalk.csv"
DEFAULT_OUTPUT = PROJECT_ROOT / "app" / "static" / "data" / "rajasthan_41_districts.geojson"


@dataclass(frozen=True)
class RingInfo:
    index: int
    points: Ring
    area: float
    bbox: BBox


@dataclass(frozen=True)
class ConversionStats:
    outer_part_count: int
    hole_count: int
    total_rings: int
    total_vertices: int
    winding_warnings: tuple[str, ...]


def _signed_area(ring: Sequence[Point]) -> float:
    """Compute signed shoelace area shifted to the first vertex for precision."""
    x0, y0 = ring[0]
    total = 0.0
    for idx in range(len(ring) - 1):
        x1, y1 = ring[idx][0] - x0, ring[idx][1] - y0
        x2, y2 = ring[idx + 1][0] - x0, ring[idx + 1][1] - y0
        total += x1 * y2 - x2 * y1
    return 0.5 * total


def _bbox(ring: Sequence[Point]) -> BBox:
    xs = [pt[0] for pt in ring]
    ys = [pt[1] for pt in ring]
    return (min(xs), min(ys), max(xs), max(ys))


def _bbox_contains(outer: BBox, inner: BBox, eps: float = 1e-12) -> bool:
    return (
        outer[0] - eps <= inner[0]
        and outer[1] - eps <= inner[1]
        and outer[2] + eps >= inner[2]
        and outer[3] + eps >= inner[3]
    )


def _point_on_segment(
    px: float,
    py: float,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    eps: float = 1e-11,
) -> bool:
    dx, dy = x2 - x1, y2 - y1
    seg_len_sq = dx * dx + dy * dy
    if seg_len_sq == 0.0:
        return math.hypot(px - x1, py - y1) <= eps
    cross = (px - x1) * dy - (py - y1) * dx
    if abs(cross) > eps * math.sqrt(seg_len_sq):
        return False
    dot = (px - x1) * dx + (py - y1) * dy
    return -eps <= dot <= seg_len_sq + eps


def _point_on_ring_boundary(point: Point, ring: Sequence[Point]) -> bool:
    px, py = point
    for idx in range(len(ring) - 1):
        x1, y1 = ring[idx]
        x2, y2 = ring[idx + 1]
        if _point_on_segment(px, py, x1, y1, x2, y2):
            return True
    return False


def _point_in_ring(point: Point, ring: Sequence[Point]) -> bool:
    """Ray-casting point-in-polygon check (strictly inside)."""
    px, py = point
    inside = False
    for idx in range(len(ring) - 1):
        x1, y1 = ring[idx]
        x2, y2 = ring[idx + 1]
        if (y1 > py) != (y2 > py):
            x_intersect = (x2 - x1) * (py - y1) / (y2 - y1) + x1
            if px < x_intersect:
                inside = not inside
    return inside


def _pick_test_point(inner: Sequence[Point], outer: Sequence[Point]) -> Point | None:
    """Select a point from ``inner`` that does not touch ``outer``'s boundary."""
    for pt in inner[:-1]:
        if not _point_on_ring_boundary(pt, outer):
            return pt
    for idx in range(len(inner) - 1):
        x1, y1 = inner[idx]
        x2, y2 = inner[idx + 1]
        mid = ((x1 + x2) * 0.5, (y1 + y2) * 0.5)
        if not _point_on_ring_boundary(mid, outer):
            return mid
    return None


def _ring_inside_ring(inner: RingInfo, outer: RingInfo) -> bool:
    if abs(outer.area) <= abs(inner.area):
        return False
    if not _bbox_contains(outer.bbox, inner.bbox):
        return False
    probe = _pick_test_point(inner.points, outer.points)
    if probe is None:
        return False
    return _point_in_ring(probe, outer.points)


def _normalize_ring(points: Sequence[Point], *, want_ccw: bool, precision: int | None) -> list[list[float]]:
    ring = list(points)
    if ring[0] != ring[-1]:
        raise ValueError("Polygon ring is not closed.")
    area = _signed_area(ring)
    if area == 0.0:
        raise ValueError("Polygon ring has zero area.")
    is_ccw = area > 0.0
    if is_ccw != want_ccw:
        ring.reverse()
    if precision is None:
        return [[float(x), float(y)] for x, y in ring]
    coords = [[round(float(x), precision), round(float(y), precision)] for x, y in ring]
    if coords[0] != coords[-1]:
        coords[-1] = list(coords[0])
    return coords


def build_multipolygon_coordinates(
    xy_parts: Sequence[Sequence[Point]],
    *,
    district_name: str = "",
    precision: int | None = None,
) -> tuple[list[list[list[list[float]]]], ConversionStats]:
    """Group shapefile rings into RFC 7946 MultiPolygon coordinates preserving holes and islands.

    Uses containment depth (even depth = outer shell, odd depth = hole assigned to its
    smallest enclosing parent) rather than blindly trusting shapefile winding order.
    """
    if not xy_parts:
        raise ValueError(f"District {district_name!r} has no polygon parts.")

    rings: list[RingInfo] = []
    for idx, raw_part in enumerate(xy_parts):
        pts = [(float(x), float(y)) for x, y in raw_part]
        if len(pts) < 4:
            raise ValueError(f"District {district_name!r} part {idx} has fewer than 4 points.")
        if pts[0] != pts[-1]:
            raise ValueError(f"District {district_name!r} part {idx} is not closed.")
        if any(not math.isfinite(coord) for pt in pts for coord in pt):
            raise ValueError(f"District {district_name!r} part {idx} contains non-finite coordinates.")
        area = _signed_area(pts)
        if area == 0.0:
            raise ValueError(f"District {district_name!r} part {idx} has zero area.")
        rings.append(RingInfo(index=idx, points=pts, area=area, bbox=_bbox(pts)))

    # Immediate parent = smallest-area enclosing ring within the same district feature.
    parents: list[int | None] = [None] * len(rings)
    for child in rings:
        enclosing = [
            candidate
            for candidate in rings
            if candidate.index != child.index and _ring_inside_ring(child, candidate)
        ]
        if enclosing:
            enclosing.sort(key=lambda item: abs(item.area))
            parents[child.index] = enclosing[0].index

    depths: dict[int, int] = {}

    def depth_of(ring_idx: int) -> int:
        if ring_idx in depths:
            return depths[ring_idx]
        parent_idx = parents[ring_idx]
        depth = 0 if parent_idx is None else depth_of(parent_idx) + 1
        depths[ring_idx] = depth
        return depth

    warnings: list[str] = []
    outer_polygons: dict[int, list[list[list[float]]]] = {}
    outer_order: list[int] = []
    hole_count = 0

    for ring in rings:
        depth = depth_of(ring.index)
        is_hole = (depth % 2) == 1
        # In ESRI Shapefile spec, outer rings are CW (area < 0) and holes are CCW (area > 0).
        if not is_hole and ring.area > 0.0:
            warnings.append(
                f"{district_name} part {ring.index}: outer ring had CCW winding in source shapefile."
            )
        elif is_hole and ring.area < 0.0:
            warnings.append(
                f"{district_name} part {ring.index}: hole ring had CW winding in source shapefile."
            )

        if not is_hole:
            outer_coords = _normalize_ring(ring.points, want_ccw=True, precision=precision)
            outer_polygons[ring.index] = [outer_coords]
            outer_order.append(ring.index)

    for ring in rings:
        if (depth_of(ring.index) % 2) == 1:
            parent_idx = parents[ring.index]
            if parent_idx is None or parent_idx not in outer_polygons:
                raise ValueError(
                    f"District {district_name!r} hole ring {ring.index} has no valid enclosing outer ring."
                )
            hole_coords = _normalize_ring(ring.points, want_ccw=False, precision=precision)
            outer_polygons[parent_idx].append(hole_coords)
            hole_count += 1

    multipolygon = [outer_polygons[idx] for idx in outer_order]
    total_vertices = sum(len(ring.points) for ring in rings)
    stats = ConversionStats(
        outer_part_count=len(outer_order),
        hole_count=hole_count,
        total_rings=len(rings),
        total_vertices=total_vertices,
        winding_warnings=tuple(warnings),
    )
    return multipolygon, stats


def export_geojson(
    shapefile_path: Path = DEFAULT_SHAPEFILE,
    crosswalk_path: Path = DEFAULT_CROSSWALK,
    output_path: Path = DEFAULT_OUTPUT,
    *,
    precision: int | None = None,
) -> dict[str, object]:
    if not shapefile_path.is_file():
        raise FileNotFoundError(f"Shapefile not found: {shapefile_path}")
    if not crosswalk_path.is_file():
        raise FileNotFoundError(f"Crosswalk file not found: {crosswalk_path}")

    crosswalk_rows = load_crosswalk(crosswalk_path)
    expected_names = {row["standardized_name"] for row in crosswalk_rows}

    geo = load_geo_data(shapefile_path, crosswalk_path)
    if len(geo.features) != 41:
        raise ValueError(f"Expected 41 district features, got {len(geo.features)}.")
    if not all(feat.is_structurally_valid for feat in geo.features):
        invalid = [feat.standardized_district_name for feat in geo.features if not feat.is_structurally_valid]
        raise ValueError(f"Invalid shapefile geometries found: {invalid}")

    features_json: list[dict[str, object]] = []
    min_lon = min_lat = float("inf")
    max_lon = max_lat = float("-inf")
    total_outer_parts = 0
    total_holes = 0
    total_rings = 0
    total_input_parts = 0
    total_vertices = 0
    multipart_districts: list[str] = []
    hole_districts: list[str] = []
    all_warnings: list[str] = []
    seen_names: set[str] = set()

    for feature in sorted(geo.features, key=lambda f: f.standardized_district_name):
        name = feature.standardized_district_name
        if name in seen_names:
            raise ValueError(f"Duplicate standardized district name: {name!r}")
        seen_names.add(name)

        coords, stats = build_multipolygon_coordinates(
            feature.xy_parts,
            district_name=name,
            precision=precision,
        )
        total_input_parts += len(feature.xy_parts)
        total_rings += stats.total_rings
        total_outer_parts += stats.outer_part_count
        total_holes += stats.hole_count
        total_vertices += stats.total_vertices
        all_warnings.extend(stats.winding_warnings)

        if stats.outer_part_count > 1:
            multipart_districts.append(name)
        if stats.hole_count > 0:
            hole_districts.append(name)

        for poly in coords:
            for ring in poly:
                for lon, lat in ring:
                    if lon < min_lon:
                        min_lon = lon
                    if lon > max_lon:
                        max_lon = lon
                    if lat < min_lat:
                        min_lat = lat
                    if lat > max_lat:
                        max_lat = lat

        features_json.append(
            {
                "type": "Feature",
                "properties": {
                    "feature_id": feature.feature_id,
                    "district_name": name,
                    "original_gis_name": feature.original_district_name,
                    "outer_part_count": stats.outer_part_count,
                    "hole_count": stats.hole_count,
                },
                "geometry": {
                    "type": "MultiPolygon",
                    "coordinates": coords,
                },
            }
        )

    if seen_names != expected_names:
        missing = sorted(expected_names - seen_names)
        extra = sorted(seen_names - expected_names)
        raise ValueError(f"District name mismatch vs crosswalk. Missing={missing}, Extra={extra}")

    if total_rings != total_input_parts:
        raise ValueError(f"Ring preservation check failed: input={total_input_parts}, output={total_rings}")

    if not (68.0 <= min_lon < max_lon <= 80.0 and 22.0 <= min_lat < max_lat <= 32.0):
        raise ValueError(
            f"Unexpected Rajasthan geographic bounds: lon=[{min_lon}, {max_lon}], lat=[{min_lat}, {max_lat}]"
        )

    mean_lat = (min_lat + max_lat) * 0.5
    payload: dict[str, object] = {
        "type": "FeatureCollection",
        "metadata": {
            "source_shapefile": "data/geo/new_41_districts/Final_RJ_411_Districts_GCS_new.shp",
            "crosswalk": "data/reference/district_name_crosswalk.csv",
            "crs": "EPSG:4326 (GCS_WGS_1984)",
            "district_count": len(features_json),
            "outer_part_count": total_outer_parts,
            "hole_count": total_holes,
            "total_rings": total_rings,
            "total_vertices": total_vertices,
            "multipart_districts": multipart_districts,
            "hole_districts": hole_districts,
            "bounds": [min_lon, min_lat, max_lon, max_lat],
            "center": [(min_lon + max_lon) * 0.5, mean_lat],
            "lon_scale": math.cos(math.radians(mean_lat)),
            "precision": precision,
        },
        "features": features_json,
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    output_path.write_text(serialized, encoding="utf-8")

    return {
        "output_path": str(output_path),
        "bytes": len(serialized.encode("utf-8")),
        "district_count": len(features_json),
        "outer_part_count": total_outer_parts,
        "hole_count": total_holes,
        "total_rings": total_rings,
        "total_vertices": total_vertices,
        "multipart_districts": multipart_districts,
        "hole_districts": hole_districts,
        "bounds": [min_lon, min_lat, max_lon, max_lat],
        "winding_warnings": all_warnings,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Export 41-district Rajasthan shapefile to GeoJSON.")
    parser.add_argument("--shapefile", type=Path, default=DEFAULT_SHAPEFILE)
    parser.add_argument("--crosswalk", type=Path, default=DEFAULT_CROSSWALK)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--precision",
        type=int,
        default=None,
        help="Optional decimal rounding for lon/lat coordinates (default: preserve full precision).",
    )
    args = parser.parse_args()

    summary = export_geojson(
        shapefile_path=args.shapefile,
        crosswalk_path=args.crosswalk,
        output_path=args.output,
        precision=args.precision,
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
