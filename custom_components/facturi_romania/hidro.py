"""Hidroelectrica: API-ul aplicației iHidro (portalul web are captcha, aplicația nu). Doar citire."""
from __future__ import annotations

import base64
import json
import urllib.request
from datetime import date, datetime, timedelta

from .const import LoginRefuzat, factura

BASE = 'https://hidroelectrica-svc.smartcmobile.com'


def _lei(v) -> float:
    s = str(v).strip()
    return float(s.replace('.', '').replace(',', '.') if ',' in s else s)


def _zi(v) -> date | None:
    # shortcut: zi/lună e presupus înaintea lunii/zi (așa vin datele autocitirii); de confirmat pe prima factură reală
    for f in ('%Y%m%d', '%Y-%m-%d', '%d/%m/%Y', '%d.%m.%Y', '%m/%d/%Y'):
        try:
            return datetime.strptime(str(v or '').strip().split('T')[0].split(' ')[0], f).date()
        except ValueError:
            pass
    return None


def citeste(nume: str, curenta: dict, istoric: dict) -> dict:
    if not isinstance(curenta, dict) or not isinstance(istoric, dict):   # altfel o eroare ar arăta „0 lei de plată”
        raise ValueError('Hidroelectrica: răspuns neașteptat la facturi')
    crt = {k.lower(): v for k, v in curenta.items()}
    rest = next((crt[k] for k in ('rembalance', 'billamount') if crt.get(k) not in (None, '')), 0)
    luni = []
    for r in istoric.get('objBillingHistoryEntity') or []:
        r = {k.lower(): v for k, v in r.items()}
        zi = _zi(r.get('invoicedate'))
        if zi and r.get('amount') not in (None, '') and 'produs' not in str(r.get('invoicetype')).lower():   # fără prosumator
            luni.append([zi.strftime('%Y-%m'), _lei(r['amount'])])
    return factura(nume, _lei(rest), _zi(crt.get('duedate')), sorted(luni))


def _post(path: str, body: dict, auth: str | None = None, src: str = '1') -> dict:
    h = {'Content-Type': 'application/json; charset=utf-8', 'Accept': 'application/json',
         'User-Agent': 'iHidro/1 HomeAssistant', 'SourceType': src}
    if auth:
        h['Authorization'] = 'Basic ' + base64.b64encode(auth.encode()).decode()
    with urllib.request.urlopen(urllib.request.Request(BASE + path, json.dumps(body).encode(), h), timeout=30) as r:
        return json.loads(r.read() or b'{}')


def facturi(utilizator: str, parola: str) -> dict:
    d = (_post('/API/UserLogin/GetId', {}, src='0').get('result') or {}).get('Data') or {}
    if not d.get('key'):
        raise ValueError('Hidroelectrica: serviciul nu răspunde corect')
    r = _post('/API/UserLogin/ValidateUserLogin', {
        'deviceType': 'MobileApp', 'OperatingSystem': 'Android', 'LanguageCode': 'RO', 'password': parola, 'UserId': utilizator,
        'UpdatedDate': datetime.now().strftime('%m/%d/%Y %H:%M:%S')}, f"{d['key']}:{d['tokenId']}", '0')
    rows = ((r.get('result') or {}).get('Data') or {}).get('Table') or []
    if not rows or not rows[0].get('SessionToken'):
        raise LoginRefuzat
    auth, azi, out = f"{rows[0]['UserID']}:{rows[0]['SessionToken']}", date.today(), {}
    for row in rows:
        uan = str(row['UtilityAccountNumber'])
        b = {'LanguageCode': 'RO', 'UserID': row['UserID'], 'UtilityAccountNumber': uan, 'AccountNumber': row.get('AccountNumber')}
        out[uan] = citeste(f'Hidroelectrica {uan}',
                           _post('/Service/Billing/GetBill', {**b, 'IsBillPDF': '0'}, auth).get('result'),
                           _post('/Service/Billing/GetBillingHistoryList', {
                               **b, 'FromDate': (azi - timedelta(days=400)).strftime('%m/%d/%Y'),
                               'ToDate': azi.strftime('%m/%d/%Y')}, auth).get('result'))
    return out
