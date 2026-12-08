#!/bin/bash
# Read-only user for LLM-generated queries. Limits are profile constraints the client cannot raise.
set -e
clickhouse client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --multiquery <<SQL
CREATE SETTINGS PROFILE IF NOT EXISTS explorer_profile SETTINGS
    readonly = 2,
    max_execution_time = 10 MAX 10,
    max_result_rows = 10000 MAX 10000,
    result_overflow_mode = 'break',
    max_memory_usage = 2000000000 MAX 2000000000;
CREATE USER IF NOT EXISTS ${EXPLORER_USER:-explorer} IDENTIFIED BY '${EXPLORER_PASSWORD:-explorer}'
    SETTINGS PROFILE 'explorer_profile';
GRANT SELECT ON taxi.trips TO ${EXPLORER_USER:-explorer};
GRANT SELECT ON taxi.zones TO ${EXPLORER_USER:-explorer};
GRANT SELECT ON taxi.trips_hourly TO ${EXPLORER_USER:-explorer};
SQL
