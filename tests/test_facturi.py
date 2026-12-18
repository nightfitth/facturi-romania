"""python tests/test_facturi.py, într-un mediu cu homeassistant instalat. Fără rețea: furnizorii sunt simulați."""
import asyncio, base64, json, pathlib, re, shutil, socket, sys, tempfile
from datetime import date, datetime, timedelta
from unittest.mock import AsyncMock, patch

ROOT = pathlib.Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from aiohttp import web
from homeassistant import bootstrap, config_entries, loader
from homeassistant.components.network.network import async_get_network
from homeassistant.core import CoreState, HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, issue_registry as ir
from homeassistant.auth import auth_manager_from_config
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from custom_components.facturi_romania import digi, hidro, salubris, tsiasi
from custom_components.facturi_romania.const import DOMAIN, IndexRefuzat, LoginRefuzat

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

    f = lambda l, total, platit, st, sc='13.12.2026': {'data': f'2026-{l}-28T00:00:00.000Z', 'luna': f'01.{l}.2026 - 30.{l}.2026', 'scadenta': sc, 'total': total, 'total_platit': platit, 'stare_plata': st}
    vechi = [f('11', 54.62, 0, 'Neplatita'), f('10', 54.62, 20, 'Neplatita', '12.11.2026'), f('09', 55, 55, 'Platita')]   # vin de la cea mai nouă
    s = salubris.citeste('S', vechi)
    assert (s['de_plata'], s['scadenta'], s['ultima'], s['luni'][0]) == (89.24, date(2026, 11, 12), 54.62, ['2026-09', 55.0]), s
    assert (lambda s: (s['de_plata'], s['scadenta']))(salubris.citeste('S', vechi[2:])) == (0, None)
    assert salubris.citeste('S', [])['ultima'] is None
    ras = {'/user/signin': {'status': 200, 'token': 't', 'profile': {'contracts': [{'id_contract': 1}, {'id_contract': 2}]}}, '/invoice/account': {'docs': vechi}}
    with patch.object(salubris, '_post', lambda cale, corp, tok=None: ras[cale]):
        assert [(k, v['nume']) for k, v in salubris.facturi('u', 'p').items()] == [('1', 'Salubris'), ('2', 'Salubris 2')]
        for raspuns, err in (({'status': 400, 'message': 'Utilizator sau parola gresita'}, LoginRefuzat), ({'message': 'mentenanta'}, ValueError), ({'token': 't', 'profile': {'contracts': []}}, ValueError)):
            ras['/user/signin'] = raspuns
            try:
                salubris.facturi('u', 'p')
            except err:
                continue
            raise AssertionError(raspuns)

    # răspuns neașteptat = eroare, niciodată „0 lei de plată”
    for f in (lambda: digi.citeste('<html>mentenanță</html>'), lambda: hidro.citeste('H', None, ist), lambda: hidro.citeste('H', {}, None),
              lambda: tsiasi.citeste('Î', {}, [], ''), lambda: salubris.citeste('S', [{'data': 'x'}])):
        try:
            f()
        except (ValueError, KeyError):
            continue
        raise AssertionError('un răspuns stricat a trecut drept factură')


def autocitire():
    azi = date.today()
    inchisa = {'OpeningDate': '22', 'ClosingDate': '26', 'NextMonthOpeningDate': '22/12/2026', 'NextMonthClosingDate': '26/12/2026', 'Is_Window_Open': '0'}
    deschisa = {**inchisa, 'OpeningDate': '1', 'ClosingDate': '28', 'Is_Window_Open': '1'}
    citire = {'PrevMRResult': '1.200,00', 'SerialNumber': 'S'}
    stare = {'GetWindowDates': deschisa, 'GetPods': [{'installation': 'I', 'pod': 'P'}], 'GetPreviousMeterRead': [citire], 'GetMeterValue': None, 'Submit': {'message': 'Values submitted'}}
    trimise = []

    def post(path, body, auth=None, src='1'):
        nume = path.rsplit('/', 1)[1]
        if nume == 'GetId':
            return {'result': {'Data': {'key': 'k', 'tokenId': 't'}}}
        if nume == 'ValidateUserLogin':
            return {'result': {'Data': {'Table': [{'UserID': 7, 'SessionToken': 's', 'UtilityAccountNumber': u, 'AccountNumber': 9} for u in ('U1', 'U2')] if body['password'] == 'buna' else []}}}
        if nume == 'SubmitSelfMeterRead':
            trimise.append(body)
            if isinstance(stare['Submit'], Exception):
                raise stare['Submit']
            return {'result': stare['Submit']}
        if nume.startswith('GetBill'):
            return {'result': {'billamount': '0,00', 'rembalance': '0,00', 'objBillingHistoryEntity': None}}
        assert body['UtilityAccountNumber'] == 'U2' if nume != 'GetMeterValue' and trimis else True
        if isinstance(stare[nume], Exception):
            raise stare[nume]
        return {'result': {'Data': stare[nume]}}

    def refuz(cheie, index=1250, parola='buna', **schimbat):
        vechi, n = dict(stare), len(trimise)
        stare.update(schimbat)
        try:
            hidro.trimite('u', parola, 'U2', index)
        except IndexRefuzat as err:
            assert err.args[0] == cheie, (cheie, err.args)
            assert len(trimise) == n + (cheie == 'neconfirmat'), cheie
        else:
            raise AssertionError(cheie)
        finally:
            stare.update(vechi)

    with patch.object(hidro, '_post', post):
        trimis = False
        f = hidro.facturi('u', 'buna')
        assert list(f) == ['U1', 'U2'] and f['U2']['autocitire'] == {'deschisa': True, 'de_la': azi.replace(day=1), 'pana_la': azi.replace(day=28)}, f
        stare['GetWindowDates'] = inchisa
        assert hidro.facturi('u', 'buna')['U1']['autocitire'] == {'deschisa': False, 'de_la': date(2026, 12, 22), 'pana_la': date(2026, 12, 26)}
        stare['GetWindowDates'] = OSError('cazut')
        assert hidro.facturi('u', 'buna')['U1'] == {**f['U1'], 'autocitire': None}   # facturile nu cad odată cu autocitirea
        stare['GetWindowDates'], trimis = deschisa, True
        hidro.trimite('u', 'buna', 'U2', 1250)
        (t,) = trimise
        assert t['InstallationNumber'] == 'I' and t['podValue'] == 'P' and t['UserId'] == 7, t
        assert t['UsageSelfMeterReadEntity'] == [{**citire, 'newmeterread': '1250', 'NewMeterReadDate': f'{azi:%d-%m-%Y}'}], t
        hidro.trimite('u', 'buna', 'U2', 1200)   # casă goală: același index e bun
        refuz('fereastra_inchisa', GetWindowDates=inchisa)
        refuz('fereastra_inchisa', GetWindowDates={**inchisa, 'NextMonthOpeningDate': None})
        refuz('fara_citire', GetPreviousMeterRead=[])
        refuz('fara_citire', GetPreviousMeterRead=None)
        refuz('mai_multe_registre', GetPreviousMeterRead=[citire, citire])
        refuz('index_gresit', index=1199)
        refuz('index_gresit', index=12500)
        refuz('netrimis', parola='rea')
        refuz('netrimis', GetPods=[])
        refuz('netrimis', GetPreviousMeterRead=[{'altceva': 1}])
        refuz('netrimis', GetMeterValue=OSError('cazut'))
        refuz('neconfirmat', Submit={'message': 'Error'})
        refuz('neconfirmat', Submit=None)
        refuz('neconfirmat', Submit=OSError('timeout'))


async def in_ha():
    priv = Ed25519PrivateKey.generate()
    cheie = lambda cod, zi: f'{zi:%Y%m%d}.{b64(priv.sign(f"{cod}|{zi:%Y%m%d}".encode()))}'
    tmp = tempfile.mkdtemp()
    for d in ('custom_components', 'blueprints'):
        shutil.copytree(ROOT / d, pathlib.Path(tmp, d))
    hass = HomeAssistant(tmp)
    loader.async_setup(hass)
    hass.config_entries = config_entries.ConfigEntries(hass, {})
    await bootstrap.async_load_base_functionality(hass)
    await async_get_network(hass)   # clientul HTTP al HA are nevoie de el
    hass.auth = await auth_manager_from_config(hass, [{'type': 'homeassistant'}], [])
    with socket.create_server(('127.0.0.1', 0)) as s:   # port liber: 8123 e al HA-ului adevărat
        port = s.getsockname()[1]
    assert await async_setup_component(hass, 'http', {'http': {'server_host': '127.0.0.1', 'server_port': port}})
    F = {'L1': {'nume': 'Loc', 'de_plata': 12.5, 'scadenta': date(2027, 1, 5), 'ultima': 12.5, 'luni': [['2026-12', 12.5]]}}
    FH = {'L1': {**F['L1'], 'autocitire': {'deschisa': True, 'de_la': date(2026, 12, 22), 'pana_la': date(2026, 12, 26)}}}
    flux, citire = hass.config_entries.flow, {'raspuns': FH}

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

    with patch.object(lic_mod, 'SERVER', adresa), patch.object(cf, 'PAUZA', 0.05), patch.dict(mod.CITIRE, {'hidro': fals, 'tsiasi': fals, 'salubris': fals}), patch.object(lic_mod, 'CHEIE_PUBLICA', b64(priv.public_key().public_bytes_raw())):
        async def porneste(furnizor):
            r = await flux.async_init(DOMAIN, context={'source': 'user'})
            assert r['type'] == 'menu', r
            return await flux.async_configure(r['flow_id'], {'next_step_id': furnizor})

        r = await porneste('hidro')
        r = await flux.async_configure(r['flow_id'], {'email': 'eu@x.ro', 'parola': 'rea'})
        assert r['errors'] == {'base': 'invalid_auth'}, r
        r = await flux.async_configure(r['flow_id'], {'email': 'eu@x.ro', 'parola': 'buna'})
        assert r['type'] == 'create_entry' and r['description'] in ro['config']['create_entry'], r
        assert r['description_placeholders'] == {'zile': '45', 'reducere': f'{dt_util.now().date() + timedelta(14):%d.%m.%Y}'}, r
        await hass.async_block_till_done()
        e = hass.config_entries.async_entries(DOMAIN)[0]
        ids = sorted(s.entity_id for s in hass.states.async_all('sensor'))
        assert len(ids) == 3, ids
        bani = next(i for i in ids if hass.states.get(i).attributes.get('luni'))
        assert val(bani) == '12.5', hass.states.get(bani)

        # autocitire: nimic nu pleacă fără index și fără apăsare; refuzat = rămâne scris, trimis sau neconfirmat = se golește
        unic = lambda pl: next(s.entity_id for s in hass.states.async_all(pl))
        assert val(unic('binary_sensor')) == 'on' and hass.states.get(unic('binary_sensor')).attributes['pana_la'] == date(2026, 12, 26)
        numar, cereri = unic('number'), []
        apasa = lambda: hass.services.async_call('button', 'press', {'entity_id': unic('button')}, blocking=True)
        scrie = lambda n: hass.services.async_call('number', 'set_value', {'entity_id': numar, 'value': n}, blocking=True)
        raspuns = {'err': None}

        def trimite(*a):
            cereri.append(a)
            if raspuns['err']:
                raise raspuns['err']
        with patch.object(sys.modules[mod.__name__ + '.hidro'], 'trimite', trimite):
            for err, index, ramane, n in ((None, None, 'unknown', 0), (IndexRefuzat('fara_citire'), 1250, '1250', 1), (IndexRefuzat('neconfirmat', mesaj='x'), 1250, 'unknown', 2), (None, 1251, 'unknown', 3)):
                raspuns['err'] = err
                if index:
                    await scrie(index)
                    assert val(numar) == str(index) and len(cereri) == n - 1, 'scrisul nu trimite'
                try:
                    await apasa()
                    assert index and not err
                except HomeAssistantError as ex:
                    assert ex.translation_key == (err.args[0] if err else 'index_lipsa'), ex
                await hass.async_block_till_done()
                assert val(numar) == ramane and len(cereri) == n, (val(numar), cereri)
        assert cereri[-1] == ('eu@x.ro', 'buna', 'L1', 1251), cereri
        r = await porneste('salubris')
        r = await flux.async_configure(r['flow_id'], {'email': 'u', 'parola': 'buna'})
        assert r['type'] == 'create_entry' and r['title'] == 'Salubris Iași (u)', r
        await hass.async_block_till_done()
        await hass.config_entries.async_remove(r['result'].entry_id)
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

        # cardul e servit, calendarul are scadența și autocitirea, diagnosticul nu scapă date personale
        url = next(u for u in hass.data['frontend_extra_module_url'].urls if '/facturi_romania/card.js?v=' in u)
        async with async_get_clientsession(hass).get(f'http://127.0.0.1:{port}{url}') as card:
            assert card.status == 200 and 'facturi-romania-card' in await card.text()
        cal = unic('calendar')
        zile = lambda a, b: hass.services.async_call('calendar', 'get_events', {'entity_id': cal, 'start_date_time': a, 'end_date_time': b}, blocking=True, return_response=True)
        ev = (await zile(datetime(2026, 12, 1), datetime(2027, 2, 1)))[cal]['events']
        assert [(x['start'], x['end'], x['summary']) for x in ev] == [('2026-12-22', '2026-12-27', 'Loc: autocitire'), ('2027-01-05', '2027-01-06', 'Loc: 12.50 lei')], ev
        assert len((await zile(datetime(2027, 1, 1), datetime(2027, 1, 5)))[cal]['events']) == 0
        diag = await (await (await loader.async_get_integration(hass, DOMAIN)).async_get_platform('diagnostics')).async_get_config_entry_diagnostics(hass, e)
        assert diag['locuri'][0]['de_plata'] == 12.5 and not any(x in str(diag) for x in ('eu@x.ro', 'buna', "'Loc'")), diag

        # notificările gata făcute: factură nouă, autocitire, scadență; nimic la o citire fără noutăți
        hass.set_state(CoreState.running)   # automatizările ascultă abia după pornire
        anunturi = []
        hass.bus.async_listen('anunt', lambda x: anunturi.append(x.data['m']))
        dev = dr.async_entries_for_config_entry(dr.async_get(hass), e.entry_id)[0]
        dr.async_get(hass).async_update_device(dev.id, name_by_user='Acasă')
        azi, luni = dt_util.now().date(), F['L1']['luni']

        async def vine(raspuns, *mesaje):
            anunturi.clear()
            citire['raspuns'] = raspuns
            await e.runtime_data.async_refresh()
            await hass.async_block_till_done()
            assert anunturi == list(mesaje), anunturi
        noi = {**FH['L1'], 'scadenta': azi + timedelta(3), 'autocitire': {'deschisa': True, 'de_la': azi, 'pana_la': azi + timedelta(4)}}
        ora = (dt_util.now() + timedelta(seconds=4)).time().replace(microsecond=0)
        assert await async_setup_component(hass, 'automation', {'automation': [{'alias': 'n', 'use_blueprint': {'path': 'facturi_romania/notificari.yaml', 'input': {
            'ora': str(ora), 'zile': 3, 'actiune': [{'event': 'anunt', 'event_data': {'m': '{{ mesaj }}'}}]}}}]})
        await hass.async_block_till_done()
        assert hass.states.async_all('automation')[0].state == 'on'
        await vine({'L1': noi})                                                   # altă scadență, aceeași factură
        await vine(OSError('cazut'))
        noi = {**noi, 'luni': [*luni, ['2027-01', 12.5]]}                         # factura a venit cât era căzut, cu aceeași sumă
        await vine({'L1': noi}, 'Factură nouă Acasă: 12.50 lei.')
        await vine({'L1': noi})
        await vine({'L1': {**noi, 'luni': []}})
        await vine({'L1': noi}, 'Factură nouă Acasă: 12.50 lei.')                 # prima factură a unui contract nou
        anunturi.clear()
        await pana_cand(lambda: anunturi)
        assert len(anunturi) == 1 and sorted(anunturi[0].replace('. A', '.|A').split('|')) == [
            f'Acasă: poți trimite indexul până pe {azi + timedelta(4):%d.%m}.', f'Acasă: scadența e pe {azi + timedelta(3):%d.%m}.'], anunturi
        citire['raspuns'] = FH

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
        citire['raspuns'] = FH
        r = await flux.async_configure(p['flow_id'], {'parola': 'buna'})
        assert r['reason'] == 'reauth_successful', r
        await hass.async_block_till_done()
        assert val(bani) == '12.5' and e.runtime_data.update_interval == timedelta(hours=6)

        # ultima zi merge; până atunci serverul nu e întrebat nimic
        lic, azi = e.runtime_data.lic, dt_util.now().date()
        assert lic.pana == azi + timedelta(75) and lic.etapa == 'proba'
        problema = lambda fel='licenta': ir.async_get(hass).async_get_issue(DOMAIN, f'{fel}_{lic.cod}')
        _, probe = await lic_mod._probe(hass)
        opt = hass.config_entries.options

        async def vechi(zile, etapa, anunt):   # proba începută acum `zile` zile: ce scrie în „Configurare” și în „Reparații”
            probe[lic.cod] = (azi - timedelta(zile)).isoformat()
            assert await hass.config_entries.async_reload(e.entry_id)
            await hass.async_block_till_done()
            r = await opt.async_init(e.entry_id)
            assert r['type'] == 'menu' and r['step_id'] == etapa and etapa in ro['options']['step'], r
            opt.async_abort(r['flow_id'])
            assert [f for f in ('cadou', 'licenta') if problema(f)] == ([anunt] if anunt else [])
        await vechi(45, 'proba', None)
        # luna cadou începe singură, chiar dacă HA nu e repornit; facturile merg mai departe
        e.runtime_data.lic = lic_mod.Licenta(lic.cod, azi - timedelta(46), '')
        await e.runtime_data.async_refresh()
        assert problema('cadou') and problema('cadou').translation_placeholders['pana'] == f'{azi + timedelta(29):%d.%m.%Y}'
        await vechi(46, 'cadou', 'cadou')
        await vechi(75, 'cadou', 'cadou')
        assert val(bani) == '12.5' and server['cereri'] == 0

        # expirat și neplătit, cu server bun, căzut sau cu cheia altui cont: anunț cu link de plată, fără facturi
        probe[lic.cod] = (azi - timedelta(76)).isoformat()
        e.runtime_data.lic.pana = azi - timedelta(1)
        await e.runtime_data.async_refresh()
        await pana_cand(problema)
        await hass.async_block_till_done()
        assert val(bani) == 'unavailable' and e.state.value == 'loaded'
        assert problema().learn_more_url.endswith(f'/licenta?cod={lic.cod}&de={azi - timedelta(76):%Y%m%d}') and not problema('cadou')
        await vechi(76, 'expirata', 'licenta')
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
        server['cheie'] = e.options['cheie']   # plata veche nu trece drept una nouă
        r = await opt.async_init(e.entry_id)
        assert r['step_id'] == 'platita' and not problema(), r
        r = await opt.async_configure(r['flow_id'], {'next_step_id': 'cafea'})
        assert r['type'] == 'progress' and r['description_placeholders']['link'].endswith(f'/licenta?cod={lic.cod}&de={azi - timedelta(76):%Y%m%d}'), r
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

        # pentru totdeauna: nimic de plătit, niciun anunț
        hass.config_entries.async_update_entry(e, options={'cheie': cheie(lic.cod, date(2099, 12, 31))})
        assert await hass.config_entries.async_reload(e.entry_id)
        r = await opt.async_init(e.entry_id)
        assert r['type'] == 'abort' and r['reason'] == 'totdeauna' and val(bani) == '12.5' and not problema() and not problema('cadou'), r

        # șters și adăugat din nou: proba nu o ia de la capăt
        await hass.config_entries.async_remove(e.entry_id)
        server['cheie'] = None
        r = await porneste('hidro')
        r = await flux.async_configure(r['flow_id'], {'email': 'eu@x.ro', 'parola': 'buna'})
        await hass.async_block_till_done()
        assert r['description'] is None and not r['result'].runtime_data.lic.activa and problema()
        await hass.config_entries.async_remove(r['result'].entry_id)
        assert not problema()
    await run.cleanup()
    await hass.async_stop(force=True)
    shutil.rmtree(tmp)


ro, en = (json.loads((ROOT / f'custom_components/{DOMAIN}/translations/{k}.json').read_text('utf-8')) for k in ('ro', 'en'))
chei = lambda d, p='': {p} if not isinstance(d, dict) else set().union(*(chei(v, f'{p}.{k}') for k, v in d.items()))
assert chei(ro) == chei(en)
assert set(ro['exceptions']) == {'index_lipsa', *re.findall(r"IndexRefuzat\('(\w+)'", (ROOT / f'custom_components/{DOMAIN}/hidro.py').read_text('utf-8'))}
parsere()
autocitire()
for k in sys.argv[2:]:   # chei făcute de genereaza.py și de serverul de plată, verificate cu cheia publică reală
    assert sys.modules['custom_components.facturi_romania.licenta'].verifica(k, sys.argv[1]), k
asyncio.run(in_ha())
print('toate testele trec')
