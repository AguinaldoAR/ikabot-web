/* N-274: the account cards of the Painel do Jogo — the user's style drawn on each card (the preview and the saved
   look are this same code), and the order changed by dragging a card by its handle. */
(function () {
  'use strict';

  const PAPER = '255,253,248';
  const TEXTURES = {
    lines: "url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='12' height='12'%3E%3Cpath d='M0 12L12 0' stroke='%235a4630' stroke-width='0.7'/%3E%3C/svg%3E\")",
    waves: "url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='40' height='14'%3E%3Cpath d='M0 7 Q10 0 20 7 T40 7' fill='none' stroke='%232f6f9f' stroke-width='0.9'/%3E%3C/svg%3E\")",
    map: "url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='64' height='64'%3E%3Cpath d='M0 32H64M32 0V64' stroke='%235a4630' stroke-width='0.5'/%3E%3Cpath d='M6 54C20 38 36 48 58 10' fill='none' stroke='%235a4630' stroke-width='0.9' stroke-dasharray='3 3'/%3E%3Ccircle cx='58' cy='10' r='2' fill='none' stroke='%235a4630' stroke-width='0.8'/%3E%3C/svg%3E\")",
    scratches: "url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='54' height='54'%3E%3Cpath d='M3 10l15-6M22 42l18-9M31 13l11 4M8 31l6 11M40 50l9-4' stroke='%236b3b2a' stroke-width='0.9' stroke-linecap='round'/%3E%3C/svg%3E\")",
  };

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

  /* draw the style on a card: s = the saved settings, imageUrl = the user's image (or '') */
  function apply(card, s, imageUrl) {
    if (!card || !s) return;
    const alert = card.classList.contains('under-attack') || card.dataset.alert === '1';
    card.classList.add('gc-card');
    card.classList.toggle('gc-compact', s.density === 'compact');
    card.style.setProperty('--gc-accent', s.accent || 'transparent');
    card.classList.toggle('gc-accented', !!s.accent && !alert);

    const bg = layer(card, 'gc-bg');
    const tex = layer(card, 'gc-tex');
    const fx = layer(card, 'gc-fx');
    let background = '';
    let opacity = 1;
    if (s.background === 'gradient') background = `linear-gradient(120deg, ${s.color1}, ${s.color2})`;
    else if (s.background === 'color') background = s.color1;
    else if (s.background === 'image' && imageUrl) {
      background = `url("${imageUrl}") center / cover no-repeat`;
      opacity = Math.max(0, Math.min(100, Number(s.image_opacity))) / 100;
    }
    bg.style.background = background;
    bg.style.opacity = background ? String(opacity) : '0';

    const intensity = Math.max(0, Math.min(100, Number(s.intensity))) / 100;
    tex.style.backgroundImage = TEXTURES[s.texture] || 'none';
    tex.style.opacity = TEXTURES[s.texture] ? String(0.08 + 0.32 * intensity) : '0';

    card.classList.remove('gc-anim-glow', 'gc-anim-shimmer');
    if (s.animation === 'glow' || s.animation === 'shimmer') card.classList.add('gc-anim-' + s.animation);
    card.classList.toggle('gc-hover-only', !!s.hover_only);
    card.style.setProperty('--gc-int', String(intensity));
    fx.style.display = s.animation === 'shimmer' ? '' : 'none';

    // what the header shows
    const name = card.querySelector('[data-gc="name"]');
    if (name) name.textContent = s.display_name || name.dataset.default || '';
    const player = card.querySelector('[data-gc="player"]');
    if (player) player.hidden = !s.display_name;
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

  function saveOrder(list) {
    const body = new URLSearchParams();
    list.querySelectorAll(':scope > .game-card').forEach((c) => body.append('ids[]', c.dataset.gameAccount));
    return fetch(list.dataset.orderUrl, {
      method: 'POST', body,
      headers: { 'X-CSRFToken': csrf(), 'Content-Type': 'application/x-www-form-urlencoded' },
    }).then((r) => {
      if (!r.ok) throw new Error();
      window.dispatchEvent(new CustomEvent('toast', { detail: { type: 'success', message: 'Ordem salva.' } }));
    }).catch(() => {
      window.dispatchEvent(new CustomEvent('toast', { detail: { type: 'error', message: 'Não foi possível salvar a ordem.' } }));
    });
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
    const at = cards.indexOf(card);
    const to = at + step;
    if (to < 0 || to >= cards.length) return;
    if (step < 0) list.insertBefore(card, cards[to]);
    else list.insertBefore(card, cards[to].nextSibling);
    card.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
    saveOrder(list);
  }

  function init() {
    document.querySelectorAll('.game-card[data-pref]').forEach((card) => apply(card, settingsOf(card), card.dataset.prefImage || ''));
    const list = document.getElementById('gc-list');
    if (list && !list.dataset.sortable) {
      list.dataset.sortable = '1';
      sortable(list);
    }
  }

  window.GameCards = { apply, cardOf, settingsOf, csrf, move, init };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
  document.addEventListener('htmx:afterSettle', init);
})();

/* N-274: the panel that edits one card (Conta / Estilo), opened by the gear on the card */
function cardCustomizer() {
  const ui = JSON.parse(document.getElementById('gc-ui').textContent || '{}');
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
      Object.assign(this.s, { theme: key, background: t.background, color1: t.color1, color2: t.color2, texture: t.texture });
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
      if (!confirm('Apagar esta imagem da galeria? Os cartões que a usam ficam sem imagem.')) return;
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
        window.dispatchEvent(new CustomEvent('toast', { detail: { type: 'success', message: 'Cartão salvo.' } }));
        return data;
      } catch (e) { this.error = e.message; return null; } finally { this.saving = false; }
    },
    async save() {
      const body = new URLSearchParams({ settings: JSON.stringify(this.s), image: this.imageId || '' });
      if (await this.post(body)) { this.original = JSON.parse(JSON.stringify(this.s)); this.originalImage = { id: this.imageId, url: this.imageUrl }; this.open = false; }
    },
    async reset() {
      const data = await this.post(new URLSearchParams({ reset: '1' }));
      if (data) { this.s = data.settings; this.original = JSON.parse(JSON.stringify(data.settings)); this.imageId = ''; this.imageUrl = ''; this.originalImage = { id: '', url: '' }; }
    },
    close() {
      if (!this.open) return;
      GameCards.apply(this.card, this.original, this.originalImage.url);   // what was not saved goes back
      this.open = false;
    },
  };
}
