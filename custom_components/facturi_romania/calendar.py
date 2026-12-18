"""Scadențele și perioadele de autocitire, în calendarul Home Assistant."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.util import dt as dt_util

from .entitate import Entitate


async def async_setup_entry(hass, entry, add):
    add(Calendar(entry.runtime_data, entry, loc, 'calendar') for loc in entry.runtime_data.data or {})


class Calendar(Entitate, CalendarEntity):
    def _evenimente(self) -> list[CalendarEvent]:
        d, ev = self.coordinator.data[self.loc], []
        dev = self.device_entry
        nume = dev and (dev.name_by_user or dev.name) or d['nume']

        def adauga(titlu: str, de_la: date, pana_la: date):   # la zile întregi, sfârșitul e ziua de după
            ev.append(CalendarEvent(start=de_la, end=pana_la + timedelta(days=1), summary=f'{nume}: {titlu}'))
        if d['scadenta']:
            adauga(f"{d['de_plata']:.2f} lei", d['scadenta'], d['scadenta'])
        f = d.get('autocitire')
        if f and f['de_la'] and f['pana_la']:
            adauga('autocitire', f['de_la'], f['pana_la'])
        return sorted(ev, key=lambda e: e.start)

    @property
    def event(self) -> CalendarEvent | None:
        azi = dt_util.now().date()
        return next((e for e in self._evenimente() if e.end > azi), None) if self.available else None

    async def async_get_events(self, hass, start_date: datetime, end_date: datetime) -> list[CalendarEvent]:
        a, b = dt_util.as_local(start_date), dt_util.as_local(end_date)
        return [e for e in self._evenimente() if e.start_datetime_local < b and e.end_datetime_local > a] if self.available else []
