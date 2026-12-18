"""Indexul citit de pe contor. Nu se trimite nimic până la apăsarea butonului „Trimite indexul”."""
from homeassistant.components.number import NumberEntity, NumberMode

from .entitate import Entitate, cu_autocitire


async def async_setup_entry(hass, entry, add):
    add(Index(entry.runtime_data, entry, loc, 'index') for loc in cu_autocitire(entry.runtime_data))


class Index(Entitate, NumberEntity):
    _attr_mode = NumberMode.BOX
    _attr_native_min_value, _attr_native_max_value, _attr_native_step = 0, 9_999_999, 1
    _attr_native_unit_of_measurement = 'kWh'

    @property
    def native_value(self):   # gol după trimitere și după repornire, ca să nu plece un index vechi
        return self.coordinator.index.get(self.loc)

    async def async_set_native_value(self, value):
        self.coordinator.index[self.loc] = int(value)
        self.async_write_ha_state()
