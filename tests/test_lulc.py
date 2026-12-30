"""Targeted backend tests for the integrated /lulc Blueprint and service."""

from app import create_app
from app.services.lulc_service import (
    EXPECTED_YEAR_CODES,
    get_lulc_data_paths,
    load_area_statistics,
    load_district_assets,
)


def _client():
    app = create_app({"TESTING": True})
    return app, app.test_client()


def test_blueprints_and_routes_registered():
    app, _ = _client()
    assert "home" in app.blueprints
    assert "overview" in app.blueprints
    assert "lulc" in app.blueprints

    rules = {rule.rule for rule in app.url_map.iter_rules()}
    assert "/" in rules
    assert "/overview/" in rules
    assert "/lulc/" in rules
    assert "/lulc/api/config" in rules
    assert "/lulc/api/districts" in rules
    assert "/lulc/api/statistics/<year>" in rules
    assert "/lulc/api/comparison/<year1>/<year2>" in rules
    assert "/lulc/api/trend" in rules
    assert "/lulc/tiles/<year>/<int:z>/<int:x>/<int:y>.png" in rules
    assert "/lulc/tiles/<year>/district/<district_name>/<int:z>/<int:x>/<int:y>.png" in rules


def test_confirmed_data_paths_and_loaders():
    app, _ = _client()
    project_root = app.config["PROJECT_ROOT"]
    paths = get_lulc_data_paths(project_root)

    assert paths["geojson"].is_file()
    assert paths["area_stats_csv"].is_file()
    assert paths["rasters_dir"].is_dir()

    geojson_data, registry = load_district_assets(project_root)
    assert geojson_data["type"] == "FeatureCollection"
    assert len(registry) == 41

    records = load_area_statistics(project_root)
    assert len(records) == len(EXPECTED_YEAR_CODES) * 41


def test_lulc_api_config_and_districts():
    _, client = _client()

    config_resp = client.get("/lulc/api/config")
    assert config_resp.status_code == 200
    config_data = config_resp.get_json()
    assert len(config_data["years"]) == 18
    assert config_data["default_year"] == "2324"
    assert len(config_data["classes"]) == 6

    districts_resp = client.get("/lulc/api/districts")
    assert districts_resp.status_code == 200
    districts_data = districts_resp.get_json()
    assert districts_data["type"] == "FeatureCollection"
    assert len(districts_data["features"]) == 41


def test_lulc_statistics_comparison_and_trend():
    _, client = _client()

    stats_state = client.get("/lulc/api/statistics/2324")
    assert stats_state.status_code == 200
    stats_state_data = stats_state.get_json()
    assert stats_state_data["scope"] == "Rajasthan"
    assert stats_state_data["district_count"] == 41
    assert len(stats_state_data["classes"]) == 7
    assert stats_state_data["classes"][-1]["name"] == "NoData"

    stats_dist = client.get("/lulc/api/statistics/2324?district=Ajmer")
    assert stats_dist.status_code == 200
    assert stats_dist.get_json()["scope"] == "Ajmer"

    comp_resp = client.get("/lulc/api/comparison/0506/2324?district=Ajmer")
    assert comp_resp.status_code == 200
    comp_data = comp_resp.get_json()
    assert comp_data["scope"] == "Ajmer"
    assert comp_data["difference_definition"] == "Year 2 minus Year 1"
    assert len(comp_data["classes"]) == 6

    trend_resp = client.get(
        "/lulc/api/trend?class=Forest&district=Ajmer&start_year=0506&end_year=2324"
    )
    assert trend_resp.status_code == 200
    trend_data = trend_resp.get_json()
    assert trend_data["class"] == "Forest"
    assert trend_data["district"] == "Ajmer"
    assert len(trend_data["points"]) == 18


def test_lulc_raster_tiles_and_validation_errors():
    _, client = _client()

    state_tile = client.get("/lulc/tiles/2324/6/45/27.png")
    assert state_tile.status_code == 200
    assert state_tile.mimetype == "image/png"
    assert state_tile.data.startswith(b"\x89PNG\r\n\x1a\n")

    district_tile = client.get("/lulc/tiles/2324/district/Ajmer/6/45/27.png")
    assert district_tile.status_code == 200
    assert district_tile.mimetype == "image/png"
    assert district_tile.data.startswith(b"\x89PNG\r\n\x1a\n")

    assert client.get("/lulc/tiles/1920/6/45/27.png").status_code == 404
    assert client.get("/lulc/tiles/2324/15/0/0.png").status_code == 400
    assert client.get("/lulc/tiles/2324/6/999/0.png").status_code == 400
    assert client.get("/lulc/tiles/2324/district/NoSuchDistrict/6/45/27.png").status_code == 404
    assert client.get("/lulc/api/statistics/1920").status_code == 404
    assert client.get("/lulc/api/statistics/2324?district=NoSuchDistrict").status_code == 404
    assert client.get("/lulc/api/comparison/1920/2324").status_code == 404
    assert client.get("/lulc/api/trend?class=Invalid&district=Ajmer&start_year=0506&end_year=2324").status_code == 400


def test_lulc_page_renders_with_isolated_assets_and_shared_header():
    _, client = _client()

    resp = client.get("/lulc/")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    assert 'class="lulc-page"' in html
    assert 'data-base-url="/lulc"' in html
    assert "/static/css/design-tokens.css" in html
    assert "/static/lulc/css/style.css" in html
    assert "/static/lulc/js/map.js" in html
    assert "/static/css/site-header.css" in html
    assert "/static/js/site-header.js" in html
    assert 'id="navigation-menu"' in html


def test_shared_navigation_contains_all_five_routes():
    _, client = _client()

    for path in ("/", "/lulc/"):
        resp = client.get(path)
        assert resp.status_code == 200
        html = resp.get_data(as_text=True)

        assert 'href="/"' in html
        assert 'href="/#about"' in html
        assert 'href="/overview/?category=precipitation"' in html
        assert 'href="/overview/?category=temperature"' in html
        assert 'href="/lulc/"' in html
        assert "Land Use / Land Cover" in html


def test_homepage_contains_all_three_feature_cards():
    _, client = _client()

    resp = client.get("/")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    assert html.count('class="climate-card"') == 3
    assert 'href="/overview/?category=precipitation"' in html
    assert 'href="/overview/?category=temperature"' in html
    assert 'href="/lulc/"' in html
    assert "Land Use / Land Cover" in html


def test_homepage_3d_map_contains_lulc_callout_and_connector():
    _, client = _client()

    resp = client.get("/")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    assert 'class="r3d-connector-temp"' in html
    assert 'class="r3d-connector-precip"' in html
    assert 'class="r3d-connector-lulc"' in html
    assert 'data-r3d-theme="temperature"' in html
    assert 'data-r3d-theme="precipitation"' in html
    assert 'data-r3d-theme="lulc"' in html
    assert 'class="r3d-callout r3d-callout-lulc"' in html


def test_lulc_page_unified_layout_preserves_required_ids():
    _, client = _client()

    resp = client.get("/lulc/")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    for marker in (
        'class="lulc-main"',
        'class="hero-banner"',
        'class="map-card"',
        'class="comparison-section comparison-card"',
        'class="trend-section trend-card"',
        'id="year-select"',
        'id="back-btn"',
        'id="map"',
        'id="legend-list"',
        'id="stats-table-body"',
        'id="download-stats-csv-btn"',
        'id="compare-year1-select"',
        'id="compare-year2-select"',
        'id="comparison-table-body"',
        'id="download-comparison-csv-btn"',
        'id="trend-class-select"',
        'id="trend-start-year"',
        'id="trend-end-year"',
        'id="trend-district-select"',
        'id="trend-chart"',
        'id="download-trend-png-btn"',
    ):
        assert marker in html

    assert "All Rajasthan (41 Districts)" not in html
    assert 'id="selection-title"' not in html
    assert 'id="selection-info"' not in html
