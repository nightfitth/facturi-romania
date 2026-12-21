# Facturi România pentru Home Assistant

[![☕ Oferă-mi o cafea](https://img.shields.io/badge/%E2%98%95_Ofer%C4%83--mi_o_cafea-gratuit%2C_de_bun%C4%83voie-0666EB?style=for-the-badge)](https://revolut.me/bogdanmig)

**Integrare Home Assistant (HACS) pentru facturile la utilități din România: Digi, Hidroelectrica (iHidro), Termo Service Iași și Salubris Iași.**
Vezi cât ai de plată și până când, primești notificări de scadență și trimiți indexul la Hidroelectrica (autocitire), citit din
conturile tale de la furnizori. Se configurează din interfață, fără YAML.

*English: a Home Assistant custom integration (HACS) for Romanian utility bills: Digi (internet, TV, mobile), Hidroelectrica
(electricity), Termo Service Iași (building maintenance) and Salubris Iași (waste collection). Amount due, due date, last 12 bills, meter reading submission for
Hidroelectrica, dashboard card, calendar and notification blueprint. Free, with an optional tip: [buy me a coffee](https://revolut.me/bogdanmig).*

![Cardul Facturi România, cu date inventate](docs/card.png)

| Furnizor | Cont | Stare |
|---|---|---|
| Digi | digi.ro, cu cod SMS | funcționează |
| Termo Service Iași (întreținere) | tsiasi.ro | funcționează |
| Salubris Iași (gunoi) | client.salubris.ro | funcționează |
| Hidroelectrica | iHidro | **beta**: neconfirmat încă pe o factură reală și pe un index trimis |

Pentru fiecare loc de consum ai trei senzori: **De plată** (cu ultimele 12 facturi în atributul `luni`), **Scadență** și
**Ultima factură**. Datele se citesc o dată la 6 ore. Integrarea nu plătește nimic.

**Gratuită**, cu toate funcțiile, fără abonament și fără perioadă de probă.

**Autocitire la Hidroelectrica:** senzorul **Autocitire deschisă** e pornit cât timp poți trimite indexul (atributele `de_la` și
`pana_la` arată perioada). Scrii indexul în **Index de trimis** și apeși **Trimite indexul**. Nu pleacă nimic singur. Un index mai
mic decât ultimul sau cu peste 5000 kWh mai mare este refuzat, iar contoarele cu mai multe indexuri (prosumatori, zi/noapte) nu sunt
acceptate încă.

## Cardul, calendarul și notificările

- **Cardul:** în orice panou, **Adaugă card → Facturi România**. Îți găsește singur toate conturile: totalul, scadențele, ultimele 12
  facturi și, cât e deschisă autocitirea, trimiterea indexului (cu confirmare). Dacă nu apare după instalare, reîncarcă pagina.
  Butonul de cafea de jos se ascunde cu `cafea: false` în setările cardului.
- **Calendarul:** scadențele și perioadele de autocitire apar în calendarul din Home Assistant.
- **Notificările:** [importă automatizarea gata făcută](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fnightfitth%2Ffacturi-romania%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Ffacturi_romania%2Fnotificari.yaml)
  și alegi doar cum vrei să fii anunțat: factură nouă, scadență apropiată, prima zi de autocitire. O factură apărută chiar cât
  Home Assistant era oprit nu se anunță separat, dar scadența ei da.
- **Pentru automatizările tale:** la fiecare factură nouă apare evenimentul `facturi_romania_factura_noua`, cu `nume`, `luna` și `suma`.

## ☕ Oferă-mi o cafea

Integrarea e gratuită și rămâne așa. Dacă îți face viața mai ușoară, [oferă-mi o cafea](https://revolut.me/bogdanmig): orice sumă, de bunăvoie.
Mă ajută să adaug furnizori noi și să o țin la zi când se schimbă site-urile lor.

## Instalare

1. HACS → meniul ⋮ → **Custom repositories** → adaugă adresa acestui repository, categoria **Integration**.
2. Instalează **Facturi România** și repornește Home Assistant.
3. **Setări → Dispozitive și servicii → Adaugă integrare → Facturi România**.

## Datele tale

- **Descarcă diagnosticul** (din meniul integrării) conține sume și date, dar nu nume, conturi sau parole.
- Conturile, parolele și facturile tale nu ajung la autor: integrarea le folosește doar cu site-urile furnizorilor.
- Integrarea nu trimite nimic autorului și nu are server propriu.
- La Digi se păstrează doar sesiunea, nu parola. La ceilalți, parola rămâne în Home Assistant, ca la orice integrare cu cont.

Integrare neoficială, fără legătură cu furnizorii. Dacă un furnizor își schimbă site-ul, citirea se poate opri până la o
actualizare.

## Întrebări frecvente

**Cum văd factura Digi în Home Assistant?** Instalezi integrarea, alegi Digi, te loghezi cu contul de pe digi.ro și scrii codul
primit prin SMS. Apar suma de plată, scadența și ultimele 12 facturi.

**Cum trimit indexul la Hidroelectrica din Home Assistant?** Cât timp e deschisă autocitirea, scrii indexul în card și confirmi.
Funcția e în beta, vezi tabelul de sus.

**Pot avea mai multe conturi sau locuințe?** Da. Adaugi integrarea încă o dată pentru fiecare cont, iar cardul le adună pe toate.

**Merge cu E.ON, ENGIE, PPC sau Electrica?** Nu încă. Sunt acceptați doar furnizorii din tabelul de sus.

**Plătește facturile în locul meu?** Nu. Doar le citește.

**Cât costă?** Nimic. E gratuită, cu toate funcțiile. Dacă vrei, îmi poți [oferi o cafea](https://revolut.me/bogdanmig).

## Teste

`python tests/test_facturi.py`, într-un mediu cu Home Assistant instalat.
