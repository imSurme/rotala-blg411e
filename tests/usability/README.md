# Usability test (UAT-01, NFR-17)

Five people who are not in the team (P1 to P5) try the main flow of `v1.0.0` on staging, one at a
time and for the first time, while thinking aloud. A session takes about 15 minutes. The plan and
the pass criterion are in §3.4 of the [Test Specification](../../docs/TestSpec.md). The client's
acceptance (UAT-02) has its own checklist: [client-acceptance.md](client-acceptance.md).

## Before a session

1. Wake staging with `uv run python scripts/warm_up.py`. A cold start is not part of the test
   (EI-08).
2. Open the web app in a private window and write down device and browser. If one participant uses
   an Android phone with Chrome and one an iPhone with Safari, the same two sessions also check
   the phones of BB-79 (NFR-21).
3. Give the participant an invented address such as `p1-2612@example.com`. They make up a password
   that they use nowhere else.
4. Write down no name, e-mail address, photo or recording, only P1 to P5.

## What to say

> We are testing the website, not you. Please say what you look for and what you expect. I will not
> explain anything, but you can stop at any time.

## Tasks

Read them out one by one, in Turkish or in English, and do not name buttons.

| Step | Task | In Turkish | Done when |
|---|---|---|---|
| 1 | Create an account and log in. | Bir hesap oluşturup giriş yapın. | The trip form is open |
| 2 | Plan a trip of two days to Istanbul as you would like it. | İstanbul'a kendi istediğiniz gibi iki günlük bir gezi planlayın. | A route with two days is shown |
| 3 | You want to spend less. Tell the assistant in your own words. | Daha az harcamak istiyorsunuz. Bunu kendi cümlenizle asistana yazın. | The route has a lower budget |
| 4 | Visit one of the places of day 1 earlier than planned. | 1. gündeki yerlerden birini planlanandan daha erken gezmek istiyorsunuz. | The visit has moved up |
| 5 | Keep the trip, so that you can open it again tomorrow. | Geziyi yarın yeniden açabilmek için saklayın. | The route is in "My routes" |

## Rules

- Answer a question with "What would you try?". Help only when the participant gives up or has been
  stuck for three minutes.
- A step with any help counts as **not completed** (NFR-17). Write down the cause and what would fix
  it.
- An error of the app is written down as it happened. Do not repeat the session to get a better
  result.
- Afterwards the participant deletes the account on the account page (FR-17).

## Notes of a session

Copy this form to `P1.md` … `P5.md`, and add the run file `docs/test/runs/RUN-90.md` …
`RUN-94.md` with date, facilitator, build, result and a link to the notes.

```markdown
# P1 (RUN-90)

- Date and time (Istanbul):
- Facilitator:
- Build: v1.0.0 (8c2f17f), staging
- Device and browser:
- Language of the page:

| Step | Completed without help | Time (min:s) | Help given | What was difficult | Cause and fix |
|---|---|---|---|---|---|
| 1 Register and log in | | | | | |
| 2 Plan two days | | | | | |
| 3 Lower the budget by text | | | | | |
| 4 Move a visit | | | | | |
| 5 Save | | | | | |

- Steps completed without help: of 5
- Remarks in the participant's words:
```
