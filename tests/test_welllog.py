import numpy as np
import pandas as pd
import pytest

from welllog import Params, interpret, pickett_fit, qc_report, clean, read_las, write_las, standardize, zone_summary
from welllog import ml, petro, synthetic, gis_layers
from welllog.cli import create_service


def true_params():
    return Params(**{k: synthetic.TRUE[k] for k in ("gr_clean", "gr_shale", "rw", "a", "m", "n")})


def test_archie_hand_calc():
    # a=1, m=n=2, Rw=0.05, phi=0.2, Rt=5 -> Sw = sqrt(0.05 / (5*0.04)) = 0.5
    assert petro.sw_archie(5.0, 0.2, 0.05) == pytest.approx(0.5)


def test_density_and_sonic_porosity():
    assert petro.phi_density(2.32, 2.65, 1.0) == pytest.approx(0.2)
    assert petro.phi_sonic_wyllie(55.5 + 0.2 * (189 - 55.5)) == pytest.approx(0.2)


def test_vsh_methods_order():
    igr = 0.5
    lin = petro.vsh_from_gr(70, 20, 120)
    assert lin == pytest.approx(igr)
    assert petro.vsh_from_gr(70, 20, 120, "larionov_tertiary") < petro.vsh_from_gr(70, 20, 120, "larionov_older") < lin
    with pytest.raises(ValueError):
        petro.vsh_from_gr(70, 20, 120, "bogus")


def test_interpretation_recovers_truth():
    w, t = synthetic.make_well()
    r = interpret(clean(w.data), true_params())
    res = t.FACIES != "shale"
    assert np.nanmean(np.abs(r.PHIE - t.PHI)[res]) < 0.03
    cs = t.FACIES == "clean_sand"
    assert np.nanmean(np.abs(r.SW - t.SW)[cs]) < 0.06
    assert (r.GAS_FLAG & t.GAS).sum() / t.GAS.sum() > 0.8


def test_pickett_recovers_m():
    ms = []
    for seed in range(3):
        w, t = synthetic.make_well(seed=seed)
        r = interpret(clean(w.data), true_params())
        m, arw = pickett_fit(r.RT, r.PHIE, (t.FACIES != "shale") & (t.SW == 1))
        ms.append(m)
    assert abs(np.mean(ms) - 2.0) < 0.25


def test_zone_summary_pay_close_to_truth():
    w, t = synthetic.make_well()
    s = zone_summary(interpret(clean(w.data), true_params())).loc["all"]
    true_pay = ((t.SW <= 0.6) & (t.FACIES != "shale")).sum() * 0.1524
    assert abs(s.net_pay - true_pay) / true_pay < 0.25
    assert 0 < s.ntg < 1


def test_aliases_and_nulls():
    df = pd.DataFrame({"GRC": [50, -999.25], "ILD": [10, 20], "RHOZ": [2.4, 2.5]})
    out, mapping = standardize(df)
    assert set(out.columns) == {"GR", "RT", "RHOB"} and mapping["RT"] == "ILD"
    assert np.isnan(out.loc[1, "GR"])


def test_las_roundtrip(tmp_path):
    w, _ = synthetic.make_well(base=2050)
    write_las(w, tmp_path / "syn.las")
    back = read_las(tmp_path / "syn.las")
    assert back.name == w.name and back.lat == pytest.approx(w.lat)
    assert np.allclose(back.data["RHOB"].to_numpy(), w.data["RHOB"].to_numpy(), atol=1e-4)


def test_qc_flags_problems():
    w, _ = synthetic.make_well(base=2100)
    d = w.data.copy()
    d.iloc[100, d.columns.get_loc("RHOB")] = 5.0
    d.iloc[200, d.columns.get_loc("GR")] = 900.0
    rep = qc_report(d)
    assert rep.loc["RHOB", "out_of_range"] == 1 and rep.loc["GR", "out_of_range"] == 1
    c = clean(d)
    assert np.isnan(c.iloc[100]["RHOB"]) and np.isnan(c.iloc[200]["GR"])


def test_blind_well_ml():
    wells = {}
    for w, t in synthetic.field(4):
        df = w.data.copy(); df["FACIES"] = t.FACIES
        wells[w.name] = df
    table = ml.stack(wells, "FACIES")
    scores, _ = ml.blind_well_facies(table, n_estimators=60)
    assert len(scores) == 4 and scores.accuracy.mean() > 0.7
    dt = ml.blind_well_curve(ml.stack({k: v.drop(columns="FACIES") for k, v in wells.items()}, "DT"))
    assert dt.r2.mean() > 0.5


def test_gis_layer_and_service(tmp_path):
    fc = gis_layers.build_layer("wells")
    assert len(fc["features"]) == 5 and fc["features"][0]["properties"]["synthetic"]
    assert fc["features"][0]["properties"]["net_pay"] > 0
    w, _ = synthetic.make_well("NOCOORD", base=2050)
    w.lon = w.lat = None
    write_las(w, tmp_path / "a.las")
    w2, _ = synthetic.make_well("HASCOORD", base=2100)
    write_las(w2, tmp_path / "b.las")
    fc2 = gis_layers.build_layer("wells", tmp_path)
    assert fc2["skipped"] == ["NOCOORD"] and len(fc2["features"]) == 1
    from fastapi.testclient import TestClient
    c = TestClient(create_service())
    assert c.get("/collections/wells/items?limit=2").json()["numberReturned"] == 2


def test_gis_export_geopackage(tmp_path):
    pytest.importorskip("geopandas")
    from welllog.gisio import export
    p = export(gis_layers.build_layer("wells"), tmp_path / "wells.gpkg", "wells")
    assert (tmp_path / "wells.gpkg").exists(), p
