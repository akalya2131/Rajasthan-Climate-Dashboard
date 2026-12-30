from pathlib import Path
from threading import Lock
from urllib.parse import urlencode
import re

import numpy as np

from scripts.generate_lulc_transition_matrix import (
    PIXEL_AREA_KM2,
    calculate_transition_matrix,
    generate_chart,
)

from app.services.lulc_service import (
    EXPECTED_YEAR_CODES,
    YEAR_LABELS,
    load_district_assets,
)

TRANSITION_LOCK = Lock()

DEFAULT_SOURCE_ROOT = Path(
    r"C:\GitHub\Rajasthan-LULC\Output\02_District_Clips"
)


def generate_transition_matrix(
    project_root,
    start_year,
    end_year,
    district_raster_root=None,
    district_name=None,
):
    """Generate a validated statewide or district-level transition matrix."""

    if start_year not in EXPECTED_YEAR_CODES:
        raise ValueError("Invalid starting year.")

    if end_year not in EXPECTED_YEAR_CODES:
        raise ValueError("Invalid ending year.")

    if EXPECTED_YEAR_CODES.index(start_year) >= EXPECTED_YEAR_CODES.index(end_year):
        raise ValueError("Ending year must be later than starting year.")

    project_root = Path(project_root).resolve()

    if district_name in ("", "all", "Rajasthan (All Districts)"):
        district_name = None

    if district_name is not None:
        _, district_registry = load_district_assets(project_root)

        if district_name not in district_registry:
            raise ValueError("Invalid district selection.")

    source_root = Path(
        district_raster_root or DEFAULT_SOURCE_ROOT
    ).resolve()

    safe_slug = (
        re.sub(r"[^a-z0-9]+", "_", district_name.lower()).strip("_")
        if district_name else None
    )

    output_filename = (
        f"transition_matrix_{start_year}_{end_year}"
        f"{'_' + safe_slug if safe_slug else ''}.png"
    )

    output_path = (
        project_root
        / "outputs"
        / "lulc_transition_matrix_utm43n"
        / output_filename
    )

    if not source_root.is_dir():
        raise FileNotFoundError(
            f"Transition source directory not found: {source_root}"
        )

    with TRANSITION_LOCK:
        pixel_counts, area_matrix, statistics = (
            calculate_transition_matrix(
                start_year,
                end_year,
                district_raster_root=source_root,
                district_name=district_name,
            )
        )

        common_pixels = int(statistics["common_pixels"])

        if common_pixels <= 0:
            raise ValueError(
                "No common classified pixels found for comparison."
            )

        if int(pixel_counts.sum()) != common_pixels:
            raise ValueError(
                "Transition pixel count validation failed."
            )

        expected_area = common_pixels * PIXEL_AREA_KM2

        if not np.isclose(
            float(area_matrix.sum()),
            expected_area,
            rtol=0,
            atol=1e-8,
        ):
            raise ValueError(
                "Transition area validation failed."
            )

        unchanged_area = float(np.trace(area_matrix))
        comparison_area = float(area_matrix.sum())
        changed_area = comparison_area - unchanged_area

        generate_chart(
            start_year,
            end_year,
            area_matrix,
            output_path=output_path,
            region_label=district_name or "Rajasthan",
        )

    image_url = (
        f"/lulc/api/transition-matrix/image/"
        f"{start_year}/{end_year}"
    )

    if district_name:
        image_url += "?" + urlencode({"district": district_name})

    return {
        "start_year": start_year,
        "end_year": end_year,
        "start_label": YEAR_LABELS[start_year],
        "end_label": YEAR_LABELS[end_year],
        "district_name": district_name or "Rajasthan (All Districts)",
        "district_count": int(statistics["district_count"]),
        "common_pixels": common_pixels,
        "comparison_area_km2": comparison_area,
        "unchanged_area_km2": unchanged_area,
        "changed_area_km2": changed_area,
        "start_classified_pixels": int(
            np.sum(statistics["start_class_counts"])
        ),
        "end_classified_pixels": int(
            np.sum(statistics["end_class_counts"])
        ),
        "image_url": image_url,
    }
