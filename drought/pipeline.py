"""Ланцюжок: завантаження → індекси → презентація, методологія, запити."""
from __future__ import annotations

import json
import logging
from pathlib import Path

from . import config
from .analysis import compute
from .download import download, region_dir_for, resolve_region
from .export import pptx_to_pdf
from .pdfdocs import methodology, prompts_pdf
from .presentation import build

log = logging.getLogger("drought.pipeline")


def output_dir(root: Path) -> Path:
    return config.OUTPUT_DIR / Path(root).name


def make_outputs(root: Path, preview: bool = False) -> list[Path]:
    root = Path(root)
    s = json.loads((root / "results/results.json").read_text(encoding="utf-8"))
    out = output_dir(root)
    out.mkdir(parents=True, exist_ok=True)
    name = s["region"]["name_uk"]
    y1, y2 = s["years"]
    pptx = build(root, out)
    pdf = pptx_to_pdf(pptx, pptx.with_suffix(".pdf"), png_dir=(out / "preview") if preview else None)
    meth = methodology(root, out / f"Методологія_{name}_{y1}-{y2}.pdf")
    pr = prompts_pdf(out / "Запити.pdf")
    files = [pptx, meth, pr] + ([pdf] if pdf else [])
    log.info("Готово: %s", out)
    return files


def run_all(region: str, y1: int, y2: int, download_data: bool = True, preview: bool = False) -> list[Path]:
    if download_data:
        root = download(region, y1, y2)
    else:
        root = region_dir_for(resolve_region(region), y1, y2)
    compute(root, (y1, y2))
    return make_outputs(root, preview=preview)
