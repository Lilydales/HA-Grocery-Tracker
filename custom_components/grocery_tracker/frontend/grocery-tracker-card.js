/*
 * Grocery Tracker card for Home Assistant.
 *
 * Shows your tracked items (or the cheapest products at each store) as photos with prices, as a row you can swipe or a grid, and links to the app.
 * It asks the Grocery Tracker integration (version 0.2.0 or later) over Home Assistant's websocket: `grocery_tracker/dashboard`. It never talks to the app itself.
 *
 *   type: custom:grocery-tracker-card
 *   view: auto            # auto (tracked items, else the cheapest at each store) | tracked | stores
 *   per: 6                # products in each store (1 to 12), for the stores view
 *   layout: scroll        # scroll (a row to swipe) | grid
 *   columns: 3            # how many products fit across (1 to 6)
 *   show_photos: true
 *   show_store: true
 *   show_header: true
 *   title: ''             # empty uses "Your tracked items" or "The cheapest at each store"
 *   app_link: ''          # a path on Home Assistant (/local_grocery_tracker) or a web address, for the "Open Grocery Tracker" button
 *   app_label: Open Grocery Tracker
 *   refresh_minutes: 30
 *   entry_id: ''          # only if you have set up more than one Grocery Tracker
 *
 * Everything from the app is drawn as text (textContent), never as HTML. A picture or a link is used only when it is a plain https address.
 */
(() => {
  'use strict';

  const VERSION = '0.2.0';
  const TAG = 'grocery-tracker-card';
  const EDITOR_TAG = 'grocery-tracker-card-editor';
  if (customElements.get(TAG)) return;                         // the file was loaded twice (by the integration and as a resource): the first one stays

  const VIEWS = ['auto', 'tracked', 'stores'];
  const LAYOUTS = ['scroll', 'grid'];
  const DEFAULTS = Object.freeze({
    view: 'auto', per: 6, layout: 'scroll', columns: 3, show_photos: true, show_store: true, show_header: true,
    title: '', app_link: '', app_label: 'Open Grocery Tracker', refresh_minutes: 30, entry_id: '',
  });
  const LINK_OK = /^(?:https?:\/\/[^\s"'<>`\\]{1,300}|\/(?!\/)[^\s"'<>`\\]{0,299})$/;
  const MIN_TILE = 104;                                        // px: the narrowest a product is drawn, so the columns shrink on a narrow card

  // ---- the settings ----
  const whole = (value, low, high, fallback) => {
    if (value === '' || value === null || value === undefined || typeof value === 'boolean') return fallback;      // nothing typed is not zero
    const n = Number(value);
    return Number.isFinite(n) ? Math.min(high, Math.max(low, Math.round(n))) : fallback;
  };
  const line = (value, max) => (typeof value === 'string' ? value.trim().slice(0, max) : '');
  const flag = (value, fallback) => (typeof value === 'boolean' ? value : fallback);
  const safeLink = (value) => (LINK_OK.test(value) ? value : '');

  function normalise(raw) {
    const c = raw && typeof raw === 'object' ? raw : {};
    return {
      view: VIEWS.includes(c.view) ? c.view : DEFAULTS.view,
      per: whole(c.per, 1, 12, DEFAULTS.per),
      layout: LAYOUTS.includes(c.layout) ? c.layout : DEFAULTS.layout,
      columns: whole(c.columns, 1, 6, DEFAULTS.columns),
      show_photos: flag(c.show_photos, DEFAULTS.show_photos),
      show_store: flag(c.show_store, DEFAULTS.show_store),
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
  const money = (n) => '$' + Number(n).toLocaleString('en-AU', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const plural = (n, one, many) => `${n} ${n === 1 ? one : many || one + 's'}`;
  const httpsOnly = (u) => {
    try { const p = new URL(u); return p.protocol === 'https:' ? p.href : ''; } catch { return ''; }
  };

  const EMPTY = {
    no_tracked: 'You are not tracking anything yet. Add things to track in the Grocery Tracker app.',
    none_seen: "Nothing you track is on this week's lists.",
    no_products: 'There are no products for this week yet.',
  };
  function describeError(err) {
    const code = err && err.code;
    if (code === 'unknown_command') return 'Update the Grocery Tracker integration to version 0.2.0 or later, then restart Home Assistant.';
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
    .wrap { display: grid; gap: 14px; padding: 12px 14px 14px; --gap: 10px; }
    .head { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; }
    .titles { min-width: 0; }
    .title { font-size: var(--ha-card-header-font-size, 20px); font-weight: 500; line-height: 1.25; color: var(--primary-text-color); }
    .sub { margin-top: 2px; font-size: 13px; line-height: 1.35; color: var(--secondary-text-color); }
    .app { flex: none; display: inline-flex; align-items: center; min-height: 36px; padding: 4px 14px; border-radius: 999px; border: 1px solid var(--divider-color, #ddd);
           background: transparent; color: var(--primary-color); font: inherit; font-size: 13px; font-weight: 500; cursor: pointer; }
    .app:hover { background: color-mix(in srgb, var(--primary-color) 10%, transparent); }
    .app:focus-visible, .arrow:focus-visible, .retry:focus-visible, a.tile:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
    .gh { display: flex; align-items: baseline; gap: 8px; margin-bottom: 6px; }
    .gt { font-size: 15px; font-weight: 600; color: var(--primary-text-color); }
    .gm { font-size: 12.5px; color: var(--secondary-text-color); }
    .rail-wrap { position: relative; }
    .rail { display: grid; grid-auto-flow: column; grid-auto-columns: calc((100% - (var(--cols) - 1) * var(--gap)) / var(--cols)); gap: var(--gap);
            overflow-x: auto; overscroll-behavior-x: contain; scrollbar-width: none; scroll-snap-type: x proximity; }
    .rail::-webkit-scrollbar { display: none; }
    .rail > * { min-width: 0; scroll-snap-align: start; }
    .grid { display: grid; grid-template-columns: repeat(var(--cols), minmax(0, 1fr)); gap: var(--gap); }
    .tile { display: flex; flex-direction: column; gap: 2px; min-width: 0; color: inherit; text-decoration: none; border-radius: 10px; }
    a.tile:hover .name { text-decoration: underline; }
    .photo { position: relative; aspect-ratio: 1 / 1; border-radius: 10px; overflow: hidden; background: #fff; border: 1px solid var(--divider-color, #ddd); margin-bottom: 4px; }
    .photo.none { display: grid; place-items: center; background: color-mix(in srgb, var(--secondary-text-color, #888) 10%, transparent); color: var(--secondary-text-color); }
    .photo > img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: contain; }
    .crop { position: absolute; overflow: hidden; background: #fff; }
    .crop > img { position: absolute; max-width: none; max-height: none; }
    .page { position: absolute; left: 6px; bottom: 6px; padding: 1px 7px; border-radius: 999px; font-size: 10.5px; font-weight: 600; background: rgba(0,0,0,.62); color: #fff; }
    .price { display: flex; align-items: baseline; flex-wrap: wrap; gap: 0 6px; color: var(--primary-text-color); }
    .price b { font-size: 16px; font-weight: 700; }
    .price s { font-size: 12.5px; color: var(--secondary-text-color); }
    .name { font-size: 13px; line-height: 1.3; color: var(--primary-text-color); display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; line-clamp: 2; overflow: hidden; overflow-wrap: anywhere; }
    .store { font-size: 12px; color: var(--secondary-text-color); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .chips { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 2px; }
    .chip { padding: 1px 8px; border-radius: 999px; font-size: 11px; font-weight: 600; white-space: nowrap;
            background: color-mix(in srgb, var(--warning-color, #ff9800) 22%, transparent); color: var(--primary-text-color); }
    .chip.target { background: color-mix(in srgb, var(--success-color, #43a047) 24%, transparent); }
    .chip.drop { background: color-mix(in srgb, var(--primary-color, #03a9f4) 20%, transparent); }
    .note { font-size: 12.5px; color: var(--secondary-text-color); line-height: 1.4; }
    .state { padding: 6px 0 2px; color: var(--secondary-text-color); font-size: 14px; line-height: 1.45; }
    .state.error { color: var(--error-color, #db4437); }
    .retry { margin-top: 8px; min-height: 36px; padding: 4px 16px; border-radius: 999px; border: 1px solid currentColor; background: transparent; color: inherit; font: inherit; cursor: pointer; }
    .skeleton { display: grid; grid-template-columns: repeat(var(--cols), minmax(0, 1fr)); gap: var(--gap); }
    .skeleton i { display: block; aspect-ratio: 1 / 1; border-radius: 10px; background: color-mix(in srgb, var(--secondary-text-color, #888) 14%, transparent); animation: pulse 1.4s ease-in-out infinite; }
    @keyframes pulse { 50% { opacity: .45; } }
    @media (prefers-reduced-motion: reduce) { .skeleton i { animation: none; } .rail { scroll-behavior: auto; } }
    /* the arrows float over the end of a row: what is under them is blurred and faded, not cut off by a block */
    .arrow { position: absolute; z-index: 2; top: 0; bottom: 0; width: 56px; padding: 0; border: 0; background: transparent; color: var(--primary-color); cursor: pointer; display: flex; align-items: center; isolation: isolate; }
    .arrow[hidden] { display: none; }
    .arrow.prev { left: 0; justify-content: flex-start; padding-left: 2px; }
    .arrow.next { right: 0; justify-content: flex-end; padding-right: 2px; }
    .arrow::before { content: ""; position: absolute; inset: 0; z-index: -1; pointer-events: none; -webkit-backdrop-filter: blur(5px); backdrop-filter: blur(5px); }
    .arrow.prev::before { background: linear-gradient(to right, color-mix(in srgb, var(--ha-card-background, var(--card-background-color, #fff)) 55%, transparent), transparent);
                          -webkit-mask-image: linear-gradient(to right, #000 40%, transparent); mask-image: linear-gradient(to right, #000 40%, transparent); }
    .arrow.next::before { background: linear-gradient(to left, color-mix(in srgb, var(--ha-card-background, var(--card-background-color, #fff)) 55%, transparent), transparent);
                          -webkit-mask-image: linear-gradient(to left, #000 40%, transparent); mask-image: linear-gradient(to left, #000 40%, transparent); }
    .arrow span { display: grid; place-items: center; width: 36px; height: 36px; border-radius: 50%; font-size: 22px; line-height: 1; font-weight: 700;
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
      this._loadedKey = '';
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
    static getStubConfig() { return { view: 'auto', per: 6, layout: 'scroll', columns: 3 }; }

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

    getCardSize() { return 2 + 3 * Math.max(1, (this._data && this._data.sections ? this._data.sections.length : 2)); }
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

    _signature(c) { return JSON.stringify([c.view, c.per, c.entry_id]); }
    _stale() { return Date.now() - this._loadedAt > this._config.refresh_minutes * 60000; }
    _startTimer() {
      clearInterval(this._timer);
      if (this._config) this._timer = setInterval(() => { if (this._hass && !document.hidden) this._load(); }, this._config.refresh_minutes * 60000);
    }

    async _load() {
      if (!this._hass || !this._config) return;
      const ticket = ++this._ticket;
      const { view, per, entry_id: entry } = this._config;
      this._loading = true;
      if (!this._data) this._render();
      try {
        const data = await this._hass.callWS({ type: 'grocery_tracker/dashboard', view, per, ...(entry ? { entry_id: entry } : {}) });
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

    _resized() {
      const width = this.getBoundingClientRect().width;
      if (!width) return;
      const fits = Math.max(1, Math.floor((width - 28 + 10) / (MIN_TILE + 10)));
      const cols = Math.max(1, Math.min(this._config ? this._config.columns : 3, fits));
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
      if (c.on_special) bits.push(`${c.on_special} on special`);
      if (c.under_target) bits.push(`${c.under_target} under your target`);
      return bits.join(' \u00b7 ');
    }

    _render() {
      if (!this._config) return;
      const c = this._config;
      const kept = new Map([...this._rails].map(([id, sync]) => [id, sync.rail ? sync.rail.scrollLeft : 0]));
      this._crops = [];
      this._rails = new Map();
      const cols = this._cols || c.columns;
      this._card.style.setProperty('--cols', String(cols));
      const body = h('div', { class: 'wrap' });
      const d = this._data;
      if (c.show_header) body.append(this._header(d));
      if (this._error && !d) {
        body.append(h('div', { class: 'state error', role: 'alert' }, h('div', { text: this._error }), h('button', { class: 'retry', type: 'button', text: 'Try again', onclick: () => this._load() })));
      } else if (!d) {
        body.append(h('div', { class: 'skeleton', 'aria-busy': 'true', 'aria-label': 'Loading' }, ...Array.from({ length: cols }, () => h('i'))));
      } else {
        if (this._error) body.append(h('div', { class: 'state error', role: 'alert' }, `Could not refresh: ${this._error} Showing what was loaded earlier.`));
        for (const section of Array.isArray(d.sections) ? d.sections : []) body.append(this._section(section, kept));
        if (d.empty && EMPTY[d.empty]) body.append(h('div', { class: 'state' }, EMPTY[d.empty]));
        if (Array.isArray(d.not_seen) && d.not_seen.length) {
          const more = d.not_seen_more ? ` and ${d.not_seen_more} more` : '';
          body.append(h('div', { class: 'note' }, `Not seen this week: ${d.not_seen.join(', ')}${more}`));
        }
      }
      this._card.replaceChildren(body);
      this._resized();
      requestAnimationFrame(() => { for (const [id, left] of kept) { const sync = this._rails.get(id); if (sync && sync.rail) { sync.rail.scrollLeft = left; sync(); } } });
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

    _section(section, kept) {
      const c = this._config;
      const products = Array.isArray(section.products) ? section.products : [];
      const tiles = products.map((p) => this._tile(p));
      const group = h('section', { class: 'group' });
      if (section.title) group.append(h('div', { class: 'gh' }, h('span', { class: 'gt', text: section.title }), section.meta ? h('span', { class: 'gm', text: section.meta }) : null));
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
        const photo = rail.querySelector('.photo');                          // the arrows cover the pictures, not the prices and names under them
        for (const arrow of [prev, next]) { arrow.style.height = photo ? photo.offsetHeight + 'px' : ''; arrow.style.bottom = photo ? 'auto' : ''; }
      };
      sync.rail = rail;
      rail.addEventListener('scroll', sync, { passive: true });
      for (const [button, sign] of [[prev, -1], [next, 1]]) {
        button.addEventListener('click', () => rail.scrollBy({ left: sign * rail.clientWidth * 0.85, behavior: window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' }));
      }
      this._rails.set(section.id || section.title || String(this._rails.size), sync);
      group.append(h('div', { class: 'rail-wrap' }, rail, prev, next));
      requestAnimationFrame(sync);
      return group;
    }

    _tile(p) {
      const c = this._config;
      const link = typeof p.url === 'string' ? httpsOnly(p.url) : '';
      const label = [p.name, p.price != null ? money(p.price) : '', c.show_store && p.store ? p.store : ''].filter(Boolean).join(', ');
      const tile = h(link ? 'a' : 'div', { class: 'tile', ...(link ? { href: link, target: '_blank', rel: 'noopener noreferrer', 'aria-label': label } : {}) });
      if (c.show_photos) tile.append(this._photo(p));
      tile.append(h('div', { class: 'price' }, p.price != null ? h('b', { text: money(p.price) }) : null, p.was_price != null ? h('s', { text: money(p.was_price) }) : null));
      tile.append(h('div', { class: 'name', text: p.name || '', title: p.name || '' }));
      if (c.show_store && p.store) tile.append(h('div', { class: 'store', text: p.store }));
      const chips = [];
      if (p.under_target) chips.push(h('span', { class: 'chip target', text: p.target != null ? `Under your ${money(p.target)} target` : 'Under your target' }));
      if (p.drop) chips.push(h('span', { class: 'chip drop', text: 'Price dropped' }));
      if (p.special) chips.push(h('span', { class: 'chip', text: 'On special' }));
      if (chips.length) tile.append(h('div', { class: 'chips' }, ...chips));
      return tile;
    }

    _photo(p) {
      const src = typeof p.image === 'string' ? httpsOnly(p.image) : '';
      if (!src) return h('div', { class: 'photo none' }, svg(CART));
      const img = h('img', { alt: '', src, loading: 'lazy', decoding: 'async', referrerpolicy: 'no-referrer', draggable: 'false' });
      const photo = h('div', { class: 'photo' });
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
      img.addEventListener('error', () => { photo.replaceChildren(svg(CART)); photo.classList.add('none'); });
      if (p.ai && p.page) photo.append(h('span', { class: 'page', text: `Page ${p.page}` }));
      return photo;
    }
  }

  // ---- the editor Home Assistant shows when you add or change the card ----
  const EDITOR_FIELDS = [
    { key: 'title', label: 'Title', kind: 'text', hint: 'Empty uses "Your tracked items" or "The cheapest at each store".' },
    { key: 'view', label: 'What to show', kind: 'select', options: [['auto', 'Automatic: my tracked items, or the cheapest at each store when none are on the lists'], ['tracked', 'Only my tracked items'], ['stores', 'The cheapest at each store']] },
    { key: 'per', label: 'Products in each store', kind: 'number', min: 1, max: 12, hint: 'For the cheapest-at-each-store view.' },
    { key: 'layout', label: 'Layout', kind: 'select', options: [['scroll', 'A row to swipe sideways'], ['grid', 'A grid']] },
    { key: 'columns', label: 'Products across', kind: 'number', min: 1, max: 6, hint: 'Fewer fit on a narrow card.' },
    { key: 'show_photos', label: 'Show photos', kind: 'check' },
    { key: 'show_store', label: 'Show the store name', kind: 'check' },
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
    description: 'Your tracked items, or the cheapest products at each store, as photos with prices. Needs the Grocery Tracker integration 0.2.0 or later.',
    preview: true,
    documentationURL: 'https://github.com/Lilydales/HA-Grocery-Tracker',
  });
  // eslint-disable-next-line no-console
  console.info(`%c GROCERY-TRACKER-CARD %c ${VERSION} `, 'color:#fff;background:#185744;font-weight:700', 'color:#185744;background:#e2f2e7');
})();
