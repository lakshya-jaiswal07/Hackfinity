// Leaflet map: one divIcon marker per message, styled by urgency + status.

import { esc, URGENCY, STATUS_LABEL, needsText } from "./format.js";

const DEFAULT_CENTER = [12.9716, 77.5946]; // Bengaluru
let map, layer, incidentLayer, accuracyCircle = null, onSelect = () => {};
const incidentCircles = new Map(); // incident id -> L.Circle
const markers = new Map(); // id -> L.Marker

export function initMap(el, selectCb) {
  onSelect = selectCb;
  map = L.map(el, { zoomControl: true, maxZoom: 19 }).setView(DEFAULT_CENTER, 12);
  // Keyless tile sources (CARTO now needs an API key).
  const ESRI = "https://server.arcgisonline.com/ArcGIS/rest/services";
  const esriAttr = 'Tiles &copy; <a href="https://www.esri.com">Esri</a>';
  // Light gray canvas, tinted warm in CSS, so urgency colours are the only colour on the map.
  const paper = L.layerGroup([
    L.tileLayer(`${ESRI}/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}`, { maxNativeZoom: 16, maxZoom: 19, className: "tiles-paper", attribution: `${esriAttr} &mdash; Esri, HERE, Garmin, &copy; OpenStreetMap contributors` }),
    L.tileLayer(`${ESRI}/Canvas/World_Light_Gray_Reference/MapServer/tile/{z}/{y}/{x}`, { maxNativeZoom: 16, maxZoom: 19, className: "tiles-paper" }),
  ]).addTo(map);
  const street = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
  });
  const satellite = L.tileLayer(`${ESRI}/World_Imagery/MapServer/tile/{z}/{y}/{x}`, {
    maxZoom: 19, attribution: `${esriAttr} &mdash; Esri, Maxar, Earthstar Geographics`,
  });
  L.control.layers({ Plain: paper, Streets: street, Satellite: satellite }, null, { position: "topright" }).addTo(map);
  incidentLayer = L.layerGroup().addTo(map);
  layer = L.layerGroup().addTo(map);
}

function pinClass(s, selected, fresh) {
  const base = s.type === "STATUS" ? "pin pin-status" : `pin u${s.urgency} s-${s.status}`;
  const teamed = s.team && s.status !== "resolved" ? " teamed" : "";
  return `${base}${teamed}${selected ? " selected" : ""}${fresh ? " fresh" : ""}`;
}

function tooltip(s) {
  if (s.type === "STATUS") return `<b>Field update</b><br>${esc(s.note || "No note")}`;
  return `<b>${esc(URGENCY[s.urgency]?.short)}</b> · ${esc(STATUS_LABEL[s.status])}<br>` +
    `${s.people_count} people · ${esc(needsText(s.needs))}` +
    (s.team ? `<br>Team: ${esc(s.team.name)}` : "");
}

/** Draw exactly `items` (the filtered list); hide the rest. */
export function renderMarkers(items, { selectedId, freshIds }) {
  const visible = new Set();
  for (const s of items) {
    visible.add(s.id);
    const selected = s.id === selectedId, fresh = freshIds.has(s.id);
    const key = `${s.status}|${s.urgency}|${selected}|${fresh}|${s.lat}|${s.lng}|${s.team?.id ?? ""}|${s.team?.name ?? ""}`;
    let m = markers.get(s.id);
    if (!m) {
      m = L.marker([s.lat, s.lng], { keyboard: false });
      m.on("click", () => onSelect(s.id, { fromMap: true }));
      markers.set(s.id, m);
    }
    if (m._key !== key) {
      m.setLatLng([s.lat, s.lng]);
      m.setIcon(L.divIcon({ className: "pin-wrap", html: `<span class="${pinClass(s, selected, fresh)}"></span>`, iconSize: [24, 24], iconAnchor: [12, 12] }));
      m.unbindTooltip().bindTooltip(tooltip(s), { direction: "top", offset: [0, -10] });
      m.setZIndexOffset(selected ? 10000 : s.type === "STATUS" ? -500 : s.status === "resolved" ? -1000 : (2 - s.urgency) * 300);
      m._key = key;
    }
    if (!layer.hasLayer(m)) layer.addLayer(m);
  }
  for (const [id, m] of markers) if (!visible.has(id) && layer.hasLayer(m)) layer.removeLayer(m);
}

/** Highlight the accuracy radius of the selected message; optionally fly to it. */
export function focus(s, { fly }) {
  if (accuracyCircle) { accuracyCircle.remove(); accuracyCircle = null; }
  if (!s) return;
  accuracyCircle = L.circle([s.lat, s.lng], {
    radius: Math.max(s.accuracy_m, 5), color: "#111111", weight: 1, dashArray: "2 4", fillColor: "#111111", fillOpacity: 0.05, interactive: false,
  }).addTo(map);
  if (fly) map.flyTo([s.lat, s.lng], Math.max(map.getZoom(), 16), { duration: 0.6 }); // 16 = sharpest native tile level
  else if (!map.getBounds().contains([s.lat, s.lng])) map.panTo([s.lat, s.lng]);
}

export function fitTo(items) {
  if (!items.length) return;
  const b = L.latLngBounds(items.map((s) => [s.lat, s.lng]));
  map.fitBounds(b, { padding: [40, 40], maxZoom: 15 });
}

const URGENCY_COLOR = { 0: "#B3261E", 1: "#B4610E", 2: "#7D7A2B" }; // keep in sync with --u0..--u2 in app.css

/** Dashed circles around incidents (2+ reports about the same spot).
 *  groups: [{ id, lat, lng, radius, count, people, maxUrgency, topId }] */
export function renderIncidents(groups) {
  const keep = new Set();
  for (const g of groups) {
    keep.add(g.id);
    let c = incidentCircles.get(g.id);
    const style = { radius: g.radius, color: URGENCY_COLOR[g.maxUrgency] || "#787774", weight: 1.25,
                    dashArray: "4 4", fillOpacity: 0.06 };
    if (!c) {
      c = L.circle([g.lat, g.lng], style);
      c.on("click", () => onSelect(c._topId, { fromMap: true }));
      incidentCircles.set(g.id, c);
    }
    c.setLatLng([g.lat, g.lng]);
    c.setStyle(style);
    c.setRadius(g.radius);
    c._topId = g.topId;
    c.unbindTooltip().bindTooltip(`<b>Site</b> · ${g.count} reports · up to ${g.people} people`, { sticky: true });
    if (!incidentLayer.hasLayer(c)) incidentLayer.addLayer(c);
  }
  for (const [id, c] of incidentCircles) if (!keep.has(id) && incidentLayer.hasLayer(c)) incidentLayer.removeLayer(c);
}

/** Forget all markers (after a data reset). */
export function clearMap() {
  layer.clearLayers();
  incidentLayer.clearLayers();
  markers.clear();
  incidentCircles.clear();
  focus(null, {});
}
