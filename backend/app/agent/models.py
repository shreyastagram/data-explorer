"""Validated tool arguments. Lenient coercion absorbs common small-model slips."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

ChartType = Literal["line", "bar", "table"]


class ChartArgs(BaseModel):
    chart_type: ChartType = "table"
    x: str | None = None
    y: list[str] = []
    title: str = ""

    @field_validator("y", mode="before")
    @classmethod
    def _y_list(cls, v):  # "fare" → ["fare"]
        if v is None or v == "":
            return []
        return [v] if isinstance(v, str) else v

    @field_validator("chart_type", mode="before")
    @classmethod
    def _chart_type(cls, v):  # "pie" → "table"
        return v if v in ("line", "bar", "table") else "table"

    def chart_only(self) -> dict:
        return self.model_dump(include=set(ChartArgs.model_fields))


class SqlPlan(ChartArgs):
    """What the plan cache stores and what a finished run charts."""
    sql: str = Field(min_length=1)


class RunSql(SqlPlan):
    purpose: str = ""
    need_followup: bool = False  # default: this query is the answer (one-shot); exploring must be explicit

    @property
    def final(self) -> bool:
        return not self.need_followup


class FinalAnswer(ChartArgs):
    query_id: str = ""

    @field_validator("query_id", mode="before")
    @classmethod
    def _qid(cls, v):  # 2, "2", "Q2" → "q2"
        s = str(v or "").strip().lower()
        return f"q{s}" if s.isdigit() else s


class PlanJSON(BaseModel):
    """Structured-output fallback when the model answers in prose instead of calling a tool."""
    action: Literal["run_sql", "final_answer", "cannot_answer", "reply"]
    sql: str = ""
    purpose: str = ""
    need_followup: bool = False
    query_id: str = ""
    chart_type: str = "table"
    x: str | None = None
    y: list[str] | str = []
    title: str = ""
    reason: str = ""
    message: str = ""
