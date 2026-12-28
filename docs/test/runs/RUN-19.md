# RUN-19 Last tests added after the tag

- Date and time (Istanbul): 26 Dec 2026, 17:02–17:03
- Who: Celil Aslan (with Claude)
- Build: the product code of v1.0.0 (8c2f17f), unchanged: `git diff v1.0.0 -- backend frontend data` is empty. The tests come from `docs/test-spec`, because they were written after the tag.
- Environment: as in RUN-01
- Command or procedure: `uv run pytest --junitxml=…` with the seven modules that got new tests after RUN-18, in two parts at the same time, each with its own database.
- Test IDs covered: UNIT-04, UNIT-61, UNIT-71 and UNIT-115; IT-04, IT-08 in part (one module each); IT-13
- Result: 243 tests: **243 passed**, 16 of them new. The last review compared the classes of §2.3.1 with the code and found rules without a class and limits without all three points. The new tests are:
  - accounts: a current password of 1, 2, 127 and 128 characters
  - planning: a 7-day trip that starts on 9999-12-24; a budget of 99,999,999.98 TL; 1 and 2 chosen places; a chosen place with the ID 0
  - place data: a synthetic fee with a source or with a date of checking is refused
  - reviews: comments of 0, 1 and 2 characters; a guest cannot delete a review; an unknown place is not found
  - drafts: the test of the 7-day limit also has a draft that is 1 µs older (no new test)
- Check of the tests (17:31): nine of these rules were broken on purpose, one at a time, in a temporary copy of the code. Each time at least one of the tests above, or a neighbouring one of RUN-18, failed.
- Evidence: `test-evidence-v1.0.0.zip`, folder `RUN-19/` (two JUnit files, logs, `broken-rules.log`)
