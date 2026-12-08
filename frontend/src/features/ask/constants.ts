/** Used only when /api/about can't be reached; the backend's list (agent/conversation.py) is the source. */
export const FALLBACK_EXAMPLES = [
  'Average trip distance and fare by hour of day',
  'Top 10 pickup zones by total revenue',
  'Day-over-day trip count and percentage change',
]

export const ERROR_TITLES: Record<string, string> = {
  unsafe_query: 'Blocked by the SQL guardrails',
  invalid_query: "Couldn't produce a working query",
  query_timeout: 'The query took too long',
  llm_unavailable: 'The language model is unavailable',
  llm_timeout: 'The language model took too long',
  llm_rate_limited: 'The language model is rate-limited',
  llm_auth: 'The language model rejected the API key',
  llm_bad_request: 'The language model rejected the request',
  busy: 'The assistant is busy',
  db_unavailable: 'The database is unreachable',
  network: 'Connection problem',
  stopped: 'Stopped',
  internal_error: 'Server error',
}

/** Shown in the footer when the agent hit a hard stop and answered best-effort. */
export const STOP_NOTES: Record<string, string> = {
  step_limit: 'step limit reached, showing the latest result',
  token_budget: 'token budget reached, showing the latest result',
  deadline: 'time limit reached, showing the latest result',
  repeated_query: 'model repeated itself, showing the latest result',
  llm_error: 'model failed mid-way, showing the latest result',
  cached: 'saved plan reused',
}

export const MAX_QUESTION_LENGTH = 500
