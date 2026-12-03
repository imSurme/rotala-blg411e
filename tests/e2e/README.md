# End-to-end smoke tests (WBS-10.2, #103)

Playwright tests of the main flow in a real browser, at a phone width (360 px) and a desktop
width (1366 px), with an axe accessibility check on each visited page (NFR-19, NFR-20).

## Run

```bash
docker compose up -d --build                     # the database and the API on port 8000
cd frontend
npx playwright install chromium                  # once
npm run e2e                                      # starts Vite on 5173 unless it already runs
```

Each test registers its own account through the API, so no seed data is needed and the runs do
not depend on each other. A failed test keeps a trace in `tests/e2e/.results/`
(`npx playwright show-trace <path>`); the HTML report is in `tests/e2e/.report/`. Both are ignored
by git. Adding the run to CI is a separate step (Celil, `.github/workflows/`).

## What is checked

| File | Checks |
|---|---|
| `smoke.spec.ts` | Log in, submit a valid trip request with the token (501 until WBS-4.4, then 201); past date and no interest are named and the values stay (SC-05, FR-19, FR-20); a budget with a thousands separator is refused before sending (FR-18). axe on the login page, the registration page with the privacy notice, the trip form, and the trip form with field errors. |
| `keyboard.spec.ts` | The login and the trip form with the keyboard only: every control on the way is reached with Tab in reading order and shows a focus indicator; radios move with the arrow keys, checkboxes toggle with Space, the forms are sent with Enter. |
| `helpers.ts` | A new account per test, Istanbul dates, the login, and the axe check: no *serious* or *critical* violation of WCAG 2.2 A/AA, with `color-contrast` (4.5:1) and `target-size` (24 × 24 px) required to have run. |

**Next step** (when WBS-4.4, WBS-8.1 and the save UI are on `main`): generate a route with
deterministic LLM and routing substitutes, see the expected stops, save the route under a title
and reopen it.

## Keyboard walk-through (record, 3 Dec 2026)

Recorded from `keyboard.spec.ts` in Playwright's headless Chromium, on `main` at 6f9bbd1 with the
API of `docker compose up`, at 360 px and 1366 px. Both runs passed.

| Step | Result |
|---|---|
| Tab from the page start to "E-mail address", "Password", Enter | Logged in; the trip form opens |
| Tab through the trip form | Order: Start date (day, month, year, calendar button), Fewer days, Number of days, More days, Budget, Budget level, Pace, Visitor type, the eight interests, Plan my trip |
| Radios | One Tab stop per group; the arrows change the choice, and the card shows the focus ring |
| Interests | Each checkbox is a Tab stop; Space toggles it; the pill shows the focus ring |
| Enter on "Plan my trip" with empty fields | The fields are named; the entered values stay |

**Not checked by axe or the tests. These are still to be checked by hand:**

- [ ] **The calendar button inside the native date field.** The browser draws its focus ring itself, so scripts cannot read it. Check it in Chrome, Safari and Firefox.
- [ ] **Status messages.** "Planning your route…" is a `role="status"` live region, and a refusal is a `role="alert"`. Check with a screen reader (VoiceOver or NVDA) that they are announced.
- [ ] **Focus after a refused request.** Only the budget format error moves the focus to its field. After an API refusal the focus stays on the button, and the messages are linked to their fields (`aria-describedby`). Decide whether to move the focus to the first invalid field there too.
