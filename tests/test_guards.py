from __future__ import annotations

import pytest

from email_waterfall.guards import (
    address_names_person,
    candidate_rejection,
    domain_belongs_to_company,
    normalize_domain,
)


@pytest.mark.parametrize("local", ["dana", "okafor", "dana.okafor", "dokafor", "danao", "do"])
def test_address_names_person_accepts_name_forms(local):
    assert address_names_person(f"{local}@acme.example", "Dana Okafor")


def test_nickname_is_accepted():
    assert address_names_person("mike.reyes@acme.example", "Michael Reyes")


@pytest.mark.parametrize("local", ["info", "sales", "hello", "team"])
def test_role_mailbox_never_names_a_person(local):
    assert not address_names_person(f"{local}@acme.example", "Dana Okafor")


def test_someone_else_is_rejected():
    assert not address_names_person("pat.lee@acme.example", "Dana Okafor")


def test_titles_are_ignored_in_the_name():
    assert address_names_person("dana@acme.example", "Dr Dana Okafor MBA")


def test_domain_matches_company_token():
    assert domain_belongs_to_company("acmestudio.example", "Acme Studio")


def test_two_letter_label_needs_initials():
    assert domain_belongs_to_company("wk.example", "Whitfield & Kerr")
    assert not domain_belongs_to_company("wk.example", "Hollis Group")


def test_in_order_abbreviation_of_one_word():
    assert domain_belongs_to_company("nthwnd.example", "Northwind")


def test_unrelated_domain_rejected():
    assert not domain_belongs_to_company("bluepeakfoods.example", "Acme Studio")


def test_no_company_means_nothing_to_contradict():
    assert domain_belongs_to_company("anything.example", "")


def test_normalize_domain_strips_url_parts():
    assert normalize_domain("https://www.Acme.example/careers") == "acme.example"


@pytest.mark.parametrize("email,why", [
    ("dana@bit.ly", "shortener_domain"),
    ("dana@gmail.com", "not_current_company"),
    ("dana@bluepeak.example", "not_current_company"),
    ("info@acmestudio.example", "does_not_name_person"),
])
def test_candidate_rejection_reasons(email, why):
    assert candidate_rejection(email, "Dana Okafor", "Acme Studio") == why


def test_refused_stale_domain_is_rejected_first():
    why = candidate_rejection("dana@wk.example", "Dana Okafor", "Whitfield Kerr",
                              refused_domain="wk.example")
    assert why == "stale_domain_refused"


def test_free_mail_fails_the_company_match_not_a_separate_check():
    assert not domain_belongs_to_company("gmail.com", "Acme Studio")
    assert candidate_rejection("dana@gmail.com", "Dana Okafor", "Acme Studio") == \
        "not_current_company"
