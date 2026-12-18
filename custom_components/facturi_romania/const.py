"""Ce au în comun furnizorii. Fiecare întoarce {id_loc: factura(...)}."""
from datetime import date

DOMAIN = 'facturi_romania'
SERVER = 'https://facturi-romania.facturi-ro.workers.dev'   # plata licenței și cheia; primește doar codul contului și ziua în care a început proba
FURNIZORI = {'digi': 'Digi', 'hidro': 'Hidroelectrica', 'tsiasi': 'Termo Service Iași', 'salubris': 'Salubris Iași'}


class LoginRefuzat(Exception):
    """Furnizorul nu acceptă contul sau sesiunea a expirat."""


class IndexRefuzat(Exception):
    """Indexul nu a plecat sau nu e confirmat; primul argument e cheia mesajului din translations."""

    def __init__(self, cheie: str, **detalii):
        super().__init__(cheie)
        self.detalii = {k: str(v) for k, v in detalii.items()}


def factura(nume: str, de_plata: float, scadenta: date | None, luni: list) -> dict:
    """luni = [['YYYY-MM', lei], ...], de la cea mai veche."""
    return {'nume': nume, 'de_plata': round(de_plata, 2), 'scadenta': scadenta if de_plata > 0 else None,
            'ultima': luni[-1][1] if luni else None, 'luni': luni[-12:]}
