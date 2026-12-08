import type { QueryResult } from '../../types/api'

/** One row with a few numbers reads best as headline tiles. */
export const isKpi = (r: QueryResult) =>
  r.row_count === 1 && r.columns.length <= 5 && r.rows[0].some((v) => typeof v === 'number')
