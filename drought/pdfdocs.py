"""PDF з методологією (з чисел того самого розрахунку) і PDF із текстом запитів."""
from __future__ import annotations

import json
import math
from pathlib import Path

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle, Preformatted)

from . import config
from . import texts as T

_FONTS_READY = False


def _register_fonts():
    global _FONTS_READY
    if _FONTS_READY:
        return
    import matplotlib
    win = Path("C:/Windows/Fonts")
    mpl = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
    pairs = [(win / "calibri.ttf", win / "calibrib.ttf", win / "calibrii.ttf"),
             (win / "arial.ttf", win / "arialbd.ttf", win / "ariali.ttf"),
             (mpl / "DejaVuSans.ttf", mpl / "DejaVuSans-Bold.ttf", mpl / "DejaVuSans-Oblique.ttf")]
    for reg, bold, it in pairs:
        if reg.exists() and bold.exists() and it.exists():
            pdfmetrics.registerFont(TTFont("Body", str(reg)))
            pdfmetrics.registerFont(TTFont("Body-Bold", str(bold)))
            pdfmetrics.registerFont(TTFont("Body-Italic", str(it)))
            from reportlab.pdfbase.pdfmetrics import registerFontFamily
            registerFontFamily("Body", normal="Body", bold="Body-Bold", italic="Body-Italic",
                               boldItalic="Body-Bold")
            break
    mono = win / "consola.ttf"
    pdfmetrics.registerFont(TTFont("Mono", str(mono if mono.exists() else mpl / "DejaVuSansMono.ttf")))
    _FONTS_READY = True


def _styles():
    _register_fonts()
    base = ParagraphStyle("b", fontName="Body", fontSize=10, leading=13.5, alignment=TA_LEFT, spaceAfter=5)
    return {
        "body": base,
        "small": ParagraphStyle("s", parent=base, fontSize=8.5, leading=11, textColor=colors.HexColor("#555555")),
        "h1": ParagraphStyle("h1", parent=base, fontName="Body-Bold", fontSize=18, leading=22, spaceAfter=8),
        "h2": ParagraphStyle("h2", parent=base, fontName="Body-Bold", fontSize=13, leading=16, spaceBefore=10,
                             spaceAfter=5, textColor=colors.HexColor("#7A2A14"), keepWithNext=1),
        "bullet": ParagraphStyle("bl", parent=base, spaceAfter=2, leftIndent=10, bulletIndent=0),
        "cell": ParagraphStyle("c", parent=base, fontSize=8, leading=9.5, spaceAfter=0),
        "cellb": ParagraphStyle("cb", parent=base, fontName="Body-Bold", fontSize=8, leading=9.5, spaceAfter=0),
        "mono": ParagraphStyle("m", parent=base, fontName="Mono", fontSize=8.5, leading=11),
    }


def _table(data, col_widths, header_rows=1, zebra=True, font=8):
    st = _styles()
    rows = []
    for i, r in enumerate(data):
        sty = st["cellb"] if i < header_rows else st["cell"]
        rows.append([Paragraph(str(c), sty) if not isinstance(c, Paragraph) else c for c in r])
    t = Table(rows, colWidths=col_widths, repeatRows=header_rows)
    cmds = [("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#C8C2B8")),
            ("BACKGROUND", (0, 0), (-1, header_rows - 1), colors.HexColor("#EFE9E1")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3),
            ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]
    if zebra:
        for i in range(header_rows, len(rows)):
            if (i - header_rows) % 2:
                cmds.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#FAF8F5")))
    t.setStyle(TableStyle(cmds))
    return t


def _f(v, d=2):
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "—"
    return f"{v:.{d}f}".replace(".", ",").replace("-", "−")


def _p(v):
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "—"
    return f"{100 * v:.0f}"


def _footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("Body", 8)
    canvas.setFillColor(colors.HexColor("#777777"))
    canvas.drawRightString(doc.pagesize[0] - 15 * mm, 9 * mm, str(doc.page))
    canvas.drawString(15 * mm, 9 * mm, doc.title)
    canvas.restoreState()


# --- Методологія ---------------------------------------------------------------------------------

def load_claims() -> dict:
    p = config.INPUTS_DIR / "station_claims.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def methodology(root: Path, out_pdf: Path) -> Path:
    root = Path(root)
    s = json.loads((root / "results/results.json").read_text(encoding="utf-8"))
    df = pd.read_csv(root / "results/years.csv")
    man = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    st = _styles()
    reg = s["region"]
    y1, y2 = s["years"]
    n1, n2 = s["norm"]
    title = f"Методологія оцінки посух: {reg['nominative']}, {y1}–{y2}"
    doc = SimpleDocTemplate(str(out_pdf), pagesize=landscape(A4), leftMargin=15 * mm, rightMargin=15 * mm,
                            topMargin=13 * mm, bottomMargin=15 * mm, title=title, author="")
    E = []
    B = lambda t: E.append(Paragraph(t, st["body"]))  # noqa: E731
    H2 = lambda t: E.append(Paragraph(t, st["h2"]))  # noqa: E731

    E.append(Paragraph(title, st["h1"]))
    B(f"Оцінено {s['assessed_years']} сезонів за основним джерелом ({y1}–{s['tc_last_year']})"
      + (f" і попередньо — {T.join_list(s['prelim_years'])}" if s["prelim_years"] else "")
      + f". Кліматична норма — {n1}–{n2}. Площа області поділена на {s['cells']} клітинок сітки ~4 км; "
        f"районів — {len(s['districts'])} (межі 2020 р.). Розрахунок виконано {s['computed_at'][:10]}.")

    # 1. Дані
    H2("1. Дані")
    summ = man.get("summary", {})

    def yrs(src):
        if src == "vhi":
            q = man["files"].get("vhi/vhi_weekly.csv", {}).get("qc", {})
            return f"{q.get('first_year', '—')}–{q.get('last_year', '—')}"
        x = summ.get(src, {})
        return f"{x.get('first_year', '—')}–{x.get('last_year', '—')}" if x else "—"
    rows = [["Джерело", "Що дає", "Деталізація", "Роки в розрахунку", "Роль"],
            ["TerraClimate", "місячні опади, PET (Пенман–Монтейт), Tmax, Tmin", "1/24° (~4 км), місяць",
             yrs("terraclimate"), "основа SPEI, SPI, AI, де Мартонна, карт"],
            ["CHIRPS v3", "місячні опади (супутник + станції)", "0,05° (~5 км), місяць", yrs("chirps"),
             "незалежна перевірка опадів (SPI); попередня оцінка поточного року"],
            ["NOAA STAR VHI", "індекс стану рослин по області, лише рілля", "область, тиждень", yrs("vhi"),
             "незалежна перевірка за станом рослин"],
            ["Copernicus EDO SMIA v3.0.2", "аномалія індексу вологості ґрунту", "1′ (~1,5 км), декада",
             yrs("edo"), "незалежна перевірка за вологістю ґрунту"],
            ["ERA5 (Open-Meteo)", "добові T, опади, ET0 (ФАО-56)",
             f"0,25°, {s['era5_points']} точок у межах області", yrs("era5"),
             "ГТК; попередня оцінка поточного року"],
            ["OCHA COD-AB", "межі області й районів", "векторні полігони", "чинні межі", "маски й номери районів"]]
    E.append(_table(rows, [40 * mm, 70 * mm, 50 * mm, 32 * mm, 75 * mm]))
    B("Кожен файл проходить перевірку: частка клітинок області з валідними значеннями (≥ 95 %, для вологості ґрунту ≥ 90 %), "
      "фізично можливий діапазон, повнота місяців чи декад. Файли, що не пройшли перевірку, у розрахунок не беруться.")

    # 2. Обробка
    H2("2. Просторова обробка")
    B("Клітинка належить області чи району, якщо її центр лежить усередині полігону. Частки площі та середні по області "
      "зважено на косинус широти (площу клітинки). Для ERA5 точки взято з кроком 0,5° у межах області, щонайменше одна на район; "
      "середнє по області — просте середнє точок.")

    # 3. Індекси
    H2("3. Індекси")
    B("<b>SPEI</b> (основний). Водний баланс D = P − PET сумується за сезон квітень–серпень у кожній клітинці. Розподіл D за "
      f"{n1}–{n2} апроксимується узагальненим логістичним розподілом із параметрами за L-моментами (Hosking): "
      "k = −τ₃, α = λ₂·sin(kπ)/(kπ), ξ = λ₁ − α(1/k − π/sin(kπ)); F(x) = 1/(1 + exp(−y)), y = −ln(1 − k(x − ξ)/α)/k. "
      "SPEI = Φ⁻¹(F), обмежено ±3,5. Окремо так само рахуються весна (квітень–червень), літо (липень–серпень) і зсунуті "
      "сезони березень–липень і травень–вересень.")
    B(f"<b>SPI</b>. Сума опадів квітня–серпня, гамма-розподіл (метод максимальної правдоподібності) за {n1}–{n2}, "
      "SPI = Φ⁻¹(F). Рахується за TerraClimate (для таблиць) і за CHIRPS (для підтвердження).")
    B("<b>ГТК Селянинова</b> = ΣR / (0,1·ΣT) за період, коли ковзна п'ятиденна середньодобова температура перевищує +10 °C; "
      "ΣT — сума середньодобових температур понад +10 °C у цьому періоді, ΣR — сума опадів за період. Для весни й літа сума "
      "обмежується місяцями сезону. Шкала: &lt; 0,4 дуже сильна посуха; 0,4–0,7 посушливо; 0,7–1,0 недостатнє зволоження; "
      "1,0–1,3 достатнє; &gt; 1,3 надмірне.")
    B("<b>Індекс аридності</b> AI = P/PET за рік (UNEP): &lt; 0,05 гіпераридний; 0,05–0,20 аридний; 0,20–0,50 напіваридний; "
      "0,50–0,65 сухий субгумідний; &gt; 0,65 гумідний. <b>Індекс де Мартонна</b> I = P/(T + 10), T — середньорічна "
      "температура; I &lt; 20 — посушливо.")

    # 4. Правила
    H2("4. Правила висновків")
    B("Посушлива клітинка — SPEI ≤ −1; сильна посуха — ≤ −1,5; екстремальна — ≤ −2. Посушливий рік (і посушливий район) — "
      "посушливі клітинки займають не менше 50 % площі. Незалежне підтвердження — досить одного з трьох: CHIRPS SPI ≤ −1 на "
      "≥ 50 % площі; середній VHI за тижні 14–35 (квітень–серпень) &lt; 40; середня аномалія вологості ґрунту за 15 декад "
      "квітня–серпня ≤ −1.")
    rows = [["Висновок", "Умова"],
            ["посуха", "SPEI-правило виконано, є хоча б одне підтвердження, зсув сезону висновку не змінює"],
            ["посуха без підтвердження", "SPEI-правило виконано, жодне незалежне джерело посухи не бачить"],
            ["межовий", "висновок для березня–липня або травня–вересня відрізняється від квітня–серпня"],
            ["місцева", "область загалом ні, але хоча б один район має ≥ 50 % посушливої площі"],
            ["попередньо", "року ще немає в TerraClimate: посуха, якщо і CHIRPS SPI, і SPEI за ERA5 (P − ET0) "
                           "дають ≥ 50 % площі; без посухи, якщо обидва ні; не оцінюється, якщо розходяться"]]
    E.append(_table(rows, [50 * mm, 217 * mm]))

    # 5. Кліматична характеристика
    H2("5. Кліматична характеристика області")
    B(f"Норма {n1}–{n2}: річні опади {_f(s['p_year_norm'], 0)} мм, середньорічна температура {_f(s['t_year_norm'], 1)} °C, "
      f"опади квітня–серпня {_f(s['p_season_norm'], 0)} мм. Індекс аридності {_f(s['ai_norm'])} — {s['ai_class']}; "
      f"індекс де Мартонна {_f(s['dm_norm'], 1)} — {s['dm_class']}; ГТК теплого періоду {_f(s['gtk_norm'])}, "
      f"весни {_f(s['gtk_spring_norm'])}, літа {_f(s['gtk_summer_norm'])}.")
    rows = [["№", "Район", "Опади, мм/рік", "T, °C", "AI", "де Мартонн", "ГТК", "Посушливих сезонів",
             "з них весна / літо", "Роки"]]
    for d in s["districts"]:
        rows.append([d["number"], d["name_uk"], _f(d["p_year_norm"], 0), _f(d["t_year_norm"], 1), _f(d["ai_norm"]),
                     _f(d["dm_norm"], 1), _f(d["gtk_norm"]), d["drought_years"],
                     f"{d['spring_years']} / {d['summer_years']}", ", ".join(map(str, d["drought_years_list"])) or "—"])
    E.append(_table(rows, [8 * mm, 32 * mm, 22 * mm, 14 * mm, 14 * mm, 20 * mm, 14 * mm, 24 * mm, 24 * mm, 95 * mm]))

    # 6. Таблиця по роках
    E.append(PageBreak())
    H2("6. Результати по роках")
    B("P% — відхилення опадів квітня–серпня від норми; частки площі — у відсотках; SPI — середнє по області; "
      "SMA — аномалія вологості ґрунту; ГТК — за весь теплий період. Прочерк — даних немає.")
    hdr = ["Рік", "P%", "SPEI сер.", "SPEI ≤−1", "≤−1,5", "≤−2", "бер–лип ≤−1", "тра–вер ≤−1", "весна ≤−1",
           "літо ≤−1", "SPI TC", "CHIRPS SPI ≤−1", "VHI", "SMA", "ГТК", "AI", "де Мартонн", "Висновок",
           "Підтвердження"]
    rows = [hdr]
    for _, r in df.iterrows():
        g = r.get
        p_anom = g("p_anom_pct") if pd.notna(g("p_anom_pct")) else g("chirps_p_anom_pct")
        rows.append([int(r["year"]), _f(p_anom, 0), _f(g("spei_mean")), _p(g("share_main")), _p(g("share_severe")),
                     _p(g("share_extreme")), _p(g("share_early")), _p(g("share_late")), _p(g("share_spring")),
                     _p(g("share_summer")), _f(g("spi_tc_mean")), _p(g("chirps_share")), _f(g("vhi_mean"), 0),
                     _f(g("sma_mean")), _f(g("gtk")), _f(g("ai")), _f(g("de_martonne"), 1), r["verdict"],
                     r["confirmed_by"] if isinstance(r["confirmed_by"], str) else ""])
    E.append(_table(rows, [10 * mm, 10 * mm, 13 * mm, 13 * mm, 11 * mm, 10 * mm, 15 * mm, 15 * mm, 13 * mm,
                           12 * mm, 12 * mm, 15 * mm, 10 * mm, 12 * mm, 11 * mm, 11 * mm, 14 * mm, 30 * mm, 22 * mm]))
    if s["prelim_years"]:
        B("Для попередніх років: " + "; ".join(
            f"{y} — CHIRPS SPI ≤ −1 на {_p(_row(df, y, 'chirps_share'))} % площі, SPEI за ERA5 ≤ −1 у "
            f"{_p(_row(df, y, 'era5_share'))} % точок" for y in s["prelim_years"]) + ".")

    # 7. Поточне літо
    E.extend(_summer_check(s, df, st))

    # 8. Обмеження
    H2("8. Обмеження даних")
    lim = [
        f"TerraClimate публікується з затримкою; останній доступний рік — {s['tc_last_year']}. "
        "Новіші роки оцінюються попередньо за CHIRPS і ERA5, які мають власні похибки.",
        "TerraClimate — інтерполяція станцій і реаналізу з прив'язкою до кліматології WorldClim; у роки з рідкою мережею станцій "
        "(зокрема після 2022 р. в зоні бойових дій) значення ближчі до реаналізу, ніж до фактичних спостережень.",
        "Опади ERA5 тісно пов'язані з TerraClimate, тому ERA5 не використовується як незалежне підтвердження.",
        "Сітка ~4 км згладжує локальні зливи та градові осередки; для окремого поля висновок може відрізнятися.",
        "NOAA VHI — середнє по всій області (лише рілля), без поділу на райони; на нього впливають строки сівби, "
        "структура посівів і пожежі. У 1994–1995 рр. є пропуски через зміну супутника.",
        "Аномалія вологості ґрунту Copernicus EDO є лише з 1995 р. і рахується від власної бази 1995–2024, а не від норми 1991–2020. "
        "Це модельний продукт (LISFLOOD), а не прямі вимірювання.",
        "CHIRPS v3 на території України спирається на невелику кількість станцій; у роки з малою кількістю станцій оцінка ближча "
        "до супутникової.",
        "ГТК за ERA5 рахується в точках сітки 0,25° — це не дані метеостанцій, і значення можуть відрізнятися від "
        "агрометеорологічних бюлетенів.",
        "Межі районів — станом на 2020 р.; для років до реформи дані перераховано в нові межі.",
        f"Норма {n1}–{n2} відображає клімат, що вже змінився; потепління робить посушливі значення SPEI частішими, "
        "ніж передбачає норма.",
    ]
    lim.insert(6, _chirps_disagreement(df))
    lim.insert(7, _confirmation_stats(df))
    for x in lim:
        if x:
            E.append(Paragraph(x, st["bullet"], bulletText="•"))
    doc.build(E, onFirstPage=_footer, onLaterPages=_footer)
    return out_pdf


def _chirps_disagreement(df) -> str:
    """Роки, коли опади сезону за CHIRPS і TerraClimate розходяться більш ніж на 25 відсоткових пунктів."""
    if "chirps_p_anom_pct" not in df or "p_anom_pct" not in df:
        return ""
    d = df.dropna(subset=["chirps_p_anom_pct", "p_anom_pct"])
    if d.empty:
        return ""
    diff = d["chirps_p_anom_pct"] - d["p_anom_pct"]
    big = d[diff.abs() > 25]
    r = d["chirps_p_anom_pct"].corr(d["p_anom_pct"])
    how = "добре" if r >= 0.9 else "помірно" if r >= 0.6 else "слабко"
    txt = f"Опади сезону за CHIRPS v3 і TerraClimate узгоджуються {how} (кореляція відхилень {_f(r)}). "
    if len(big):
        items = ", ".join(f"{int(y)} ({_f(a, 0)} % проти {_f(b, 0)} %)" for y, a, b in
                          zip(big["year"], big["chirps_p_anom_pct"], big["p_anom_pct"]))
        txt += ("Розбіжність понад 25 відсоткових пунктів (CHIRPS проти TerraClimate): " + items +
                ". У ці роки підтвердження за CHIRPS ненадійне, тому важать стан рослин і вологість ґрунту.")
    return txt


def _confirmation_stats(df) -> str:
    d = df[df["verdict_key"].isin(["drought", "unconfirmed"])]
    if d.empty:
        return ""
    cb = d["confirmed_by"].fillna("").astype(str)
    parts = [f"{name} — {int(cb.str.contains(key).sum())}" for name, key in
             (("CHIRPS", "CHIRPS"), ("VHI", "VHI"), ("вологість ґрунту", "ґрунт"))]
    return (f"Із {len(d)} посушливих за SPEI років незалежні джерела підтвердили: " + ", ".join(parts) +
            ". Пороги підтвердження жорсткіші за SPEI-правило, тому частина посух лишається «без підтвердження».")


def _row(df, y, col):
    r = df[df["year"] == y]
    return float(r[col].iloc[0]) if len(r) and col in r and pd.notna(r[col].iloc[0]) else float("nan")


def _summer_check(s, df, st):
    """Порівняння опадів червня–серпня останнього року з нормою; і з оперативною оцінкою, якщо її внесено."""
    out = []
    claims = load_claims().get(s["region"]["code"])
    years = [y for y in df["year"] if pd.notna(_row(df, y, "chirps_jja_pct")) or pd.notna(_row(df, y, "era5_jja_pct"))]
    if not years:
        return out
    y = int(claims["year"]) if claims and claims["year"] in years else int(max(years))
    out.append(Paragraph(f"7. Літо {y}: опади червня–серпня відносно норми", st["h2"]))
    rows = [["Джерело", "Середнє по області, % норми", "Діапазон по районах, %", "Діапазон по клітинках (10–90 перцентиль), %"],
            ["CHIRPS v3", _f(_row(df, y, "chirps_jja_pct"), 0),
             f"{_f(_row(df, y, 'chirps_jja_pct_min'), 0)}–{_f(_row(df, y, 'chirps_jja_pct_max'), 0)}",
             f"{_f(_row(df, y, 'chirps_jja_cell_p10'), 0)}–{_f(_row(df, y, 'chirps_jja_cell_p90'), 0)}"],
            ["ERA5", _f(_row(df, y, "era5_jja_pct"), 0),
             "—", f"{_f(_row(df, y, 'era5_jja_pct_min'), 0)}–{_f(_row(df, y, 'era5_jja_pct_max'), 0)} (усі точки)"]]
    out.append(_table(rows, [40 * mm, 60 * mm, 60 * mm, 80 * mm]))
    if claims and claims["year"] == y:
        lo, hi = claims["pct_range"]
        c = _row(df, y, "chirps_jja_pct")
        e = _row(df, y, "era5_jja_pct")
        clo, chi = _row(df, y, "chirps_jja_pct_min"), _row(df, y, "chirps_jja_pct_max")

        def judge(v):
            if math.isnan(v):
                return "немає даних"
            if lo - 10 <= v <= hi + 10:
                return "узгоджується"
            return "дає більше опадів" if v > hi else "дає менше опадів"
        out.append(Paragraph(
            f"{claims['source']}: {claims['text']} За CHIRPS середнє по області — {_f(c, 0)} % норми "
            f"(райони {_f(clo, 0)}–{_f(chi, 0)} %), {judge(c)}; за ERA5 — {_f(e, 0)} %, {judge(e)}. "
            "Оперативні дані Укргідрометцентру — станційні, норма в них може бути іншою (1961–1990 або 1991–2020), "
            "тому розбіжність у межах 10 відсоткових пунктів вважається узгодженням.", st["body"]))
        k = df[df["year"] == y]["verdict"]
        if len(k):
            out.append(Paragraph(f"Висновок про сезон квітень–серпень {y}: «{k.iloc[0]}».", st["body"]))
    return out


# --- PDF промптів -----------------------------------------------------------------------------

def prompts_pdf(out_pdf: Path, prompts_dir: Path = config.PROMPTS_DIR) -> Path:
    st = _styles()
    files = sorted(prompts_dir.glob("*.md"))
    doc = SimpleDocTemplate(str(out_pdf), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=15 * mm, bottomMargin=15 * mm, title="Текст запитів", author="")
    E = [Paragraph("Текст запитів", st["h1"])]
    for i, f in enumerate(files, 1):
        E.append(Paragraph(f"Запит {i}", st["h2"]))
        for block in f.read_text(encoding="utf-8").split("\n\n"):
            E.extend(_md_block(block, st))
    doc.build(E, onFirstPage=_footer, onLaterPages=_footer)
    return out_pdf


def _esc(t: str) -> str:
    import re
    t = t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"`(.+?)`", r"<font face='Mono'>\1</font>", t)
    return t


def _md_block(block: str, st) -> list:
    out = []
    lines = block.strip("\n").split("\n")
    for ln in lines:
        if not ln.strip():
            continue
        s = ln.rstrip()
        if s.startswith("# "):
            out.append(Paragraph(_esc(s[2:]), ParagraphStyle("x", parent=st["h2"], fontSize=14)))
        elif s.startswith("## "):
            out.append(Paragraph(_esc(s[3:]), ParagraphStyle("y", parent=st["h2"], fontSize=12,
                                                            textColor=colors.black)))
        else:
            indent = (len(s) - len(s.lstrip())) // 2
            body = s.strip()
            bullet = None
            if body.startswith("- "):
                bullet, body = "•", body[2:]
            elif body[:3].rstrip(".").isdigit() and ". " in body[:4]:
                bullet, body = body.split(". ", 1)[0] + ".", body.split(". ", 1)[1]
            sty = ParagraphStyle("li", parent=st["body"], leftIndent=12 * (indent + (1 if bullet else 0)),
                                 bulletIndent=12 * indent, spaceAfter=2)
            out.append(Paragraph(_esc(body), sty, bulletText=bullet))
    out.append(Spacer(1, 4))
    return out
