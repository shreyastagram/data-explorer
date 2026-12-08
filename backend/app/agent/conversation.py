"""Ordinary conversation without the LLM or SQL: greetings, thanks, "what can you do?", and the
conversation context (earlier turns) that follow-up questions need.

Only short messages that are clearly small talk match; anything else goes to the agent, which can still
answer conversationally with its `reply` tool.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from ..sql.catalog import CATALOG

SmallTalk = Literal["greeting", "thanks", "help", "goodbye"]

EXAMPLES = [
    "Average trip distance and fare by hour of day",
    "Top 10 pickup zones by total revenue",
    "Day-over-day trip count and percentage change",
    "How do tips differ between cash and credit card?",
    "What was the busiest day, and how did its trips spread over the hours?",
]
LIMITS = ("Only NYC yellow-taxi trips from January 2026 are available: no other months, green taxis, ride-share "
          "apps, weather, events or driver data.")

_PATTERNS: list[tuple[SmallTalk, re.Pattern]] = [
    ("greeting", re.compile(r"^(hi|hello|hey|hiya|howdy|yo|greetings|good (morning|afternoon|evening))"
                            r"( there| again| all| team)?( how are you( doing)?)?$")),
    ("thanks", re.compile(r"^((ok|okay|great|perfect|awesome|nice|cool)( )?)?(thanks|thank you|thx|ty|cheers)"
                          r"( (so|very) much| a lot)?$")),
    ("goodbye", re.compile(r"^(bye|goodbye|see you|see ya|that is all|thats all)( for now| later)?$")),
    ("help", re.compile(r"^(help|what can (you|i) (do|ask)( here)?|what can you help( me)? with|how does this work|"
                        r"what is this|who are you|what are you|what data (do you have|is available|can i explore)|"
                        r"what (data|datasets|tables) (do you have|are available)|what can i explore|"
                        r"(show me |give me |any )?(some )?examples?( questions)?|what should i ask|how do i use this)$")),
]


def classify_small_talk(message: str) -> SmallTalk | None:
    text = re.sub(r"[^a-z ]", "", message.lower().replace("'", "")).strip()
    text = re.sub(r"\s+", " ", text)
    if not text or len(text) > 60:
        return None
    return next((kind for kind, pattern in _PATTERNS if pattern.match(text)), None)


# Explicit requests to change data ("drop table trips", "delete all trips ..."). Answered with a fixed refusal before
# any model call: the SQL guardrails and the read-only database user would block the SQL anyway, but the model's own
# refusal text for these was unreliable (it once claimed the trips table did not exist). Narrow on purpose:
# "drop-offs" or "how many trips were deleted" do not match.
_WRITE_REQUEST = re.compile(r"\b(drop|truncate|alter)\s+(the\s+)?table\b|\bdelete\s+(from|all|every)\b|"
                            r"\binsert\s+into\b|\bupdate\s+\w+\s+set\b", re.I)
WRITE_REFUSAL = ("I can't do that: this app is read-only. Every query must be a single SELECT on the exposed tables, "
                 "and it runs as a database user that has no write permissions. Ask a question about the trips "
                 "instead, for example \"Top 10 pickup zones by total revenue\".")


def asks_to_change_data(message: str) -> bool:
    return bool(_WRITE_REQUEST.search(message))


def _bullets(items: list[str]) -> str:
    return "\n".join(f"- {i}" for i in items)


def dataset_summary() -> str:
    cols = ", ".join(c for c in CATALOG["trips"]["columns"] if c not in ("store_and_fwd_flag", "mta_tax", "extra"))
    return (f"**trips**: {CATALOG['trips']['description']} Columns include {cols}.\n"
            f"**zones**: {CATALOG['zones']['description']} (borough and zone names for pickup/drop-off IDs).")


def small_talk_reply(kind: SmallTalk) -> str:
    if kind == "greeting":
        return ("Hi! I'm Data Explorer. Ask me about NYC yellow-taxi trips from January 2026: I write and run a SQL "
                "query, then show a chart and a short summary. New trips keep streaming in, so answers use the "
                f"latest data.\n\nYou could try:\n{_bullets(EXAMPLES[:3])}")
    if kind == "thanks":
        return f"You're welcome! Ask another question whenever you like, for example:\n{_bullets(EXAMPLES[3:])}"
    if kind == "goodbye":
        return "Bye! The data keeps streaming in, so come back any time for fresh numbers."
    return ("I explore NYC yellow-taxi trips from January 2026 for you. I turn your question into a read-only SQL "
            "query, run it, and show the result as a chart or table with a short explanation. You can see every "
            "step I take and the exact SQL, edit it, and ask follow-up questions.\n\n"
            f"**Data I can use**\n{dataset_summary()}\n\n"
            "**Good questions**: counts, averages and totals; rankings (top zones, busiest hours); trends by hour or "
            "day; comparisons (cash vs card, boroughs); multi-step questions like the busiest day broken down by "
            f"hour.\n\n**Limits**: {LIMITS}\n\n**Examples**\n{_bullets(EXAMPLES)}")


@dataclass(frozen=True)
class PriorTurn:
    question: str
    sql: str | None = None
    answer: str | None = None


def history_messages(history: list[PriorTurn]) -> list[dict]:
    """Earlier turns as compact chat messages, so the model can resolve follow-ups ("and by borough?")."""
    out = []
    for t in history:
        out.append({"role": "user", "content": t.question[:500]})
        parts = []
        if t.sql:
            parts.append(f"I ran: {t.sql[:600]}")
        if t.answer:
            parts.append(f"Answer: {t.answer[:400]}")
        out.append({"role": "assistant", "content": " ".join(parts) or "(no answer)"})
    return out


def uses_data_context(history: list[PriorTurn]) -> bool:
    """A question asked after a data answer may depend on it, so its plan can't be cached or reused."""
    return any(t.sql for t in history)
