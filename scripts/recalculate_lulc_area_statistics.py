import csv
import json
import re
from pathlib import Path
from collections import Counter

import numpy as np
import rasterio
from rasterio.features import geometry_mask
from rasterio.warp import transform_geom

PROJECT = Path(__file__).resolve().parents[1]
RASTER_ROOT = Path(r"C:\GitHub\Rajasthan-LULC\Output\03_Reclassified")
GEOJSON_PATH = PROJECT / "modules/lulc/data/geojson/rajasthan_41_districts.geojson"
SOURCE_CSV = PROJECT / "modules/lulc/data/statistics/district_class_area_wide.csv"
PREVIEW_CSV = PROJECT / "modules/lulc/data/statistics/district_class_area_wide_preview.csv"

PIXEL_AREA = 0.003136
CLASSES = {
    1: "built_up",
    2: "agriculture",
    3: "forest",
    4: "grassland",
    5: "wasteland",
    6: "waterbody",
}

def normalise(name):
    return re.sub(r"[^a-z0-9]", "", name.lower())

with GEOJSON_PATH.open(encoding="utf-8") as f:
    geojson = json.load(f)

features = {
    normalise(feature["properties"]["district_name"]): feature
    for feature in geojson["features"]
}

with SOURCE_CSV.open(newline="", encoding="utf-8-sig") as f:
    reader = csv.DictReader(f)
    fieldnames = reader.fieldnames
    rows = list(reader)

records = {
    (row["year_code"], normalise(row["district_name"])): row
    for row in rows
}

if len(features) != 41:
    raise RuntimeError(f"Expected 41 district features; found {len(features)}.")

if len(rows) != 738 or len(records) != 738:
    raise RuntimeError(
        f"Expected 738 unique CSV records; found {len(rows)} rows "
        f"and {len(records)} unique records."
    )

required_fields = {
    "year_code", "district_name",
    "built_up_count", "built_up_area_km2",
    "agriculture_count", "agriculture_area_km2",
    "forest_count", "forest_area_km2",
    "grassland_count", "grassland_area_km2",
    "wasteland_count", "wasteland_area_km2",
    "waterbody_count", "waterbody_area_km2",
    "total_classified_pixels", "total_classified_area_km2",
    "valid_zero_pixels", "nodata_pixels", "total_pixels",
}

missing = required_fields - set(fieldnames or [])
if missing:
    raise RuntimeError(f"CSV is missing required columns: {sorted(missing)}")

checked = 0
year_totals = {}
unexpected_values = Counter()
seen_records = set()

for year_dir in sorted(p for p in RASTER_ROOT.iterdir() if p.is_dir()):
    year = year_dir.name
    suffix = f"_{year}_Reclass_UTM43N.tif"

    for raster_path in sorted(year_dir.glob("*.tif")):
        if not raster_path.name.endswith(suffix):
            raise RuntimeError(f"Unexpected raster filename: {raster_path.name}")

        district = raster_path.name[:-len(suffix)]
        key = (year, normalise(district))

        if key in seen_records:
            raise RuntimeError(f"Duplicate raster record: {district}, {year}")

        feature = features.get(key[1])
        row = records.get(key)

        if feature is None or row is None:
            raise RuntimeError(f"District or CSV record not found: {district}, {year}")

        with rasterio.open(raster_path) as src:
            if src.nodata is None:
                raise RuntimeError(f"NoData metadata missing: {raster_path}")

            geometry = transform_geom(
                "OGC:CRS84",
                src.crs,
                feature["geometry"]
            )

            inside = geometry_mask(
                [geometry],
                out_shape=(src.height, src.width),
                transform=src.transform,
                invert=True,
                all_touched=False
            )

            values = src.read(1)[inside]
            unique, counts = np.unique(values, return_counts=True)
            counts_by_value = {
                int(value): int(count)
                for value, count in zip(unique, counts)
            }

            nodata_value = int(src.nodata)
            nodata_count = counts_by_value.get(nodata_value, 0)

            valid_zero_count = (
                counts_by_value.get(0, 0)
                if nodata_value != 0 else 0
            )

            class_counts = {
                code: counts_by_value.get(code, 0)
                for code in CLASSES
            }

            allowed = set(CLASSES) | {nodata_value}
            if nodata_value != 0:
                allowed.add(0)

            unexpected = {
                value: count
                for value, count in counts_by_value.items()
                if value not in allowed
            }

            if unexpected:
                unexpected_values.update(unexpected)
                raise RuntimeError(
                    f"Unexpected values inside {district} {year}: {unexpected}"
                )

            inside_count = int(values.size)
            classified_count = sum(class_counts.values())

            if classified_count + nodata_count + valid_zero_count != inside_count:
                raise RuntimeError(
                    f"Pixel count mismatch for {district} {year}: "
                    f"classified={classified_count}, nodata={nodata_count}, "
                    f"valid_zero={valid_zero_count}, inside={inside_count}"
                )

            for code, class_name in CLASSES.items():
                count = class_counts[code]
                row[f"{class_name}_count"] = count
                row[f"{class_name}_area_km2"] = f"{count * PIXEL_AREA:.6f}"

            row["total_classified_pixels"] = classified_count
            row["total_classified_area_km2"] = (
                f"{classified_count * PIXEL_AREA:.6f}"
            )
            row["valid_zero_pixels"] = valid_zero_count
            row["nodata_pixels"] = nodata_count
            row["total_pixels"] = inside_count

            seen_records.add(key)
            checked += 1

            totals = year_totals.setdefault(
                year,
                {
                    "inside": 0,
                    "classified": 0,
                    "nodata": 0,
                    "valid_zero": 0,
                }
            )
            totals["inside"] += inside_count
            totals["classified"] += classified_count
            totals["nodata"] += nodata_count
            totals["valid_zero"] += valid_zero_count

if checked != 738 or len(seen_records) != 738:
    raise RuntimeError(
        f"Expected 738 raster records; successfully checked {checked}."
    )

if seen_records != set(records):
    missing = set(records) - seen_records
    raise RuntimeError(f"CSV records without matching rasters: {sorted(missing)[:10]}")

for year, totals in sorted(year_totals.items()):
    accounted = (
        totals["classified"]
        + totals["nodata"]
        + totals["valid_zero"]
    )
    if accounted != totals["inside"]:
        raise RuntimeError(f"Final year total mismatch: {year}")

with PREVIEW_CSV.open("w", newline="", encoding="utf-8-sig") as f:
    writer = csv.DictWriter(f, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows(rows)

print("\n--- PREVIEW GENERATED ---")
print("Rasters processed:", checked)
print("Districts:", len(features))
print("CSV records updated:", len(rows))
print("Output:", PREVIEW_CSV)

print("\n--- YEAR TOTALS ---")
for year, totals in sorted(year_totals.items()):
    print(
        f"{year}: inside={totals['inside']:,}, "
        f"classified={totals['classified']:,}, "
        f"nodata={totals['nodata']:,}, "
        f"valid_zero={totals['valid_zero']:,}"
    )

print("\nAll pixel-count validations passed.")
print("Original CSV was not modified.")
