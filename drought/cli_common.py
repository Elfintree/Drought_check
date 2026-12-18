"""Спільний розбір аргументів командного рядка."""
from __future__ import annotations

import argparse
import re


def parse_years(s: str) -> tuple[int, int]:
    m = re.fullmatch(r"\s*(\d{4})\s*[-–:]\s*(\d{4})\s*", s)
    if not m:
        raise argparse.ArgumentTypeError("Роки задаються як 1991-2026")
    y1, y2 = int(m.group(1)), int(m.group(2))
    if y1 > y2:
        raise argparse.ArgumentTypeError("Початковий рік більший за кінцевий")
    if y1 < 1958:
        raise argparse.ArgumentTypeError("TerraClimate починається з 1958 року")
    return y1, y2


def base_parser(description: str) -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=description)
    p.add_argument("--region", required=True, help="Область: «Миколаївська», «Mykolaivska» або код UA48")
    p.add_argument("--years", required=True, type=parse_years, help="Діапазон років, напр. 1991-2026")
    return p
