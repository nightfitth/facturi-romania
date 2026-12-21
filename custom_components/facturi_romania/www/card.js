// Cardul „Facturi România”: totalul, scadențele, ultimele 12 facturi și trimiterea indexului. Găsește singur entitățile integrării.
const CAFEA = 'https://revolut.me/bogdanmig';   // la fel ca în const.py
const TEXTE = {
  ro: { titlu: 'Facturi', total: 'Total de plată', gata: 'Totul e plătit', azi: 'scadent azi', maine: 'scadent mâine', zile: (n) => `scadent în ${n} ${n % 100 < 20 && n % 100 > 0 ? 'zile' : 'de zile'}`,
    trecut: 'scadență depășită', platit: 'plătit', nimic: 'nicio factură încă', fara: 'de plată', lipsa: 'indisponibil', gol: 'Adaugă un cont în Setări → Dispozitive și servicii → Facturi România.',
    index: 'Index de pe contor', trimite: 'Trimite', sigur: (n) => `Confirmă ${n}`, trimis: 'Index trimis și confirmat.', greseala: 'Scrie indexul, doar cifre.', deschis: (z) => `Poți trimite indexul până pe ${z}`, luni: 'Ultimele facturi', cafea: 'Îți place? Oferă-mi o cafea' },
  en: { titlu: 'Bills', total: 'Total due', gata: 'All paid', azi: 'due today', maine: 'due tomorrow', zile: (n) => `due in ${n} days`,
    trecut: 'overdue', platit: 'paid', nimic: 'no bills yet', fara: 'due', lipsa: 'unavailable', gol: 'Add an account in Settings → Devices & services → Facturi România.',
    index: 'Meter index', trimite: 'Send', sigur: (n) => `Confirm ${n}`, trimis: 'Index sent and confirmed.', greseala: 'Type the index, digits only.', deschis: (z) => `You can send the index until ${z}`, luni: 'Latest bills', cafea: 'Like it? Buy me a coffee' },
};
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const zi = (s) => { const [a, l, z] = s.slice(0, 10).split('-').map(Number); return new Date(a, l - 1, z); };

class FacturiRomaniaCard extends HTMLElement {
  setConfig(config) { this._config = config; this._scris = {}; this._mesaj = {}; this._semn = ''; }
  getCardSize() { return 4; }
  static getStubConfig() { return {}; }

  set hass(hass) {
    this._hass = hass;
    const semn = JSON.stringify([hass.language, this._locuri()]);
    if (semn === this._semn || this.shadowRoot?.activeElement?.tagName === 'INPUT') return;   // nu șterg ce se scrie acum
    this._semn = semn;
    this._deseneaza();
  }

  _locuri() {
    const h = this._hass, dev = {};
    for (const [id, e] of Object.entries(h.entities)) if (e.platform === 'facturi_romania' && e.translation_key && h.states[id]) (dev[e.device_id] ??= {})[e.translation_key] = id;
    return Object.entries(dev).filter(([, d]) => d.de_plata).map(([id, d]) => {
      const st = (k) => h.states[d[k]], bun = (k) => st(k) && !['unknown', 'unavailable'].includes(st(k).state);
      return { id, nume: h.devices[id]?.name_by_user || h.devices[id]?.name || '', ent: d, suma: bun('de_plata') ? Number(st('de_plata').state) : null,
        scad: bun('scadenta') ? st('scadenta').state : null, luni: st('de_plata').attributes.luni || [], pana: st('autocitire')?.state === 'on' ? String(st('autocitire').attributes.pana_la) : null };
    }).sort((a, b) => (a.scad || '9').localeCompare(b.scad || '9') || a.nume.localeCompare(b.nume));
  }

  _deseneaza() {
    const h = this._hass, t = TEXTE[h.language] || TEXTE[(h.language || '').slice(0, 2)] || TEXTE.en, L = this._locuri();
    const lei = (n) => `${n.toLocaleString(h.language, { minimumFractionDigits: 2, maximumFractionDigits: 2 })} lei`;
    const data = (s) => zi(s).toLocaleDateString(h.language, { day: 'numeric', month: 'short' });
    const total = L.reduce((s, l) => s + (l.suma || 0), 0), stiut = L.some((l) => l.suma !== null);
    const rand = (l) => {
      const n = l.scad && Math.round((zi(l.scad) - new Date().setHours(0, 0, 0, 0)) / 864e5);
      const stare = l.suma === null ? ['', t.lipsa] : l.suma <= 0 ? (l.luni.length ? ['bine', t.platit] : ['', t.nimic]) : !l.scad ? ['', t.fara] : n < 0 ? ['rau', t.trecut] : [n <= 3 ? 'atent' : '', n === 0 ? t.azi : n === 1 ? t.maine : t.zile(n)];
      const max = Math.max(...l.luni.map((x) => x[1]), 1);
      const bare = l.luni.map(([luna, s]) => `<i style="height:${Math.max(8, (s / max) * 100)}%" title="${esc(luna)}: ${esc(lei(s))}"></i>`).join('');
      const m = this._mesaj[l.id];
      return `<div class="loc">
        <button class="rand" data-info="${esc(l.ent.de_plata)}"><span class="nume">${esc(l.nume)}<small class="${stare[0]}">${esc(stare[1])}${l.scad && l.suma > 0 ? ` · ${esc(data(l.scad))}` : ''}</small></span>
        <span class="bare" role="img" aria-label="${esc(t.luni)}">${bare}</span><b>${l.suma === null ? '–' : esc(lei(l.suma))}</b></button>
        ${l.pana && l.ent.index && l.ent.trimite_index ? `<form data-loc="${esc(l.id)}"><label>${esc(t.deschis(data(l.pana)))}<input inputmode="numeric" autocomplete="off" placeholder="${esc(t.index)}" value="${esc(this._scris[l.id] || '')}"></label><button>${esc(t.trimite)}</button></form>` : ''}
        ${m ? `<p role="status" class="${m[0]}">${esc(m[1])}</p>` : ''}</div>`;
    };
    if (!this.shadowRoot) this.attachShadow({ mode: 'open' });
    this.shadowRoot.innerHTML = `<style>
      ha-card{padding:16px;display:block} .sus{display:flex;justify-content:space-between;align-items:baseline;gap:12px;flex-wrap:wrap;margin-bottom:8px}
      h2{font-size:1.1rem;font-weight:500;margin:0} .total{font-size:1.6rem;font-weight:600} .total small{display:block;font-size:.8rem;font-weight:400;color:var(--secondary-text-color);text-align:right}
      .loc{border-top:1px solid var(--divider-color)} button{font:inherit;cursor:pointer} .rand{all:unset;box-sizing:border-box;cursor:pointer;width:100%;min-height:56px;display:flex;align-items:center;gap:12px;padding:8px 0}
      .rand:focus-visible{outline:2px solid var(--primary-color);border-radius:6px} .nume{flex:1;min-width:0;overflow-wrap:anywhere} .nume small{display:block;color:var(--secondary-text-color)}
      b{white-space:nowrap;min-width:6em;text-align:right} .bare{display:flex;align-items:flex-end;gap:2px;height:28px;width:70px;flex:none} .bare i{flex:1;background:var(--primary-color);opacity:.55;border-radius:1px} .bare i:last-child{opacity:1}
      .nume small.bine,.bine{color:var(--success-color,#2e7d32)} .nume small.atent{color:var(--warning-color,#b26a00);font-weight:600} .nume small.rau,.rau{color:var(--error-color,#c62828);font-weight:600}
      form{display:flex;gap:8px;align-items:flex-end;margin:0;padding-bottom:12px} label{flex:1;min-width:0;font-size:.85rem;color:var(--secondary-text-color)}
      input{display:block;box-sizing:border-box;width:100%;min-height:44px;margin-top:4px;padding:0 12px;font-size:1rem;color:var(--primary-text-color);background:var(--secondary-background-color);border:1px solid var(--divider-color);border-radius:8px}
      form button{min-height:44px;padding:0 16px;border:0;border-radius:8px;background:var(--primary-color);color:var(--text-primary-color,#fff)} form button:disabled{opacity:.5} p{margin:0 0 12px;font-size:.9rem}
      .cafea{display:block;width:fit-content;margin:12px auto 0;padding:8px 16px;border-radius:999px;background:var(--secondary-background-color);color:var(--primary-text-color);text-decoration:none;font-size:.9rem} .cafea:hover{background:var(--divider-color)} .cafea:focus-visible{outline:2px solid var(--primary-color)}
    </style><ha-card><div class="sus"><h2>${esc(this._config.title || t.titlu)}</h2>${L.length ? `<div class="total">${stiut ? esc(lei(total)) : '–'}<small>${stiut && total <= 0 ? esc(t.gata) : esc(t.total)}</small></div>` : ''}</div>${L.map(rand).join('') || `<p>${esc(t.gol)}</p>`}${this._config.cafea === false ? '' : `<a class="cafea" href="${CAFEA}" target="_blank" rel="noopener">☕ ${esc(t.cafea)}</a>`}</ha-card>`;   // `cafea: false` în card îl ascunde
    this.shadowRoot.querySelectorAll('[data-info]').forEach((b) => b.addEventListener('click', () => this.dispatchEvent(new CustomEvent('hass-more-info', { bubbles: true, composed: true, detail: { entityId: b.dataset.info } }))));
    this.shadowRoot.querySelectorAll('form').forEach((f) => this._formular(f, L.find((l) => l.id === f.dataset.loc), t));
  }

  _formular(f, l, t) {
    const inp = f.querySelector('input'), but = f.querySelector('button');
    const spune = (fel, text) => { this._mesaj[l.id] = text && [fel, text]; this._deseneaza(); };
    inp.addEventListener('input', () => { this._scris[l.id] = inp.value; but.textContent = t.trimite; delete but.dataset.sigur; });
    f.addEventListener('submit', async (ev) => {
      ev.preventDefault();
      const n = inp.value.trim();
      if (!/^\d{1,7}$/.test(n)) return spune('rau', t.greseala);
      if (but.dataset.sigur !== n) { but.dataset.sigur = n; but.textContent = t.sigur(n); return; }   // a doua apăsare trimite
      but.disabled = true;
      try {
        await this._hass.callService('number', 'set_value', { entity_id: l.ent.index, value: Number(n) });
        await this._hass.callService('button', 'press', { entity_id: l.ent.trimite_index });
        this._scris[l.id] = '';
        spune('bine', t.trimis);
      } catch (err) { spune('rau', err.message || String(err)); }
    });
  }
}
if (!customElements.get('facturi-romania-card')) {
  customElements.define('facturi-romania-card', FacturiRomaniaCard);
  (window.customCards ??= []).push({ type: 'facturi-romania-card', name: 'Facturi România', description: 'Totalul, scadențele, istoricul și trimiterea indexului.', preview: true });
}
