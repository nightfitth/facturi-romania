"""DIGI nu are API public: login ca pe digi.ro (parolă + cod SMS), apoi pagina „Facturile mele”.
Se păstrează doar cookie-urile sesiunii, nu parola."""
from __future__ import annotations

import html
import json
import re
from datetime import datetime

import aiohttp
from yarl import URL

from .const import LoginRefuzat, factura

BASE = 'https://www.digi.ro'
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36'


def citeste(page: str) -> dict:
    inv = []
    for chunk in page.split('class="my-account-tbl-row"')[1:]:
        chunk = html.unescape(chunk)
        em = re.search(r'tbl-col date">\s*(\d\d-\d\d-\d{4})', chunk)
        sc = re.search(r'tbl-col description">\s*[^<]*<span>\s*(\d\d-\d\d-\d{4})', chunk)
        am = re.search(r'tbl-col amount">\s*([\d.,]+)\s*lei', chunk)
        if em and am:
            zi = lambda m: datetime.strptime(m.group(1), '%d-%m-%Y').date()
            inv.append((zi(em), zi(sc) if sc else None, float(am.group(1).replace(',', '')), 'tbl-col pay"' in chunk))
    if not inv and 'my-account-tbl' not in page:   # altfel o pagină schimbată ar arăta „0 lei de plată”
        raise ValueError('DIGI: pagina facturilor s-a schimbat')
    inv.sort(key=lambda i: i[0])
    return {'cont': factura('Digi', sum(i[2] for i in inv if i[3]), min((i[1] for i in inv if i[3] and i[1]), default=None),
                            [[i[0].strftime('%Y-%m'), i[2]] for i in inv])}


class Digi:
    def __init__(self, cookies: dict | None = None):
        self.s = aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(), timeout=aiohttp.ClientTimeout(total=30),
                                       headers={'User-Agent': UA, 'Accept-Language': 'ro-RO,ro;q=0.9'})
        if cookies:
            self.s.cookie_jar.update_cookies(cookies, URL(BASE))
        self._confirm = ''

    def cookies(self) -> dict:
        return {c.key: c.value for c in self.s.cookie_jar}

    async def close(self):
        await self.s.close()

    async def _get(self, path: str) -> tuple[str, str]:
        async with self.s.get(BASE + path) as r:
            r.raise_for_status()
            return r.url.path, await r.text()

    async def _xhr(self, path: str, data: dict) -> str:
        h = {'X-Requested-With': 'XMLHttpRequest', 'Origin': BASE, 'Referer': BASE + '/auth/2fa?redirectTo=%2F'}
        async with self.s.post(BASE + path, data=data, headers=h) as r:
            return await r.text()

    @staticmethod
    def _hidden(text: str, name: str) -> str:
        tag = re.search(r'<input[^>]*name="%s"[^>]*>' % re.escape(name), text.replace('\\"', '"').replace('\\/', '/'))
        v = re.search(r'value="([^"]*)"', tag.group(0)) if tag else None
        return html.unescape(v.group(1)) if v else ''

    async def login(self, email: str, parola: str) -> bool:
        """True = DIGI a trimis un cod SMS; False = e deja logat."""
        _, page = await self._get('/auth/login')
        if 'invisible-captcha' in page:
            raise ValueError('captcha')
        data = {'signin-input-app': '0', 'signin-input-email': email, 'signin-input-password': parola, 'signin-input-remember': '1'}
        async with self.s.post(BASE + '/auth/login?redirectTo=%2F', data=data,
                               headers={'Referer': BASE + '/auth/login', 'Origin': BASE}) as r:
            path, page = r.url.path, await r.text()
        if path.startswith('/auth/login'):
            raise LoginRefuzat
        if not path.startswith('/auth/2fa'):
            return False
        phone = self._hidden(page, 'form-my-account-2fa-send-phone')
        ans = await self._xhr('/api-post-2fa-send-code', {'action': 'myAccount2FASend', 'phone': phone}) if phone else ''
        self._confirm = self._hidden(ans, 'form-phone-number-confirm')
        if not self._confirm:
            raise ValueError('cannot_connect')
        return True

    async def cod(self, cod: str) -> None:
        ans = await self._xhr('/api-post-2fa-validate-code',
                              {'action': 'myAccount2FAVerify', 'phone': self._confirm, 'code': cod.strip()})
        try:
            d = json.loads(ans)
        except ValueError:
            d = {}
        if not d.get('success'):
            raise ValueError('invalid_code')
        await self._get(str(d.get('message') or '/').replace(BASE, '') or '/')

    async def client(self) -> str:
        _, page = await self._get('/my-account/account-details')
        m = re.search(r'Cod client:\s*</strong>\s*(\d+)', page)
        if not m:
            raise aiohttp.ClientError('DIGI: pagina contului s-a schimbat')
        return m.group(1)

    async def facturi(self) -> dict:
        path, page = await self._get('/my-account/invoices')
        if path.startswith('/auth'):
            raise LoginRefuzat
        return citeste(page)
