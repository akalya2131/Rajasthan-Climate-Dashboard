(() => {
  const geojson = JSON.parse(document.getElementById("district-geojson").textContent);
  const indexCatalogEl = document.getElementById("index-catalog");
  const indexCatalog = indexCatalogEl ? JSON.parse(indexCatalogEl.textContent) : {};
  const detail = document.getElementById("district-detail");
  const categoryFilter = document.getElementById("category-filter");
  // Read the requested climate category from the URL
const requestedCategory = new URLSearchParams(window.location.search)
    .get("category")
    ?.toLowerCase();

if (
    categoryFilter &&
    ["precipitation", "temperature"].includes(requestedCategory)
) {
    categoryFilter.value = requestedCategory;
}
  const categoryButtons = Array.from(document.querySelectorAll("[data-category-option]"));
  const timePeriodFilter = document.getElementById("time-period-filter");
  const regionFilter = document.getElementById("region-filter");
  const indexFilter = document.getElementById("index-filter");
  const filterStatus = document.getElementById("filter-status");
  const retryFetchBtn = document.getElementById("retry-fetch-btn");
  const startYear = document.getElementById("start-year");
  const endYear = document.getElementById("end-year");
  const rangeTrackFill = document.getElementById("range-track-fill");
  const rangeCoverageCaption = document.getElementById("range-coverage-caption");
  const referenceBaselineNote = document.getElementById("reference-baseline-note");

  const filterSidebar = document.getElementById("filter-sidebar");
  const dashboardShell = document.querySelector(".dashboard-shell");
  const filterSidebarToggle = document.getElementById("filter-sidebar-toggle");
  const navigationMenu = document.getElementById("navigation-menu");

  const summaryAvgLabel = document.getElementById("summary-avg-label");
  const summaryAvgValue = document.getElementById("summary-avg-value");
  const summaryAvgMeta = document.getElementById("summary-avg-meta");
  const summaryMaxValue = document.getElementById("summary-max-value");
  const summaryMaxMeta = document.getElementById("summary-max-meta");
  const summaryMinValue = document.getElementById("summary-min-value");
  const summaryMinMeta = document.getElementById("summary-min-meta");
  const summaryRangeValue = document.getElementById("summary-range-value");
  const summaryRangeMeta = document.getElementById("summary-range-meta");

  const legendIndexTag = document.getElementById("legend-index-tag");
  const legendMinEl = document.getElementById("legend-min");
  const legendMaxEl = document.getElementById("legend-max");
  const legendSwatchesEl = document.getElementById("legend-swatches");

  const trendCard = document.getElementById("trend-card");
  const trendHeading = document.getElementById("trend-heading");
  const trendSubtitle = document.getElementById("trend-subtitle");
  const trendEmpty = document.getElementById("trend-empty");
  const trendChartEl = document.getElementById("district-trend-chart");
  
  const scenarioComparisonCard = document.getElementById("scenario-comparison-card");
const scenarioComparisonSubtitle = document.getElementById("scenario-comparison-subtitle");
const scenarioComparisonStatus = document.getElementById("scenario-comparison-status");
const scenarioComparisonChart = document.getElementById("scenario-comparison-chart");

let comparisonRequestId = 0;

  const insightsSubtitle = document.getElementById("insights-subtitle");
  const insightPeakValue = document.getElementById("insight-peak-value");
  const insightPeakMeta = document.getElementById("insight-peak-meta");
  const insightLowValue = document.getElementById("insight-low-value");
  const insightLowMeta = document.getElementById("insight-low-meta");
  const insightDiffValue = document.getElementById("insight-diff-value");
  const insightDiffMeta = document.getElementById("insight-diff-meta");

  const exportCsvBtn = document.getElementById("export-csv-btn");
  const resetFiltersBtn = document.getElementById("reset-filters-btn");
  const heroTempImg = document.getElementById("hero-img-temperature");
  const TIME_PERIODS = {
    historical: { start: 1951, end: 2025 },
    ssp245: { start: 2026, end: 2100 },
    ssp585: { start: 2026, end: 2100 },
  };
  let totalDatasetYears = startYear.options.length || 75;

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

  const THEME_CONFIG = {
    precipitation: {
      defaultStyle: { color: "#26384D", weight: 1.15, fillColor: "#1a4f78", fillOpacity: 0.92 },
      hoverStyle: { color: "#F1F5F9", weight: 1.8, fillColor: "#38BDF8", fillOpacity: 0.96 },
      selectedStyle: { color: "#F1F5F9", weight: 2.2, fillColor: "#F0B66A", fillOpacity: 0.97 },
      ramp: ["#143352", "#1a4f78", "#1f749c", "#26a2b5", "#2DD4BF"],
      noDataFill: "#1e293b",
      boundaryColor: "#38BDF8",
      chart: {
        paperBg: "#111F33",
        plotBg: "#0D1728",
        titleColor: "#F1F5F9",
        tickColor: "#94A3B8",
        gridColor: "#1c2e45",
        lineAxisColor: "#26384D",
        lineColor: "#38BDF8",
        markerColor: "#2DD4BF",
        markerBorder: "#0D1728",
        hoverBg: "#172941",
        hoverBorder: "#334C68",
        hoverText: "#F1F5F9",
      },
    },
    temperature: {
      defaultStyle: { color: "#5C2B22", weight: 1.15, fillColor: "#E76F32", fillOpacity: 0.92 },
      hoverStyle: { color: "#FFF4EB", weight: 2.0, fillColor: "#FFD08A", fillOpacity: 0.96 },
      selectedStyle: { color: "#FFF4EB", weight: 2.4, fillColor: "#FF784F", fillOpacity: 0.98 },
      ramp: ["#FFF0B3", "#FFD166", "#F89B45", "#E76F32", "#B83227"],
      noDataFill: "#3D2C28",
      boundaryColor: "#FFB36B",
      chart: {
        paperBg: "#321813",
        plotBg: "#240D0B",
        titleColor: "#FFF4EB",
        tickColor: "#E8B8A0",
        gridColor: "#48221C",
        lineAxisColor: "#713B2B",
        lineColor: "#FF784F",
        markerColor: "#FFD08A",
        markerBorder: "#240D0B",
        hoverBg: "#48221C",
        hoverBorder: "#8F4D39",
        hoverText: "#FFF4EB",
      },
    },
  };

  const layersByDistrict = new Map();
  const customSelectRegistry = new Map();
  let openDropdown = null;
  let selectedLayer = null;
  let districtLayerGroup;
  let currentIndexData = null;
  let activeRequestId = 0;
  let activeAbortController = null;
  let unavailableScenarioMessage = "";

  function currentCategory() {
    return categoryFilter ? categoryFilter.value : "precipitation";
  }


function syncMapCursor(category = currentCategory()) {
    const mapElement = document.getElementById("district-map");
    if (!mapElement) return;

    mapElement.classList.toggle(
        "map-cursor-precipitation",
        category === "precipitation"
    );

    mapElement.classList.toggle(
        "map-cursor-temperature",
        category === "temperature"
    );
}


  function isPayloadAligned(payload = currentIndexData) {
    return Boolean(
      payload &&
      payload.category === currentCategory() &&
      payload.time_period === (timePeriodFilter ? timePeriodFilter.value : "historical") &&
      payload.index === indexFilter.value
    );
  }

  function activeThemeName(category = currentCategory()) {
    return category === "temperature" ? "temperature" : "precipitation";
  }

  function activeThemeConfig(category = currentCategory()) {
    return THEME_CONFIG[activeThemeName(category)];
  }

  function activeColorRamp() {
    return activeThemeConfig().ramp;
  }

  function syncCustomSelect(selectEl, { rebuild = false } = {}) {
    const ctrl = customSelectRegistry.get(selectEl);
    if (!ctrl) return;
    if (rebuild) {
      ctrl.rebuildOptions();
    } else {
      ctrl.syncSelected();
    }
  }

  function enhanceSelect(selectEl, { minMenuWidth = 260 } = {}) {
    if (!selectEl || customSelectRegistry.has(selectEl)) return;
    const host = selectEl.closest(".select-control") || selectEl.parentElement;
    if (!host) return;

    selectEl.classList.add("visually-hidden");
    selectEl.tabIndex = -1;
    selectEl.setAttribute("aria-hidden", "true");

    const trigger = document.createElement("button");
    trigger.type = "button";
    trigger.className = "custom-select-trigger";
    trigger.setAttribute("aria-haspopup", "listbox");
    trigger.setAttribute("aria-expanded", "false");
    trigger.setAttribute("aria-controls", `${selectEl.id}-menu`);
    trigger.setAttribute("aria-label", selectEl.getAttribute("aria-label") || "");

    const valueSpan = document.createElement("span");
    valueSpan.className = "custom-select-value";

    const chevron = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    chevron.setAttribute("class", "custom-select-chevron");
    chevron.setAttribute("width", "14");
    chevron.setAttribute("height", "14");
    chevron.setAttribute("viewBox", "0 0 14 14");
    chevron.setAttribute("fill", "none");
    chevron.setAttribute("aria-hidden", "true");
    const chevronPath = document.createElementNS("http://www.w3.org/2000/svg", "path");
    chevronPath.setAttribute("d", "M3.5 5.25L7 8.75L10.5 5.25");
    chevronPath.setAttribute("stroke", "currentColor");
    chevronPath.setAttribute("stroke-width", "1.6");
    chevronPath.setAttribute("stroke-linecap", "round");
    chevronPath.setAttribute("stroke-linejoin", "round");
    chevron.appendChild(chevronPath);

    trigger.appendChild(valueSpan);
    trigger.appendChild(chevron);
    selectEl.insertAdjacentElement("afterend", trigger);

    const menu = document.createElement("div");
    menu.id = `${selectEl.id}-menu`;
    menu.className = "custom-select-menu";
    menu.setAttribute("role", "listbox");
    menu.setAttribute("aria-hidden", "true");
    document.body.appendChild(menu);

    const labelEl = selectEl.id ? document.querySelector(`label[for="${selectEl.id}"]`) : null;
    let optionButtons = [];
    let focusedIdx = -1;

    function setFocusedIndex(nextIdx) {
      if (!optionButtons.length) {
        focusedIdx = -1;
        return;
      }
      const clamped = Math.max(0, Math.min(optionButtons.length - 1, nextIdx));
      focusedIdx = clamped;
      optionButtons.forEach((btn, idx) => {
        btn.classList.toggle("is-focused", idx === clamped);
      });
      optionButtons[clamped].scrollIntoView({ block: "nearest" });
    }

    function syncSelected() {
      const selectedIdx = selectEl.selectedIndex;
      const selectedOption = selectedIdx >= 0 ? selectEl.options[selectedIdx] : null;
      valueSpan.textContent = selectedOption ? selectedOption.textContent : "";
      trigger.setAttribute("aria-label", selectEl.getAttribute("aria-label") || "");
      const currentVal = selectEl.value;
      optionButtons.forEach((btn) => {
        const isSel = btn.dataset.value === currentVal;
        btn.classList.toggle("is-selected", isSel);
        btn.setAttribute("aria-selected", isSel ? "true" : "false");
      });
    }

    function positionMenu() {
      const rect = trigger.getBoundingClientRect();
      const viewportW = window.innerWidth;
      const viewportH = window.innerHeight;
      const width = Math.min(Math.max(rect.width, minMenuWidth), viewportW - 24);
      const left = Math.max(12, Math.min(rect.left, viewportW - width - 12));
      const spaceBelow = viewportH - rect.bottom - 10;
      const spaceAbove = rect.top - 10;
      const openAbove = spaceBelow < 220 && spaceAbove > spaceBelow;
      const maxH = Math.max(140, Math.min(320, Math.floor((openAbove ? spaceAbove : spaceBelow) - 6)));

      menu.style.width = `${width}px`;
      menu.style.left = `${left}px`;
      menu.style.maxHeight = `${maxH}px`;
      if (openAbove) {
        menu.dataset.placement = "top";
        menu.style.top = "auto";
        menu.style.bottom = `${viewportH - rect.top + 6}px`;
      } else {
        menu.dataset.placement = "bottom";
        menu.style.bottom = "auto";
        menu.style.top = `${rect.bottom + 6}px`;
      }
    }

    function close({ returnFocus = false } = {}) {
      if (!menu.classList.contains("is-open")) return;
      menu.classList.remove("is-open");
      menu.setAttribute("aria-hidden", "true");
      trigger.setAttribute("aria-expanded", "false");
      optionButtons.forEach((btn) => btn.classList.remove("is-focused"));
      focusedIdx = -1;
      if (openDropdown === api) {
        openDropdown = null;
      }
      if (returnFocus) {
        trigger.focus();
      }
    }

    function open() {
      if (openDropdown && openDropdown !== api) {
        openDropdown.close();
      }
      syncSelected();
      positionMenu();
      menu.classList.add("is-open");
      menu.setAttribute("aria-hidden", "false");
      trigger.setAttribute("aria-expanded", "true");
      openDropdown = api;
      const selectedIdx = Math.max(0, selectEl.selectedIndex);
      focusedIdx = selectedIdx;
      requestAnimationFrame(() => {
        const selectedBtn = optionButtons[selectedIdx];
        if (selectedBtn) {
          selectedBtn.scrollIntoView({ block: "nearest" });
        }
      });
    }

    function selectByValue(nextValue) {
      const changed = selectEl.value !== nextValue;
      selectEl.value = nextValue;
      syncSelected();
      close({ returnFocus: true });
      if (changed) {
        selectEl.dispatchEvent(new Event("change", { bubbles: true }));
      }
    }

    function rebuildOptions() {
      menu.innerHTML = "";
      optionButtons = [];
      for (const opt of Array.from(selectEl.options)) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "custom-select-option";
        btn.setAttribute("role", "option");
        btn.dataset.value = opt.value;
        btn.setAttribute("aria-selected", "false");

        const labelSpan = document.createElement("span");
        labelSpan.className = "custom-select-option-label";
        labelSpan.textContent = opt.textContent;

        const checkSvg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
        checkSvg.setAttribute("class", "custom-select-check");
        checkSvg.setAttribute("width", "14");
        checkSvg.setAttribute("height", "14");
        checkSvg.setAttribute("viewBox", "0 0 14 14");
        checkSvg.setAttribute("fill", "none");
        checkSvg.setAttribute("aria-hidden", "true");
        const checkPath = document.createElementNS("http://www.w3.org/2000/svg", "path");
        checkPath.setAttribute("d", "M3 7.2L5.7 9.9L11 4.4");
        checkPath.setAttribute("stroke", "currentColor");
        checkPath.setAttribute("stroke-width", "1.8");
        checkPath.setAttribute("stroke-linecap", "round");
        checkPath.setAttribute("stroke-linejoin", "round");
        checkSvg.appendChild(checkPath);

        btn.appendChild(labelSpan);
        btn.appendChild(checkSvg);
        btn.addEventListener("click", () => selectByValue(opt.value));
        menu.appendChild(btn);
        optionButtons.push(btn);
      }
      syncSelected();
    }

    trigger.addEventListener("click", () => {
      if (menu.classList.contains("is-open")) {
        close();
      } else {
        open();
      }
    });

    trigger.addEventListener("keydown", (event) => {
      const isOpen = menu.classList.contains("is-open");
      if (event.key === "ArrowDown") {
        event.preventDefault();
        if (!isOpen) open();
        else setFocusedIndex(focusedIdx + 1);
      } else if (event.key === "ArrowUp") {
        event.preventDefault();
        if (!isOpen) open();
        else setFocusedIndex(focusedIdx - 1);
      } else if (event.key === "Home" && isOpen) {
        event.preventDefault();
        setFocusedIndex(0);
      } else if (event.key === "End" && isOpen) {
        event.preventDefault();
        setFocusedIndex(optionButtons.length - 1);
      } else if ((event.key === "Enter" || event.key === " ") && isOpen) {
        event.preventDefault();
        const activeBtn = optionButtons[focusedIdx >= 0 ? focusedIdx : Math.max(0, selectEl.selectedIndex)];
        if (activeBtn) selectByValue(activeBtn.dataset.value);
        else close({ returnFocus: true });
      } else if (event.key === "Escape" && isOpen) {
        event.preventDefault();
        close({ returnFocus: true });
      } else if (event.key === "Tab" && isOpen) {
        close();
      }
    });

    if (labelEl) {
      labelEl.addEventListener("click", (event) => {
        event.preventDefault();
        trigger.focus();
        if (!menu.classList.contains("is-open")) open();
      });
    }

    selectEl.addEventListener("change", syncSelected);

    const api = { trigger, menu, labelEl, rebuildOptions, syncSelected, positionMenu, close };
    customSelectRegistry.set(selectEl, api);
    rebuildOptions();
  }

  function applyTheme(category) {
    const themeName = activeThemeName(category);
    const cfg = THEME_CONFIG[themeName];
    document.documentElement.dataset.theme = themeName;

    const precipVid = document.getElementById("footer-video-precipitation");
    const tempVid = document.getElementById("footer-video-temperature");
    if (precipVid && tempVid) {
      const isTemp = themeName === "temperature";
      precipVid.classList.toggle("is-active", !isTemp);
      tempVid.classList.toggle("is-active", isTemp);
      if (isTemp) {
        tempVid.play().catch(() => {});
        precipVid.pause();
      } else {
        precipVid.play().catch(() => {});
        tempVid.pause();
      }
    }

    if (districtLayerGroup) {
      layersByDistrict.forEach((layer) => {
        if (layer === selectedLayer) {
          layer.setStyle(cfg.selectedStyle);
        } else {
          districtLayerGroup.resetStyle(layer);
        }
      });
    }
    updateMapLegend(isPayloadAligned() ? currentIndexData : null);
  }

  function formatPeriod(start, end) {
    return start === end ? String(start) : `${start}\u2013${end}`;
  }

  function syncCategoryButtons(category) {
    for (const button of categoryButtons) {
      const active = button.dataset.categoryOption === category;
      button.classList.toggle("is-active", active);
      button.setAttribute("aria-pressed", active ? "true" : "false");
    }
  }

  let sidebarResizeTimer = 0;

  function resizeChartsAndMap() {
    if (mapEl) {
      map.invalidateSize({ pan: false });
      const width = Math.round(mapEl.getBoundingClientRect().width);
      if (width) {
        lastMapWidth = width;
      }
      if (!selectedLayer) {
        map.fitBounds(rajasthanBounds, { padding: [9, 9], animate: false });
      }
    }

    if (window.Plotly && window.Plotly.Plots && typeof window.Plotly.Plots.resize === "function") {
      if (trendCard && !trendCard.hidden && trendChartEl && !trendChartEl.hidden) {
        window.Plotly.Plots.resize(trendChartEl);
      }
      if (scenarioComparisonCard && !scenarioComparisonCard.hidden && scenarioComparisonChart && !scenarioComparisonChart.hidden) {
        window.Plotly.Plots.resize(scenarioComparisonChart);
      }
    }
  }

  function scheduleSidebarLayoutRefresh() {
    window.clearTimeout(sidebarResizeTimer);
    const prefersReducedMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (prefersReducedMotion) {
      requestAnimationFrame(resizeChartsAndMap);
      return;
    }
    sidebarResizeTimer = window.setTimeout(() => {
      sidebarResizeTimer = 0;
      resizeChartsAndMap();
    }, 340);
  }

  function setDrawerOpen(isOpen, { returnFocus = false, skipResize = false } = {}) {
    if (!filterSidebar || !dashboardShell) return;

    const wasOpen = !dashboardShell.classList.contains("sidebar-collapsed");

    if (!isOpen && openDropdown) {
      openDropdown.close();
    }

    dashboardShell.classList.toggle("sidebar-collapsed", !isOpen);

    filterSidebar.inert = !isOpen;
    filterSidebar.setAttribute("aria-hidden", String(!isOpen));

    if (filterSidebarToggle) {
      const label = isOpen ? "Close filters" : "Open filters";
      filterSidebarToggle.classList.toggle("active", isOpen);
      filterSidebarToggle.setAttribute("aria-expanded", String(isOpen));
      filterSidebarToggle.setAttribute("aria-controls", "filter-sidebar");
      filterSidebarToggle.setAttribute("aria-label", label);
      filterSidebarToggle.setAttribute("title", label);
    }

    if (returnFocus && !isOpen && filterSidebarToggle) {
      filterSidebarToggle.focus();
    }

    if (!skipResize && wasOpen !== isOpen) {
      scheduleSidebarLayoutRefresh();
    }
  }
  function updateRangeIndicator() {
    if (!startYear || !endYear) return;
    const totalSteps = Math.max(1, startYear.options.length - 1);
    const startIdx = Math.max(0, startYear.selectedIndex);
    const endIdx = Math.max(startIdx, endYear.selectedIndex);
    const leftPct = (startIdx / totalSteps) * 100;
    const rawWidthPct = ((endIdx - startIdx) / totalSteps) * 100;
    const widthPct = Math.max(rawWidthPct, 4);
    const clampedLeft = Math.min(leftPct, 100 - widthPct);

    if (rangeTrackFill) {
      rangeTrackFill.style.left = `${clampedLeft}%`;
      rangeTrackFill.style.width = `${widthPct}%`;
    }
    if (rangeCoverageCaption) {
      rangeCoverageCaption.textContent = `${formatYearCoverage(Number(startYear.value), Number(endYear.value))} selected`;
    }
  }

  function setYearOptions(periodKey) {
    const period = TIME_PERIODS[periodKey] || TIME_PERIODS.historical;
    const years = Array.from({ length: period.end - period.start + 1 }, (_, index) => period.start + index);
    for (const select of [startYear, endYear]) {
      select.innerHTML = "";
      for (const year of years) {
        const option = document.createElement("option");
        option.value = String(year);
        option.textContent = String(year);
        select.appendChild(option);
      }
    }
    startYear.value = String(period.start);
    endYear.value = String(period.end);
    totalDatasetYears = years.length;
    syncCustomSelect(startYear, { rebuild: true });
    syncCustomSelect(endYear, { rebuild: true });
    updateRangeIndicator();
  }

  function updateReferenceBaseline() {
    if (!referenceBaselineNote) return;
    const baseline = (timePeriodFilter && timePeriodFilter.value !== "historical") ? "2001â€“2025" : "1951â€“1975";
    referenceBaselineNote.textContent = `Reference baseline: ${baseline} ·`;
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
    const aligned = payload && isPayloadAligned(payload) ? payload : null;
    if (isCountIndex(aligned) && (isAnnualPoint || (aligned && aligned.start_year === aligned.end_year))) {
      return String(Math.round(numeric));
    }
    return numeric.toFixed(1);
  }

  function formatValueWithUnit(value, payload = currentIndexData, isAnnualPoint = false) {
    const formatted = formatValue(value, payload, isAnnualPoint);
    if (formatted === "No data") return formatted;
    const aligned = payload && isPayloadAligned(payload) ? payload : null;
    const unit = (aligned && aligned.unit) || selectedIndexUnit();
    return unit ? `${formatted} ${unit}` : formatted;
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
    syncCustomSelect(indexFilter, { rebuild: true });
  }

  function selectedIndexLabel() {
    const option = indexFilter.selectedIndex >= 0 ? indexFilter.options[indexFilter.selectedIndex] : null;
    return option ? option.text : indexFilter.value;
  }

  function selectedIndexUnit() {
    const option = indexFilter.selectedIndex >= 0 ? indexFilter.options[indexFilter.selectedIndex] : null;
    if (isPayloadAligned() && currentIndexData.unit) {
      return currentIndexData.unit;
    }
    return (option && option.dataset.unit) || "";
  }

  function formatYearCoverage(start, end, totalYears = totalDatasetYears) {
    const selectedCount = end - start + 1;
    return `${selectedCount} of ${totalYears} years`;
  }

  function finiteDistrictEntries(payload) {
    if (!payload || !payload.values) return [];
    return Object.entries(payload.values)
      .filter(([, val]) => val !== null && val !== undefined && val !== "" && Number.isFinite(Number(val)))
      .map(([district, val]) => [district, Number(val)]);
  }

  function getDistrictFillColor(district) {
    const cfg = activeThemeConfig();
    const ramp = cfg.ramp;
    if (!isPayloadAligned() || !currentIndexData.values) return ramp[1];
    const value = currentIndexData.values[district];
    if (value === null || value === undefined || value === "" || !Number.isFinite(Number(value))) return cfg.noDataFill;
    const finiteValues = finiteDistrictEntries(currentIndexData).map(([, numeric]) => numeric);
    if (!finiteValues.length) return cfg.noDataFill;
    const min = Math.min(...finiteValues);
    const max = Math.max(...finiteValues);
    if (min === max) return ramp[2];
    const ratio = (Number(value) - min) / (max - min);
    const bucket = Math.min(ramp.length - 1, Math.floor(ratio * ramp.length));
    return ramp[bucket];
  }

  function updateMapLegend(payload) {
    if (!legendSwatchesEl || !legendMinEl || !legendMaxEl) return;
    const ramp = activeColorRamp();
    legendSwatchesEl.innerHTML = "";
    for (const hex of ramp) {
      const swatch = document.createElement("span");
      swatch.className = "legend-swatch";
      swatch.style.backgroundColor = hex;
      legendSwatchesEl.appendChild(swatch);
    }

    const activeCode = (payload && payload.index) || indexFilter.value;
    const activeUnit = (payload && payload.unit) || selectedIndexUnit();
    if (legendIndexTag) {
      legendIndexTag.textContent = activeUnit ? `${activeCode} (${activeUnit})` : activeCode;
    }

    const entries = finiteDistrictEntries(payload);
    if (!entries.length) {
      legendMinEl.textContent = "â€”";
      legendMaxEl.textContent = "â€”";
      return;
    }
    const vals = entries.map(([, val]) => val);
    legendMinEl.textContent = formatValueWithUnit(Math.min(...vals), payload, false);
    legendMaxEl.textContent = formatValueWithUnit(Math.max(...vals), payload, false);
  }

  function styleForFeature(feature) {
    return { ...activeThemeConfig().defaultStyle, fillColor: getDistrictFillColor(feature.properties.district_name) };
  }

  function tooltipContent(district) {
    if (unavailableScenarioMessage) return `<strong>${district}</strong><br>Projection data unavailable`;
    if (!isPayloadAligned() || !currentIndexData.values || !(district in currentIndexData.values)) {
      return district;
    }
    const value = currentIndexData.values[district];
    const period = formatPeriod(currentIndexData.start_year, currentIndexData.end_year);
    const formatted = formatValueWithUnit(value, currentIndexData, false);
    return `<strong>${district}</strong><br>${currentIndexData.index} (${period}): ${formatted}`;
  }

  
function setDetail(district) {
  if (!district) {
    detail.innerHTML = `
      <p class="detail-label">District selection</p>
      <strong>No district selected</strong>
      <p>Showing the available districts. Select a district on the map or in the Region filter to compare historical and future scenarios.</p>
    `;
    return;
  }

  let indexHtml = "";

  if (unavailableScenarioMessage) {
    indexHtml = `
      <div class="detail-metric">
        <p>${selectedIndexLabel()}</p>
        <strong>â€”</strong>
        <span>${unavailableScenarioMessage}</span>
      </div>
    `;
  } else if (
    isPayloadAligned() &&
    currentIndexData.values &&
    district in currentIndexData.values
  ) {
    const value = currentIndexData.values[district];
    const selectedYears =
      currentIndexData.end_year - currentIndexData.start_year + 1;
    const totalYears =
      currentIndexData.total_dataset_years || totalDatasetYears;
    const period = formatPeriod(
      currentIndexData.start_year,
      currentIndexData.end_year
    );
    const isSingleYear =
      currentIndexData.start_year === currentIndexData.end_year;
    const mode = isSingleYear
      ? (isCountIndex(currentIndexData) ? "Annual count" : "Annual value")
      : "Average";

    const valueText =
      value === null ||
      value === undefined ||
      value === "" ||
      !Number.isFinite(Number(value))
        ? "<strong>No data available</strong>"
        : `<strong>${formatValueWithUnit(value, currentIndexData, false)}</strong><span>${mode}</span>`;

    indexHtml = `
      <div class="detail-metric">
        <p>${selectedIndexLabel()} (${period})</p>
        ${valueText}
      </div>
      <p>Year coverage: ${selectedYears} of ${totalYears} years</p>
    `;
  } else {
    const period = formatPeriod(
      Number(startYear.value),
      Number(endYear.value)
    );

    indexHtml = `
      <div class="detail-metric">
        <p>${selectedIndexLabel()} (${period})</p>
        <strong>â€”</strong>
        <span>Loading index data</span>
      </div>
    `;
  }

  const yearOptions = Array.from({ length: 150 }, (_, i) => {
    const year = 1951 + i;
    return `<option value="${year}">${year}</option>`;
  }).join("");

  detail.innerHTML = `
    <p class="detail-label">District selection</p>
    <strong>${district}</strong>

    ${indexHtml}

    <div class="comparison-controls">
      <p class="comparison-control-label">Comparison year range</p>

      <div class="comparison-year-fields">
        <label>
          From Year
          <select id="comparison-start-year">
            ${yearOptions}
          </select>
        </label>

        <label>
          To Year
          <select id="comparison-end-year">
            ${yearOptions}
          </select>
        </label>
      </div>

      <button
        type="button"
        id="scenario-comparison-btn"
        class="comparison-button"
      >
        Compare Historical &amp; Future Scenarios
      </button>
    </div>

    <button type="button" class="detail-clear-btn">
      Clear selection
    </button>
  `;

  detail.querySelector("#comparison-start-year").value = "1951";
  detail.querySelector("#comparison-end-year").value = "2100";

  const clearBtn = detail.querySelector(".detail-clear-btn");

  if (clearBtn) {
    clearBtn.addEventListener("click", clearSelection);
  }
}

  function setSummaryLoadingState(message) {
    const start = Number(startYear.value);
    const end = Number(endYear.value);
    const period = formatPeriod(start, end);
    const categoryLabel = currentCategory() === "temperature" ? "Temperature" : "Precipitation";
    const district = regionFilter.value;
    const indexCode = indexFilter.value;

    if (summaryAvgLabel) {
      summaryAvgLabel.textContent = district
        ? (start === end ? "Selected District Value" : "Selected District Average")
        : "All-District Average";
    }
    if (summaryAvgValue) summaryAvgValue.textContent = "â€”";
    if (summaryAvgMeta) summaryAvgMeta.textContent = message || `${indexCode} · ${categoryLabel}`;
    if (summaryMaxValue) summaryMaxValue.textContent = "â€”";
    if (summaryMaxMeta) summaryMaxMeta.textContent = message || `Highest district (${categoryLabel})`;
    if (summaryMinValue) summaryMinValue.textContent = "â€”";
    if (summaryMinMeta) summaryMinMeta.textContent = message || `Lowest district (${categoryLabel})`;
    if (summaryRangeValue) summaryRangeValue.textContent = period;
    if (summaryRangeMeta) summaryRangeMeta.textContent = `${formatYearCoverage(start, end)} · ${categoryLabel}`;
  }

  function updateSummaryCards(payload) {
    if (!payload) return;
    const entries = finiteDistrictEntries(payload);
    const period = formatPeriod(payload.start_year, payload.end_year);
    const totalYears = payload.total_dataset_years || totalDatasetYears;
    const totalDistricts = Array.isArray(payload.districts) ? payload.districts.length : 41;
    const categoryLabel = payload.category === "temperature" ? "Temperature" : "Precipitation";

    if (summaryRangeValue) {
      summaryRangeValue.textContent = period;
    }
    if (summaryRangeMeta) {
      summaryRangeMeta.textContent = `${formatYearCoverage(payload.start_year, payload.end_year, totalYears)} · ${categoryLabel}`;
    }

    if (payload.district) {
      const distVal = payload.values ? payload.values[payload.district] : null;
      if (summaryAvgLabel) {
        summaryAvgLabel.textContent = payload.start_year === payload.end_year ? "Selected District Value" : "Selected District Average";
      }
      if (summaryAvgValue) {
        summaryAvgValue.textContent = formatValueWithUnit(distVal, payload, false);
      }
      if (summaryAvgMeta) {
        summaryAvgMeta.textContent = `${payload.district} · ${payload.index} (${period})`;
      }
    } else {
      if (summaryAvgLabel) {
        summaryAvgLabel.textContent = "All-District Average";
      }
      if (entries.length) {
        const mean = entries.reduce((sum, [, val]) => sum + val, 0) / entries.length;
        if (summaryAvgValue) {
          summaryAvgValue.textContent = formatValueWithUnit(mean, payload, false);
        }
        if (summaryAvgMeta) {
          summaryAvgMeta.textContent = `Across ${entries.length} of ${totalDistricts} districts · ${payload.index}`;
        }
      } else {
        if (summaryAvgValue) summaryAvgValue.textContent = "No data";
        if (summaryAvgMeta) summaryAvgMeta.textContent = `No valid ${payload.index} values in ${period}`;
      }
    }

    if (entries.length) {
      let maxEntry = entries[0];
      let minEntry = entries[0];
      for (const entry of entries) {
        if (entry[1] > maxEntry[1]) maxEntry = entry;
        if (entry[1] < minEntry[1]) minEntry = entry;
      }
      if (summaryMaxValue) summaryMaxValue.textContent = maxEntry[0];
      if (summaryMaxMeta) summaryMaxMeta.textContent = `${formatValueWithUnit(maxEntry[1], payload, false)} · ${period}`;
      if (summaryMinValue) summaryMinValue.textContent = minEntry[0];
      if (summaryMinMeta) summaryMinMeta.textContent = `${formatValueWithUnit(minEntry[1], payload, false)} · ${period}`;
    } else {
      if (summaryMaxValue) summaryMaxValue.textContent = "No data";
      if (summaryMaxMeta) summaryMaxMeta.textContent = "No valid district observations";
      if (summaryMinValue) summaryMinValue.textContent = "No data";
      if (summaryMinMeta) summaryMinMeta.textContent = "No valid district observations";
    }
  }

  function resetInsightsToPrompt(periodText) {
    if (insightsSubtitle) {
      insightsSubtitle.textContent = `Select a district to compute annual peak, lowest year, and period change (${periodText}).`;
    }
    if (insightPeakValue) insightPeakValue.textContent = "Select a district";
    if (insightPeakMeta) insightPeakMeta.textContent = "Annual series insights become active when a district is selected.";
    if (insightLowValue) insightLowValue.textContent = "Select a district";
    if (insightLowMeta) insightLowMeta.textContent = "Annual series insights become active when a district is selected.";
    if (insightDiffValue) insightDiffValue.textContent = "Select a district";
    if (insightDiffMeta) insightDiffMeta.textContent = "First-to-last year change is calculated from the selected district's annual series.";
  }

  function updateInsights(payload) {
    if (!payload) return;
    const period = formatPeriod(payload.start_year, payload.end_year);
    const unit = payload.unit || selectedIndexUnit();

    if (!payload.district || !Array.isArray(payload.time_series)) {
      resetInsightsToPrompt(period);
      return;
    }

    const district = payload.district;
    const series = payload.time_series.map((entry) => {
      const raw = entry.value;
      const numeric = raw === null || raw === undefined || raw === "" ? null : Number(raw);
      return {
        year: entry.year,
        value: numeric !== null && Number.isFinite(numeric) ? numeric : null,
      };
    });
    const validPoints = series.filter((pt) => pt.value !== null);

    if (insightsSubtitle) {
      insightsSubtitle.textContent = `${district} · ${payload.index} (${period}) based on ${validPoints.length} of ${series.length} valid annual observations.`;
    }

    if (!validPoints.length) {
      if (insightPeakValue) insightPeakValue.textContent = "No valid data";
      if (insightPeakMeta) insightPeakMeta.textContent = `No valid ${payload.index} observations for ${district} (${period}).`;
      if (insightLowValue) insightLowValue.textContent = "No valid data";
      if (insightLowMeta) insightLowMeta.textContent = "Missing values are preserved and never replaced with zero.";
      if (insightDiffValue) insightDiffValue.textContent = "Unavailable";
      if (insightDiffMeta) insightDiffMeta.textContent = "Insufficient observations to compare first and last years.";
      return;
    }

    let peak = validPoints[0];
    let low = validPoints[0];
    for (const pt of validPoints) {
      if (pt.value > peak.value) peak = pt;
      if (pt.value < low.value) low = pt;
    }

    if (insightPeakValue) insightPeakValue.textContent = `${peak.year} · ${formatValueWithUnit(peak.value, payload, true)}`;
    if (insightPeakMeta) insightPeakMeta.textContent = `Highest annual ${payload.index} observed in ${district} during ${period}.`;
    if (insightLowValue) insightLowValue.textContent = `${low.year} · ${formatValueWithUnit(low.value, payload, true)}`;
    if (insightLowMeta) insightLowMeta.textContent = `Lowest annual ${payload.index} observed in ${district} during ${period}.`;

    const firstPt = series[0];
    const lastPt = series[series.length - 1];
    if (firstPt.year === lastPt.year) {
      if (insightDiffValue) insightDiffValue.textContent = `Single year (${firstPt.year})`;
      if (insightDiffMeta) insightDiffMeta.textContent = "Select a multi-year range to compare first and last years.";
    } else if (firstPt.value !== null && lastPt.value !== null) {
      const diff = lastPt.value - firstPt.value;
      const sign = diff > 0 ? "+" : (diff < 0 ? "Ã¢Ë†â€™" : "");
      const formattedAbs = formatValue(Math.abs(diff), payload, true);
      const diffText = `${sign}${formattedAbs}${unit ? ` ${unit}` : ""}`;
      if (insightDiffValue) insightDiffValue.textContent = diffText;
      if (insightDiffMeta) {
        insightDiffMeta.textContent = `${firstPt.year} (${formatValueWithUnit(firstPt.value, payload, true)}) Ã¢â€ â€™ ${lastPt.year} (${formatValueWithUnit(lastPt.value, payload, true)}).`;
      }
    } else {
      const missingYears = [];
      if (firstPt.value === null) missingYears.push(firstPt.year);
      if (lastPt.value === null) missingYears.push(lastPt.year);
      if (insightDiffValue) insightDiffValue.textContent = "Missing boundary";
      if (insightDiffMeta) {
        insightDiffMeta.textContent = `Observation missing in ${missingYears.join(" and ")}; missing values are not replaced with zero.`;
      }
    }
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
      trendHeading.textContent = `${district} â€” ${indexCode} (${period})`;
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
    const chartTheme = activeThemeConfig(category).chart;
    const hoverFormat = isCountIndex(payload)
      ? ".0f"
      : ".1f";


    const trace = {
      type: "scatter",
      mode: "lines+markers",
      name: indexCode,
      x: years,
      y: values,
      connectgaps: false,
      line: { color: chartTheme.lineColor, width: 2.3 },
      marker: {
        color: chartTheme.markerColor,
        size: 5.5,
        line: { color: chartTheme.markerBorder, width: 1 },
      },
      hovertemplate: `Year %{x}<br>${indexCode}: %{y:${hoverFormat}} ${unit}<extra></extra>`,
    };

    const yAxisTitle = unit ? `${indexCode} (${unit})` : `${indexCode} value`;
    const compactChart = window.innerWidth <= 560;
    const layout = {
      title: {
        text: `${district} â€” ${indexCode} (${period})`,
        font: { family: "Inter, 'Segoe UI', system-ui, sans-serif", size: compactChart ? 13 : 15, color: chartTheme.titleColor },
        x: 0.01,
      },
      margin: compactChart ? { t: 42, r: 12, b: 46, l: 52 } : { t: 46, r: 22, b: 52, l: 66 },
      paper_bgcolor: chartTheme.paperBg,
      plot_bgcolor: chartTheme.plotBg,
      font: { family: "Inter, 'Segoe UI', system-ui, sans-serif", size: compactChart ? 11 : 12, color: chartTheme.tickColor },
      xaxis: {
        title: { text: "Year" },
        tickformat: "d",
        tickfont: { color: chartTheme.tickColor },
        gridcolor: chartTheme.gridColor,
        linecolor: chartTheme.lineAxisColor,
        zeroline: false,
      },
      yaxis: {
        title: { text: yAxisTitle },
        ...(category === "temperature" && !isCountIndex(payload) ? { tickformat: ".1f" } : {}),
        tickfont: { color: chartTheme.tickColor },
        gridcolor: chartTheme.gridColor,
        linecolor: chartTheme.lineAxisColor,
        zerolinecolor: chartTheme.lineAxisColor,
        automargin: true,
      },
      hoverlabel: {
        bgcolor: chartTheme.hoverBg,
        bordercolor: chartTheme.hoverBorder,
        font: { color: chartTheme.hoverText, size: 12 },
      },
      hovermode: "closest",
    };

    window.Plotly.react(trendChartEl, [trace], layout, {
      responsive: true,
      displayModeBar: true,
      displaylogo: false,
      modeBarButtons: [
  ["toImage", "zoomIn2d", "zoomOut2d"]
],
    });
  }


  function hideScenarioComparison() {
    comparisonRequestId += 1;

    if (scenarioComparisonCard) {
      scenarioComparisonCard.hidden = true;
    }

    if (scenarioComparisonStatus) {
      scenarioComparisonStatus.textContent = "";
    }

    if (
      scenarioComparisonChart &&
      window.Plotly &&
      typeof window.Plotly.purge === "function"
    ) {
      window.Plotly.purge(scenarioComparisonChart);
    }
  }

  async function runScenarioComparison() {
    const district = regionFilter.value;
    const startSelect = detail.querySelector("#comparison-start-year");
    const endSelect = detail.querySelector("#comparison-end-year");

    if (!district || district === "All Rajasthan") {
      alert("Please select one district before comparing scenarios.");
      return;
    }

    if (!startSelect || !endSelect) return;

    const fromYear = Number(startSelect.value);
    const toYear = Number(endSelect.value);

    if (
      !Number.isInteger(fromYear) ||
      !Number.isInteger(toYear) ||
      fromYear < 1951 ||
      toYear > 2100 ||
      fromYear > toYear
    ) {
      alert("Please select a valid year range between 1951 and 2100.");
      return;
    }

    if (!window.Plotly || typeof window.Plotly.react !== "function") {
      scenarioComparisonCard.hidden = false;
      scenarioComparisonStatus.textContent =
        "The chart library could not load. Please check your internet connection.";
      return;
    }

    const requestId = ++comparisonRequestId;

    scenarioComparisonCard.hidden = false;
    scenarioComparisonStatus.textContent = "Loading scenario comparison...";

    if (scenarioComparisonChart) {
      window.Plotly.purge(scenarioComparisonChart);
    }

    const params = new URLSearchParams({
      category: currentCategory(),
      district: district,
      index: indexFilter.value,
      start_year: String(fromYear),
      end_year: String(toYear),
    });

    try {
      const response = await fetch(
        `api/scenario-comparison?${params.toString()}`,
        {
          headers: { Accept: "application/json" },
          cache: "no-store",
        }
      );

      const payload = await response.json();

      if (requestId !== comparisonRequestId) return;

      if (!response.ok) {
        throw new Error(payload.error || `Request failed (${response.status}).`);
      }

      const years = payload.years;
      const category = payload.category;
      const indexCode = payload.index;
      const selectedOption = indexFilter.options[indexFilter.selectedIndex];
const unit = selectedOption?.dataset.unit || "";
      const chartTheme = activeThemeConfig(category).chart;
      const comparisonHoverFormat = category === "temperature"
        ? (isCountIndex() ? ".0f" : ".1f")
        : ".2f";

      const traces = [
        {
          type: "scatter",
          mode: "lines",
          name: "Historical",
          x: years,
          y: payload.historical,
          connectgaps: false,
          line: { color: "#ffffff", width: 2.5 },
          hovertemplate: `Year %{x}<br>Historical: %{y:${comparisonHoverFormat}} ${unit}<extra></extra>`,
        },
        {
          type: "scatter",
          mode: "lines",
          name: "SSP2-4.5",
          x: years,
          y: payload.ssp245,
          connectgaps: false,
          line: { color: "#2563eb", width: 2.5 },
          hovertemplate: `Year %{x}<br>SSP2-4.5: %{y:${comparisonHoverFormat}} ${unit}<extra></extra>`,
        },
        {
          type: "scatter",
          mode: "lines",
          name: "SSP5-8.5",
          x: years,
          y: payload.ssp585,
          connectgaps: false,
          line: { color: "#dc2626", width: 2.5 },
          hovertemplate: `Year %{x}<br>SSP5-8.5: %{y:${comparisonHoverFormat}} ${unit}<extra></extra>`,
        },
      ];

      const compactChart = window.innerWidth <= 560;

      const shapes = [];
      const annotations = [];

      if (fromYear <= 2025 && toYear >= 2026) {
        shapes.push({
          type: "line",
          xref: "x",
          yref: "paper",
          x0: 2025.5,
          x1: 2025.5,
          y0: 0,
          y1: 1,
          line: {
            color: chartTheme.tickColor,
            width: 1.5,
            dash: "dash",
          },
        });

        annotations.push({
          x: 2025.5,
          y: 1.06,
          xref: "x",
          yref: "paper",
          text: "Historical | Future",
          showarrow: false,
          font: {
            size: 10,
            color: chartTheme.tickColor,
          },
        });
      }

      const layout = {
        margin: compactChart
          ? { t: 55, r: 12, b: 48, l: 58 }
          : { t: 65, r: 28, b: 55, l: 72 },

        paper_bgcolor: chartTheme.paperBg,
        plot_bgcolor: chartTheme.plotBg,

        font: {
          family: "Inter, 'Segoe UI', system-ui, sans-serif",
          size: compactChart ? 10 : 12,
          color: chartTheme.tickColor,
        },

        xaxis: {
          title: { text: "Year" },
          type: "linear",
          dtick: compactChart ? 10 : 5,
          gridcolor: chartTheme.gridColor,
          linecolor: chartTheme.lineAxisColor,
          zeroline: false,
        },

        yaxis: {
          title: {
            text: unit ? `${indexCode} (${unit})` : indexCode,
          },
          ...(category === "temperature" && !isCountIndex() ? { tickformat: ".1f" } : {}),
          gridcolor: chartTheme.gridColor,
          linecolor: chartTheme.lineAxisColor,
          zeroline: false,
          automargin: true,
        },

        legend: {
          orientation: compactChart ? "h" : "h",
          x: 0,
          y: compactChart ? -0.25 : -0.2,
          font: { color: chartTheme.tickColor },
        },

        hovermode: "x unified",
        shapes,
        annotations,
      };

      await window.Plotly.react(
        scenarioComparisonChart,
        traces,
        layout,
        {
          responsive: true,
          displayModeBar: true,
          displaylogo: false,
          modeBarButtons: [
  ["toImage", "zoomIn2d", "zoomOut2d"]
],
        }
      );

      if (requestId !== comparisonRequestId) return;

      scenarioComparisonSubtitle.textContent =
  `${payload.district} · ${selectedOption?.text || payload.index} · ${fromYear}â€“${toYear}`;

      scenarioComparisonStatus.textContent =
        "Historical observations and future scenario projections. Missing years are shown as gaps.";

      scenarioComparisonCard.scrollIntoView({
        behavior: "smooth",
        block: "start",
      });

    } catch (error) {
      if (requestId !== comparisonRequestId) return;

      scenarioComparisonStatus.textContent =
        error.message || "Unable to load scenario comparison.";
    }
  }

  function clearSelection() {
    hideScenarioComparison();
    if (selectedLayer) districtLayerGroup.resetStyle(selectedLayer);
    selectedLayer = null;
    regionFilter.value = "";
    syncCustomSelect(regionFilter);
    setDetail(null);
    hideTrendChart();
    updateExportHref();
    map.flyToBounds(districtLayerGroup.getBounds(), { padding: [18, 18], duration: 0.55 });
    refreshIndexData();
  }

  function selectDistrict(district, zoomToDistrict) {
    hideScenarioComparison();
    const districtLayer = layersByDistrict.get(district);
    if (!districtLayer) return;
    if (selectedLayer && selectedLayer !== districtLayer) districtLayerGroup.resetStyle(selectedLayer);
    selectedLayer = districtLayer;
    selectedLayer.setStyle(activeThemeConfig().selectedStyle);
    regionFilter.value = district;
    syncCustomSelect(regionFilter);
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
        mouseover() { if (districtLayer !== selectedLayer) districtLayer.setStyle(activeThemeConfig().hoverStyle); },
        mouseout() { if (districtLayer !== selectedLayer) districtLayerGroup.resetStyle(districtLayer); },
        click() { selectDistrict(district, true); },
      });
    },
  });

  const rajasthanBounds = districtLayerGroup.getBounds();
  map.fitBounds(rajasthanBounds, { padding: [9, 9], animate: false });
  map.setMaxBounds(rajasthanBounds.pad(0.16));
  // Reset map view control
const ResetMapControl = L.Control.extend({
    options: {
        position: "topright",
    },

    onAdd: function () {
        const container = L.DomUtil.create(
            "div",
            "leaflet-bar reset-map-control"
        );

        const button = L.DomUtil.create(
            "button",
            "reset-map-button",
            container
        );

        button.type = "button";
        button.title = "Reset map view";
        button.setAttribute("aria-label", "Reset map view");
        button.innerHTML = `
            <svg viewBox="0 0 24 24" aria-hidden="true">
                <path d="M3 11.5L12 4l9 7.5"></path>
                <path d="M5.5 10v10h13V10"></path>
                <path d="M9.5 20v-6h5v6"></path>
            </svg>
        `;

        L.DomEvent.disableClickPropagation(container);
        L.DomEvent.disableScrollPropagation(container);

        L.DomEvent.on(button, "click", () => {
            map.flyToBounds(rajasthanBounds, {
                padding: [18, 18],
                duration: 0.6,
            });
        });

        const downloadButton = L.DomUtil.create(
            "button",
            "download-map-button",
            container
        );

        downloadButton.type = "button";
        downloadButton.title = "Download current map as PNG";
        downloadButton.setAttribute(
            "aria-label",
            "Download current map as PNG"
        );

        downloadButton.innerHTML = `
            <svg viewBox="0 0 24 24" aria-hidden="true">
                <path d="M12 3v12"></path>
                <path d="m7 10 5 5 5-5"></path>
                <path d="M5 19h14"></path>
            </svg>
        `;

        L.DomEvent.on(downloadButton, "click", async () => {
            if (typeof html2canvas !== "function") {
                alert("Map image export is unavailable. Please refresh the page and try again.");
                return;
            }

            const mapElement = document.getElementById("district-map");

            if (!mapElement) {
                alert("The map area could not be found.");
                return;
            }

            downloadButton.disabled = true;
            downloadButton.title = "Preparing square map image...";

            const originalStyle = mapElement.getAttribute("style");
            const originalCenter = map.getCenter();
            const originalZoom = map.getZoom();
            const originalMinZoom = map.getMinZoom();
            const originalMaxZoom = map.getMaxZoom();

            try {
                // Temporarily create a square Leaflet viewport for export.
                mapElement.style.width = "900px";
                mapElement.style.height = "900px";
                mapElement.style.position = "fixed";
                mapElement.style.left = "0px";
                mapElement.style.top = "0";
                mapElement.style.zIndex = "2147483647";
                mapElement.style.opacity = "0";

                map.setMinZoom(0);
                map.setMaxBounds(null);
                map.invalidateSize({ pan: false });

                map.fitBounds(rajasthanBounds, {
                    padding: [70, 70],
                    animate: false
                });

                await new Promise(resolve =>
                    requestAnimationFrame(() =>
                        requestAnimationFrame(resolve)
                    )
                );

                const mapImage = await html2canvas(mapElement, {
                    scale: 2,
                    backgroundColor: null,
                    useCORS: true,
                    logging: false,
                    width: 900,
                    height: 900,
                    windowWidth: Math.max(window.innerWidth, 900),
                    ignoreElements: element =>
                        element.classList?.contains("leaflet-control-container"),
                    onclone: clonedDocument => {
                        const clonedMap = clonedDocument.getElementById("district-map");

                        if (clonedMap) {
                            clonedMap.style.left = "0px";
                            clonedMap.style.top = "0px";
                            clonedMap.style.opacity = "1";
                            clonedMap.style.backgroundColor = "transparent";
                            clonedMap.style.zIndex = "1";
                        }
                    },
                });

                // Restore the live dashboard map before composing the PNG.
                if (originalStyle === null) {
                    mapElement.removeAttribute("style");
                } else {
                    mapElement.setAttribute("style", originalStyle);
                }

                map.setMinZoom(originalMinZoom);
                map.setMaxZoom(originalMaxZoom);
                map.setMaxBounds(rajasthanBounds.pad(0.16));
                map.invalidateSize({ pan: false });
                map.setView(originalCenter, originalZoom, { animate: false });

                await new Promise(resolve =>
                    requestAnimationFrame(resolve)
                );

                const category = currentCategory();
                const isTemperature = category === "temperature";
                const rawIndexLabel = selectedIndexLabel();
                const unit = selectedIndexUnit();
                const escapedUnit = unit.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
                const indexLabel = unit
                    ? rawIndexLabel.replace(
                        new RegExp(`\\s*\\(${escapedUnit}\\)\\s*$`, "i"),
                        ""
                    )
                    : rawIndexLabel;
                const period = formatPeriod(startYear.value, endYear.value);
                const district = regionFilter.value || "All Rajasthan";

                // Capture the existing dashboard legend without redesigning it.
                const legendElement = document.getElementById("map-legend");

                if (!legendElement) {
                    throw new Error("Map legend could not be found.");
                }

                const legendImage = await html2canvas(legendElement, {
                    scale: 2,
                    backgroundColor: "#FFFFFF",
                    useCORS: true,
                    logging: false
                });

                const canvas = document.createElement("canvas");
                const ctx = canvas.getContext("2d");

                if (!ctx) {
                    throw new Error("Could not create export canvas.");
                }
                const mapMaxWidth = 1000;
                const mapMaxHeight = 900;
                const mapAreaTop = 135;
                const mapAreaHeight = 900;
                const legendWidth = 900;

                const mapContext = mapImage.getContext("2d", {
                    willReadFrequently: true
                });

                if (!mapContext) {
                    throw new Error("Could not inspect captured map.");
                }

                const pixels = mapContext.getImageData(
                    0, 0, mapImage.width, mapImage.height
                ).data;

                let minX = mapImage.width;
                let minY = mapImage.height;
                let maxX = -1;
                let maxY = -1;

                for (let y = 0; y < mapImage.height; y++) {
                    for (let x = 0; x < mapImage.width; x++) {
                        const alpha = pixels[(y * mapImage.width + x) * 4 + 3];

                        if (alpha > 8) {
                            minX = Math.min(minX, x);
                            minY = Math.min(minY, y);
                            maxX = Math.max(maxX, x);
                            maxY = Math.max(maxY, y);
                        }
                    }
                }

                if (maxX < minX || maxY < minY) {
                    throw new Error("No Rajasthan district shapes were captured.");
                }

                const cropPadding = 8;
                const cropX = Math.max(0, minX - cropPadding);
                const cropY = Math.max(0, minY - cropPadding);
                const cropRight = Math.min(mapImage.width - 1, maxX + cropPadding);
                const cropBottom = Math.min(mapImage.height - 1, maxY + cropPadding);

                const cropWidth = cropRight - cropX + 1;
                const cropHeight = cropBottom - cropY + 1;

                const mapScale = Math.min(
                    mapMaxWidth / cropWidth,
                    mapMaxHeight / cropHeight
                );

                const croppedMapWidth = cropWidth * mapScale;
                const croppedMapHeight = cropHeight * mapScale;

                const mapX = (1400 - croppedMapWidth) / 2;
                const mapY = mapAreaTop +
                    (mapAreaHeight - croppedMapHeight) / 2;

                const legendHeight =
                    legendImage.height * (legendWidth / legendImage.width);

                const legendY = mapAreaTop + mapAreaHeight + 20;

                canvas.width = 1400;
                canvas.height = Math.ceil(legendY + legendHeight + 70);

                ctx.fillStyle = "#FFFFFF";
                ctx.fillRect(0, 0, canvas.width, canvas.height);

                // Draw the actual Rajasthan district shape, not its square container.
                ctx.drawImage(
                    mapImage,
                    cropX, cropY, cropWidth, cropHeight,
                    mapX, mapY, croppedMapWidth, croppedMapHeight
                );

                // Original dashboard legend, including its original colours.
                ctx.drawImage(
                    legendImage,
                    mapX,
                    legendY,
                    legendWidth,
                    legendHeight
                );
                const safeName = value =>
                    String(value)
                        .trim()
                        .replace(/[^a-z0-9_-]+/gi, "_")
                        .replace(/^_+|_+$/g, "");

                const filename = [
                    "Rajasthan",
                    safeName(category),
                    safeName(indexFilter.value),
                    safeName(period),
                    safeName(district),
                ].join("_") + ".png";

                const downloadLink = document.createElement("a");
                downloadLink.download = filename;
                downloadLink.href = canvas.toDataURL("image/png");

                document.body.appendChild(downloadLink);
                downloadLink.click();
                downloadLink.remove();

            } catch (error) {
                // Always restore the live map if export fails.
                if (originalStyle === null) {
                    mapElement.removeAttribute("style");
                } else {
                    mapElement.setAttribute("style", originalStyle);
                }

                map.setMinZoom(originalMinZoom);
                map.setMaxZoom(originalMaxZoom);
                map.setMaxBounds(rajasthanBounds.pad(0.16));
                map.invalidateSize({ pan: false });
                map.setView(originalCenter, originalZoom, { animate: false });

                console.error("Map PNG export failed:", error);
                alert("Unable to download the map image. Please try again.");
            } finally {
                downloadButton.disabled = false;
                downloadButton.title = "Download current map as PNG";
            }
        });

        return container;
    },
});

map.addControl(new ResetMapControl());

  districtLayerGroup.addTo(map);

  function updateStatusText(payload) {
    const label = selectedIndexLabel();
    const period = formatPeriod(payload.start_year, payload.end_year);
    const totalYears = payload.total_dataset_years || totalDatasetYears;
    const coverage = formatYearCoverage(payload.start_year, payload.end_year, totalYears);
    filterStatus.classList.remove("is-error");
    if (retryFetchBtn) retryFetchBtn.hidden = true;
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
      ? `api/temperature-indices?${qs}`
      : `api/rainfall-indices?${qs}`;
  }

  function exportCsvUrl() {
    const qs = currentQueryParams().toString();
    return currentCategory() === "temperature"
      ? `api/temperature-indices/export?${qs}`
      : `api/rainfall-indices/export?${qs}`;
  }

  function updateExportHref() {
    if (exportCsvBtn) {
      exportCsvBtn.href = exportCsvUrl();
    }
  }

  async function fetchJsonWithSingleRetry(url, signal) {
    const performFetch = async () => {
      const response = await fetch(url, {
        signal,
        headers: { Accept: "application/json" },
        cache: "no-store",
      });
      const contentType = response.headers.get("content-type") || "";
      let payload = null;
      if (contentType.includes("application/json")) {
        payload = await response.json();
      } else {
        const text = await response.text();
        try {
          payload = JSON.parse(text);
        } catch {
          throw new Error(`Unexpected response (${response.status}) from climate index endpoint.`);
        }
      }
      if (!response.ok) {
        throw new Error((payload && payload.error) || `API request failed (${response.status}).`);
      }
      return payload;
    };

    try {
      return await performFetch();
    } catch (error) {
      if (error && error.name === "AbortError") {
        throw error;
      }
      if (error instanceof TypeError && !signal.aborted) {
        await new Promise((resolve) => setTimeout(resolve, 400));
        if (!signal.aborted) {
          return await performFetch();
        }
      }
      throw error;
    }
  }

  async function refreshIndexData() {
    const start = startYear.value;
    const end = endYear.value;
    unavailableScenarioMessage = "";
    updateExportHref();
    updateRangeIndicator();

    if (activeAbortController) {
      activeAbortController.abort();
    }
    const controller = new AbortController();
    activeAbortController = controller;

    if (!isPayloadAligned()) {
      currentIndexData = null;
      setSummaryLoadingState("Loading data...");
      updateMapLegend(null);
      resetInsightsToPrompt(formatPeriod(Number(start), Number(end)));
      if (selectedLayer) {
        setDetail(selectedLayer.feature.properties.district_name);
      }
      layersByDistrict.forEach((layer, district) => {
        if (layer === selectedLayer) {
          layer.setStyle(activeThemeConfig().selectedStyle);
        } else {
          districtLayerGroup.resetStyle(layer);
        }
        layer.setTooltipContent(district);
      });
    }

    const requestId = ++activeRequestId;
    const coverage = formatYearCoverage(Number(start), Number(end));
    filterStatus.classList.remove("is-error");
    if (retryFetchBtn) retryFetchBtn.hidden = true;
    filterStatus.textContent = `Loading ${selectedIndexLabel()} (${formatPeriod(Number(start), Number(end))}; ${coverage})...`;

    try {
      const payload = await fetchJsonWithSingleRetry(apiUrl(), controller.signal);
      if (requestId !== activeRequestId) return;

      currentIndexData = payload;
      const themeCategory = payload.category || currentCategory();
      applyTheme(themeCategory);
      layersByDistrict.forEach((layer, district) => {
        if (layer === selectedLayer) {
          layer.setStyle(activeThemeConfig(themeCategory).selectedStyle);
        } else {
          districtLayerGroup.resetStyle(layer);
        }
        layer.setTooltipContent(tooltipContent(district));
      });
      updateMapLegend(payload);
      updateStatusText(payload);
      updateSummaryCards(payload);
      updateInsights(payload);
      if (selectedLayer) {
        setDetail(selectedLayer.feature.properties.district_name);
      }
      renderTrendChart(payload);
    } catch (error) {
      if ((error && error.name === "AbortError") || requestId !== activeRequestId) return;
      currentIndexData = null;
      hideTrendChart();
      const isProjectionUnavailable = timePeriodFilter && timePeriodFilter.value !== "historical";
      unavailableScenarioMessage = isProjectionUnavailable && error && error.message
        ? error.message
        : "";
      setSummaryLoadingState(unavailableScenarioMessage || "Data unavailable");
      updateMapLegend(null);
      resetInsightsToPrompt(formatPeriod(Number(start), Number(end)));
      if (isProjectionUnavailable) {
        layersByDistrict.forEach((layer, district) => {
          layer.setStyle({ ...activeThemeConfig().defaultStyle, fillColor: activeThemeConfig().noDataFill });
          layer.setTooltipContent(tooltipContent(district));
        });
      }
      if (selectedLayer) {
        setDetail(selectedLayer.feature.properties.district_name);
      }
      filterStatus.classList.add("is-error");
      if (retryFetchBtn) retryFetchBtn.hidden = false;
      filterStatus.textContent = unavailableScenarioMessage || (error && error.message
        ? `${error.message} â€” Verify the Flask server is running.`
        : "Unable to load climate index data.");
    }
  }

  function resetFilters() {
    categoryFilter.value = "precipitation";
    currentIndexData = null;
    applyTheme("precipitation");
    syncCategoryButtons("precipitation");
    populateIndexOptions("precipitation", "PRCP");
    if (timePeriodFilter) syncCustomSelect(timePeriodFilter);
    indexFilter.value = "PRCP";
    syncCustomSelect(indexFilter);
    regionFilter.value = "";
    syncCustomSelect(regionFilter);
    setYearOptions(timePeriodFilter ? timePeriodFilter.value : "historical");
    updateRangeIndicator();
    clearSelection();
  }

  for (const button of categoryButtons) {
    button.addEventListener("click", () => {
      const nextCategory = button.dataset.categoryOption;
      if (!nextCategory || nextCategory === categoryFilter.value) return;
      categoryFilter.value = nextCategory;
      syncCategoryButtons(nextCategory);
      categoryFilter.dispatchEvent(new Event("change"));
    });
  }

  
  if (filterSidebarToggle && filterSidebar && dashboardShell) {
    filterSidebarToggle.addEventListener("click", () => {
      const isCollapsed = dashboardShell.classList.contains("sidebar-collapsed");
      setDrawerOpen(isCollapsed);
    });
  }

  if (filterSidebar) {
    filterSidebar.addEventListener("transitionend", (event) => {
      if (event.target !== filterSidebar) return;
      if (
        event.propertyName === "width" ||
        event.propertyName === "max-width" ||
        event.propertyName === "flex-basis"
      ) {
        window.clearTimeout(sidebarResizeTimer);
        sidebarResizeTimer = 0;
        resizeChartsAndMap();
      }
    });
  }

  if (retryFetchBtn) {
    retryFetchBtn.addEventListener("click", () => refreshIndexData());
  }

  document.addEventListener("click", (event) => {
    if (!openDropdown) return;
    const { trigger, menu, labelEl } = openDropdown;
    if (
      trigger.contains(event.target) ||
      menu.contains(event.target) ||
      (labelEl && labelEl.contains(event.target))
    ) {
      return;
    }
    openDropdown.close();
  });

  window.addEventListener("resize", () => {
    if (openDropdown) openDropdown.positionMenu();
  });

  window.addEventListener(
    "scroll",
    (event) => {
      if (openDropdown && event.target !== openDropdown.menu && !openDropdown.menu.contains(event.target)) {
        openDropdown.close();
      }
    },
    true
  );

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      if (openDropdown) {
        openDropdown.close({ returnFocus: true });
        return;
      }
      if (navigationMenu && navigationMenu.classList.contains("open")) {
        return;
      }
      if (
        dashboardShell &&
        !dashboardShell.classList.contains("sidebar-collapsed")
      ) {
        setDrawerOpen(false, { returnFocus: true });
      }
    }
  });
  detail.addEventListener("click", (event) => {
  if (event.target.closest("#scenario-comparison-btn")) {
    runScenarioComparison();
  }
});
  regionFilter.addEventListener("change", () => regionFilter.value ? selectDistrict(regionFilter.value, true) : clearSelection());
  categoryFilter.addEventListener("change", () => {
    hideScenarioComparison();
    const category = currentCategory();
    currentIndexData = null;
    applyTheme(category);
    syncMapCursor(category);
    syncCategoryButtons(category);
    populateIndexOptions(category, category === "temperature" ? "Tmax" : "PRCP");
    refreshIndexData();
  });
  if (timePeriodFilter) {
    timePeriodFilter.addEventListener("change", () => {
      hideScenarioComparison();
      currentIndexData = null;
      setYearOptions(timePeriodFilter.value);
      updateReferenceBaseline();
      refreshIndexData();
    });
  }
  indexFilter.addEventListener("change", () => {
    hideScenarioComparison();
    refreshIndexData();
});

  function constrainRange() {
    if (Number(startYear.value) > Number(endYear.value)) {
      endYear.value = startYear.value;
      syncCustomSelect(endYear);
    }
  }

  startYear.addEventListener("change", () => {
    hideScenarioComparison();
    constrainRange();
    updateRangeIndicator();
    refreshIndexData();
  });
  endYear.addEventListener("change", () => {
    hideScenarioComparison();
    if (Number(endYear.value) < Number(startYear.value)) {
      startYear.value = endYear.value;
      syncCustomSelect(startYear);
    }
    updateRangeIndicator();
    refreshIndexData();
  });
  if (resetFiltersBtn) resetFiltersBtn.addEventListener("click", resetFilters);

  const siteHeader = document.querySelector(".site-header");
  const syncSiteHeaderHeight = () => {
    if (!siteHeader) return;
    const height = Math.round(siteHeader.getBoundingClientRect().height);
    if (height > 0) {
      document.documentElement.style.setProperty("--site-header-height", `${height}px`);
    }
  };
  syncSiteHeaderHeight();
  if (siteHeader && typeof ResizeObserver === "function") {
    new ResizeObserver(syncSiteHeaderHeight).observe(siteHeader);
  }

  let mapResizeRaf = 0;
  let lastMapWidth = 0;
  const mapEl = document.getElementById("district-map");
  new ResizeObserver((entries) => {
    map.invalidateSize({ pan: false, debounceMoveend: true });
    const width = entries[0] ? Math.round(entries[0].contentRect.width) : 0;
    if (width && Math.abs(width - lastMapWidth) > 24) {
      lastMapWidth = width;
      if (!selectedLayer) {
        cancelAnimationFrame(mapResizeRaf);
        mapResizeRaf = requestAnimationFrame(() => {
          map.invalidateSize({ pan: false });
          map.fitBounds(rajasthanBounds, { padding: [9, 9], animate: false });
        });
      }
    }
  }).observe(mapEl);

  if (trendChartEl) {
    let chartResizeRaf = 0;
    new ResizeObserver(() => {
      if (!trendCard.hidden && !trendChartEl.hidden && window.Plotly && window.Plotly.Plots && typeof window.Plotly.Plots.resize === "function") {
        cancelAnimationFrame(chartResizeRaf);
        chartResizeRaf = requestAnimationFrame(() => window.Plotly.Plots.resize(trendChartEl));
      }
    }).observe(trendChartEl);
  }


  if (scenarioComparisonChart) {
    let comparisonResizeRaf = 0;
    new ResizeObserver(() => {
      if (scenarioComparisonCard && !scenarioComparisonCard.hidden && window.Plotly && window.Plotly.Plots && typeof window.Plotly.Plots.resize === "function") {
        cancelAnimationFrame(comparisonResizeRaf);
        comparisonResizeRaf = requestAnimationFrame(() => window.Plotly.Plots.resize(scenarioComparisonChart));
      }
    }).observe(scenarioComparisonChart);
  }


  if (heroTempImg) {
    heroTempImg.addEventListener("error", () => {
      heroTempImg.hidden = true;
    });
    heroTempImg.addEventListener("load", () => {
      heroTempImg.hidden = false;
    });
  }

  if (exportCsvBtn) exportCsvBtn.addEventListener("click", updateExportHref);
  enhanceSelect(indexFilter, { minMenuWidth: 292 });
  enhanceSelect(timePeriodFilter, { minMenuWidth: 220 });
  enhanceSelect(regionFilter, { minMenuWidth: 256 });
  enhanceSelect(startYear, { minMenuWidth: 112 });
  enhanceSelect(endYear, { minMenuWidth: 112 });
  setDrawerOpen(false, { skipResize: true });
  applyTheme(currentCategory());
  syncMapCursor(currentCategory());
  syncCategoryButtons(currentCategory());
  if (currentCategory() === "temperature" && !findIndexMeta("temperature", indexFilter.value)) {
    populateIndexOptions("temperature", "Tmax");
  }
  updateRangeIndicator();
  updateReferenceBaseline();
  updateExportHref();
  refreshIndexData();
})();





