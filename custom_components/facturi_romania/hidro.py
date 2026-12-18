"""Hidroelectrica: API-ul aplicației iHidro (portalul web are captcha, aplicația nu). Singura scriere e `trimite` (indexul)."""
from __future__ import annotations

import base64
import json
import urllib.request
from datetime import date, datetime, timedelta

from .const import IndexRefuzat, LoginRefuzat, factura

BASE = 'https://hidroelectrica-svc.smartcmobile.com'
SALT = 5000   # kWh peste ultima citire; mai mult e aproape sigur o cifră în plus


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


def _login(utilizator: str, parola: str) -> tuple[list, str]:
    d = (_post('/API/UserLogin/GetId', {}, src='0').get('result') or {}).get('Data') or {}
    if not d.get('key'):
        raise ValueError('Hidroelectrica: serviciul nu răspunde corect')
    r = _post('/API/UserLogin/ValidateUserLogin', {
        'deviceType': 'MobileApp', 'OperatingSystem': 'Android', 'LanguageCode': 'RO', 'password': parola, 'UserId': utilizator,
        'UpdatedDate': datetime.now().strftime('%m/%d/%Y %H:%M:%S')}, f"{d['key']}:{d['tokenId']}", '0')
    rows = ((r.get('result') or {}).get('Data') or {}).get('Table') or []
    if not rows or not rows[0].get('SessionToken'):
        raise LoginRefuzat
    return rows, f"{rows[0]['UserID']}:{rows[0]['SessionToken']}"


def _corp(row: dict) -> dict:
    return {'LanguageCode': 'RO', 'UserID': row['UserID'], 'UtilityAccountNumber': str(row['UtilityAccountNumber']),
            'AccountNumber': row.get('AccountNumber')}


def _citire(path: str, body: dict, auth: str):
    return (_post('/Service/SelfMeterReading/' + path, body, auth).get('result') or {}).get('Data')


def _fereastra(corp: dict, auth: str) -> dict:
    d = _citire('GetWindowDates', {'MeterType': 'E', **corp}, auth)
    deschisa, azi = str(d['Is_Window_Open']).lower() in ('1', 'true'), date.today()
    zile = [azi.replace(day=int(d[k])) if deschisa else _zi(d['NextMonth' + k]) for k in ('OpeningDate', 'ClosingDate')]
    return {'deschisa': deschisa, 'de_la': zile[0], 'pana_la': zile[1]}


def facturi(utilizator: str, parola: str) -> dict:
    rows, auth = _login(utilizator, parola)
    azi, out = date.today(), {}
    for row in rows:
        b = _corp(row)
        uan = b['UtilityAccountNumber']
        out[uan] = citeste(f'Hidroelectrica {uan}',
                           _post('/Service/Billing/GetBill', {**b, 'IsBillPDF': '0'}, auth).get('result'),
                           _post('/Service/Billing/GetBillingHistoryList', {
                               **b, 'FromDate': (azi - timedelta(days=400)).strftime('%m/%d/%Y'),
                               'ToDate': azi.strftime('%m/%d/%Y')}, auth).get('result'))
        try:
            out[uan]['autocitire'] = _fereastra(b, auth)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):   # facturile rămân bune și fără ea
            out[uan]['autocitire'] = None
    return out


def trimite(utilizator: str, parola: str, uan: str, index: int) -> None:
    """Trimite indexul sau ridică IndexRefuzat. Fereastra și ultima citire se verifică pe loc, nu din ce s-a citit acum 6 ore."""
    try:
        rows, auth = _login(utilizator, parola)
        b = _corp(next(r for r in rows if str(r['UtilityAccountNumber']) == uan))
        f = _fereastra(b, auth)
        if not f['deschisa']:
            raise IndexRefuzat('fereastra_inchisa', **{k: f[k].strftime('%d.%m') if f[k] else '?' for k in ('de_la', 'pana_la')})
        pod = _citire('GetPods', {'MeterType': 'E', **b}, auth)[0]
        loc = {'podValue': pod['pod'], 'InstallationNumber': pod['installation']}
        citiri = _citire('GetPreviousMeterRead', {**b, **loc, 'BasicValue': '', 'CustomerNumber': b['AccountNumber'], 'Distributor': ''}, auth) or []
        if not citiri:
            raise IndexRefuzat('fara_citire')
        if len(citiri) > 1:   # prosumatori sau zi/noapte: un singur număr nu ajunge
            raise IndexRefuzat('mai_multe_registre')
        vechi = _lei(next(v for k, v in citiri[0].items() if k.lower() == 'prevmrresult'))
        if not 0 <= index - vechi <= SALT:
            raise IndexRefuzat('index_gresit', index=index, vechi=f'{vechi:.0f}', salt=SALT)
        corp = {**loc, 'UserId': b['UserID'], 'AccountNumber': b['AccountNumber']}
        _citire('GetMeterValue', {**corp, 'UsageSelfMeterReadEntity': []}, auth)   # așa face și aplicația înainte de trimitere
    except LoginRefuzat as err:
        raise IndexRefuzat('netrimis', eroare='login') from err
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError, StopIteration) as err:
        raise IndexRefuzat('netrimis', eroare=type(err).__name__) from err
    try:
        r = _post('/Service/SelfMeterReading/SubmitSelfMeterRead', {**corp, 'UsageSelfMeterReadEntity': [
            {**citiri[0], 'newmeterread': str(index), 'NewMeterReadDate': f'{date.today():%d-%m-%Y}'}]}, auth).get('result') or {}
        mesaj = str(r.get('message') or r.get('Message') or '')
    except (OSError, ValueError, AttributeError) as err:   # poate a ajuns, poate nu
        mesaj = type(err).__name__
    if mesaj.lower() != 'values submitted':
        raise IndexRefuzat('neconfirmat', mesaj=mesaj[:120] or '-')
