"""Перевірка генераторів на синтетичній області з двома районами (без мережі)."""
import json

import numpy as np
import pandas as pd
import pytest
from pptx import Presentation

from drought import config
from drought.analysis import apply_verdicts
from drought.presentation import build
from drought.regions import grid_masks, load_region


def _square(x0, y0, x1, y1):
    return {"type": "Polygon", "coordinates": [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]]}


@pytest.fixture()
def region_dir(tmp_path):
    root = tmp_path / "testova_1991-2026"
    b = root / "boundaries"
    b.mkdir(parents=True)
    p1 = {"adm1_srcid": "UA99", "adm1_name1": "Тестова", "adm1_name": "Testova"}
    adm1 = {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": p1,
                                                       "geometry": _square(30, 46, 32, 47)}]}
    feats = []
    for i, (x0, x1, nm) in enumerate([(30, 31, "Західний"), (31, 32, "Східний")], 1):
        feats.append({"type": "Feature", "geometry": _square(x0, 46, x1, 47),
                      "properties": {**p1, "adm2_srcid": f"UA990{i}", "adm2_name1": nm, "adm2_name": nm}})
    (b / "adm1.geojson").write_text(json.dumps(adm1, ensure_ascii=False), encoding="utf-8")
    (b / "adm2.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": feats},
                                               ensure_ascii=False), encoding="utf-8")
    region = load_region(root)
    lat = np.arange(46.98, 46.0, -0.04)
    lon = np.arange(30.02, 32.0, 0.04)
    mask, ids, w = grid_masks(region, lat, lon)
    years = np.arange(1991, 2026)
    rng = np.random.default_rng(0)
    spei = rng.normal(0, 1, (years.size,) + mask.shape).astype("float32")
    dry = [2003, 2007, 2012, 2020, 2024]
    for y in dry:
        spei[list(years).index(y)] -= 1.8
    rows = []
    for i, y in enumerate(years):
        sh = float(np.mean(spei[i][mask] <= -1))
        rows.append({"year": y, "source_main": "TerraClimate", "share_main": sh, "share_early": sh,
                     "share_late": sh, "share_spring": sh if y in (2003, 2020) else 0.1,
                     "share_summer": sh if y in (2007, 2012, 2024) else 0.1,
                     "share_severe": sh / 2, "share_extreme": sh / 4, "spei_mean": float(spei[i][mask].mean()),
                     "p_anom_pct": -40 if y in dry else rng.normal(0, 15), "gtk": 0.5 if y in dry else 0.9,
                     "vhi_mean": 35 if y in dry else 55, "d1_share": sh, "d2_share": sh * 0.8})
    rows.append({"year": 2026, "chirps_share": 0.7, "era5_share": 0.8, "chirps_p_anom_pct": -35.0, "gtk": 0.45})
    df = pd.DataFrame(rows).set_index("year", drop=False)
    df = apply_verdicts(df, set(int(y) for y in years), region)
    res = root / "results"
    res.mkdir()
    df.to_csv(res / "years.csv", index=False)
    np.savez(res / "grids.npz", lat=lat, lon=lon, mask=mask, ids=ids, years=years, spei_main=spei,
             spei_spring=spei, spei_summer=spei, freq_spring=np.where(mask, 20.0, np.nan),
             freq_summer=np.where(mask, 35.0, np.nan))
    s = {"region": {"code": "UA99", "name_uk": "Тестова", "nominative": "Тестова область"},
         "years": [1991, 2026], "norm": [1991, 2020], "tc_last_year": 2025, "assessed_years": 35,
         "drought_years": dry + [2026], "drought_years_main": dry, "severe_rank": dry[::-1],
         "prelim_years": [2026], "first_half": [1991, 2008], "drought_first_half": dry[:2],
         "drought_second_half": dry[2:], "spring_years": [2003, 2020], "summer_years": [2007, 2012, 2024],
         "gtk_norm": 0.8, "gtk_spring_norm": 0.9, "gtk_summer_norm": 0.6, "yields": None,
         "districts": [{"number": 1, "name_uk": "Західний", "drought_years": 5},
                       {"number": 2, "name_uk": "Східний", "drought_years": 3}]}
    (res / "results.json").write_text(json.dumps(s, ensure_ascii=False), encoding="utf-8")
    return root


def test_presentation_has_four_slides_native_charts_and_notes(region_dir, tmp_path):
    path = build(region_dir, tmp_path / "out")
    prs = Presentation(path)
    assert len(prs.slides) == 4
    charts = [sh for sl in prs.slides for sh in sl.shapes if sh.has_chart]
    assert len(charts) == 2                         # слайд 1 і слайд 4 — рідні діаграми
    assert len(charts[0].chart.plots[0].categories) == 36
    for sl in prs.slides:
        assert len(sl.notes_slide.notes_text_frame.text) > 100
    titles = [next(sh.text_frame.text for sh in sl.shapes if sh.name == "Заголовок") for sl in prs.slides]
    assert titles[0].startswith("5 посушливих років із 35")
    assert "Західний" in titles[3]
    pics = [sh for sh in prs.slides[1].shapes if sh.shape_type == 13]
    assert len(pics) == 5                           # карта на кожен посушливий рік
    text = " ".join(sh.text_frame.text for sl in prs.slides for sh in sl.shapes if sh.has_text_frame)
    for bad in ("перевірк", "QC", "manifest", "TODO"):
        assert bad not in text


def test_preliminary_verdict_colored(region_dir):
    df = pd.read_csv(region_dir / "results/years.csv").set_index("year")
    assert df.at[2026, "verdict_key"] == "prelim_drought"
    assert set(df.loc[[2003, 2007, 2012, 2020, 2024], "verdict_key"]) == {"drought"}
    assert config.VERDICT_COLORS["prelim_drought"]


def test_negative_bars_keep_their_color(region_dir, tmp_path):
    """Кожна точка має invertIfNegative=0 у своєму c:dPt, інакше PowerPoint малює від'ємні стовпчики білими."""
    from pptx.oxml.ns import qn
    prs = Presentation(build(region_dir, tmp_path / "out"))
    chart = next(sh for sh in prs.slides[0].shapes if sh.has_chart).chart
    ser = chart.plots[0].series[0]._element
    dpts = ser.findall(qn("c:dPt"))
    assert len(dpts) == 36
    assert all(d.find(qn("c:invertIfNegative")).get("val") == "0" for d in dpts)
    assert len(ser.findall(qn("c:invertIfNegative"))) == 1
