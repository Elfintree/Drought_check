"""Генератор презентації (4 слайди, рідні діаграми PowerPoint, нотатки доповідача)."""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
from lxml import etree
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_TICK_LABEL_POSITION, XL_LEGEND_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

from . import config, maps, texts
from .regions import load_region

FONT = "Calibri"
INK = "2B2620"        # основний текст
MUTED = "6B635A"      # другорядний текст
GRID = "E3DED6"
ACCENT = "B23A1E"     # теракота — колір посухи
SOIL = "5C4632"
CARD = "F4F1EC"
W, H = 13.333, 7.5
MARGIN = 0.55


def rgb(h: str) -> RGBColor:
    return RGBColor.from_string(h)


# --- Примітиви ---------------------------------------------------------------------------

def add_text(slide, x, y, w, h, runs, size=16, color=INK, bold=False, align=PP_ALIGN.LEFT,
             anchor=MSO_ANCHOR.TOP, name=None, line_spacing=None, wrap=True):
    """runs: рядок або список абзаців; абзац — рядок або список (текст, {опції})."""
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    if name:
        tb.name = name
    tf = tb.text_frame
    tf.word_wrap = wrap
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    paras = runs if isinstance(runs, list) else [runs]
    for i, para in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        if line_spacing:
            p.line_spacing = line_spacing
        items = para if isinstance(para, list) else [(para, {})]
        for text, opt in items:
            r = p.add_run()
            r.text = text
            f = r.font
            f.name = FONT
            f.size = Pt(opt.get("size", size))
            f.bold = opt.get("bold", bold)
            f.italic = opt.get("italic", False)
            f.color.rgb = rgb(opt.get("color", color))
        if isinstance(para, list) and para and "space_after" in para[0][1]:
            p.space_after = Pt(para[0][1]["space_after"])
    return tb


def add_box(slide, x, y, w, h, fill, shape=MSO_SHAPE.RECTANGLE, line=None, name=None):
    s = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    s.fill.solid()
    s.fill.fore_color.rgb = rgb(fill)
    if line:
        s.line.color.rgb = rgb(line)
        s.line.width = Pt(0.75)
    else:
        s.line.fill.background()
    s.shadow.inherit = False
    if name:
        s.name = name
    return s


def header(slide, kicker: str, title: str, subtitle: str | None = None):
    k = add_box(slide, MARGIN, 0.42, 0.35 + 0.12 * len(kicker), 0.32, ACCENT,
                MSO_SHAPE.ROUNDED_RECTANGLE, name="Мітка розділу")
    k.adjustments[0] = 0.5
    tf = k.text_frame
    tf.word_wrap = False
    tf.margin_left = tf.margin_right = Inches(0.05)
    tf.margin_top = tf.margin_bottom = 0
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    r = p.add_run()
    r.text = kicker
    r.font.name, r.font.size, r.font.bold = FONT, Pt(12), True
    r.font.color.rgb = rgb("FFFFFF")
    size = 30 if len(title) <= 62 else 27 if len(title) <= 70 else 24
    add_text(slide, MARGIN, 0.86, W - 2 * MARGIN, 0.62, title, size=size, bold=True, name="Заголовок",
             anchor=MSO_ANCHOR.TOP)
    if subtitle:
        add_text(slide, MARGIN, 1.5, W - 2 * MARGIN, 0.4, subtitle, size=16, color=MUTED, name="Підзаголовок")


def footer(slide, text: str, page: int):
    add_text(slide, MARGIN, H - 0.42, W - 2 * MARGIN - 0.6, 0.25, text, size=10, color=MUTED, name="Джерела")
    add_text(slide, W - MARGIN - 0.5, H - 0.42, 0.5, 0.25, str(page), size=10, color=MUTED,
             align=PP_ALIGN.RIGHT, name="Номер слайда")


def legend_row(slide, x, y, items, size=12, sw=0.2, gap=0.3, max_w=None, char_w=0.088):
    """Горизонтальна легенда з кольорових квадратиків. items: [(hex, підпис)]."""
    cx, cy = x, y
    for color, label in items:
        lw = sw + 0.08 + char_w * len(label) * size / 12
        if max_w and cx + lw > x + max_w:
            cx, cy = x, cy + 0.32
        add_box(slide, cx, cy + 0.02, sw, sw, color, name=f"Легенда: {label}")
        add_text(slide, cx + sw + 0.08, cy - 0.02, lw - sw, 0.28, label, size=size, color=INK, wrap=False)
        cx += lw + gap
    return cy + 0.32


def legend_col(slide, x, y, items, size=12, sw=0.22, step=0.34, w=2.6):
    for i, (color, label) in enumerate(items):
        add_box(slide, x, y + i * step + 0.03, sw, sw, color, name=f"Легенда: {label}")
        add_text(slide, x + sw + 0.1, y + i * step, w - sw - 0.1, 0.3, label, size=size)
    return y + len(items) * step


def _axis_font(axis, size=11, color=MUTED):
    axis.tick_labels.font.size = Pt(size)
    axis.tick_labels.font.name = FONT
    axis.tick_labels.font.color.rgb = rgb(color)


def _rotate_cat_labels(axis, deg=-90):
    txPr = axis._element.get_or_add_txPr()
    txPr.find(qn("a:bodyPr")).set("rot", str(int(deg * 60000)))
    txPr.find(qn("a:bodyPr")).set("vert", "horz")


def _no_invert(point):
    """Без цього PowerPoint зафарбовує від'ємні стовпчики білим."""
    dPt = point._ser.get_or_add_dPt_for_point(point._idx)
    inv = dPt.find(qn("c:invertIfNegative"))
    if inv is None:
        inv = etree.SubElement(dPt, qn("c:invertIfNegative"))
        idx = dPt.find(qn("c:idx"))
        idx.addnext(inv)
    inv.set("val", "0")


def _no_line(axis):
    axis.format.line.fill.background()


# --- Слайди -----------------------------------------------------------------------------------

def slide_when(prs, s, df, sources_line):
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    header(sl, "КОЛИ", texts.slide1_title(s), texts.slide1_subtitle(s, df))

    years = [int(y) for y in df.index]
    vals, colors, labels = [], [], []
    for y in years:
        k = df.at[y, "verdict_key"]
        v = df.at[y, "p_anom_pct"] if "p_anom_pct" in df and np.isfinite(df.at[y, "p_anom_pct"]) \
            else df.at[y, "chirps_p_anom_pct"] if "chirps_p_anom_pct" in df else np.nan
        vals.append(round(float(v), 1) if np.isfinite(v) else None)
        colors.append(config.VERDICT_COLORS[k])
        labels.append(k in ("drought", "unconfirmed", "prelim_drought"))
    cd = CategoryChartData(number_format='0" %"')
    cd.categories = [str(y) for y in years]
    cd.add_series("Опади квітня–серпня, відхилення від норми", vals)
    gx, gy, gw, gh = MARGIN, 2.05, W - 2 * MARGIN, 4.3
    gf = sl.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(gx), Inches(gy), Inches(gw), Inches(gh), cd)
    gf.name = "Опади сезону по роках"
    ch = gf.chart
    ch.has_legend = False
    ch.has_title = False
    ch.font.name = FONT
    ch.font.size = Pt(11)
    plot = ch.plots[0]
    plot.gap_width = 35
    ser = plot.series[0]
    ser.invert_if_negative = False
    for i, (c, lab) in enumerate(zip(colors, labels)):
        pt = ser.points[i]
        pt.format.fill.solid()
        pt.format.fill.fore_color.rgb = rgb(c)
        pt.format.line.fill.background()
        _no_invert(pt)
        if lab and vals[i] is not None:
            dl = pt.data_label
            dl.has_text_frame = True
            dl.text_frame.text = texts.pct(vals[i], signed=True).replace(" %", "")
            dl.position = XL_LABEL_POSITION.OUTSIDE_END
            r = dl.text_frame.paragraphs[0].runs[0]
            r.font.size, r.font.bold, r.font.name = Pt(10), True, FONT
            r.font.color.rgb = rgb(INK)
    va = ch.value_axis
    va.has_major_gridlines = True
    va.major_gridlines.format.line.color.rgb = rgb(GRID)
    va.major_gridlines.format.line.width = Pt(0.75)
    _no_line(va)
    _axis_font(va)
    va.tick_labels.number_format = '0" %"'
    va.tick_labels.number_format_is_linked = False
    va.has_title = True
    va.axis_title.text_frame.text = "відхилення опадів від норми"
    tr = va.axis_title.text_frame.paragraphs[0].runs[0]
    tr.font.size, tr.font.bold, tr.font.name = Pt(11), False, FONT
    tr.font.color.rgb = rgb(MUTED)
    ca = ch.category_axis
    ca.tick_label_position = XL_TICK_LABEL_POSITION.LOW
    ca.format.line.color.rgb = rgb("B8B0A4")
    ca.has_major_gridlines = False
    _axis_font(ca, 10)
    _rotate_cat_labels(ca)

    present = [k for k in config.VERDICT_COLORS if k in set(df["verdict_key"])]
    order = ["drought", "unconfirmed", "borderline", "local", "none", "prelim_drought", "prelim_none",
             "not_assessed"]
    items = [(config.VERDICT_COLORS[k], config.VERDICTS[k]) for k in order if k in present]
    legend_row(sl, MARGIN + 0.1, 6.5, items, size=12, max_w=W - 2 * MARGIN)
    footer(sl, sources_line, 1)
    sl.notes_slide.notes_text_frame.text = notes_when(s, df)
    return sl


def _grid_dims(n):
    if n <= 4:
        return 1, max(n, 1)
    if n <= 8:
        return 2, math.ceil(n / 2)
    if n <= 10:
        return 2, 5
    return 2, 6


def pick_map_years(s, df, max_maps=12):
    yrs = list(s["drought_years_main"])
    title_mode = "drought"
    if not yrs:   # посух немає — показуємо найсухіші сезони
        tc = df[df["source_main"] == "TerraClimate"] if "source_main" in df else df
        yrs = list(tc.sort_values("spei_mean").index[:4])
        title_mode = "driest"
    if len(yrs) > max_maps:
        yrs = sorted(yrs, key=lambda y: -df.at[y, "share_main"])[:max_maps]
    return sorted(int(y) for y in yrs), title_mode


def slide_where(prs, s, df, region, grids, tmp: Path, sources_line):
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    yrs, mode = pick_map_years(s, df)
    shares = [float(df.at[y, "share_main"]) for y in yrs]
    title = texts.slide2_title(s, shares) if mode == "drought" else texts.slide2_title(s, [])
    sub = ("Коричневим — місця, де сезон квітень–серпень був посушливим (SPEI ≤ −1); "
           "під картою — частка площі під посухою та ГТК")
    header(sl, "ДЕ", title, sub)

    rows, cols = _grid_dims(len(yrs))
    gx, gy, gw = MARGIN, 2.05, 9.55
    gh = 4.85
    cell_w = gw / cols
    label_h = 0.6
    cell_h = gh / rows
    ar = maps.aspect_ratio(region)
    img_w = min(cell_w - 0.15, (cell_h - label_h - 0.08) / ar)
    img_h = img_w * ar
    ys = list(grids["years"])
    for i, y in enumerate(yrs):
        r, c = divmod(i, cols)
        x0 = gx + c * cell_w
        y0 = gy + r * cell_h
        png = maps.spei_map(tmp / f"spei_{y}.png", region, grids["lat"], grids["lon"],
                            grids["spei_main"][ys.index(y)], grids["mask"], width_in=img_w,
                            fs=7 if cols >= 5 else 8)
        pic = sl.shapes.add_picture(str(png), Inches(x0 + (cell_w - img_w) / 2), Inches(y0),
                                    Inches(img_w), Inches(img_h))
        pic.name = f"Карта {y}"
        g = df.at[y, "gtk"] if "gtk" in df else np.nan
        add_text(sl, x0, y0 + img_h + 0.04, cell_w, 0.3, [[(str(y), {"bold": True, "size": 15})]],
                 align=PP_ALIGN.CENTER)
        add_text(sl, x0, y0 + img_h + 0.32, cell_w, 0.26,
                 f"{100 * df.at[y, 'share_main']:.0f} % площі · ГТК {texts.num(g, 2)}", size=12, color=MUTED,
                 align=PP_ALIGN.CENTER)

    px = gx + gw + 0.3
    add_text(sl, px, gy, W - MARGIN - px, 0.3, "Сила посухи (SPEI)", size=14, bold=True)
    yb = legend_col(sl, px, gy + 0.4, maps.spei_legend(), size=12, w=W - MARGIN - px)
    add_text(sl, px, yb + 0.25, W - MARGIN - px, 0.3, "Райони", size=14, bold=True)
    add_text(sl, px, yb + 0.62, W - MARGIN - px, 2.5,
             [[(f"{d['number']}  ", {"bold": True}), (d["name_uk"], {})] for d in s["districts"]],
             size=13, line_spacing=1.1)
    footer(sl, sources_line, 2)
    sl.notes_slide.notes_text_frame.text = notes_where(s, df, yrs, mode)
    return sl


def slide_season(prs, s, df, region, grids, tmp: Path, sources_line):
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    N = s["assessed_years"]
    header(sl, "У ЯКУ ПОРУ", texts.slide3_title(s),
           f"Як часто в кожному місці була посуха (SPEI ≤ −1), {s['years'][0]}–{min(s['years'][1], s['tc_last_year'])}")
    ar = maps.aspect_ratio(region)
    col_w = 4.35
    img_w = min(col_w, 3.05 / ar)
    img_h = img_w * ar
    blocks = [
        ("spring", "Весна · квітень–червень", config.CROPS_SPRING, grids["freq_spring"], s["spring_years"],
         s.get("gtk_spring_norm")),
        ("summer", "Літо · липень–серпень", config.CROPS_SUMMER, grids["freq_summer"], s["summer_years"],
         s.get("gtk_summer_norm")),
    ]
    for i, (key, head, crops, freq, yrs, g) in enumerate(blocks):
        x0 = MARGIN + i * (col_w + 0.35)
        add_text(sl, x0, 2.05, col_w, 0.32, head, size=17, bold=True)
        add_text(sl, x0, 2.38, col_w, 0.28, crops, size=13, color=MUTED)
        png = maps.freq_map(tmp / f"freq_{key}.png", region, grids["lat"], grids["lon"], freq,
                            grids["mask"], width_in=img_w)
        pic = sl.shapes.add_picture(str(png), Inches(x0 + (col_w - img_w) / 2), Inches(2.75),
                                    Inches(img_w), Inches(img_h))
        pic.name = f"Карта: {head}"
        ytxt = texts.join_list(yrs) if yrs else "не було"
        add_text(sl, x0, 2.85 + img_h, col_w, 0.9,
                 [[(f"{len(yrs)} {texts.years_word(len(yrs))} із {N} ", {"bold": True}),
                   ("посуха на більшій частині області: ", {}), (ytxt, {})],
                  [("Середній ГТК сезону: ", {"color": MUTED}),
                   (f"{texts.num(g, 2)} — {_gtk_word(g)}", {"color": MUTED})]],
                 size=12)
    # Права колонка: легенда і висновок
    px = MARGIN + 2 * (col_w + 0.35)
    pw = W - MARGIN - px
    add_text(sl, px, 2.05, pw, 0.3, "Частка років із посухою", size=14, bold=True)
    yb = legend_col(sl, px, 2.45, maps.freq_legend(), size=12, step=0.31, w=pw)
    both = sorted(set(s["spring_years"]) & set(s["summer_years"]))
    card_y = yb + 0.25
    card_h = 1.05 + (0.75 if both else 0)
    card = add_box(sl, px, card_y, pw, card_h, CARD, MSO_SHAPE.ROUNDED_RECTANGLE, name="Висновок")
    card.adjustments[0] = 0.08
    hard = texts.season_balance(s)
    if hard == "summer":
        msg = f"Найважче — {config.CROPS_SUMMER}: літо сухе в {len(s['summer_years'])} роках"
    elif hard == "spring":
        msg = f"Найважче — {config.CROPS_SPRING}: весна суха в {len(s['spring_years'])} роках"
    else:
        msg = "Ризик для озимих і пізніх ярих приблизно однаковий"
    paras = [[(msg, {"bold": True, "size": 13})]]
    if both:
        paras.append([(f"Обидва сезони поспіль: {texts.join_list(both)} — ", {"size": 12}),
                      ("страждали всі культури", {"size": 12})])
    add_text(sl, px + 0.18, card_y + 0.15, pw - 0.36, card_h - 0.3, paras, size=12)
    footer(sl, sources_line, 3)
    sl.notes_slide.notes_text_frame.text = notes_season(s)
    return sl


def _gtk_word(g):
    from .indices import gtk_class
    return gtk_class(g) if g is not None and np.isfinite(g) else "—"


def slide_advice(prs, s, df, sources_line):
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    header(sl, "ЩО ВРАХУВАТИ", texts.slide4_title(s))
    cx, cy, cw, chh = MARGIN, 1.75, 5.6, 4.9
    y = s.get("yields")
    if y and y["crops"]:
        cd = CategoryChartData(number_format="0.0")
        cd.categories = [c["crop"] for c in y["crops"]]
        cd.add_series("Посушливі роки", [round(c["dry"], 1) for c in y["crops"]])
        cd.add_series("Інші роки", [round(c["other"], 1) for c in y["crops"]])
        gf = sl.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, Inches(cx), Inches(cy + 0.4), Inches(cw),
                                 Inches(chh - 0.4), cd)
        gf.name = "Урожайність у посушливі й інші роки"
        ch = gf.chart
        for ser, c in zip(ch.plots[0].series, (ACCENT, "8FB39A")):
            ser.format.fill.solid()
            ser.format.fill.fore_color.rgb = rgb(c)
        ch.has_legend = True
        ch.legend.position = XL_LEGEND_POSITION.TOP
        ch.legend.include_in_layout = False
        ch.legend.font.size = Pt(12)
        ch.legend.font.name = FONT
        cap = "Середня урожайність, ц/га"
    else:
        ds = sorted(s["districts"], key=lambda d: d["number"])
        cd = CategoryChartData(number_format="0")
        cd.categories = [f"{d['number']} {d['name_uk']}" for d in ds][::-1]
        cd.add_series("Посушливих сезонів", [d["drought_years"] for d in ds][::-1])
        gf = sl.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, Inches(cx), Inches(cy + 0.6), Inches(cw),
                                 Inches(min(chh - 0.6, 0.75 * len(ds) + 0.6)), cd)
        gf.name = "Кількість посух по районах"
        ch = gf.chart
        ch.has_legend = False
        ser = ch.plots[0].series[0]
        ser.format.fill.solid()
        ser.format.fill.fore_color.rgb = rgb(ACCENT)
        top = max(d["drought_years"] for d in ds) if ds else 0
        low = min(d["drought_years"] for d in ds) if ds else 0
        for i, d in enumerate(ds[::-1]):
            if top - low > 1 and d["drought_years"] < top:   # виділяємо лише помітну різницю
                p = ser.points[i]
                p.format.fill.solid()
                p.format.fill.fore_color.rgb = rgb("D9A58C")
        cap = (f"Скільки сезонів квітень–серпень посуха вкривала більше половини району, "
               f"{s['years'][0]}–{min(s['years'][1], s['tc_last_year'])}")
    ch.has_title = False
    ch.font.name = FONT
    ch.font.size = Pt(12)
    pl = ch.plots[0]
    pl.gap_width = 45
    pl.has_data_labels = True
    pl.data_labels.font.size = Pt(12)
    pl.data_labels.font.bold = True
    pl.data_labels.font.color.rgb = rgb(INK)
    pl.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
    pl.data_labels.number_format = '0' if not (y and y["crops"]) else '0.0'
    pl.data_labels.number_format_is_linked = False
    va = ch.value_axis
    va.visible = False
    va.has_major_gridlines = False
    va.minimum_scale = 0
    ca = ch.category_axis
    _axis_font(ca, 12, INK)
    ca.format.line.color.rgb = rgb("B8B0A4")
    add_text(sl, cx, cy, cw, 0.55, cap, size=13, color=MUTED)

    # Три поради — картки з номерами
    tx = cx + cw + 0.45
    tw = W - MARGIN - tx
    tip_list = texts.tips(s)
    card_h = 1.4
    for i, (head, body) in enumerate(tip_list):
        y0 = cy + i * (card_h + 0.2)
        card = add_box(sl, tx, y0, tw, card_h, CARD, MSO_SHAPE.ROUNDED_RECTANGLE, name=f"Порада {i + 1}")
        card.adjustments[0] = 0.08
        circ = add_box(sl, tx + 0.2, y0 + 0.22, 0.5, 0.5, ACCENT, MSO_SHAPE.OVAL, name=f"Номер {i + 1}")
        tf = circ.text_frame
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.CENTER
        r = p.add_run()
        r.text = str(i + 1)
        r.font.name, r.font.size, r.font.bold = FONT, Pt(18), True
        r.font.color.rgb = rgb("FFFFFF")
        add_text(sl, tx + 0.9, y0 + 0.16, tw - 1.1, card_h - 0.3,
                 [[(head, {"bold": True, "size": 16, "space_after": 3})], [(body, {"size": 13})]], size=13)
    footer(sl, sources_line, 4)
    sl.notes_slide.notes_text_frame.text = notes_advice(s, tip_list)
    return sl


# --- Нотатки доповідача --------------------------------------------------------------------------

def notes_when(s, df) -> str:
    n1, n2 = s["norm"]
    lines = [
        "Як читати діаграму. Стовпчик — наскільки опади квітня–серпня відрізнялися від норми "
        f"{n1}–{n2} років. Колір — висновок про посуху за індексом SPEI, що враховує і опади, і випаровування "
        "(водний баланс P − PET). Тому рік із близькими до норми опадами, але дуже спекотний, теж може бути посушливим.",
        f"Правило. Посушливий рік — коли SPEI ≤ −1 на щонайменше половині площі області.",
        "«Посуха» — її бачить хоча б одне незалежне джерело: супутникові опади CHIRPS, стан рослин NOAA VHI "
        "або вологість ґрунту Copernicus. «Посуха без підтвердження» — за SPEI так, але незалежні джерела цього не бачать. "
        "«Межовий» — висновок змінюється, якщо зсунути сезон на місяць раніше чи пізніше. "
        "«Місцева» — область загалом ні, але хоча б один район так.",
    ]
    if s["prelim_years"]:
        lines.append(
            f"Рік {texts.join_list(s['prelim_years'])}: основне джерело (TerraClimate) його ще не опублікувало, "
            "тому оцінка попередня — за супутниковими опадами CHIRPS і реаналізом ERA5. Якщо вони розходяться, рік не оцінюється. "
            f"Стовпчик для цього року — відхилення опадів за CHIRPS від його власної норми.")
        for y in s["prelim_years"]:
            c = df.at[y, "chirps_jja_pct"] if "chirps_jja_pct" in df else np.nan
            e = df.at[y, "era5_jja_pct"] if "era5_jja_pct" in df else np.nan
            if np.isfinite(c) or np.isfinite(e):
                lines.append(f"Літо {y} (червень–серпень): опади {texts.pct(c)} норми за CHIRPS і "
                             f"{texts.pct(e)} за ERA5.")
    lines.append("Числа біля стовпчиків — відхилення опадів у посушливі роки.")
    return "\n\n".join(lines)


def notes_where(s, df, yrs, mode) -> str:
    lines = [
        "На картах — сітка TerraClimate (близько 4 км). Колір клітинки — значення SPEI за квітень–серпень. "
        "Цифри в кружечках — номери районів у чинних межах (2020 р.), назви праворуч.",
        "Під картою: частка площі області з SPEI ≤ −1 та гідротермічний коефіцієнт Селянинова (ГТК) за період із "
        "середньодобовою температурою понад +10 °C, розрахований за добовими даними ERA5 і усереднений по області. "
        "ГТК нижче 0,7 — посушливо, нижче 0,4 — дуже сильна посуха.",
    ]
    if mode == "driest":
        lines.append("Посушливих сезонів за правилом не знайдено, тому показано чотири найсухіші роки за середнім SPEI.")
    if len(s["drought_years_main"]) > len(yrs):
        lines.append(f"Показано {len(yrs)} найбільших за площею посух з {len(s['drought_years_main'])}.")
    if s["prelim_years"]:
        lines.append(f"Для {texts.join_list(s['prelim_years'])} карти SPEI немає: основне джерело ще не має цього року.")
    lines.append("Застереження: сітка ~4 км згладжує локальні зливи; межі районів — станом на 2020 рік.")
    return "\n\n".join(lines)


def notes_season(s) -> str:
    return "\n\n".join([
        "Сезони рахуються окремо: весна — квітень–червень (озимі колосові, ячмінь, ріпак), "
        "літо — липень–серпень (соняшник, кукурудза). Для кожного сезону свій SPEI з нормою 1991–2020.",
        "Колір на карті — у скількох відсотках років у цьому місці був SPEI ≤ −1. За нормальним розподілом "
        "це приблизно кожен шостий рік (близько 16 %); вищі значення означають, що посуха тут частіша, ніж у середньому.",
        "Роки під картами — ті, коли посуха охоплювала щонайменше половину області.",
        "Середній ГТК сезону — за добовими даними ERA5, лише дні з температурою понад +10 °C, норма 1991–2020.",
    ])


def notes_advice(s, tip_list) -> str:
    lines = []
    if s.get("yields") and s["yields"]["crops"]:
        lines.append("Урожайність — з обласної статистики, внесена вручну; посушливі роки — за висновками з першого слайда.")
    else:
        lines.append("Діаграма — скільки разів посуха охоплювала більше половини площі району (SPEI ≤ −1, квітень–серпень). "
                     "Урожайність не показано, бо даних обласної статистики не внесено. "
                     "Район рахується окремо від області, тому сюди входять і межові роки та місцеві посухи.")
    lines.append("Поради складено за правилами з тих самих чисел: переважна пора посухи, частота, зміна частоти між першою "
                 "та другою половиною періоду, різниця між районами, середній ГТК.")
    for i, (h, b) in enumerate(tip_list, 1):
        lines.append(f"{i}. {h}. {b}")
    lines.append("Застереження: поради загальні; рішення щодо сортів і обробітку — з урахуванням ґрунту й техніки господарства.")
    return "\n\n".join(lines)


# --- Збирання -------------------------------------------------------------------------------

def sources_line(s) -> str:
    return ("Дані: TerraClimate, CHIRPS v3, NOAA STAR VHI, Copernicus EDO, ERA5 (Open-Meteo), межі OCHA COD-AB. "
            f"Норма {s['norm'][0]}–{s['norm'][1]}")


def build(root: Path, out_dir: Path) -> Path:
    root = Path(root)
    res = root / "results"
    s = json.loads((res / "results.json").read_text(encoding="utf-8"))
    df = pd.read_csv(res / "years.csv").set_index("year", drop=False)
    grids = dict(np.load(res / "grids.npz"))
    region = load_region(root)
    tmp = res / "maps"
    tmp.mkdir(exist_ok=True)
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(W), Inches(H)
    src = sources_line(s)
    slide_when(prs, s, df, src)
    slide_where(prs, s, df, region, grids, tmp, src)
    slide_season(prs, s, df, region, grids, tmp, src)
    slide_advice(prs, s, df, src)
    prs.core_properties.title = f"Посухи: {s['region']['nominative']}, {s['years'][0]}–{s['years'][1]}"
    prs.core_properties.author = ""
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"Посухи_{region.name_uk}_{s['years'][0]}-{s['years'][1]}.pptx"
    prs.save(path)
    return path
