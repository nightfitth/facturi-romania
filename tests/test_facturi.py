"""python tests/test_facturi.py, într-un mediu cu homeassistant instalat. Fără rețea: furnizorii sunt simulați."""
import asyncio, base64, json, pathlib, shutil, sys, tempfile
from datetime import date, timedelta
from unittest.mock import AsyncMock, patch

ROOT = pathlib.Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from aiohttp import web
from homeassistant import bootstrap, config_entries, loader
from homeassistant.components.network.network import async_get_network
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from custom_components.facturi_romania import digi, hidro, tsiasi
from custom_components.facturi_romania.const import DOMAIN, LoginRefuzat

b64 = lambda b: base64.urlsafe_b64encode(b).decode().rstrip('=')


def parsere():
    rand = lambda em, sc, lei, plata: (f'<div class="my-account-tbl-row"><div class="tbl-col date"> {em}</div><div class="tbl-col description"> '
        f'servicii<span> {sc}</span></div><div class="tbl-col amount"> {lei} lei</div>' + ('<div class="tbl-col pay"></div>' if plata else ''))
    d = digi.citeste('<div class="my-account-tbl">' + rand('01-12-2026', '31-12-2026', '79.97', True) + rand('01-11-2026', '30-11-2026', '1,079.97', False))['cont']
    assert (d['de_plata'], d['scadenta'], d['ultima'], d['luni'][0]) == (79.97, date(2026, 12, 31), 79.97, ['2026-11', 1079.97]), d
    assert digi.citeste('<div class="my-account-tbl"></div>')['cont']['de_plata'] == 0

    ist = {'objBillingHistoryEntity': [{'amount': '1.210,50', 'invoiceDate': '15/01/2027', 'invoiceType': 'Factura'},
                                       {'amount': '99', 'invoiceDate': '15/12/2026', 'invoiceType': 'Factura'},
                                       {'amount': '5', 'invoiceDate': '16/01/2027', 'invoiceType': 'Report energie produsă'}]}
    h = hidro.citeste('H', {'billamount': '1210,50', 'rembalance': '10,25', 'duedate': '14/02/2027'}, ist)
    assert (h['de_plata'], h['scadenta'], h['ultima'], len(h['luni'])) == (10.25, date(2027, 2, 14), 1210.5, 2), h
    platita = hidro.citeste('H', {'billamount': '50', 'rembalance': '0,00', 'duedate': '14/02/2027'}, ist)
    assert platita['de_plata'] == 0 and platita['scadenta'] is None
    assert hidro.citeste('H', {'billamount': None}, {'objBillingHistoryEntity': None})['ultima'] is None   # cont nou, fără facturi

    t = tsiasi.citeste('Î', {'due': '308.13'}, [{'month': '2026-10-01', 'month_total': '308.13'}], r'Data scadentă&lt;\/dt&gt;&lt;dd&gt;24.12.2026')
    assert (t['de_plata'], t['scadenta'], t['luni']) == (308.13, date(2026, 12, 24), [['2026-10', 308.13]]), t

    # răspuns neașteptat = eroare, niciodată „0 lei de plată”
    for f in (lambda: digi.citeste('<html>mentenanță</html>'), lambda: hidro.citeste('H', None, ist), lambda: hidro.citeste('H', {}, None),
              lambda: tsiasi.citeste('Î', {}, [], '')):
        try:
            f()
        except (ValueError, KeyError):
            continue
        raise AssertionError('un răspuns stricat a trecut drept factură')


async def in_ha():
    priv = Ed25519PrivateKey.generate()
    cheie = lambda cod, zi: f'{zi:%Y%m%d}.{b64(priv.sign(f"{cod}|{zi:%Y%m%d}".encode()))}'
    tmp = tempfile.mkdtemp()
    shutil.copytree(ROOT / 'custom_components', pathlib.Path(tmp, 'custom_components'))
    hass = HomeAssistant(tmp)
    loader.async_setup(hass)
    hass.config_entries = config_entries.ConfigEntries(hass, {})
    await bootstrap.async_load_base_functionality(hass)
    await async_get_network(hass)   # clientul HTTP al HA are nevoie de el
    F = {'L1': {'nume': 'Loc', 'de_plata': 12.5, 'scadenta': date(2027, 1, 5), 'ultima': 12.5, 'luni': [['2026-12', 12.5]]}}
    flux, citire = hass.config_entries.flow, {'raspuns': F}

    def fals(email, parola):
        if parola != 'buna':
            raise LoginRefuzat
        if isinstance(citire['raspuns'], Exception):
            raise citire['raspuns']
        return citire['raspuns']

    mod = (await (await loader.async_get_integration(hass, DOMAIN)).async_get_component())
    cf = (await (await loader.async_get_integration(hass, DOMAIN)).async_get_platform('config_flow'))
    val = lambda s: (st := hass.states.get(s)) and st.state
    lic_mod = sys.modules[mod.__name__ + '.licenta']
    # serverul de licențe simulat, peste HTTP real
    server = {'cheie': None, 'stare': 200, 'cereri': 0}

    async def raspunde(req):
        server['cereri'] += 1
        assert list(req.query) == ['cod'], 'serverul primește doar codul contului'
        return web.json_response({'cheie': server['cheie']}, status=server['stare'])
    app = web.Application()
    app.router.add_get('/cheie', raspunde)
    run = web.AppRunner(app)
    await run.setup()
    await (site := web.TCPSite(run, '127.0.0.1', 0)).start()
    adresa = 'http://127.0.0.1:%d' % site._server.sockets[0].getsockname()[1]

    async def pana_cand(f):
        for _ in range(100):
            if f():
                return
            await asyncio.sleep(0.05)
        raise AssertionError('a expirat așteptarea')

    with patch.object(lic_mod, 'SERVER', adresa), patch.object(cf, 'PAUZA', 0.05), patch.dict(mod.CITIRE, {'hidro': fals, 'tsiasi': fals}), patch.object(lic_mod, 'CHEIE_PUBLICA', b64(priv.public_key().public_bytes_raw())):
        async def porneste(furnizor):
            r = await flux.async_init(DOMAIN, context={'source': 'user'})
            assert r['type'] == 'menu', r
            return await flux.async_configure(r['flow_id'], {'next_step_id': furnizor})

        r = await porneste('hidro')
        r = await flux.async_configure(r['flow_id'], {'email': 'eu@x.ro', 'parola': 'rea'})
        assert r['errors'] == {'base': 'invalid_auth'}, r
        r = await flux.async_configure(r['flow_id'], {'email': 'eu@x.ro', 'parola': 'buna'})
        assert r['type'] == 'create_entry', r
        await hass.async_block_till_done()
        e = hass.config_entries.async_entries(DOMAIN)[0]
        ids = sorted(s.entity_id for s in hass.states.async_all('sensor'))
        assert len(ids) == 3, ids
        bani = next(i for i in ids if hass.states.get(i).attributes.get('luni'))
        assert val(bani) == '12.5', hass.states.get(bani)
        r = await porneste('hidro')   # același cont a doua oară
        r = await flux.async_configure(r['flow_id'], {'email': 'EU@x.ro', 'parola': 'buna'})
        assert r['reason'] == 'already_configured', r

        # Digi: parolă, apoi cod SMS
        with patch.object(cf.Digi, 'login', AsyncMock(return_value=True)), patch.object(cf.Digi, 'cod', AsyncMock(side_effect=[ValueError, None, None])), \
                patch.object(cf.Digi, '_get', AsyncMock(return_value=('', '<strong>Cod client: </strong>12345678</p>'))), \
                patch.object(cf.Digi, 'facturi', AsyncMock(return_value={'cont': F['L1']})):
            r = await porneste('digi')
            r = await flux.async_configure(r['flow_id'], {'email': 'd@x.ro', 'parola': 'p'})
            assert r['step_id'] == 'cod', r
            r = await flux.async_configure(r['flow_id'], {'cod': '1'})
            assert r['errors'] == {'base': 'invalid_code'}, r
            r = await flux.async_configure(r['flow_id'], {'cod': '2'})
            assert r['type'] == 'create_entry' and 'parola' not in r['data'], r
            await hass.async_block_till_done()
            assert len(hass.states.async_all('sensor')) == 6
            assert r['result'].unique_id == 'digi_12345678' and r['data']['email'] == '12345678', r
            n = await porneste('digi')   # același cont, cu ID-ul în loc de email: nu primește altă probă
            n = await flux.async_configure(n['flow_id'], {'email': '12345678', 'parola': 'p'})
            n = await flux.async_configure(n['flow_id'], {'cod': '3'})
            assert n['reason'] == 'already_configured', n
            await hass.config_entries.async_remove(r['result'].entry_id)

        # furnizorul cade, apoi refuză parola
        citire['raspuns'] = OSError('cazut')
        await e.runtime_data.async_refresh()
        assert val(bani) == 'unavailable' and not flux.async_progress()
        assert e.runtime_data.update_interval == timedelta(minutes=15)
        citire['raspuns'] = LoginRefuzat()
        await e.runtime_data.async_refresh()
        await hass.async_block_till_done()
        (p,) = flux.async_progress()
        assert p['step_id'] == 'reauth_confirm', p
        citire['raspuns'] = F
        r = await flux.async_configure(p['flow_id'], {'parola': 'buna'})
        assert r['reason'] == 'reauth_successful', r
        await hass.async_block_till_done()
        assert val(bani) == '12.5' and e.runtime_data.update_interval == timedelta(hours=6)

        # ultima zi merge; până atunci serverul nu e întrebat nimic
        lic, azi = e.runtime_data.lic, date.today()
        assert lic.pana == azi + timedelta(45)
        problema = lambda: ir.async_get(hass).async_get_issue(DOMAIN, f'licenta_{lic.cod}')
        lic.pana = azi
        await e.runtime_data.async_refresh()
        await hass.async_block_till_done()
        assert val(bani) == '12.5' and not problema() and server['cereri'] == 0

        # expirat și neplătit, cu server bun, căzut sau cu cheia altui cont: anunț cu link de plată, fără facturi
        _, probe = await lic_mod._probe(hass)
        expira = lambda: probe.__setitem__(lic.cod, (azi - timedelta(46)).isoformat())
        expira()
        lic.pana = azi - timedelta(1)
        await e.runtime_data.async_refresh()
        await pana_cand(problema)
        await hass.async_block_till_done()
        assert val(bani) == 'unavailable' and e.state.value == 'loaded'
        assert problema().learn_more_url.endswith(f'/cafea?cod={lic.cod}')
        for server['stare'], server['cheie'] in ((502, None), (200, cheie('0' * 12, azi + timedelta(365))), (200, cheie(lic.cod, azi - timedelta(1)))):
            n = server['cereri']
            assert await hass.config_entries.async_reload(e.entry_id) and problema() and not e.options and server['cereri'] == n + 1, server

        # plătește din anunț: cheia vine singură la următoarea întrebare
        with patch.object(mod, 'REINCEARCA', 0.2):
            server['cheie'] = None
            assert await hass.config_entries.async_reload(e.entry_id) and problema()
            server['cheie'] = cheie(lic.cod, azi + timedelta(365))
            await pana_cand(lambda: val(bani) == '12.5')
        assert not problema() and e.options == {'cheie': server['cheie']} and e.runtime_data.lic.pana == azi + timedelta(365)

        # plătește din „Configurare”, înainte de termen: fereastra așteaptă și se închide singură
        opt = hass.config_entries.options
        server['cheie'] = e.options['cheie']   # plata veche nu trece drept una nouă
        r = await opt.async_init(e.entry_id)
        r = await opt.async_configure(r['flow_id'], {'next_step_id': 'cafea'})
        assert r['type'] == 'progress' and r['description_placeholders']['link'].endswith(f'/cafea?cod={lic.cod}'), r
        await asyncio.sleep(0.3)
        assert (await opt.async_configure(r['flow_id']))['type'] == 'progress'
        server['cheie'] = cheie(lic.cod, azi + timedelta(730))
        await pana_cand(opt._progress[r['flow_id']]._plata.done)
        while r['type'] in ('progress', 'progress_done'):   # ce face interfața HA când e anunțată că s-a terminat
            r = await asyncio.wait_for(opt.async_configure(r['flow_id']), 5)
        assert r['type'] == 'create_entry', r
        await hass.async_block_till_done()
        assert e.options == {'cheie': server['cheie']} and e.runtime_data.lic.pana == azi + timedelta(730) and val(bani) == '12.5'

        # cheie pusă de mână: cele false sau expirate sunt refuzate
        r = await opt.async_init(e.entry_id)
        r = await opt.async_configure(r['flow_id'], {'next_step_id': 'cheie'})
        for rea in (cheie('0' * 12, azi + timedelta(9)), cheie(lic.cod, azi - timedelta(1)), 'prostii', 'a.b', cheie(lic.cod, azi).replace(f'{azi:%Y}', '2099', 1)):
            r = await opt.async_configure(r['flow_id'], {'cheie': rea})
            assert r['errors'] == {'base': 'cheie'}, (rea, r)
        r = await opt.async_configure(r['flow_id'], {'cheie': cheie(lic.cod, azi + timedelta(800))})
        assert r['type'] == 'create_entry', r
        await hass.async_block_till_done()
        assert val(bani) == '12.5'

        # șters și adăugat din nou: proba nu o ia de la capăt
        await hass.config_entries.async_remove(e.entry_id)
        server['cheie'] = None
        r = await porneste('hidro')
        r = await flux.async_configure(r['flow_id'], {'email': 'eu@x.ro', 'parola': 'buna'})
        await hass.async_block_till_done()
        assert not r['result'].runtime_data.lic.activa and problema()
        await hass.config_entries.async_remove(r['result'].entry_id)
        assert not problema()
    await run.cleanup()
    await hass.async_stop(force=True)
    shutil.rmtree(tmp)


ro, en = (json.loads((ROOT / f'custom_components/{DOMAIN}/translations/{k}.json').read_text('utf-8')) for k in ('ro', 'en'))
chei = lambda d, p='': {p} if not isinstance(d, dict) else set().union(*(chei(v, f'{p}.{k}') for k, v in d.items()))
assert chei(ro) == chei(en)
parsere()
for k in sys.argv[2:]:   # chei făcute de genereaza.py și de serverul de plată, verificate cu cheia publică reală
    assert sys.modules['custom_components.facturi_romania.licenta'].verifica(k, sys.argv[1]), k
asyncio.run(in_ha())
print('toate testele trec')
