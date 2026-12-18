"""Alegi furnizorul, apoi contul. Digi cere și un cod SMS. Cheia de licență se pune din „Configurare”."""
from __future__ import annotations

import asyncio
import logging
from datetime import date

import aiohttp
import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, OptionsFlowWithReload
from homeassistant.core import callback
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig, TextSelectorType

from . import CITIRE
from .const import DOMAIN, FURNIZORI, SERVER, LoginRefuzat
from .digi import Digi
from .licenta import ZILE_PROBA, Licenta, cere_cheie, licenta

_LOGGER = logging.getLogger(__name__)
PAUZA = 10   # secunde între două întrebări „s-a plătit?”
PAROLA = {vol.Required('parola'): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))}
CONT = vol.Schema({vol.Required('email'): str, **PAROLA})


class Flux(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self):
        self._digi, self._email = None, ''

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return Optiuni()

    @callback
    def async_remove(self):   # fereastra închisă înainte de codul SMS
        if self._digi:
            self.hass.async_create_task(self._digi.close())

    async def async_step_user(self, user_input=None):
        return self.async_show_menu(step_id='user', menu_options=list(FURNIZORI),
                                    description_placeholders={'zile': str(ZILE_PROBA)})

    async def _gata(self, furnizor, secret):
        data = {'furnizor': furnizor, 'email': self._email, **secret}
        if self.source == 'reauth':
            return self.async_update_reload_and_abort(self._get_reauth_entry(), data=data)
        await self.async_set_unique_id(f'{furnizor}_{self._email.lower()}')
        self._abort_if_unique_id_configured()
        return self.async_create_entry(title=f'{FURNIZORI[furnizor]} ({self._email})', data=data)

    async def _gata_digi(self):
        if self.source != 'reauth':   # te loghezi cu emailul sau cu ID-ul: licența ține de codul de client, același în ambele cazuri
            self._email = await self._digi.client()
        return await self._gata('digi', {'cookies': self._digi.cookies()})

    async def _cont(self, furnizor, user_input, pas=None):
        errors = {}
        if user_input:
            self._email = user_input.get('email', self._email).strip()
            try:
                if furnizor != 'digi':
                    await self.hass.async_add_executor_job(CITIRE[furnizor], self._email, user_input['parola'])
                    return await self._gata(furnizor, {'parola': user_input['parola']})
                if self._digi:
                    await self._digi.close()
                self._digi = Digi()
                if await self._digi.login(self._email, user_input['parola']):
                    return await self.async_step_cod()
                return await self._gata_digi()
            except LoginRefuzat:
                errors['base'] = 'invalid_auth'
            except (OSError, aiohttp.ClientError, ValueError, KeyError, TypeError) as err:
                _LOGGER.warning('%s: %r', FURNIZORI[furnizor], err)
                errors['base'] = 'captcha' if str(err) == 'captcha' else 'cannot_connect'
        return self.async_show_form(step_id=pas or furnizor, data_schema=vol.Schema(PAROLA) if pas else CONT, errors=errors,
                                    description_placeholders={'cont': f'{FURNIZORI[furnizor]} ({self._email})'})

    async def async_step_digi(self, user_input=None):
        return await self._cont('digi', user_input)

    async def async_step_hidro(self, user_input=None):
        return await self._cont('hidro', user_input)

    async def async_step_tsiasi(self, user_input=None):
        return await self._cont('tsiasi', user_input)

    async def async_step_cod(self, user_input=None):
        errors = {}
        if user_input:
            try:
                await self._digi.cod(user_input['cod'])
                return await self._gata_digi()
            except (OSError, aiohttp.ClientError):
                errors['base'] = 'cannot_connect'
            except ValueError:
                errors['base'] = 'invalid_code'
        return self.async_show_form(step_id='cod', data_schema=vol.Schema({vol.Required('cod'): str}), errors=errors)

    async def async_step_reauth(self, entry_data):
        self._email = entry_data['email']
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None):
        return await self._cont(self._get_reauth_entry().data['furnizor'], user_input, 'reauth_confirm')


class Optiuni(OptionsFlowWithReload):
    _plata = None

    async def async_step_init(self, user_input=None):
        lic = await licenta(self.hass, self.config_entry)
        return self.async_show_menu(step_id='init', menu_options=['cafea', 'cheie'],
                                    description_placeholders={'cod': lic.cod, 'pana': lic.pana.strftime('%d.%m.%Y')})

    async def _asteapta(self, lic):
        for _ in range(90):   # un sfert de oră
            if cheie := await cere_cheie(self.hass, lic):
                return cheie
            await asyncio.sleep(PAUZA)

    async def async_step_cafea(self, user_input=None):
        lic = await licenta(self.hass, self.config_entry)
        if not self._plata:
            self._plata = self.hass.async_create_task(self._asteapta(lic))
        if not self._plata.done():
            return self.async_show_progress(step_id='cafea', progress_action='plata', progress_task=self._plata,
                                            description_placeholders={'link': f'{SERVER}/cafea?cod={lic.cod}'})
        return self.async_show_progress_done(next_step_id='gata')

    async def async_step_gata(self, user_input=None):
        if cheie := self._plata.result():
            return self.async_create_entry(data={'cheie': cheie})
        return self.async_abort(reason='fara_plata')

    async def async_step_cheie(self, user_input=None):
        errors = {}
        if user_input:
            lic = await licenta(self.hass, self.config_entry)
            if Licenta(lic.cod, date.min, user_input['cheie']).activa:
                return self.async_create_entry(data={'cheie': user_input['cheie'].strip()})
            errors['base'] = 'cheie'
        return self.async_show_form(step_id='cheie', data_schema=vol.Schema({vol.Required('cheie'): str}), errors=errors)
