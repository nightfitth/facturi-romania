"""Baza comună: fiecare loc de consum e un dispozitiv."""
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, FURNIZORI


class Entitate(CoordinatorEntity):
    _attr_has_entity_name = True

    def __init__(self, coord, entry, loc, cheie):
        super().__init__(coord)
        self.loc = loc
        self._attr_translation_key = cheie
        self._attr_unique_id = f'{entry.unique_id}_{loc}_{cheie}'
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, f'{entry.unique_id}_{loc}')}, name=coord.data[loc]['nume'],
                                            manufacturer=FURNIZORI[entry.data['furnizor']], entry_type=DeviceEntryType.SERVICE)

    @property
    def available(self):
        return super().available and self.loc in self.coordinator.data


def cu_autocitire(coord) -> list:
    return [loc for loc, d in (coord.data or {}).items() if 'autocitire' in d]
