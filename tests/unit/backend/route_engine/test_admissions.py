from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from app.core.clock import ISTANBUL
from app.route_engine.admission_catalog import (
    MUSEUMPASS_VALIDITY,
    SHARED_TICKETS,
    AdmissionCatalog,
    CardPolicy,
    Coverage,
    ValidityPolicy,
)
from app.route_engine.admissions import AdmissionVisit, price_admissions
from app.route_engine.costs import DayPlanCosts, FeeRow, PlaceFees, check_costs
from app.schemas.admission_pricing import AdditionalCharge, FeeQuote, SourceEvidence
from app.schemas.route import Route, RouteDay, RouteStop

D = Decimal
START = datetime(2026, 12, 20, 10)
SOURCE = SourceEvidence(source_url="https://example.test/admission", checked_at=date(2026, 12, 19))
TOPKAPI = ("way", 335415778)
IRENE = ("relation", 4742554)
DOLMABAHCE = ("way", 24826707)
PAINTING = ("way", 175523076)


def fee(amount, status="verified"):
    return FeeQuote(
        amount_try=None if amount is None else D(amount),
        status=status,
        visitor_type="standard",
        source=SOURCE if status == "verified" else None,
    )


def visit(number, amount, *, identity=None, day=1, minutes=0, status="verified", charges=()):
    return AdmissionVisit(
        place_id=number,
        identity=identity or ("node", number),
        day_number=day,
        arrival=START + timedelta(days=day - 1, minutes=minutes),
        original_fee=fee(amount, status),
        additional_charges=charges,
    )


def catalog(
    coverage=None, *, price="2000", currency="TRY", policy=None, visitor="foreign", code="fixture"
):
    card = CardPolicy(
        code=code,
        amount=None if price is None else D(price),
        currency=currency,
        source=SOURCE,
        validity=policy or ValidityPolicy("calendar_days", 5),
        coverage=coverage
        if coverage is not None
        else {("node", n): Coverage(source=SOURCE) for n in range(1, 8)},
    )
    return AdmissionCatalog(shared_tickets=SHARED_TICKETS, cards={visitor: card})


def price(visits, *, tariff=None, visitor="foreign", previous=None, rate="40", trip_days=7):
    return price_admissions(
        visits,
        visitor_type=visitor,
        catalog=tariff or catalog(),
        previous_purchase=previous,
        eur_try_rate=D(rate),
        transport_per_day_try={day: D("25") for day in range(1, trip_days + 1)},
    )


def museumpass(coverage=None, **kwargs):
    return catalog(coverage, code="museum_pass_istanbul", policy=MUSEUMPASS_VALIDITY, **kwargs)


@pytest.mark.parametrize("last_day", [6, 7])
def test_museumpass_can_start_at_expensive_museums_later_in_the_trip(last_day):
    visits = [visit(1, "10"), visit(2, "1100", day=last_day), visit(3, "1000", day=last_day)]
    result = price(visits, tariff=museumpass(price="300"))
    assert result.purchase.charge_day == last_day
    assert result.purchase.covered_place_ids == (2, 3)
    assert result.days[0].total.known_try == D("35")
    assert result.days[last_day - 1].card_charge_try == D("300")
    assert result.total.known_try - D("175") == D("310")


def test_museumpass_maximizes_card_only_visits_even_if_the_window_costs_more():
    visits = [visit(1, "100"), visit(2, "100", day=4), visit(3, "100", day=7)]
    coverage = {
        ("node", 1): Coverage(source=SOURCE),
        ("node", 2): Coverage("mandatory", source=SOURCE),
        ("node", 3): Coverage("mandatory", source=SOURCE),
    }
    result = price(visits, tariff=museumpass(coverage, price="300"))
    assert result.purchase.charge_day == 4
    assert result.purchase.covered_place_ids == (2, 3)
    assert result.total.known_try - D("175") == D("400")
    assert result.total.complete
    assert result.comparison is None


def test_museumpass_minimizes_cost_when_card_only_counts_tie():
    visits = [
        visit(1, "100"),
        visit(2, "10", day=1),
        visit(3, "100", day=7),
        visit(4, "900", day=7),
    ]
    coverage = {
        ("node", n): Coverage("mandatory" if n in (1, 3) else "full", source=SOURCE)
        for n in range(1, 5)
    }
    result = price(visits, tariff=museumpass(coverage, price="300"))
    assert result.purchase.charge_day == 7
    assert result.purchase.covered_place_ids == (3, 4)
    assert [v.effective_admission_try for v in result.visits] == [None, D("10"), 0, 0]
    assert not result.total.complete


@pytest.mark.parametrize(("card_price", "selected"), [("300", "card"), ("600", "single_tickets")])
def test_museumpass_ties_prefer_earliest_window_and_single_tickets(card_price, selected):
    visits = [visit(1, "300"), visit(2, "300"), visit(3, "300", day=7), visit(4, "300", day=7)]
    result = price(visits, tariff=museumpass(price=card_price))
    assert result.selected_option == selected
    assert result.comparison.window.charge_day == 1
    if result.purchase:
        assert result.purchase.charge_day == 1


def test_museumpass_ranks_verified_winning_windows_by_the_route_admission_total():
    visits = [
        visit(1, "600"),
        visit(2, "300"),
        visit(3, "400", day=7),
        visit(4, "300", day=7),
        visit(5, "500", day=7, status="synthetic"),
    ]
    result = price(visits, tariff=museumpass(price="300"))
    assert result.purchase.charge_day == 7
    assert result.comparison.verified_single_tickets_try == D("700")
    assert result.comparison.verified_saving_try == D("400")
    assert result.total.known_try - D("175") == D("1200")


@pytest.mark.parametrize(
    ("dependent_price", "dependent_status", "start", "admission"),
    [
        ("100", "verified", 7, "single_ticket"),
        ("1000", "verified", 1, "shared_ticket"),
        (None, "unknown", 1, "shared_ticket"),
        ("100", "unverified", 1, "shared_ticket"),
    ],
)
def test_museumpass_scores_a_shared_ticket_against_the_window_that_removes_it(
    dependent_price, dependent_status, start, admission
):
    visits = [
        visit(1, dependent_price, identity=PAINTING, status=dependent_status),
        visit(2, "500"),
        visit(3, "500"),
        visit(4, "1200", identity=DOLMABAHCE, day=7),
        visit(5, "400", day=7),
    ]
    coverage = {v.identity: Coverage(source=SOURCE) for v in visits}
    result = price(visits, tariff=museumpass(coverage, price="300"))
    assert result.purchase.charge_day == start
    assert result.visits[0].admission == admission
    assert result.comparison.verified_saving_try == D("700" if start == 1 else "1200")


@pytest.mark.parametrize(
    ("restored_fee", "last_day_card_only", "start", "admissions_total", "dependent_admission"),
    [
        (None, False, 1, "1500", "shared_ticket"),
        ("100", False, 3, "410", "single_ticket"),
        (None, True, 3, "310", "unknown"),
    ],
)
def test_mandatory_museumpass_prefers_a_comparable_total_after_maximizing_card_only_visits(
    restored_fee, last_day_card_only, start, admissions_total, dependent_admission
):
    visits = [
        visit(1, "10"),
        visit(2, "100", day=3),
        visit(3, "1200", identity=DOLMABAHCE, day=6),
        visit(
            4,
            restored_fee,
            identity=PAINTING,
            day=6,
            status="unknown" if restored_fee is None else "verified",
        ),
    ]
    coverage = {
        ("node", 1): Coverage(source=SOURCE),
        ("node", 2): Coverage("mandatory", source=SOURCE),
        DOLMABAHCE: Coverage(source=SOURCE),
    }
    if last_day_card_only:
        visits.append(visit(5, None, day=7, status="unknown"))
        coverage[("node", 5)] = Coverage("mandatory", source=SOURCE)

    result = price(visits, tariff=museumpass(coverage, price="300"))
    assert result.purchase.charge_day == start
    assert result.total.known_try - D("175") == D(admissions_total)
    assert result.total.complete is (dependent_admission != "unknown")
    assert result.visits[3].admission == dependent_admission
    if last_day_card_only:
        assert {2, 5} <= set(result.purchase.covered_place_ids)


def test_mandatory_museumpass_prefers_fewer_unpriced_restored_shared_tickets():
    visits = [
        visit(1, "2000", identity=TOPKAPI, day=2),
        visit(2, None, identity=IRENE, day=2, status="unknown"),
        visit(3, "100", day=4),
        visit(4, "1200", identity=DOLMABAHCE, day=6),
        visit(5, None, identity=PAINTING, day=6, status="unknown"),
    ]
    coverage = {
        TOPKAPI: Coverage(source=SOURCE),
        ("node", 3): Coverage("mandatory", source=SOURCE),
        DOLMABAHCE: Coverage(source=SOURCE),
    }
    result = price(visits, tariff=museumpass(coverage, price="300"))
    assert result.purchase.charge_day == 4
    assert result.purchase.covered_place_ids == (3, 4)
    assert result.total.known_try - D("175") == D("2300")
    assert not result.total.complete
    assert [v.admission for v in result.visits] == [
        "single_ticket",
        "shared_ticket",
        "card",
        "card",
        "unknown",
    ]


@pytest.mark.parametrize("card_only", [False, True])
def test_museumpass_prefers_fewer_unknown_admissions_to_a_lower_known_total(card_only):
    """PO example on #233 (CR-07): an unknown fee is not a cheaper one."""
    visits = [
        visit(1, None, status="unknown"),
        visit(2, "500"),
        visit(3, "500"),
        visit(4, "510", day=7),
        visit(5, "510", day=7),
    ]
    coverage = {v.identity: Coverage(source=SOURCE) for v in visits}
    if card_only:  # both windows cover it, so the card-only count ties
        visits.append(visit(6, None, day=5, status="unknown"))
        coverage[("node", 6)] = Coverage("mandatory", source=SOURCE)
    result = price(visits, tariff=museumpass(coverage, price="300"))
    assert result.purchase.charge_day == 1
    assert result.total.known_try - D("175") == D("1320")
    assert result.total.complete


def test_museumpass_covers_more_card_only_visits_even_with_more_unknown_admissions():
    visits = [
        visit(1, None, status="unknown"),
        visit(2, None, status="unknown"),
        visit(3, None, status="unknown"),
        visit(4, None, day=6, status="unknown"),
        visit(5, None, day=7, status="unknown"),
    ]
    coverage = {
        ("node", n): Coverage("mandatory" if n in (1, 4, 5) else "full", source=SOURCE)
        for n in range(1, 6)
    }
    result = price(visits, tariff=museumpass(coverage, price="300"))
    assert result.purchase.charge_day == 6
    assert [v.effective_admission_try for v in result.visits] == [None, None, None, 0, 0]


def test_optional_museumpass_needs_a_saving_even_if_another_window_has_fewer_unknowns():
    visits = [
        visit(1, None, status="unknown"),
        visit(2, "100"),
        visit(3, "100"),
        visit(4, "510", day=7),
        visit(5, "510", day=7),
    ]
    result = price(visits, tariff=museumpass(price="300"))
    assert result.purchase.charge_day == 7
    assert result.comparison.verified_saving_try == D("720")
    assert not result.total.complete


@pytest.mark.parametrize(("unknown_day", "other_day"), [(1, 7), (7, 1)])
def test_museumpass_comparison_without_a_purchase_uses_the_same_ranking(unknown_day, other_day):
    visits = [
        visit(1, None, day=unknown_day, status="unknown"),
        visit(2, "100", day=unknown_day),
        visit(3, "100", day=unknown_day),
        visit(4, "110", day=other_day),
        visit(5, "110", day=other_day),
    ]
    result = price(visits, tariff=museumpass(price="300"))
    assert result.purchase is None
    assert result.comparison.window.charge_day == unknown_day
    assert result.comparison.verified_saving_try is None


def test_museumpass_keeps_unknown_fees_outside_the_window_and_extras_inside_it():
    boat = AdditionalCharge(code="boat", quote=fee("110"), included_in_original_fee=True)
    visits = [
        visit(1, None, status="unknown"),
        visit(2, "1210", day=7, charges=(boat,)),
        visit(3, "1000", day=7),
        visit(4, None, day=7, status="unknown"),
    ]
    result = price(visits, tariff=museumpass(price="300"))
    assert result.purchase.covered_place_ids == (2, 3, 4)
    assert result.comparison.verified_saving_try == D("1800")
    assert [v.effective_admission_try for v in result.visits] == [None, 0, 0, 0]
    assert result.visits[1].additional_charges == (boat,)
    assert result.total.known_try - D("175") == D("410")
    assert not result.total.complete


def test_later_museumpass_window_uses_istanbul_dates_and_respects_entry_cutoffs():
    visits = [
        visit(1, "10"),
        replace(visit(2, "1000", day=2), arrival=datetime(2026, 12, 20, 21, tzinfo=UTC)),
        visit(3, "900", day=6, minutes=494),
        visit(4, "800", day=6, minutes=495),
        visit(5, "700", day=6, minutes=540),
        replace(visit(6, "10", day=7), arrival=datetime(2026, 12, 25, 21, tzinfo=UTC)),
    ]
    coverage = {v.identity: Coverage(source=SOURCE) for v in visits}
    for n in (3, 4):
        coverage[("node", n)] = Coverage(source=SOURCE, latest_entry_minute=1094)
    visits = [
        replace(v, arrival=v.arrival.replace(tzinfo=ISTANBUL)) if v.arrival.tzinfo is None else v
        for v in visits
    ]
    result = price(visits, tariff=museumpass(coverage, price="300"))
    assert result.purchase.covered_place_ids == (2, 3)
    assert result.purchase.charge_day == 2
    assert result.purchase.valid_from == visits[1].arrival
    assert result.purchase.valid_until == visits[-1].arrival
    assert not result.purchase.inclusive_end


@pytest.mark.parametrize(("trip_days", "start"), [(5, 1), (6, 2)])
def test_museumpass_reconsiders_a_shared_parent_only_on_trips_longer_than_five_days(
    trip_days, start
):
    visits = [
        visit(1, "100", identity=DOLMABAHCE),
        visit(2, "900", identity=PAINTING),
        visit(3, "600", day=2),
        visit(4, "600", day=2),
    ]
    coverage = {v.identity: Coverage(source=SOURCE) for v in (visits[0], *visits[2:])}
    result = price(visits, tariff=museumpass(coverage, price="300"), trip_days=trip_days)
    assert result.purchase.charge_day == start
    assert result.visits[1].admission == ("single_ticket" if start == 1 else "shared_ticket")


def test_annual_muzekart_still_covers_the_whole_trip():
    visits = [visit(1, "100"), visit(2, "900", day=7)]
    tariff = catalog(
        price="300",
        visitor="citizen",
        code="muze_kart",
        policy=ValidityPolicy("calendar_days", 365),
    )
    result = price(visits, tariff=tariff, visitor="citizen")
    assert result.purchase.charge_day == 1
    assert result.purchase.covered_place_ids == (1, 2)


@pytest.mark.parametrize("visitor", ["citizen", "foreign"])
def test_paid_combined_ticket_waivers_restore_after_moves_or_removal(visitor):
    topkapi = visit(1, "2750", identity=TOPKAPI)
    irene = visit(2, "1050", identity=IRENE)
    dolmabahce = visit(3, "2000", identity=DOLMABAHCE)
    painting = visit(4, "600", identity=PAINTING, day=2)
    tariff = AdmissionCatalog(shared_tickets=SHARED_TICKETS)
    result = price([topkapi, irene, dolmabahce, painting], visitor=visitor, tariff=tariff)
    by_id = {v.place_id: v for v in result.visits}
    assert by_id[2].original_fee.amount_try == D("1050")
    assert by_id[2].effective_admission_try == 0
    assert by_id[2].shared_ticket_parent_place_id == 1
    assert by_id[4].effective_admission_try == 0
    assert by_id[4].shared_ticket_parent_place_id == 3

    moved = visit(2, "1050", identity=IRENE, day=2)
    result = price([topkapi, moved, painting], visitor=visitor, tariff=tariff)
    by_id = {v.place_id: v for v in result.visits}
    assert by_id[2].effective_admission_try == D("1050")
    assert by_id[4].effective_admission_try == D("600")
    assert price([irene], visitor=visitor, tariff=tariff).visits[0].effective_admission_try == D(
        "1050"
    )


@pytest.mark.parametrize(
    ("amounts", "selection", "saving"),
    [
        (["900", "800", "700"], "card", D("400")),
        (["900", "800"], "single_tickets", None),
        (["1000", "1000"], "single_tickets", None),
        (["2400"], "card", D("400")),  # one museum is enough when the card is cheaper (PO, 22 Dec)
        (["2000"], "single_tickets", None),
        (["1900"], "single_tickets", None),
        (["1000", "999.99"], "single_tickets", None),  # just below the card's price of 2,000
        (["1000", "1000.01"], "card", D("0.01")),  # just above it
    ],
)
def test_optional_card_is_bought_when_cheaper_and_compared_for_two_museums(
    amounts, selection, saving
):
    result = price([visit(i, amount) for i, amount in enumerate(amounts, 1)])
    assert result.selected_option == selection
    # A single museum shows a comparison only when the card wins.
    assert (result.comparison is None) is (len(amounts) == 1 and saving is None)
    assert (result.comparison.verified_saving_try if result.comparison else None) == saving
    if result.purchase:
        assert result.purchase.charge_day == 1
        assert result.total.known_try == D("2175")


def test_unknown_and_synthetic_fees_become_zero_and_restore_when_card_is_dropped():
    visits = [
        visit(1, "1200"),
        visit(2, "1000"),
        visit(3, None, status="unknown"),
        visit(4, "100", status="synthetic"),
        visit(5, "3000", status="unverified"),
        visit(6, "0"),
    ]
    result = price(visits)
    assert result.total.complete
    assert result.comparison.verified_saving_try == D("200")
    assert {v.place_id for v in result.visits if v.admission == "card"} == {1, 2, 3, 4, 5}
    dropped = price(visits[2:], previous=result.purchase)
    assert dropped.purchase is None
    assert not dropped.total.complete
    assert dropped.visits[0].effective_admission_try is None
    assert dropped.visits[1].effective_admission_try == D("100")


def test_mandatory_covered_unknown_and_missing_price():
    visits = [visit(1, "100", status="synthetic"), visit(2, None, status="unknown")]
    coverage = {
        ("node", 1): Coverage("mandatory", source=SOURCE),
        ("node", 2): Coverage(source=SOURCE),
    }
    mandatory = price(visits, tariff=catalog(coverage, visitor="citizen"), visitor="citizen")
    assert mandatory.mandatory
    assert mandatory.purchase is not None
    assert mandatory.comparison is None
    assert mandatory.total.complete
    assert price(visits[:1], tariff=catalog(coverage), visitor="foreign").purchase
    no_price = price(visits[:1], tariff=catalog(coverage, price=None))
    assert no_price.purchase is None
    assert no_price.mandatory
    assert not no_price.total.complete
    assert no_price.visits[0].effective_admission_try is None
    unresolved = price(visits[:1], tariff=catalog({("node", 1): Coverage("unresolved")}))
    assert not unresolved.mandatory
    assert unresolved.total.complete
    missing_evidence = price(visits[:1], tariff=catalog({("node", 1): Coverage("mandatory")}))
    assert not missing_evidence.mandatory
    assert missing_evidence.visits[0].effective_admission_try == D("100")


def test_card_does_not_also_buy_combined_ticket_or_double_count_shared_waivers():
    visits = [
        visit(1, "2750", identity=TOPKAPI),
        visit(2, "1050", identity=IRENE),
        visit(3, "500"),
    ]
    coverage = {TOPKAPI: Coverage(source=SOURCE), ("node", 3): Coverage(source=SOURCE)}
    won = price(visits, tariff=catalog(coverage))
    assert won.comparison.verified_saving_try == D("200")
    assert won.visits[1].effective_admission_try == D("1050")
    both = price(visits, tariff=catalog(coverage | {IRENE: Coverage(source=SOURCE)}))
    assert both.comparison.verified_saving_try == D("1250")
    assert both.visits[1].admission == "card"
    assert both.visits[1].shared_ticket_parent_place_id is None


def test_partial_coverage_and_non_waivable_charges():
    ferry = AdditionalCharge(code="ferry", quote=fee("110"))
    visits = [
        visit(1, "2500"),
        visit(2, "3000"),
        visit(3, None, status="unknown", charges=(ferry,)),
    ]
    coverage = {
        ("node", 1): Coverage("partial", remaining_admission=fee("1500"), source=SOURCE),
        ("node", 2): Coverage("partial", source=SOURCE),
        ("node", 3): Coverage(source=SOURCE),
        ("node", 4): Coverage(source=SOURCE),
    }
    result = price([*visits, visit(4, "1500")], tariff=catalog(coverage))
    assert result.comparison.verified_saving_try == D("500")
    assert [v.effective_admission_try for v in result.visits] == [1500, 3000, 0, 0]
    assert result.visits[2].additional_charges == (ferry,)
    assert result.total.known_try == D("6785")


@pytest.mark.parametrize(("card_price", "saving"), [("300", D("700")), ("1000", None)])
def test_one_partly_covered_visit_counts_what_is_still_paid(card_price, saving):
    """The card replaces 1,000 of 2,500 TL; the other 1,500 TL are paid either way."""
    partial = Coverage("partial", remaining_admission=fee("1500"), source=SOURCE)
    result = price([visit(1, "2500")], tariff=catalog({("node", 1): partial}, price=card_price))
    assert (result.comparison.verified_saving_try if result.comparison else None) == saving
    assert (result.purchase is None) is (saving is None)


@pytest.mark.parametrize(("card_price", "saving"), [("1000", D("700")), ("1700", None)])
def test_one_covered_visit_counts_the_shared_ticket_that_is_lost(card_price, saving):
    """With the card for Topkapı, Hagia Irene is no longer included and costs 1,050 TL."""
    visits = [visit(1, "2750", identity=TOPKAPI), visit(2, "1050", identity=IRENE)]
    result = price(visits, tariff=catalog({TOPKAPI: Coverage(source=SOURCE)}, price=card_price))
    assert (result.comparison.verified_saving_try if result.comparison else None) == saving
    assert result.visits[1].effective_admission_try == (D("1050") if saving else D("0"))


def test_cutoff_and_elapsed_validity_edges_and_calendar_policy():
    visits = [
        visit(1, "2000", minutes=1),
        visit(2, "1000", day=6, minutes=1),
        visit(3, "1000", day=6, minutes=2),
        visit(4, "1000", minutes=495),
        visit(5, "1000", minutes=494),
    ]
    coverage = {("node", n): Coverage(latest_entry_minute=1094, source=SOURCE) for n in range(1, 6)}
    elapsed = catalog(coverage, policy=ValidityPolicy("elapsed_minutes", 7200, inclusive_end=True))
    result = price(visits, tariff=elapsed)
    assert set(result.purchase.covered_place_ids) == {1, 2, 5}
    assert result.purchase.valid_until == START + timedelta(days=5, minutes=1)
    calendar = price(visits, tariff=catalog(coverage))
    assert set(calendar.purchase.covered_place_ids) == {1, 5}


def test_retained_card_price_and_exchange_rate_and_repurchase():
    visits = [visit(1, "1100"), visit(2, "1100")]
    first = price(visits, tariff=catalog(price="50", currency="EUR"))
    assert first.purchase.quote.price_try == D("2000")
    current = catalog(price="51", currency="EUR")
    kept = price(visits, tariff=current, previous=first.purchase, rate="41")
    assert kept.purchase.quote == first.purchase.quote
    dropped = price(visits[:1], tariff=current, previous=kept.purchase, rate="41")
    reselected = price(visits, tariff=current, previous=dropped.purchase, rate="41")
    assert reselected.purchase.quote.price_try == D("2091")
    assert reselected.purchase.quote.eur_try_rate == D("41")


@pytest.mark.parametrize("parent_first", [False, True])
def test_painting_museum_and_dolmabahce_both_enter_with_the_card(parent_first):
    painting = visit(1, "150", identity=PAINTING, day=2 if parent_first else 1)
    palace = visit(2, "950", identity=DOLMABAHCE, day=1 if parent_first else 2)
    museum = visit(3, "200", day=2, minutes=90)
    coverage = {p.identity: Coverage(source=SOURCE) for p in (painting, palace, museum)}
    result = price([painting, palace, museum], tariff=catalog(coverage, price="300"))
    assert result.purchase.covered_place_ids == ((2, 1, 3) if parent_first else (1, 2, 3))
    assert result.purchase.charge_day == 1
    assert result.comparison.verified_single_tickets_try == D("1150")
    assert result.comparison.verified_saving_try == D("850")
    assert result.total.known_try == D("475")


def test_painting_museum_does_not_start_card_if_the_paid_parent_is_outside_the_window():
    painting = visit(1, "150", identity=PAINTING)
    palace = visit(2, "950", identity=DOLMABAHCE, day=7)
    museums = [visit(3, "1200", day=2), visit(4, "1200", day=3)]
    coverage = {p.identity: Coverage(source=SOURCE) for p in (painting, palace, *museums)}
    result = price([painting, palace, *museums], tariff=catalog(coverage))
    assert result.purchase.charge_day == 2
    assert result.purchase.covered_place_ids == (3, 4)
    assert result.visits[0].admission == "shared_ticket"


def test_museumpass_expires_at_istanbul_midnight_after_the_fifth_calendar_day():
    visits = [
        replace(visit(1, "1400"), arrival=datetime(2026, 12, 19, 21, tzinfo=UTC)),
        replace(visit(2, "1200", day=5), arrival=datetime(2026, 12, 24, 14, tzinfo=UTC)),
        replace(visit(3, "1000", day=6), arrival=datetime(2026, 12, 24, 21, tzinfo=UTC)),
    ]
    result = price(visits, tariff=catalog(code="museum_pass_istanbul", policy=MUSEUMPASS_VALIDITY))
    assert result.purchase.covered_place_ids == (1, 2)
    assert result.purchase.valid_until == visits[2].arrival
    assert not result.purchase.inclusive_end


def test_museumpass_product_policy_rejects_an_elapsed_window():
    with pytest.raises(ValueError, match="five Istanbul calendar days"):
        catalog(code="museum_pass_istanbul", policy=ValidityPolicy("elapsed_minutes", 7200))


def test_night_and_venue_cutoff_preserve_tickets_and_leave_mandatory_admission_unknown():
    visits = [
        visit(1, "1200", minutes=494),
        visit(2, "1000", minutes=495),
        visit(3, "900", minutes=540),
        visit(4, "100", minutes=540),
        visit(5, "900", minutes=539),
    ]
    coverage = {
        ("node", 1): Coverage(source=SOURCE, latest_entry_minute=1094),
        ("node", 2): Coverage(source=SOURCE, latest_entry_minute=1094),
        ("node", 3): Coverage(source=SOURCE),
        ("node", 4): Coverage("mandatory", source=SOURCE),
        ("node", 5): Coverage(source=SOURCE),
    }
    result = price(visits, tariff=catalog(coverage, price="300"))
    assert result.mandatory
    assert not result.total.complete
    # The late card-only visit 4 stays unknown; 1 and 5 are still compared (#221, 20 Dec).
    assert result.purchase.covered_place_ids == (1, 5)
    assert result.comparison.verified_saving_try == D("1800")
    assert [v.effective_admission_try for v in result.visits] == [0, 1000, 900, None, 0]
    optional = price(visits[:3] + visits[4:], tariff=catalog(coverage, price="300"))
    assert optional.purchase.covered_place_ids == (1, 5)
    assert optional.comparison.verified_saving_try == D("1800")


@pytest.mark.parametrize(
    ("last_entry", "minutes", "covered"),
    [
        ({}, 539, True),  # 18:59
        ({}, 540, False),  # 19:00
        ({}, 541, False),  # 19:01
        ({"latest_entry_minute": 1125}, 524, True),  # 18:44, last entry 18:45
        ({"latest_entry_minute": 1125}, 525, True),  # 18:45
        ({"latest_entry_minute": 1125}, 526, False),  # 18:46
    ],
)
def test_the_card_covers_an_entry_before_19_00_and_until_the_last_entry(
    last_entry, minutes, covered
):
    """FR-70: three points around 19:00 and around a museum's earlier last entry."""
    coverage = {("node", n): Coverage(source=SOURCE, **last_entry) for n in (1, 2)}
    result = price([visit(1, "3000"), visit(2, "500", minutes=minutes)], tariff=catalog(coverage))
    assert result.purchase.covered_place_ids == ((1, 2) if covered else (1,))


def two_museums_and_a_late_card_only_visit():
    """İbrahim's example on #221: museums for 2,100 TL and a card-only visit after its cutoff."""
    visits = [visit(1, "1100"), visit(2, "1000"), visit(3, "100", minutes=300)]
    coverage = {
        ("node", 1): Coverage(source=SOURCE),
        ("node", 2): Coverage(source=SOURCE),
        ("node", 3): Coverage("mandatory", source=SOURCE, latest_entry_minute=840),
    }
    return visits, coverage


def test_a_late_card_only_visit_does_not_hide_the_comparison_of_the_others():
    """FR-35, FR-70: "at least 2,100 TL" would be wrong, because the card costs 300 TL."""
    visits, coverage = two_museums_and_a_late_card_only_visit()
    result = price(visits, tariff=catalog(coverage, price="300"))
    assert result.selected_option == "card"
    assert result.purchase.covered_place_ids == (1, 2)
    assert result.comparison.verified_single_tickets_try == D("2100")
    assert result.comparison.verified_saving_try == D("1800")
    assert [v.admission for v in result.visits] == ["card", "card", "unknown"]
    assert [v.requires_card for v in result.visits] == [False, False, True]
    assert result.total.known_try == D("475")  # the card and 7 days of transport
    assert not result.total.complete  # only visit 3 is unknown
    assert result.explanation.code == "card_cheaper"
    assert result.explanation.verified_saving_try == D("1800")


def test_a_late_card_only_visit_leaves_cheaper_single_tickets_as_they_are():
    visits, coverage = two_museums_and_a_late_card_only_visit()
    result = price(visits, tariff=catalog(coverage, price="2100"))
    assert result.selected_option == "single_tickets"
    assert result.comparison.verified_saving_try is None
    assert [v.effective_admission_try for v in result.visits] == [1100, 1000, None]
    assert not result.total.complete
    assert result.explanation.code == "single_tickets"


def test_a_late_card_only_visit_without_a_comparison_is_explained_as_unpriced():
    visits, coverage = two_museums_and_a_late_card_only_visit()
    result = price(visits[1:], tariff=catalog(coverage, price="1000"))  # not cheaper than visit 2
    assert result.purchase is None
    assert result.comparison is None
    assert [v.effective_admission_try for v in result.visits] == [1000, None]
    assert result.explanation.code == "mandatory_card_unpriced"


def test_a_card_only_visit_in_time_still_needs_the_card_when_another_is_late():
    visits, coverage = two_museums_and_a_late_card_only_visit()
    coverage[("node", 2)] = Coverage("mandatory", source=SOURCE)
    result = price(visits, tariff=catalog(coverage, price="3000"))
    assert result.purchase.covered_place_ids == (1, 2)
    assert result.comparison is None
    assert [v.effective_admission_try for v in result.visits] == [0, 0, None]
    assert result.explanation.code == "mandatory_card"


def test_the_cards_days_include_a_card_only_visit_in_time():
    """The card's 5 days would start at place 1 on day 1, but place 3 on day 7 needs the card."""
    visits, coverage = two_museums_and_a_late_card_only_visit()
    visits[2] = visit(3, "100", day=7)
    result = price(visits, tariff=catalog(coverage, price="300"))
    assert result.purchase.charge_day == 7
    assert result.purchase.covered_place_ids == (3,)
    assert [v.effective_admission_try for v in result.visits] == [1100, 1000, 0]


@pytest.mark.parametrize("card_price", ["300", "3000"])
def test_boat_already_in_planned_fee_is_paid_once_and_never_counts_as_savings(card_price):
    boat = AdditionalCharge(code="boat", quote=fee("110"), included_in_original_fee=True)
    visits = [visit(1, "110", charges=(boat,)), visit(2, "900"), visit(3, "800")]
    result = price(visits, tariff=catalog(price=card_price))
    assert result.visits[0].original_fee.amount_try == D("110")
    assert result.visits[0].effective_admission_try == 0
    assert result.visits[0].additional_charges == (boat,)
    assert result.comparison.verified_single_tickets_try == D("1700")
    assert result.total.known_try == (D("585") if card_price == "300" else D("1985"))


def test_explanation_has_a_code_card_id_and_amounts_without_persisted_sentences():
    result = price([visit(1, "1100"), visit(2, "1200")])
    assert result.explanation.model_dump(exclude_none=True) == {
        "code": "card_cheaper",
        "card_code": "fixture",
        "card_price_try": D("2000"),
        "verified_single_tickets_try": D("2300"),
        "verified_card_option_try": D("2000"),
        "verified_saving_try": D("300"),
    }


def day_route(*stops):
    """One day of visits: (place id, arrival minute)."""
    return Route(
        days=[
            RouteDay(
                day_number=1,
                stops=[
                    RouteStop(
                        position=i,
                        kind="visit",
                        place_id=place_id,
                        arrival_minute=minute,
                        departure_minute=minute + 30,
                    )
                    for i, (place_id, minute) in enumerate(stops, 1)
                ],
            )
        ],
        total_cost_try=D(0),
        total_travel_minutes=0,
    )


def day_pricing(route, fees, tariff):
    """Price a one-day route through the cost check; `fees` maps a place to (identity, amount)."""
    places = {
        place_id: PlaceFees(
            (FeeRow("foreign", D(amount), "TRY", False, SOURCE.source_url, SOURCE.checked_at),),
            None,
            identity=identity,
        )
        for place_id, (identity, amount) in fees.items()
    }
    return check_costs(
        route,
        places=places,
        visitor_type="foreign",
        budget_try=D(100000),
        plan=DayPlanCosts(D(0), D(0), D(0)),
        eur_try_rate=D(40),
        start_date=START.date(),
        catalog=tariff,
    ).route.admission_pricing


@pytest.mark.parametrize("cutoff", [None, 1094])
def test_an_arrival_after_midnight_is_still_after_the_days_cutoff(cutoff):
    """Minute 1500 is 01:00 of the next date, but the trip day began at minute 0."""
    coverage = {
        ("node", 1): Coverage(source=SOURCE),
        ("node", 2): Coverage(source=SOURCE, latest_entry_minute=cutoff),
    }
    fees = {1: (("node", 1), "1200"), 2: (("node", 2), "900")}
    result = day_pricing(day_route((1, 600), (2, 1500)), fees, catalog(coverage, price="300"))
    assert result.purchase is not None
    assert result.purchase.covered_place_ids == (1,)
    assert [v.admission for v in result.visits] == ["card", "single_ticket"]
    assert result.total.known_try == D("1200")


def test_hagia_irene_after_midnight_is_still_on_topkapis_day():
    tariff = AdmissionCatalog(shared_tickets=SHARED_TICKETS)
    fees = {1: (TOPKAPI, "2750"), 2: (IRENE, "1050")}
    result = day_pricing(day_route((1, 600), (2, 1460)), fees, tariff)
    assert [v.admission for v in result.visits] == ["single_ticket", "shared_ticket"]
    assert result.total.known_try == D("2750")
