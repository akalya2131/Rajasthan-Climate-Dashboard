from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from app.services.geo_loader import load_crosswalk
from app.services.ssp_temperature_service import (
    EXPECTED_DISTRICT_COUNT,
    _prepare_projection_frame,
    calculate_ssp_temperature_indices,
    generate_annual_ssp_temperature_results,
    load_ssp_temperature_dataset,
)
from app.services.temperature_indices import TEMPERATURE_INDEX_NAMES, calculate_single_temperature_index


ROOT = Path(__file__).resolve().parents[1]
CROSSWALK = ROOT / "data" / "reference" / "district_name_crosswalk.csv"


def _districts():
    return tuple(row["standardized_name"] for row in load_crosswalk(CROSSWALK) if row["approval_status"] == "Approved")


def _minimal_projection_frame(date_values):
    frame = pd.DataFrame({"Date": date_values})
    for district in _districts():
        frame[district.upper()] = 25.0
    return frame


def test_both_ssp_temperature_scenarios_load_with_valid_threshold_mappings():
    load_ssp_temperature_dataset.cache_clear()
    datasets = [load_ssp_temperature_dataset(str(ROOT), scenario) for scenario in ("ssp245", "ssp585")]
    for dataset, scenario in zip(datasets, ("ssp245", "ssp585")):
        assert dataset.scenario == scenario
        assert dataset.years == tuple(range(2026, 2101))
        assert len(dataset.districts) == EXPECTED_DISTRICT_COUNT
        assert len(dataset.thresholds) == EXPECTED_DISTRICT_COUNT
        assert all(len(dataset.yearly_tmax[2028][district]) == 365 for district in dataset.districts)
        assert all(dataset.thresholds[district][0] >= dataset.thresholds[district][1] for district in dataset.districts)
        assert all(np.all(dataset.yearly_tmax[2026][district] > dataset.yearly_tmin[2026][district]) for district in dataset.districts)


def test_all_ten_indices_generate_for_both_scenarios():
    for scenario in ("ssp245", "ssp585"):
        dataset = load_ssp_temperature_dataset(str(ROOT), scenario)
        results = generate_annual_ssp_temperature_results(dataset)
        assert set(results) == set(TEMPERATURE_INDEX_NAMES)
        assert all(len(results[index_code]) == 75 for index_code in TEMPERATURE_INDEX_NAMES)
        assert all(len(values) == 41 for values in results["Tmax"].values())


def test_dashboard_payload_uses_only_the_selected_ssp_temperature_scenario():
    dataset = load_ssp_temperature_dataset(str(ROOT), "ssp585")
    payload = calculate_ssp_temperature_indices(dataset, "T40D", 2026, 2027, district="Ajmer")
    assert payload["scenario"] == "ssp585"
    assert payload["source"] == "ssp_daily_ensemble_temperature"
    assert payload["reference_period"] == "2001-2025"
    assert len(payload["time_series"]) == 2
    assert payload["valid_counts"]["Ajmer"] == 2


def test_temperature_index_boundaries_and_seasons_follow_matlab_methodology():
    months = np.array([1, 2, 3, 4, 5, 12], dtype=np.int16)
    tmax = np.array([25.0, 26.0, 39.0, 40.0, 41.0, 30.0])
    tmin = np.array([10.0, 9.0, 15.0, 20.0, 21.0, 8.0])
    expected = {
        "Tmax": tmax.mean(), "Tmin": tmin.mean(), "Tavg": ((tmax + tmin) / 2).mean(), "DTR": (tmax - tmin).mean(),
        "T90p": 1, "T10p": 2, "Tsumm": (39.0 + 40.0 + 41.0) / 3, "Twin": (10.0 + 9.0 + 8.0) / 3,
        "T40D": 2, "T10D": 3,
    }
    for index_code, value in expected.items():
        assert calculate_single_temperature_index(tmax, tmin, months, index_code, t90=40.0, t10=10.0) == pytest.approx(value)


def test_projection_frame_rejects_missing_values_and_duplicate_dates_before_processing():
    districts = _districts()
    assert len(districts) == EXPECTED_DISTRICT_COUNT
    missing = _minimal_projection_frame(["01-Jan-2026"])
    missing.loc[0, "AJMER"] = None
    with pytest.raises(ValueError, match="missing, non-numeric, or infinite"):
        _prepare_projection_frame(missing, Path("missing.xlsx"), districts)

    duplicate = _minimal_projection_frame(["01-Jan-2026", "01-Jan-2026"])
    with pytest.raises(ValueError, match="valid, unique, and chronological"):
        _prepare_projection_frame(duplicate, Path("duplicate.xlsx"), districts)
