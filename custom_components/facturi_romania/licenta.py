"""Probă de 45 de zile pentru fiecare cont de furnizor, încă 30 cadou, apoi cheie semnată (Ed25519) pentru acel cont, verificată local.
După plată cheia vine singură de la SERVER, care primește doar codul contului. Cheia altcuiva nu se potrivește, iar una nouă nu se poate face fără cheia privată.
shortcut: cine editează codul sau șterge .storage/facturi_romania.probe ocolește proba; server de licențe doar dacă merită."""
from __future__ import annotations

import base64
import hashlib
from datetime import date, datetime, timedelta

import aiohttp
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.singleton import singleton
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import DOMAIN, SERVER

CHEIE_PUBLICA = '2a4qT75VvUlMzCROGRoIzvpwkJ1_Jdyq2YGY47rAYSs'
ZILE_PROBA = 45
ZILE_CADOU = 30      # vin singure, după probă
ZILE_REDUCERE = 15   # cât ține cel mai mic preț; prețurile sunt doar pe server


def _b(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + '=' * (-len(s) % 4))


def verifica(cheie: str, cod: str) -> date | None:
    """Ultima zi de valabilitate, sau None dacă cheia nu e pentru contul acesta."""
    try:
        zi, semn = cheie.strip().split('.')
        Ed25519PublicKey.from_public_bytes(_b(CHEIE_PUBLICA)).verify(_b(semn), f'{cod}|{zi}'.encode())
        return datetime.strptime(zi, '%Y%m%d').date()
    except (ValueError, InvalidSignature):
        return None


class Licenta:
    def __init__(self, cod: str, de: date, cheie: str):
        self.cod, self.de = cod, de
        self.proba, self.gratis = de + timedelta(days=ZILE_PROBA), de + timedelta(days=ZILE_PROBA + ZILE_CADOU)
        platit = verifica(cheie, cod)
        self.platit = platit if platit and platit > self.gratis else None
        self.pana = self.platit or self.gratis
        self.link = f'{SERVER}/licenta?cod={cod}&de={de:%Y%m%d}'   # de la „de” se socotește prețul

    @property
    def activa(self) -> bool:
        return dt_util.now().date() <= self.pana

    @property
    def etapa(self) -> str:
        if self.platit and self.platit.year >= 2099:
            return 'totdeauna'
        if not self.activa:
            return 'expirata'
        if self.platit:
            return 'platita'
        return 'proba' if dt_util.now().date() <= self.proba else 'cadou'


@singleton(f'{DOMAIN}_probe')
async def _probe(hass):
    store = Store(hass, 1, f'{DOMAIN}.probe')
    return store, await store.async_load() or {}


async def licenta(hass, entry) -> Licenta:
    return await licenta_cont(hass, entry.unique_id, entry.options.get('cheie', ''))


async def licenta_cont(hass, unique_id: str, cheie: str = '') -> Licenta:
    """Proba pornește la prima întrebare și nu o ia de la capăt dacă adaugi contul din nou."""
    store, probe = await _probe(hass)
    cod = hashlib.sha256(f'{DOMAIN}|{unique_id}'.encode()).hexdigest()[:12].upper()
    if cod not in probe:
        probe[cod] = dt_util.now().date().isoformat()
        await store.async_save(probe)
    return Licenta(cod, date.fromisoformat(probe[cod]), cheie)


async def cere_cheie(hass, lic: Licenta) -> str | None:
    """Cheia, dacă s-a plătit și prelungește licența de acum."""
    s = async_get_clientsession(hass)
    try:
        async with s.get(f'{SERVER}/cheie', params={'cod': lic.cod}, timeout=aiohttp.ClientTimeout(total=20)) as r:
            r.raise_for_status()
            cheie = str((await r.json())['cheie'])
    except (aiohttp.ClientError, TimeoutError, ValueError, KeyError, TypeError):
        return None
    pana = verifica(cheie, lic.cod)
    return cheie if pana and pana > lic.pana and pana >= dt_util.now().date() else None
