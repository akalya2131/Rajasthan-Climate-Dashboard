(() => {
  const geojson = JSON.parse(document.getElementById("district-geojson").textContent);
  const indexCatalogEl = document.getElementById("index-catalog");
  const indexCatalog = indexCatalogEl ? JSON.parse(indexCatalogEl.textContent) : {};
  const detail = document.getElementById("district-detail");
  const categoryFilter = document.getElementById("category-filter");
  const timePeriodFilter = document.getElementById("time-period-filter");
  const regionFilter = document.getElementById("region-filter");
  const indexFilter = document.getElementById("index-filter");
  const filterStatus = document.getElementById("filter-status");
  const startYear = document.getElementById("start-year");
  const endYear = document.getElementById("end-year");
  const trendCard = document.getElementById("trend-card");
  const trendHeading = document.getElementById("trend-heading");
  const trendSubtitle = document.getElementById("trend-subtitle");
  const trendEmpty = document.getElementById("trend-empty");
  const trendChartEl = document.getElementById("district-trend-chart");
  const exportCsvBtn = document.getElementById("export-csv-btn");
  const resetFiltersBtn = document.getElementById("reset-filters-btn");
  const totalDatasetYears = startYear.options.length || 75;
  const map = L.map("district-map", {
    center: [26.6, 73.8],
    zoom: 6,
    scrollWheelZoom: true,
    zoomControl: true,
    attributionControl: false,
    doubleClickZoom: true,
    dragging: true,
    touchZoom: true,
    zoomAnimation: true,
    fadeAnimation: true,
    markerZoomAnimation: true,
    minZoom: 6,
    maxZoom: 10,
    zoomSnap: 0.25,
    maxBoundsViscosity: 0.85,
    worldCopyJump: false,
  });
  const defaultStyle = { color: "#12345a", weight: 1.2, fillColor: "#b9dcf1", fillOpacity: 0.94 };
  const hoverStyle = { color: "#12345a", weight: 1.6, fillColor: "#e98b2a", fillOpacity: 0.96 };
  const selectedStyle = { color: "#102b4b", weight: 2.1, fillColor: "#dd751b", fillOpacity: 0.97 };
  const colorRamp = ["#deedf7", "#b9dcf1", "#7db7de", "#3e85b8", "#1d5687"];
  const noDataFillColor = "#e6edf2";
  const layersByDistrict = new Map();
  let selectedLayer = null;
  let districtLayerGroup;
  let currentIndexData = null;
  let activeRequestId = 0;

  function formatPeriod(start, end) {
    return start === end ? String(start) : `${start}–${end}`;
  }

  function currentCategory() {
    return categoryFilter ? categoryFilter.value : "precipitation";
  }

  function findIndexMeta(category, code) {
    const entries = indexCatalog[category];
    if (!Array.isArray(entries)) return null;
    return entries.find((entry) => entry.code === code) || null;
  }

  function isCountIndex(payload) {
    if (payload && typeof payload.is_count === "boolean") return payload.is_count;
    const meta = findIndexMeta(currentCategory(), indexFilter.value);
    return Boolean(meta && meta.is_count);
  }

  function formatValue(value, payload = currentIndexData, isAnnualPoint = false) {
    if (value === null || value === undefined || value === "") return "No data";
    const numeric = Number(value);
    if (!Number.isFinite(numeric)) return "No data";
    if (isCountIndex(payload) && (isAnnualPoint || (payload && payload.start_year === payload.end_year))) {
      return String(Math.round(numeric));
    }
    const category = (payload && payload.category) || currentCategory();
    return category === "temperature" ? numeric.toFixed(2) : numeric.toFixed(1);
  }

  function populateIndexOptions(category, preferredCode) {
    const entries = indexCatalog[category];
    if (!Array.isArray(entries) || !entries.length) return;
    indexFilter.innerHTML = "";
    for (const entry of entries) {
      const option = document.createElement("option");
      option.value = entry.code;
      option.dataset.unit = entry.unit || "";
      option.dataset.label = entry.label || "";
      option.textContent = entry.display_label || entry.code;
      indexFilter.appendChild(option);
    }
    const targetCode = entries.some((entry) => entry.code === preferredCode) ? preferredCode : entries[0].code;
    indexFilter.value = targetCode;
    indexFilter.setAttribute(
      "aria-label",
      category === "temperature" ? "Temperature indicator" : "Precipitation indicator"
    );
  }

  function selectedIndexLabel() {
    return indexFilter.options[indexFilter.selectedIndex].text;
  }

  function selectedIndexUnit() {
    const option = indexFilter.options[indexFilter.selectedIndex];
    return (currentIndexData && currentIndexData.unit) || (option && option.dataset.unit) || "";
  }

  function formatYearCoverage(start, end, totalYears = totalDatasetYears) {
    const selectedCount = end - start + 1;
    return `${selectedCount} of ${totalYears} years`;
  }

  function getDistrictFillColor(district) {
    if (!currentIndexData || !currentIndexData.values) return defaultStyle.fillColor;
    const value = currentIndexData.values[district];
    if (value === null || value === undefined || value === "" || !Number.isFinite(Number(value))) return noDataFillColor;
    const finiteValues = Object.values(currentIndexData.values)
      .filter((entry) => entry !== null && entry !== undefined && entry !== "")
      .map((entry) => Number(entry))
      .filter((entry) => Number.isFinite(entry));
    if (!finiteValues.length) return noDataFillColor;
    const min = Math.min(...finiteValues);
    const max = Math.max(...finiteValues);
    if (min === max) return colorRamp[2];
    const ratio = (value - min) / (max - min);
    const bucket = Math.min(colorRamp.length - 1, Math.floor(ratio * colorRamp.length));
    return colorRamp[bucket];
  }

  function styleForFeature(feature) {
    return { ...defaultStyle, fillColor: getDistrictFillColor(feature.properties.district_name) };
  }

  function tooltipContent(district) {
    if (!currentIndexData || !currentIndexData.values || !(district in currentIndexData.values)) {
      return district;
    }
    const value = currentIndexData.values[district];
    const unit = currentIndexData.unit || selectedIndexUnit();
    const period = formatPeriod(currentIndexData.start_year, currentIndexData.end_year);
    const formatted = value === null || value === undefined || value === "" || !Number.isFinite(Number(value))
      ? "No data"
      : `${formatValue(value, currentIndexData, false)} ${unit}`.trim();
    return `<strong>${district}</strong><br>${currentIndexData.index} (${period}): ${formatted}`;
  }

  function setDetail(district) {
    if (!district) {
      detail.innerHTML = "<p class=\"detail-label\">District selection</p><strong>No district selected</strong><p>Showing all 41 districts on the map. Select a district on the map or in the Region filter.</p>";
      return;
    }
    let indexHtml = "";
    if (currentIndexData && currentIndexData.values && district in currentIndexData.values) {
      const value = currentIndexData.values[district];
      const selectedYears = currentIndexData.end_year - currentIndexData.start_year + 1;
      const totalYears = currentIndexData.total_dataset_years || totalDatasetYears;
      const unit = currentIndexData.unit || selectedIndexUnit();
      const period = formatPeriod(currentIndexData.start_year, currentIndexData.end_year);
      const isSingleYear = currentIndexData.start_year === currentIndexData.end_year;
      const mode = isSingleYear ? (isCountIndex(currentIndexData) ? "Annual count" : "Annual value") : "Average";
      const valueText = value === null || value === undefined || value === "" || !Number.isFinite(Number(value))
        ? "<strong>No data available</strong>"
        : `<strong>${formatValue(value, currentIndexData, false)} ${unit}</strong> (${mode})`;
      indexHtml = `<p>${selectedIndexLabel()} (${period}): ${valueText}</p><p>Year coverage: ${selectedYears} of ${totalYears} years</p>`;
    }
    detail.innerHTML = `<p class="detail-label">District selection</p><strong>${district}</strong>${indexHtml}`;
  }

  function hideTrendChart() {
    if (trendCard) trendCard.hidden = true;
    if (trendEmpty) {
      trendEmpty.hidden = true;
      trendEmpty.textContent = "";
    }
    if (trendChartEl) {
      if (window.Plotly && typeof window.Plotly.purge === "function") {
        window.Plotly.purge(trendChartEl);
      }
      trendChartEl.hidden = false;
    }
  }

  function renderTrendChart(payload) {
    if (!trendCard || !trendChartEl) return;
    if (!payload || !payload.district || !Array.isArray(payload.time_series)) {
      hideTrendChart();
      return;
    }

    const district = payload.district;
    const indexCode = payload.index;
    const unit = payload.unit || selectedIndexUnit();
    const period = formatPeriod(payload.start_year, payload.end_year);
    const selectedYears = payload.end_year - payload.start_year + 1;
    const totalYears = payload.total_dataset_years || totalDatasetYears;
    const coverageText = formatYearCoverage(payload.start_year, payload.end_year, totalYears);
    const years = payload.time_series.map((entry) => entry.year);
    const values = payload.time_series.map((entry) => {
      if (entry.value === null || entry.value === undefined || entry.value === "") return null;
      const numeric = Number(entry.value);
      return Number.isFinite(numeric) ? numeric : null;
    });
    const validCount = values.filter((value) => value !== null).length;

    trendCard.hidden = false;
    if (trendHeading) {
      trendHeading.textContent = `${district} — ${indexCode} (${period})`;
    }

    if (validCount === 0) {
      if (window.Plotly && typeof window.Plotly.purge === "function") {
        window.Plotly.purge(trendChartEl);
      }
      trendChartEl.hidden = true;
      if (trendSubtitle) {
        trendSubtitle.textContent = `Year coverage: ${coverageText}.`;
      }
      if (trendEmpty) {
        trendEmpty.hidden = false;
        trendEmpty.textContent = `No valid ${indexCode} observations are available for ${district} (${period}). Missing values are not replaced with zero.`;
      }
      return;
    }

    if (trendEmpty) {
      trendEmpty.hidden = true;
      trendEmpty.textContent = "";
    }
    trendChartEl.hidden = false;
    if (trendSubtitle) {
      const missingCount = selectedYears - validCount;
      trendSubtitle.textContent = missingCount > 0
        ? `${selectedIndexLabel()} · Year coverage: ${coverageText} (${missingCount} missing shown as gaps).`
        : `${selectedIndexLabel()} · Year coverage: ${coverageText}.`;
    }

    if (!window.Plotly || typeof window.Plotly.react !== "function") {
      trendChartEl.hidden = true;
      if (trendEmpty) {
        trendEmpty.hidden = false;
        trendEmpty.textContent = "Interactive chart library failed to load. Check network access to Plotly.";
      }
      return;
    }

    const category = (payload && payload.category) || currentCategory();
    const hoverFormat = isCountIndex(payload)
      ? "%{y:.0f}"
      : (category === "temperature" ? "%{y:.2f}" : "%{y:.1f}");
    const trace = {
      type: "scatter",
      mode: "lines+markers",
      name: indexCode,
      x: years,
      y: values,
      connectgaps: false,
      line: { color: "#2f6f9e", width: 2.2 },
      marker: { color: "#12345a", size: 5.5 },
      hovertemplate: `Year %{x}<br>${indexCode}: ${hoverFormat} ${unit}<extra></extra>`,
    };

    const yAxisTitle = unit ? `${indexCode} (${unit})` : `${indexCode} value`;
    const layout = {
      title: {
        text: `${district} — ${indexCode} (${period})`,
        font: { family: "Georgia, 'Times New Roman', serif", size: 16, color: "#22313f" },
        x: 0.02,
      },
      margin: { t: 44, r: 20, b: 52, l: 64 },
      paper_bgcolor: "#ffffff",
      plot_bgcolor: "#fdfcf9",
      font: { family: "'Segoe UI', Arial, sans-serif", size: 12, color: "#22313f" },
      xaxis: {
        title: { text: "Year" },
        tickformat: "d",
        gridcolor: "#e8eef2",
        zeroline: false,
      },
      yaxis: {
        title: { text: yAxisTitle },
        gridcolor: "#e8eef2",
        zerolinecolor: "#d9e0e5",
        automargin: true,
      },
      hovermode: "closest",
    };

    window.Plotly.react(trendChartEl, [trace], layout, {
      responsive: true,
      displayModeBar: true,
      displaylogo: false,
      modeBarButtonsToRemove: [
        "zoom2d",
        "pan2d",
        "select2d",
        "lasso2d",
        "autoScale2d",
        "resetScale2d",
        "hoverClosestCartesian",
        "hoverCompareCartesian",
        "toggleSpikelines",
      ],
    });
  }

  function clearSelection() {
    if (selectedLayer) districtLayerGroup.resetStyle(selectedLayer);
    selectedLayer = null;
    regionFilter.value = "";
    setDetail(null);
    hideTrendChart();
    updateExportHref();
    map.flyToBounds(districtLayerGroup.getBounds(), { padding: [18, 18], duration: 0.55 });
    refreshIndexData();
  }

  function selectDistrict(district, zoomToDistrict) {
    const districtLayer = layersByDistrict.get(district);
    if (!districtLayer) return;
    if (selectedLayer && selectedLayer !== districtLayer) districtLayerGroup.resetStyle(selectedLayer);
    selectedLayer = districtLayer;
    selectedLayer.setStyle(selectedStyle);
    regionFilter.value = district;
    setDetail(district);
    updateExportHref();
    if (zoomToDistrict) map.flyToBounds(selectedLayer.getBounds(), { padding: [24, 24], maxZoom: 8, duration: 0.45 });
    refreshIndexData();
  }

  districtLayerGroup = L.geoJSON(geojson, {
    style: styleForFeature,
    onEachFeature(feature, districtLayer) {
      const district = feature.properties.district_name;
      layersByDistrict.set(district, districtLayer);
      districtLayer.bindTooltip(district, { sticky: true, direction: "top" });
      districtLayer.on({
        mouseover() { if (districtLayer !== selectedLayer) districtLayer.setStyle(hoverStyle); },
        mouseout() { if (districtLayer !== selectedLayer) districtLayerGroup.resetStyle(districtLayer); },
        click() { selectDistrict(district, true); },
      });
    },
  });

  function exteriorBoundaryLines(featureCollection) {
    const segments = new Map();
    const key = ([x, y]) => `${x.toFixed(8)},${y.toFixed(8)}`;
    for (const feature of featureCollection.features) {
      for (const polygon of feature.geometry.coordinates) {
        for (const ring of polygon) {
          for (let index = 0; index < ring.length - 1; index += 1) {
            const start = key(ring[index]);
            const end = key(ring[index + 1]);
            const id = start < end ? `${start}|${end}` : `${end}|${start}`;
            const segment = segments.get(id) || { count: 0, start: ring[index], end: ring[index + 1] };
            segment.count += 1;
            segments.set(id, segment);
          }
        }
      }
    }
    return [...segments.values()].filter((segment) => segment.count === 1).map((segment) => [segment.start, segment.end]);
  }

  const rajasthanBounds = districtLayerGroup.getBounds();
  map.fitBounds(rajasthanBounds, { padding: [18, 18], animate: false });
  map.setMaxBounds(rajasthanBounds.pad(0.16));

  districtLayerGroup.addTo(map);
  L.polyline(exteriorBoundaryLines(geojson).map((line) => line.map(([lng, lat]) => [lat, lng])), {
    color: "#102b4b", weight: 2.7, opacity: 1, interactive: false,
  }).addTo(map);

  function updateStatusText(payload) {
    const label = selectedIndexLabel();
    const period = formatPeriod(payload.start_year, payload.end_year);
    const totalYears = payload.total_dataset_years || totalDatasetYears;
    const coverage = formatYearCoverage(payload.start_year, payload.end_year, totalYears);
    filterStatus.textContent = `${label} (${period}; ${coverage})`;
  }

  function currentQueryParams() {
    const params = new URLSearchParams({
      category: currentCategory(),
      time_period: timePeriodFilter ? timePeriodFilter.value : "historical",
      index: indexFilter.value,
      start_year: startYear.value,
      end_year: endYear.value,
    });
    if (regionFilter.value) params.set("district", regionFilter.value);
    return params;
  }

  function apiUrl() {
    const qs = currentQueryParams().toString();
    return currentCategory() === "temperature"
      ? `/api/temperature-indices?${qs}`
      : `/api/rainfall-indices?${qs}`;
  }

  function exportCsvUrl() {
    const qs = currentQueryParams().toString();
    return currentCategory() === "temperature"
      ? `/api/temperature-indices/export?${qs}`
      : `/api/rainfall-indices/export?${qs}`;
  }

  function updateExportHref() {
    if (exportCsvBtn) {
      exportCsvBtn.href = exportCsvUrl();
    }
  }

  async function refreshIndexData() {
    const start = startYear.value;
    const end = endYear.value;
    updateExportHref();

    const requestId = ++activeRequestId;
    const coverage = formatYearCoverage(Number(start), Number(end));
    filterStatus.textContent = `Loading ${selectedIndexLabel()} (${formatPeriod(Number(start), Number(end))}; ${coverage})...`;

    try {
      const response = await fetch(apiUrl());
      const payload = await response.json();
      if (requestId !== activeRequestId) return;
      if (!response.ok) {
        throw new Error(payload.error || "Unable to load index data.");
      }

      currentIndexData = payload;
      layersByDistrict.forEach((layer, district) => {
        if (layer === selectedLayer) {
          layer.setStyle(selectedStyle);
        } else {
          districtLayerGroup.resetStyle(layer);
        }
        layer.setTooltipContent(tooltipContent(district));
      });
      updateStatusText(payload);
      if (selectedLayer) {
        setDetail(selectedLayer.feature.properties.district_name);
      }
      renderTrendChart(payload);
    } catch (error) {
      if (requestId !== activeRequestId) return;
      hideTrendChart();
      filterStatus.textContent = error.message || "Unable to load rainfall index data.";
    }
  }

  function resetFilters() {
    categoryFilter.value = "precipitation";
    populateIndexOptions("precipitation", "PRCP");
    if (timePeriodFilter) timePeriodFilter.value = "historical";
    indexFilter.value = "PRCP";
    regionFilter.value = "";
    startYear.value = startYear.options[0].value;
    endYear.value = endYear.options[endYear.options.length - 1].value;
    clearSelection();
  }

  regionFilter.addEventListener("change", () => regionFilter.value ? selectDistrict(regionFilter.value, true) : clearSelection());
  categoryFilter.addEventListener("change", () => {
    const category = currentCategory();
    populateIndexOptions(category, category === "temperature" ? "Tmax" : "PRCP");
    refreshIndexData();
  });
  if (timePeriodFilter) {
    timePeriodFilter.addEventListener("change", () => {
      if (timePeriodFilter.value === "historical") refreshIndexData();
    });
  }
  indexFilter.addEventListener("change", refreshIndexData);
  function constrainRange() { if (Number(startYear.value) > Number(endYear.value)) endYear.value = startYear.value; }
  startYear.addEventListener("change", () => {
    constrainRange();
    refreshIndexData();
  });
  endYear.addEventListener("change", () => {
    if (Number(endYear.value) < Number(startYear.value)) startYear.value = endYear.value;
    refreshIndexData();
  });
  if (resetFiltersBtn) resetFiltersBtn.addEventListener("click", resetFilters);
  new ResizeObserver(() => map.invalidateSize({ pan: false, debounceMoveend: true })).observe(document.getElementById("district-map"));
  if (exportCsvBtn) exportCsvBtn.addEventListener("click", updateExportHref);
  updateExportHref();
  refreshIndexData();
})();
