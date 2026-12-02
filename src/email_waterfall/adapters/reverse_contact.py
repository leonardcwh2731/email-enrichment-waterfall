"""Reverse Contact: LinkedIn URL + name + domain -> professional email. Free on a miss."""

from __future__ import annotations

from email_waterfall.adapters._finder import GatewayFinder
from email_waterfall.adapters.monid import output_data
from email_waterfall.models import Contact, FinderResult
from email_waterfall.providers import FREE_ON_MISS


class ReverseContactFinder(GatewayFinder):
    """Calls Reverse Contact `/v2/contact/email` through Monid."""

    name = "reverse_contact"
    billing = FREE_ON_MISS

    def find(self, contact: Contact, domain: str) -> FinderResult:
        """Ask for the professional address only."""
        if not contact.linkedin_url and not (contact.first_name and contact.last_name and domain):
            return FinderResult(reason="no_identifiers")
        body = {"emailType": "professional", "url": contact.linkedin_url,
                "firstName": contact.first_name, "lastName": contact.last_name,
                "companyDomain": domain}
        run, miss = self._call("reversecontact", "/v2/contact/email",
                               body={k: v for k, v in body.items() if v})
        if run is None:
            return miss
        for item in output_data(run).get("result") or []:
            if item.get("type") == "professional" and item.get("value"):
                return FinderResult(email=str(item["value"]).strip().lower())
        return FinderResult(reason="no_professional_email")
