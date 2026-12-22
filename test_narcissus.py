"""Narcissus scriptlerinin OpticStudio gerektirmeyen testleri.

    python -m pytest -q test_narcissus.py

  * Radyometri (Planck, dL/dT, orijinal macronun yaklasik formulu)
  * Metin ayristirma, ghost dosyasi bulma, dummy yuzey kontrolu
  * Sahte (mock) bir OpticStudio ile: multi-config kopya hazirlama, eksik ghost
    dosyalari, config basina analiz ve PDF rapor (iki surum icin)
"""

import json
import math
import os
import sys
import types

import matplotlib
matplotlib.use('Agg')
import numpy as np  # noqa: E402
import pytest  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import Narcissus_Birebir as nb  # noqa: E402
import Narcissus_Gelismis as ng  # noqa: E402
import narcissus_ortak as nc  # noqa: E402

SIGMA = 5.670374419e-8


# ----------------------------------------------------------------------------- radyometri
def test_planck_total_matches_stefan_boltzmann():
    T = 300.0
    tot = ng.band_integral(ng.planck, 0.5, 2000.0, T, n=400001)
    assert tot == pytest.approx(SIGMA * T ** 4 / math.pi, rel=2e-3)


def test_dplanck_dT_matches_finite_difference():
    lam = np.linspace(3, 12, 50)
    for T in (80.0, 300.0):
        fd = (ng.planck(lam, T + 1e-3) - ng.planck(lam, T - 1e-3)) / 2e-3
        np.testing.assert_allclose(ng.dplanck_dT(lam, T), fd, rtol=1e-6)


@pytest.mark.parametrize('band', [(3.0, 5.0), (8.0, 12.0)])
def test_zpl_coefficient_close_to_exact(band):
    h, d, a = 300.0, 80.0, 300.0
    zpl = nb.narc_coefficient_zpl(h, d, a, *band)
    dL, G = ng.sub_band_radiometry(np.array(band), h, d, a)
    assert zpl == pytest.approx(dL[0] / G[0], rel=0.02)


def test_zpl_correction_decision_uses_housing_temperature():
    a = nb.band_radiance_zpl(150.0, 8.0, 12.0, T_decision=300.0)   # 12*300 > 2500 -> duzeltme yok
    b = nb.band_radiance_zpl(150.0, 8.0, 12.0, T_decision=150.0)   # 12*150 < 2500 -> duzeltme olurdu
    assert a != b


def test_spectral_reduces_to_original_formula():
    rng = np.random.default_rng(1)
    vig = rng.uniform(0, 1, (4, 7))
    t_gh = rng.uniform(0.001, 0.02, 4)
    orig = nb.nitd_from_data(vig, t_gh / 0.8, 2.5)
    ret = (vig * t_gh[:, None])[:, None, :]
    new = ng.nitd_spectral(ret, np.full((1, 7), 0.8), np.array([2.5]), np.array([1.0]))
    np.testing.assert_allclose(new, orig)


def test_sub_band_edges():
    np.testing.assert_allclose(ng.sub_band_edges(np.array([3.0, 4.0, 5.0])), [3.0, 3.5, 4.5, 5.0])
    with pytest.raises(ValueError):
        ng.sub_band_edges(np.array([4.0]))


# ----------------------------------------------------------------------------- yardimcilar
def test_zpl_sval_and_coating():
    assert nc.zpl_sval('0.25') == 0.25
    assert nc.zpl_sval('abc') == 0.0
    assert nb.coating_warning('')
    assert not nb.coating_warning('AR.01')


def test_parse_vignetting_zpl():
    text = '\n'.join(['h%d' % i for i in range(12)] + ['0.000   1.0000', '5.000   0.9000', '10.000   0.5000', '', ''])
    f, v = nb.parse_vignetting_zpl(text)
    np.testing.assert_allclose(f, [0, 5, 10])
    np.testing.assert_allclose(v, [1, 0.9, 0.5])


def test_dummy_surface_check():
    mats = {0: '', 1: '', 2: 'GERMANIUM', 3: '', 4: 'ZNSE', 5: '', 6: ''}
    assert nb.dummy_surface_check(mats, 6) is None
    mats[4] = ''
    assert nb.dummy_surface_check(mats, 6) is not None


def test_find_ghost_files(tmp_path):
    for n in ['GH002000.zmx', 'GH003000.ZMX', 'GH003000.zos', 'GH012000.zos', 'GH002003.zmx', 'other.zmx']:
        (tmp_path / n).write_text('x')
    g = ng.find_ghost_files(str(tmp_path))
    assert list(g) == [2, 3, 12]
    assert nc.ghost_var_mi(str(tmp_path))


def test_config_listesi_and_sicaklik():
    assert nc.config_listesi(3, None) == [1, 2, 3]
    assert nc.config_listesi(3, 2) == [2]
    with pytest.raises(SystemExit):
        nc.config_listesi(3, [4])
    s = types.SimpleNamespace(SystemData=types.SimpleNamespace(Environment=types.SimpleNamespace(Temperature=20.0)))
    assert nc.sicaklik_coz(300, 0, s, 'x') == 300
    assert nc.sicaklik_coz([290, 310], 1, s, 'x') == 310
    assert nc.sicaklik_coz('MCE', 0, s, 'x') == pytest.approx(293.15)


def test_fpa_maps():
    on = np.linspace(0, -1, 21)
    n = int(21 / math.sqrt(2))
    m = nb.fpa_map_zpl(on)
    assert m.shape == (2 * n - 1, 2 * n - 1) and m[n - 1, n - 1] == on[0]
    x, m2 = ng.fpa_map(np.linspace(0, 10, 21), on, n=101)
    assert m2[50, 50] == pytest.approx(0) and m2[0, 0] == pytest.approx(-1)


# ----------------------------------------------------------------------------- sahte OpticStudio
# Dosyalar JSON olarak yazilir: config, ghost yuzeyi, LDE yuzeyleri ve stop. Config, sistem
# sicakligini ve ghost yansitmasini degistirir; boylece configlerin sonuclari farkli olur.
MATS = ['', '', 'GERMANIUM', '', 'ZNSE', '', '']   # 0..6, goruntu = 6
COATS = ['', '', 'AR.01', 'AR.01', 'AR.01', 'AR.01', '']
INDIS = {'': 1.0, 'SILICON': 3.4, 'GERMANIUM': 4.0, 'ZNSE': 2.4, 'MIRROR': 1.0}


class _Cell:
    Solve = 'Fixed'

    def MakeSolveFixed(self):
        return True

    def CreateSolveType(self, t):
        return t

    def SetSolveData(self, d):
        return True


class _Srf:
    def __init__(self, mat, coat, t=10.0, comment='', tip='Standard', r=100.0):
        self.Material, self.Coating, self.Thickness, self.Comment, self.Radius = mat, coat, t, comment, r
        self.Type = self.TypeName = tip
        self.SemiDiameter = 5.0
        for a in ('RadiusCell', 'ThicknessCell', 'ConicCell', 'MaterialCell', 'SemiDiameterCell'):
            setattr(self, a, _Cell())

    def GetSurfaceCell(self, col):
        return types.SimpleNamespace(DoubleValue=0.0)

    def kopya(self):
        return _Srf(self.Material, self.Coating, self.Thickness, self.Comment, self.Type, self.Radius)

    def veri(self):
        return [self.Material, self.Coating, self.Thickness, self.Comment, self.Type, self.Radius]


class _LDE:
    def __init__(self, sistem):
        self.sis, self.s, self.StopSurface = sistem, [], 1
        self.aperture = False

    @property
    def NumberOfSurfaces(self):
        return len(self.s)

    def GetSurfaceAt(self, i):
        return self.s[i]

    def RemoveSurfacesAt(self, i, n):
        del self.s[i:i + n]
        if self.StopSurface >= i + n:
            self.StopSurface -= n
        return n

    def RemoveSurfaceAt(self, i):
        return self.RemoveSurfacesAt(i, 1)

    def CopySurfaces(self, frm, n, to):
        kop = [x.kopya() for x in self.s[frm:frm + n]]
        self.s = self.s[:to] + kop + self.s[to:]
        return n

    def RunTool_ConvertSemiDiametersToCircularApertures(self):
        self.aperture = True


class _MCE:
    def __init__(self, sistem, n_cfg):
        self.s, self.NumberOfConfigurations, self.NumberOfOperands = sistem, n_cfg, 3 if n_cfg > 1 else 1
        self.CurrentConfiguration = 1

    def SetCurrentConfiguration(self, c):
        self.CurrentConfiguration = c
        self.s.config = c
        return True

    def MakeSingleConfiguration(self):
        self.NumberOfConfigurations = 1

    def RemoveOperandAt(self, i):
        self.NumberOfOperands -= 1
        return True

    def GetOperandAt(self, i):
        return types.SimpleNamespace(Type='MOFF')


class _Sys:
    def __init__(self, path=None, n_cfg=1):
        self.config, self.ghost = 1, None
        self.LDE = _LDE(self)
        self.LDE.s = [_Srf(m, c) for m, c in zip(MATS, COATS)]
        self.MCE = _MCE(self, n_cfg)
        fields = [types.SimpleNamespace(X=0.0, Y=y) for y in (0.0, 3.0, 5.0)]
        self.SystemData = types.SimpleNamespace(
            Fields=types.SimpleNamespace(NumberOfFields=3, GetField=lambda i: fields[i - 1],
                                         GetFieldType=lambda: 'ObjectHeight'),
            Environment=types.SimpleNamespace(Temperature=20.0))
        self.SystemFile = ''
        if path:
            self.LoadFile(path, False)

    def LoadFile(self, path, save):
        with open(path) as f:
            d = json.load(f)
        self.SystemFile = path
        self.config, self.ghost = d.get('config', 1), d.get('ghost')
        self.MCE.NumberOfConfigurations = d.get('n_cfg', 1)
        self.MCE.NumberOfOperands = 3 if self.MCE.NumberOfConfigurations > 1 else 1
        if 'lde' in d:
            self.LDE.s = [_Srf(*v) for v in d['lde']]
            self.LDE.StopSurface = d['stop']
            self.LDE.aperture = d.get('aperture', False)
        self.SystemData.Environment.Temperature = 10.0 + 10.0 * self.config
        return True

    def SaveAs(self, path):
        with open(path, 'w') as f:
            ghost = next((i for i, x in enumerate(self.LDE.s) if x.Material == 'MIRROR'), self.ghost)
            json.dump({'config': self.config, 'n_cfg': int(self.MCE.NumberOfConfigurations), 'ghost': ghost,
                       'lde': [x.veri() for x in self.LDE.s], 'stop': self.LDE.StopSurface,
                       'aperture': self.LDE.aperture}, f)
        self.SystemFile = path

    def Close(self, save):
        pass


class _App:
    def __init__(self, primary):
        self.PrimarySystem = primary

    def LoadNewSystem(self, path):
        return _Sys(path)


def _install(monkeypatch):
    def vig_text(system):
        k = system.ghost or 0
        rows = ['%.3f   %.4f' % (f, max(0.0, 1 - 0.1 * k * f / 5)) for f in np.linspace(0, 5, 11)]
        return '\n'.join(['h%d' % i for i in range(12)] + rows + [''])

    def pol(system, Z, rays, to):
        k = system.ghost
        base = 0.85 if k is None else 0.01 * k * system.config
        return np.array([base * (1 - 0.05 * r[2]) * (1 - 0.02 * (r[3] ** 2 + r[4] ** 2)) for r in rays])

    def unpol(system, Z, rays, to):
        k = system.ghost
        err = np.zeros(len(rays), int)
        if k is None:
            return err, np.zeros(len(rays), int)
        return err, np.array([1 if (r[3] ** 2 + r[4] ** 2) > (1 - 0.1 * k * r[2]) else 0 for r in rays])

    monkeypatch.setattr(nc, 'analysis_text', lambda system, Z, aid, cfg=None:
                        vig_text(system) if aid == 'VIG' else '\n'.join(['y%d' % i for i in range(10)] + ['S2 0.1']))
    monkeypatch.setattr(nc, 'trace_pol_intensity', pol)
    monkeypatch.setattr(nc, 'trace_unpol', unpol)
    monkeypatch.setattr(nc, 'wavelengths', lambda s: [3.0, 4.0, 5.0])
    monkeypatch.setattr(nc, 'primary_wave', lambda s: 2)
    monkeypatch.setattr(nc, '_indis', lambda s, Z, i: INDIS[str(s.LDE.GetSurfaceAt(i).Material).strip()])
    monkeypatch.setattr(nc, 'operand', lambda s, Z, name, srf, *a:
                        0.1 * srf if name == 'YNIP' else (0.2 if a[-1] == 1 else 0.4))
    return types.SimpleNamespace(
        Analysis=types.SimpleNamespace(AnalysisIDM=types.SimpleNamespace(VignettingDiagramSettings='VIG',
                                                                         YNIContributions='YNI')),
        Editors=types.SimpleNamespace(SolveType=types.SimpleNamespace(Automatic='Automatic'), LDE=types.SimpleNamespace(
            SurfaceType=types.SimpleNamespace(CoordinateBreak='CB'),
            SurfaceColumn=types.SimpleNamespace(**{'Par%d' % k: k for k in range(1, 6)}))))


def _ghostlar(klasor, n=4):
    """Ghost Focus Generator ile elle uretilmis dosyalarin yerine gecer ('mevcut' akisi)."""
    c = int(os.path.basename(klasor).split('_')[-1]) if 'Config_' in klasor else 1
    for s in range(2, 2 + n):
        with open(os.path.join(klasor, 'GH%03d000.zmx' % s), 'w') as f:
            json.dump({'config': c, 'ghost': s}, f)


def _ayar(**kw):
    a = dict(configler=None, govde=300.0, dedektor=80.0, ortam=300.0, kopyalariYenile=False, vigCfg=None,
             vigCfgGhost=None, grafikGoster=False, alanSayisi=11, isinYogunlugu=15, tepki=None, tauAtm=1.0,
             bant=None, ghostKaynagi='otomatik', ghostKaplama='I.99', aperturCevir=True, kaplamaAta=None)
    a.update(kw)
    return a


def _lens(tmp_path, ad='lens.zmx', n_cfg=1, lde=None, stop=1):
    s = _Sys(n_cfg=n_cfg)
    if lde is not None:
        s.LDE.s = [_Srf(*v) for v in lde]
        s.LDE.StopSurface = stop
    s.MCE.NumberOfConfigurations = n_cfg
    yol = str(tmp_path / ad)
    s.SaveAs(yol)
    return yol


def test_hazirla_stop_dummy_cb(monkeypatch, tmp_path):
    Z = _install(monkeypatch)
    # 0 obje (dedektor), 1 dedektor penceresi, 2 hava, 3 soguk durak (stop), 4 Ge, 5 hava,
    # 6 dummy (hava-hava), 7 etkisiz CB, 8 ZnSe, 9 hava, 10 goruntu
    lde = [['', '', 2.0, 'FPA', 'Standard'], ['SILICON', 'AR', 1.0, 'pencere', 'Standard'],
           ['', 'AR', 3.0, '', 'Standard'], ['', '', 5.0, 'cold stop', 'Standard'],
           ['GERMANIUM', 'AR', 4.0, '', 'Standard'], ['', 'AR', 6.0, '', 'Standard'],
           ['', '', 7.0, 'dummy', 'Standard'], ['', '', 0.5, '', 'CB'],
           ['ZNSE', '', 4.0, '', 'Standard'], ['', 'AR', 20.0, '', 'Standard'], ['', '', 0.0, '', 'Standard']]
    s = _Sys(_lens(tmp_path, lde=lde, stop=3))
    islem = nc.hazirla(s, Z, kaplama_ata='AR', yaz=lambda *x: None)
    mats = [x.Material for x in s.LDE.s]
    assert mats == ['', '', 'GERMANIUM', '', 'ZNSE', '', '']
    assert s.LDE.StopSurface == 1
    assert s.LDE.s[0].Thickness == pytest.approx(2.0 + 1.0 / 3.4 + 3.0)   # esdeger hava: Si penceresi t/n
    assert s.LDE.s[3].Thickness == pytest.approx(6.0 + 7.0 + 0.5)    # dummy ve CB kalinliklari
    assert s.LDE.s[4].Coating == 'AR'                                 # kaplamasiz yuzeye atama
    assert any('2 yuzey silindi' in x for x in islem)


def test_hazirla_errors(monkeypatch, tmp_path):
    Z = _install(monkeypatch)
    lde = [[m, c, 10.0, '', 'Standard'] for m, c in zip(MATS, COATS)]
    lde[0][2] = 1e10
    with pytest.raises(nc.NarcissusHata, match='sonsuz'):
        nc.hazirla(_Sys(_lens(tmp_path, lde=lde)), Z, yaz=lambda *x: None)
    lde[0][2] = 10.0
    lde.insert(3, ['', '', 0.0, '', 'CB'])
    s = _Sys(_lens(tmp_path, lde=lde))
    s.LDE.s[3].GetSurfaceCell = lambda col: types.SimpleNamespace(DoubleValue=2.0)
    with pytest.raises(nc.NarcissusHata, match='coordinate break'):
        nc.hazirla(s, Z, yaz=lambda *x: None)


def test_ghost_uret(monkeypatch, tmp_path):
    Z = _install(monkeypatch)
    lde = [[m, c, float(k + 1), '', 'Standard'] for k, (m, c) in enumerate(zip(MATS, COATS))]
    hazir = _lens(tmp_path, 'hazir.zmx', lde=lde)
    # eski ghost dosyalari silinir, baska dosyalara dokunulmaz
    (tmp_path / 'GH009000.zmx').write_text('{}')
    (tmp_path / 'not.txt').write_text('x')
    yuzeyler = nc.ghost_uret(_App(None), Z, hazir, str(tmp_path), 'I.99', True, yaz=lambda *x: None)
    assert yuzeyler == [2, 3, 4, 5]
    assert not (tmp_path / 'GH009000.zmx').exists() and (tmp_path / 'not.txt').exists()
    for k in yuzeyler:
        d = json.loads((tmp_path / ('GH%03d000.zmx' % k)).read_text())
        assert d['ghost'] == k and len(d['lde']) == 2 * k + 1 and d['aperture']
        assert d['lde'][k][0] == 'MIRROR' and d['lde'][k][1] == 'I.99'
        assert d['lde'][k][2] == pytest.approx(-k)          # ayna: -t(k-1)
        for m in range(1, k):                               # Sm kopyasi: malzeme S(m-1), kalinlik -t(m-1)
            kop = d['lde'][2 * k - m]
            assert kop[0] == MATS[m - 1] and kop[2] == pytest.approx(-m)
        assert d['lde'][-2][2] == pytest.approx(-1.0)      # goruntu = dedektor duzlemi (-t0)


def test_single_config_both_versions(monkeypatch, tmp_path):
    Z = _install(monkeypatch)
    lens = _lens(tmp_path)
    _ghostlar(str(tmp_path))
    sys0 = _Sys(lens)
    app = _App(sys0)

    r_b = nb.run_config(app, Z, sys0, 300, 80, 300, cikti_klasor=str(tmp_path))
    coef = nb.narc_coefficient_zpl(300, 80, 300, 3.0, 5.0)
    assert r_b['nitd'][0, 0] == pytest.approx(coef * 0.02 / 0.85)
    assert (tmp_path / 'NarcAnalysis Results.txt').exists()
    assert len(list(tmp_path.glob('narc_[0-9]_*.png'))) == 6

    r_g = ng.run_config(app, Z, sys0, 300, 80, 300, 11, 15, out_dir=str(tmp_path))
    np.testing.assert_allclose(r_g['frac'][:, :, 0], 1.0)
    np.testing.assert_allclose(r_g['nitd'][:, 0], r_b['nitd'][:, 0], rtol=0.05)

    # elle uretilmis ghost dosyalariyla ('mevcut'), iki surum birlikte
    a = _ayar(ghostKaynagi='mevcut')
    pdf = nc.calistir(app, Z, sys0, a, [nb.analiz_tanimi(app, Z, a), ng.analiz_tanimi(app, Z, a)],
                      yaz=lambda *x: None)
    assert set(pdf) == {'Birebir', 'Gelismis'}
    for p in pdf.values():
        assert p and os.path.getsize(p) > 10000 and os.path.dirname(p) == str(tmp_path / 'NARCISSUS')


@pytest.mark.parametrize('surum', ['birebir', 'gelismis'])
def test_multi_config_auto_flow(monkeypatch, tmp_path, surum):
    Z = _install(monkeypatch)
    sys0 = _Sys(_lens(tmp_path, 'zoom.zmx', n_cfg=3), n_cfg=3)
    app = _App(sys0)
    a = _ayar(govde='MCE', configler=[1, 3])
    tanim = (nb if surum == 'birebir' else ng).analiz_tanimi(app, Z, a)
    sonuclar = []
    orj = nc.rapor_yaz
    monkeypatch.setattr(nc, 'rapor_yaz', lambda s, *x, **y: (sonuclar.extend(s), orj(s, *x, **y))[1])
    pdf = nc.calistir(app, Z, sys0, a, [tanim], yaz=lambda *x: None)[tanim[0]]

    k1 = tmp_path / 'NARCISSUS' / 'Config_1'
    k3 = tmp_path / 'NARCISSUS' / 'Config_3'
    assert not (tmp_path / 'NARCISSUS' / 'Config_2').exists()
    for k, c in ((k1, 1), (k3, 3)):
        assert json.loads((k / ('zoom_C%d.zmx' % c)).read_text())['n_cfg'] == 1
        assert (k / ('zoom_C%d_NARC.zmx' % c)).exists()
        assert sorted(x.name for x in k.glob('GH*.zmx')) == ['GH%03d000.zmx' % s for s in (2, 3, 4, 5)]
        assert json.loads((k / 'GH003000.zmx').read_text())['config'] == c
    assert [r['config'] for r in sonuclar] == [1, 3]
    assert sonuclar[0]['hazirlik']
    assert sonuclar[0]['temps'][0] == pytest.approx(293.15)
    assert sonuclar[1]['temps'][0] == pytest.approx(313.15)
    # config 3'te ghost yansitmasi 3 kat -> merkez NITD'ler farkli
    assert sonuclar[1]['nitd'][0, 0] > sonuclar[0]['nitd'][0, 0]
    assert os.path.getsize(pdf) > 20000
    assert (k1 / ('NarcAnalysis Results.txt' if surum == 'birebir' else 'NarcAnalysis_nitd.csv')).exists()


def test_existing_ghost_flow_skips_missing(monkeypatch, tmp_path):
    Z = _install(monkeypatch)
    sys0 = _Sys(_lens(tmp_path, 'zoom.zmx', n_cfg=2), n_cfg=2)
    app = _App(sys0)
    a = _ayar(ghostKaynagi='mevcut')
    t = nb.analiz_tanimi(app, Z, a)
    assert nc.calistir(app, Z, sys0, a, [t], yaz=lambda *x: None) == {'Birebir': None}
    _ghostlar(str(tmp_path / 'NARCISSUS' / 'Config_2'))
    pdf = nc.calistir(app, Z, sys0, a, [t], yaz=lambda *x: None)['Birebir']
    assert pdf and os.path.exists(pdf)


def test_config_error_does_not_stop_others(monkeypatch, tmp_path):
    Z = _install(monkeypatch)
    sys0 = _Sys(_lens(tmp_path, 'zoom.zmx', n_cfg=2), n_cfg=2)
    app = _App(sys0)
    a = _ayar(govde=[300.0, 450.0])     # config 2: gecersiz govde sicakligi (birebir: 200-400 K)
    pdf = nc.calistir(app, Z, sys0, a, [nb.analiz_tanimi(app, Z, a)], yaz=lambda *x: None)['Birebir']
    assert pdf and os.path.exists(pdf)


def test_gui_helpers():
    import Narcissus_Arayuz as ui
    assert ui.parse_configs('hepsi', 3) is None
    assert ui.parse_configs('1, 3-4', 5) == [1, 3, 4]
    with pytest.raises(ValueError):
        ui.parse_configs('7', 3)
    cfg = dict(ui.DEFAULTS, govde='290, 300')
    a = ui.build_ayar(cfg, 2)
    assert a['govde'] == [290.0, 300.0] and a['ortam'] == 300.0 and a['dedektor'] == 77.0
    assert a['configler'] is None and a['ghostKaynagi'] == 'otomatik' and a['hazirlik'] == 'makro'
    assert a['aperturCevir'] is False and a['ghostKaplama'] == '' and a['vigCfg'] is None


def test_hazirla_detector_side_after_stop(monkeypatch, tmp_path):
    Z = _install(monkeypatch)
    # 0 dedektor, 1 soguk durak (stop), 2-3 dewar penceresi, 4-5 Ge, 6-7 ZnSe, 8 goruntu
    lde = [['', '', 2.0, '', 'Standard'], ['', '', 1.5, 'cold stop', 'Standard'],
           ['SILICON', 'AR', 1.0, 'pencere', 'Standard'], ['', 'AR', 4.0, '', 'Standard'],
           ['GERMANIUM', 'AR', 5.0, '', 'Standard'], ['', 'AR', 6.0, '', 'Standard'],
           ['ZNSE', 'AR', 4.0, '', 'Standard'], ['', 'AR', 20.0, '', 'Standard'], ['', '', 0.0, '', 'Standard']]
    s = _Sys(_lens(tmp_path, lde=lde, stop=1))
    islem = nc.hazirla(s, Z, yaz=lambda *x: None, ded_son=3)
    assert [x.Material for x in s.LDE.s] == ['', '', 'GERMANIUM', '', 'ZNSE', '', '']
    assert s.LDE.StopSurface == 1
    assert s.LDE.s[1].Thickness == pytest.approx(1.5 + 1.0 / 3.4 + 4.0)   # esdeger hava (WFNO korunur)
    assert any('pencere' in x for x in islem)
    assert any('egrilikli' in x for x in islem)          # mock yuzeyleri R = 100: guclu eleman uyarisi
    sg = _Sys(_lens(tmp_path, lde=lde, stop=1))
    nc.hazirla(sg, Z, yaz=lambda *x: None, ded_son=3, esdeger_hava=False)
    assert sg.LDE.s[1].Thickness == pytest.approx(1.5 + 1.0 + 4.0)      # geometrik: boy korunur
    duz = [v + [0.0] if 2 <= k <= 3 else v for k, v in enumerate(lde)]
    sd = _Sys(_lens(tmp_path, lde=duz, stop=1))
    assert not any('egrilikli' in x for x in nc.hazirla(sd, Z, yaz=lambda *x: None, ded_son=3))
    s2 = _Sys(_lens(tmp_path, lde=lde, stop=1))
    with pytest.raises(nc.NarcissusHata):
        nc.hazirla(s2, Z, yaz=lambda *x: None, ded_son=7)


def test_gui_ded_son():
    import Narcissus_Arayuz as ui
    assert ui.parse_ded_son('S5 "pencere" (SILICON)') == 5
    assert ui.parse_ded_son('0 - yok') == 0 and ui.parse_ded_son('') == 0
    assert ui.build_ayar(dict(ui.DEFAULTS, ded_son='S3 (SILICON)'), 1)['dedektorSonYuzey'] == 3


def test_maks_yari_caplar():
    # S1 stop, S2 automatic (confige gore degisir), S3 fixed ama MCE ile degisiyor, S4 fixed sabit
    # (or. uretilebilirlik paylı tasarim degeri), S5 goruntu
    class C:
        def __init__(self, solve):
            self.Solve = solve

        def MakeSolveFixed(self):
            self.Solve = 'Fixed'
            return True

        def CreateSolveType(self, t):
            return t

        def SetSolveData(self, d):
            self.Solve = d

    class S:
        def __init__(self, f, solve):
            self.f, self.SemiDiameterCell, self.sabit = f, C(solve), None

        @property
        def SemiDiameter(self):
            return self.sabit if self.sabit is not None else self.f(sis.MCE.CurrentConfiguration)

        @SemiDiameter.setter
        def SemiDiameter(self, v):
            self.sabit = v

    class M:
        NumberOfConfigurations, CurrentConfiguration = 3, 2

        def SetCurrentConfiguration(self, c):
            self.CurrentConfiguration = c

    def kur():
        return [S(lambda c: 0, 'Fixed'), S(lambda c: 2.4, 'Fixed'), S(lambda c: 5.0 + c, 'Automatic'),
                S(lambda c: 7.0 - c, 'Fixed'), S(lambda c: 4.0, 'Fixed'), S(lambda c: 9.0, 'Automatic')]
    Z = types.SimpleNamespace(Editors=types.SimpleNamespace(SolveType=types.SimpleNamespace(Automatic='Automatic')))
    yz = kur()
    sis = types.SimpleNamespace(LDE=types.SimpleNamespace(GetSurfaceAt=lambda i: yz[i], NumberOfSurfaces=6,
                                                          StopSurface=1), MCE=M())
    assert nc.maks_yari_caplar(sis, Z, yeniden=False) == {2: 8.0, 3: 6.0}
    assert sis.MCE.CurrentConfiguration == 2          # config geri alinir
    m = nc.maks_yari_caplar(sis, Z)                   # makro gibi: stop disindaki tum yuzeyler
    assert m == {2: 8.0, 3: 6.0, 4: 4.0}
    assert yz[1].SemiDiameterCell.Solve == 'Fixed'    # stop'a dokunulmaz
    nc._yari_cap_ata(sis, m)
    assert yz[2].SemiDiameter == 8.0 and yz[2].SemiDiameterCell.Solve == 'Fixed'


def test_zpl_sval_virgul():
    assert nc.zpl_sval('2,133') == pytest.approx(2.133)
    assert nc.zpl_sval('0,987') == pytest.approx(0.987)
    assert nc.zpl_sval('1.5e-3') == pytest.approx(1.5e-3)
    assert nc.zpl_sval('-0,25abc') == pytest.approx(-0.25)
    assert nc.zpl_sval('abc') == 0.0
    txt = '\n'.join(['h'] * 12 + ['0,000000   1,000000', '2,133333   0,812500', '4,266667   0,250000'])
    f, v = nb.parse_vignetting_zpl(txt)
    assert list(f) == pytest.approx([0, 2.133333, 4.266667]) and list(v) == pytest.approx([1, 0.8125, 0.25])


def test_vig_cfg_bul(tmp_path):
    kok = tmp_path / 'lens'
    cfg = kok / 'NARCISSUS' / 'Config_1'
    cfg.mkdir(parents=True)
    app = types.SimpleNamespace(ZemaxDataDir=str(tmp_path / 'zemax'))
    assert nc.vig_cfg_bul(app, str(cfg), yaz=lambda *x: None) is None
    (tmp_path / 'zemax' / 'Configs').mkdir(parents=True)
    (tmp_path / 'zemax' / 'Configs' / 'VIG.CFG').write_text('x')
    assert nc.vig_cfg_bul(app, str(cfg), yaz=lambda *x: None).endswith('VIG.CFG')
    (kok / 'Vig_Set.CFG').write_text('x')                # lens klasorundeki once gelir
    assert nc.vig_cfg_bul(app, str(cfg), yaz=lambda *x: None) == str(kok / 'Vig_Set.CFG')


def test_hazirla_ignored_surface(monkeypatch, tmp_path):
    Z = _install(monkeypatch)
    lde = [['', '', 2.0, '', 'Standard'], ['', '', 1.5, 'cold stop', 'Standard'],
           ['GERMANIUM', 'AR', 5.0, '', 'Standard'], ['', 'AR', 6.0, '', 'Standard'],
           ['ZNSE', 'AR', 4.0, 'ignored', 'Standard'], ['', 'AR', 3.0, '', 'Standard'],
           ['ZNSE', 'AR', 4.0, '', 'Standard'], ['', 'AR', 20.0, '', 'Standard'], ['', '', 0.0, '', 'Standard']]
    s = _Sys(_lens(tmp_path, lde=lde, stop=1))
    s.LDE.s[4].TypeData = types.SimpleNamespace(IgnoreSurface=True)
    islem = nc.hazirla(s, Z, yaz=lambda *x: None)
    assert [x.Comment for x in s.LDE.s].count('ignored') == 0
    assert any('Ignore edilmis' in x for x in islem)


def test_hazirla_makro(monkeypatch, tmp_path):
    Z = _install(monkeypatch)
    # 0 dedektor, 1 stop, 2-3 Si pencere, 4 dummy-oncesi hava, 5 dummy, 6 Ge, 7 hava, 8 ignore, 9 ZnSe, 10 hava, 11 img
    lde = [['', '', 2.0, '', 'Standard'], ['', '', 1.5, 'cold stop', 'Standard'],
           ['SILICON', 'AR', 1.0, 'pencere', 'Standard'], ['', 'AR', 4.0, '', 'Standard'],
           ['', '', 3.0, '', 'Standard'], ['', '', 2.0, 'dummy', 'Standard'],
           ['GERMANIUM', 'AR', 5.0, '', 'Standard'], ['', 'AR', 6.0, '', 'Standard'],
           ['ZNSE', 'AR', 1.0, 'ign', 'Standard'],
           ['ZNSE', 'AR', 4.0, '', 'Standard'], ['', 'AR', 20.0, '', 'Standard'], ['', '', 0.0, '', 'Standard']]
    s = _Sys(_lens(tmp_path, lde=lde, stop=1))
    s.LDE.s[8].TypeData = types.SimpleNamespace(IgnoreSurface=True)
    islem = nc.hazirla_makro(s, Z, last=3, yaz=lambda *x: None)
    # ignore silinir (pencere numaralari etkilenmez), pencere t/n ile S1'e, S2(hava)-S3(dummy) birlesir
    assert s.LDE.s[1].Thickness == pytest.approx(1.5 + 1.0 / 3.4 + 4.0)
    assert 'ign' not in [x.Comment for x in s.LDE.s] and 'pencere' not in [x.Comment for x in s.LDE.s]
    assert 'dummy' not in [x.Comment for x in s.LDE.s]
    assert [x.Material for x in s.LDE.s] == ['', '', '', 'GERMANIUM', '', 'ZNSE', '', '']
    assert s.LDE.s[2].Thickness == pytest.approx(3.0 + 2.0)
    assert any('Ignore' in x for x in islem)
    s2 = _Sys(_lens(tmp_path, lde=lde, stop=4))
    with pytest.raises(nc.NarcissusHata):
        nc.hazirla_makro(s2, Z, last=0, yaz=lambda *x: None)


def test_yari_cap_ata_floating():
    class _En:
        def __init__(self, n):
            self.n = n

        def ToString(self):
            return self.n

    class _Ap:
        def __init__(self, tip):
            self.CurrentType = _En(tip)

        def CreateApertureTypeSettings(self, t):
            return t

        def ChangeApertureTypeSettings(self, t):
            self.CurrentType = _En(t)
            return True

    class _C:
        def MakeSolveFixed(self):
            pass

    def srf(mat, tip='None'):
        return types.SimpleNamespace(Material=mat, SemiDiameter=0.0, SemiDiameterCell=_C(), ApertureData=_Ap(tip))
    # 0 obje(hava), 1 stop(hava), 2 Si, 3 hava, 4 hava (dummy), 5 Ge (zaten circular), 6 hava
    yuz = [srf(''), srf(''), srf('SILICON'), srf(''), srf(''), srf('GERMANIUM', 'CircularAperture'), srf('')]
    sis = types.SimpleNamespace(LDE=types.SimpleNamespace(GetSurfaceAt=lambda i: yuz[i]))
    Z = types.SimpleNamespace(Editors=types.SimpleNamespace(LDE=types.SimpleNamespace(
        SurfaceApertureTypes=types.SimpleNamespace(FloatingAperture='FloatingAperture'))))
    fl = nc._yari_cap_ata(sis, {2: 3.0, 3: 3.1, 4: 3.2, 5: 3.3, 6: 3.4}, Z)
    assert fl == [2, 3, 6]
    assert yuz[4].ApertureData.CurrentType.n == 'None' and yuz[5].ApertureData.CurrentType.n == 'CircularAperture'
    assert yuz[2].SemiDiameter == 3.0 and nc._apertur_adi(yuz[2]) == 'Floating'
    assert nc._yari_cap_ata(sis, {2: 1.0}) == []
