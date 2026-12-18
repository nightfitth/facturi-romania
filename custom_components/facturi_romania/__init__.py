"""Facturi România: cât ai de plată și până când, citit din conturile tale de la furnizori."""
from __future__ import annotations

import logging
from datetime import timedelta
from pathlib import Path

import aiohttp

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import Platform
from homeassistant.core import callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr, issue_registry as ir
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.loader import async_get_integration

from . import hidro, salubris, tsiasi
from .const import DOMAIN, LoginRefuzat
from .digi import Digi
from .licenta import cere_cheie, licenta

_LOGGER = logging.getLogger(__name__)
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PLATFORMS = [Platform.BINARY_SENSOR, Platform.BUTTON, Platform.CALENDAR, Platform.NUMBER, Platform.SENSOR]
ANUNTURI = ('cadou', 'licenta')
REINCEARCA = 15 * 60   # secunde: după o eroare a furnizorului sau, cu licența expirată, până întreb iar dacă s-a plătit
CITESTE = timedelta(hours=6)
CITIRE = {'hidro': hidro.facturi, 'tsiasi': tsiasi.facturi, 'salubris': salubris.facturi}


class Coordonator(DataUpdateCoordinator):
    def __init__(self, hass, entry, lic):
        super().__init__(hass, _LOGGER, config_entry=entry, name=entry.title, update_interval=CITESTE)
        self.lic = lic
        self.index = {}   # {loc: indexul scris, încă netrimis}
        self.digi = Digi(entry.data['cookies']) if entry.data['furnizor'] == 'digi' else None

    def anunta(self):
        """Luna cadou sau expirarea, în „Reparații”; în rest, niciun anunț."""
        acum = {'cadou': 'cadou', 'expirata': 'licenta'}.get(self.lic.etapa)
        for fel in ANUNTURI:
            if fel != acum:
                ir.async_delete_issue(self.hass, DOMAIN, f'{fel}_{self.lic.cod}')
            else:
                ir.async_create_issue(self.hass, DOMAIN, f'{fel}_{self.lic.cod}', is_fixable=False, severity=ir.IssueSeverity.WARNING,
                                      learn_more_url=self.lic.link, translation_key=fel, translation_placeholders={'cont': self.name, 'pana': f'{self.lic.pana:%d.%m.%Y}'})

    async def _async_update_data(self) -> dict:
        if not self.lic.activa:
            self.hass.config_entries.async_schedule_reload(self.config_entry.entry_id)   # pornirea cere cheia sau anunță
            raise UpdateFailed('perioada de probă sau licența s-a încheiat')
        self.anunta()   # luna cadou poate începe între două porniri
        d = self.config_entry.data
        self.update_interval = timedelta(seconds=REINCEARCA)   # rămâne așa dacă citirea eșuează
        try:
            if self.digi:
                out = await self.digi.facturi()
            else:
                out = await self.hass.async_add_executor_job(CITIRE[d['furnizor']], d['email'], d['parola'])
        except LoginRefuzat as err:
            raise ConfigEntryAuthFailed(f'{self.name}: reconectează contul') from err
        except (OSError, aiohttp.ClientError, ValueError, KeyError, TypeError) as err:   # rețea sau răspuns schimbat
            raise UpdateFailed(f'{self.name}: {err!r}') from err
        self.update_interval = CITESTE
        if self.digi and self.digi.cookies() != d['cookies']:
            self.hass.config_entries.async_update_entry(self.config_entry, data={**d, 'cookies': self.digi.cookies()})
        self.anunta_facturi(out)
        return out

    def anunta_facturi(self, nou: dict):
        """Eveniment pentru automatizări. `self.data` sunt ultimele date bune, deci o pană a furnizorului nu înghite factura."""
        nume = {i: d.name_by_user or d.name for d in dr.async_entries_for_config_entry(dr.async_get(self.hass), self.config_entry.entry_id) for i in d.identifiers}
        for loc, d in nou.items():
            if loc in (self.data or {}) and d['luni'] and d['luni'][-1][0] > max((x[0] for x in self.data[loc]['luni']), default=''):
                luna, suma = d['luni'][-1]
                self.hass.bus.async_fire(f'{DOMAIN}_factura_noua', {'nume': nume.get((DOMAIN, f'{self.config_entry.unique_id}_{loc}'), d['nume']), 'luna': luna, 'suma': suma})


async def async_setup(hass, config) -> bool:
    card = f'/{DOMAIN}/card.js'
    await hass.http.async_register_static_paths([StaticPathConfig(card, str(Path(__file__).parent / 'www/card.js'), True)])
    add_extra_js_url(hass, f'{card}?v={(await async_get_integration(hass, DOMAIN)).version}')   # versiunea nouă ocolește cache-ul
    return True


async def async_setup_entry(hass, entry) -> bool:
    lic = await licenta(hass, entry)
    if not lic.activa and (cheie := await cere_cheie(hass, lic)):
        hass.config_entries.async_update_entry(entry, options={'cheie': cheie})
        lic = await licenta(hass, entry)
    coord = entry.runtime_data = Coordonator(hass, entry, lic)
    if coord.digi:
        entry.async_on_unload(coord.digi.close)   # rulează și dacă pornirea eșuează
    if coord.lic.activa:
        await coord.async_config_entry_first_refresh()
    else:   # intrarea rămâne încărcată, ca să se poată plăti din „Configurare”
        coord.anunta()

        @callback
        def reia(_):
            hass.config_entries.async_schedule_reload(entry.entry_id)
        entry.async_on_unload(async_call_later(hass, REINCEARCA, reia))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass, entry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass, entry) -> None:
    cod = (await licenta(hass, entry)).cod
    for fel in ANUNTURI:
        ir.async_delete_issue(hass, DOMAIN, f'{fel}_{cod}')
