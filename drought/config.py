"""Сталі параметри методики, адреси джерел і довідник областей."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
CACHE_DIR = DATA_DIR / "_cache"
OUTPUT_DIR = ROOT / "output"
INPUTS_DIR = ROOT / "inputs"
PROMPTS_DIR = ROOT / "prompts"

# --- Методика -----------------------------------------------------------------
NORM_START, NORM_END = 1991, 2020          # стандартний кліматичний період
SEASONS = {                                 # місяці включно
    "main": (4, 8),     # квітень–серпень, основний сезон
    "spring": (4, 6),   # квітень–червень: пшениця, ячмінь, ріпак
    "summer": (7, 8),   # липень–серпень: соняшник, кукурудза
    "early": (3, 7),    # сезон, зсунутий на місяць раніше
    "late": (5, 9),     # сезон, зсунутий на місяць пізніше
}
MONTHS_NEEDED = (3, 4, 5, 6, 7, 8, 9)       # покриває всі сезони
DRY_CELL = -1.0            # SPEI/SPI ≤ −1 — посушлива клітинка
SEVERE = -1.5
EXTREME = -2.0
AREA_SHARE = 0.5           # частка площі для посушливого року / району
VHI_DRY = 40.0             # середній VHI за сезон < 40
SMA_DRY = -1.0             # середня аномалія вологості ґрунту ≤ −1
GTK_T_BASE = 10.0          # поріг активних температур для ГТК

VERDICTS = {
    "drought": "посуха",
    "unconfirmed": "посуха без підтвердження",
    "borderline": "межовий",
    "local": "місцева",
    "none": "без посухи",
    "prelim_drought": "попередньо: посуха",
    "prelim_none": "попередньо: без посухи",
    "not_assessed": "не оцінюється",
}
# Кольори висновків (без #): від найтривожнішого до спокійного
VERDICT_COLORS = {
    "drought": "B23A1E",
    "unconfirmed": "E07B39",
    "borderline": "D9B44A",
    "local": "9C8A6B",
    "none": "8FB39A",
    "prelim_drought": "7A3E9D",
    "prelim_none": "B9A7CC",
    "not_assessed": "BFBFBF",
}

CROPS_SPRING = "пшениця, ячмінь, ріпак"
CROPS_SUMMER = "соняшник, кукурудза"

# --- Джерела ------------------------------------------------------------------
COD_AB_URL = ("https://data.humdata.org/dataset/d23f529f-31e4-4021-a65b-13987e5cfb42/"
              "resource/e65466f4-bdc6-4b11-b62f-23458aacf3c3/download/ukr_admin_boundaries.geojson.zip")
COD_AB_PAGE = "https://data.humdata.org/dataset/cod-ab-ukr"
TERRACLIMATE_NCSS = ("http://thredds.northwestknowledge.net:8080/thredds/ncss/"
                     "TERRACLIMATE_ALL/data/TerraClimate_{var}_{year}.nc")
TERRACLIMATE_VARS = ("ppt", "pet", "tmax", "tmin")
CHIRPS_COG = "https://data.chc.ucsb.edu/products/CHIRPS/v3.0/monthly/global/cogs/chirps-v3.0.{year}.{month:02d}.cog"
CHIRPS_FIRST_YEAR = 1981
VHI_URL = ("https://www.star.nesdis.noaa.gov/smcd/emb/vci/VH/get_TS_admin.php"
           "?country=UKR&provinceID={pid}&year1={y1}&year2={y2}&type=Mean")
EDO_SMA_URL = ("https://drought.emergency.copernicus.eu/data/Drought_Observatories_datasets/"
               "EDO_Soil_Moisture_Index_Anomaly/ver3-0-2/smian_m_eul_{year}0101_{year}{end}_t.nc")
EDO_LIST_URL = ("https://drought.emergency.copernicus.eu/data/Drought_Observatories_datasets/"
                "EDO_Soil_Moisture_Index_Anomaly/ver3-0-2/")
EDO_FIRST_YEAR = 1995
OPEN_METEO_URL = "https://archive-api.open-meteo.com/v1/archive"
ERA5_GRID_STEP = 0.5       # крок сітки точок ERA5, градуси

# КОАТУУ-код області -> номер провінції NOAA STAR VH (звірено із заголовками відповіді)
NOAA_PROVINCE = {
    "UA71": 1, "UA74": 2, "UA73": 3, "UA01": 4, "UA12": 5, "UA14": 6, "UA26": 7,
    "UA63": 8, "UA65": 9, "UA68": 10, "UA32": 11, "UA80": 12, "UA35": 13, "UA44": 14,
    "UA46": 15, "UA48": 16, "UA51": 17, "UA53": 18, "UA56": 19, "UA85": 20, "UA59": 21,
    "UA61": 22, "UA21": 23, "UA05": 24, "UA07": 25, "UA23": 26, "UA18": 27,
}
NOAA_NAME_HINT = {  # перші літери англійської назви в заголовку NOAA
    "UA71": "Cherkasy", "UA74": "Chernihiv", "UA73": "Chernivtsi", "UA01": "Crimea",
    "UA12": "Dnipropetrovs", "UA14": "Donets", "UA26": "Ivano", "UA63": "Kharkiv",
    "UA65": "Kherson", "UA68": "Khmel", "UA32": "Kiev", "UA80": "Kiev City",
    "UA35": "Kirovohrad", "UA44": "Luhans", "UA46": "L'viv", "UA48": "Mykolay",
    "UA51": "Odessa", "UA53": "Poltava", "UA56": "Rivne", "UA85": "Sevastopol",
    "UA59": "Sumy", "UA61": "Ternopil", "UA21": "Transcarpathia", "UA05": "Vinnyts",
    "UA07": "Volyn", "UA23": "Zaporizh", "UA18": "Zhytomyr",
}
