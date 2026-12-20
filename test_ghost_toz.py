"""Ghost_Toz_Analizi.py'nin OpticStudio gerektirmeyen testleri.

    python -m pytest -q test_ghost_toz.py
"""

import math
import os
import sys
import types

import matplotlib
matplotlib.use('Agg')
import numpy as np  # noqa: E402
import pytest  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import Ghost_Toz_Analizi as gt  # noqa: E402
import narcissus_ortak as nc  # noqa: E402

INF = float('inf')
n = 1.5


def _duz():
    """0 obje (sonsuz), 1 stop, 2-3 mercek, 4-5 pencere (3 mm), 6 dedektor."""
    R = [INF, INF, 50.0, -200.0, INF, INF, INF]
    T = [INF, 5.0, 4.0, 40.0, 3.0, 0.0, 0.0]
    N = [1, 1, n, 1, n, 1, 1]
    SD = [0, 5, 8, 8, 6, 6, 5]
    E = gt.eleman_listesi(R, T, N, SD, False)
    E[-1]['t'] = 0.0
    _, st = gt.nominal_iz(E, gt.baslangic(E))
    T[5] = -st[0] / st[1]           # dedektor paraksiyel odakta
    return R, T, N, SD


def test_plate_ghost_and_nominal():
    R, T, N, SD = _duz()
    G, nom = gt.ghost_analizi(gt.eleman_listesi(R, T, N, SD, False), 1, 0.01, 0.0, 0.015)
    assert abs(nom['odak_hatasi']) < 1e-9
    g = next(g for g in G if (g['i'], g['j']) == (4, 5))
    assert g['odak'] == pytest.approx(-2 * 3.0 / n)              # levha ghost'u: 2t/n once
    assert g['leke'] == pytest.approx(abs(g['odak']) / nom['fsayi'], rel=1e-3)
    assert g['yaygin'] == pytest.approx(1e-4)
    assert len(G) == 6 and G[0]['nokta'] >= G[-1]['nokta']


def test_reversed_design_gives_same_ghosts():
    R, T, N, SD = _duz()
    G, _ = gt.ghost_analizi(gt.eleman_listesi(R, T, N, SD, False), 1)
    # ayni sistemin ters LDE'si: obje = dedektor, yuzey 5 = soguk durak
    Rr = [INF] + [-r for r in R[5:0:-1]] + [INF]
    Tr = [T[5], T[4], T[3], T[2], T[1], 100.0, 0.0]
    Nr = [1, n, 1, n, 1, 1, 1]
    SDr = [0] + SD[5:0:-1] + [0]
    G2, nom2 = gt.ghost_analizi(gt.eleman_listesi(Rr, Tr, Nr, SDr, True), 5)
    assert abs(nom2['odak_hatasi']) < 1e-9
    a = sorted((round(g['odak'], 8), round(g['leke'], 8)) for g in G)
    b = sorted((round(g['odak'], 8), round(g['leke'], 8)) for g in G2)
    assert a == b


def test_detector_reflection_and_vignetting():
    R, T, N, SD = _duz()
    E = gt.eleman_listesi(R, T, N, SD, False)
    G, _ = gt.ghost_analizi(E, 1, 0.01, 0.2, 0.015)
    ded = [g for g in G if g['j'] == 'DED']
    assert len(ded) == 4 and all(g['yaygin'] <= 0.002 + 1e-12 for g in ded)
    SD2 = list(SD)
    SD2[2] = 0.5                                                 # mercek capi cok kucuk -> ghost kesilir
    G3, _ = gt.ghost_analizi(gt.eleman_listesi(R, T, N, SD2, False), 1)
    assert any(g['kesilme'] > 1 and g['yaygin'] < 1e-4 for g in G3)


def test_toz_metrikleri():
    m = gt.toz_metrikleri([2.0, 1.0, 1.5], [1.0, 1.0, 1.0], [0.01, 0.1], 0.015, 0.01)
    assert m['D'] == 1.0 and m['alan'] == 1
    assert m['kontrast'] == pytest.approx([1e-4, 1e-2])
    assert m['izin'] == pytest.approx(0.1)
    assert m['golge_piksel'] == pytest.approx(1.0 / 0.015)
    assert math.isinf(gt.toz_metrikleri([1.0], [0.0], [0.01], 0.015, 0.01)['golge_piksel'])
    assert gt.toz_metrikleri([np.nan], [1.0], [0.01], 0.015, 0.01) is None


def test_yon_bul():
    assert gt.yon_bul('otomatik', 12.0) and not gt.yon_bul('otomatik', 1e10)
    assert gt.yon_bul('ters', 1e10) and not gt.yon_bul('duz', 5.0)


# ----------------------------------------------------------------------------- sahte OpticStudio
def _sistem(tmp_path, n_cfg=2):
    R, T, N, SD = _duz()
    srf = [types.SimpleNamespace(Radius=R[k], Thickness=T[k], SemiDiameter=SD[k], Material='', Type='Standard',
                                 TypeName='Standard') for k in range(len(R))]
    for k in (2, 4):
        srf[k].Material = 'GLASS'
    yol = tmp_path / 'lens.zmx'
    yol.write_text('x')
    s = types.SimpleNamespace(
        LDE=types.SimpleNamespace(GetSurfaceAt=lambda k: srf[k], StopSurface=1, NumberOfSurfaces=len(R)),
        MCE=types.SimpleNamespace(NumberOfConfigurations=n_cfg, SetCurrentConfiguration=lambda c: True),
        SystemData=types.SimpleNamespace(
            Units=types.SimpleNamespace(LensUnits='Millimeters'),
            Fields=types.SimpleNamespace(NumberOfFields=2, GetField=lambda i: types.SimpleNamespace(X=0, Y=5 * (i - 1)),
                                         GetFieldType=lambda: 'Angle')),
        SystemFile=str(yol), Close=lambda save: None)
    return s, N


def test_full_flow_with_mock(monkeypatch, tmp_path):
    s, N = _sistem(tmp_path)
    Z = types.SimpleNamespace(Editors=types.SimpleNamespace(LDE=types.SimpleNamespace(
        SurfaceType=types.SimpleNamespace(CoordinateBreak='CB'))))
    monkeypatch.setattr(nc, 'primary_wave', lambda s: 1)
    monkeypatch.setattr(nc, 'operand', lambda s, Z, ad, k, w: N[k])
    ayak = {1: 5.0, 2: 6.0, 3: 6.5, 4: 1.0, 5: 0.6, 6: 0.0}      # dedektore yakin pencerede ayak izi kucuk

    def trace_xy(s, Z, isin, k):
        hy = np.array([r[2] for r in isin])
        px = np.array([r[3] for r in isin])
        py = np.array([r[4] for r in isin])
        z = np.zeros(len(isin), int)
        return z, z, px * ayak[k], py * ayak[k] + hy * (2.0 if k < 6 else 4.0)
    monkeypatch.setattr(nc, 'trace_xy', trace_xy)
    app = types.SimpleNamespace(LoadNewSystem=lambda p: s, PrimarySystem=s)
    a = dict(gt.ayar, configler=None, alanSayisi=3, isinYogunlugu=9)
    pdf = gt.calistir(app, Z, s, a, yaz=lambda *x: None)
    assert pdf and os.path.getsize(pdf) > 20000
    k = tmp_path / 'GHOST_TOZ'
    assert (k / 'Config_2_ghost.csv').exists() and (k / 'Config_1_toz.csv').exists()
    satir = (k / 'Config_1_toz.csv').read_text(encoding='utf-8').splitlines()
    assert satir[0].startswith('yuzey;') and len(satir) == 1 + 4      # cam-hava yuzeyleri: 2, 3, 4, 5
    son = satir[-1].split(';')
    assert son[0] == '5' and float(son[1]) == pytest.approx(2 * 0.6 * math.sqrt(1.0), rel=0.05)
    assert float(son[2]) == pytest.approx(float(son[1]) / 0.5 / 0.015, rel=0.05)   # m = 2/4


def test_gui_build_ayar():
    import Ghost_Toz_Arayuz as ui
    a = ui.build_ayar(dict(ui.DEFAULTS, configs='1,2', Rdet='10'), 2)
    assert a['configler'] == [1, 2] and a['R'] == pytest.approx(0.01) and a['Rdet'] == pytest.approx(0.1)
    assert a['tozlar_um'] == (10.0, 25.0, 50.0, 100.0) and a['tozEsik'] == pytest.approx(0.01)
    with pytest.raises(ValueError):
        ui.build_ayar(dict(ui.DEFAULTS, ghost=False, toz=False), 1)
