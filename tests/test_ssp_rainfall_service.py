from pathlib import Path
from datetime import datetime

import numpy as np
import openpyxl
import pytest

from app.services.rainfall_indices import INDEX_NAMES
from app.services.ssp_rainfall_service import (
    PROJECTION_CALENDAR,
    PROJECTION_UNIT,
    calculate_ssp_single_index,
    generate_annual_ssp_results,
    load_ssp_rainfall_dataset,
)


ROOT = Path(__file__).resolve().parents[1]


def _manual_max_run(mask):
    best = current = 0
    for value in mask:
        current = current + 1 if value else 0
        best = max(best, current)
    return best


def _matlab_movsum(values, width):
    """Independent centred, endpoint-truncated equivalent of MATLAB movsum(values, width)."""
    left = width // 2
    right = width - left - 1
    return [sum(values[max(0, idx - left):min(len(values), idx + right + 1)]) for idx in range(len(values))]


def _manual_matlab_indices(values, p95, p99):
    wet = [value >= 2.5 for value in values]
    wet_values = [value for value, is_wet in zip(values, wet) if is_wet]
    return {
        "PRCP": sum(wet_values),
        "Rx1day": max(values),
        "Rx3day": max(_matlab_movsum(values, 3)),
        "Rx5day": max(_matlab_movsum(values, 5)),
        "RD": len(wet_values),
        "SDII": sum(wet_values) / len(wet_values) if wet_values else float("nan"),
        "Rheavy": sum(value >= 64.5 for value in values),
        "Rmod": sum(7.5 <= value <= 64.5 for value in values),
        "Rlight": sum(2.5 <= value <= 7.5 for value in values),
        "R95p": sum(value for value in values if value >= p95),
        "R99p": sum(value for value in values if value >= p99),
        "CWD": _manual_max_run(wet),
        "CDD": _manual_max_run([value < 2.5 for value in values]),
    }


def _raw_daily_values(scenario, district, year):
    workbook_path = ROOT / "data" / "projections" / "rainfall" / {
        "ssp245": "SSP245_Daily_Ensemble_Rainfall_Lumped_2026_2100.xlsx",
        "ssp585": "SSP585_Daily_Ensemble_Rainfall_Lumped_2026_2100.xlsx",
    }[scenario]
    workbook = openpyxl.load_workbook(workbook_path, read_only=True, data_only=True)
    try:
        worksheet = workbook["District_Lumped_Rain"]
        header = next(worksheet.iter_rows(min_row=1, max_row=1, values_only=True))
        column = header.index(district.upper())
        values = [
            float(row[column])
            for row in worksheet.iter_rows(min_row=2, values_only=True)
            if datetime.strptime(row[0], "%d-%b-%Y").year == year
        ]
    finally:
        workbook.close()
    return values


def test_ssp_workbooks_load_with_no_leap_calendar_and_district_name_matching():
    load_ssp_rainfall_dataset.cache_clear()
    first = load_ssp_rainfall_dataset(str(ROOT), "ssp245")
    second = load_ssp_rainfall_dataset(str(ROOT), "ssp585")

    for dataset, scenario in ((first, "ssp245"), (second, "ssp585")):
        assert dataset.scenario == scenario
        assert dataset.years == tuple(range(2026, 2101))
        assert len(dataset.districts) == 41
        assert dataset.unit == PROJECTION_UNIT == "mm/day"
        assert dataset.calendar == PROJECTION_CALENDAR == "365_day_no_leap"
        assert dataset.threshold_reference_period == "2001-2025"
        assert all(len(dataset.yearly_arrays[year]) == 41 for year in dataset.years)
        assert all(len(dataset.yearly_arrays[2028][district]) == 365 for district in dataset.districts)
        assert set(dataset.thresholds) == set(dataset.districts)

    assert first.workbook_path != second.workbook_path
    assert not np.array_equal(first.yearly_arrays[2026]["Ajmer"], second.yearly_arrays[2026]["Ajmer"])


def test_ssp_index_formulas_match_matlab_threshold_and_boundary_definitions():
    values = np.array([0.0, 2.5, 7.5, 64.5, 65.0, 10.0, 0.0])
    p95, p99 = 10.0, 65.0

    expected = {
        "PRCP": 149.5,
        "Rx1day": 65.0,
        "Rx3day": 139.5,
        "Rx5day": 149.5,
        "RD": 5,
        "SDII": 29.9,
        "Rheavy": 2,
        "Rmod": 3,
        "Rlight": 2,
        "R95p": 139.5,
        "R99p": 65.0,
        "CWD": 5,
        "CDD": 1,
    }
    for index_code in INDEX_NAMES:
        actual = calculate_ssp_single_index(values, index_code, p95, p99)
        assert actual == pytest.approx(expected[index_code])


def test_all_annual_indices_can_be_generated_for_one_ssp_scenario():
    dataset = load_ssp_rainfall_dataset(str(ROOT), "ssp245")
    results = generate_annual_ssp_results(dataset)

    assert set(results) == set(INDEX_NAMES)
    assert set(results["PRCP"]) == set(range(2026, 2101))
    assert set(results["R99p"][2026]) == set(dataset.districts)


def test_complete_outputs_and_independent_raw_workbook_checks_for_both_scenarios():
    samples = (("ssp245", "Ajmer", 2026), ("ssp585", "Udaipur", 2075))
    for scenario, district, year in samples:
        dataset = load_ssp_rainfall_dataset(str(ROOT), scenario)
        results = generate_annual_ssp_results(dataset)

        assert len(dataset.years) == 75
        assert len({(item_year, item_district) for item_year in dataset.years for item_district in dataset.districts}) == 3075
        assert len(results) == 13
        for index_code in INDEX_NAMES:
            assert len(results[index_code]) == 75
            assert all(len(values) == 41 for values in results[index_code].values())

        raw_values = _raw_daily_values(scenario, district, year)
        p95, p99 = dataset.thresholds[district]
        independently_calculated = _manual_matlab_indices(raw_values, p95, p99)
        for index_code, expected in independently_calculated.items():
            actual = results[index_code][year][district]
            if np.isnan(expected):
                assert actual is None
            else:
                assert actual == pytest.approx(expected)


def test_matlab_edge_cases_and_year_boundary_windows_are_preserved():
    cases = (
        np.zeros(7),
        np.array([0.0, 2.49, 0.0, 2.49, 0.0, 2.49, 0.0]),
        np.array([2.5, 7.5, 64.5, 65.0, 10.0, 0.0, 2.5]),
        np.array([100.0, 0.0, 0.0, 0.0, 0.0, 0.0, 100.0]),
        np.array([0.0, 0.0, 2.5, 2.5, 2.5, 0.0, 0.0]),
    )
    for values in cases:
        expected = _manual_matlab_indices(values, 7.5, 64.5)
        for index_code in INDEX_NAMES:
            actual = calculate_ssp_single_index(values, index_code, 7.5, 64.5)
            if np.isnan(expected[index_code]):
                assert np.isnan(actual)
            else:
                assert actual == pytest.approx(expected[index_code])
