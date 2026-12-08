import logging

from ..adapters.clickhouse import insert_zones, zones_loaded
from ..adapters.source_files import read_zones

log = logging.getLogger("loader")


def load_zones(client) -> None:
    if zones_loaded(client):
        return
    rows = read_zones()
    insert_zones(client, rows)
    log.info("zones loaded: %d", len(rows))
