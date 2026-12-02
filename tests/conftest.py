from __future__ import annotations

from datetime import date

import pytest

from email_waterfall import CostMeter, Waterfall
from email_waterfall.models import Contact, Position
from email_waterfall.providers import MockFinder, MockVerifier
from email_waterfall.waterfall import ContactStore


@pytest.fixture
def make_wf():
    """Build a waterfall around one contact and per-provider fixture answers."""

    def _make(contact: Contact, answers=None, verdicts=None, judge=None,
              names=("hunter", "reverse_contact")):
        """`names` defaults to the production finders; pass an optional one to include it."""
        answers = answers or {}
        finders = [MockFinder(n, {contact.id: answers.get(n, {})}) for n in names]
        verifier = MockVerifier(verdicts or {})
        meter = CostMeter(today=date(2026, 3, 2))
        store = ContactStore([contact])
        return Waterfall(store, finders, verifier, meter, judge=judge), store, meter

    return _make


@pytest.fixture
def contact():
    return Contact(id="x1", client_id="client-a", full_name="Dana Okafor",
                   company_name="Acme Studio", company_domain="acmestudio.example", tier="A",
                   positions=[Position("Northwind Media", ended=True)])
