"""Розрахунок індексів і висновків: python compute_indices.py --region Миколаївська --years 1991-2026"""
from drought import setup_logging
from drought.analysis import compute
from drought.cli_common import base_parser
from drought.download import region_dir_for, resolve_region

if __name__ == "__main__":
    a = base_parser(__doc__).parse_args()
    setup_logging()
    root = region_dir_for(resolve_region(a.region), *a.years)
    s = compute(root, a.years)
    print("Посушливі роки:", s["drought_years"])
