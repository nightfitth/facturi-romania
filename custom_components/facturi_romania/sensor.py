"""Pentru fiecare loc de consum: suma de plată, scadența și ultima factură."""
from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorEntityDescription

from .entitate import Entitate

BANI = {'device_class': SensorDeviceClass.MONETARY, 'native_unit_of_measurement': 'RON', 'suggested_display_precision': 2}
SENZORI = [SensorEntityDescription(key='de_plata', translation_key='de_plata', **BANI),
           SensorEntityDescription(key='scadenta', translation_key='scadenta', device_class=SensorDeviceClass.DATE),
           SensorEntityDescription(key='ultima', translation_key='ultima', **BANI)]


async def async_setup_entry(hass, entry, add):
    # shortcut: un loc de consum nou în cont apare după reîncărcarea intrării
    add(Senzor(entry.runtime_data, entry, loc, d) for loc in entry.runtime_data.data or {} for d in SENZORI)


class Senzor(Entitate, SensorEntity):
    def __init__(self, coord, entry, loc, desc):
        super().__init__(coord, entry, loc, desc.key)
        self.entity_description = desc

    @property
    def native_value(self):
        return self.coordinator.data[self.loc][self.entity_description.key]

    @property
    def extra_state_attributes(self):
        return {'luni': self.coordinator.data[self.loc]['luni']} if self.entity_description.key == 'de_plata' else None
