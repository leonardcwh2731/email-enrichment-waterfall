"""Real adapters with a fake transport: request shapes and response mapping, no network."""

from __future__ import annotations

from email_waterfall.adapters.bounceban import BounceBanVerifier
from email_waterfall.adapters.hunter import HunterFinder, linkedin_handle
from email_waterfall.adapters.monid import MonidGateway
from email_waterfall.adapters.prospeo_anyapi import ProspeoAnyApiFinder
from email_waterfall.adapters.reverse_contact import ReverseContactFinder
from email_waterfall.adapters.serper import SerperDomainLookup
from email_waterfall.models import Contact


def gateway(provider_status, data, sent):
    def transport(method, url, body, headers):
        sent.append((method, url, body, headers))
        return provider_status, {"status": "COMPLETED", "output": {"data": data},
                                 "providerResponse": {"httpStatus": provider_status}}
    return MonidGateway(api_key="test-key", transport=transport)


C = Contact(id="x", client_id="c", full_name="Dana Okafor",
            linkedin_url="https://www.linkedin.com/in/sample-x/")


def test_reverse_contact_request_and_professional_pick():
    sent = []
    data = {"result": [{"type": "personal", "value": "p@gmail.com"},
                       {"type": "professional", "value": "Dana@Acme.example"}]}
    out = ReverseContactFinder(gateway(200, data, sent)).find(C, "acme.example")
    assert out.email == "dana@acme.example"
    _, url, body, headers = sent[0]
    assert url.endswith("/v1/run") and headers["Authorization"] == "Bearer test-key"
    assert body["provider"] == "reversecontact" and body["endpoint"] == "/v2/contact/email"
    assert body["input"]["body"]["companyDomain"] == "acme.example"


def test_provider_404_is_a_miss_and_503_is_an_outage():
    assert ReverseContactFinder(gateway(404, {}, [])).find(C, "").reason == "no_match"
    assert HunterFinder(gateway(503, {}, [])).find(C, "acme.example").outage


def test_hunter_needs_a_domain_and_sends_the_handle():
    sent = []
    assert HunterFinder(gateway(200, {}, sent)).find(C, "").reason == "no_domain"
    HunterFinder(gateway(200, {"email": "dana@acme.example"}, sent)).find(C, "acme.example")
    assert sent[0][2]["input"]["queryParams"]["linkedin_handle"] == "sample-x"
    assert linkedin_handle("https://www.linkedin.com/in/a-b?x=1") == "a-b"


def test_prospeo_masked_address_is_never_returned():
    data = {"email": {"email": "d***@acme.example", "revealed": False}}
    assert ProspeoAnyApiFinder(gateway(200, data, [])).find(C, "").email == ""


def test_bounceban_empty_verdict_is_retried_once():
    calls = []

    def transport(method, url, body, headers):
        calls.append(1)
        status = "" if len(calls) == 1 else "good"
        data = {"items": [{"email": "a@b.example", "status": status}]}
        return 200, {"status": "COMPLETED", "output": {"data": data},
                     "providerResponse": {"httpStatus": 200}}

    v = BounceBanVerifier(MonidGateway(api_key="test-key", transport=transport))
    assert v.verify("a@b.example").status == "good"
    assert len(calls) == 2


def test_bounceban_unknown_verdict_is_an_outage():
    v = BounceBanVerifier(gateway(200, {"items": [{"email": "a@b.example", "status": "good"}]}, []))
    assert v.verify("a@b.example").status == "good"
    odd = BounceBanVerifier(gateway(200, {"status": "accept_all"}, []))
    assert odd.verify("a@b.example").outage


def test_missing_gateway_key_is_an_outage_not_a_miss():
    out = ReverseContactFinder(MonidGateway(api_key="")).find(C, "acme.example")
    assert out.outage


def test_serper_skips_directories():
    hits = {"organic": [{"link": "https://www.linkedin.com/company/acme"},
                        {"link": "https://www.acmestudio.example/about"}]}
    lookup = SerperDomainLookup(api_key="k", post=lambda url, body, headers: hits)
    assert lookup.find_domain("Acme Studio") == "acmestudio.example"
