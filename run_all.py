"""Увесь ланцюжок однією командою: завантаження → індекси → презентація й PDF.

python run_all.py --region Миколаївська --years 1991-2026
"""
from drought import setup_logging
from drought.cli_common import base_parser
from drought.pipeline import run_all

if __name__ == "__main__":
    p = base_parser(__doc__)
    p.add_argument("--skip-download", action="store_true", help="Не звертатися до джерел, рахувати з наявного")
    p.add_argument("--preview", action="store_true", help="Зберегти PNG кожного слайда для перегляду")
    a = p.parse_args()
    setup_logging()
    for f in run_all(a.region, *a.years, download_data=not a.skip_download, preview=a.preview):
        print(f)
