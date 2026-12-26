# RUN-13 Answer times on staging with the real models (PERF-01 to PERF-03)

- Date and time (Istanbul): 26 Dec 2026, 17:36–17:42
- Who: Celil Aslan (with Claude)
- Build: v1.0.0 (8c2f17f), as deployed; the API reports version 1.0.0
- Environment: staging, `https://rotala-api.onrender.com` (Render free plan, Neon) with the real LLM and routing service. Celil's computer sent the requests one after another, all from one account; no other account changed a route in this time. `ROUTE_GENERATIONS_PER_DAY` was 30 there, because the run needs 21 plans and FR-29 allows 5
- Command or procedure: `scripts/warm_up.py`, then `scripts/measure_performance.py` with `sample_trips.json` and `sample_edits.json` of `tests/performance/` as on the tag. One trip was planned first and not timed
- Test IDs covered: PERF-01, PERF-02, PERF-03
- Result: **Passed**.

  | Test | Requests | Within the limit | Needed | Median | Slowest |
  |---|---|---:|---:|---:|---:|
  | PERF-01 | 20 trips of 3 days | 20 within 30 s | 18 | 12.7 s | 20.4 s |
  | PERF-02 | 20 text edits | 19 within 30 s | 18 | 3.1 s | 15.8 s |
  | PERF-03 | 40 other requests | 40 within 2 s | 38 | 0.2 s | 0.4 s |
  | PERF-03, manual edits alone | 20 | 20 within 2 s | 19 | 0.3 s | 0.4 s |

  Every request got an answer (HTTP 200 or 201).

**The edit that failed.** Edit 10, "1. gün ile 2. günün yerini değiştir" (swap day 1 and day 2), was answered in 3.3 s, but with a question instead of the change, and the sample expects the change. This matches FR-45: before a change that puts a visit on a day when the place is closed, Rotala asks whether to apply it. The result file stores neither the question nor its reason, so the trip was read from the history of the staging database as it was at that moment (17:41:33): day 1, Saturday, 9 January 2027, had the Grand Bazaar, and the swap would have moved it to Sunday, when it is closed. In this case the code always asks, provided that the LLM read the sentence as a swap (its answer is never stored). A local trial with the scripted LLM confirms the rule: the same swap gets this question if the place is closed on Sunday, and is applied if it is open. The sample accepts such a question for edit 6 and should accept it here too. It was not changed after the run, so the edit counts as failed.

**One trip without the LLM's order.** For trip 17 Rotala rejected three answers of Gemini in the check of FR-25. The call log says only `invalid_output`, not which rule an answer broke. As FR-25 and FR-26 require, Rotala then ordered the places itself, and the route came with the warning about it. This took 12.0 s, so the trip counts.

**LLM use (NFR-26).** 50 calls for this run and RUN-08, all to Gemini 3.8 Flash; the fallback provider was not needed. 45 answers were valid; Rotala rejected 5 as invalid, three of them for trip 17. Together 286,208 tokens in and 14,080 out.

**Trips of other lengths.** NFR-01 also asks to record them, but the samples have only trips of 3 days. The request log of staging has two on this build whose length is known, both from 25 Dec: 5 days took 23.5 s (17:30) and 7 days 25.4 s (17:37), measured on the server. A third trip was edited later, so its first length is not known.

**What the server recorded.** Its request log shows the same 20 trips, each about 0.1 s shorter, because it does not count the network (median 12.7 s, slowest 20.3 s). All 17,512 travel times fetched in the run came from the routing service; none was estimated. The result file holds only the two daily limits. The list of LLM models and the weather setting of staging were not given to the script, so they are not recorded; the call log shows which model answered.

- Evidence: `test-evidence-v1.0.0.zip`, folder `RUN-13/` (`perf-results.json` with every request, `console.log`, `staging-records.txt` with the database queries and the request log)
