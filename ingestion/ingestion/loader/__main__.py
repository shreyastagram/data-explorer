from ..adapters.clickhouse import ch_client
from ..config import setup_logging
from .trips import load_trips
from .zones import load_zones


def main() -> None:
    client = ch_client()
    load_zones(client)
    load_trips(client)


if __name__ == "__main__":
    setup_logging()
    main()
