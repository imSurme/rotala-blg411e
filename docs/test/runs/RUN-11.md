# RUN-11 Quality of the loaded place data (BB-116)

- Date and time (Istanbul): 26 Dec 2026, 11:20–11:23
- Who: Celil Aslan (with Claude)
- Build: v1.0.0 (8c2f17f), started with Docker Compose
- Environment: Windows 11 Pro, Docker Compose; an empty database, migrated, then loaded with `python -m data.scripts.load_places` from `data/processed/cleaned_places.json`: 1,290 places, 8,440 opening hours, 304 fees, 0 rejected, 77 s
- Command or procedure: the SQL queries in `RUN-11/queries.sql` and `queries2.sql`
- Test IDs covered: BB-116 (UC-09 and UC-10, FR-02, FR-03)
- Result: **Passed**.
  - **1,126 active places** (criterion: at least 300) in all 8 categories: place of worship 704, historic 164, museum 134, attraction 45, park 35, market 30, viewpoint 9, palace 5.
  - The 100 highest-ranked places are 102 with the ties. Hours: 24 verified, 14 from OpenStreetMap, 58 category defaults, 6 unknown. Fees: 23 verified, 10 synthetic, 69 category defaults.
  - Each verified hour and fee has its source and date; no other hour and no synthetic fee has one.
  - Four of the 10 museums marked synthetic (Galata Kulesi, İstanbul Arkeoloji Müzeleri, Rumeli Hisarı, Türk ve İslam Eserleri Müzesi) have an official foreign fee with its source beside a synthetic citizen fee, as FR-05 allows.
  - No active museum lacks a foreign or a citizen fee (FR-05).
- Evidence: `test-evidence-v1.0.0.zip`, folder `RUN-11/`
