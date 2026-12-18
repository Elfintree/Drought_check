"""Завантаження відкритих даних для області: python download_data.py --region Миколаївська --years 1991-2026"""
from drought import setup_logging
from drought.cli_common import base_parser
from drought.download import SOURCES, download

if __name__ == "__main__":
    p = base_parser(__doc__)
    p.add_argument("--sources", nargs="*", default=list(SOURCES), choices=SOURCES)
    a = p.parse_args()
    setup_logging()
    root = download(a.region, *a.years, sources=a.sources)
    print(root)
