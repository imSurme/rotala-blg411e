from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest

from app.route_engine.admission_catalog import (
    SHARED_TICKETS,
    AdmissionCatalog,
    CardPolicy,
    Coverage,
    ValidityPolicy,
)
from app.route_engine.admissions import AdmissionVisit, price_admissions
from app.schemas.admission_pricing import AdditionalCharge, FeeQuote, SourceEvidence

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


def catalog(coverage=None, *, price="2000", currency="TRY", policy=None, visitor="foreign"):
    card = CardPolicy(
        code="fixture",
        amount=None if price is None else D(price),
        currency=currency,
        source=SOURCE,
        validity=policy or ValidityPolicy("calendar_days", 5),
        coverage=coverage
        if coverage is not None
        else {("node", n): Coverage(source=SOURCE) for n in range(1, 8)},
    )
    return AdmissionCatalog(shared_tickets=SHARED_TICKETS, cards={visitor: card})


def price(visits, *, tariff=None, visitor="foreign", previous=None, rate="40"):
    return price_admissions(
        visits,
        visitor_type=visitor,
        catalog=tariff or catalog(),
        previous_purchase=previous,
        eur_try_rate=D(rate),
        transport_per_day_try={day: D("25") for day in range(1, 8)},
    )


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
        (["3000"], "single_tickets", None),
    ],
)
def test_optional_comparison_threshold_and_cheaper_option(amounts, selection, saving):
    result = price([visit(i, amount) for i, amount in enumerate(amounts, 1)])
    assert result.selected_option == selection
    assert (result.comparison is None) is (len(amounts) == 1)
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
