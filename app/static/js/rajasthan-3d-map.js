/**
 * Interactive 3D Rajasthan District Map (Three.js ES Module)
 *
 * Uses actual GIS boundaries from app/static/data/rajasthan_41_districts.geojson
 * (41 districts, 62 outer polygon parts, 16 holes, uniform raised relief — no
 * fabricated elevation or climate measurements).
 *
 * Dependencies (loaded via importmap in host page):
 *   - three@0.170.0
 *   - three/addons/controls/OrbitControls.js
 */

import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";

const DEFAULT_GEOJSON_URL = "/static/data/rajasthan_41_districts.geojson";
const WORLD_SPAN = 6.2;
const SLAB_DEPTH = 0.24;
const BEVEL_VERTEX_THRESHOLD = 40000;
const DISTRICTS_PER_BUILD_FRAME = 3;

const DEFAULT_POLAR_ANGLE = 0.78; // ~45 deg raised inclined view
const DEFAULT_AZIMUTH_ANGLE = 0.0;
const BASE_CAMERA_DISTANCE = 7.35;
const MIN_DISTANCE = 3.2;
const MAX_DISTANCE = 13.5;
const ZOOM_FACTOR = 1.24;

const THEME_PALETTES = {
    neutral: {
        topShades: ["#261e1d", "#2c2220", "#322723", "#382c26", "#3e3129"],
        side: "#1a1312",
        boundaryInner: "#c49a52",
        boundaryOuter: "#e4c27c",
        baseRim: "#8a6830",
        keyLight: "#ffe3b8",
        rimLight: "#c49a52",
        hoverTint: "#e2be76",
        bgGlow: 0x1a1214,
    },
    temperature: {
        // Matches dashboard.css / overview_map.js temperature visual palette (decorative only).
        topShades: ["#8c241b", "#b83227", "#d9582e", "#e76f32", "#f59642"],
        side: "#42160f",
        boundaryInner: "#ffd08a",
        boundaryOuter: "#ffe4b5",
        baseRim: "#ff784f",
        keyLight: "#ffba7a",
        rimLight: "#ff784f",
        hoverTint: "#fff1c9",
        bgGlow: 0x26100d,
    },
    precipitation: {
        // Matches dashboard.css / overview_map.js precipitation visual palette (decorative only).
        topShades: ["#143352", "#1a4f78", "#1f749c", "#26a2b5", "#2dd4bf"],
        side: "#0c1f33",
        boundaryInner: "#7be8ff",
        boundaryOuter: "#38bdf8",
        baseRim: "#2dd4bf",
        keyLight: "#b5f0ff",
        rimLight: "#38bdf8",
        hoverTint: "#d4f8ff",
        bgGlow: 0x0b1a29,
    },
    lulc: {
        // Electric violet / amethyst palette for Land Use / Land Cover (decorative only).
        topShades: ["#361452", "#471c6b", "#542078", "#6d2899", "#8634bd"],
        side: "#200c30",
        boundaryInner: "#D18AFF",
        boundaryOuter: "#B45CFF",
        baseRim: "#A855F7",
        keyLight: "#ecd4ff",
        rimLight: "#B45CFF",
        hoverTint: "#f3e5ff",
        bgGlow: 0x1e0b2e,
    },
};

function isWebGLAvailable() {
    try {
        const canvas = document.createElement("canvas");
        const gl =
            canvas.getContext("webgl2", { antialias: true }) ||
            canvas.getContext("webgl", { antialias: true }) ||
            canvas.getContext("experimental-webgl");
        return Boolean(gl);
    } catch {
        return false;
    }
}

function deterministicShadeIndex(name, count) {
    let hash = 2166136261;
    for (let i = 0; i < name.length; i += 1) {
        hash ^= name.charCodeAt(i);
        hash = Math.imul(hash, 16777619);
    }
    return Math.abs(hash) % count;
}

function computeBounds(geojson) {
    if (geojson.metadata && Array.isArray(geojson.metadata.bounds) && geojson.metadata.bounds.length === 4) {
        const [minLon, minLat, maxLon, maxLat] = geojson.metadata.bounds;
        const meanLat = (minLat + maxLat) * 0.5;
        const lonScale =
            typeof geojson.metadata.lon_scale === "number"
                ? geojson.metadata.lon_scale
                : Math.cos((meanLat * Math.PI) / 180);
        return { minLon, minLat, maxLon, maxLat, meanLat, lonScale };
    }

    let minLon = Infinity;
    let minLat = Infinity;
    let maxLon = -Infinity;
    let maxLat = -Infinity;

    for (const feature of geojson.features) {
        const polys = feature.geometry.type === "Polygon"
            ? [feature.geometry.coordinates]
            : feature.geometry.coordinates;
        for (const poly of polys) {
            for (const ring of poly) {
                for (const [lon, lat] of ring) {
                    if (lon < minLon) minLon = lon;
                    if (lon > maxLon) maxLon = lon;
                    if (lat < minLat) minLat = lat;
                    if (lat > maxLat) maxLat = lat;
                }
            }
        }
    }

    const meanLat = (minLat + maxLat) * 0.5;
    return {
        minLon,
        minLat,
        maxLon,
        maxLat,
        meanLat,
        lonScale: Math.cos((meanLat * Math.PI) / 180),
    };
}

function countGeoVertices(geojson) {
    if (geojson.metadata && typeof geojson.metadata.total_vertices === "number") {
        return geojson.metadata.total_vertices;
    }
    let total = 0;
    for (const feature of geojson.features) {
        const polys = feature.geometry.type === "Polygon"
            ? [feature.geometry.coordinates]
            : feature.geometry.coordinates;
        for (const poly of polys) {
            for (const ring of poly) {
                total += ring.length;
            }
        }
    }
    return total;
}

function createProjector(bounds) {
    const centerLon = (bounds.minLon + bounds.maxLon) * 0.5;
    const centerLat = (bounds.minLat + bounds.maxLat) * 0.5;
    const rawW = (bounds.maxLon - bounds.minLon) * bounds.lonScale;
    const rawH = bounds.maxLat - bounds.minLat;
    const scale = WORLD_SPAN / Math.max(rawW, rawH, 1e-6);

    return (lon, lat) => [
        (lon - centerLon) * bounds.lonScale * scale,
        (lat - centerLat) * scale,
    ];
}

function ringToPath(ring, project, isHole = false) {
    const path = isHole ? new THREE.Path() : new THREE.Shape();
    const limit = ring.length > 1 &&
        ring[0][0] === ring[ring.length - 1][0] &&
        ring[0][1] === ring[ring.length - 1][1]
        ? ring.length - 1
        : ring.length;

    if (limit < 3) return null;

    const [sx0, sy0] = project(ring[0][0], ring[0][1]);
    path.moveTo(sx0, sy0);

    for (let i = 1; i < limit; i += 1) {
        const [sx, sy] = project(ring[i][0], ring[i][1]);
        path.lineTo(sx, sy);
    }
    path.closePath();
    return path;
}

function pushRingSegments(targetArray, ring, project, zHeight) {
    for (let i = 0; i < ring.length - 1; i += 1) {
        const [x1, y1] = project(ring[i][0], ring[i][1]);
        const [x2, y2] = project(ring[i + 1][0], ring[i + 1][1]);
        if (x1 === x2 && y1 === y2) continue;
        targetArray.push(x1, y1, zHeight, x2, y2, zHeight);
    }
}

function nextFrame() {
    return new Promise((resolve) => requestAnimationFrame(resolve));
}

function computeAnchors(features, project, topZ) {
    // Anchor lines to real projected Rajasthan vertices on the western (left), eastern (right), and southern (bottom-centre) flanks.
    let west = { x: Infinity, y: 0 };
    let east = { x: -Infinity, y: 0 };
    let south = { x: 0, y: Infinity };

    for (const feature of features) {
        const polys = feature.geometry.type === "Polygon"
            ? [feature.geometry.coordinates]
            : feature.geometry.coordinates;
        for (const poly of polys) {
            const outer = poly[0];
            for (const [lon, lat] of outer) {
                const [x, y] = project(lon, lat);
                // Keep side anchors near mid-height band for balanced visual callout geometry.
                if (y >= -1.2 && y <= 1.2) {
                    if (x < west.x) west = { x, y };
                    if (x > east.x) east = { x, y };
                }
                // Keep bottom anchor near horizontal centre so the upward arrow avoids covering side districts.
                if (x >= -1.1 && x <= 1.1 && y < south.y) {
                    south = { x, y };
                }
            }
        }
    }

    if (!Number.isFinite(west.x)) west = { x: -WORLD_SPAN * 0.44, y: 0.2 };
    if (!Number.isFinite(east.x)) east = { x: WORLD_SPAN * 0.44, y: -0.15 };
    if (!Number.isFinite(south.y)) south = { x: 0, y: -WORLD_SPAN * 0.42 };

    return {
        temperature: new THREE.Vector3(west.x, west.y, topZ + 0.01),
        precipitation: new THREE.Vector3(east.x, east.y, topZ + 0.01),
        lulc: new THREE.Vector3(south.x, south.y, topZ + 0.01),
    };
}

function responsiveDistance(aspect) {
    if (aspect >= 1.15) return BASE_CAMERA_DISTANCE;
    return Math.min(MAX_DISTANCE - 0.8, BASE_CAMERA_DISTANCE * (1.15 / Math.max(aspect, 0.56)));
}

function setSvgPath(el, x1, y1, x2, y2, direction) {
    if (!el) return;
    const elbowX = x1 + (x2 - x1) * 0.44;
    const midY = y1;
    const d = `M ${x1.toFixed(1)} ${y1.toFixed(1)} L ${elbowX.toFixed(1)} ${midY.toFixed(1)} L ${x2.toFixed(1)} ${y2.toFixed(1)}`;
    el.setAttribute("d", d);
    el.dataset.dir = direction;
}

function setUpwardArrowPath(lineEl, arrowEl, x1, y1, x2, y2) {
    const midY = y1 + (y2 - y1) * 0.55;
    if (lineEl) {
        const d = `M ${x1.toFixed(1)} ${y1.toFixed(1)} C ${x1.toFixed(1)} ${midY.toFixed(1)}, ${x2.toFixed(1)} ${midY.toFixed(1)}, ${x2.toFixed(1)} ${y2.toFixed(1)}`;
        lineEl.setAttribute("d", d);
    }
    if (arrowEl) {
        const tipY = y2 - 2;
        const baseY = tipY + 9;
        const halfW = 4.8;
        const d = `M ${x2.toFixed(1)} ${tipY.toFixed(1)} L ${(x2 - halfW).toFixed(1)} ${baseY.toFixed(1)} L ${x2.toFixed(1)} ${(baseY - 2.2).toFixed(1)} L ${(x2 + halfW).toFixed(1)} ${baseY.toFixed(1)} Z`;
        arrowEl.setAttribute("d", d);
    }
}

export function initRajasthan3DMap(root, options = {}) {
    if (!root || root.dataset.r3dInitialized === "true") return null;
    root.dataset.r3dInitialized = "true";

    const geojsonUrl = options.geojsonUrl || root.dataset.geojsonUrl || DEFAULT_GEOJSON_URL;
    const lazyLoad = options.lazyLoad ? root.dataset.lazyLoad === "true";
    const showTelemetry = options.showTelemetry ? root.dataset.showTelemetry === "true";
    const stageEl = root.querySelector(".r3d-stage");
    const canvasHost = root.querySelector(".r3d-canvas-host");
    const loadingEl = root.querySelector(".r3d-loading");
    const loadingTextEl = root.querySelector(".r3d-loading-text");
    const fallbackEl = root.querySelector(".r3d-fallback");
    const fallbackMsgEl = root.querySelector(".r3d-fallback-message");
    const tooltipEl = root.querySelector(".r3d-district-tooltip");
    const zoomInBtn = root.querySelector("[data-r3d-action='zoom-in']");
    const zoomOutBtn = root.querySelector("[data-r3d-action='zoom-out']");
    const resetBtn = root.querySelector("[data-r3d-action='reset']");
    const tempCallout = root.querySelector("[data-r3d-theme='temperature']");
    const precipCallout = root.querySelector("[data-r3d-theme='precipitation']");
    const lulcCallout = root.querySelector("[data-r3d-theme='lulc']");
    const connectorSvg = root.querySelector(".r3d-connectors");
    const tempGlowPath = root.querySelector(".r3d-connector-temp .r3d-connector-glow");
    const tempLinePath = root.querySelector(".r3d-connector-temp .r3d-connector-line");
    const tempDot = root.querySelector(".r3d-connector-temp .r3d-connector-dot");
    const precipGlowPath = root.querySelector(".r3d-connector-precip .r3d-connector-glow");
    const precipLinePath = root.querySelector(".r3d-connector-precip .r3d-connector-line");
    const precipDot = root.querySelector(".r3d-connector-precip .r3d-connector-dot");
    const lulcGlowPath = root.querySelector(".r3d-connector-lulc .r3d-connector-glow");
    const lulcLinePath = root.querySelector(".r3d-connector-lulc .r3d-connector-line");
    const lulcArrowPath = root.querySelector(".r3d-connector-lulc .r3d-connector-arrow");

    const prefersReducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    function showFallback(message) {
        if (loadingEl) loadingEl.classList.add("is-hidden");
        if (fallbackEl) {
            fallbackEl.hidden = false;
            if (fallbackMsgEl && message) fallbackMsgEl.textContent = message;
        }
        [zoomInBtn, zoomOutBtn, resetBtn].forEach((btn) => {
            if (btn) btn.disabled = true;
        });
    }

    if (!canvasHost || !isWebGLAvailable()) {
        showFallback(
            "Your browser or device does not support WebGL rendering. You can still open the Temperature and Precipitation dashboards directly using the links on this section."
        );
        return null;
    }

    // State
    let disposed = false;
    let isVisible = true;
    let isReady = false;
    let buildStarted = false;
    let rafId = null;
    let activeTheme = "neutral";
    let hoveredDistrict = null;
    let dragging = false;
    let lastTime = performance.now();

    const districtEntries = [];
    const pickableMeshes = [];
    let anchors = null;

    // Scene setup
    const scene = new THREE.Scene();

    const initWidth = Math.max(canvasHost.clientWidth, 320);
    const initHeight = Math.max(canvasHost.clientHeight, 300);
    const initAspect = initWidth / initHeight;

    const camera = new THREE.PerspectiveCamera(38, initAspect, 0.1, 80);
    const initialDist = responsiveDistance(initAspect);
    camera.position.set(
        0,
        Math.cos(DEFAULT_POLAR_ANGLE) * initialDist,
        Math.sin(DEFAULT_POLAR_ANGLE) * initialDist
    );

    let renderer;
    try {
        renderer = new THREE.WebGLRenderer({
            antialias: true,
            alpha: true,
            powerPreference: "high-performance",
        });
    } catch {
        showFallback(
            "WebGL could not be initialized on this device. Use the Temperature and Precipitation links to explore the dashboards."
        );
        return null;
    }

    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(initWidth, initHeight, false);
    renderer.setClearColor(0x000000, 0);
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.12;
    canvasHost.appendChild(renderer.domElement);

    // Handle context loss gracefully
    const onContextLost = (event) => {
        event.preventDefault();
        showFallback(
            "The 3D graphics context was interrupted. Reload the page or use the Temperature and Precipitation links directly."
        );
    };
    renderer.domElement.addEventListener("webglcontextlost", onContextLost, false);

    // OrbitControls: drag rotation + touch rotate, mouse-wheel zoom DISABLED so page scrolls naturally.
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = !prefersReducedMotion;
    controls.dampingFactor = 0.08;
    controls.enablePan = false;
    controls.enableZoom = false; // Crucial: never hijack homepage mouse-wheel scrolling.
    controls.enableRotate = true;
    controls.rotateSpeed = 0.65;
    controls.minPolarAngle = 0.3;
    controls.maxPolarAngle = 1.24; // Keep raised inclined showcase angle; prevent flipping underneath.
    controls.minDistance = MIN_DISTANCE;
    controls.maxDistance = MAX_DISTANCE;
    controls.touches = { ONE: THREE.TOUCH.ROTATE };
    controls.target.set(0, 0.08, 0.06);
    controls.update();
    // Preserve vertical touch scrolling over the canvas (OrbitControls sets touchAction = 'none').
    renderer.domElement.style.touchAction = "pan-y";

    controls.addEventListener("start", () => {
        dragging = true;
        canvasHost.classList.add("is-dragging");
        hideTooltip();
    });
    controls.addEventListener("end", () => {
        dragging = false;
        canvasHost.classList.remove("is-dragging");
    });

    // Lighting rig
    const ambientLight = new THREE.AmbientLight(0xfff4e6, 0.72);
    scene.add(ambientLight);

    const hemiLight = new THREE.HemisphereLight(0xffe7c2, 0x1a1214, 0.68);
    scene.add(hemiLight);

    const keyLight = new THREE.DirectionalLight(new THREE.Color(THEME_PALETTES.neutral.keyLight), 1.85);
    keyLight.position.set(4.8, 7.2, 5.2);
    scene.add(keyLight);

    const rimLight = new THREE.DirectionalLight(new THREE.Color(THEME_PALETTES.neutral.rimLight), 1.35);
    rimLight.position.set(-5.6, 3.8, -4.4);
    scene.add(rimLight);

    const underFill = new THREE.DirectionalLight(0x4b3b36, 0.55);
    underFill.position.set(0, -3.5, 4.5);
    scene.add(underFill);

    // Map container rotated -90 deg around X so:
    //   +X = East, -Z = North, +Z = South, +Y = upward slab extrusion.
    const mapGroup = new THREE.Group();
    mapGroup.scale.set(0.80, 0.80, 0.80);
    mapGroup.rotation.x = -Math.PI / 2;
    scene.add(mapGroup);

    // Shared materials (animated smoothly during theme transitions)
    const sideMaterial = new THREE.MeshStandardMaterial({
        color: new THREE.Color(THEME_PALETTES.neutral.side),
        roughness: 0.68,
        metalness: 0.34,
    });

    const boundaryTopMaterial = new THREE.LineBasicMaterial({
        color: new THREE.Color(THEME_PALETTES.neutral.boundaryInner),
        transparent: true,
        opacity: 0.92,
    });

    const baseRimMaterial = new THREE.LineBasicMaterial({
        color: new THREE.Color(THEME_PALETTES.neutral.baseRim),
        transparent: true,
        opacity: 0.6,
    });


    // Target colors for smooth interpolation
    const targetSideColor = new THREE.Color(THEME_PALETTES.neutral.side);
    const targetBoundaryColor = new THREE.Color(THEME_PALETTES.neutral.boundaryInner);
    const targetBaseRimColor = new THREE.Color(THEME_PALETTES.neutral.baseRim);
    const targetKeyLightColor = new THREE.Color(THEME_PALETTES.neutral.keyLight);
    const targetRimLightColor = new THREE.Color(THEME_PALETTES.neutral.rimLight);
    const tempHoverColor = new THREE.Color();

    function applyThemeTargets(themeName, instant = false) {
        const nextTheme = THEME_PALETTES[themeName] ? themeName : "neutral";
        activeTheme = nextTheme;
        root.dataset.activeTheme = nextTheme;
        const palette = THEME_PALETTES[nextTheme];

        targetSideColor.set(palette.side);
        targetBoundaryColor.set(palette.boundaryInner);
        targetBaseRimColor.set(palette.baseRim);
        targetKeyLightColor.set(palette.keyLight);
        targetRimLightColor.set(palette.rimLight);

        for (const entry of districtEntries) {
            const hex = palette.topShades[entry.shadeIndex % palette.topShades.length];
            entry.targetColor.set(hex);
            if (instant) {
                entry.topMaterial.color.copy(entry.targetColor);
                entry.topMaterial.emissive.setHex(0x000000);
            }
        }

        if (instant) {
            sideMaterial.color.copy(targetSideColor);
            boundaryTopMaterial.color.copy(targetBoundaryColor);
            baseRimMaterial.color.copy(targetBaseRimColor);
            keyLight.color.copy(targetKeyLightColor);
            rimLight.color.copy(targetRimLightColor);
            
        }
    }

    // Zoom & reset helpers (respecting min/max bounds)
    let targetZoomDistance = initialDist;
    let cameraGoalActive = false;

    function zoomBy(multiplier) {
        const offset = camera.position.clone().sub(controls.target);
        const currentDist = offset.length();
        targetZoomDistance = THREE.MathUtils.clamp(currentDist * multiplier, MIN_DISTANCE, MAX_DISTANCE);
        cameraGoalActive = true;
        updateZoomButtons(targetZoomDistance);
        if (prefersReducedMotion) {
            offset.setLength(targetZoomDistance);
            camera.position.copy(controls.target).add(offset);
            cameraGoalActive = false;
            controls.update();
            updateConnectors();
        }
    }

    function updateZoomButtons(dist = camera.position.distanceTo(controls.target)) {
        if (zoomInBtn) zoomInBtn.disabled = !isReady || dist <= MIN_DISTANCE + 0.05;
        if (zoomOutBtn) zoomOutBtn.disabled = !isReady || dist >= MAX_DISTANCE - 0.05;
    }

    function resetCamera() {
        const aspect = Math.max(canvasHost.clientWidth, 1) / Math.max(canvasHost.clientHeight, 1);
        const dist = responsiveDistance(aspect);
        const spherical = new THREE.Spherical(dist, DEFAULT_POLAR_ANGLE, DEFAULT_AZIMUTH_ANGLE);
        const desiredPos = new THREE.Vector3().setFromSpherical(spherical).add(controls.target);
        cameraGoalActive = false;

        if (prefersReducedMotion) {
            camera.position.copy(desiredPos);
            controls.target.set(0, 0.08, 0.06);
            controls.update();
            updateZoomButtons(dist);
            updateConnectors();
            return;
        }

        const startPos = camera.position.clone();
        const startTarget = controls.target.clone();
        const endTarget = new THREE.Vector3(0, 0.08, 0.06);
        const startTime = performance.now();
        const duration = 520;

        function animateReset(now) {
            if (disposed || dragging) return;
            const t = Math.min((now - startTime) / duration, 1);
            const eased = 1 - Math.pow(1 - t, 3);
            camera.position.lerpVectors(startPos, desiredPos, eased);
            controls.target.lerpVectors(startTarget, endTarget, eased);
            controls.update();
            if (t < 1) requestAnimationFrame(animateReset);
            else updateZoomButtons();
        }
        requestAnimationFrame(animateReset);
    }

    // Raycaster for subtle district name hover (no fabricated metrics)
    const raycaster = new THREE.Raycaster();
    const pointerNdc = new THREE.Vector2();

    function hideTooltip() {
        if (tooltipEl) tooltipEl.classList.remove("is-visible");
        if (hoveredDistrict) {
            hoveredDistrict.targetLift = 0;
            hoveredDistrict = null;
        }
    }

    function handlePointerMove(event) {
        if (!isReady || dragging || !pickableMeshes.length) return;
        const rect = renderer.domElement.getBoundingClientRect();
        if (rect.width === 0 || rect.height === 0) return;

        pointerNdc.x = ((event.clientX - rect.left) / rect.width) * 2 - 1;
        pointerNdc.y = -((event.clientY - rect.top) / rect.height) * 2 + 1;

        raycaster.setFromCamera(pointerNdc, camera);
        const hits = raycaster.intersectObjects(pickableMeshes, false);

        if (hits.length > 0) {
            const entry = hits[0].object.userData.districtEntry;
            if (entry !== hoveredDistrict) {
                if (hoveredDistrict) hoveredDistrict.targetLift = 0;
                hoveredDistrict = entry;
                entry.targetLift = prefersReducedMotion ? 0 : 0.035;
            }
            if (tooltipEl) {
                tooltipEl.textContent = entry.name;
                tooltipEl.style.left = `${event.clientX - rect.left}px`;
                tooltipEl.style.top = `${event.clientY - rect.top}px`;
                tooltipEl.classList.add("is-visible");
            }
        } else {
            hideTooltip();
        }
    }

    // Touch pinch zoom support without interfering with desktop mouse-wheel scrolling
    const activeTouches = new Map();
    let lastPinchDist = null;

    function handleTouchStart(event) {
        for (const touch of event.changedTouches) {
            activeTouches.set(touch.identifier, { x: touch.clientX, y: touch.clientY });
        }
        if (activeTouches.size === 2) {
            const pts = Array.from(activeTouches.values());
            lastPinchDist = Math.hypot(pts[1].x - pts[0].x, pts[1].y - pts[0].y);
        }
    }

    function handleTouchMove(event) {
        for (const touch of event.changedTouches) {
            if (activeTouches.has(touch.identifier)) {
                activeTouches.set(touch.identifier, { x: touch.clientX, y: touch.clientY });
            }
        }
        if (activeTouches.size === 2 && lastPinchDist !== null) {
            const pts = Array.from(activeTouches.values());
            const dist = Math.hypot(pts[1].x - pts[0].x, pts[1].y - pts[0].y);
            if (dist > 10 && lastPinchDist > 10) {
                const factor = lastPinchDist / dist;
                zoomBy(THREE.MathUtils.clamp(factor, 0.9, 1.12));
            }
            lastPinchDist = dist;
        }
    }

    function handleTouchEnd(event) {
        for (const touch of event.changedTouches) {
            activeTouches.delete(touch.identifier);
        }
        if (activeTouches.size < 2) {
            lastPinchDist = null;
        }
    }

    renderer.domElement.addEventListener("pointermove", handlePointerMove);
    renderer.domElement.addEventListener("pointerleave", hideTooltip);
    renderer.domElement.addEventListener("touchstart", handleTouchStart, { passive: true });
    renderer.domElement.addEventListener("touchmove", handleTouchMove, { passive: true });
    renderer.domElement.addEventListener("touchend", handleTouchEnd, { passive: true });
    renderer.domElement.addEventListener("touchcancel", handleTouchEnd, { passive: true });

    // Glowing SVG connector projection from 3D map anchors to side callout boxes
    const projVec = new THREE.Vector3();

    function updateConnectors() {
        if (!anchors || !stageEl || !connectorSvg) return;
        const stageRect = stageEl.getBoundingClientRect();
        if (stageRect.width < 1020) return;

        connectorSvg.setAttribute("viewBox", `0 0 ${stageRect.width} ${stageRect.height}`);
        const canvasRect = renderer.domElement.getBoundingClientRect();
        mapGroup.updateMatrixWorld(true);

        function projectToStage(localVec) {
            projVec.copy(localVec).applyMatrix4(mapGroup.matrixWorld).project(camera);
            const cx = (projVec.x * 0.5 + 0.5) * canvasRect.width;
            const cy = (-projVec.y * 0.5 + 0.5) * canvasRect.height;
            return {
                x: canvasRect.left - stageRect.left + cx,
                y: canvasRect.top - stageRect.top + cy,
            };
        }

        if (tempCallout && tempGlowPath && tempLinePath && tempDot) {
            const box = tempCallout.getBoundingClientRect();
            const startX = box.right - stageRect.left;
            const startY = box.top + box.height * 0.5 - stageRect.top;
            const end = projectToStage(anchors.temperature);
            setSvgPath(tempGlowPath, startX, startY, end.x, end.y, "left");
            setSvgPath(tempLinePath, startX, startY, end.x, end.y, "left");
            tempDot.setAttribute("cx", end.x.toFixed(1));
            tempDot.setAttribute("cy", end.y.toFixed(1));
        }

        if (precipCallout && precipGlowPath && precipLinePath && precipDot) {
            const box = precipCallout.getBoundingClientRect();
            const startX = box.left - stageRect.left;
            const startY = box.top + box.height * 0.5 - stageRect.top;
            const end = projectToStage(anchors.precipitation);
            setSvgPath(precipGlowPath, startX, startY, end.x, end.y, "right");
            setSvgPath(precipLinePath, startX, startY, end.x, end.y, "right");
            precipDot.setAttribute("cx", end.x.toFixed(1));
            precipDot.setAttribute("cy", end.y.toFixed(1));
        }

        if (lulcCallout && lulcGlowPath && lulcLinePath && lulcArrowPath) {
            const box = lulcCallout.getBoundingClientRect();
            const startX = box.left + box.width * 0.5 - stageRect.left;
            const startY = box.top - stageRect.top;
            const end = projectToStage(anchors.lulc);
            const targetY = Math.min(startY - 24, end.y + 12);
            setUpwardArrowPath(lulcGlowPath, null, startX, startY, end.x, targetY);
            setUpwardArrowPath(lulcLinePath, lulcArrowPath, startX, startY, end.x, targetY);
        }
    }

    // Wire UI buttons & callout hover/focus theme transitions
    const onZoomIn = () => zoomBy(1 / ZOOM_FACTOR);
    const onZoomOut = () => zoomBy(ZOOM_FACTOR);
    const onReset = () => resetCamera();

    zoomInBtn?.addEventListener("click", onZoomIn);
    zoomOutBtn?.addEventListener("click", onZoomOut);
    resetBtn?.addEventListener("click", onReset);

    const onTempEnter = () => applyThemeTargets("temperature", prefersReducedMotion);
    const onPrecipEnter = () => applyThemeTargets("precipitation", prefersReducedMotion);
    const onLulcEnter = () => applyThemeTargets("lulc", prefersReducedMotion);
    const onThemeLeave = () => applyThemeTargets("neutral", prefersReducedMotion);

    tempCallout?.addEventListener("mouseenter", onTempEnter);
    tempCallout?.addEventListener("focus", onTempEnter);
    tempCallout?.addEventListener("mouseleave", onThemeLeave);
    tempCallout?.addEventListener("blur", onThemeLeave);

    precipCallout?.addEventListener("mouseenter", onPrecipEnter);
    precipCallout?.addEventListener("focus", onPrecipEnter);
    precipCallout?.addEventListener("mouseleave", onThemeLeave);
    precipCallout?.addEventListener("blur", onThemeLeave);

    lulcCallout?.addEventListener("mouseenter", onLulcEnter);
    lulcCallout?.addEventListener("focus", onLulcEnter);
    lulcCallout?.addEventListener("mouseleave", onThemeLeave);
    lulcCallout?.addEventListener("blur", onThemeLeave);

    // Resize observer
    const resizeObserver = new ResizeObserver((entries) => {
        if (disposed) return;
        for (const entry of entries) {
            const w = Math.max(Math.floor(entry.contentRect.width), 240);
            const h = Math.max(Math.floor(entry.contentRect.height), 240);
            camera.aspect = w / h;
            camera.updateProjectionMatrix();
            renderer.setSize(w, h, false);
        }
        updateConnectors();
    });
    resizeObserver.observe(canvasHost);

    // Visibility observer (pause render loop when scrolled offscreen)
    const visibilityObserver = new IntersectionObserver(
        (entries) => {
            isVisible = entries.some((item) => item.isIntersecting);
            if (isVisible && !disposed && rafId === null) {
                lastTime = performance.now();
                rafId = requestAnimationFrame(renderLoop);
            }
        },
        { threshold: 0.02 }
    );
    visibilityObserver.observe(root);

    // Main render loop
    function renderLoop(now) {
        if (disposed) return;
        if (!isVisible) {
            rafId = null;
            return;
        }
        rafId = requestAnimationFrame(renderLoop);

        const dt = Math.min((now - lastTime) / 1000, 0.05);
        lastTime = now;
        const lerpAlpha = prefersReducedMotion ? 1 : 1 - Math.exp(-7.5 * dt);

        if (cameraGoalActive) {
            const offset = camera.position.clone().sub(controls.target);
            const nextLen = THREE.MathUtils.lerp(offset.length(), targetZoomDistance, lerpAlpha);
            offset.setLength(nextLen);
            camera.position.copy(controls.target).add(offset);
            if (Math.abs(nextLen - targetZoomDistance) < 0.01) {
                cameraGoalActive = false;
            }
            updateZoomButtons(nextLen);
        }

        // Gentle breathing sway when idle and reduced-motion is off
        if (!prefersReducedMotion && !dragging) {
            const targetTiltX = -Math.PI / 2 + Math.sin(now * 0.00055) * 0.012;
            const targetTiltZ = Math.sin(now * 0.00038) * 0.016;
            mapGroup.rotation.x = THREE.MathUtils.lerp(mapGroup.rotation.x, targetTiltX, lerpAlpha * 0.4);
            mapGroup.rotation.z = THREE.MathUtils.lerp(mapGroup.rotation.z, targetTiltZ, lerpAlpha * 0.4);
        }

        // Smoothly interpolate theme colors
        sideMaterial.color.lerp(targetSideColor, lerpAlpha);
        boundaryTopMaterial.color.lerp(targetBoundaryColor, lerpAlpha);
        baseRimMaterial.color.lerp(targetBaseRimColor, lerpAlpha);
        keyLight.color.lerp(targetKeyLightColor, lerpAlpha);
        rimLight.color.lerp(targetRimLightColor, lerpAlpha);
        

        const palette = THEME_PALETTES[activeTheme];
        tempHoverColor.set(palette.hoverTint);

        for (const entry of districtEntries) {
            const desiredColor = entry === hoveredDistrict ? tempHoverColor : entry.targetColor;
            entry.topMaterial.color.lerp(desiredColor, lerpAlpha);
            if (entry.mesh.position.z !== entry.targetLift) {
                entry.mesh.position.z = THREE.MathUtils.lerp(
                    entry.mesh.position.z,
                    entry.targetLift,
                    lerpAlpha
                );
            }
        }

        controls.update();
        updateConnectors();
        renderer.render(scene, camera);
    }

    // Load GeoJSON and build 3D extruded district meshes progressively
    async function loadAndBuild() {
        const t0 = performance.now();
        let geojson;
        try {
            const response = await fetch(geojsonUrl);
            if (!response.ok) {
                throw new Error(`HTTP ${response.status} while loading ${geojsonUrl}`);
            }
            geojson = await response.json();
        } catch (err) {
            console.error("[Rajasthan3DMap] Failed to load GeoJSON:", err);
            showFallback(
                "Could not load the 41-district GeoJSON boundaries. Ensure the app is running through Flask (python run.py) and that app/static/data/rajasthan_41_districts.geojson exists."
            );
            return;
        }
        const fetchMs = Math.round(performance.now() - t0);

        if (disposed || !geojson || !Array.isArray(geojson.features) || geojson.features.length === 0) {
            showFallback("District boundary data was empty or invalid.");
            return;
        }

        const tBuildStart = performance.now();
        const bounds = computeBounds(geojson);
        const totalVertices = countGeoVertices(geojson);
        const project = createProjector(bounds);

        // Adaptive bevel: disable multi-segment bevels on high-vertex (>40k) raw GIS exports
        // to avoid multiplying triangle counts and freezing browsers.
        const useBevel = totalVertices <= BEVEL_VERTEX_THRESHOLD;
        const bevelThickness = useBevel ? 0.02 : 0;
        const bevelSize = useBevel ? 0.012 : 0;
        const topZ = SLAB_DEPTH + bevelThickness;

        const topLineVertices = [];
        const baseLineVertices = [];
        let triangleCount = 0;

        for (let i = 0; i < geojson.features.length; i += 1) {
            if (disposed) return;

            const feature = geojson.features[i];
            const name = feature.properties?.district_name || `District ${i + 1}`;
            const polys = feature.geometry.type === "Polygon"
                ? [feature.geometry.coordinates]
                : feature.geometry.coordinates;

            const shapes = [];
            for (const poly of polys) {
                if (!Array.isArray(poly) || poly.length === 0) continue;
                const outerRing = poly[0];
                const shape = ringToPath(outerRing, project, false);
                if (!shape) continue;

                // Attach all hole rings belonging to this outer polygon part.
                for (let h = 1; h < poly.length; h += 1) {
                    const holePath = ringToPath(poly[h], project, true);
                    if (holePath) shape.holes.push(holePath);
                }

                shapes.push(shape);
                pushRingSegments(topLineVertices, outerRing, project, topZ + 0.004);
                pushRingSegments(baseLineVertices, outerRing, project, 0.002);
                for (let h = 1; h < poly.length; h += 1) {
                    pushRingSegments(topLineVertices, poly[h], project, topZ + 0.004);
                    pushRingSegments(baseLineVertices, poly[h], project, 0.002);
                }
            }

            if (shapes.length === 0) continue;

            const geometry = new THREE.ExtrudeGeometry(shapes, {
                depth: SLAB_DEPTH,
                bevelEnabled: useBevel,
                bevelThickness,
                bevelSize,
                bevelSegments: useBevel ? 1 : 0,
                curveSegments: 1,
                steps: 1,
            });
            geometry.computeVertexNormals();

            triangleCount += geometry.index
                ? geometry.index.count / 3
                : geometry.attributes.position.count / 3;

            const shadeIndex = deterministicShadeIndex(name, THEME_PALETTES.neutral.topShades.length);
            const topMaterial = new THREE.MeshStandardMaterial({
                color: new THREE.Color(THEME_PALETTES.neutral.topShades[shadeIndex]),
                roughness: 0.54,
                metalness: 0.24,
            });

            const mesh = new THREE.Mesh(geometry, [topMaterial, sideMaterial]);
            const entry = {
                name,
                mesh,
                topMaterial,
                shadeIndex,
                targetColor: new THREE.Color(THEME_PALETTES.neutral.topShades[shadeIndex]),
                targetLift: 0,
            };
            mesh.userData.districtEntry = entry;
            districtEntries.push(entry);
            pickableMeshes.push(mesh);
            mapGroup.add(mesh);

            if ((i + 1) % DISTRICTS_PER_BUILD_FRAME === 0) {
                if (loadingTextEl) {
                    loadingTextEl.textContent = `Building 3D boundaries (${i + 1} / ${geojson.features.length})…`;
                }
                await nextFrame();
            }
        }

        if (disposed) return;

        // Single merged LineSegments draw call for all 78 top boundary rings
        const topLineGeo = new THREE.BufferGeometry();
        topLineGeo.setAttribute("position", new THREE.Float32BufferAttribute(topLineVertices, 3));
        const topLines = new THREE.LineSegments(topLineGeo, boundaryTopMaterial);
        mapGroup.add(topLines);

        // Single merged LineSegments draw call for subtle lower base rim
        const baseLineGeo = new THREE.BufferGeometry();
        baseLineGeo.setAttribute("position", new THREE.Float32BufferAttribute(baseLineVertices, 3));
        const baseLines = new THREE.LineSegments(baseLineGeo, baseRimMaterial);
        mapGroup.add(baseLines);

        anchors = computeAnchors(geojson.features, project, topZ);
        applyThemeTargets("neutral", true);

        const buildMs = Math.round(performance.now() - tBuildStart);
        const stats = {
            districts: districtEntries.length,
            totalVertices,
            triangleCount: Math.round(triangleCount),
            bevelEnabled: useBevel,
            fetchMs,
            buildMs,
            geojsonUrl,
        };
        window.__RAJASTHAN_3D_STATS__ = stats;
        if (showTelemetry) {
            root.dataset.r3dDistricts = String(stats.districts);
            root.dataset.r3dBuildMs = String(stats.buildMs);
            root.dataset.r3dFetchMs = String(stats.fetchMs);
            console.info("[Rajasthan3DMap] Ready:", stats);
        }

        isReady = true;
        updateZoomButtons();
        updateConnectors();
        if (loadingEl) loadingEl.classList.add("is-hidden");
    }

    function startBuildOnce() {
        if (buildStarted || disposed) return;
        buildStarted = true;
        loadAndBuild();
    }

    let loadObserver = null;
    if (lazyLoad && "IntersectionObserver" in window) {
        loadObserver = new IntersectionObserver(
            (entries) => {
                if (entries.some((item) => item.isIntersecting)) {
                    loadObserver?.disconnect();
                    loadObserver = null;
                    startBuildOnce();
                }
            },
            { rootMargin: "400px 0px", threshold: 0.01 }
        );
        loadObserver.observe(root);
    } else {
        startBuildOnce();
    }

    rafId = requestAnimationFrame(renderLoop);

    function dispose() {
        disposed = true;
        if (rafId !== null) cancelAnimationFrame(rafId);
        loadObserver?.disconnect();
        loadObserver = null;
        resizeObserver.disconnect();
        visibilityObserver.disconnect();
        controls.dispose();
        renderer.domElement.removeEventListener("webglcontextlost", onContextLost);
        renderer.domElement.removeEventListener("pointermove", handlePointerMove);
        renderer.domElement.removeEventListener("pointerleave", hideTooltip);
        renderer.domElement.removeEventListener("touchstart", handleTouchStart);
        renderer.domElement.removeEventListener("touchmove", handleTouchMove);
        renderer.domElement.removeEventListener("touchend", handleTouchEnd);
        renderer.domElement.removeEventListener("touchcancel", handleTouchEnd);
        zoomInBtn?.removeEventListener("click", onZoomIn);
        zoomOutBtn?.removeEventListener("click", onZoomOut);
        resetBtn?.removeEventListener("click", onReset);
        tempCallout?.removeEventListener("mouseenter", onTempEnter);
        tempCallout?.removeEventListener("focus", onTempEnter);
        tempCallout?.removeEventListener("mouseleave", onThemeLeave);
        tempCallout?.removeEventListener("blur", onThemeLeave);
        precipCallout?.removeEventListener("mouseenter", onPrecipEnter);
        precipCallout?.removeEventListener("focus", onPrecipEnter);
        precipCallout?.removeEventListener("mouseleave", onThemeLeave);
        precipCallout?.removeEventListener("blur", onThemeLeave);
        lulcCallout?.removeEventListener("mouseenter", onLulcEnter);
        lulcCallout?.removeEventListener("focus", onLulcEnter);
        lulcCallout?.removeEventListener("mouseleave", onThemeLeave);
        lulcCallout?.removeEventListener("blur", onThemeLeave);

        scene.traverse((obj) => {
            if (obj.geometry) obj.geometry.dispose();
            if (obj.material) {
                if (Array.isArray(obj.material)) obj.material.forEach((m) => m.dispose());
                else obj.material.dispose();
            }
        });
        renderer.dispose();
        renderer.domElement.remove();
        delete root.dataset.r3dInitialized;
    }

    return { dispose, resetCamera, setTheme: (name) => applyThemeTargets(name, prefersReducedMotion) };
}

// Auto-initialize any map section present on the page
document.querySelectorAll("[data-rajasthan-3d-map]").forEach((el) => {
    initRajasthan3DMap(el);
});
