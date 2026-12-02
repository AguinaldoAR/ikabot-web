/* N-274: the account cards of the Painel do Jogo — the user's style drawn on each card (the preview and the saved
   look are this same code), and the order changed by dragging a card by its handle.

   The image sits in a band behind the card's header (the table stays on the paper); the page measures whether that
   band is light or dark and sets the header text to match; the indicators sit on a light pill so the game's icons
   read on any image. */
(function () {
  'use strict';

  let UI = null;
  function ui() {
    if (UI) return UI;
    const el = document.getElementById('gc-ui');
    try { UI = el ? JSON.parse(el.textContent) : { themes: {} }; } catch (e) { UI = { themes: {} }; }
    return UI;
  }

  const ANIMATIONS = ['glow', 'shimmer', 'embers', 'sparkles', 'stars', 'waves', 'mist'];
  const lumaCache = {};

  function hexLuma(hex) {
    const m = /^#?([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(hex || '');
    if (!m) return 1;
    const [r, g, b] = [m[1], m[2], m[3]].map((x) => parseInt(x, 16) / 255);
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  }

  /* average lightness of the top band of an image (same origin: our static files and the user's own images) */
  function imageLuma(url) {
    if (lumaCache[url] !== undefined) return Promise.resolve(lumaCache[url]);
    return new Promise((resolve) => {
      const img = new Image();
      img.onload = () => {
        try {
          const c = document.createElement('canvas');
          c.width = 48; c.height = 12;
          const ctx = c.getContext('2d');
          ctx.drawImage(img, 0, 0, img.naturalWidth, img.naturalHeight * 0.45, 0, 0, 48, 12);
          const d = ctx.getImageData(0, 0, 48, 12).data;
          let sum = 0;
          for (let i = 0; i < d.length; i += 4) sum += 0.2126 * d[i] + 0.7152 * d[i + 1] + 0.0722 * d[i + 2];
          lumaCache[url] = sum / (d.length / 4) / 255;
        } catch (e) { lumaCache[url] = 1; }
        resolve(lumaCache[url]);
      };
      img.onerror = () => { lumaCache[url] = 1; resolve(1); };
      img.src = url;
    });
  }

  /* the textures: vector drawings with movement (not a repeated tile), stroked in --gc-tex */
  function wavePath(width, base, amp, period, phase) {
    let d = `M0 ${base}`;
    for (let x = 0; x <= width; x += 20) d += ` L${x} ${(base + amp * Math.sin((2 * Math.PI * x) / period + phase)).toFixed(1)}`;
    return d;
  }

  function texture(kind) {
    const grad = '<defs><linearGradient id="gcg" x1="0" x2="1"><stop offset="0" stop-color="currentColor" stop-opacity="0"/>'
      + '<stop offset=".25" stop-color="currentColor" stop-opacity="1"/><stop offset=".75" stop-color="currentColor" stop-opacity="1"/>'
      + '<stop offset="1" stop-color="currentColor" stop-opacity="0"/></linearGradient>'
      + '<linearGradient id="gcf" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="currentColor" stop-opacity=".32"/>'
      + '<stop offset="1" stop-color="currentColor" stop-opacity="0"/></linearGradient></defs>';
    if (kind === 'lines') {
      let paths = '';
      for (let i = 0; i < 14; i++) {
        const y = 8 + i * 11;
        paths += `<path class="gc-silk" style="animation-duration:${10 + (i % 5) * 3}s;animation-delay:-${i * 1.7}s" `
          + `d="M-120 ${y} C 180 ${y - 38 + i * 2}, 420 ${y + 46}, 700 ${y - 8} S 1080 ${y + 34}, 1320 ${y - 22}" `
          + `stroke="url(#gcg)" stroke-width="${(0.9 + (i % 3) * 0.55).toFixed(2)}" fill="none"/>`;
      }
      return `<svg viewBox="0 0 1200 160" preserveAspectRatio="none">${grad}${paths}</svg>`;
    }
    if (kind === 'waves') {
      const layers = [[118, 10, 400, 0, 34, 1], [96, 14, 600, 1.2, 24, 1.4], [130, 8, 300, 2.4, 16, 1.8]];
      const g = layers.map(([base, amp, period, phase, dur, w]) => {
        const line = wavePath(2400, base, amp, period, phase);
        return `<g class="gc-tide" style="animation-duration:${dur}s"><path d="${line} L2400 160 L0 160 Z" fill="url(#gcf)"/>`
          + `<path d="${line}" stroke="currentColor" stroke-width="${w}" fill="none" stroke-opacity=".9"/></g>`;
      }).join('');
      return `<svg viewBox="0 0 1200 160" preserveAspectRatio="none">${grad}${g}</svg>`;
    }
    if (kind === 'map') {
      let grid = '';
      for (let x = 0; x <= 1200; x += 60) grid += `<path d="M${x} 0V160" />`;
      for (let y = 20; y <= 160; y += 60) grid += `<path d="M0 ${y}H1200" />`;
      const star = [0, 45, 90, 135, 180, 225, 270, 315].map((a) => {
        const long = a % 90 === 0; const r = long ? 52 : 30; const rad = (a - 90) * Math.PI / 180;
        const x = (r * Math.cos(rad)).toFixed(1); const y = (r * Math.sin(rad)).toFixed(1);
        const l = (6 * Math.cos(rad + Math.PI / 2)).toFixed(1); const m = (6 * Math.sin(rad + Math.PI / 2)).toFixed(1);
        return `<path d="M${l} ${m} L${x} ${y} L${-l} ${-m} Z" fill="currentColor" fill-opacity="${long ? '.55' : '.3'}"/>`;
      }).join('');
      return `<svg viewBox="0 0 1200 160" preserveAspectRatio="xMidYMid slice">${grad}`
        + `<g stroke="currentColor" stroke-width=".8" stroke-opacity=".45">${grid}</g>`
        + `<path class="gc-route" d="M40 138 C 220 70, 360 150, 540 92 S 860 30, 1010 74" stroke="currentColor" stroke-width="2.4" fill="none" stroke-dasharray="8 10" stroke-linecap="round"/>`
        + `<g transform="translate(1010 74)"><circle class="gc-pulse" r="7" fill="currentColor"/><circle r="3.2" fill="currentColor"/></g>`
        + `<g transform="translate(1110 80)"><g class="gc-rose"><circle r="60" fill="none" stroke="currentColor" stroke-opacity=".45"/>`
        + `<circle r="44" fill="none" stroke="currentColor" stroke-opacity=".3" stroke-dasharray="2 4"/>${star}</g></g></svg>`;
    }
    if (kind === 'scribbles') {
      const strokes = [
        'M60 120 C 90 60, 150 140, 190 70 S 260 40, 300 90',
        'M380 40 q 30 50 70 10 t 80 20 t 60 -30',
        'M560 130 C 600 80, 640 150, 700 100 S 790 60, 820 120',
        'M880 50 c 40 -20 70 40 110 10 s 60 30 100 -10',
        'M240 150 l 30 -24 l 18 20 l 26 -30',
        'M1000 140 C 1030 100, 1080 150, 1120 110',
      ];
      const paths = strokes.map((d, i) => `<path class="gc-ink" pathLength="1" style="animation-delay:${(i * 1.3).toFixed(1)}s" d="${d}" `
        + `stroke="currentColor" stroke-width="${(1.8 + (i % 3) * 0.8).toFixed(1)}" fill="none" stroke-linecap="round" stroke-linejoin="round"/>`).join('');
      return `<svg viewBox="0 0 1200 160" preserveAspectRatio="none">${paths}</svg>`;
    }
    return '';
  }

  function layer(card, cls) {
    let el = card.querySelector(':scope > .' + cls);
    if (!el) {
      el = document.createElement('div');
      el.className = cls;
      el.setAttribute('aria-hidden', 'true');
      card.prepend(el);
    }
    return el;
  }

  /* the image band: the whole header, then a long soft fade over the tabs and into the resources (BAND_FADE px below the header) */
  const BAND_FADE = 150;
  const watched = new WeakSet();
  const resizer = window.ResizeObserver ? new ResizeObserver((entries) => entries.forEach((e) => {
    const card = e.target.closest('.game-card');
    if (card) band(card);
  })) : null;
  function band(card) {
    const head = card.querySelector('.gc-head');
    if (!head) return;
    card.style.setProperty('--gc-band', `${head.offsetTop + head.offsetHeight + BAND_FADE}px`);
    // the band sits inside the card's border: its corners take the inner radius (the accent border on the left is wider)
    const cs = getComputedStyle(card);
    const r = parseFloat(cs.borderTopLeftRadius) || 0;
    const bl = parseFloat(cs.borderLeftWidth) || 0, br = parseFloat(cs.borderRightWidth) || 0, bt = parseFloat(cs.borderTopWidth) || 0;
    card.style.setProperty('--gc-rl', `${Math.max(0, r - bl)}px ${Math.max(0, r - bt)}px`);
    card.style.setProperty('--gc-rr', `${Math.max(0, r - br)}px ${Math.max(0, r - bt)}px`);
    if (resizer && !watched.has(head)) { watched.add(head); resizer.observe(head); }
  }

  function themeImage(s) {
    const t = (ui().themes || {})[s.theme];
    return t && t.image_url ? t.image_url : '';
  }

  /* draw the style on a card: s = the saved settings, imageUrl = the user's own image (or '' for the theme's) */
  function apply(card, s, imageUrl) {
    if (!card || !s) return;
    card.classList.add('gc-card');
    card.classList.toggle('gc-compact', s.density === 'compact');
    card.style.setProperty('--gc-accent', s.accent || '#c9a227');
    card.classList.toggle('gc-accented', !!s.accent && !card.classList.contains('under-attack') && card.dataset.alert !== '1');

    band(card);

    const bg = layer(card, 'gc-bg');
    const tex = layer(card, 'gc-tex');
    const fx = layer(card, 'gc-fx');
    const kind = ['lines', 'waves', 'map', 'scribbles'].includes(s.texture) ? s.texture : '';
    if (tex.dataset.kind !== kind) { tex.innerHTML = texture(kind); tex.dataset.kind = kind; }
    const opacity = Math.max(0, Math.min(100, Number(s.image_opacity))) / 100;
    const url = s.background === 'image' ? (imageUrl || themeImage(s)) : '';
    let background = '';
    if (s.background === 'gradient') background = `linear-gradient(110deg, ${s.color1}, ${s.color2})`;
    else if (s.background === 'color') background = s.color1;
    else if (url) background = `url("${url}") center / cover no-repeat`;
    bg.style.background = background;
    bg.style.opacity = background ? String(url ? opacity : 1) : '0';
    card.classList.toggle('gc-imaged', !!background);

    const setTone = (luma) => {
      // what the eye sees: the band over the paper, at the opacity chosen
      const seen = background ? luma * (url ? opacity : 1) + (url ? (1 - opacity) * 0.98 : 0) : 1;
      const dark = seen < 0.55;
      // the name sits on the left, where the diagonal fade leaves about NAME_COVER of the image over the paper
      const NAME_COVER = 0.42;
      const darkLeft = seen * NAME_COVER + 0.98 * (1 - NAME_COVER) < 0.55;
      card.classList.toggle('gc-dark', dark);
      card.classList.toggle('gc-dark-left', darkLeft);
      card.style.setProperty('--gc-tex', dark ? 'rgba(255,240,214,.95)' : (s.accent || '#8b5e34'));
    };
    if (url) imageLuma(url).then(setTone);
    else if (s.background === 'gradient') setTone((hexLuma(s.color1) + hexLuma(s.color2)) / 2);
    else if (s.background === 'color') setTone(hexLuma(s.color1));
    else setTone(1);

    const intensity = Math.max(0, Math.min(100, Number(s.intensity))) / 100;
    card.style.setProperty('--gc-int', String(intensity));
    tex.style.opacity = kind ? String(0.08 + 0.27 * intensity) : '0';   // a texture stays in the background
    ANIMATIONS.forEach((a) => card.classList.remove('gc-anim-' + a));
    if (ANIMATIONS.includes(s.animation)) card.classList.add('gc-anim-' + s.animation);
    card.classList.toggle('gc-hover-only', !!s.hover_only);
    fx.style.display = ANIMATIONS.includes(s.animation) && s.animation !== 'glow' ? '' : 'none';

    // what the header shows
    const name = card.querySelector('[data-gc="name"]');
    if (name) name.textContent = name.title = s.display_name || name.dataset.default || '';
    const player = card.querySelector('[data-gc="player"]');
    if (player) player.hidden = !s.display_name;
    const motto = card.querySelector('[data-gc="motto"]');
    if (motto) {
      motto.textContent = motto.title = s.motto || '';
      motto.hidden = !s.motto;
    }
    const tag = card.querySelector('[data-gc="tag"]');
    if (tag) {
      tag.textContent = s.tag || '';
      tag.hidden = !s.tag;
      tag.style.background = s.accent || 'var(--ik-sea)';
    }
    card.querySelectorAll('[data-gc-ind]').forEach((el) => {
      el.toggleAttribute('data-gc-off', !(s.indicators || []).includes(el.dataset.gcInd));
    });
  }

  function cardOf(id) {
    return document.querySelector(`.game-card[data-game-account="${id}"]`);
  }

  function settingsOf(card) {
    try { return JSON.parse(card.dataset.pref || '{}'); } catch (e) { return {}; }
  }

  function csrf() {
    const m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
    return m ? decodeURIComponent(m[1]) : '';
  }

  function toast(type, message) {
    window.dispatchEvent(new CustomEvent('toast', { detail: { type, message } }));
  }

  function saveOrder(list) {
    const body = new URLSearchParams();
    list.querySelectorAll(':scope > .game-card').forEach((c) => body.append('ids[]', c.dataset.gameAccount));
    return fetch(list.dataset.orderUrl, {
      method: 'POST', body,
      headers: { 'X-CSRFToken': csrf(), 'Content-Type': 'application/x-www-form-urlencoded' },
    }).then((r) => {
      if (!r.ok) throw new Error();
      toast('success', 'Ordem salva.');
    }).catch(() => toast('error', 'Não foi possível salvar a ordem.'));
  }

  /* drag a card by its handle; a dashed slot shows where it lands */
  function sortable(list) {
    let dragging = null;
    const slot = document.createElement('div');
    slot.className = 'gc-slot';
    slot.innerHTML = '<span><i class="bi bi-arrow-down-up"></i> Soltar aqui para reordenar</span>';

    list.addEventListener('pointerdown', (e) => {
      const handle = e.target.closest('.gc-handle');
      if (handle) handle.closest('.game-card').setAttribute('draggable', 'true');
    });
    list.addEventListener('dragstart', (e) => {
      const card = e.target.closest('.game-card');
      if (!card || card.getAttribute('draggable') !== 'true') return;
      dragging = card;
      e.dataTransfer.effectAllowed = 'move';
      e.dataTransfer.setData('text/plain', card.dataset.gameAccount);
      requestAnimationFrame(() => card.classList.add('gc-dragging'));
    });
    list.addEventListener('dragover', (e) => {
      if (!dragging) return;
      e.preventDefault();
      const over = e.target.closest('.game-card');
      if (!over || over === dragging) return;
      const box = over.getBoundingClientRect();
      list.insertBefore(slot, e.clientY < box.top + box.height / 2 ? over : over.nextSibling);
    });
    list.addEventListener('drop', (e) => {
      if (!dragging) return;
      e.preventDefault();
      if (slot.parentNode) {
        list.insertBefore(dragging, slot);
        saveOrder(list);
      }
    });
    list.addEventListener('dragend', () => {
      if (dragging) {
        dragging.classList.remove('gc-dragging');
        dragging.removeAttribute('draggable');
      }
      slot.remove();
      dragging = null;
    });
  }

  function move(id, step) {
    const card = cardOf(id);
    const list = card && card.parentElement;
    if (!list) return;
    const cards = Array.from(list.querySelectorAll(':scope > .game-card'));
    const to = cards.indexOf(card) + step;
    if (to < 0 || to >= cards.length) return;
    if (step < 0) list.insertBefore(card, cards[to]);
    else list.insertBefore(card, cards[to].nextSibling);
    card.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
    saveOrder(list);
  }

  function init() {
    UI = null;
    document.querySelectorAll('.game-card[data-pref]').forEach((card) => apply(card, settingsOf(card), card.dataset.prefImage || ''));
    const list = document.getElementById('gc-list');
    if (list && !list.dataset.sortable) {
      list.dataset.sortable = '1';
      sortable(list);
    }
  }

  window.GameCards = { apply, cardOf, settingsOf, csrf, toast, move, init, ui };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
  document.addEventListener('htmx:afterSettle', init);
  window.addEventListener('resize', () => document.querySelectorAll('.game-card.gc-card').forEach(band));
})();

/* N-274: the panel that edits one card (Conta / Estilo), opened by the gear on the card */
function cardCustomizer() {
  const ui = GameCards.ui();
  return {
    ui, open: false, section: 'account', id: '', title: '', player: '', card: null,
    s: {}, original: {}, imageId: '', imageUrl: '', originalImage: { id: '', url: '' },
    saving: false, uploading: false, error: '',
    openFor(id) {
      const card = GameCards.cardOf(id);
      if (!card) return;
      this.card = card; this.id = id; this.error = '';
      this.player = card.dataset.player || '';
      this.title = `${this.player} · ${card.dataset.serverLabel || ''}`;
      this.s = JSON.parse(JSON.stringify(GameCards.settingsOf(card)));
      this.original = JSON.parse(JSON.stringify(this.s));
      this.imageId = card.dataset.prefImageId || ''; this.imageUrl = card.dataset.prefImage || '';
      this.originalImage = { id: this.imageId, url: this.imageUrl };
      this.open = true;
    },
    preview() { GameCards.apply(this.card, this.s, this.imageUrl); },
    toggle(key) {
      const list = this.s.indicators || [];
      this.s.indicators = list.includes(key) ? list.filter((k) => k !== key) : [...list, key];
      this.preview();
    },
    pickTheme(key) {
      const t = this.ui.themes[key];
      this.s.theme = key;
      this.imageId = ''; this.imageUrl = '';
      this.s.background = t.image_url ? 'image' : 'none';
      this.s.animation = t.animation || 'none';
      this.s.texture = t.texture || 'none';
      if (t.accent) this.s.accent = t.accent;
      this.preview();
    },
    pickImage(img) { this.imageId = img.id; this.imageUrl = img.url; this.s.background = 'image'; this.preview(); },
    async upload(event) {
      const file = event.target.files && event.target.files[0];
      event.target.value = '';
      if (!file) return;
      this.uploading = true; this.error = '';
      const body = new FormData(); body.append('image', file);
      try {
        const r = await fetch(this.ui.urls.upload, { method: 'POST', body, headers: { 'X-CSRFToken': GameCards.csrf() } });
        const data = await r.json();
        if (!r.ok || !data.ok) throw new Error(data.error || 'Falha ao enviar a imagem.');
        this.ui.gallery.unshift({ id: data.id, url: data.url });
        this.pickImage({ id: data.id, url: data.url });
      } catch (e) { this.error = e.message; } finally { this.uploading = false; }
    },
    async removeImage(img) {
      if (!confirm('Apagar esta imagem da galeria? Os cartões que a usam voltam para a imagem do tema.')) return;
      const r = await fetch(img.url.split('?')[0] + 'delete/', { method: 'POST', headers: { 'X-CSRFToken': GameCards.csrf() } });
      if (!r.ok) { this.error = 'Não foi possível apagar a imagem.'; return; }
      this.ui.gallery = this.ui.gallery.filter((i) => i.id !== img.id);
      document.querySelectorAll(`.game-card[data-pref-image-id="${img.id}"]`).forEach((c) => {
        c.dataset.prefImageId = ''; c.dataset.prefImage = ''; GameCards.apply(c, GameCards.settingsOf(c), '');
      });
      if (this.imageId === img.id) { this.imageId = ''; this.imageUrl = ''; this.preview(); }
      if (this.originalImage.id === img.id) this.originalImage = { id: '', url: '' };
    },
    async post(body) {
      this.saving = true; this.error = '';
      try {
        const r = await fetch(this.card.dataset.prefsUrl, { method: 'POST', body,
          headers: { 'X-CSRFToken': GameCards.csrf(), 'Content-Type': 'application/x-www-form-urlencoded' } });
        const data = await r.json();
        if (!r.ok || !data.ok) throw new Error(data.error || 'Falha ao salvar.');
        this.card.dataset.pref = JSON.stringify(data.settings);
        this.card.dataset.prefImage = data.image_url || ''; this.card.dataset.prefImageId = data.image_id || '';
        GameCards.apply(this.card, data.settings, data.image_url || '');
        GameCards.toast('success', 'Cartão salvo.');
        return data;
      } catch (e) { this.error = e.message; return null; } finally { this.saving = false; }
    },
    async save() {
      const body = new URLSearchParams({ settings: JSON.stringify(this.s), image: this.imageId || '' });
      if (await this.post(body)) {
        this.original = JSON.parse(JSON.stringify(this.s));
        this.originalImage = { id: this.imageId, url: this.imageUrl };
        this.open = false;
      }
    },
    async reset() {
      const data = await this.post(new URLSearchParams({ reset: '1' }));
      if (data) {
        this.s = data.settings; this.original = JSON.parse(JSON.stringify(data.settings));
        this.imageId = ''; this.imageUrl = ''; this.originalImage = { id: '', url: '' };
      }
    },
    close() {
      if (!this.open) return;
      GameCards.apply(this.card, this.original, this.originalImage.url);   // what was not saved goes back
      this.open = false;
    },
  };
}
