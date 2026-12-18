"""Експорт презентації в PDF і PNG через встановлений PowerPoint (або LibreOffice, якщо його немає)."""
from __future__ import annotations

import logging
import shutil
import subprocess
from pathlib import Path

log = logging.getLogger("drought.export")


def _powerpoint():
    import win32com.client  # pywin32
    app = win32com.client.DispatchEx("PowerPoint.Application")
    return app


def pptx_to_pdf(pptx: Path, pdf: Path, png_dir: Path | None = None, png_width: int = 1600) -> Path | None:
    pptx, pdf = Path(pptx).resolve(), Path(pdf).resolve()
    try:
        app = _powerpoint()
    except Exception as e:  # noqa: BLE001
        log.warning("PowerPoint недоступний (%s), пробую LibreOffice", e)
        return _soffice_pdf(pptx, pdf)
    pres = None
    try:
        pres = app.Presentations.Open(str(pptx), ReadOnly=True, Untitled=False, WithWindow=False)
        pres.SaveAs(str(pdf), 32)  # ppSaveAsPDF
        if png_dir is not None:
            png_dir = Path(png_dir).resolve()
            png_dir.mkdir(parents=True, exist_ok=True)
            h = int(png_width * pres.PageSetup.SlideHeight / pres.PageSetup.SlideWidth)
            for i in range(1, pres.Slides.Count + 1):
                pres.Slides(i).Export(str(png_dir / f"slide{i}.png"), "PNG", png_width, h)
    finally:
        if pres is not None:
            pres.Close()
        app.Quit()
    return pdf


def _soffice_pdf(pptx: Path, pdf: Path) -> Path | None:
    exe = shutil.which("soffice") or shutil.which("libreoffice")
    if not exe:
        log.error("Немає ні PowerPoint, ні LibreOffice — PDF презентації не створено")
        return None
    subprocess.run([exe, "--headless", "--convert-to", "pdf", "--outdir", str(pdf.parent), str(pptx)],
                   check=True, timeout=300)
    produced = pdf.parent / (pptx.stem + ".pdf")
    if produced != pdf:
        produced.replace(pdf)
    return pdf
