# RUN-18 More tests added after the tag

- Date and time (Istanbul): 26 Dec 2026, 16:23–16:25
- Who: Celil Aslan (with Claude)
- Build: the product code of v1.0.0 (8c2f17f), unchanged: `git diff v1.0.0 -- backend frontend data` is empty. The tests come from `docs/test-spec`, because they were written after the tag.
- Environment: as in RUN-01 (pytest) and RUN-02 (Vitest)
- Command or procedure: `uv run pytest --junitxml=…` with the 13 pytest modules that got new tests after RUN-14, in three parts, each with its own database, and `npx vitest run Experience.test.tsx`, all at the same time.
- Test IDs covered: UNIT-04, UNIT-09, UNIT-19, UNIT-24, UNIT-29, UNIT-41, UNIT-49, UNIT-61, UNIT-75 and UNIT-115; IT-04 and IT-07 in part (one and three modules)
- Result: 811 tests: **811 passed**, 51 of them new. Every class and boundary value of §2.3.1 was matched with a test ([`class-coverage.md`](../class-coverage.md)); these had none before:
  - accounts: login e-mails of 1, 2, 253 and 254 characters and passwords of 1, 2, 127 and 128; the 9th, 10th and 11th failed login
  - planning: driving, public transport and no transport mode; accommodation names of 1, 2 and 199 characters and one that is not text; a required place on an island; 4 places for 3 days; explanations of 1, 2 and 199 characters
  - text edits: a change to 1, 2, 6 and 7 days; requests of 1, 2, 999 and 1,000 characters, without a text, with a number, empty and of 1,001 characters
  - manual edits: a 12th visit; an addition to the first, second and third of three days and one without a day; a search limit that is not a number
  - validation: days that end at 21:59, 22:00 and 22:01; lunches at 13:59, 14:00 and 14:01 and dinners at 19:59, 20:00 and 20:01
  - pages and reviews: visit details with and without a website; a comment that is not text
- Evidence: `test-evidence-v1.0.0.zip`, folder `RUN-18/` (four JUnit files and logs)
