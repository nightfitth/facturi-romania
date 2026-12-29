"""Facturi România: cât ai de plată și până când, citit din conturile tale de la furnizori."""
from __future__ import annotations

import logging
from datetime import timedelta
from pathlib import Path

import aiohttp

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import Platform
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.loader import async_get_integration

from . import hidro, salubris, tsiasi
from .const import DOMAIN, LoginRefuzat
from .digi import Digi

_LOGGER = logging.getLogger(__name__)
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PLATFORMS = [Platform.BINARY_SENSOR, Platform.BUTTON, Platform.CALENDAR, Platform.NUMBER, Platform.SENSOR]
REINCEARCA = 15 * 60   # secunde: după o eroare a furnizorului
CITESTE = timedelta(hours=6)
CITIRE = {'hidro': hidro.facturi, 'tsiasi': tsiasi.facturi, 'salubris': salubris.facturi}


class Coordonator(DataUpdateCoordinator):
    def __init__(self, hass, entry):
        super().__init__(hass, _LOGGER, config_entry=entry, name=entry.title, update_interval=CITESTE)
        self.index = {}   # {loc: indexul scris, încă netrimis}
        self.digi = Digi(entry.data['cookies']) if entry.data['furnizor'] == 'digi' else None

    async def _async_update_data(self) -> dict:
        d = self.config_entry.data
        self.update_interval = timedelta(seconds=REINCEARCA)   # rămâne așa dacă citirea eșuează
        try:
            if self.digi:
                out = await self.digi.facturi()
            else:
                out = await self.hass.async_add_executor_job(CITIRE[d['furnizor']], d['email'], d['parola'])
        except LoginRefuzat as err:
            raise ConfigEntryAuthFailed(f'{self.name}: reconectează contul') from err
        except aiohttp.ClientResponseError as err:   # repr-ul ei conține cookie-ul sesiunii: doar codul ajunge în jurnal
            raise UpdateFailed(f'{self.name}: HTTP {err.status}') from None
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
    coord = entry.runtime_data = Coordonator(hass, entry)
    if coord.digi:
        entry.async_on_unload(coord.digi.close)   # rulează și dacă pornirea eșuează
    await coord.async_config_entry_first_refresh()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass, entry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

