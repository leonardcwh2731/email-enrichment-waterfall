"""Prospeo via AnyAPI: LinkedIn URL (+ name, domain) -> email. Billed on every call."""

from __future__ import annotations

from email_waterfall.adapters._finder import GatewayFinder
from email_waterfall.adapters.monid import output_data
from email_waterfall.models import Contact, FinderResult
from email_waterfall.providers import PER_CALL


class ProspeoAnyApiFinder(GatewayFinder):
    """Calls AnyAPI `/person_enrichment.prospeo` through Monid."""

    name = "prospeo_anyapi"
    billing = PER_CALL

    def find(self, contact: Contact, domain: str) -> FinderResult:
        """Masked or unrevealed addresses are treated as a miss, never written."""
        if not contact.linkedin_url and not (contact.first_name and contact.last_name and domain):
            return FinderResult(reason="no_identifiers")
        body = {"linkedinUrl": contact.linkedin_url, "firstName": contact.first_name,
                "lastName": contact.last_name, "companyWebsite": domain}
        run, miss = self._call("anyapi", "/person_enrichment.prospeo",
                               body={k: v for k, v in body.items() if v})
        if run is None:
            return miss
        em = output_data(run).get("email") or {}
        email = str(em.get("email") or "").strip().lower()
        if not email or em.get("revealed") is False or "*" in email:
            return FinderResult(reason="no_revealed_email")
        says_verified = str(em.get("status") or "").upper() == "VERIFIED"
        return FinderResult(email=email, provider_says_verified=says_verified)
