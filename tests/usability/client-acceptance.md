# Client acceptance (UAT-02)

Which of the customer requests in `v1.0.0` did the jury and the TA accept at the final demo on
25 December 2026 (17:00-20:00)? The plan and the pass criterion are in §3.4 of the
[Test Specification](../../docs/TestSpec.md).

## How to fill it in

1. Someone who was at the demo writes down what was said about each request. A second person who was
   there checks it.
2. **Accepted** needs words of the jury or the TA about this request. **Not accepted** needs the
   reason. Everything else stays **pending**, also a request that was shown without a remark. A
   later answer of the TA, for example on GitHub, counts too: link it.
3. Write "jury" or "TA", no names.
4. Copy the table into `docs/test/runs/RUN-100.md` with the date, the two people and the build.

## Checklist

| Request | What the client asked for | Shown as | Requirements | Decision | Remark |
|---|---|---|---|---|---|
| R1 | Place data from checked sources, compared with Google | Sources and dates in the visit details | FR-01, FR-03, FR-07 | | |
| R2, R17 | Travel times by public transport | Public transport next to a leg | FR-69 | | |
| R3 | Museum fees for foreign visitors and citizens | Fees and the budget | FR-05, FR-35 | | |
| R4 | Reviews that everyone can read | Reviews in the visit details | FR-67, FR-68 | | |
| R5, R16 | Museum card compared with single tickets | Card line of the route | FR-70 | | |
| R15 | Pages in Turkish and in English | Language switch on every page | NFR-31 | | |
| R18 | A dish for each meal break | Lunch and dinner of a day | FR-37 | | |
| R19 | No past start date | Date field of the trip form | FR-19 | | |
