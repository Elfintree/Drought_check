"""Заголовки, підписи й поради, що складаються за правилами з порахованих чисел."""
from __future__ import annotations

import math

from . import config


# --- Українська граматика ------------------------------------------------------------

def plural(n: int, one: str, few: str, many: str) -> str:
    n = abs(int(n))
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def years_word(n: int) -> str:
    return plural(n, "рік", "роки", "років")


def dry_years_phrase(n: int) -> str:
    """«1 посушливий рік», «3 посушливі роки», «7 посушливих років»."""
    adj = plural(n, "посушливий", "посушливі", "посушливих")
    return f"{n} {adj} {years_word(n)}"


def join_list(items) -> str:
    items = [str(i) for i in items]
    if not items:
        return "—"
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + " і " + items[-1]


def pct(v: float, signed=False) -> str:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "—"
    s = f"{v:+.0f}" if signed else f"{v:.0f}"
    return s.replace("-", "−") + " %"


def num(v: float, digits=1) -> str:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "—"
    return f"{v:.{digits}f}".replace(".", ",").replace("-", "−")


def district_label(d: dict) -> str:
    return f"{d['name_uk']} район"


# --- Слайд 1: коли ------------------------------------------------------------------

def slide1_title(s: dict) -> str:
    n = len(s["drought_years_main"])
    N = s["assessed_years"]
    if n == 0:
        return f"За {N} {years_word(N)} посуха жодного разу не охопила половину області"
    top = sorted(s["severe_rank"][:3])
    if n == 1:
        return f"1 посушливий рік із {N}: {top[0]}"
    return f"{dry_years_phrase(n)} із {N}, найсильніші — {join_list(top)}"


def slide1_subtitle(s: dict, df) -> str:
    a, b = len(s["drought_first_half"]), len(s["drought_second_half"])
    y1, h = s["first_half"]
    y2 = s["years"][1]
    parts = []
    if a != b:
        more = "більше" if b > a else "менше"
        parts.append(f"Після {h} року посух {more}: {b} проти {a} у {y1}–{h}")
    else:
        parts.append(f"У {y1}–{h} і {h + 1}–{y2} посух було порівну: по {a}")
    for y in s["prelim_years"]:
        k = df.at[y, "verdict_key"]
        if k == "prelim_drought":
            parts.append(f"{y} — попередньо посуха")
        elif k == "prelim_none":
            parts.append(f"{y} — попередньо без посухи")
        else:
            parts.append(f"{y} — дані ще суперечливі")
    return ". ".join(parts)


# --- Слайд 2: де ---------------------------------------------------------------------

def district_spread(ds: list[dict]) -> tuple[list[dict], int, int]:
    """(райони з найбільшою кількістю посух, мінімум, максимум)."""
    if not ds:
        return [], 0, 0
    hi = max(d["drought_years"] for d in ds)
    lo = min(d["drought_years"] for d in ds)
    return [d for d in ds if d["drought_years"] == hi], lo, hi


def numbers_phrase(ds: list[dict]) -> str:
    return "№" + join_list([d["number"] for d in ds])


def slide2_title(s: dict, shares: list[float]) -> str:
    if not s["drought_years_main"]:
        return "Посушливих сезонів не було: на картах — найсухіші роки"
    lo, hi = min(shares), max(shares)
    head = (f"Посуха вкривала {100 * lo:.0f}–{100 * hi:.0f} % області"
            if round(100 * lo) != round(100 * hi) else f"Посуха вкривала {100 * hi:.0f} % області")
    top, dlo, dhi = district_spread(s["districts"])
    if dhi - dlo <= 1:
        return f"{head} — усі райони майже однаково"
    if len(top) == 1:
        return f"{head}; найчастіше — {top[0]['name_uk']} район"
    return f"{head}; найчастіше — райони {numbers_phrase(top)}"


# --- Слайд 3: у яку пору -----------------------------------------------------------------

def season_balance(s: dict) -> str:
    sp, su = len(s["spring_years"]), len(s["summer_years"])
    if su > sp * 1.2 and su - sp >= 2:
        return "summer"
    if sp > su * 1.2 and sp - su >= 2:
        return "spring"
    return "equal"


def slide3_title(s: dict) -> str:
    b = season_balance(s)
    if b == "summer":
        return "Найчастіше сохне влітку — найбільший ризик для соняшнику й кукурудзи"
    if b == "spring":
        return "Найчастіше сохне навесні — під ударом пшениця, ячмінь і ріпак"
    return "Весняні й літні посухи трапляються майже однаково часто"


# --- Слайд 4: що врахувати --------------------------------------------------------------

def slide4_title(s: dict) -> str:
    y = s.get("yields")
    if y and y["crops"]:
        worst = max(y["crops"], key=lambda c: c["loss_pct"])
        return f"У посушливі роки урожайність нижча до {worst['loss_pct']:.0f} % ({worst['crop'].lower()})"
    top, lo, hi = district_spread(s["districts"])
    N = s["assessed_years"]
    if not top:
        return "Що врахувати в господарстві"
    if hi - lo <= 1:
        rng = f"по {hi}" if hi == lo else f"{lo}–{hi}"
        return f"Посуха однаково часто накриває всі райони: {rng} сезонів із {N}"
    if len(top) == 1:
        return f"{top[0]['name_uk']} район сохне найчастіше: {hi} {plural(hi, 'сезон', 'сезони', 'сезонів')} із {N}"
    return f"Райони {numbers_phrase(top)} сохнуть найчастіше: по {hi} {plural(hi, 'сезон', 'сезони', 'сезонів')} із {N}"


def tips(s: dict) -> list[tuple[str, str]]:
    """Три поради: (короткий заголовок, пояснення з числами). Порядок — за пріоритетом."""
    N = s["assessed_years"]
    n = len(s["drought_years_main"])
    sp, su = len(s["spring_years"]), len(s["summer_years"])
    bal = season_balance(s)
    ds = s["districts"]
    cand: list[tuple[float, str, str]] = []

    # Пора посухи
    if bal == "summer":
        cand.append((90, "Встигнути до липня",
                     f"Літня посуха була в {su} із {N} років. Ранньостиглі гібриди соняшнику й кукурудзи "
                     f"та ранні строки сівби зміщують цвітіння на червень."))
    elif bal == "spring":
        cand.append((90, "Зберегти весняну вологу",
                     f"Весняна посуха була в {sp} із {N} років. Ранній закрив вологи, підживлення озимих "
                     f"по мерзлоталому ґрунту, прикочування після сівби ярих."))
    elif sp + su > 0:
        cand.append((70, "Розподілити ризик між культурами",
                     f"Весняна посуха — {sp}, літня — {su} із {N} років. Поєднуйте озимі й пізні ярі, "
                     f"щоб одна посуха не вдарила по всіх полях."))

    # Частота
    if n > 0:
        every = max(1, round(N / n))
        prio = 85 if n / N >= 0.2 else 50
        cand.append((prio, f"Закладати сухий рік у план",
                     f"Посушливим був приблизно кожен {every}-й рік ({n} із {N}). Тримайте запас насіння "
                     f"й кормів, розгляньте страхування врожаю від посухи."))

    # Тренд
    a, b = len(s["drought_first_half"]), len(s["drought_second_half"])
    y1, h = s["first_half"]
    if b >= a + 2:
        cand.append((88, "Посухи частішають",
                     f"У {y1}–{h} — {dry_years_phrase(a)}, після {h} — {b}. Посухостійкі сорти й гібриди "
                     f"варто брати як основні, а не запасні."))

    # Гарячі точки
    tops, _, _ = district_spread(ds)
    if len(tops) == 1:
        top = tops[0]
        low = min(ds, key=lambda d: d["drought_years"])
        if top["drought_years"] - low["drought_years"] >= 2:
            cand.append((80, f"Почати з району №{top['number']}",
                         f"{top['name_uk']} район: {top['drought_years']} посушливих сезонів проти "
                         f"{low['drought_years']} у районі №{low['number']}. Вологозберігальний обробіток "
                         f"і мульча там окупаються першими."))

    # Типовий ГТК
    g = s.get("gtk_norm")
    if g is not None and not math.isnan(g):
        if g < 0.7:
            cand.append((75, "Навіть звичайне літо тут сухе",
                         f"Середній ГТК {num(g, 2)} — посушливо за шкалою Селянинова. Мінімальний обробіток, "
                         f"рослинні рештки на полі й чорний пар зберігають вологу."))
        elif g < 1.0:
            cand.append((60, "Вологи впритул",
                         f"Середній ГТК {num(g, 2)} — недостатнє зволоження. Короткі посухи відчутні одразу: "
                         f"не пересушуйте ґрунт зайвими обробітками."))
        elif n <= max(2, N // 8):
            cand.append((65, "Посуха рідкісна, але можлива",
                         f"Середній ГТК {num(g, 2)} — зволоження достатнє, посушливих сезонів {n} із {N}. "
                         f"Стежте за весняними запасами вологи на легких ґрунтах."))
    cand.sort(key=lambda c: -c[0])
    out = [(t, x) for _, t, x in cand[:3]]
    while len(out) < 3:
        out.append(("Стежити за вологою", "Перевіряйте запаси продуктивної вологи в ґрунті перед сівбою "
                                          "і після тривалих періодів без дощу."))
    return out
