# RUN-10 Database stops during a place load (BB-62)

- Date and time (Istanbul): 26 Dec 2026, 11:22
- Who: Celil Aslan (with Claude)
- Build: v1.0.0 (8c2f17f)
- Environment: Windows 11 Pro; an own PostgreSQL 17 / PostGIS 3.6 container with an empty database, migrated to the latest version (0014)
- Command or procedure: started `python -m data.scripts.load_places` (a full load takes about 77 s), stopped the database 20 s later, started it again and counted the rows.
- Test IDs covered: BB-62 (UC-09 E1)
- Result: **Passed**. The loader had sent about 309 places in one open transaction. It ended with an error (`AdminShutdown`, exit code 1). After the restart the database had 0 places, 0 opening hours and 0 fees.
- Evidence: `test-evidence-v1.0.0.zip`, folder `RUN-10/`
