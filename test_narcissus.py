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
# Dosyalar JSON olarak yazilir: {"config": c, "ghost": s}. Config, sistem sicakligini
# ve ghost yansitmasini degistirir; boylece configlerin sonuclari farkli olur.
MATS = ['', '', 'GERMANIUM', '', 'ZNSE', '', '']   # 0..6, goruntu = 6
COATS = ['', '', 'AR.01', 'AR.01', 'AR.01', 'AR.01', '']


class _Srf:
    def __init__(self, mat, coat):
        self.Material, self.Coating, self.Type = mat, coat, 'Standard'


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
        self._s = [_Srf(m, c) for m, c in zip(MATS, COATS)]
        self.LDE = types.SimpleNamespace(StopSurface=1, NumberOfSurfaces=len(MATS), GetSurfaceAt=lambda i: self._s[i])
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
        self.SystemData.Environment.Temperature = 10.0 + 10.0 * self.config
        return True

    def SaveAs(self, path):
        with open(path, 'w') as f:
            json.dump({'config': self.config, 'n_cfg': int(self.MCE.NumberOfConfigurations)}, f)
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
    monkeypatch.setattr(nc, 'operand', lambda s, Z, name, srf, *a:
                        0.1 * srf if name == 'YNIP' else (0.2 if a[-1] == 1 else 0.4))
    return types.SimpleNamespace(
        Analysis=types.SimpleNamespace(AnalysisIDM=types.SimpleNamespace(VignettingDiagramSettings='VIG',
                                                                         YNIContributions='YNI')),
        Editors=types.SimpleNamespace(LDE=types.SimpleNamespace(SurfaceType=types.SimpleNamespace(CoordinateBreak='CB'))))


def _ghostlar(klasor, n=4):
    for s in range(2, 2 + n):
        with open(os.path.join(klasor, 'GH0%05d.zmx' % (s * 1000)), 'w') as f:
            json.dump({'config': int(os.path.basename(klasor).split('_')[-1]) if 'Config_' in klasor else 1,
                       'ghost': s}, f)


def _ayar(**kw):
    a = dict(configler=None, govde=300.0, dedektor=80.0, ortam=300.0, kopyalariYenile=False, vigCfg=None,
             vigCfgGhost=None, grafikGoster=False, alanSayisi=11, isinYogunlugu=15, tepki=None, tauAtm=1.0,
             bant=None)
    a.update(kw)
    return a


def test_single_config_both_versions(monkeypatch, tmp_path):
    Z = _install(monkeypatch)
    lens = tmp_path / 'lens.zmx'
    lens.write_text(json.dumps({'config': 1, 'n_cfg': 1}))
    _ghostlar(str(tmp_path))
    sys0 = _Sys(str(lens))
    app = _App(sys0)
    a = _ayar()

    r_b = nb.run_config(app, Z, sys0, 300, 80, 300, cikti_klasor=str(tmp_path))
    coef = nb.narc_coefficient_zpl(300, 80, 300, 3.0, 5.0)
    assert r_b['nitd'][0, 0] == pytest.approx(coef * 0.02 / 0.85)
    assert (tmp_path / 'NarcAnalysis Results.txt').exists()
    assert len(list(tmp_path.glob('narc_[0-9]_*.png'))) == 6

    r_g = ng.run_config(app, Z, sys0, 300, 80, 300, 11, 15, out_dir=str(tmp_path))
    np.testing.assert_allclose(r_g['frac'][:, :, 0], 1.0)
    np.testing.assert_allclose(r_g['nitd'][:, 0], r_b['nitd'][:, 0], rtol=0.05)

    pdf = nc.calistir(app, sys0, a, lambda s, h, d, t, k: nb.run_config(app, Z, s, h, d, t, cikti_klasor=k),
                      'TEST', ['y'], 'rapor.pdf')
    assert pdf and os.path.getsize(pdf) > 10000
    assert os.path.dirname(pdf) == str(tmp_path / 'NARCISSUS')


@pytest.mark.parametrize('surum', ['birebir', 'gelismis'])
def test_multi_config_flow(monkeypatch, tmp_path, surum):
    Z = _install(monkeypatch)
    lens = tmp_path / 'zoom.zmx'
    lens.write_text(json.dumps({'config': 1, 'n_cfg': 3}))
    sys0 = _Sys(str(lens), n_cfg=3)
    app = _App(sys0)
    a = _ayar(govde='MCE', configler=[1, 3])
    if surum == 'birebir':
        def analiz(s, h, d, t, k):
            return nb.run_config(app, Z, s, h, d, t, cikti_klasor=k)
    else:
        def analiz(s, h, d, t, k):
            return ng.run_config(app, Z, s, h, d, t, 11, 15, out_dir=k)

    # 1. calisma: kopyalar olusur, ghost yok -> rapor yok
    assert nc.calistir(app, sys0, a, analiz, 'TEST', ['y'], 'rapor.pdf') is None
    k1 = tmp_path / 'NARCISSUS' / 'Config_1'
    k3 = tmp_path / 'NARCISSUS' / 'Config_3'
    assert (k1 / 'zoom_C1.zmx').exists() and (k3 / 'zoom_C3.zmx').exists()
    assert not (tmp_path / 'NARCISSUS' / 'Config_2').exists()
    assert json.loads((k3 / 'zoom_C3.zmx').read_text()) == {'config': 3, 'n_cfg': 1}

    # 2. calisma: yalnizca config 3'un ghostlari var
    _ghostlar(str(k3))
    pdf = nc.calistir(app, sys0, a, analiz, 'TEST', ['y'], 'rapor.pdf')
    assert pdf and os.path.exists(pdf)

    # 3. calisma: ikisi de var; govde sicakligi config'in sistem sicakligindan (MCE)
    _ghostlar(str(k1))
    sonuclar = []
    orj = nc.rapor_yaz
    monkeypatch.setattr(nc, 'rapor_yaz', lambda s, *x, **y: (sonuclar.extend(s), orj(s, *x, **y))[1])
    pdf = nc.calistir(app, sys0, a, analiz, 'TEST', ['y'], 'rapor.pdf')
    assert [r['config'] for r in sonuclar] == [1, 3]
    assert sonuclar[0]['temps'][0] == pytest.approx(293.15)
    assert sonuclar[1]['temps'][0] == pytest.approx(313.15)
    # config 3'te ghost yansitmasi 3 kat -> merkez NITD'ler farkli
    assert sonuclar[1]['nitd'][0, 0] > sonuclar[0]['nitd'][0, 0]
    assert os.path.getsize(pdf) > 20000
    assert (k1 / ('NarcAnalysis Results.txt' if surum == 'birebir' else 'NarcAnalysis_nitd.csv')).exists()


def test_config_error_does_not_stop_others(monkeypatch, tmp_path):
    Z = _install(monkeypatch)
    lens = tmp_path / 'zoom.zmx'
    lens.write_text(json.dumps({'config': 1, 'n_cfg': 2}))
    sys0 = _Sys(str(lens), n_cfg=2)
    app = _App(sys0)
    a = _ayar(govde=[300.0, 450.0])     # config 2: gecersiz govde sicakligi (birebir: 200-400 K)
    nc.calistir(app, sys0, a, lambda *x: None, 'T', [], 'r.pdf')
    for c in (1, 2):
        _ghostlar(str(tmp_path / 'NARCISSUS' / ('Config_%d' % c)))
    pdf = nc.calistir(app, sys0, a, lambda s, h, d, t, k: nb.run_config(app, Z, s, h, d, t, cikti_klasor=k),
                      'T', [], 'r.pdf')
    assert pdf and os.path.exists(pdf)
