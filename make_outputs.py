"""Презентація (PPTX+PDF), PDF методології та PDF запитів:
python make_outputs.py --region Миколаївська --years 1991-2026"""
from drought import setup_logging
from drought.cli_common import base_parser
from drought.download import region_dir_for, resolve_region
from drought.pipeline import make_outputs

if __name__ == "__main__":
    p = base_parser(__doc__)
    p.add_argument("--preview", action="store_true", help="Зберегти PNG кожного слайда для перегляду")
    a = p.parse_args()
    setup_logging()
    root = region_dir_for(resolve_region(a.region), *a.years)
    for f in make_outputs(root, preview=a.preview):
        print(f)
