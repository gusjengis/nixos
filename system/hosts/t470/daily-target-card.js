// Display-only daily schedule. Points come from the shared AC coordinator.
export function scheduleModel(points) {
  if (!Array.isArray(points) || points.length < 2) throw new Error("Schedule unavailable");
  const sorted = points.map((p) => {
    if (!p || typeof p.seconds !== "number" || !Number.isFinite(p.seconds) ||
        p.seconds < 0 || p.seconds >= 86400 ||
        typeof p.temperature !== "number" || !Number.isFinite(p.temperature) ||
        (p.end_temperature !== undefined &&
         (typeof p.end_temperature !== "number" || !Number.isFinite(p.end_temperature)))) {
      throw new Error("Invalid schedule");
    }
    return { ...p };
  }).sort((a, b) => a.seconds - b.seconds);
  if (sorted.some((p, i) => i && p.seconds === sorted[i - 1].seconds)) {
    throw new Error("Schedule times must differ");
  }
  const segments = sorted.flatMap((p, i) => {
    const end = i + 1 < sorted.length ? sorted[i + 1].seconds : sorted[0].seconds + 86400;
    const finish = p.end_temperature ?? p.temperature;
    return [-86400, 0].flatMap((offset) => {
      const start = p.seconds + offset, stop = end + offset;
      if (stop <= 0 || start >= 86400) return [];
      const at = (s) => p.temperature + (finish - p.temperature) * (s - start) / (stop - start);
      const a = Math.max(0, start), b = Math.min(86400, stop);
      return [{ start: a, end: b, from: at(a), to: at(b) }];
    });
  }).sort((a, b) => a.start - b.start);
  const temperatures = sorted.flatMap((p) => [p.temperature, p.end_temperature ?? p.temperature]);
  return { points: sorted, segments, initial: segments[0].from,
    minimum: Math.floor(Math.min(...temperatures) - 0.5),
    maximum: Math.ceil(Math.max(...temperatures) + 0.5) };
}

export function stepPath(model, x, y) {
  let temperature = model.initial;
  return `M ${x(0)} ${y(temperature)}` + model.segments.map((s) => {
    const jump = temperature !== s.from ? ` V ${y(s.from)}` : "";
    temperature = s.to;
    return jump + (s.from === s.to ? ` H ${x(s.end)}` : ` L ${x(s.end)} ${y(s.to)}`);
  }).join("");
}

export function clockLabel(seconds) {
  const h = Math.floor(seconds / 3600) % 24;
  const m = String(Math.floor(seconds / 60) % 60).padStart(2, "0");
  const s = seconds % 60;
  return `${h % 12 || 12}:${m}` + (s ? `:${String(s).padStart(2, "0")}` : "") + ` ${h < 12 ? "AM" : "PM"}`;
}

const escape = (s) => String(s).replace(/[&<>"']/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

export function chartMarkup(points, width = 600) {
  const model = scheduleModel(points);
  const left = 45, right = width - 16, top = 24, bottom = 202;
  const x = (s) => +(left + s / 86400 * (right - left)).toFixed(2);
  const y = (t) => +(bottom - (t - model.minimum) / (model.maximum - model.minimum) * (bottom - top)).toFixed(2);
  const tickHours = width < 450 ? [0, 6, 12, 18, 24] : [0, 3, 6, 9, 12, 15, 18, 21, 24];
  const labels = model.points.map((p, i) => `${p.label || "Change"} ${clockLabel(p.seconds)} → ${p.temperature}°F` +
    (p.end_temperature !== undefined ? `; ramp to ${p.end_temperature}°F by ${clockLabel(model.points[(i + 1) % model.points.length].seconds)}` : ""));
  const description = `Daily target temperature. ${labels.join(". ")}. Slopes are linear ramps; vertical jumps are instant target changes.`;
  const grid = Array.from({ length: model.maximum - model.minimum + 1 }, (_, i) => model.minimum + i).map((t) =>
    `<line class="grid" x1="${left}" x2="${right}" y1="${y(t)}" y2="${y(t)}"/>
     <text x="${left - 9}" y="${y(t) + 4}" text-anchor="end">${t}°</text>`).join("");
  const ticks = tickHours.map((h) =>
    `<text class="time-tick" x="${x(h * 3600)}" y="225" text-anchor="${h === 0 ? "start" : h === 24 ? "end" : "middle"}">${clockLabel(h * 3600).replace(":00", "")}</text>`).join("");
  const markers = model.points.map((p, i) => {
    const previous = model.points[(i + model.points.length - 1) % model.points.length];
    const old = previous.end_temperature ?? previous.temperature;
    return `<g><title>${escape(`${p.label || "Change"}: ${clockLabel(p.seconds)}, ${p.temperature}°F`)}</title>
      <line class="guide" x1="${x(p.seconds)}" x2="${x(p.seconds)}" y1="${top}" y2="${bottom}"/>
      <circle class="before" cx="${x(p.seconds)}" cy="${y(old)}" r="4"/>
      <circle class="point" cx="${x(p.seconds)}" cy="${y(p.temperature)}" r="4.5"/></g>`;
  }).join("");
  const scheduleMarkers = model.points.filter(p => /^(wake|sleep)$/i.test(p.label || "")).map(p => {
    const label = p.label.toLowerCase() === "wake" ? "Wake" : "Sleep";
    const color = label === "Wake" ? "#f4c76b" : "#8faaff";
    const end = p.seconds > 0.8 * 86400;
    return `<g class="schedule-marker" data-marker="${label.toLowerCase()}" style="color:${color}">
      <title>${label}: ${clockLabel(p.seconds)}</title>
      <line x1="${x(p.seconds)}" x2="${x(p.seconds)}" y1="${top}" y2="${bottom}"/>
      <text x="${x(p.seconds)+(end?-4:4)}" y="${top-7}" text-anchor="${end?"end":"start"}">${label}</text>
    </g>`;
  }).join("");
  return `<svg viewBox="0 0 ${width} 240" role="img" aria-labelledby="chart-title chart-description">
    <title id="chart-title">Daily target temperature</title><desc id="chart-description">${escape(description)}</desc>
    ${grid}${ticks}<path class="target" d="${stepPath(model, x, y)}"/>${markers}${scheduleMarkers}
    </svg><div class="transitions">${model.points.map((p) =>
      `<div><strong>${escape(p.label || "Change")}</strong> <span>${clockLabel(p.seconds)}</span> <b>${p.temperature}°F${p.end_temperature !== undefined ? ` → ${p.end_temperature}°F` : ""}</b></div>`).join("")}</div>`;
}

if (typeof customElements !== "undefined") {
  class DailyTargetCard extends HTMLElement {
    constructor() {
      super(); this.attachShadow({ mode: "open" }); this._width = 600;
      this._observer = new ResizeObserver(([entry]) => {
        const width = Math.max(250, Math.round(entry.contentRect.width) - 32);
        if (width !== this._width) { this._width = width; this._render(); }
      });
    }
    setConfig(config) {
      this._config = { entity: "climate.shared_ac", ...config };
      this._render();
    }
    set hass(hass) {
      const points = hass.states[this._config?.entity || "climate.shared_ac"]?.attributes.daily_schedule;
      const signature = JSON.stringify(points);
      if (signature !== this._signature || !this._rendered) {
        this._signature = signature; this._points = points; this._render();
      }
    }
    connectedCallback() { this._observer.observe(this); }
    disconnectedCallback() { this._observer.disconnect(); }
    getCardSize() { return 5; }
    getGridOptions() { return { columns: 12, rows: 6, min_columns: 6, min_rows: 5 }; }
    _render() {
      let content;
      try { content = chartMarkup(this._points, this._width); }
      catch { content = '<p class="unavailable">Schedule unavailable. Check the Sleep and Wake time helpers.</p>'; }
      this._rendered = true;
      this.shadowRoot.innerHTML = `<style>
        :host { display: block; }
        ha-card { padding: 16px; box-sizing: border-box; height: 100%; color: var(--primary-text-color); }
        h2 { font-size: 20px; font-weight: 500; margin: 0 0 4px; }
        .subtitle, .note { color: var(--secondary-text-color); font-size: 12px; }
        .note { margin: 12px 0 0; }
        svg { display: block; width: 100%; overflow: visible; margin-top: 8px; }
        svg text { fill: var(--secondary-text-color); font-size: 12px; font-family: inherit; }
        .grid { stroke: var(--divider-color, #ddd); stroke-width: 1; }
        .guide { stroke: var(--secondary-text-color); stroke-dasharray: 3 5; opacity: .25; }
        .schedule-marker line { stroke: currentColor; stroke-width: 1.5; stroke-dasharray: 4 3; }
        .schedule-marker text { fill: currentColor; font-size: 11px; font-weight: 600; }
        .target { fill: none; stroke: var(--primary-color, #03a9f4); stroke-width: 3; stroke-linejoin: round; }
        .point { fill: var(--primary-color, #03a9f4); }
        .before { fill: var(--ha-card-background, var(--card-background-color, white)); stroke: var(--primary-color, #03a9f4); stroke-width: 2; }
        .transitions { display: flex; flex-wrap: wrap; gap: 8px 24px; font-size: 13px; }
        .transitions div { display: flex; gap: 8px; align-items: baseline; }
        .transitions span { color: var(--secondary-text-color); }
        .transitions b { color: var(--primary-color, #03a9f4); }
        .unavailable { color: var(--secondary-text-color); padding: 30px 0; }
      </style><ha-card><h2>Daily target temperature</h2><div class="subtitle">24-hour schedule · °F</div>
      ${content}<p class="note">Scheduled target, not measured temperature. Slopes are gradual ramps; vertical jumps are instant target changes.</p></ha-card>`;
    }
  }
  customElements.define("daily-target-card", DailyTargetCard);
  window.customCards = window.customCards || [];
  window.customCards.push({ type: "daily-target-card", name: "Daily target temperature", description: "Shared AC's exact 24-hour target schedule" });
}
