"""Ce trimite un client când cere ajutor: fără nume, conturi, parole, sesiuni sau chei."""


async def async_get_config_entry_diagnostics(hass, entry) -> dict:
    c = entry.runtime_data
    return {'furnizor': entry.data['furnizor'], 'licenta_pana': c.lic.pana.isoformat(), 'licenta_activa': c.lic.activa,
            'citire_reusita': c.last_update_success, 'eroare': type(c.last_exception).__name__ if c.last_exception else None,
            'locuri': [{k: v for k, v in d.items() if k != 'nume'} for d in (c.data or {}).values()]}
