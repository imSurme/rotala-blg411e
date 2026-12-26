# RUN-14 Tests added after the tag

- Date and time (Istanbul): 26 Dec 2026, 14:47–14:49
- Who: Celil Aslan (with Claude)
- Build: the product code of v1.0.0 (8c2f17f), unchanged: `git diff v1.0.0 -- backend frontend data` is empty. The tests come from `docs/test-spec`, because they were written after the tag.
- Environment: as in RUN-01 (pytest) and RUN-02 (Vitest)
- Command or procedure: `uv run pytest --junitxml=…` with the 15 pytest modules that got new tests, in three parts, each with its own database, and `npx vitest run` with the four web app files, all at the same time.
- Test IDs covered: UNIT-04, UNIT-14, UNIT-18, UNIT-24, UNIT-27, UNIT-29, UNIT-49, UNIT-61, UNIT-67, UNIT-71, UNIT-73, UNIT-75, UNIT-77, UNIT-87 and UNIT-115; IT-04, IT-07, IT-08 and IT-09 in part (one module each)
- Result: 728 tests: **728 passed**, 65 of them new. A check of §2.3.1 against the tests, and the review of the document on 26 Dec, had found classes and boundary points that no test used. The new tests are:
  - planning: 59, 60 and 61 matching places; 19, 20 and 21 places of one district; 1, 2 and 7 interests; 9 and 10 chosen places; days of 1, 2 and 12 visits; a walking limit of 1 minute (0 was tested before); 28, 29 and 30 translations a day
  - museum cards: tickets 0.01 TL below and above the price of the card; entries at 18:59, 19:00 and 19:01, and at 18:44, 18:45 and 18:46 with the last entry at 18:45
  - opening hours: visits a minute before, at and a minute after the opening, the last entry and the closing time
  - routes and edits: a day that ends at minute 2879; a search limit of 19; titles of 1, 2, 199, 200 and 201 characters; the buttons that would move the first visit of a day up or the last one down are disabled (UC-06 A3)
  - place data and reviews: names of 0, 1, 2, 199, 200 and 201 characters; visits of 1, 2, 32,766 and 32,767 minutes; Google matches 299, 300 and 301 m away; synthetic fees of −0.01, 0 and 0.01 TL; a comment of 999 characters; a review without a rating
  - accounts: a login and a password confirmation without a value or with a value of a wrong type
  - pages: a route whose opening is answered with 401 shows after the new login (UC-04 E2); 0, 1 and 2 loaded map tiles; no text in the two translation files (English, Turkish) shows a code, an internal name or a stack trace (NFR-18)
- Evidence: `test-evidence-v1.0.0.zip`, folder `RUN-14/` (four JUnit files and logs)
- Note: a first run at 11:56 had 490 tests in 12 modules, all passed; this run repeats them and replaces it. RUN-18 and RUN-19 add the tests written later on that day.
