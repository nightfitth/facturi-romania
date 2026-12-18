# Facturi România pentru Home Assistant

Vezi în Home Assistant cât ai de plată și până când, citit din conturile tale de la furnizori.

![Cardul Facturi România, cu date inventate](docs/card.png)

| Furnizor | Cont | Stare |
|---|---|---|
| Digi | digi.ro, cu cod SMS | funcționează |
| Termo Service Iași (întreținere) | tsiasi.ro | funcționează |
| Hidroelectrica | iHidro | **beta**: neconfirmat încă pe o factură reală și pe un index trimis |

Pentru fiecare loc de consum ai trei senzori: **De plată** (cu ultimele 12 facturi în atributul `luni`), **Scadență** și
**Ultima factură**. Datele se citesc o dată la 6 ore. Integrarea nu plătește nimic.

**Autocitire la Hidroelectrica:** senzorul **Autocitire deschisă** e pornit cât timp poți trimite indexul (atributele `de_la` și
`pana_la` arată perioada). Scrii indexul în **Index de trimis** și apeși **Trimite indexul**. Nu pleacă nimic singur. Un index mai
mic decât ultimul sau cu peste 5000 kWh mai mare este refuzat, iar contoarele cu mai multe indexuri (prosumatori, zi/noapte) nu sunt
acceptate încă.

## Cardul, calendarul și notificările

- **Cardul:** în orice panou, **Adaugă card → Facturi România**. Îți găsește singur toate conturile: totalul, scadențele, ultimele 12
  facturi și, cât e deschisă autocitirea, trimiterea indexului (cu confirmare). Dacă nu apare după instalare, reîncarcă pagina.
- **Calendarul:** scadențele și perioadele de autocitire apar în calendarul din Home Assistant.
- **Notificările:** [importă automatizarea gata făcută](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fnightfitth%2Ffacturi-romania%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Ffacturi_romania%2Fnotificari.yaml)
  și alegi doar cum vrei să fii anunțat: factură nouă, scadență apropiată, prima zi de autocitire. O factură apărută chiar cât
  Home Assistant era oprit nu se anunță separat, dar scadența ei da.
- **Pentru automatizările tale:** la fiecare factură nouă apare evenimentul `facturi_romania_factura_noua`, cu `nume`, `luna` și `suma`.

## Preț

**Gratuit 45 de zile** pentru fiecare cont, cu toate funcțiile. Apoi o licență costă cât o cafea: **25 de lei pe an pentru un cont**.
Nu se reînnoiește și nu se plătește singură. Fără licență, senzorii devin indisponibili și primești un anunț în Home
Assistant. Nimic altceva nu este afectat.

**Cum plătești:** din anunț sau oricând din **Setări → Dispozitive și servicii → Facturi România → Configurare → Oferă-mi o
cafea**. Alegi suma cu un slider, de la 25 de lei în sus (ce lași în plus e un mulțumesc, licența
rămâne pentru un an), plătești pe Stripe, iar licența se activează singură. Dacă plătești cât ai încă licență, anul nou se adaugă la
cel vechi; în perioada de probă, anul începe din ziua plății.

Licența merge doar cu acel cont de furnizor și rămâne bună și după reinstalarea Home Assistant.

## Instalare

1. HACS → meniul ⋮ → **Custom repositories** → adaugă adresa acestui repository, categoria **Integration**.
2. Instalează **Facturi România** și repornește Home Assistant.
3. **Setări → Dispozitive și servicii → Adaugă integrare → Facturi România**.

## Datele tale

- **Descarcă diagnosticul** (din meniul integrării) conține sume și date, dar nu nume, conturi, parole sau chei.
- Conturile, parolele și facturile tale nu ajung la autor: integrarea le folosește doar cu site-urile furnizorilor.
- Când plătești sau când licența a expirat, integrarea trimite serverului de licențe doar codul contului (un cod scurt
  calculat din numele contului). La plată, Stripe îmi arată și datele pe care le completezi acolo, cum ar fi emailul.
- La Digi se păstrează doar sesiunea, nu parola. La ceilalți, parola rămâne în Home Assistant, ca la orice integrare cu cont.

Integrare neoficială, fără legătură cu furnizorii. Dacă un furnizor își schimbă site-ul, citirea se poate opri până la o
actualizare.

## Teste

`python tests/test_facturi.py`, într-un mediu cu Home Assistant instalat.
