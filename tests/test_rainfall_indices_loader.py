from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from app.services.geo_loader import load_crosswalk
from app.services.rainfall_indices import INDEX_NAMES
from app.services.rainfall_indices_loader import (
    EXPECTED_YEARS,
    load_rainfall_indices,
    load_rainfall_indices_from_paths,
    query_rainfall_indices,
)


ROOT = Path(__file__).resolve().parents[1]
PROCESSED_WORKBOOK = ROOT / "data" / "processed" / "Rajasthan_Rainfall_Indices_1951_2025.xlsx"
CROSSWALK = ROOT / "data" / "reference" / "district_name_crosswalk.csv"


def _write_test_workbook(path: Path, overrides: dict[str, pd.DataFrame] | None = None) -> list[str]:
    districts = [row["standardized_name"] for row in load_crosswalk(CROSSWALK)]
    years = list(EXPECTED_YEARS)
    base_data = {"Year": years}
    for idx, district in enumerate(districts):
        base_data[district] = [float(idx + 1) for _ in years]
    base_frame = pd.DataFrame(base_data)

    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        for index_code in INDEX_NAMES:
            frame = overrides[index_code] if overrides and index_code in overrides else base_frame
            frame.to_excel(writer, sheet_name=index_code, index=False)
    return districts


def test_processed_workbook_loads_and_caches():
    load_rainfall_indices.cache_clear()
    first = load_rainfall_indices(str(ROOT))
    second = load_rainfall_indices(str(ROOT))

    assert first is second
    assert load_rainfall_indices.cache_info().hits >= 1
    assert first.years == EXPECTED_YEARS
    assert len(first.districts) == 41
    assert set(first.tables) == set(INDEX_NAMES)
    assert "Jodhpur" in first.districts
    assert "Jodhpur " not in first.districts


def test_all_thirteen_indices_queryable_from_processed_workbook():
    dataset = load_rainfall_indices(str(ROOT))
    expected_units = {
        "PRCP": "mm",
        "Rx1day": "mm",
        "Rx3day": "mm",
        "Rx5day": "mm",
        "RD": "days",
        "SDII": "mm/day",
        "Rheavy": "days",
        "Rmod": "days",
        "Rlight": "days",
        "R95p": "mm",
        "R99p": "mm",
        "CWD": "days",
        "CDD": "days",
    }
    for index_code in INDEX_NAMES:
        result = query_rainfall_indices(dataset, index_code, 1951, 2025)
        assert result["index"] == index_code
        assert result["unit"] == expected_units[index_code]
        assert result["unit_confirmed"] is False
        assert result["selected_years"] == 75
        assert result["total_dataset_years"] == 75
        assert result["aggregation"] == "arithmetic_mean"
        assert len(result["districts"]) == 41
        assert set(result["values"]) == set(dataset.districts)
        assert set(result["valid_counts"]) == set(dataset.districts)

    range_5 = query_rainfall_indices(dataset, "PRCP", 2001, 2005)
    assert range_5["selected_years"] == 5
    assert range_5["total_dataset_years"] == 75

    range_1 = query_rainfall_indices(dataset, "PRCP", 2010, 2010)
    assert range_1["selected_years"] == 1
    assert range_1["total_dataset_years"] == 75


def test_arithmetic_mean_single_year_missing_values_and_time_series(tmp_path):
    wb_path = tmp_path / "indices.xlsx"
    districts = [row["standardized_name"] for row in load_crosswalk(CROSSWALK)]
    sdii_frame = pd.DataFrame({"Year": list(EXPECTED_YEARS)})
    for district in districts:
        sdii_frame[district] = 5.0
    # Ajmer 1951=10.0, 1952=NaN, 1953=20.0 -> mean=15.0, valid_counts=2
    sdii_frame.loc[sdii_frame["Year"] == 1951, "Ajmer"] = 10.0
    sdii_frame.loc[sdii_frame["Year"] == 1952, "Ajmer"] = np.nan
    sdii_frame.loc[sdii_frame["Year"] == 1953, "Ajmer"] = 20.0
    # Barmer all NaN in 1951-1953 -> None (null), valid_counts=0
    sdii_frame.loc[sdii_frame["Year"].isin([1951, 1952, 1953]), "Barmer"] = np.nan

    _write_test_workbook(wb_path, overrides={"SDII": sdii_frame})
    dataset = load_rainfall_indices_from_paths(wb_path, CROSSWALK)

    range_result = query_rainfall_indices(dataset, "SDII", 1951, 1953, district="Ajmer")
    assert range_result["values"]["Ajmer"] == pytest.approx(15.0)
    assert range_result["valid_counts"]["Ajmer"] == 2
    assert range_result["values"]["Barmer"] is None
    assert range_result["valid_counts"]["Barmer"] == 0
    assert range_result["time_series"] == [
        {"year": 1951, "value": 10.0},
        {"year": 1952, "value": None},
        {"year": 1953, "value": 20.0},
    ]

    single_year = query_rainfall_indices(dataset, "SDII", 1951, 1951)
    assert single_year["values"]["Ajmer"] == pytest.approx(10.0)
    assert single_year["valid_counts"]["Ajmer"] == 1
    assert single_year["values"]["Barmer"] is None
    assert single_year["valid_counts"]["Barmer"] == 0
    assert single_year["time_series"] is None


def test_rejects_invalid_index_years_range_and_district():
    dataset = load_rainfall_indices(str(ROOT))
    with pytest.raises(ValueError, match="Unsupported rainfall index"):
        query_rainfall_indices(dataset, "TEMP", 1951, 2025)
    with pytest.raises(ValueError, match="1951-2025"):
        query_rainfall_indices(dataset, "PRCP", 1950, 2025)
    with pytest.raises(ValueError, match="1951-2025"):
        query_rainfall_indices(dataset, "PRCP", 1951, 2026)
    with pytest.raises(ValueError, match="less than or equal"):
        query_rainfall_indices(dataset, "PRCP", 2000, 1990)
    with pytest.raises(ValueError, match="Unknown district"):
        query_rainfall_indices(dataset, "PRCP", 1951, 2025, district="Invalid District")
