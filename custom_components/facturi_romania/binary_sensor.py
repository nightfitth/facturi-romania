"""Pornit cât timp furnizorul primește indexul."""
from homeassistant.components.binary_sensor import BinarySensorEntity

from .entitate import Entitate, cu_autocitire


async def async_setup_entry(hass, entry, add):
    add(Autocitire(entry.runtime_data, entry, loc, 'autocitire') for loc in cu_autocitire(entry.runtime_data))


class Autocitire(Entitate, BinarySensorEntity):
    @property
    def _fereastra(self):
        return self.coordinator.data[self.loc]['autocitire']

    @property
    def available(self):
        return super().available and bool(self._fereastra)

    @property
    def is_on(self):
        return self._fereastra['deschisa']

    @property
    def extra_state_attributes(self):
        return {k: self._fereastra[k] for k in ('de_la', 'pana_la')} if self.available else None
