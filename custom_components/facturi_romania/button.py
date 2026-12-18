"""Trimite furnizorului indexul scris în „Index de trimis”."""
from homeassistant.components.button import ButtonEntity
from homeassistant.exceptions import HomeAssistantError

from . import hidro
from .const import DOMAIN, IndexRefuzat
from .entitate import Entitate, cu_autocitire


async def async_setup_entry(hass, entry, add):
    add(Trimite(entry.runtime_data, entry, loc, 'trimite_index') for loc in cu_autocitire(entry.runtime_data))


class Trimite(Entitate, ButtonEntity):
    async def async_press(self):
        c, d = self.coordinator, self.coordinator.config_entry.data
        idx = c.index.pop(self.loc, None)   # scos înainte de trimitere: o a doua apăsare nu mai are ce trimite
        c.async_update_listeners()
        try:
            if idx is None:
                raise IndexRefuzat('index_lipsa')
            await self.hass.async_add_executor_job(hidro.trimite, d['email'], d['parola'], self.loc, idx)
        except IndexRefuzat as err:
            if idx is not None and err.args[0] != 'neconfirmat':   # sigur nu a plecat: rămâne scris
                c.index.setdefault(self.loc, idx)
                c.async_update_listeners()
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key=err.args[0], translation_placeholders=err.detalii) from err
        await c.async_request_refresh()
