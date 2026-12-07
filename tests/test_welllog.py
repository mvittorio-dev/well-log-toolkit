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


# --- linking logs to GIS -------------------------------------------------------------------
REAL = __import__("pathlib").Path(__file__).resolve().parents[1] / "data" / "real" / "force2020_balder_grane"


def test_projected_coordinates_with_crs(tmp_path):
    pytest.importorskip("pyproj")
    w, _ = synthetic.make_well("PROJ", base=2020)
    w.lon = w.lat = None
    w.x, w.y, w.crs, w.kb = 470534.45, 6560840.35, "EPSG:23031", 24.0
    write_las(w, tmp_path / "p.las")
    back = read_las(tmp_path / "p.las")
    assert back.crs == "EPSG:23031" and back.kb == pytest.approx(24.0)
    # ED50 / UTM 31N point of wellbore 25/11-15 lies near 2.48 E, 59.18 N
    assert back.lon == pytest.approx(2.4826, abs=0.003) and back.lat == pytest.approx(59.1838, abs=0.003)


def test_legacy_xy_in_degrees_still_read_as_lonlat(tmp_path):
    import lasio
    las = lasio.LASFile()
    las.well["WELL"] = lasio.HeaderItem("WELL", value="OLD")
    las.well["X"] = lasio.HeaderItem("X", value=-97.5)
    las.well["Y"] = lasio.HeaderItem("Y", value=37.2)
    las.append_curve("DEPT", np.arange(100.0, 110.0))
    las.append_curve("GR", np.full(10, 50.0))
    las.write(str(tmp_path / "old.las"), version=2.0)
    w = read_las(tmp_path / "old.las")
    assert (w.lon, w.lat, w.x, w.crs) == (-97.5, 37.2, None, None)


def test_real_las_location_and_trajectory():
    w = read_las(REAL / "25_11-15.las")
    assert w.well_id == "25/11-15" and w.crs == "EPSG:23031"
    assert w.x == pytest.approx(470534.2, abs=1) and w.lat == pytest.approx(59.18, abs=0.01)
    assert "X_LOC" not in w.data and {"x", "y", "tvdss"} <= set(w.trajectory.columns)


def test_gr_percentile_baselines():
    w, _ = synthetic.make_well(base=2100)
    r = interpret(clean(w.data), Params(gr_pct=(5, 95)))
    p = r.attrs["params"]
    assert p["gr_clean"] == pytest.approx(np.nanpercentile(r.GR, 5), abs=0.01)
    assert p["gr_clean"] < p["gr_shale"]


def test_zones_from_tops_clips_and_names_repeats():
    from welllog.gis_package import zones_from_tops
    tops = pd.DataFrame({"surface": ["A", "B", "C", "B"], "md": [900.0, 1010.0, 1050.0, 1080.0],
                         "level": ["formation"] * 4})
    z = zones_from_tops(tops, 1000.0, 1100.0)
    assert list(z) == ["A", "B", "C", "B (2)"]
    assert z["A"] == (1000.0, 1010.0) and z["B (2)"] == (1080.0, 1100.0)


def test_build_package_synthetic(tmp_path):
    gpd = pytest.importorskip("geopandas")
    from welllog.gis_package import build_package
    wells = [w for w, _ in synthetic.field(3)]
    tops = pd.DataFrame({"well_id": [w.well_id for w in wells] * 2,
                         "surface": ["Upper"] * 3 + ["Lower"] * 3, "md": [2000.0] * 3 + [2200.0] * 3})
    out = build_package(wells, tmp_path / "pkg" / "wells.gpkg", true_params(), tops=tops,
                        synthetic=True, sample_every=5)
    gpkg = tmp_path / "pkg" / "wells.gpkg"
    import pyogrio
    assert {l[0] for l in pyogrio.list_layers(gpkg)} == {"wells", "zones", "tops", "log_samples"}
    wl = gpd.read_file(gpkg, layer="wells")
    assert wl.crs.to_epsg() == 4326 and wl.well_id.is_unique and len(wl) == 3
    for name in ("zones", "tops", "log_samples"):   # every child row points at a well
        child = gpd.read_file(gpkg, layer=name)
        assert set(child.well_id) <= set(wl.well_id)
    zones = gpd.read_file(gpkg, layer="zones")
    assert set(zones.zone) == {"Upper", "Lower"}
    w0 = wl.iloc[0]
    assert (tmp_path / "pkg" / w0.las_path).exists() and (tmp_path / "pkg" / w0.log_png).exists()
    # net pay over the zones adds up to the well total
    assert zones.groupby("well_id").net_pay.sum()[w0.well_id] == pytest.approx(w0.net_pay, abs=0.2)


def test_build_package_real_wells_and_map(tmp_path):
    pytest.importorskip("geopandas")
    import json
    from welllog.gis_package import build_package
    from welllog.maps import well_map
    params = Params(**json.loads((REAL / "params.json").read_text()))
    out = build_package([REAL / "25_11-15.las", REAL / "25_10-9.las"], tmp_path / "w.gpkg", params,
                        tops=REAL / "tops.csv", composite_logs=False, sample_every=4)
    wl = out["wells"].set_index("well_id")
    assert wl.loc["25/11-15", "net_pay"] > 30 and wl.loc["25/10-9", "net_pay"] < 5
    heimdal = out["zones"].query("well_id == '25/11-15' and zone == 'Heimdal Fm.'")
    assert heimdal.net_pay.iloc[0] > 30          # Grane's pay is in the Heimdal Formation
    well_map(out["wells"], out["results"], tmp_path / "map.png", tops=out["tops"],
             trajectories=out["trajectories"])
    assert (tmp_path / "map.png").stat().st_size > 10_000


def test_cli_package(tmp_path, capsys):
    pytest.importorskip("geopandas")
    from welllog.cli import main
    for w, _ in synthetic.field(2):
        write_las(w, tmp_path / f"{w.name}.las")
    main(["package", str(tmp_path), "--out", str(tmp_path / "out" / "wells.gpkg"), "--sample-every", "10"])
    assert (tmp_path / "out" / "wells.gpkg").exists() and "log_samples" in capsys.readouterr().out


def test_gr_baselines_must_differ():
    import pytest
    from welllog.petro import Params, interpret
    from welllog.synthetic import make_well
    w, _ = make_well()
    with pytest.raises(ValueError, match="gr_shale"):
        interpret(w.data, Params(gr_clean=50, gr_shale=50))
    with pytest.raises(ValueError, match="percentiles"):
        interpret(w.data.assign(GR=60.0), Params(gr_pct=(5, 95)))


def test_missing_curves_named():
    import pytest
    from welllog.petro import interpret
    from welllog.synthetic import make_well
    w, _ = make_well()
    with pytest.raises(ValueError, match="RHOB"):
        interpret(w.data.drop(columns="RHOB"))
