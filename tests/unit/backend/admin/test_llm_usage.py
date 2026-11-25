"""The LLM usage report for administrators (WBS-2.2, issue #23 PR D; FR-66, Q-49).

Pure part only: the report built from grouped rows. The query on the real `llm_calls` table,
with Istanbul day boundaries and the first and last valid dates, is in
tests/integration/backend/test_llm_usage_api.py.
"""

from datetime import date

from app.admin.llm_usage import UsageRow, build_report

DEC_1 = date(2026, 12, 1)
DEC_2 = date(2026, 12, 2)
DEC_3 = date(2026, 12, 3)


def test_the_last_valid_day_has_an_entry() -> None:
    [day] = build_report(date.max, date.max, []).days

    assert (day.date, day.requests) == (date.max, 0)


def test_every_day_of_the_range_has_an_entry_also_without_calls() -> None:
    report = build_report(DEC_1, DEC_3, [UsageRow(DEC_2, "gemini", "ok", 3, 300, 60)])

    assert [day.date for day in report.days] == [DEC_1, DEC_2, DEC_3]
    empty = report.days[0]
    assert (empty.requests, empty.prompt_tokens, empty.completion_tokens) == (0, 0, 0)
    assert empty.by_provider == []
    assert report.days[2].by_provider == []


def test_a_day_adds_up_its_providers_and_outcomes() -> None:
    rows = [
        UsageRow(DEC_1, "gemini", "ok", 10, 30000, 4500),
        UsageRow(DEC_1, "gemini", "rate_limited", 2, 0, 0),
        UsageRow(DEC_1, "groq", "ok", 1, 4000, 600),
    ]

    [day] = build_report(DEC_1, DEC_1, rows).days

    assert (day.requests, day.prompt_tokens, day.completion_tokens) == (13, 34000, 5100)
    assert [(p.provider, p.outcome, p.requests) for p in day.by_provider] == [
        ("gemini", "ok", 10),
        ("gemini", "rate_limited", 2),
        ("groq", "ok", 1),
    ]


def test_providers_and_outcomes_are_sorted_whatever_the_row_order() -> None:
    rows = [
        UsageRow(DEC_1, "groq", "ok", 1, 1, 1),
        UsageRow(DEC_1, "gemini", "timeout", 1, 0, 0),
        UsageRow(DEC_1, "gemini", "error", 1, 0, 0),
    ]

    [day] = build_report(DEC_1, DEC_1, rows).days

    assert [(p.provider, p.outcome) for p in day.by_provider] == [
        ("gemini", "error"),
        ("gemini", "timeout"),
        ("groq", "ok"),
    ]


def test_the_report_serializes_as_in_the_contract_of_issue_23() -> None:
    report = build_report(DEC_1, DEC_2, [UsageRow(DEC_1, "gemini", "ok", 10, 30000, 4500)])

    assert report.model_dump(mode="json", by_alias=True) == {
        "from": "2026-12-01",
        "to": "2026-12-02",
        "days": [
            {
                "date": "2026-12-01",
                "requests": 10,
                "prompt_tokens": 30000,
                "completion_tokens": 4500,
                "by_provider": [
                    {
                        "provider": "gemini",
                        "outcome": "ok",
                        "requests": 10,
                        "prompt_tokens": 30000,
                        "completion_tokens": 4500,
                    }
                ],
            },
            {
                "date": "2026-12-02",
                "requests": 0,
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "by_provider": [],
            },
        ],
    }
