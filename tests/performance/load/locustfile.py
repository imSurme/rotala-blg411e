"""Read-heavy load baseline of the API (WBS-11.1, #237; LOAD-01 of the Test Specification).

Each simulated traveler registers, plans one 3-day trip with the scripted LLM and then uses the
route view: mostly reads, some place searches, a few moves of a visit. It measures our own code and
database, not the LLM or the routing service, so it runs locally (README.md in this folder).

The travelers first plan their trips one after another: planning is CPU work of several seconds with
a limit of its own (NFR-01), and twenty at once would be another test. When all are ready, the
measurement starts and runs for `MEASURE_SECONDS`.

The exit code is 0 only when the pass criterion holds: no failed request, preparation included, and
for each measured endpoint a 95th percentile of at most 2 s (our own criterion, from NFR-03).
"""

import random
import time
import uuid
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import gevent
from gevent.event import Event
from gevent.lock import Semaphore
from locust import HttpUser, between, events, task
from locust.env import Environment

P95_LIMIT_MS = 2000
MEASURE_SECONDS = 180
TRIP = {
    "day_count": 3,
    "budget_try": "15000",
    "budget_level": "mid_range",
    "pace": "normal",
    "visitor_type": "foreign",
    "interests": ["museum", "palace", "historic"],
}


planning = Semaphore(1)
all_ready = Event()
ready = 0
started = 0.0


class Traveler(HttpUser):
    wait_time = between(1, 3)  # seconds a traveler looks at the page

    def on_start(self) -> None:
        self.password = uuid.uuid4().hex
        account = {"email": f"load-{uuid.uuid4().hex}@example.com", "password": self.password}
        with self.client.post(
            "/api/v1/auth/register", json=account, name="prepare: register", catch_response=True
        ) as reply:
            if reply.status_code != 201:
                reply.failure(f"HTTP {reply.status_code}")
                self.stop(force=True)
                return
            self.client.headers["Authorization"] = f"Bearer {reply.json()['access_token']}"
        start = (datetime.now(ZoneInfo("Europe/Istanbul")).date() + timedelta(days=14)).isoformat()
        with (
            planning,
            self.client.post(
                "/api/v1/routes",
                json={**TRIP, "start_date": start},
                name="prepare: plan a trip",
                catch_response=True,
            ) as reply,
        ):
            if reply.status_code != 201:
                reply.failure(f"HTTP {reply.status_code}")
                self.stop(force=True)
                return
            self.route: dict[str, Any] = reply.json()
        self.path = f"/api/v1/routes/{self.route['id']}"
        self.wait_for_the_others()

    def wait_for_the_others(self) -> None:
        global ready, started
        ready += 1
        if ready == self.environment.parsed_options.num_users:
            started = time.monotonic()
            gevent.spawn_later(MEASURE_SECONDS, self.environment.runner.quit)
            all_ready.set()
        all_ready.wait()

    def on_stop(self) -> None:
        if "Authorization" in self.client.headers:
            self.client.post(
                "/api/v1/account/delete",
                json={"password": self.password},
                name="prepare: delete account",
            )

    @task(5)
    def open_route(self) -> None:
        self.client.get(self.path, name="GET route")

    @task(3)
    def list_routes(self) -> None:
        self.client.get("/api/v1/routes", name="GET my routes")

    @task(3)
    def place_details(self) -> None:
        self.client.get(f"{self.path}/places/{random.choice(self.visits())}", name="GET visit")  # noqa: S311

    @task(2)
    def search_places(self) -> None:
        self.client.get(
            "/api/v1/places/search",
            params={"route_id": self.route["id"], "category": "museum"},
            name="GET place search",
        )

    @task(1)
    def move_visit(self) -> None:
        """Swap the first two visits of day 1; each answer is the next version (BR-10)."""
        with self.client.post(
            f"{self.path}/visits/{self.visits()[0]}/move",
            json={"version": self.route["version"], "direction": "down"},
            name="POST move a visit",
            catch_response=True,
        ) as reply:
            if reply.status_code == 200:
                self.route = reply.json()
            else:
                reply.failure(f"HTTP {reply.status_code}")

    def visits(self) -> list[int]:
        """The places visited on day 1, in order."""
        stops = self.route["route"]["days"][0]["stops"]
        return [stop["place_id"] for stop in stops if stop["kind"] == "visit"]


@events.quitting.add_listener
def verdict(environment: Environment, **_: Any) -> None:
    entries = environment.stats.entries.values()
    measured = [e for e in entries if not e.name.startswith("prepare")]
    requests = sum(e.num_requests for e in measured)
    failures = sum(e.num_failures for e in entries)
    slowest = max((e.get_response_time_percentile(0.95) for e in measured), default=0)
    passed = requests > 0 and failures == 0 and slowest <= P95_LIMIT_MS
    print(
        f"\n{'PASS' if passed else 'FAIL'}: {ready} travelers for "
        f"{time.monotonic() - started if started else 0:.0f} s, "
        f"{requests} measured requests, {failures} failed "
        f"(with the preparation), highest 95th percentile of an endpoint {slowest:.0f} ms "
        f"(limit {P95_LIMIT_MS} ms)"
    )
    environment.process_exit_code = 0 if passed else 1
