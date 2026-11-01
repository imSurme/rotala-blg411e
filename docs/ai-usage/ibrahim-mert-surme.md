# AI Usage Log – İbrahim Mert Sürme

| Date | WBS / PR | Agent | Task | Effort (AI / review) | Errors | Detected by | Fix |
|---|---|---|---|---|---|---|---|
| 2026-11-01 | WBS-4.1 / #10 | Claude Code | Tests first, then the `LLMRoute` Pydantic schema (`backend/app/schemas/llm_route.py`) and 27 unit tests (`tests/unit/backend/test_llm_route.py`) | AI: ~12.5k output + 2.1M cached input tokens, ≈ $0.78 / review: 15 min | Missing or wrong test: the first test version matched error text with `pytest.raises(match=...)`; Pydantic error text also contains the input data, so tests such as `match="10"` could pass for the wrong reason | review | Tests now check each error's location and message; each validation rule was broken on purpose to confirm its test fails |
