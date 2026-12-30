from pathlib import Path
import argparse
import csv

import numpy as np
import rasterio
import matplotlib
matplotlib.use('Agg')
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

plt.rcParams["font.family"] = "Times New Roman"
plt.rcParams["font.serif"] = ["Times New Roman"]
plt.rcParams["mathtext.fontset"] = "custom"
plt.rcParams["mathtext.rm"] = "Times New Roman"
plt.rcParams["mathtext.it"] = "Times New Roman:italic"
plt.rcParams["mathtext.bf"] = "Times New Roman:bold"
from matplotlib.patches import Rectangle


# ---------------------------------------------------------
# CONFIGURATION
# ---------------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parent.parent

DISTRICT_RASTER_ROOT = Path(
    r"C:\GitHub\Rajasthan-LULC\Output\02_District_Clips"
)

OUTPUT_FOLDER = (
    PROJECT_ROOT / "outputs" / "lulc_transition_matrix_utm43n"
)

PIXEL_AREA_KM2 = 0.003136
EXPECTED_CRS = "EPSG:32643"
EXPECTED_RESOLUTION = 56.0

CLASSES = {
    1: {"name": "Built-up", "color": "#FF1A1A"},
    2: {"name": "Agriculture", "color": "#FFF44F"},
    3: {"name": "Forest", "color": "#00A83B"},
    4: {"name": "Grassland", "color": "#A8FF3E"},
    5: {"name": "Wasteland", "color": "#FF2DAA"},
    6: {"name": "Waterbody", "color": "#00BFFF"},
}

NO_CHANGE_COLOR = "#BDBDBD"

# Original source code -> final six-class code.
RECLASSIFICATION = {
    1: 1,
    2: 2,
    3: 2,
    4: 2,
    5: 2,
    6: 2,
    7: 2,
    13: 2,
    9: 3,
    10: 3,
    12: 4,
    14: 5,
    15: 5,
    16: 6,
    17: 6,
}

# Lookup table for fast raster reclassification.
RECLASS_LUT = np.zeros(256, dtype=np.uint8)

for source_code, target_code in RECLASSIFICATION.items():
    RECLASS_LUT[source_code] = target_code


# ---------------------------------------------------------
# DISTRICT PAIR DISCOVERY
# ---------------------------------------------------------

def discover_district_pairs(
    start_year,
    end_year,
    district_raster_root=None,
    district_name=None,
):

    raster_root = Path(district_raster_root) if district_raster_root else DISTRICT_RASTER_ROOT
    start_folder = raster_root / start_year
    end_folder = raster_root / end_year

    if not start_folder.is_dir():
        raise FileNotFoundError(start_folder)

    if not end_folder.is_dir():
        raise FileNotFoundError(end_folder)

    def build_index(folder, year):
        result = {}

        for path in sorted(folder.glob("*.tif")):
            key = path.name.replace(
                f"_{year}_UTM43N.tif",
                "_YEAR_UTM43N.tif"
            )

            if key in result:
                raise ValueError(f"Duplicate district raster key: {key}")

            result[key] = path

        return result

    start_files = build_index(start_folder, start_year)
    end_files = build_index(end_folder, end_year)

    missing_end = sorted(set(start_files) - set(end_files))
    missing_start = sorted(set(end_files) - set(start_files))

    if missing_end or missing_start:
        raise ValueError(
            "District pair mismatch.\n"
            f"Missing ending-year files: {missing_end}\n"
            f"Missing starting-year files: {missing_start}"
        )

    pairs = [
        (key, start_files[key], end_files[key])
        for key in sorted(start_files)
    ]

    if district_name:
        special_stems = {
            "Banswara": "Banswara_Banswara_Banswara_Banswara",
        }
        district_stem = special_stems.get(
            district_name,
            district_name.replace("-", "_").replace(" ", "_"),
        )
        expected_key = f"{district_stem}_YEAR_UTM43N.tif"
        pairs = [pair for pair in pairs if pair[0] == expected_key]

        if len(pairs) != 1:
            raise ValueError(
                f"Could not find exactly one raster pair for "
                f"'{district_name}'. Found {len(pairs)}."
            )
    elif len(pairs) != 41:
        raise ValueError(
            f"Expected 41 district pairs, found {len(pairs)}."
        )

    return pairs

# ---------------------------------------------------------
# RASTER RECLASSIFICATION
# ---------------------------------------------------------

def reclassify(data):
    return RECLASS_LUT[data]


# ---------------------------------------------------------
# TRANSITION CALCULATION
# ---------------------------------------------------------

def calculate_transition_matrix(
    start_year,
    end_year,
    district_raster_root=None,
    district_name=None,
):

    pairs = discover_district_pairs(
        start_year,
        end_year,
        district_raster_root,
        district_name=district_name,
    )

    pixel_counts = np.zeros((6, 6), dtype=np.int64)

    start_class_counts = np.zeros(6, dtype=np.int64)
    end_class_counts = np.zeros(6, dtype=np.int64)

    common_pixels = 0
    start_only_pixels = 0
    end_only_pixels = 0
    neither_valid_pixels = 0

    print("\nDISTRICT PAIR VALIDATION")
    print("=" * 55)
    print("Starting year:", start_year)
    print("Ending year:", end_year)
    print("District pairs:", len(pairs))

    for district_index, (key, start_path, end_path) in enumerate(
        pairs, start=1
    ):

        print(
            f"[{district_index:02d}/{len(pairs):02d}] "
            f"Processing {start_path.name}"
        )

        with rasterio.open(start_path) as start_src, \
             rasterio.open(end_path) as end_src:

            # Verify paired raster grids.
            if start_src.crs != end_src.crs:
                raise ValueError(
                    f"CRS mismatch: {start_path.name}"
                )

            if (
                start_src.width != end_src.width
                or start_src.height != end_src.height
                or start_src.transform != end_src.transform
            ):
                raise ValueError(
                    f"Grid mismatch: {start_path.name}"
                )

            if start_src.crs.to_string() != EXPECTED_CRS:
                raise ValueError(
                    f"Unexpected CRS in {start_path.name}: "
                    f"{start_src.crs}"
                )

            if (
                abs(start_src.transform.a) != EXPECTED_RESOLUTION
                or abs(start_src.transform.e) != EXPECTED_RESOLUTION
            ):
                raise ValueError(
                    f"Unexpected resolution in {start_path.name}: "
                    f"{start_src.res}"
                )

            pixel_area = abs(
                start_src.transform.a * start_src.transform.e
                - start_src.transform.b * start_src.transform.d
            )

            if not np.isclose(pixel_area, 3136.0):
                raise ValueError(
                    f"Unexpected pixel area in {start_path.name}: "
                    f"{pixel_area}"
                )

            total_blocks = sum(
                1 for _ in start_src.block_windows(1)
            )

            processed_blocks = 0

            for _, window in start_src.block_windows(1):

                start_raw = start_src.read(
                    1, window=window
                )

                end_raw = end_src.read(
                    1, window=window
                )

                start_data = reclassify(start_raw)
                end_data = reclassify(end_raw)

                start_valid = (
                    (start_data >= 1)
                    & (start_data <= 6)
                )

                end_valid = (
                    (end_data >= 1)
                    & (end_data <= 6)
                )

                common_valid = start_valid & end_valid

                start_only = start_valid & ~end_valid
                end_only = end_valid & ~start_valid
                neither = ~start_valid & ~end_valid

                # Independent classified totals for both years.
                start_class_counts += np.bincount(
                    start_data[start_valid],
                    minlength=7
                )[1:7]

                end_class_counts += np.bincount(
                    end_data[end_valid],
                    minlength=7
                )[1:7]

                common_pixels += int(common_valid.sum())
                start_only_pixels += int(start_only.sum())
                end_only_pixels += int(end_only.sum())
                neither_valid_pixels += int(neither.sum())

                if np.any(common_valid):

                    from_classes = (
                        start_data[common_valid].astype(np.int16) - 1
                    )

                    to_classes = (
                        end_data[common_valid].astype(np.int16) - 1
                    )

                    codes = from_classes * 6 + to_classes

                    pixel_counts += np.bincount(
                        codes,
                        minlength=36
                    ).reshape(6, 6)

                processed_blocks += 1

    area_matrix = pixel_counts.astype(np.float64) * PIXEL_AREA_KM2

    statistics = {
        "district_count": len(pairs),
        "start_class_counts": start_class_counts,
        "end_class_counts": end_class_counts,
        "common_pixels": common_pixels,
        "start_only_pixels": start_only_pixels,
        "end_only_pixels": end_only_pixels,
        "neither_valid_pixels": neither_valid_pixels,
    }

    return pixel_counts, area_matrix, statistics


# ---------------------------------------------------------
# CSV EXPORT
# ---------------------------------------------------------

def export_csv(start_year, end_year, pixel_counts, area_matrix):

    output_path = (
        OUTPUT_FOLDER
        / f"transition_matrix_{start_year}_{end_year}.csv"
    )

    with open(
        output_path,
        "w",
        newline="",
        encoding="utf-8-sig"
    ) as file:

        writer = csv.writer(file)

        writer.writerow([
            "From_Class",
            "To_Class",
            "From_Code",
            "To_Code",
            "Transition_Type",
            "Pixel_Count",
            "Area_km2",
        ])

        for from_code in range(1, 7):

            for to_code in range(1, 7):

                writer.writerow([
                    CLASSES[from_code]["name"],
                    CLASSES[to_code]["name"],
                    from_code,
                    to_code,
                    "No Change" if from_code == to_code else "Changed",
                    int(pixel_counts[from_code - 1, to_code - 1]),
                    f"{area_matrix[from_code - 1, to_code - 1]:.6f}",
                ])

    print("\nCSV saved:", output_path)


# ---------------------------------------------------------
# SUMMARY EXPORT
# ---------------------------------------------------------

def export_summary(
    start_year,
    end_year,
    pixel_counts,
    area_matrix,
    statistics,
):

    total_pixels = int(pixel_counts.sum())
    unchanged_pixels = int(np.trace(pixel_counts))
    changed_pixels = total_pixels - unchanged_pixels

    total_area = float(area_matrix.sum())
    unchanged_area = float(np.trace(area_matrix))
    changed_area = total_area - unchanged_area

    output_path = (
        OUTPUT_FOLDER
        / f"transition_summary_{start_year}_{end_year}.txt"
    )

    with open(output_path, "w", encoding="utf-8") as file:

        file.write("RAJASTHAN LULC TRANSITION SUMMARY\n")
        file.write("=" * 48 + "\n\n")

        file.write(f"Starting year: {start_year}\n")
        file.write(f"Ending year:   {end_year}\n")
        file.write(f"District pairs: {statistics['district_count']}\n\n")

        file.write("INDEPENDENT CLASSIFIED AREA TOTALS\n")
        file.write("-" * 42 + "\n")

        file.write(
            f"Starting-year classified pixels: "
            f"{int(statistics['start_class_counts'].sum()):,}\n"
        )

        file.write(
            f"Starting-year classified area: "
            f"{statistics['start_class_counts'].sum() * PIXEL_AREA_KM2:,.6f} km2\n"
        )

        file.write(
            f"Ending-year classified pixels: "
            f"{int(statistics['end_class_counts'].sum()):,}\n"
        )

        file.write(
            f"Ending-year classified area: "
            f"{statistics['end_class_counts'].sum() * PIXEL_AREA_KM2:,.6f} km2\n\n"
        )

        file.write("COMMON COMPARISON AREA\n")
        file.write("-" * 42 + "\n")

        file.write(f"Common valid pixels: {total_pixels:,}\n")
        file.write(f"Starting valid, ending invalid: {statistics['start_only_pixels']:,}\n")
        file.write(f"Ending valid, starting invalid: {statistics['end_only_pixels']:,}\n")
        file.write(f"Invalid in both years: {statistics['neither_valid_pixels']:,}\n\n")

        file.write(f"Total comparison area: {total_area:,.6f} km2\n")
        file.write(f"Unchanged pixels: {unchanged_pixels:,}\n")
        file.write(f"Changed pixels: {changed_pixels:,}\n")
        file.write(f"Unchanged area: {unchanged_area:,.6f} km2\n")
        file.write(f"Changed area: {changed_area:,.6f} km2\n")

        if total_area > 0:
            file.write(
                f"Unchanged percentage: "
                f"{unchanged_area / total_area * 100:.2f}%\n"
            )
            file.write(
                f"Changed percentage: "
                f"{changed_area / total_area * 100:.2f}%\n"
            )

        file.write("\nCLASS VALIDATION\n")
        file.write("-" * 42 + "\n")

        for index in range(6):
            name = CLASSES[index + 1]["name"]

            file.write(
                f"{name}: "
                f"start={statistics['start_class_counts'][index]:,}, "
                f"end={statistics['end_class_counts'][index]:,}\n"
            )

    print("Summary saved:", output_path)


# ---------------------------------------------------------
# MATRIX CHART
# ---------------------------------------------------------

def generate_chart(
    start_year,
    end_year,
    area_matrix,
    output_path=None,
    region_label="Rajasthan",
):

    plt.rcParams['font.family'] = 'Segoe UI'

    output_path = Path(output_path) if output_path else (
        OUTPUT_FOLDER / f"transition_matrix_{start_year}_{end_year}.png"
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)

    class_names = [
        CLASSES[i]["name"] for i in range(1, 7)
    ]

    class_colors = [
        CLASSES[i]["color"] for i in range(1, 7)
    ]

    year_labels = {
        "0506": "2005-06", "0607": "2006-07",
        "0708": "2007-08", "0809": "2008-09",
        "0910": "2009-10", "1011": "2010-11",
        "1112": "2011-12", "1213": "2012-13",
        "1314": "2013-14", "1415": "2014-15",
        "1516": "2015-16", "1617": "2016-17",
        "1718": "2017-18", "1819": "2018-19",
        "2021": "2020-21", "2122": "2021-22",
        "2223": "2022-23", "2324": "2023-24",
    }

    start_label = year_labels.get(start_year, start_year)
    end_label = year_labels.get(end_year, end_year)

    row_totals = area_matrix.sum(axis=1)
    column_totals = area_matrix.sum(axis=0)
    grand_total = area_matrix.sum()

    display_matrix = np.zeros((7, 7), dtype=float)
    display_matrix[:6, :6] = area_matrix
    display_matrix[:6, 6] = row_totals
    display_matrix[6, :6] = column_totals
    display_matrix[6, 6] = grand_total

    fig, ax = plt.subplots(
        figsize=(16, 10.5),
        facecolor="white"
    )

    ax.set_facecolor("white")

    # Draw transition table
    for row in range(7):
        for col in range(7):

            if row == col or row == 6 or col == 6:
                cell_color = NO_CHANGE_COLOR
            else:
                cell_color = class_colors[col]

            ax.add_patch(
                Rectangle(
                    (col, row),
                    1,
                    1,
                    facecolor=cell_color,
                    edgecolor="#555555",
                    linewidth=1.0,
                )
            )

            value = display_matrix[row, col]

            red = int(cell_color[1:3], 16)
            green = int(cell_color[3:5], 16)
            blue = int(cell_color[5:7], 16)

            luminance = (
                0.299 * red
                + 0.587 * green
                + 0.114 * blue
            )

            text_color = "#000000"

            ax.text(
                col + 0.5,
                row + 0.5,
                f"{value:,.2f}",
                ha="center",
                va="center",
                fontsize=12,
                fontweight="bold",
                color=text_color,
            )

    ax.set_xlim(0, 7)
    ax.set_ylim(7, 0)
    ax.set_aspect("equal")

    labels = class_names + ["Total"]

    ax.set_xticks(np.arange(7) + 0.5)
    ax.set_yticks(np.arange(7) + 0.5)

    ax.set_xticklabels(
        labels,
        fontsize=13,
        fontweight="bold",
        rotation=35,
        ha="right",
    )

    ax.set_yticklabels(
        labels,
        fontsize=13,
        fontweight="bold",
    )

    ax.tick_params(axis="both", length=0, pad=9)

    for tick_label in ax.get_xticklabels() + ax.get_yticklabels():
        if tick_label.get_text() == "Total":
            tick_label.set_fontsize(15)

    for spine in ax.spines.values():
        spine.set_visible(False)

    # Column heading
    ax.text(
        3.5,
        -0.72,
        f"To ({end_label})\nArea (km$^2$)",
        ha="center",
        va="center",
        fontsize=12,
        fontweight="bold",
    )

    # Row heading
    ax.text(
        -1.45,
        3.5,
        f"From ({start_label})\nArea (km$^2$)",
        ha="center",
        va="center",
        rotation=90,
        fontsize=12,
        fontweight="bold",
    )

    fig.suptitle(
        region_label,
        fontsize=22,
        fontweight="bold",
        y=0.96,
    )

    # Legend
    legend_items = [
        Rectangle(
            (0, 0),
            1,
            1,
            facecolor=NO_CHANGE_COLOR,
            edgecolor="#555555",
            label="No Change",
        )
    ]

    for name, color in zip(class_names, class_colors):
        legend_items.append(
            Rectangle(
                (0, 0),
                1,
                1,
                facecolor=color,
                edgecolor="#555555",
                label=name,
            )
        )

    fig.legend(
        handles=legend_items,
        title="Legend",
        loc="center left",
        bbox_to_anchor=(0.73, 0.55),
        frameon=False,
        fontsize=12,
        title_fontsize=15,
        labelspacing=1.5,
        handlelength=2.8,
        handleheight=1.5,
    )

    fig.subplots_adjust(
        left=0.27,
        right=0.72,
        top=0.83,
        bottom=0.20,
    )

    fig.savefig(
        output_path,
        dpi=300,
        bbox_inches="tight",
        facecolor="white",
    )

    plt.close(fig)

    print("Chart saved:", output_path)

# ---------------------------------------------------------
# MAIN
# ---------------------------------------------------------

def main():

    parser = argparse.ArgumentParser(
        description=(
            "Generate a six-class LULC transition matrix "
            "from original UTM43N district clips."
        )
    )

    parser.add_argument(
        "--start",
        default="0506",
        help="Starting year code, e.g. 0506",
    )

    parser.add_argument(
        "--end",
        default="2324",
        help="Ending year code, e.g. 2324",
    )

    args = parser.parse_args()

    start_year = args.start
    end_year = args.end

    OUTPUT_FOLDER.mkdir(
        parents=True,
        exist_ok=True
    )

    print("\nRAJASTHAN LULC TRANSITION MATRIX")
    print("=" * 55)
    print("Source: Original UTM43N district clips")
    print("CRS:", EXPECTED_CRS)
    print("Pixel size: 56 m x 56 m")
    print("Pixel area:", PIXEL_AREA_KM2, "km2")
    print("Starting year:", start_year)
    print("Ending year:", end_year)

    pixel_counts, area_matrix, statistics = (
        calculate_transition_matrix(
            start_year,
            end_year
        )
    )

    if pixel_counts.sum() == 0:
        raise ValueError(
            "No common valid comparison pixels were found."
        )

    if int(pixel_counts.sum()) != statistics["common_pixels"]:
        raise RuntimeError(
            "Transition matrix total does not match common valid pixels."
        )

    if not np.isclose(
        area_matrix.sum(),
        pixel_counts.sum() * PIXEL_AREA_KM2
    ):
        raise RuntimeError(
            "Area validation failed."
        )

    print("\n--- FINAL VALIDATION ---")

    print(
        "Starting-year classified pixels:",
        f"{statistics['start_class_counts'].sum():,}"
    )

    print(
        "Ending-year classified pixels:",
        f"{statistics['end_class_counts'].sum():,}"
    )

    print(
        "Common comparison pixels:",
        f"{pixel_counts.sum():,}"
    )

    print(
        "Common comparison area:",
        f"{area_matrix.sum():,.6f} km2"
    )

    print(
        "Unchanged area:",
        f"{np.trace(area_matrix):,.6f} km2"
    )

    print(
        "Changed area:",
        f"{area_matrix.sum() - np.trace(area_matrix):,.6f} km2"
    )

    generate_chart(
        start_year,
        end_year,
        area_matrix
    )

    print("\n" + "=" * 55)
    print("PROCESS COMPLETED SUCCESSFULLY")
    print("Output folder:", OUTPUT_FOLDER)
    print("=" * 55)


if __name__ == "__main__":
    main()








