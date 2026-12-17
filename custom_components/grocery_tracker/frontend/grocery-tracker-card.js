/*
 * Grocery Tracker card for Home Assistant.
 *
 * One section for each thing you track, as the app's Tracking page has it: its name and how many products match it, and under it a row of those products as photos. Each
 * photo has its price on it. Rest the mouse on a photo to see what the product is called and where it is sold. Swipe the row sideways, or use the arrows. Without anything
 * you track on this week's lists it shows the cheapest products at each store instead.
 * It asks the Grocery Tracker integration (version 0.3.1 or later) over Home Assistant's websocket: `grocery_tracker/dashboard`. It never talks to the app itself.
 *
 *   type: custom:grocery-tracker-card
 *   view: auto            # auto (tracked items, else the cheapest at each store) | tracked | stores
 *   match_mode: mixed     # mixed (the cheapest at each store, then the next cheapest) | stores (one for each store) | cheapest (the cheapest overall)
 *   matches: 8            # most products shown for each tracked item (1 to 20)
 *   max_items: 10         # tracked items shown (1 to 30)
 *   per: 6                # products in each store (1 to 12), for the stores view
 *   layout: scroll        # scroll (a row to swipe) | grid
 *   tile_size: medium     # small | medium | large: how big a photo is. A wider card shows more of them, never bigger ones
 *   captions: none        # none (photos and prices only) | names (the product name under each photo)
 *   show_store: true      # the store in what shows when you rest the mouse on a photo
 *   show_photos: true
 *   show_header: true
 *   title: ''             # empty uses "Your tracked items" or "The cheapest at each store"
 *   app_link: ''          # a path on Home Assistant (/local_grocery_tracker) or a web address, for the "Open Grocery Tracker" button
 *   app_label: Open Grocery Tracker
 *   refresh_minutes: 30
 *   entry_id: ''          # only if you have set up more than one Grocery Tracker
 *
 * Settings of earlier versions (columns, show_history, captions: auto) are accepted and ignored.
 * Everything from the app is drawn as text (textContent), never as HTML. A picture or a link is used only when it is a plain https address.
 */
(() => {
  'use strict';

  const VERSION = '0.3.1';
  const TAG = 'grocery-tracker-card';
  const EDITOR_TAG = 'grocery-tracker-card-editor';
  if (customElements.get(TAG)) return;                         // the file was loaded twice (by the integration and as a resource): the first one stays

  const VIEWS = ['auto', 'tracked', 'stores'];
  const MODES = ['mixed', 'stores', 'cheapest'];
  const LAYOUTS = ['scroll', 'grid'];
  const CAPTIONS = ['none', 'names'];
  const TILE_SIZES = Object.freeze({ small: 110, medium: 150, large: 200 });       // px: about how wide a photo is drawn
  const DEFAULTS = Object.freeze({
    view: 'auto', per: 6, matches: 8, match_mode: 'mixed', max_items: 10, layout: 'scroll', tile_size: 'medium', captions: 'none', show_store: true,
    show_photos: true, show_header: true, title: '', app_link: '', app_label: 'Open Grocery Tracker', refresh_minutes: 30, entry_id: '',
  });
  const LINK_OK = /^(?:https?:\/\/[^\s"'<>`\\]{1,300}|\/(?!\/)[^\s"'<>`\\]{0,299})$/;
  const MIN_TILE = 84;                                         // px: the narrowest a photo is drawn
  const MAX_ACROSS = 12;
  const GAP = 8;

  // ---- the settings ----
  const whole = (value, low, high, fallback) => {
    if (value === '' || value === null || value === undefined || typeof value === 'boolean') return fallback;      // nothing typed is not zero
    const n = Number(value);
    return Number.isFinite(n) ? Math.min(high, Math.max(low, Math.round(n))) : fallback;
  };
  const line = (value, max) => (typeof value === 'string' ? value.trim().slice(0, max) : '');
  const flag = (value, fallback) => (typeof value === 'boolean' ? value : fallback);
  const pick = (value, allowed, fallback) => (allowed.includes(value) ? value : fallback);
  const safeLink = (value) => (LINK_OK.test(value) ? value : '');

  function normalise(raw) {
    const c = raw && typeof raw === 'object' ? raw : {};
    return {
      view: pick(c.view, VIEWS, DEFAULTS.view),
      per: whole(c.per, 1, 12, DEFAULTS.per),
      matches: whole(c.matches, 1, 20, DEFAULTS.matches),
      match_mode: pick(c.match_mode, MODES, DEFAULTS.match_mode),
      max_items: whole(c.max_items, 1, 30, DEFAULTS.max_items),
      layout: pick(c.layout, LAYOUTS, DEFAULTS.layout),
      tile_size: pick(c.tile_size, Object.keys(TILE_SIZES), DEFAULTS.tile_size),
      captions: pick(c.captions, CAPTIONS, DEFAULTS.captions),
      show_store: flag(c.show_store, DEFAULTS.show_store),
      show_photos: flag(c.show_photos, DEFAULTS.show_photos),
      show_header: flag(c.show_header, DEFAULTS.show_header),
      title: line(c.title, 80),
      app_link: safeLink(line(c.app_link, 300)),
      app_label: line(c.app_label, 40) || DEFAULTS.app_label,
      refresh_minutes: whole(c.refresh_minutes, 1, 1440, DEFAULTS.refresh_minutes),
      entry_id: line(c.entry_id, 80),
    };
  }

  // ---- small helpers ----
  function h(tag, props, ...kids) {
    const el = document.createElement(tag);
    for (const [key, value] of Object.entries(props || {})) {
      if (value == null || value === false) continue;
      if (key === 'class') el.className = value;
      else if (key === 'text') el.textContent = value;
      else if (key.startsWith('on')) el.addEventListener(key.slice(2), value);
      else el.setAttribute(key, value === true ? '' : String(value));
    }
    for (const kid of kids.flat()) if (kid != null && kid !== false) el.append(kid);
    return el;
  }
  const svg = (markup) => {
    const holder = document.createElement('template');
    holder.innerHTML = markup;                                  // fixed markup written here, never anything from the app
    return holder.content.firstElementChild;
  };
  const num = (v) => (typeof v === 'number' && Number.isFinite(v) ? v : null);
  const money = (n) => '$' + Number(n).toLocaleString('en-AU', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const plural = (n, one, many) => `${n} ${n === 1 ? one : many || one + 's'}`;
  const httpsOnly = (u) => {
    try { const p = new URL(u); return p.protocol === 'https:' ? p.href : ''; } catch { return ''; }
  };
  const calm = () => !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);

  const EMPTY = {
    no_tracked: 'You are not tracking anything yet. Add things to track in the Grocery Tracker app.',
    none_seen: "Nothing you track is on this week's lists.",
    no_products: 'There are no products for this week yet.',
  };
  function describeError(err) {
    const code = err && err.code;
    if (code === 'unknown_command') return 'Update the Grocery Tracker integration to version 0.3.1 or later, then restart Home Assistant.';
    if (code === 'invalid_format') return 'The card settings were not accepted: ' + (err.message || 'invalid format') + '.';
    if (err && typeof err.message === 'string' && err.message) return err.message;
    return 'The Grocery Tracker card could not load.';
  }

  // Show only the box of the page picture a product is in (the boxes come from the app's AI reading of a catalogue page). The page picture is the store's own, drawn by
  // the browser through a window cut to the box: nothing is downloaded, cut up or saved by this card.
  function applyCrop(item) {
    const { photo, crop, img, box } = item;
    const nw = img.naturalWidth, nh = img.naturalHeight;
    if (!nw || !nh) return;
    const room = photo.getBoundingClientRect();
    const rw = room.width || 120, rh = room.height || 120;
    const [y0, x0, y1, x1] = box;
    const bw = ((x1 - x0) / 1000) * nw, bh = ((y1 - y0) / 1000) * nh;
    const scale = Math.min(rw / bw, rh / bh);
    const w = nw * scale, hh = nh * scale;
    const cw = Math.max(8, Math.round(bw * scale)), ch = Math.max(8, Math.round(bh * scale));
    Object.assign(crop.style, { width: cw + 'px', height: ch + 'px', left: Math.round((rw - cw) / 2) + 'px', top: Math.round((rh - ch) / 2) + 'px' });
    Object.assign(img.style, { width: Math.round(w) + 'px', height: Math.round(hh) + 'px', left: -Math.round((x0 / 1000) * w) + 'px', top: -Math.round((y0 / 1000) * hh) + 'px' });
  }

  const CART = '<svg viewBox="0 0 24 24" width="34" height="34" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 9h18l-2 11H5L3 9z"/><path d="M8 9l2-5M16 9l-2-5"/></svg>';

  const STYLE = `
    :host { display: block; }
    ha-card { display: block; overflow: hidden; }
    .wrap { display: grid; gap: 14px; padding: 12px 14px 14px; --gap: ${GAP}px; }
    .head { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; }
    .titles { min-width: 0; }
    .title { font-size: var(--ha-card-header-font-size, 20px); font-weight: 500; line-height: 1.25; color: var(--primary-text-color); }
    .sub { margin-top: 2px; font-size: 13px; line-height: 1.35; color: var(--secondary-text-color); }
    .app { flex: none; display: inline-flex; align-items: center; min-height: 36px; padding: 4px 14px; border-radius: 999px; border: 1px solid var(--divider-color, #ddd);
           background: transparent; color: var(--primary-color); font: inherit; font-size: 13px; font-weight: 500; cursor: pointer; }
    .app:hover { background: color-mix(in srgb, var(--primary-color) 10%, transparent); }
    .app:focus-visible, .arrow:focus-visible, .retry:focus-visible, a.tile:focus-visible, .more:focus-visible, .rail:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
    .sec { display: grid; gap: 8px; min-width: 0; }
    .sec + .sec { border-top: 1px solid var(--divider-color, #ddd); padding-top: 12px; }
    .sh { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 10px; min-width: 0; }
    .st { font-size: 15px; font-weight: 600; color: var(--primary-text-color); overflow-wrap: anywhere; }
    .sm { font-size: 12px; color: var(--secondary-text-color); white-space: nowrap; }
    .chip { padding: 1px 8px; border-radius: 999px; font-size: 11px; font-weight: 600; white-space: nowrap; color: var(--primary-text-color);
            background: color-mix(in srgb, var(--success-color, #43a047) 26%, transparent); }
    .rail-wrap { position: relative; min-width: 0; }
    .rail { display: grid; grid-auto-flow: column; grid-auto-columns: calc((100% - (var(--cols) - 1) * var(--gap)) / var(--cols)); gap: var(--gap);
            overflow-x: auto; overscroll-behavior-x: contain; scrollbar-width: none; scroll-snap-type: x proximity; padding-bottom: 2px; }
    .rail::-webkit-scrollbar { display: none; }
    .rail > * { min-width: 0; scroll-snap-align: start; }
    .grid { display: grid; grid-template-columns: repeat(var(--cols), minmax(0, 1fr)); gap: var(--gap); }
    .tile { display: flex; flex-direction: column; gap: 5px; min-width: 0; color: inherit; text-decoration: none; border-radius: 12px; align-self: start; }
    a.tile:hover .cap { text-decoration: underline; }
    .photo { position: relative; aspect-ratio: 1 / 1; border-radius: 12px; overflow: hidden; background: #fff; border: 1px solid var(--divider-color, #ddd); }
    .tile.best .photo { border-color: var(--success-color, #43a047); box-shadow: 0 0 0 1px var(--success-color, #43a047); }
    .photo.none { display: grid; place-items: center; background: color-mix(in srgb, var(--secondary-text-color, #888) 10%, transparent); color: var(--secondary-text-color); }
    .photo.plain { display: grid; place-items: center; background: color-mix(in srgb, var(--secondary-text-color, #888) 10%, transparent); }
    .photo.plain b { font-size: 17px; font-weight: 700; color: var(--primary-text-color); padding: 0 4px; }
    .photo > img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: contain; }
    .tile.sold .photo > img, .tile.sold .crop { opacity: .38; }
    .crop { position: absolute; overflow: hidden; background: #fff; }
    .crop > img { position: absolute; max-width: none; max-height: none; }
    /* the price at the bottom left, how much more than the cheapest at the bottom right (above the price when the photo is too narrow for both) */
    .pills { position: absolute; z-index: 2; left: 6px; right: 6px; bottom: 6px; display: flex; flex-wrap: wrap-reverse; justify-content: space-between; align-items: flex-end; gap: 4px; pointer-events: none; }
    .badge, .diff { padding: 2px 8px; border-radius: 999px; background: rgba(36, 41, 49, .93); color: #fff; font-size: 13px; font-weight: 700; line-height: 1.35; white-space: nowrap;
                    font-variant-numeric: tabular-nums; box-shadow: 0 1px 3px rgba(0,0,0,.35); }
    .tile.best .badge { background: #185744; }
    .tile.sold .badge { text-decoration: line-through; }
    .diff { margin-left: auto; color: #ff9e94; font-size: 12px; }
    .moved { position: absolute; z-index: 2; left: 6px; top: 6px; padding: 1px 7px; border-radius: 999px; background: #1d7a4b; color: #fff; font-size: 11px; font-weight: 700;
             line-height: 1.4; white-space: nowrap; font-variant-numeric: tabular-nums; box-shadow: 0 1px 3px rgba(0,0,0,.35); }
    .moved.up { background: #b3261e; }
    .page { position: absolute; z-index: 2; right: 6px; top: 6px; padding: 1px 7px; border-radius: 999px; font-size: 10.5px; font-weight: 600; background: rgba(0,0,0,.62); color: #fff; }
    /* what the product is called and where it is sold: shown when the mouse is on the photo (or the photo has the keyboard focus), so a row of photos stays quiet */
    .tip { position: absolute; z-index: 3; left: 0; right: 0; top: 0; padding: 8px 8px 26px; color: #fff; font-size: 12px; line-height: 1.3; pointer-events: none; opacity: 0;
           transition: opacity .12s; background: linear-gradient(to bottom, rgba(18, 22, 26, .95) 0%, rgba(18, 22, 26, .84) 62%, rgba(18, 22, 26, 0) 100%); }
    .tip .tn { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 3; line-clamp: 3; overflow: hidden; font-weight: 600; overflow-wrap: anywhere; }
    .tip .ts { display: block; margin-top: 2px; font-size: 11px; opacity: .86; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .tile:hover .tip, .tile:focus-visible .tip, .tile:focus-within .tip { opacity: 1; }
    @media (hover: none) { .tip { display: none; } }
    @media (prefers-reduced-motion: reduce) { .tip { transition: none; } }
    .ts-small .badge { font-size: 12px; padding: 1px 7px; } .ts-small .diff { font-size: 11px; padding: 1px 6px; } .ts-small .moved { font-size: 10.5px; }
    .ts-large .badge { font-size: 14px; } .ts-large .diff { font-size: 13px; } .ts-large .moved { font-size: 12px; }
    .cap { font-size: 12px; line-height: 1.3; color: var(--primary-text-color); display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; line-clamp: 2; overflow: hidden; overflow-wrap: anywhere; }
    .more { box-sizing: border-box; aspect-ratio: 1 / 1; align-self: start; display: grid; place-content: center; text-align: center; border-radius: 12px; padding: 4px;
            border: 1px dashed var(--divider-color, #bbb); background: transparent; color: var(--secondary-text-color); font: inherit; }
    .more b { display: block; font-size: 17px; font-weight: 700; color: var(--primary-text-color); }
    .more span { font-size: 11.5px; line-height: 1.25; }
    .grid .more { grid-column: 1 / -1; aspect-ratio: auto; display: flex; gap: 6px; justify-content: center; align-items: baseline; padding: 8px 10px; }   /* in a grid: a slim line, not an empty square */
    .grid .more b { display: inline; font-size: 14px; }
    button.more { cursor: pointer; }
    button.more:hover { background: color-mix(in srgb, var(--primary-color) 8%, transparent); }
    button.more span { color: var(--primary-color); }
    .note { font-size: 12.5px; color: var(--secondary-text-color); line-height: 1.4; }
    button.note { text-align: left; background: none; border: 0; padding: 0; font: inherit; font-size: 12.5px; color: var(--primary-color); cursor: pointer; }
    .state { padding: 6px 0 2px; color: var(--secondary-text-color); font-size: 14px; line-height: 1.45; }
    .state.error { color: var(--error-color, #db4437); }
    .retry { margin-top: 8px; min-height: 36px; padding: 4px 16px; border-radius: 999px; border: 1px solid currentColor; background: transparent; color: inherit; font: inherit; cursor: pointer; }
    .skeleton { display: grid; grid-template-columns: repeat(var(--cols), minmax(0, 1fr)); gap: var(--gap); }
    .skeleton i { display: block; aspect-ratio: 1 / 1; border-radius: 12px; background: color-mix(in srgb, var(--secondary-text-color, #888) 14%, transparent); animation: pulse 1.4s ease-in-out infinite; }
    @keyframes pulse { 50% { opacity: .45; } }
    @media (prefers-reduced-motion: reduce) { .skeleton i { animation: none; } .rail { scroll-behavior: auto; } }
    /* the arrows float over the end of a row: what is under them is blurred and faded, not cut off by a block. They cover the photos, not the text under them. */
    .arrow { position: absolute; z-index: 4; top: 0; width: 52px; padding: 0; border: 0; background: transparent; color: var(--primary-color); cursor: pointer; display: flex; align-items: center; isolation: isolate; }
    .arrow[hidden] { display: none; }
    .arrow.prev { left: 0; justify-content: flex-start; padding-left: 2px; }
    .arrow.next { right: 0; justify-content: flex-end; padding-right: 2px; }
    .arrow::before { content: ""; position: absolute; inset: 0; z-index: -1; pointer-events: none; -webkit-backdrop-filter: blur(5px); backdrop-filter: blur(5px); }
    .arrow.prev::before { background: linear-gradient(to right, color-mix(in srgb, var(--ha-card-background, var(--card-background-color, #fff)) 55%, transparent), transparent);
                          -webkit-mask-image: linear-gradient(to right, #000 40%, transparent); mask-image: linear-gradient(to right, #000 40%, transparent); }
    .arrow.next::before { background: linear-gradient(to left, color-mix(in srgb, var(--ha-card-background, var(--card-background-color, #fff)) 55%, transparent), transparent);
                          -webkit-mask-image: linear-gradient(to left, #000 40%, transparent); mask-image: linear-gradient(to left, #000 40%, transparent); }
    .arrow span { display: grid; place-items: center; width: 34px; height: 34px; border-radius: 50%; font-size: 21px; line-height: 1; font-weight: 700;
                  background: var(--ha-card-background, var(--card-background-color, #fff)); border: 1px solid var(--divider-color, #ddd); box-shadow: 0 1px 4px rgba(0,0,0,.25); }
  `;

  class GroceryTrackerCard extends HTMLElement {
    constructor() {
      super();
      this.attachShadow({ mode: 'open' });
      this._config = null;
      this._hass = null;
      this._data = null;
      this._error = null;
      this._loading = false;
      this._loadedAt = 0;
      this._ticket = 0;
      this._timer = null;
      this._observer = null;
      this._crops = [];
      this._rails = new Map();
      this._cols = null;
      this._connected = false;
      this._onVisible = () => { if (!document.hidden && this._hass && this._config && !this._loading && this._stale()) this._load(); };
      const style = document.createElement('style');
      style.textContent = STYLE;
      this._card = document.createElement('ha-card');
      this.shadowRoot.append(style, this._card);
    }

    static getConfigElement() { return document.createElement(EDITOR_TAG); }
    static getStubConfig() { return { view: 'auto', matches: 8, layout: 'scroll', tile_size: 'medium' }; }

    setConfig(config) {
      if (!config || typeof config !== 'object' || Array.isArray(config)) throw new Error('Invalid configuration');
      const before = this._config ? this._signature(this._config) : null;
      this._config = normalise(config);
      this._cols = null;                                         // the number across may have changed: it is worked out again from the width
      if (this._connected) this._startTimer();
      if (this._hass && (before !== this._signature(this._config) || !this._data)) this._load();
      else this._render();
    }

    set hass(hass) {
      const first = !this._hass;
      this._hass = hass;                                         // Home Assistant sets this on every state change: it must stay cheap
      if (first && this._config) this._load();
    }
    get hass() { return this._hass; }

    getCardSize() { return 2 + 2 * Math.max(1, (this._data && this._data.sections ? this._data.sections.length : 2)); }
    getGridOptions() { return { columns: 12, min_columns: 4 }; }

    connectedCallback() {
      this._connected = true;
      this._startTimer();
      document.addEventListener('visibilitychange', this._onVisible);
      if (typeof ResizeObserver === 'function') {
        this._observer = new ResizeObserver(() => this._resized());
        this._observer.observe(this);
      }
      // Home Assistant sets the settings, then hass, then adds the card to the page: the load that hass started is still running, so it is not started again here.
      if (this._hass && this._config && !this._loading && (this._stale() || !this._data)) this._load();
    }

    disconnectedCallback() {
      this._connected = false;
      clearInterval(this._timer);
      this._timer = null;
      document.removeEventListener('visibilitychange', this._onVisible);
      if (this._observer) { this._observer.disconnect(); this._observer = null; }
    }

    _signature(c) { return JSON.stringify([c.view, c.per, c.matches, c.match_mode, c.max_items, c.entry_id]); }
    _stale() { return Date.now() - this._loadedAt > this._config.refresh_minutes * 60000; }
    _startTimer() {
      clearInterval(this._timer);
      if (this._config) this._timer = setInterval(() => { if (this._hass && !document.hidden) this._load(); }, this._config.refresh_minutes * 60000);
    }

    async _load() {
      if (!this._hass || !this._config) return;
      const ticket = ++this._ticket;
      const c = this._config;
      this._loading = true;
      if (!this._data) this._render();
      try {
        const data = await this._hass.callWS({
          type: 'grocery_tracker/dashboard', view: c.view, per: c.per, matches: c.matches, mode: c.match_mode, items: c.max_items,
          ...(c.entry_id ? { entry_id: c.entry_id } : {}),
        });
        if (ticket !== this._ticket) return;                     // a newer request has been made since: this answer is out of date
        this._data = data && typeof data === 'object' ? data : null;
        this._error = this._data ? null : 'The Grocery Tracker integration answered with something unexpected.';
      } catch (err) {
        if (ticket !== this._ticket) return;
        this._error = describeError(err);
      }
      this._loading = false;
      this._loadedAt = Date.now();
      this._render();
    }

    // How many photos fit across: as many as the card has room for at the size chosen, so a wider card shows more of them rather than bigger ones.
    _fit(width) {
      const target = TILE_SIZES[this._config ? this._config.tile_size : DEFAULTS.tile_size];
      const inner = width - 28;
      let cols = Math.floor((inner + GAP) / (target + GAP));
      if (cols < 2 && inner >= 2 * MIN_TILE + GAP) cols = 2;
      return Math.max(1, Math.min(MAX_ACROSS, cols));
    }

    _resized() {
      const width = this.getBoundingClientRect().width;
      if (!width) return;
      const cols = this._fit(width);
      if (cols !== this._cols) { this._cols = cols; this._card.style.setProperty('--cols', String(cols)); }
      for (const item of this._crops) applyCrop(item);
      for (const sync of this._rails.values()) sync();
    }

    _openApp() {
      const link = this._config && this._config.app_link;
      if (!link) return;
      if (link.startsWith('/')) {
        window.history.pushState(null, '', link);
        window.dispatchEvent(new CustomEvent('location-changed', { detail: { replace: false }, bubbles: true, composed: true }));
      } else {
        window.open(link, '_blank', 'noopener,noreferrer');
      }
    }

    _when() {
      const d = this._data && this._data.updated ? new Date(this._data.updated) : null;
      if (!d || Number.isNaN(d.getTime())) return '';
      const lang = this._hass && this._hass.locale && this._hass.locale.language ? this._hass.locale.language : undefined;
      return d.toLocaleString(lang, { weekday: 'short', day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' });
    }

    _summary() {
      const d = this._data;
      if (!d || d.view !== 'tracked' || !d.counts) return '';
      const c = d.counts;
      const bits = [`${c.seen} of your ${plural(c.tracked, 'tracked item')} ${c.seen === 1 ? 'is' : 'are'} on this week's lists`];
      if (c.under_target) bits.push(`${c.under_target} under your target`);
      return bits.join(' \u00b7 ');
    }

    _render() {
      if (!this._config) return;
      const c = this._config;
      const kept = new Map([...this._rails].map(([id, sync]) => [id, sync.rail ? sync.rail.scrollLeft : 0]));
      this._crops = [];
      this._rails = new Map();
      const cols = this._cols || this._fit(this.getBoundingClientRect().width || 480);
      this._card.style.setProperty('--cols', String(cols));
      const body = h('div', { class: `wrap ts-${c.tile_size}` });
      const d = this._data;
      if (c.show_header) body.append(this._header(d));
      if (this._error && !d) {
        body.append(h('div', { class: 'state error', role: 'alert' }, h('div', { text: this._error }), h('button', { class: 'retry', type: 'button', text: 'Try again', onclick: () => this._load() })));
      } else if (!d) {
        body.append(h('div', { class: 'skeleton', 'aria-busy': 'true', 'aria-label': 'Loading' }, ...Array.from({ length: cols }, () => h('i'))));
      } else {
        if (this._error) body.append(h('div', { class: 'state error', role: 'alert' }, `Could not refresh: ${this._error} Showing what was loaded earlier.`));
        for (const section of Array.isArray(d.sections) ? d.sections : []) if (section && typeof section === 'object') body.append(this._section(section));
        if (d.empty && EMPTY[d.empty]) body.append(h('div', { class: 'state' }, EMPTY[d.empty]));
        const hidden = num(d.more_items);
        if (hidden && hidden > 0) body.append(this._linkNote(`+${plural(hidden, 'more tracked item')} in the app`));
        if (Array.isArray(d.not_seen) && d.not_seen.length) {
          const more = d.not_seen_more ? ` and ${d.not_seen_more} more` : '';
          body.append(h('div', { class: 'note' }, `Not seen this week: ${d.not_seen.map(String).join(', ')}${more}`));
        }
      }
      this._card.replaceChildren(body);
      this._resized();
      requestAnimationFrame(() => { for (const [id, left] of kept) { const sync = this._rails.get(id); if (sync && sync.rail) { sync.rail.scrollLeft = left; sync(); } } });
    }

    _linkNote(textLine) {
      return this._config.app_link ? h('button', { class: 'note', type: 'button', text: `${textLine} \u203a`, onclick: () => this._openApp() }) : h('div', { class: 'note', text: textLine });
    }

    _header(d) {
      const c = this._config;
      const bits = [this._summary(), d ? (this._when() ? `Updated ${this._when()}` : '') : ''].filter(Boolean);
      return h('div', { class: 'head' },
        h('div', { class: 'titles' },
          h('div', { class: 'title', text: c.title || (d && d.title) || 'Grocery Tracker' }),
          bits.length ? h('div', { class: 'sub', text: bits.join(' \u00b7 ') }) : null),
        c.app_link ? h('button', { class: 'app', type: 'button', text: `${c.app_label} \u203a`, onclick: () => this._openApp() }) : null);
    }

    // One section: a tracked item (its name, how many products match it, then a row of them) or one store's cheapest products.
    _section(section) {
      const c = this._config;
      const tracked = section.kind === 'tracked';
      const products = (Array.isArray(section.products) ? section.products : []).filter((p) => p && typeof p === 'object');
      const tiles = products.map((p) => this._tile(p, tracked, products.length > 1));
      const hidden = num(section.more);
      if (tracked && hidden && hidden > 0) tiles.push(this._moreTile(hidden));
      const group = h('section', { class: 'sec' });
      if (section.title) {
        group.append(h('div', { class: 'sh' },
          h('span', { class: 'st', text: String(section.title) }),
          section.meta ? h('span', { class: 'sm', text: String(section.meta) }) : null,
          tracked && section.under_target ? h('span', { class: 'chip', text: num(section.target) != null ? `Under your ${money(section.target)} target` : 'Under your target' }) : null));
      }
      if (c.layout === 'grid') {
        group.append(h('div', { class: 'grid' }, ...tiles));
        return group;
      }
      const rail = h('div', { class: 'rail', tabindex: '0', role: 'group', 'aria-label': `${section.title || 'Products'}: scroll sideways` }, ...tiles);
      const prev = h('button', { class: 'arrow prev', type: 'button', 'aria-label': 'Scroll back', hidden: true }, h('span', { text: '\u2039', 'aria-hidden': 'true' }));
      const next = h('button', { class: 'arrow next', type: 'button', 'aria-label': 'Scroll on', hidden: true }, h('span', { text: '\u203a', 'aria-hidden': 'true' }));
      const sync = () => {
        const over = rail.scrollWidth > rail.clientWidth + 1;
        prev.hidden = !over || rail.scrollLeft <= 4;
        next.hidden = !over || rail.scrollLeft + rail.clientWidth >= rail.scrollWidth - 4;
        const photo = rail.querySelector('.photo');                          // the arrows cover the pictures, not a caption under them
        for (const arrow of [prev, next]) arrow.style.height = photo ? photo.offsetHeight + 'px' : '';
      };
      sync.rail = rail;
      rail.addEventListener('scroll', sync, { passive: true });
      for (const [button, sign] of [[prev, -1], [next, 1]]) {
        button.addEventListener('click', () => rail.scrollBy({ left: sign * rail.clientWidth * 0.85, behavior: calm() ? 'auto' : 'smooth' }));
      }
      this._rails.set(String(section.id || section.title || this._rails.size), sync);
      group.append(h('div', { class: 'rail-wrap' }, rail, prev, next));
      requestAnimationFrame(sync);
      return group;
    }

    // The last tile of a tracked item's row: how many more products match, and (when the app's address is set) a way into the app to see them.
    _moreTile(count) {
      const inner = [h('b', { text: `+${count}` }), h('span', { text: this._config.app_link ? 'more in the app' : 'more' })];
      return this._config.app_link
        ? h('button', { class: 'more', type: 'button', 'aria-label': `${plural(count, 'more product')}: open the app`, onclick: () => this._openApp() }, ...inner)
        : h('div', { class: 'more', role: 'note', 'aria-label': plural(count, 'more product') }, ...inner);
    }

    _tile(p, tracked, compare) {
      const c = this._config;
      const price = num(p.price), was = num(p.was_price), diff = tracked && compare ? num(p.diff) : null, moved = num(p.moved);
      const link = typeof p.url === 'string' ? httpsOnly(p.url) : '';
      const movedWords = moved != null && moved < 0 ? `down ${money(-moved)} from last week` : moved != null && moved > 0 ? `up ${money(moved)} from last week` : '';
      const label = [p.name, price != null ? money(price) : '', was != null ? `was ${money(was)}` : '', c.show_store ? p.store : '', diff != null && diff > 0 ? `${money(diff)} more than the cheapest` : '',
                     movedWords, p.sold_out ? 'sold out' : '', p.special ? 'on special' : ''].filter(Boolean).join(', ');
      const best = !!(tracked && compare && p.cheapest);
      const tile = h(link ? 'a' : 'div', { class: `tile${best ? ' best' : ''}${p.sold_out ? ' sold' : ''}`, 'aria-label': label,
                                            ...(link ? { href: link, target: '_blank', rel: 'noopener noreferrer' } : { role: 'group' }) });
      tile.append(c.show_photos ? this._photo(p, price, diff, moved) : h('div', { class: 'photo plain', ...(p.name ? { title: String(p.name) } : {}) }, price != null ? h('b', { text: money(price) }) : null));
      if (c.captions === 'names' && p.name) tile.append(h('div', { class: 'cap', text: String(p.name), title: String(p.name) }));
      return tile;
    }

    _photo(p, price, diff, moved) {
      const c = this._config;
      const src = typeof p.image === 'string' ? httpsOnly(p.image) : '';
      const photo = h('div', { class: src ? 'photo' : 'photo none' });
      if (!src) {
        photo.append(svg(CART));
      } else {
        const img = h('img', { alt: '', src, loading: 'lazy', decoding: 'async', referrerpolicy: 'no-referrer', draggable: 'false' });
        const b = Array.isArray(p.box) && p.box.length === 4 && p.box.every((n) => typeof n === 'number' && n >= 0 && n <= 1000) && p.box[2] > p.box[0] && p.box[3] > p.box[1] ? p.box : null;
        if (b) {
          const crop = h('div', { class: 'crop' }, img);
          photo.append(crop);
          const item = { photo, crop, img, box: b };
          this._crops.push(item);
          img.addEventListener('load', () => applyCrop(item));
          if (img.complete) applyCrop(item);
        } else {
          photo.append(img);
        }
        img.addEventListener('error', () => {                                // a picture that will not load: the placeholder, keeping the price and what is written on top of it
          for (const node of [...photo.children]) if (!node.matches('.pills, .moved, .page, .tip')) node.remove();
          photo.prepend(svg(CART));
          photo.classList.add('none');
        });
      }
      if (moved != null && moved !== 0) photo.append(h('span', { class: `moved ${moved < 0 ? 'down' : 'up'}`, 'aria-hidden': 'true', text: `${moved < 0 ? '\u25bc' : '\u25b2'} ${money(Math.abs(moved))}` }));
      if (p.ai && p.page) photo.append(h('span', { class: 'page', text: `Page ${p.page}` }));
      if (price != null || (diff != null && diff > 0)) {
        photo.append(h('div', { class: 'pills' },
          price != null ? h('span', { class: 'badge', text: money(price) }) : null,
          diff != null && diff > 0 ? h('span', { class: 'diff', text: `+${money(diff)}` }) : null));
      }
      const where = [c.show_store ? p.store : '', num(p.was_price) != null ? `was ${money(p.was_price)}` : '', p.special ? 'on special' : '', p.sold_out ? 'sold out' : ''].filter(Boolean).join(' \u00b7 ');
      if (p.name || where) {
        photo.append(h('div', { class: 'tip', 'aria-hidden': 'true' }, p.name ? h('span', { class: 'tn', text: String(p.name) }) : null, where ? h('span', { class: 'ts', text: where }) : null));
      }
      return photo;
    }
  }

  // ---- the editor Home Assistant shows when you add or change the card ----
  const EDITOR_FIELDS = [
    { key: 'title', label: 'Title', kind: 'text', hint: 'Empty uses "Your tracked items" or "The cheapest at each store".' },
    { key: 'view', label: 'What to show', kind: 'select', options: [['auto', 'Automatic: my tracked items, or the cheapest at each store when none are on the lists'], ['tracked', 'Only my tracked items'], ['stores', 'The cheapest at each store']] },
    { key: 'match_mode', label: 'Products shown for each tracked item', kind: 'select', options: [['mixed', 'The cheapest at each store, then the next cheapest'], ['stores', 'The cheapest at each store only'], ['cheapest', 'The cheapest overall']] },
    { key: 'matches', label: 'Most products for each tracked item', kind: 'number', min: 1, max: 20, hint: 'The rest are counted at the end of the row.' },
    { key: 'max_items', label: 'Most tracked items to show', kind: 'number', min: 1, max: 30, hint: 'In the same order as the app\'s Tracking page.' },
    { key: 'per', label: 'Products in each store', kind: 'number', min: 1, max: 12, hint: 'For the cheapest-at-each-store view.' },
    { key: 'layout', label: 'Layout', kind: 'select', options: [['scroll', 'A row to swipe sideways'], ['grid', 'A grid']] },
    { key: 'tile_size', label: 'Size of a photo', kind: 'select', options: [['small', 'Small'], ['medium', 'Medium'], ['large', 'Large']], hint: 'A wider card shows more photos, not bigger ones.' },
    { key: 'captions', label: 'Text under each photo', kind: 'select', options: [['none', 'None: the name shows when you rest the mouse on a photo'], ['names', 'The product name']] },
    { key: 'show_store', label: 'Show the store when you rest the mouse on a photo', kind: 'check' },
    { key: 'show_photos', label: 'Show photos', kind: 'check' },
    { key: 'show_header', label: 'Show the title and summary', kind: 'check' },
    { key: 'app_link', label: 'Link to the app', kind: 'text', hint: 'A path on Home Assistant such as /local_grocery_tracker, or a web address. Empty for no button.', placeholder: '/local_grocery_tracker' },
    { key: 'app_label', label: 'Button name', kind: 'text', placeholder: DEFAULTS.app_label },
    { key: 'refresh_minutes', label: 'Refresh every (minutes)', kind: 'number', min: 1, max: 1440 },
    { key: 'entry_id', label: 'Which app (only if you set up more than one)', kind: 'text', hint: 'The integration entry id. Empty uses the only one.' },
  ];
  const EDITOR_STYLE = `
    :host { display: block; }
    .form { display: grid; gap: 14px; }
    label.field { display: grid; gap: 4px; font-size: 14px; color: var(--primary-text-color); }
    label.field > span.cap { font-weight: 500; }
    label.check { display: flex; align-items: center; gap: 10px; font-size: 14px; color: var(--primary-text-color); min-height: 40px; }
    input[type=text], input[type=number], select { box-sizing: border-box; width: 100%; min-height: 44px; padding: 8px 12px; font: inherit; color: var(--primary-text-color);
      background: var(--card-background-color, #fff); border: 1px solid var(--divider-color, #bbb); border-radius: 8px; }
    input:focus-visible, select:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 1px; }
    input[type=checkbox] { width: 20px; height: 20px; accent-color: var(--primary-color); }
    .hint { font-size: 12.5px; color: var(--secondary-text-color); line-height: 1.35; }
  `;

  class GroceryTrackerCardEditor extends HTMLElement {
    constructor() {
      super();
      this.attachShadow({ mode: 'open' });
      this._config = {};
      this._controls = new Map();
      this._built = false;
    }

    set hass(hass) { this._hass = hass; }
    get hass() { return this._hass; }

    setConfig(config) {
      this._config = config && typeof config === 'object' ? { ...config } : {};
      if (!this._built) this._build();
      this._show();
    }

    _build() {
      this._built = true;
      const style = document.createElement('style');
      style.textContent = EDITOR_STYLE;
      const form = h('div', { class: 'form' });
      for (const field of EDITOR_FIELDS) {
        let control;
        if (field.kind === 'select') control = h('select', {}, ...field.options.map(([value, text]) => h('option', { value, text })));
        else if (field.kind === 'number') control = h('input', { type: 'number', inputmode: 'numeric', min: field.min, max: field.max, step: '1' });
        else if (field.kind === 'check') control = h('input', { type: 'checkbox' });
        else control = h('input', { type: 'text', autocomplete: 'off', spellcheck: 'false', placeholder: field.placeholder || '' });
        control.dataset.key = field.key;
        control.addEventListener('change', () => this._changed(field, control));
        this._controls.set(field.key, control);
        if (field.kind === 'check') form.append(h('label', { class: 'check' }, control, h('span', { text: field.label })));
        else form.append(h('label', { class: 'field' }, h('span', { class: 'cap', text: field.label }), control, field.hint ? h('span', { class: 'hint', text: field.hint }) : null));
      }
      this.shadowRoot.append(style, form);
    }

    _show() {
      const shown = normalise(this._config);
      for (const field of EDITOR_FIELDS) {
        const control = this._controls.get(field.key);
        if (this.shadowRoot.activeElement === control) continue;           // do not move the cursor of what is being typed in
        if (field.kind === 'check') control.checked = shown[field.key];
        else if (field.kind === 'text') control.value = typeof this._config[field.key] === 'string' ? this._config[field.key] : '';     // what was typed, so the grey placeholder still shows the default
        else control.value = String(shown[field.key] != null ? shown[field.key] : '');
      }
    }

    _changed(field, control) {
      const next = { ...this._config };
      if (field.kind === 'check') {
        next[field.key] = control.checked;
      } else if (field.kind === 'number') {
        const clamped = whole(control.value, field.min, field.max, DEFAULTS[field.key]);
        control.value = String(clamped);
        next[field.key] = clamped;
      } else {
        const value = control.value.trim();
        if (field.key === 'app_link' && value && !LINK_OK.test(value)) {
          control.setCustomValidity('A path such as /local_grocery_tracker, or a web address starting with http:// or https://, with no spaces.');
          control.reportValidity();
          return;                                                         // an unusable address is not saved
        }
        control.setCustomValidity('');
        if (value) next[field.key] = value; else delete next[field.key];
      }
      this._config = next;
      this.dispatchEvent(new CustomEvent('config-changed', { detail: { config: next }, bubbles: true, composed: true }));
    }
  }

  customElements.define(TAG, GroceryTrackerCard);
  customElements.define(EDITOR_TAG, GroceryTrackerCardEditor);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: TAG,
    name: 'Grocery Tracker',
    description: 'Each thing you track as a row of photos with their prices. Rest the mouse on a photo for its name. Needs the Grocery Tracker integration 0.3.1 or later.',
    preview: true,
    documentationURL: 'https://github.com/Lilydales/HA-Grocery-Tracker',
  });
  // eslint-disable-next-line no-console
  console.info(`%c GROCERY-TRACKER-CARD %c ${VERSION} `, 'color:#fff;background:#185744;font-weight:700', 'color:#185744;background:#e2f2e7');
})();
