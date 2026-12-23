let map = null;
let currentTileLayer = null;
let markerLayer = null;
let facilitiesCache = [];
let hotspotsCache = [];
let activeLayerMode = "osm";
let tileErrorCount = 0;

function esc(s) { return String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;"); }

const COLOR_MAP = {
  CRITICAL_INDUSTRIAL_FIRE: "#ef4444",
  PERSISTENT_THERMAL_SOURCE: "#38bdf8",
  AGRICULTURAL_OR_FOREST_FIRE: "#f59e0b",
  LOW_CONFIDENCE_NOISE: "#94a3b8",
};

const TILE_PROVIDERS = {
  osm: {
    url: "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
    attr: "&copy; OpenStreetMap contributors",
    label: "OSM Street Tiles",
  },
  satellite: {
    url: "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
    attr: "Tiles &copy; Esri World Imagery",
    label: "Esri Satellite",
  },
  dark: {
    url: "https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png",
    attr: "&copy; OpenStreetMap &copy; CARTO",
    label: "CARTO Dark",
  },
};

// Simplified India geographic outline (lat, lng) for the built-in 100% offline vector map
const INDIA_OUTLINE = [
  [35.5, 74.5], [34.2, 78.5], [31.5, 79.0], [28.0, 81.5], [27.3, 88.2], [28.2, 96.2],
  [25.5, 94.5], [22.2, 92.8], [22.0, 88.8], [20.5, 86.8], [17.7, 83.3], [15.5, 80.2],
  [13.0, 80.3], [10.0, 79.8], [8.1, 77.5], [9.9, 76.2], [12.8, 74.8], [15.4, 73.8],
  [19.0, 72.8], [21.5, 72.6], [20.8, 70.5], [23.2, 68.7], [24.6, 70.8], [27.0, 69.5],
  [30.5, 73.8], [33.5, 73.8], [35.5, 74.5],
];

function setMapBadge(text) {
  const b = document.getElementById("map-mode-badge");
  if (b) b.textContent = text;
}

function showOfflineCanvas(reason) {
  activeLayerMode = "offline";
  document.getElementById("map-layer-select").value = "offline";
  document.getElementById("offline-map-wrap").classList.add("active");
  setMapBadge(reason || "Map: Offline Geo-Canvas");
  drawOfflineGeoCanvas();
}

function hideOfflineCanvas() {
  document.getElementById("offline-map-wrap").classList.remove("active");
}

function applyTileLayer(mode) {
  if (mode === "offline" || typeof L === "undefined" || !map) {
    showOfflineCanvas(typeof L === "undefined" ? "Map: Offline (CDN Blocked)" : "Map: Offline Geo-Canvas");
    return;
  }
  hideOfflineCanvas();
  activeLayerMode = mode;
  tileErrorCount = 0;

  if (currentTileLayer) {
    map.removeLayer(currentTileLayer);
    currentTileLayer = null;
  }
  const prov = TILE_PROVIDERS[mode] || TILE_PROVIDERS.osm;
  currentTileLayer = L.tileLayer(prov.url, { attribution: prov.attr, maxZoom: 18 });

  // Automatic fallback if campus firewall / offline network blocks map tiles!
  currentTileLayer.on("tileerror", () => {
    tileErrorCount += 1;
    if (tileErrorCount >= 4 && activeLayerMode !== "offline") {
      if (mode === "osm") {
        applyTileLayer("satellite");
      } else {
        showOfflineCanvas("Map: Auto-Offline Fallback");
      }
    }
  });

  currentTileLayer.addTo(map);
  setMapBadge(`Map: ${prov.label}`);
  setTimeout(() => map && map.invalidateSize(), 200);
}

/* ---------- Built-in Interactive Offline India Geo-Canvas ---------- */
const GEO_BOUNDS = { minLat: 6.5, maxLat: 36.5, minLng: 67.5, maxLng: 98.0 };
let canvasHitPoints = [];

function projectGeo(lat, lng, w, h) {
  const pad = 26;
  const x = pad + ((lng - GEO_BOUNDS.minLng) / (GEO_BOUNDS.maxLng - GEO_BOUNDS.minLng)) * (w - pad * 2);
  const y = h - pad - ((lat - GEO_BOUNDS.minLat) / (GEO_BOUNDS.maxLat - GEO_BOUNDS.minLat)) * (h - pad * 2);
  return [x, y];
}

function drawOfflineGeoCanvas(highlightId = null) {
  const canvas = document.getElementById("offline-canvas");
  if (!canvas) return;
  const rect = canvas.parentElement.getBoundingClientRect();
  const w = Math.max(360, Math.floor(rect.width));
  const h = Math.max(360, Math.floor(rect.height));
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext("2d");

  // Tactical background + lat/lng graticule
  ctx.fillStyle = "#091224";
  ctx.fillRect(0, 0, w, h);

  ctx.strokeStyle = "rgba(56, 189, 248, 0.12)";
  ctx.lineWidth = 1;
  ctx.font = "11px Segoe UI, sans-serif";
  ctx.fillStyle = "rgba(148, 163, 184, 0.7)";
  for (let lat = 10; lat <= 35; lat += 5) {
    const [, y] = projectGeo(lat, GEO_BOUNDS.minLng, w, h);
    ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(w, y); ctx.stroke();
    ctx.fillText(`${lat}°N`, 6, y - 3);
  }
  for (let lng = 70; lng <= 95; lng += 5) {
    const [x] = projectGeo(GEO_BOUNDS.minLat, lng, w, h);
    ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, h); ctx.stroke();
    ctx.fillText(`${lng}°E`, x + 3, 14);
  }

  // India silhouette polygon
  ctx.beginPath();
  INDIA_OUTLINE.forEach(([lat, lng], idx) => {
    const [x, y] = projectGeo(lat, lng, w, h);
    if (idx === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  });
  ctx.closePath();
  ctx.fillStyle = "rgba(30, 41, 59, 0.85)";
  ctx.fill();
  ctx.strokeStyle = "#38bdf8";
  ctx.lineWidth = 1.6;
  ctx.stroke();

  canvasHitPoints = [];

  // Draw green OSM industrial sites
  facilitiesCache.forEach((f) => {
    const [x, y] = projectGeo(f.lat, f.lng, w, h);
    ctx.beginPath();
    ctx.arc(x, y, 7, 0, Math.PI * 2);
    ctx.fillStyle = "rgba(34, 197, 94, 0.25)";
    ctx.fill();
    ctx.strokeStyle = "#22c55e";
    ctx.lineWidth = 1.5;
    ctx.stroke();
    canvasHitPoints.push({ x, y, r: 9, label: `🏭 OSM Facility: ${f.name} (${f.type}, ${f.state}) [${f.lat}, ${f.lng}]` });
  });

  // Draw classified thermal hotspots
  hotspotsCache.forEach((hs) => {
    const [x, y] = projectGeo(hs.lat, hs.lng, w, h);
    const col = COLOR_MAP[hs.classification] || "#f97316";
    const radius = hs.id === highlightId ? 11 : hs.severity === "CRITICAL" ? 7.5 : 5.5;
    ctx.beginPath();
    ctx.arc(x, y, radius, 0, Math.PI * 2);
    ctx.fillStyle = col;
    ctx.fill();
    ctx.strokeStyle = "#ffffff";
    ctx.lineWidth = hs.id === highlightId ? 2.5 : 1.2;
    ctx.stroke();
    canvasHitPoints.push({
      x, y, r: radius + 4,
      label: `#${hs.id} ${hs.classification} | FRP: ${hs.frp_mw} MW, Persist: ${hs.persistence_days}d | Nearest: ${hs.nearest_facility} (${hs.distance_km} km)`,
    });
  });
}

function inspectCanvasAt(ev) {
  const canvas = document.getElementById("offline-canvas");
  const rect = canvas.getBoundingClientRect();
  const mx = ev.clientX - rect.left;
  const my = ev.clientY - rect.top;
  let best = null;
  let bestDist = 999;
  for (const pt of canvasHitPoints) {
    const d = Math.hypot(mx - pt.x, my - pt.y);
    if (d <= pt.r && d < bestDist) {
      bestDist = d;
      best = pt;
    }
  }
  if (best) document.getElementById("offline-tooltip").textContent = best.label;
}

/* ---------- Map & App Initialization ---------- */
async function initMapAndData() {
  document.getElementById("offline-canvas").addEventListener("mousemove", inspectCanvasAt);
  document.getElementById("offline-canvas").addEventListener("click", inspectCanvasAt);

  // Wait briefly if fallback CDN script is still loading
  if (typeof L === "undefined") {
    await new Promise((r) => setTimeout(r, 900));
  }

  const facRes = await fetch("/api/facilities");
  const facData = await facRes.json();
  facilitiesCache = facData.facilities || [];
  document.getElementById("k-fac").textContent = facData.count;

  if (typeof L !== "undefined") {
    map = L.map("gis-map", { preferCanvas: true }).setView([20.2, 79.0], 5);
    markerLayer = L.layerGroup().addTo(map);
    facilitiesCache.forEach((f) => {
      L.circle([f.lat, f.lng], { radius: 3500, color: "#22c55e", weight: 1.5, fillOpacity: 0.14 })
        .addTo(map)
        .bindPopup(`<b>🏭 ${esc(f.name)}</b><br/>Type: ${esc(f.type)} (${esc(f.state)})`);
    });
    applyTileLayer("osm");
    window.addEventListener("resize", () => {
      if (map) map.invalidateSize();
      if (activeLayerMode === "offline") drawOfflineGeoCanvas();
    });
  } else {
    showOfflineCanvas("Map: Offline Geo-Canvas");
  }

  await refreshFirmsStatus();
  await loadHotspots();
}

function renderMetrics(m) {
  if (!m) return;
  document.getElementById("metrics-strip").innerHTML = `
    <span><strong>Training Data:</strong> ${esc(m.dataset_source)} (${m.total_rows} rows)</span>
    <span><strong>OSM Registry:</strong> ${esc(m.osm_source)}</span>
    <span><strong>Hold-out Accuracy:</strong> ${m.holdout_accuracy_pct}%</span>
    <span><strong>Macro-F1:</strong> ${m.holdout_macro_f1}</span>
    <span><strong>Index:</strong> scipy.cKDTree O(log M)</span>
  `;
}

async function loadHotspots() {
  const cls = document.getElementById("filter-cls").value;
  const res = await fetch(`/api/hotspots?classification=${encodeURIComponent(cls)}`);
  const data = await res.json();
  hotspotsCache = data.hotspots || [];

  renderMetrics(data.model_metrics);
  document.getElementById("k-crit").textContent = data.summary.critical_industrial_fires;
  document.getElementById("k-pers").textContent = data.summary.persistent_thermal_sources;
  document.getElementById("k-agri").textContent = data.summary.agri_forest_fires;
  document.getElementById("k-noise").textContent = data.summary.low_confidence_noise;

  if (map && markerLayer) {
    markerLayer.clearLayers();
    hotspotsCache.forEach((h) => {
      const col = COLOR_MAP[h.classification] || "#f97316";
      L.circleMarker([h.lat, h.lng], {
        radius: h.severity === "CRITICAL" ? 10 : 7,
        color: "#ffffff",
        weight: 1.5,
        fillColor: col,
        fillOpacity: 0.9,
      })
        .addTo(markerLayer)
        .bindPopup(
          `<b>#${h.id} ${esc(h.classification)}</b><br/>FRP: ${h.frp_mw} MW | Persistence: ${h.persistence_days}d<br/>Nearest: ${esc(h.nearest_facility)} (${h.distance_km} km)<br/><i>${esc(h.recommended_action)}</i>`
        );
    });
  }
  if (activeLayerMode === "offline") drawOfflineGeoCanvas();

  document.getElementById("hotspots-tbody").innerHTML = hotspotsCache
    .map(
      (h) => `
      <tr style="cursor:pointer;" onclick="focusHotspot(${h.id}, ${h.lat}, ${h.lng})">
        <td>#${h.id}</td>
        <td><span class="badge badge-${esc(h.severity)}">${esc(h.classification)}</span></td>
        <td>${h.frp_mw} MW / ${h.persistence_days}d</td>
        <td>${esc(h.nearest_facility)} (${h.distance_km} km)</td>
        <td onclick="event.stopPropagation();">${h.acknowledged ? "✅ Ack" : `<button class="btn btn-secondary btn-sm" onclick="ackHotspot(${h.id})">Acknowledge</button>`}</td>
      </tr>`
    )
    .join("");
}

function focusHotspot(id, lat, lng) {
  if (activeLayerMode === "offline") {
    drawOfflineGeoCanvas(id);
    const h = hotspotsCache.find((x) => x.id === id);
    if (h) document.getElementById("offline-tooltip").textContent = `Selected #${h.id}: ${h.classification} | ${h.recommended_action}`;
  } else if (map) {
    map.setView([lat, lng], 10);
  }
}

async function ackHotspot(id) {
  await fetch(`/api/hotspots/${id}/ack`, { method: "POST" });
  loadHotspots();
}

/* ---------- Controls & Forms ---------- */
document.getElementById("map-layer-select").addEventListener("change", (e) => applyTileLayer(e.target.value));
document.getElementById("filter-cls").addEventListener("change", loadHotspots);

document.getElementById("toggle-guide-btn").addEventListener("click", () => {
  const g = document.getElementById("guide-card");
  g.style.display = g.style.display === "none" ? "block" : "none";
});
document.getElementById("hide-guide-btn").addEventListener("click", () => {
  document.getElementById("guide-card").style.display = "none";
});

async function refreshFirmsStatus() {
  const res = await fetch("/api/firms-config");
  const st = await res.json();
  document.getElementById("nav-firms-mode").textContent = st.firms_api_configured ? "Live API Key Set" : "Offline CSV Mode";
}

const firmsModal = document.getElementById("firms-modal");
document.getElementById("open-firms-modal").addEventListener("click", () => firmsModal.classList.add("open"));
document.getElementById("close-firms-modal").addEventListener("click", () => firmsModal.classList.remove("open"));
document.getElementById("firms-config-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const res = await fetch("/api/firms-config", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ map_key: document.getElementById("cfg-firms-key").value }),
  });
  const st = await res.json();
  document.getElementById("firms-cfg-out").innerHTML = `<div class="banner banner-ok">Saved! Mode: ${st.firms_api_configured ? "Live NASA FIRMS API" : "Offline CSV Mode"}</div>`;
  refreshFirmsStatus();
});

document.getElementById("preset-fire").addEventListener("click", () => {
  document.getElementById("c-lat").value = "17.5315";
  document.getElementById("c-lng").value = "78.1880";
  document.getElementById("c-frp").value = "162";
  document.getElementById("c-bright").value = "392";
  document.getElementById("c-conf").value = "95";
  document.getElementById("c-pers").value = "0.5";
});

document.getElementById("preset-steel").addEventListener("click", () => {
  document.getElementById("c-lat").value = "22.2260";
  document.getElementById("c-lng").value = "84.8650";
  document.getElementById("c-frp").value = "48";
  document.getElementById("c-bright").value = "340";
  document.getElementById("c-conf").value = "90";
  document.getElementById("c-pers").value = "25";
});

document.getElementById("classify-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const out = document.getElementById("c-out");
  const res = await fetch("/api/hotspots/classify", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      lat: parseFloat(document.getElementById("c-lat").value),
      lng: parseFloat(document.getElementById("c-lng").value),
      frp_mw: parseFloat(document.getElementById("c-frp").value),
      brightness_k: parseFloat(document.getElementById("c-bright").value),
      confidence_pct: parseFloat(document.getElementById("c-conf").value),
      persistence_days: parseFloat(document.getElementById("c-pers").value),
    }),
  });
  const data = await res.json();
  if (!res.ok) {
    out.innerHTML = `<div class="banner banner-err">${esc(data.detail)}</div>`;
    return;
  }
  const h = data.hotspot;
  out.innerHTML = `<div class="banner banner-ok">${esc(h.classification)} (${h.model_confidence_pct}%) — ${esc(h.recommended_action)}</div>`;
  await loadHotspots();
  focusHotspot(h.id, h.lat, h.lng);
});

document.getElementById("csv-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const out = document.getElementById("csv-out");
  const f = document.getElementById("csv-file").files[0];
  if (!f) return;
  const fd = new FormData();
  fd.append("file", f);
  const res = await fetch("/api/hotspots/upload-firms", { method: "POST", body: fd });
  const data = await res.json();
  out.innerHTML = res.ok
    ? `<div class="banner banner-ok">Processed ${data.rows_processed} FIRMS satellite hotspots!</div>`
    : `<div class="banner banner-err">${esc(data.detail)}</div>`;
  loadHotspots();
});

document.getElementById("fetch-live-btn").addEventListener("click", async () => {
  const out = document.getElementById("csv-out");
  const btn = document.getElementById("fetch-live-btn");
  btn.disabled = true;
  out.innerHTML = `<div class="banner banner-ok">Contacting NASA FIRMS Area API...</div>`;
  try {
    const res = await fetch("/api/hotspots/fetch-live-firms", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ days: 1, max_rows: 35 }),
    });
    const data = await res.json();
    out.innerHTML = res.ok
      ? `<div class="banner banner-ok">Fetched & classified ${data.rows_processed} live NASA FIRMS VIIRS hotspots!</div>`
      : `<div class="banner banner-err">${esc(data.detail)}</div>`;
    if (res.ok) loadHotspots();
  } catch (err) {
    out.innerHTML = `<div class="banner banner-err">${esc(err.message)}</div>`;
  } finally {
    btn.disabled = false;
  }
});

document.getElementById("reset-demo-btn").addEventListener("click", async () => {
  if (!confirm("Reset detections to the 8 seeded India corridor demo hotspots?")) return;
  await fetch("/api/demo/reset", { method: "POST" });
  loadHotspots();
});

document.addEventListener("DOMContentLoaded", initMapAndData);
