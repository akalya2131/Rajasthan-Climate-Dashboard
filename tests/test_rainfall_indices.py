from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from app.services.geo_loader import load_crosswalk
from app.services.rainfall_indices import (
    INDEX_NAMES,
    _max_consecutive,
    calculate_from_excel,
    calculate_rainfall_indices,
)


ROOT = Path(__file__).resolve().parents[1]
WORKBOOK = ROOT / "data" / "raw" / "Complete_RJ_Districtwise_rainfall_1951-2025 (1).xlsx"
CROSSWALK = ROOT / "data" / "reference" / "district_name_crosswalk.csv"


def make_daily_frame(year, rainfall):
    dates = pd.date_range(f"{year}-01-01", periods=len(rainfall), freq="D")
    return pd.DataFrame({"Date": dates, "District A": rainfall})


def test_max_consecutive_returns_actual_run_length():
    assert _max_consecutive(np.array([False, True, True, True, False])) == 3
    assert _max_consecutive(np.array([False, False])) == 0
    assert _max_consecutive(np.array([True])) == 1


def test_calculates_all_thirteen_indices_and_thresholds():
    # Complete 1951 and 1952 calendars, allowing annual validation.
    dates = pd.date_range("1951-01-01", "1952-12-31", freq="D")
    values = np.zeros(len(dates), dtype=float)
    values[0:5] = [2.5, 7.5, 64.5, 70.0, 10.0]
    values[10:14] = [1.0, 1.0, 1.0, 1.0]
    frame = pd.DataFrame({"Date": dates, "District A": values})

    tables, thresholds, methodology = calculate_rainfall_indices(
        frame, reference_start=1951, reference_end=1951
    )

    assert set(tables) == set(INDEX_NAMES)
    assert len(tables["PRCP"]) == 2
    assert list(tables["PRCP"].columns) == ["Year", "District A"]
    assert thresholds.loc[0, "District"] == "District A"
    assert {"Topic", "Description"} == set(methodology.columns)


def test_threshold_boundaries_match_matlab_inclusive_logic():
    dates = pd.date_range("1951-01-01", "1951-12-31", freq="D")
    values = np.zeros(len(dates), dtype=float)
    values[:5] = [2.5, 7.5, 64.5, 64.6, 7.4]
    frame = pd.DataFrame({"Date": dates, "District A": values})

    tables, _, _ = calculate_rainfall_indices(
        frame, reference_start=1951, reference_end=1951
    )
    row = tables["Rlight"].iloc[0]
    assert row["District A"] == 3  # 2.5, 7.5, 7.4

    row_mod = tables["Rmod"].iloc[0]
    assert row_mod["District A"] == 2  # 7.5 and 64.5

    row_heavy = tables["Rheavy"].iloc[0]
    assert row_heavy["District A"] == 2  # 64.5 and 64.6


def test_prcp_rd_sdii_and_maximum_rolling_windows():
    dates = pd.date_range("1951-01-01", "1951-12-31", freq="D")
    values = np.zeros(len(dates), dtype=float)
    values[:5] = [2.5, 3.0, 4.0, 5.0, 6.0]
    frame = pd.DataFrame({"Date": dates, "District A": values})

    tables, _, _ = calculate_rainfall_indices(
        frame, reference_start=1951, reference_end=1951
    )
    assert tables["PRCP"].loc[0, "District A"] == pytest.approx(20.5)
    assert tables["RD"].loc[0, "District A"] == 5
    assert tables["SDII"].loc[0, "District A"] == pytest.approx(4.1)
    assert tables["Rx1day"].loc[0, "District A"] == 6.0
    assert tables["Rx3day"].loc[0, "District A"] == pytest.approx(15.0)
    assert tables["Rx5day"].loc[0, "District A"] == pytest.approx(20.5)


def test_cwd_cdd_and_zero_wet_day_sdii():
    dates = pd.date_range("1951-01-01", "1951-12-31", freq="D")
    values = np.zeros(len(dates), dtype=float)
    values[:3] = [2.5, 3.0, 4.0]
    values[5:7] = [2.5, 2.5]
    frame = pd.DataFrame({"Date": dates, "District A": values})

    tables, _, _ = calculate_rainfall_indices(
        frame, reference_start=1951, reference_end=1951
    )
    assert tables["CWD"].loc[0, "District A"] == 3
    assert tables["CDD"].loc[0, "District A"] == 358
    assert not np.isnan(tables["SDII"].loc[0, "District A"])

    dry_frame = pd.DataFrame({"Date": dates, "District A": np.zeros(len(dates))})
    dry_tables, _, _ = calculate_rainfall_indices(
        dry_frame, reference_start=1951, reference_end=1951
    )
    assert pd.isna(dry_tables["SDII"].loc[0, "District A"])
    assert dry_tables["CWD"].loc[0, "District A"] == 0
    assert dry_tables["CDD"].loc[0, "District A"] == 365


def test_leap_year_has_366_observations():
    dates = pd.date_range("1952-01-01", "1952-12-31", freq="D")
    frame = pd.DataFrame({"Date": dates, "District A": np.zeros(len(dates))})
    # Reference period must contain observations; use 1952 for this fixture.
    tables, _, _ = calculate_rainfall_indices(
        frame, reference_start=1952, reference_end=1952
    )
    assert len(tables["RD"]) == 1


def test_rejects_duplicate_or_missing_dates():
    dates = pd.date_range("1951-01-01", "1951-12-31", freq="D")
    frame = pd.DataFrame({"Date": dates, "District A": np.zeros(len(dates))})
    duplicate = pd.concat([frame, frame.iloc[[0]]], ignore_index=True)
    with pytest.raises(ValueError, match="Duplicate dates"):
        calculate_rainfall_indices(duplicate,  reference_start=1951, reference_end=1951)

    missing = frame.drop(index=10)
    with pytest.raises(ValueError, match="not continuous"):
        calculate_rainfall_indices(missing, reference_start=1951, reference_end=1951)


def test_percentiles_use_hazen_matching_matlab_prctile_and_document_overlaps():
    dates = pd.date_range("1951-01-01", "1951-12-31", freq="D")
    values = np.zeros(len(dates), dtype=float)
    # 365 sorted values: 0..0 (345 zeroes) and 1..20 (20 positive values) ->
    # 95th percentile under Hazen (0.95*365 - 0.5 = 346.25 -> 0.75*2 + 0.25*3 = 2.25)
    # differs from Type 7 linear (0.95*364 = 345.80 -> 0.20*1 + 0.80*2 = 1.80).
    values[-20:] = np.arange(1, 21, dtype=float)
    frame = pd.DataFrame({"Date": dates, "District A": values})

    _, thresholds, methodology = calculate_rainfall_indices(
        frame, reference_start=1951, reference_end=1951
    )
    assert thresholds.loc[0, "R95p_Threshold"] == pytest.approx(2.25)
    assert thresholds.loc[0, "R99p_Threshold"] == pytest.approx(16.85)

    notes = dict(zip(methodology["Topic"], methodology["Description"]))
    assert "hazen" in notes["R95p / R99p"].lower()
    assert "7.5" in notes["Rlight"] and "Rmod" in notes["Rlight"]
    assert "64.5" in notes["Rheavy"] and "Rmod" in notes["Rheavy"]


def test_crosswalk_standardization_and_duplicate_rejection(tmp_path):
    crosswalk_file = tmp_path / "crosswalk.csv"
    crosswalk_file.write_text(
        "excel_original_name,gis_original_name,standardized_name,transformation,approval_status\n"
        '"Jodhpur ",Jodhpur,Jodhpur,Trim space,Approved\n'
        "Jodhpur,Jodhpur,Jodhpur,Duplicate target,Approved\n",
        encoding="utf-8",
    )
    dates = pd.date_range("1951-01-01", "1951-12-31", freq="D")
    duplicate_frame = pd.DataFrame(
        {"Date": dates, "Jodhpur ": np.zeros(len(dates)), "Jodhpur": np.zeros(len(dates))}
    )
    with pytest.raises(ValueError, match="Duplicate standardized district names"):
        calculate_rainfall_indices(
            duplicate_frame,
            reference_start=1951,
            reference_end=1951,
            crosswalk_path=crosswalk_file,
        )


def test_actual_dataset_integration_and_workbook_output(tmp_path):
    output_path = tmp_path / "Rajasthan_Rainfall_Indices_1951_2025.xlsx"
    created = calculate_from_excel(WORKBOOK, output_path)
    assert created == output_path
    assert output_path.exists()

    expected_districts = [row["standardized_name"] for row in load_crosswalk(CROSSWALK)]
    assert len(expected_districts) == 41
    assert "Jodhpur" in expected_districts

    excel = pd.ExcelFile(output_path, engine="openpyxl")
    assert excel.sheet_names == [*INDEX_NAMES, "Thresholds", "Methodology"]

    expected_years = list(range(1951, 2026))
    for sheet in INDEX_NAMES:
        table = excel.parse(sheet)
        assert list(table.columns) == ["Year", *expected_districts]
        assert table["Year"].tolist() == expected_years
        assert len(table) == 75
        assert len(table.columns[1:]) == len(set(table.columns[1:])) == 41
        assert "Jodhpur" in table.columns
        assert "Jodhpur " not in table.columns

    thresholds = excel.parse("Thresholds")
    assert len(thresholds) == 41
    assert thresholds["District"].tolist() == expected_districts
    assert (thresholds["Reference_Start"] == 1951).all()
    assert (thresholds["Reference_End"] == 1975).all()
    assert thresholds["R95p_Threshold"].notna().all()
    assert thresholds["R99p_Threshold"].notna().all()
    assert (thresholds["R99p_Threshold"] >= thresholds["R95p_Threshold"]).all()

    methodology = excel.parse("Methodology")
    notes = dict(zip(methodology["Topic"], methodology["Description"]))
    assert "64.5" in notes["Rheavy"]
    assert "7.5" in notes["Rlight"]
    assert "hazen" in notes["R95p / R99p"].lower()
    assert "swapped labels" in notes["CWD / CDD correction"].lower()


@pytest.mark.parametrize(
    "setup_fn,expected_cwd,expected_cdd",
    [
        # One wet day at index 10; rest dry (354 trailing dry days)
        (lambda arr: arr.__setitem__(10, 2.5), 1, 354),
        # Five consecutive wet days; rest dry (350 trailing dry days)
        (lambda arr: arr.__setitem__(slice(10, 15), 3.0), 5, 350),
        # Wet days interrupted by one dry day: 3 wet, 1 dry, 4 wet -> CWD=4
        (lambda arr: (arr.__setitem__(slice(10, 13), 3.0), arr.__setitem__(slice(14, 18), 3.0)), 4, 347),
        # One dry day inside an otherwise wet year (index 10 = 2.49)
        (lambda arr: (arr.fill(2.5), arr.__setitem__(10, 2.49)), 354, 1),
        # Five consecutive dry days inside an otherwise wet year
        (lambda arr: (arr.fill(3.0), arr.__setitem__(slice(10, 15), 2.4)), 350, 5),
        # Dry days interrupted by one wet day: 3 dry, 1 wet, 4 dry in wet year -> CDD=4
        (lambda arr: (arr.fill(3.0), arr.__setitem__(slice(10, 13), 0.0), arr.__setitem__(slice(14, 18), 0.0)), 347, 4),
        # Runs touching the beginning (6 wet) and end (7 wet) of the year -> CWD=7, CDD=352
        (lambda arr: (arr.__setitem__(slice(0, 6), 2.5), arr.__setitem__(slice(358, 365), 2.5)), 7, 352),
        # Entirely wet year (exact 2.5 threshold)
        (lambda arr: arr.fill(2.5), 365, 0),
        # Entirely dry year (just below 2.5 threshold)
        (lambda arr: arr.fill(2.499), 0, 365),
    ],
)
def test_cwd_cdd_edge_cases_and_threshold(setup_fn, expected_cwd, expected_cdd):
    dates = pd.date_range("1951-01-01", "1951-12-31", freq="D")
    values = np.zeros(len(dates), dtype=float)
    setup_fn(values)
    frame = pd.DataFrame({"Date": dates, "District A": values})

    tables, _, methodology = calculate_rainfall_indices(
        frame, reference_start=1951, reference_end=1951
    )
    assert tables["CWD"].loc[0, "District A"] == expected_cwd
    assert tables["CDD"].loc[0, "District A"] == expected_cdd

    notes = dict(zip(methodology["Topic"], methodology["Description"]))
    assert ">= 2.5" in notes["CWD"]
    assert "< 2.5" in notes["CDD"]
    assert "actual run length" in notes["CWD / CDD correction"].lower()


def test_cwd_cdd_do_not_cross_calendar_year_boundaries():
    dates = pd.date_range("1951-01-01", "1952-12-31", freq="D")
    values = np.zeros(len(dates), dtype=float)
    # 5 wet days at end of 1951 + 4 wet days at start of 1952 (should be 5 and 4, not 9)
    values[360:365] = 2.5
    values[365:369] = 2.5
    frame = pd.DataFrame({"Date": dates, "District A": values})

    tables, _, _ = calculate_rainfall_indices(
        frame, reference_start=1951, reference_end=1952
    )
    assert tables["CWD"]["District A"].tolist() == [5, 4]
    assert tables["CDD"]["District A"].tolist() == [360, 362]
