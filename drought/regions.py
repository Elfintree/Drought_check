"""Межі областей і районів (OCHA COD-AB), маски для сіток, українські відмінки."""
from __future__ import annotations

import json
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from shapely.geometry import shape, Point
from shapely.ops import unary_union

from . import config


@dataclass
class District:
    code: str          # КОАТУУ, напр. UA4802
    name_uk: str       # «Баштанський»
    name_en: str
    number: int        # номер на картах (1..n)
    geom: object = field(repr=False)


@dataclass
class Region:
    code: str          # UA48
    name_uk: str       # «Миколаївська»
    name_en: str       # «Mykolaivska»
    geom: object = field(repr=False)
    districts: list[District] = field(default_factory=list)

    @property
    def slug(self) -> str:
        return self.name_en.lower().replace(" ", "-")

    @property
    def bbox(self) -> tuple[float, float, float, float]:
        """(захід, південь, схід, північ) із запасом 0,1°."""
        w, s, e, n = self.geom.bounds
        return (w - 0.1, s - 0.1, e + 0.1, n + 0.1)

    # Назви у відмінках: усі області мають прикметникову назву на -ська/-цька
    @property
    def nominative(self) -> str:
        return f"{self.name_uk} область"

    @property
    def genitive(self) -> str:
        return f"{_adj(self.name_uk, 'ої')} області"

    @property
    def locative(self) -> str:
        return f"{_adj(self.name_uk, 'ій')} області"


def _adj(name: str, ending: str) -> str:
    return name[:-1] + ending if name.endswith("а") else name


def district_genitive_short(name: str) -> str:
    """«Баштанський» -> «Баштанського»."""
    return name[:-2] + "ого" if name.endswith("ий") else name


def _norm(s: str) -> str:
    s = s.lower().replace("’", "'").replace("ʼ", "'").strip()
    for w in (" область", " обл.", " oblast", " region"):
        s = s.replace(w, "")
    return s.strip()


def load_cod_ab(zip_path: Path) -> tuple[dict, dict]:
    with zipfile.ZipFile(zip_path) as z:
        adm1 = json.loads(z.read("ukr_admin1.geojson").decode("utf-8"))
        adm2 = json.loads(z.read("ukr_admin2.geojson").decode("utf-8"))
    return adm1, adm2


def list_regions(adm1: dict) -> list[tuple[str, str, str]]:
    out = []
    for f in adm1["features"]:
        p = f["properties"]
        out.append((p["adm1_srcid"], p["adm1_name1"], p["adm1_name"]))
    return out


def find_region_feature(adm1: dict, query: str) -> dict:
    q = _norm(query)
    exact, partial = [], []
    for f in adm1["features"]:
        p = f["properties"]
        names = [_norm(p["adm1_name1"] or ""), _norm(p["adm1_name"] or ""), p["adm1_srcid"].lower()]
        if q in names:
            exact.append(f)
        elif any(n.startswith(q) for n in names if n) and len(q) >= 4:
            partial.append(f)
    hits = exact or partial
    if len(hits) != 1:
        options = ", ".join(sorted(f["properties"]["adm1_name1"] for f in adm1["features"]))
        raise ValueError(f"Не вдалося однозначно знайти область «{query}». Варіанти: {options}")
    f = hits[0]
    if f["properties"]["adm1_srcid"] in ("UA01", "UA80", "UA85"):
        raise ValueError("Підтримуються 24 області; АР Крим, Київ і Севастополь не обробляються.")
    return f


def region_from_geojson(adm1: dict, adm2: dict, query: str) -> Region:
    f = find_region_feature(adm1, query)
    p = f["properties"]
    reg = Region(code=p["adm1_srcid"], name_uk=p["adm1_name1"], name_en=p["adm1_name"],
                 geom=shape(f["geometry"]))
    ds = [g for g in adm2["features"] if g["properties"]["adm1_srcid"] == reg.code]
    ds.sort(key=lambda g: g["properties"]["adm2_srcid"])
    for i, g in enumerate(ds, 1):
        gp = g["properties"]
        reg.districts.append(District(code=gp["adm2_srcid"], name_uk=gp["adm2_name1"],
                                      name_en=gp["adm2_name"], number=i, geom=shape(g["geometry"])))
    return reg


def region_subset_geojson(adm1: dict, adm2: dict, code: str) -> tuple[dict, dict]:
    a1 = {"type": "FeatureCollection",
          "features": [f for f in adm1["features"] if f["properties"]["adm1_srcid"] == code]}
    a2 = {"type": "FeatureCollection",
          "features": [f for f in adm2["features"] if f["properties"]["adm1_srcid"] == code]}
    return a1, a2


def load_region(region_dir: Path) -> Region:
    b = region_dir / "boundaries"
    adm1 = json.loads((b / "adm1.geojson").read_text(encoding="utf-8"))
    adm2 = json.loads((b / "adm2.geojson").read_text(encoding="utf-8"))
    return region_from_geojson(adm1, adm2, adm1["features"][0]["properties"]["adm1_srcid"])


# --- Маски на регулярних сітках ---------------------------------------------------

def grid_masks(region: Region, lat: np.ndarray, lon: np.ndarray):
    """Повертає (маска області, масив номерів районів 0..n, ваги площі cos(lat)).

    Клітинка належить полігону, якщо її центр усередині (rasterio.features.rasterize).
    """
    from rasterio import features
    from rasterio.transform import from_origin

    lat = np.asarray(lat, float)
    lon = np.asarray(lon, float)
    dy = abs(lat[1] - lat[0]) if lat.size > 1 else 0.01
    dx = abs(lon[1] - lon[0]) if lon.size > 1 else 0.01
    flip = lat[0] < lat[-1]
    lat_sorted = lat[::-1] if flip else lat
    tr = from_origin(lon.min() - dx / 2, lat_sorted[0] + dy / 2, dx, dy)
    shp = (lat.size, lon.size)
    ids = features.rasterize(((d.geom, d.number) for d in region.districts), out_shape=shp,
                             transform=tr, fill=0, dtype="int16")
    reg = features.rasterize([(region.geom, 1)], out_shape=shp, transform=tr, fill=0, dtype="uint8")
    if flip:
        ids, reg = ids[::-1], reg[::-1]
    mask = reg.astype(bool)
    ids = np.where(mask, ids, 0)
    w = np.cos(np.deg2rad(lat))[:, None] * np.ones(shp)
    return mask, ids, w


def era5_points(region: Region, step: float = config.ERA5_GRID_STEP) -> list[dict]:
    """Регулярна сітка точок у межах області + щонайменше одна точка на район."""
    w, s, e, n = region.geom.bounds
    lats = np.arange(np.floor(s / step) * step, n + step, step)
    lons = np.arange(np.floor(w / step) * step, e + step, step)
    pts = []
    for la in lats:
        for lo in lons:
            p = Point(lo, la)
            if region.geom.contains(p):
                pts.append({"lat": round(float(la), 3), "lon": round(float(lo), 3)})
    for d in region.districts:
        if not any(d.geom.contains(Point(p["lon"], p["lat"])) for p in pts):
            rp = d.geom.representative_point()
            pts.append({"lat": round(rp.y / 0.25) * 0.25, "lon": round(rp.x / 0.25) * 0.25})
            # вузол ERA5 0,25°; якщо він випав за межі району — беремо саму точку
            if not d.geom.contains(Point(pts[-1]["lon"], pts[-1]["lat"])):
                pts[-1] = {"lat": round(rp.y, 3), "lon": round(rp.x, 3)}
    for p in pts:
        p["district"] = next((d.number for d in region.districts
                              if d.geom.contains(Point(p["lon"], p["lat"]))), 0)
    return pts


def union_area_km2(geom) -> float:
    """Наближена площа полігону в км² (рівновелика проєкція не потрібна для підписів)."""
    lat0 = geom.centroid.y
    kx = 111.32 * np.cos(np.deg2rad(lat0))
    from shapely.affinity import scale
    return scale(geom, xfact=kx, yfact=110.57, origin=(0, 0)).area


__all__ = ["Region", "District", "region_from_geojson", "load_region", "grid_masks",
           "era5_points", "unary_union"]
