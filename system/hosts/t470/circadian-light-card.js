/* Read-only 24-hour schedule strip. Mirrors AL's linear brightness and solar colour curves. */
(() => {
  const mod = n => ((n % 86400) + 86400) % 86400;
  const clamp = n => Math.max(0, Math.min(1, n));
  const clock = seconds => {
    const m = Math.floor(mod(seconds) / 60);
    const h = Math.floor(m / 60);
    return `${h % 12 || 12}:${String(m % 60).padStart(2, '0')} ${h < 12 ? 'AM' : 'PM'}`;
  };
  function model(p, lamps = false) {
    if (Object.values(p).some(v => !Number.isFinite(v))) throw Error('Schedule unavailable');
    const span = mod(p.sleep - p.wake) - p.sunset_lead * 60;
    const ramp = p.morning_ramp * 60, fade = p.transition * 60;
    if (!(span > 2 * Math.max(fade, p.golden * 60) &&
          86400 - span > Math.max((p.dawn + p.dusk) * 60, 2 * fade, fade + ramp) &&
          p.white_day >= p.white_night && p.ceiling_day >= p.ceiling_night)) {
      throw Error('Schedule not applied: overlapping fades or invalid day/night levels');
    }
    const peak = lamps ? p.lamp_level : p.ceiling_day;
    const floor = lamps ? p.lamp_level : p.ceiling_night;
    const sample = seconds => {
      const elapsed = mod(seconds - p.wake + ramp);
      const morning = elapsed < span / 2 + ramp;
      const day = mod(seconds - p.wake);
      let brightness;
      if (morning) {
        const minimum = lamps && ramp > 0 ? 1 : floor;
        brightness = minimum + (peak - minimum) * clamp(ramp ? elapsed / ramp : day);
      } else {
        // After sunset this remains at the night floor; before ramp it does too.
        brightness = floor + (peak - floor) * clamp((span - day) / fade);
      }
      const position = day < span ? 1 - ((day - span / 2) / (span / 2)) ** 2 : 0;
      const whiteFloor = morning ? Math.min(4000, p.white_day) : p.white_night;
      const kelvin = 5 * Math.round((whiteFloor + (p.white_day - whiteFloor) * position) / 5);
      return {seconds, brightness, kelvin};
    };
    return {sample, rampStart: mod(p.wake - ramp), wake: p.wake,
      sunset: mod(p.wake + span), noon: mod(p.wake + span / 2)};
  }
  // Approximate black-body colour, for display only (not a photometric measurement).
  function whiteRGB(kelvin, brightness = 100) {
    const t = kelvin / 100;
    const channel = v => Math.round(Math.max(0, Math.min(255, v)) * clamp(brightness / 100));
    return `rgb(${[
      t <= 66 ? 255 : 329.698727446 * (t - 60) ** -0.1332047592,
      t <= 66 ? 99.4708025861 * Math.log(t) - 161.1195681661 : 288.1221695283 * (t - 60) ** -0.0755148492,
      t >= 66 ? 255 : t <= 19 ? 0 : 138.5177312231 * Math.log(t - 10) - 305.0447927307
    ].map(channel).join(',')})`;
  }
  const keys = ['morning_ramp','sunset_lead','transition','golden','dawn','dusk',
    'lamp_level','ceiling_day','ceiling_night','white_day','white_night'];
  function parameters(states) {
    const time = id => {
      const value = states[`input_datetime.${id}`]?.state;
      if (!/^\d\d:\d\d:\d\d$/.test(value || '')) return NaN;
      return value.split(':').reduce((n, v) => n * 60 + Number(v), 0);
    };
    return {wake: time('wake_time'), sleep: time('sleep_time'), ...Object.fromEntries(
      keys.map(k => [k, Number(states[`input_number.circadian_${k}`]?.state ?? NaN)]))};
  }
  if (typeof module !== 'undefined') module.exports = {model, parameters, whiteRGB, clock};
  if (typeof customElements === 'undefined') return;
  class CircadianLightCard extends HTMLElement {
    constructor() {
      super();
      this.attachShadow({mode:'open'});
      this._width = 600;
      this.observer = new ResizeObserver(([entry]) => {
        const width = Math.max(250, Math.round(entry.contentRect.width) - 32);
        if (width !== this._width) {
          this._width = width;
          if (this.p) this.render(this.p);
        }
      });
      this.shadowRoot.addEventListener('pointermove', e => {
        const svg = this.shadowRoot.querySelector('svg');
        if (!svg || !this.curve) return;
        const rect = svg.getBoundingClientRect();
        const seconds = Math.max(0, Math.min(86400,
          ((e.clientX - rect.left) / rect.width * this._width - 45) / (this._width - 61) * 86400));
        const point = this.curve.sample(seconds);
        this.shadowRoot.querySelector('output').textContent =
          `${clock(seconds)} · ${point.brightness.toFixed(0)}% · ${point.kelvin} K`;
      });
    }
    connectedCallback() { this.observer.observe(this); }
    disconnectedCallback() { this.observer.disconnect(); }
    setConfig(config) {
      if (!['overheads','lamps'].includes(config.profile)) throw Error('Expected overheads or lamps profile');
      this.config = config;
      this.key = null;
    }
    getCardSize() { return 3; }
    getGridOptions() { return {columns:12, rows:3, min_columns:6}; }
    set hass(hass) {
      const p = parameters(hass.states), key = JSON.stringify(p);
      if (key === this.key) return;
      this.key = key;
      this.p = p;
      this.render(p);
    }
    render(p) {
      const root = this.shadowRoot;
      root.innerHTML = `<style>
        :host{display:block}
        ha-card{padding:16px;box-sizing:border-box}h2{font-size:20px;font-weight:400;margin:0 0 8px}
        p,output{font-size:12px;color:var(--secondary-text-color);margin:6px;display:block}
        svg{width:100%;height:auto;display:block;touch-action:pan-y}
        text{fill:var(--secondary-text-color);font:12px sans-serif}
        .plot{stroke:var(--divider-color)}
        .schedule-marker line{stroke:currentColor;stroke-width:1.5;stroke-dasharray:4 3}
        .schedule-marker text{fill:currentColor;font-size:11px;font-weight:600}
      </style><ha-card><h2></h2><div class="chart"></div><output>Move along strip for time, brightness and white point</output>
      <p>24-hour schedule when on · colour + brightness illustrated · not override/history</p></ha-card>`;
      root.querySelector('h2').textContent = this.config.title || (this.config.profile === 'lamps' ? 'Lamps' : 'Overheads');
      let curve;
      try { curve = this.curve = model(p, this.config.profile === 'lamps'); }
      catch (e) { this.curve = null; root.querySelector('output').textContent = e.message; return; }
      const times = new Set(Array.from({length:289}, (_, i) => i * 300));
      // Preserve exact corners and the lamp's off-hours-floor → dawn reset.
      for (const t of [curve.rampStart, curve.wake, curve.noon, curve.sunset - p.transition * 60, curve.sunset]) {
        for (const delta of [-0.01, 0, 0.01]) times.add(mod(t + delta));
      }
      const points = [...times].sort((a,b) => a-b).map(curve.sample);
      // Match daily-target-card's responsive 45 px left / 16 px right plot insets.
      const width = this._width, left = 45, right = width - 16;
      const x = s => left + s / 86400 * (right - left);
      const stops = points.map(v => `<stop offset="${v.seconds / 864}%" stop-color="${whiteRGB(v.kelvin,v.brightness)}"/>`).join('');
      const hours = width < 450 ? [0,6,12,18,24] : [0,3,6,9,12,15,18,21,24];
      const ticks = hours.map(h => `<text class="time-tick" x="${x(h*3600)}" y="120" text-anchor="${h===0?'start':h===24?'end':'middle'}">${clock(h*3600).replace(':00','')}</text>`).join('');
      const markers = [['Wake',p.wake,'#f4c76b'],['Sleep',p.sleep,'#8faaff']].map(([label,time,color])=>{
        const end = time > 0.8 * 86400;
        return `<g class="schedule-marker" data-marker="${label.toLowerCase()}" style="color:${color}">
          <title>${label}: ${clock(time)}</title>
          <line x1="${x(time)}" x2="${x(time)}" y1="18" y2="98"/>
          <text x="${x(time)+(end?-4:4)}" y="12" text-anchor="${end?'end':'start'}">${label}</text>
        </g>`;
      }).join('');
      root.querySelector('.chart').innerHTML = `<svg viewBox="0 0 ${width} 132" role="img" aria-label="24-hour strip showing scheduled light colour and brightness">
        <defs><linearGradient id="white" gradientUnits="userSpaceOnUse" x1="${left}" x2="${right}">${stops}</linearGradient></defs>
        <rect class="plot" x="${left}" y="18" width="${right-left}" height="80" rx="6" fill="url(#white)"/>
        ${ticks}${markers}
      </svg>`;
    }
  }
  customElements.define('circadian-light-card', CircadianLightCard);
  window.customCards = window.customCards || [];
  window.customCards.push({type:'circadian-light-card',name:'Circadian lighting',description:'24-hour colour and brightness strip'});
})();
