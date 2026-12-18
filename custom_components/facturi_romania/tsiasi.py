"""Termo Service Iași (tsiasi.ro), întreținerea blocului: site Laravel + Inertia, pagina „Sume de plată”."""
from __future__ import annotations

import html
import http.cookiejar
import json
import re
import urllib.parse
import urllib.request
from datetime import date

from .const import LoginRefuzat, factura

BASE = 'https://tsiasi.ro'
PAGINA = BASE + '/contul-meu/sume-de-plata'


def citeste(nume: str, total: dict, liste: list, lista_html: str) -> dict:
    # HTML-ul listei vine escapat în JSON: `Data scadentă&lt;\/dt&gt;&lt;dd&gt;24.12.2026`
    s = re.search(r'Data scadent.{0,60}?(\d\d)\.(\d\d)\.(\d{4})', lista_html, re.S)
    return factura(nume, float(total['due'] or 0), date(int(s[3]), int(s[2]), int(s[1])) if s else None,
                   [[d['month'][:7], round(float(d.get('month_total') or 0), 2)] for d in liste])


def facturi(email: str, parola: str) -> dict:
    o = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    o.addheaders = [('User-Agent', 'Mozilla/5.0 (X11; Linux x86_64) HomeAssistant-Facturi/1.0')]

    def get(req) -> str:
        with o.open(req, timeout=30) as r:
            return r.read().decode('utf-8', 'replace')

    tok = re.search(r'name="_token" value="([^"]+)"', get(BASE + '/'))
    if not tok:
        raise ValueError('tsiasi: formularul de login s-a schimbat')
    body = urllib.parse.urlencode({'_token': tok.group(1), 'email': email, 'password': parola}).encode()
    with o.open(urllib.request.Request(BASE + '/login', body, {'Referer': BASE + '/'}), timeout=30) as r:
        if '/contul-meu' not in r.geturl() and 'logout' not in r.read().decode('utf-8', 'replace'):
            raise LoginRefuzat
    m = re.search(r'data-page="([^"]+)"', get(PAGINA))
    if not m:
        raise ValueError('tsiasi: pagina sumelor s-a schimbat')
    page, out = json.loads(html.unescape(m.group(1))), {}
    for n, apt in enumerate(page['props'].get('apartments') or [], 1):
        def parte(key):
            return json.loads(get(urllib.request.Request(f"{PAGINA}?apartament={apt['origin']}", headers={
                'X-Inertia': 'true', 'X-Inertia-Version': page['version'], 'X-Requested-With': 'XMLHttpRequest',
                'X-Inertia-Partial-Component': page['component'], 'X-Inertia-Partial-Data': key,
                'Accept': 'application/json'})))['props'][key]
        liste = sorted(parte('apartmentDebts').get('data') or [], key=lambda d: d['month'])
        out[str(apt['origin'])] = citeste('Întreținere' + (f' {n}' if n > 1 else ''), parte('apartmentPanel')['totals'], liste,
                                          get(liste[-1]['slip_url']) if liste else '')
    if not out:
        raise ValueError('tsiasi: niciun apartament în cont')
    return out
