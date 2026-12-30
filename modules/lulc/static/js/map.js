(function () {
  "use strict";

  const state = {
    currentYear: null,
    selectedDistrictName: null,
    geojsonData: null,
    districtLayer: null,
    rasterLayer: null,
    stateBounds: null,
  };

  const yearSelect = document.getElementById("year-select");
  const backBtn = document.getElementById("back-btn");
  const legendList = document.getElementById("legend-list");
  const selectionTitle = document.getElementById("selection-title");
  const selectionInfo = document.getElementById("selection-info");
  const statsScope = document.getElementById("stats-scope");
  const statsYear = document.getElementById("stats-year");
  const statsTotalArea = document.getElementById("stats-total-area");
  const statsTotalPixels = document.getElementById("stats-total-pixels");
  const statsStatus = document.getElementById("stats-status");
  const statsTableBody = document.getElementById("stats-table-body");
  let statsRequestId = 0;

  const compareYear1Select = document.getElementById("compare-year1-select");
  const compareYear2Select = document.getElementById("compare-year2-select");
  const comparisonScope = document.getElementById("comparison-scope");
  const comparisonStatus = document.getElementById("comparison-status");
  const comparisonTableBody = document.getElementById("comparison-table-body");
  const comparisonYear1Heading = document.getElementById("comparison-year1-heading");
  const comparisonYear2Heading = document.getElementById("comparison-year2-heading");
  const comparisonDifferenceHeading = document.getElementById("comparison-difference-heading");
  let comparisonRequestId = 0;

  const trendClassSelect = document.getElementById("trend-class-select");
  const trendStartYear = document.getElementById("trend-start-year");
  const trendEndYear = document.getElementById("trend-end-year");
  const trendDistrictSelect = document.getElementById("trend-district-select");
  const trendStatus = document.getElementById("trend-status");
  const trendChartCanvas = document.getElementById("trend-chart");
  let trendChart = null;
  let trendRequestId = 0;
  let trendYearLabels = [];


  const map = L.map("map", {
    center: [26.9, 73.8],
    zoom: 6,
    minZoom: 5,
    maxZoom: 14,
    zoomControl: true,
  });

  // Scale bar control
  L.control.scale({ metric: true, imperial: false }).addTo(map);

  // Raster pane sits below district boundary pane
  map.createPane("rasterPane");
  map.getPane("rasterPane").style.zIndex = 250;

  map.createPane("boundaryPane");
  map.getPane("boundaryPane").style.zIndex = 450;

  // Standalone map background: no external basemap required.
  map.getContainer().style.backgroundColor = "#f8fafc";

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
      ? `/tiles/${yearParam}/district/${encodeURIComponent(state.selectedDistrictName)}/{z}/{x}/{y}.png`
      : `/tiles/${yearParam}/{z}/{x}/{y}.png`;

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
      map.fitBounds(state.stateBounds, { padding: [16, 16] });
    }
  }


  function formatNumber(value, digits = 2) {
    return Number(value).toLocaleString("en-IN", {
      minimumFractionDigits: 0,
      maximumFractionDigits: digits,
    });
  }

  async function updateStatistics() {
    const requestId = ++statsRequestId;
    const year = state.currentYear;
    const district = state.selectedDistrictName;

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
        `/api/statistics/${encodeURIComponent(year)}`,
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
        `${formatNumber(data.total_classified_area_km2, 2)} km\u00B2`;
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
    } catch (error) {
      if (requestId !== statsRequestId) return;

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

  function selectDistrict(districtName, bounds) {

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
        `/api/comparison/${encodeURIComponent(year1)}/${encodeURIComponent(year2)}`,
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
        `Difference (${data.year2_label} ? ${data.year1_label})`;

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
    } catch (error) {
      if (requestId !== comparisonRequestId) return;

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

    const isValidDistrict =
      state.geojsonData &&
      Array.isArray(state.geojsonData.features) &&
      state.geojsonData.features.some(
        (f) => f.properties && f.properties.district_name === districtName
      );
    if (!isValidDistrict) return;

    state.selectedDistrictName = districtName;
    backBtn.hidden = false;
    selectionTitle.textContent = districtName;
    selectionInfo.textContent =
      "Selected district isolated. Use the year selector to inspect LULC across years, or click Back to Rajasthan Map.";

    renderDistrictBoundaries();
    updateRasterLayer();
    updateStatistics();
    map.fitBounds(bounds, { padding: [24, 24] });
    updateComparison();
  }

  function resetToStateMap() {
    state.selectedDistrictName = null;

    backBtn.hidden = true;
    selectionTitle.textContent = "All Rajasthan (41 Districts)";
    selectionInfo.textContent =
      "Hover over a district to see its name. Click a district boundary to isolate it and zoom to its extent.";

    renderDistrictBoundaries();
    updateRasterLayer();
    updateStatistics();
    updateComparison();

    map.invalidateSize({ pan: false });

    if (state.stateBounds) {
      map.fitBounds(state.stateBounds, {
        padding: [16, 16],
        animate: false,
      });
    }
  }


  async function updateTrend() {
    const requestId = ++trendRequestId;

    const className = trendClassSelect.value;
    const startYear = trendStartYear.value;
    const endYear = trendEndYear.value;
    const district = trendDistrictSelect.value;

    if (!className || !startYear || !endYear || !district) return;

    trendStatus.textContent = "Loading trend data...";

    const params = new URLSearchParams({
      class: className,
      start_year: startYear,
      end_year: endYear,
      district: district,
    });

    try {
      const response = await fetch(`/api/trend?${params.toString()}`);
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

      const classColors = {
        "Built-up": "#FF1A1A",
        "Agriculture": "#D6C500",
        "Forest": "#00A83B",
        "Grassland": "#75B82A",
        "Wasteland": "#FF2DAA",
        "Waterbody": "#00BFFF",
      };

      const pointColor = classColors[className] || "#2563eb";

      if (!trendChart) {
        trendChart = new Chart(trendChartCanvas, {
          type: "scatter",
          data: {
            datasets: [{
              label: `${className} area`,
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
              legend: {
                display: false,
              },
              tooltip: {
                callbacks: {
                  title: (items) => items[0].label || "",
                  label: (context) =>
                    `Area: ${formatNumber(context.parsed.y, 2)} km?`,
                },
              },
            },
            scales: {
              x: {
                type: "category",
                labels: trendYearLabels,
                offset: true,
                ticks: {
                  autoSkip: false,
                  minRotation: 45,
                  maxRotation: 60,
                  font: {
                    size: 10,
                  },
                },
                title: {
                  display: true,
                  text: "Observation Year",
                },
              },
              y: {
                beginAtZero: true,
                title: {
                  display: true,
                  text: "Area (km?)",
                },
              },
            },
          },
        });
      } else {
        trendChart.data.datasets[0].label = `${className} area`;
        trendChart.data.datasets[0].data = chartPoints;
        trendChart.data.datasets[0].pointBackgroundColor = pointColor;
        trendChart.data.datasets[0].pointBorderColor = pointColor;
        trendChart.options.scales.x.labels = trendYearLabels;
        trendChart.update();
      }

      trendStatus.textContent =
        `${className} area in ${district}: ` +
        `${data.points.length} available observations.`;
    } catch (error) {
      if (requestId !== trendRequestId) return;
      trendStatus.textContent = error.message;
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
      fetch("/api/config"),
      fetch("/api/districts"),
    ]);
    if (!configResp.ok || !geoResp.ok) {
      throw new Error("Failed to load map configuration or district boundaries.");
    }

    const config = await configResp.json();
    state.geojsonData = await geoResp.json();
    initializeTrendFilters(config.years, state.geojsonData.features);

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
    compareYear1Select.addEventListener("change", updateComparison);
    compareYear2Select.addEventListener("change", updateComparison);

  }

  init().catch((err) => {
    console.error(err);
    selectionTitle.textContent = "Error loading map";
    selectionInfo.textContent = err.message;
  });
})();
