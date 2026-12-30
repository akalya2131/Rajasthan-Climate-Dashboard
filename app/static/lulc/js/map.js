(function () {
  "use strict";

  const pageRoot = document.querySelector(".lulc-page");
  const BASE_URL = (pageRoot?.dataset.baseUrl || "/lulc").replace(/\/+$/, "");

  const siteHeader = document.querySelector(".site-header");
  const syncSiteHeaderHeight = () => {
    if (!siteHeader || !pageRoot) return;
    const height = Math.round(siteHeader.getBoundingClientRect().height);
    if (height > 0) {
      pageRoot.style.setProperty("--lulc-header-height", `${height}px`);
    }
  };
  syncSiteHeaderHeight();
  if (siteHeader && typeof ResizeObserver === "function") {
    new ResizeObserver(syncSiteHeaderHeight).observe(siteHeader);
  }

  const state = {
    currentYear: null,
    classes: [],
    selectedDistrictName: null,
    geojsonData: null,
    districtLayer: null,
    rasterLayer: null,
    stateBounds: null,
    latestStatisticsData: null,
    latestComparisonData: null,
    latestTrendMeta: null,
  };

  const yearSelect = document.getElementById("year-select");
  const backBtn = document.getElementById("back-btn");
  const legendList = document.getElementById("legend-list");
  const statsScope = document.getElementById("stats-scope");
  const statsYear = document.getElementById("stats-year");
  const statsTotalArea = document.getElementById("stats-total-area");
  const statsTotalPixels = document.getElementById("stats-total-pixels");
  const statsStatus = document.getElementById("stats-status");
  const statsTableBody = document.getElementById("stats-table-body");
  const downloadStatsCsvBtn = document.getElementById("download-stats-csv-btn");
  let statsRequestId = 0;

  const compareYear1Select = document.getElementById("compare-year1-select");
  const compareYear2Select = document.getElementById("compare-year2-select");
  const comparisonScope = document.getElementById("comparison-scope");
  const comparisonStatus = document.getElementById("comparison-status");
  const comparisonTableBody = document.getElementById("comparison-table-body");
  const comparisonYear1Heading = document.getElementById("comparison-year1-heading");
  const comparisonYear2Heading = document.getElementById("comparison-year2-heading");
  const comparisonDifferenceHeading = document.getElementById("comparison-difference-heading");
  const downloadComparisonCsvBtn = document.getElementById("download-comparison-csv-btn");
  let comparisonRequestId = 0;

  const transitionStartYear = document.getElementById("transition-start-year");
  const transitionEndYear = document.getElementById("transition-end-year");
  const transitionDistrictSelect = document.getElementById("transition-district-select");
  const generateTransitionBtn = document.getElementById("generate-transition-btn");
  const transitionStatus = document.getElementById("transition-status");
  const transitionMatrixImage = document.getElementById("transition-matrix-image");
  const downloadTransitionPngBtn = document.getElementById("download-transition-png-btn");

  const trendClassSelect = document.getElementById("trend-class-select");
  const trendStartYear = document.getElementById("trend-start-year");
  const trendEndYear = document.getElementById("trend-end-year");
  const trendDistrictSelect = document.getElementById("trend-district-select");
  const trendStatus = document.getElementById("trend-status");
  const trendChartCanvas = document.getElementById("trend-chart");
  const downloadTrendPngBtn = document.getElementById("download-trend-png-btn");
  let trendChart = null;
  let trendRequestId = 0;
  let trendYearLabels = [];

  const map = L.map("map", {
    center: [26.9, 73.8],
    zoom: 6,
    zoomSnap: 0.25,
    minZoom: 5,
    maxZoom: 14,
    zoomControl: true,
    attributionControl: false,
  });

  const HomeMapControl = L.Control.extend({
    options: {
      position: "topright",
    },
    onAdd: function () {
      const container = L.DomUtil.create(
        "div",
        "leaflet-bar leaflet-control lulc-home-control"
      );
      const button = L.DomUtil.create("button", "lulc-map-home-btn", container);
      button.type = "button";
      button.id = "map-home-btn";
      button.title = "Reset to full Rajasthan map";
      button.setAttribute("aria-label", "Reset to full Rajasthan map");
      button.innerHTML =
        '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
        '<path d="M3 10.5 12 3l9 7.5" />' +
        '<path d="M5 9.5V20a1 1 0 0 0 1 1h4v-6h4v6h4a1 1 0 0 0 1-1V9.5" />' +
        "</svg>";

      const downloadButton = L.DomUtil.create(
        "button",
        "lulc-map-download-btn",
        container
      );
      downloadButton.type = "button";
      downloadButton.id = "map-download-png-btn";
      downloadButton.title = "Download current map as PNG";
      downloadButton.setAttribute("aria-label", "Download current map as PNG");
      downloadButton.innerHTML =
        '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
        '<path d="M12 3v12" />' +
        '<path d="m7 10 5 5 5-5" />' +
        '<path d="M5 17v4h14v-4" />' +
        "</svg>";

      downloadButton.addEventListener("click", exportMapPng);

      L.DomEvent.disableClickPropagation(container);
      L.DomEvent.disableScrollPropagation(container);
      L.DomEvent.on(button, "click", (event) => {
        L.DomEvent.preventDefault(event);
        resetToStateMap();
      });

      return container;
    },
  });

  new HomeMapControl().addTo(map);

  // Raster pane sits below district boundary pane
  map.createPane("rasterPane");
  map.getPane("rasterPane").style.zIndex = 250;

  map.createPane("boundaryPane");
  map.getPane("boundaryPane").style.zIndex = 450;

  // Standalone map background: no external basemap required.
  map.getContainer().style.backgroundColor = "#F8F5FB";

  const BASE_STYLE = {
    color: "#1e293b",
    weight: 0.6,
    opacity: 0.9,
    fillColor: "#ffffff",
    fillOpacity: 0.0,
  };

  const HOVER_STYLE = {
    color: "#0f172a",
    weight: 1.0,
    opacity: 1.0,
    fillColor: "#ffffff",
    fillOpacity: 0.08,
  };

  const SELECTED_STYLE = {
    color: "#0f172a",
    weight: 1.0,
    opacity: 1.0,
    fillColor: "#ffffff",
    fillOpacity: 0.0,
  };

  function updateRasterLayer() {
    if (!state.currentYear) return;
    const yearParam = encodeURIComponent(state.currentYear);
    const url = state.selectedDistrictName
      ? `${BASE_URL}/tiles/${yearParam}/district/${encodeURIComponent(state.selectedDistrictName)}/{z}/{x}/{y}.png`
      : `${BASE_URL}/tiles/${yearParam}/{z}/{x}/{y}.png`;

    if (state.rasterLayer) {
      map.removeLayer(state.rasterLayer);
    }
    state.rasterLayer = L.tileLayer(url, {
      pane: "rasterPane",
      tileSize: 256,
      minZoom: 5,
      maxZoom: 14,
      opacity: 0.9,
    }).addTo(map);
  }

  function renderDistrictBoundaries() {
    if (state.districtLayer) {
      map.removeLayer(state.districtLayer);
    }

    const featuresToShow = state.selectedDistrictName
      ? state.geojsonData.features.filter(
          (f) => f.properties.district_name === state.selectedDistrictName
        )
      : state.geojsonData.features;

    state.districtLayer = L.geoJSON(
      { type: "FeatureCollection", features: featuresToShow },
      {
        pane: "boundaryPane",
        style: () => (state.selectedDistrictName ? SELECTED_STYLE : BASE_STYLE),
        onEachFeature: (feature, layer) => {
          const dName = feature.properties.district_name;

          layer.bindTooltip(dName, {
            sticky: true,
            direction: "top",
            className: "district-tooltip",
          });

          layer.on("mouseover", () => {
            if (!state.selectedDistrictName) {
              layer.setStyle(HOVER_STYLE);
              layer.bringToFront();
            }
          });

          layer.on("mouseout", () => {
            if (!state.selectedDistrictName) {
              state.districtLayer.resetStyle(layer);
            }
          });

          layer.on("click", () => {
            selectDistrict(dName, layer.getBounds());
          });
        },
      }
    ).addTo(map);

    if (!state.stateBounds && !state.selectedDistrictName) {
      state.stateBounds = state.districtLayer.getBounds();

      requestAnimationFrame(() => {
        requestAnimationFrame(() => {
          map.invalidateSize({ pan: false });
          map.fitBounds(state.stateBounds, {
            padding: [9, 9],
            animate: false,
          });
          map.setZoom(map.getZoom() + 0.25);

          const mapSize = map.getSize();
          const mapContainer = map.getContainer();

          console.log("LULC MAP FIT CHECK:", {
            mapWidth: mapSize.x,
            mapHeight: mapSize.y,
            containerWidth: mapContainer.clientWidth,
            containerHeight: mapContainer.clientHeight,
            zoom: map.getZoom(),
            minZoom: map.getMinZoom(),
            maxZoom: map.getMaxZoom(),
            calculatedZoomWithPadding: map.getBoundsZoom(
              state.stateBounds, false, L.point(9, 9)
            ),
            calculatedZoomWithoutPadding: map.getBoundsZoom(
              state.stateBounds, false
            ),
            bounds: state.stateBounds.toBBoxString(),
          });
        });
      });
    }
  }

  function formatNumber(value, digits = 2) {
    return Number(value).toLocaleString("en-IN", {
      minimumFractionDigits: 0,
      maximumFractionDigits: digits,
    });
  }

  function slugifyFilenamePart(value) {
    return String(value || "")
      .trim()
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-+|-+$/g, "") || "data";
  }

  function escapeCsvValue(value) {
    const str = value === null || value === undefined ? "" : String(value);
    if (/[",\r\n]/.test(str)) {
      return `"${str.replace(/"/g, '""')}"`;
    }
    return str;
  }

  function triggerDownload(href, filename) {
    const link = document.createElement("a");
    link.href = href;
    link.download = filename;
    link.style.display = "none";
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  }

  function downloadCsv(filename, headers, rows) {
    const lines = [headers, ...rows].map((row) =>
      row.map(escapeCsvValue).join(",")
    );
    const csvContent = lines.join("\r\n");
    const blob = new Blob([csvContent], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    triggerDownload(url, filename);
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  async function updateStatistics() {
    const requestId = ++statsRequestId;
    const year = state.currentYear;
    const district = state.selectedDistrictName;

    state.latestStatisticsData = null;
    if (downloadStatsCsvBtn) {
      downloadStatsCsvBtn.disabled = true;
    }

    statsStatus.textContent = "Loading statistics...";
    statsYear.textContent = year || "";
    statsScope.textContent = district || "Rajasthan";
    statsTotalArea.textContent = "-- km\u00B2";
    statsTotalPixels.textContent = "-- pixels";
    statsTableBody.replaceChildren();

    const loadingRow = document.createElement("tr");
    const loadingCell = document.createElement("td");
    loadingCell.colSpan = 3;
    loadingCell.textContent = "Loading...";
    loadingRow.appendChild(loadingCell);
    statsTableBody.appendChild(loadingRow);

    if (!year) return;

    try {
      const url = new URL(
        `${BASE_URL}/api/statistics/${encodeURIComponent(year)}`,
        window.location.origin
      );
      if (district) {
        url.searchParams.set("district", district);
      }

      const response = await fetch(url);
      const data = await response.json();

      if (requestId !== statsRequestId) return;
      if (!response.ok) {
        throw new Error(data.error || "Unable to load statistics.");
      }

      statsScope.textContent = data.scope;
      statsYear.textContent = `Observation: ${data.year_label}`;
      statsTotalArea.textContent =
        `${formatNumber(data.total_area_including_nodata_km2, 2)} km\u00B2`;
      statsTotalPixels.textContent =
        `${formatNumber(data.total_classified_pixels, 0)} classified pixels`;

      statsTableBody.replaceChildren();

      const classColors = {
        "Built-up": "#FF1A1A",
        "Agriculture": "#FFF44F",
        "Forest": "#00A83B",
        "Grassland": "#A8FF3E",
        "Wasteland": "#FF2DAA",
        "Waterbody": "#00BFFF",
        "NoData": "#BDBDBD",
      };

      data.classes.forEach((item) => {
        const row = document.createElement("tr");

        const nameCell = document.createElement("td");
        const nameWrapper = document.createElement("span");
        nameWrapper.className = "stats-class-name";

        const swatch = document.createElement("span");
        swatch.className = "stats-class-swatch";
        swatch.style.backgroundColor = classColors[item.name] || "#94a3b8";

        const name = document.createElement("span");
        name.textContent = item.name;

        nameWrapper.append(swatch, name);
        nameCell.appendChild(nameWrapper);

        const areaCell = document.createElement("td");
        areaCell.textContent = formatNumber(item.area_km2, 2);

        const percentageCell = document.createElement("td");
        percentageCell.textContent = `${formatNumber(item.percentage, 2)}%`;

        row.append(nameCell, areaCell, percentageCell);
        statsTableBody.appendChild(row);
      });

      statsStatus.textContent =
        district
          ? "Statistics for the selected district."
          : "Combined statistics for all 41 districts.";

      state.latestStatisticsData = data;
      if (downloadStatsCsvBtn) {
        downloadStatsCsvBtn.disabled = !(
          Array.isArray(data.classes) && data.classes.length > 0
        );
      }
    } catch (error) {
      if (requestId !== statsRequestId) return;

      state.latestStatisticsData = null;
      if (downloadStatsCsvBtn) {
        downloadStatsCsvBtn.disabled = true;
      }

      statsStatus.textContent = error.message;
      statsTableBody.replaceChildren();

      const row = document.createElement("tr");
      const cell = document.createElement("td");
      cell.colSpan = 3;
      cell.textContent = "Statistics unavailable.";
      row.appendChild(cell);
      statsTableBody.appendChild(row);
    }
  }

  function formatSigned(value, digits = 2) {
    const number = Number(value);
    const formatted = formatNumber(Math.abs(number), digits);

    if (number > 0) return `+${formatted}`;
    if (number < 0) return `-${formatted}`;
    return formatted;
  }

  async function updateComparison() {
    const requestId = ++comparisonRequestId;
    const year1 = compareYear1Select.value;
    const year2 = compareYear2Select.value;
    const district = state.selectedDistrictName;

    state.latestComparisonData = null;
    if (downloadComparisonCsvBtn) {
      downloadComparisonCsvBtn.disabled = true;
    }

    comparisonStatus.textContent = "Loading comparison...";
    comparisonScope.textContent = district || "Rajasthan";
    comparisonTableBody.replaceChildren();

    if (!year1 || !year2) return;

    const loadingRow = document.createElement("tr");
    const loadingCell = document.createElement("td");
    loadingCell.colSpan = 7;
    loadingCell.textContent = "Loading...";
    loadingRow.appendChild(loadingCell);
    comparisonTableBody.appendChild(loadingRow);

    try {
      const url = new URL(
        `${BASE_URL}/api/comparison/${encodeURIComponent(year1)}/${encodeURIComponent(year2)}`,
        window.location.origin
      );

      if (district) {
        url.searchParams.set("district", district);
      }

      const response = await fetch(url);
      const data = await response.json();

      if (requestId !== comparisonRequestId) return;

      if (!response.ok) {
        throw new Error(data.error || "Unable to load comparison.");
      }

      comparisonScope.textContent = data.scope;

      comparisonYear1Heading.textContent = data.year1_label;
      comparisonYear2Heading.textContent = data.year2_label;
      comparisonDifferenceHeading.textContent =
        `Difference (${data.year2_label} \u2013 ${data.year1_label})`;

      comparisonStatus.textContent =
        `${data.year1_label} compared with ${data.year2_label}. ` +
        "Differences are calculated as Year 2 minus Year 1.";

      comparisonTableBody.replaceChildren();

      const classColors = {
        "Built-up": "#FF1A1A",
        "Agriculture": "#FFF44F",
        "Forest": "#00A83B",
        "Grassland": "#A8FF3E",
        "Wasteland": "#FF2DAA",
        "Waterbody": "#00BFFF",
      };

      data.classes.forEach((item) => {
        const row = document.createElement("tr");

        const nameCell = document.createElement("td");
        const nameWrapper = document.createElement("span");
        nameWrapper.className = "stats-class-name";

        const swatch = document.createElement("span");
        swatch.className = "stats-class-swatch";
        swatch.style.backgroundColor = classColors[item.name] || "#94a3b8";

        const name = document.createElement("span");
        name.textContent = item.name;

        nameWrapper.append(swatch, name);
        nameCell.appendChild(nameWrapper);

        const cells = [
          formatNumber(item.year1_area_km2, 2),
          `${formatNumber(item.year1_percentage, 2)}%`,
          formatNumber(item.year2_area_km2, 2),
          `${formatNumber(item.year2_percentage, 2)}%`,
          formatSigned(item.difference_area_km2, 2),
          `${formatSigned(item.difference_percentage, 2)} pp`,
        ];

        row.appendChild(nameCell);

        cells.forEach((value) => {
          const cell = document.createElement("td");
          cell.textContent = value;
          row.appendChild(cell);
        });

        comparisonTableBody.appendChild(row);
      });

      state.latestComparisonData = data;
      if (downloadComparisonCsvBtn) {
        downloadComparisonCsvBtn.disabled = !(
          Array.isArray(data.classes) && data.classes.length > 0
        );
      }
    } catch (error) {
      if (requestId !== comparisonRequestId) return;

      state.latestComparisonData = null;
      if (downloadComparisonCsvBtn) {
        downloadComparisonCsvBtn.disabled = true;
      }

      comparisonStatus.textContent = error.message;
      comparisonTableBody.replaceChildren();

      const row = document.createElement("tr");
      const cell = document.createElement("td");
      cell.colSpan = 7;
      cell.textContent = "Comparison unavailable.";
      row.appendChild(cell);
      comparisonTableBody.appendChild(row);
    }
  }

  async function exportMapPng() {
    const downloadButton = document.getElementById("map-download-png-btn");
    const year = yearSelect?.value || state.currentYear;
    const district = state.selectedDistrictName || "";

    if (!year) {
      alert("Please select an observation year.");
      return;
    }

    if (downloadButton) downloadButton.disabled = true;

    try {
      let url = `/lulc/api/export-map/${encodeURIComponent(year)}.png`;

      if (district) {
        url += `?district=${encodeURIComponent(district)}`;
      }

      const response = await fetch(url, {
        method: "GET",
        headers: { Accept: "image/png" }
      });

      if (!response.ok) {
        const errorData = await response.json().catch(() => ({}));
        throw new Error(errorData.error || "Map export failed.");
      }

      const blob = await response.blob();

      if (!blob.type.includes("image/png")) {
        throw new Error("The server did not return a PNG image.");
      }

      const objectUrl = URL.createObjectURL(blob);
      const link = document.createElement("a");

      const location = district || "Rajasthan";
      const yearLabel =
        yearSelect?.selectedOptions?.[0]?.textContent?.trim() || year;

      link.href = objectUrl;
      link.download =
        "LULC_Map_" +
        location.replace(/[^a-z0-9]+/gi, "_") +
        "_" +
        yearLabel.replace(/[^a-z0-9]+/gi, "_") +
        ".png";

      document.body.appendChild(link);
      link.click();
      link.remove();

      setTimeout(() => URL.revokeObjectURL(objectUrl), 1500);

    } catch (error) {
      console.error("LULC map PNG export failed:", error);
      alert(error.message || "Unable to export the map. Please try again.");
    } finally {
      if (downloadButton) downloadButton.disabled = false;
    }
  }
  function selectDistrict(districtName, bounds) {
    const isValidDistrict =
      state.geojsonData &&
      Array.isArray(state.geojsonData.features) &&
      state.geojsonData.features.some(
        (f) => f.properties && f.properties.district_name === districtName
      );
    if (!isValidDistrict) return;

    state.selectedDistrictName = districtName;
    backBtn.hidden = false;

    renderDistrictBoundaries();
    updateRasterLayer();
    updateStatistics();
    map.fitBounds(bounds, { padding: [24, 24] });
    updateComparison();
  }

  function resetToStateMap() {
    state.selectedDistrictName = null;

    backBtn.hidden = true;

    renderDistrictBoundaries();
    updateRasterLayer();
    updateStatistics();
    updateComparison();

    map.invalidateSize({ pan: false });

    if (state.stateBounds) {
      map.fitBounds(state.stateBounds, {
        padding: [9, 9],
        animate: false,
      });
    } else {
      map.setView([26.9, 73.8], 6, { animate: false });
    }
  }

  async function updateTrend() {
    const requestId = ++trendRequestId;

    const className = trendClassSelect.value;
    const startYear = trendStartYear.value;
    const endYear = trendEndYear.value;
    const district = trendDistrictSelect.value;

    if (!className || !startYear || !endYear || !district) return;

    state.latestTrendMeta = null;
    if (downloadTrendPngBtn) {
      downloadTrendPngBtn.disabled = true;
    }

    trendStatus.textContent = "Loading trend data...";

    const params = new URLSearchParams({
      class: className,
      start_year: startYear,
      end_year: endYear,
      district: district,
    });

    try {
      const response = await fetch(`${BASE_URL}/api/trend?${params.toString()}`);
      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.error || "Unable to load trend data.");
      }

      if (requestId !== trendRequestId) return;

      trendYearLabels = data.points.map((point) => point.year_label);

      const chartPoints = data.points.map((point) => ({
        x: point.year_label,
        y: point.area_km2,
      }));

      const validYValues = chartPoints
        .map((point) => point.y)
        .filter(
          (val) =>
            val !== null &&
            val !== undefined &&
            val !== "" &&
            Number.isFinite(Number(val))
        )
        .map(Number);

      let yAxisBounds = null;
      if (validYValues.length > 0) {
        const minValue = Math.min(...validYValues);
        const maxValue = Math.max(...validYValues);
        const range = maxValue - minValue;
        const padding =
          range > 0 ? range * 0.1 : Math.max(Math.abs(minValue) * 0.1, 1);
        yAxisBounds = {
          min: minValue - padding,
          max: maxValue + padding,
        };
      }

      const classColors = {
        "Built-up": "#FF1A1A",
        "Agriculture": "#FFF44F",
        "Forest": "#00A83B",
        "Grassland": "#A8FF3E",
        "Wasteland": "#FF2DAA",
        "Waterbody": "#00BFFF",
      };

      const pointColor = classColors[className] || "#8064A2";
      const startLabel =
        trendYearLabels[0] ||
        trendStartYear.options[trendStartYear.selectedIndex]?.textContent ||
        startYear;
      const endLabel =
        trendYearLabels[trendYearLabels.length - 1] ||
        trendEndYear.options[trendEndYear.selectedIndex]?.textContent ||
        endYear;
      const chartTitle = `${className} Area Trend \u2014 ${district} (${startLabel} to ${endLabel})`;

      const whiteBackgroundPlugin = {
        id: "lulcCanvasBackground",
        beforeDraw: (chart) => {
          const { ctx } = chart;
          ctx.save();
          ctx.globalCompositeOperation = "destination-over";
          ctx.fillStyle = "#FFFFFF";
          ctx.fillRect(0, 0, chart.width, chart.height);
          ctx.restore();
        },
      };

      if (!trendChart) {
        trendChart = new Chart(trendChartCanvas, {
          type: "scatter",
          plugins: [whiteBackgroundPlugin],
          data: {
            datasets: [{
              label: `${className} area (km\u00B2)`,
              data: chartPoints,
              showLine: false,
              pointRadius: 5,
              pointHoverRadius: 8,
              pointBackgroundColor: pointColor,
              pointBorderColor: pointColor,
              borderWidth: 0,
            }],
          },
          options: {
            responsive: true,
            maintainAspectRatio: false,
            interaction: {
              mode: "nearest",
              intersect: true,
            },
            plugins: {
              title: {
                display: true,
                text: chartTitle,
                color: "#0F172A",
                padding: { top: 4, bottom: 10 },
                font: {
                  family: "Manrope, Inter, Segoe UI, sans-serif",
                  size: 14,
                  weight: "700",
                },
              },
              legend: {
                display: true,
                position: "top",
                labels: {
                  color: "#475569",
                  usePointStyle: true,
                  pointStyle: "circle",
                  boxWidth: 8,
                  font: {
                    family: "Manrope, Inter, Segoe UI, sans-serif",
                    size: 12,
                    weight: "600",
                  },
                },
              },
              tooltip: {
                backgroundColor: "#FFFFFF",
                titleColor: "#0F172A",
                bodyColor: "#51415F",
                borderColor: "#E5DCEC",
                borderWidth: 1,
                padding: 10,
                callbacks: {
                  title: (items) => items[0].label || "",
                  label: (context) =>
                    `Area: ${formatNumber(context.parsed.y, 2)} km\u00B2`,
                },
              },
            },
            scales: {
              x: {
                type: "category",
                labels: trendYearLabels,
                offset: true,
                grid: {
                  color: "#E2E8F0",
                },
                ticks: {
                  color: "#475569",
                  autoSkip: false,
                  minRotation: 45,
                  maxRotation: 60,
                  font: {
                    family: "Manrope, Inter, Segoe UI, sans-serif",
                    size: 10,
                  },
                },
                title: {
                  display: true,
                  text: "Observation Year",
                  color: "#0F172A",
                  font: {
                    family: "Manrope, Inter, Segoe UI, sans-serif",
                    weight: "600",
                  },
                },
              },
              y: {
                ...(yAxisBounds
                  ? { min: yAxisBounds.min, max: yAxisBounds.max }
                  : {}),
                grid: {
                  color: "#E2E8F0",
                },
                ticks: {
                  color: "#475569",
                  font: {
                    family: "Manrope, Inter, Segoe UI, sans-serif",
                  },
                },
                title: {
                  display: true,
                  text: "Area (km\u00B2)",
                  color: "#0F172A",
                  font: {
                    family: "Manrope, Inter, Segoe UI, sans-serif",
                    weight: "600",
                  },
                },
              },
            },
          },
        });
      } else {
        trendChart.data.datasets[0].label = `${className} area (km\u00B2)`;
        trendChart.data.datasets[0].data = chartPoints;
        trendChart.data.datasets[0].pointBackgroundColor = pointColor;
        trendChart.data.datasets[0].pointBorderColor = pointColor;
        trendChart.options.plugins.title.text = chartTitle;
        trendChart.options.scales.x.labels = trendYearLabels;
        if (yAxisBounds) {
          trendChart.options.scales.y.min = yAxisBounds.min;
          trendChart.options.scales.y.max = yAxisBounds.max;
        } else {
          delete trendChart.options.scales.y.min;
          delete trendChart.options.scales.y.max;
        }
        trendChart.update();
      }

      state.latestTrendMeta = {
        className,
        district,
        startLabel,
        endLabel,
      };
      if (downloadTrendPngBtn) {
        downloadTrendPngBtn.disabled = data.points.length === 0;
      }

      trendStatus.textContent =
        `${className} area in ${district}: ` +
        `${data.points.length} available observations.`;
    } catch (error) {
      if (requestId !== trendRequestId) return;
      state.latestTrendMeta = null;
      if (downloadTrendPngBtn) {
        downloadTrendPngBtn.disabled = true;
      }
      trendStatus.textContent = error.message;
    }
  }

  function exportTrendChartPng() {
    if (!trendChart || !state.latestTrendMeta) {
      trendStatus.textContent = "Trend chart is not ready to export.";
      return;
    }
    const { className, district, startLabel, endLabel } = state.latestTrendMeta;
    const filename =
      `lulc-trend-${slugifyFilenamePart(district)}-${slugifyFilenamePart(className)}-` +
      `${slugifyFilenamePart(startLabel)}-to-${slugifyFilenamePart(endLabel)}.png`;
    const dataUrl = trendChart.toBase64Image("image/png", 1);
    triggerDownload(dataUrl, filename);
  }

  function exportComparisonCsv() {
    const data = state.latestComparisonData;
    if (!data || !Array.isArray(data.classes) || data.classes.length === 0) {
      comparisonStatus.textContent = "No comparison data available to export.";
      return;
    }

    const headers = [
      "Scope",
      "Class",
      "Year 1",
      "Year 1 Area (km2)",
      "Year 1 Percentage (%)",
      "Year 2",
      "Year 2 Area (km2)",
      "Year 2 Percentage (%)",
      "Area Difference (km2)",
      "Percentage Difference (pp)",
    ];

    const rows = data.classes.map((item) => [
      data.scope,
      item.name,
      data.year1_label,
      item.year1_area_km2,
      item.year1_percentage,
      data.year2_label,
      item.year2_area_km2,
      item.year2_percentage,
      item.difference_area_km2,
      item.difference_percentage,
    ]);

    const filename =
      `lulc-comparison-${slugifyFilenamePart(data.scope)}-` +
      `${slugifyFilenamePart(data.year1_label)}-vs-${slugifyFilenamePart(data.year2_label)}.csv`;
    downloadCsv(filename, headers, rows);
  }

  function exportStatisticsCsv() {
    const data = state.latestStatisticsData;
    if (!data || !Array.isArray(data.classes) || data.classes.length === 0) {
      statsStatus.textContent = "No statistics available to export.";
      return;
    }

    const headers = [
      "Scope",
      "Observation Year",
      "Class",
      "Area (km2)",
      "Pixel Count",
      "Percentage (%)",
    ];

    const rows = data.classes.map((item) => [
      data.scope,
      data.year_label,
      item.name,
      item.area_km2,
      item.pixel_count,
      item.percentage,
    ]);

    const filename =
      `lulc-area-statistics-${slugifyFilenamePart(data.scope)}-` +
      `${slugifyFilenamePart(data.year_label)}.csv`;
    downloadCsv(filename, headers, rows);
  }

  function initializeTransitionFilters(years, features) {
    years.forEach((year) => {
      const startOption = document.createElement("option");
      startOption.value = year.code;
      startOption.textContent = year.label;
      transitionStartYear.appendChild(startOption);

      const endOption = document.createElement("option");
      endOption.value = year.code;
      endOption.textContent = year.label;
      transitionEndYear.appendChild(endOption);
    });

    const districtNames = [
      ...new Set(
        features
          .map((feature) => feature.properties.district_name)
          .filter(Boolean)
      ),
    ].sort((a, b) => a.localeCompare(b));

    districtNames.forEach((district) => {
      const option = document.createElement("option");
      option.value = district;
      option.textContent = district;
      transitionDistrictSelect.appendChild(option);
    });

    transitionStartYear.value = years[0].code;
    transitionEndYear.value = years[years.length - 1].code;
    transitionDistrictSelect.value = "all";

    transitionStartYear.addEventListener("change", () => {
      const startIndex = years.findIndex(
        (year) => year.code === transitionStartYear.value
      );
      const endIndex = years.findIndex(
        (year) => year.code === transitionEndYear.value
      );

      if (startIndex >= endIndex) {
        if (startIndex < years.length - 1) {
          transitionEndYear.value = years[startIndex + 1].code;
        } else {
          transitionStartYear.value = years[startIndex - 1].code;
        }
      }
    });

    transitionEndYear.addEventListener("change", () => {
      const startIndex = years.findIndex(
        (year) => year.code === transitionStartYear.value
      );
      const endIndex = years.findIndex(
        (year) => year.code === transitionEndYear.value
      );

      if (endIndex <= startIndex) {
        if (startIndex < years.length - 1) {
          transitionEndYear.value = years[startIndex + 1].code;
        }
      }
    });
  }

  async function generateTransitionMatrix() {
    const startYear = transitionStartYear.value;
    const endYear = transitionEndYear.value;
    const district = transitionDistrictSelect.value;
    const districtLabel =
      transitionDistrictSelect.options[
        transitionDistrictSelect.selectedIndex
      ].textContent;

    if (!startYear || !endYear || startYear >= endYear) {
      transitionStatus.textContent =
        "Please select a valid starting year and a later ending year.";
      return;
    }

    generateTransitionBtn.disabled = true;
    generateTransitionBtn.textContent = "Generating...";
    transitionStatus.textContent =
      `Calculating transitions for ${districtLabel}. Please wait.`;

    try {
      const response = await fetch(`${BASE_URL}/api/transition-matrix`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          start_year: startYear,
          end_year: endYear,
          district: district,
        }),
      });

      const data = await response.json();

      if (!response.ok) {
        throw new Error(
          data.error || "Unable to generate the transition matrix."
        );
      }

      const imageUrl = data.image_url;
      const querySeparator = imageUrl.includes("?") ? "&" : "?";

      transitionMatrixImage.src =
        `${imageUrl}${querySeparator}v=${Date.now()}`;

      transitionMatrixImage.alt =
        `LULC transition matrix for ${data.district_name || districtLabel} from ${data.start_label} to ${data.end_label}`;

      transitionMatrixImage.hidden = false;

      downloadTransitionPngBtn.href =
        `${imageUrl}${querySeparator}download=1`;

      downloadTransitionPngBtn.hidden = false;

      transitionStatus.textContent =
        `Transition matrix generated successfully for ${data.district_name || districtLabel}: ${data.start_label} to ${data.end_label}.`;
    } catch (error) {
      console.error("Transition matrix generation failed:", error);
      transitionStatus.textContent =
        error.message || "An unexpected error occurred while generating the matrix.";
    } finally {
      generateTransitionBtn.disabled = false;
      generateTransitionBtn.textContent = "Generate Transition Matrix";
    }
  }

  function initializeTrendFilters(years, features) {
    years.forEach((year) => {
      const startOption = document.createElement("option");
      startOption.value = year.code;
      startOption.textContent = year.label;
      trendStartYear.appendChild(startOption);

      const endOption = document.createElement("option");
      endOption.value = year.code;
      endOption.textContent = year.label;
      trendEndYear.appendChild(endOption);
    });

    const districtNames = [
      ...new Set(
        features
          .map((feature) => feature.properties.district_name)
          .filter(Boolean)
      ),
    ].sort((a, b) => a.localeCompare(b));

    districtNames.forEach((district) => {
      const option = document.createElement("option");
      option.value = district;
      option.textContent = district;
      trendDistrictSelect.appendChild(option);
    });

    trendStartYear.value = years[0].code;
    trendEndYear.value = years[years.length - 1].code;

    if (districtNames.includes("Ajmer")) {
      trendDistrictSelect.value = "Ajmer";
    }

    trendClassSelect.addEventListener("change", updateTrend);
    trendDistrictSelect.addEventListener("change", updateTrend);

    trendStartYear.addEventListener("change", () => {
      const startIndex = years.findIndex(
        (year) => year.code === trendStartYear.value
      );
      const endIndex = years.findIndex(
        (year) => year.code === trendEndYear.value
      );

      if (startIndex > endIndex) {
        trendEndYear.value = trendStartYear.value;
      }

      updateTrend();
    });

    trendEndYear.addEventListener("change", () => {
      const startIndex = years.findIndex(
        (year) => year.code === trendStartYear.value
      );
      const endIndex = years.findIndex(
        (year) => year.code === trendEndYear.value
      );

      if (endIndex < startIndex) {
        trendStartYear.value = trendEndYear.value;
      }

      updateTrend();
    });
  }

  async function init() {
    const [configResp, geoResp] = await Promise.all([
      fetch(`${BASE_URL}/api/config`),
      fetch(`${BASE_URL}/api/districts`),
    ]);
    if (!configResp.ok || !geoResp.ok) {
      throw new Error("Failed to load map configuration or district boundaries.");
    }

    const config = await configResp.json();
    state.classes = config.classes;
    state.geojsonData = await geoResp.json();
    initializeTrendFilters(config.years, state.geojsonData.features);
    initializeTransitionFilters(config.years, state.geojsonData.features);

    config.classes.forEach((cls) => {
      const li = document.createElement("li");
      li.className = "legend-item";
      li.innerHTML = `
        <span class="swatch" style="background:${cls.color}"></span>
        <span>${cls.value} ${cls.name}</span>
      `;
      legendList.appendChild(li);
    });

    config.years.forEach((y) => {
      const opt = document.createElement("option");
      opt.value = y.code;
      opt.textContent = y.label;
      yearSelect.appendChild(opt);
    });

    config.years.forEach((y) => {
      const option1 = document.createElement("option");
      option1.value = y.code;
      option1.textContent = y.label;
      compareYear1Select.appendChild(option1);

      const option2 = document.createElement("option");
      option2.value = y.code;
      option2.textContent = y.label;
      compareYear2Select.appendChild(option2);
    });

    compareYear1Select.value = config.years[0].code;
    compareYear2Select.value = config.years[config.years.length - 1].code;

    state.currentYear = config.default_year;
    yearSelect.value = state.currentYear;

    renderDistrictBoundaries();
    updateRasterLayer();
    updateStatistics();
    updateComparison();
    updateTrend();

    yearSelect.addEventListener("change", () => {
      state.currentYear = yearSelect.value;
      updateRasterLayer();
      updateStatistics();
    });

    backBtn.addEventListener("click", resetToStateMap);

    if (generateTransitionBtn) {
      generateTransitionBtn.addEventListener("click", generateTransitionMatrix);
    }
    compareYear1Select.addEventListener("change", updateComparison);
    compareYear2Select.addEventListener("change", updateComparison);
    if (downloadStatsCsvBtn) {
      downloadStatsCsvBtn.addEventListener("click", exportStatisticsCsv);
    }
    if (downloadComparisonCsvBtn) {
      downloadComparisonCsvBtn.addEventListener("click", exportComparisonCsv);
    }
    if (downloadTrendPngBtn) {
      downloadTrendPngBtn.addEventListener("click", exportTrendChartPng);
    }
  }

  init().catch((err) => {
    console.error(err);
    if (statsStatus) {
      statsStatus.textContent = err.message;
    }
  });
})();







