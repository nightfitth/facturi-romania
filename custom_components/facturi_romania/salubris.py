"""Salubris Iași (client.salubris.ro), gunoiul menajer: API JSON, câte un loc pentru fiecare contract."""
from __future__ import annotations

import json
import urllib.request
from datetime import datetime

from .const import LoginRefuzat, factura

API = 'https://client.salubris.ro/api'


def citeste(nume: str, docs: list) -> dict:
    docs = sorted(docs, key=lambda d: d['data'])
    rest = [(0 if d['stare_plata'].lower() == 'platita' else max(0, float(d['total']) - float(d['total_platit'])), d) for d in docs]
    vechi = next((d for r, d in rest if r > 0), None)   # cea mai veche factură neplătită dă scadența
    return factura(nume, sum(r for r, _ in rest), datetime.strptime(vechi['scadenta'], '%d.%m.%Y').date() if vechi else None,
                   [[f"{d['luna'][6:10]}-{d['luna'][3:5]}", round(float(d['total']), 2)] for d in docs])   # '01.11.2026 - 30.11.2026'


def _post(cale: str, corp: dict, tok: str | None = None) -> dict:
    h = {'Content-Type': 'application/json', 'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) HomeAssistant-Facturi/1.0', **({'authorization': tok} if tok else {})}
    with urllib.request.urlopen(urllib.request.Request(API + cale, json.dumps(corp).encode(), h), timeout=30) as r:
        return json.load(r)


def facturi(email: str, parola: str) -> dict:
    s = _post('/user/signin', {'username': email, 'password': parola})
    if not s.get('token'):   # vine cu HTTP 200
        if 'gresit' in str(s.get('message')).lower():
            raise LoginRefuzat
        raise ValueError(f"salubris: {s.get('message')}")
    out = {}
    for n, c in enumerate(s['profile']['contracts'], 1):
        docs = _post('/invoice/account', {'query': {'id_contract': c['id_contract']}, 'limit': 24, 'skip': 0}, s['token'])['docs']
        out[str(c['id_contract'])] = citeste('Salubris' + (f' {n}' if n > 1 else ''), docs)
    if not out:
        raise ValueError('salubris: niciun contract în cont')
    return out
