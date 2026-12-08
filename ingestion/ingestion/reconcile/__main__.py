import os

from ..config import CONFIG
from .actual import actual_from_stores
from .expected import expected_from_source
from .report import render


def main() -> None:
    src = expected_from_source()
    print(render(src, actual_from_stores(), os.path.basename(CONFIG.source.trips_url), CONFIG.source.initial_cutoff))


if __name__ == "__main__":
    main()
