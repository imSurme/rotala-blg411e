# Load baseline (WBS-11.1, #237)

`locustfile.py` puts a small, read-heavy load on the API and checks one criterion of our own, taken
from NFR-03: **no failed request, and a 95th percentile of at most 2 s for each endpoint**.

| Setting | Value |
|---|---|
| Travelers | 20 at the same time, 1–3 s between two requests of one traveler |
| Duration | 3 minutes, from the moment all travelers are ready |
| Requests | Read a route (5), my routes (3), visit details (3), place search (2), move a visit (1); the numbers are weights |
| Preparation | Each traveler registers and plans one 3-day trip, one after another; the accounts are deleted at the end |
| System | The API in one process with the scripted LLM and no routing service (`tests/e2e/api_with_scripted_llm.py`), and PostgreSQL from Docker Compose, on one machine |

The result is about our code and database. It says nothing about the LLM, the routing service or
the smaller machine of staging; NFR-01 to NFR-03 are measured there (`../README.md`). Never run it
against staging: it is a free tier shared with the demo.

## Run

Stop the `api` container first, since the API needs port 8000. The script drops, creates and loads
its own database, `rotala_e2e_test`.

```powershell
docker compose up -d db
uv run python tests/e2e/api_with_scripted_llm.py    # in its own terminal, until the run is over
```

```powershell
uvx locust@2.48.0 -f tests/performance/load/locustfile.py --headless --host http://127.0.0.1:8000 --users 20 --spawn-rate 20 --run-time 10m --stop-timeout 20 --only-summary --csv load-results
```

Locust is run with `uvx`, so it is no dependency of the project. The last line says `PASS` or
`FAIL` with the figures, and the exit code is 0 only for `PASS`. `--run-time` is only an upper
bound: a run that ends by it, before the travelers were ready, has no measured requests and fails.
