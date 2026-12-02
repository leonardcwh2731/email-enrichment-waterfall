"""Hunter: name + domain (+ LinkedIn handle) -> email. Charged only when an address is found."""

from __future__ import annotations

from email_waterfall.adapters._finder import GatewayFinder
from email_waterfall.adapters.monid import output_data
from email_waterfall.models import Contact, FinderResult
from email_waterfall.providers import FREE_ON_MISS


def linkedin_handle(url: str) -> str:
    """'https://www.linkedin.com/in/some-one/' -> 'some-one'."""
    if "/in/" not in (url or ""):
        return ""
    return url.split("/in/", 1)[1].strip("/").split("/")[0].split("?")[0]


class HunterFinder(GatewayFinder):
    """Calls Hunter `/email-finder` through Monid. Needs a domain."""

    name = "hunter"
    billing = FREE_ON_MISS

    def find(self, contact: Contact, domain: str) -> FinderResult:
        """Look up by name and domain; the LinkedIn handle sharpens the match."""
        if not domain:
            return FinderResult(reason="no_domain")
        query = {"domain": domain, "first_name": contact.first_name,
                 "last_name": contact.last_name, "linkedin_handle": linkedin_handle(
                     contact.linkedin_url)}
        run, miss = self._call("hunterio", "/email-finder",
                               query={k: v for k, v in query.items() if v})
        if run is None:
            return miss
        data = output_data(run)
        email = str(data.get("email") or "").strip().lower()
        if not email:
            return FinderResult(reason="no_match")
        status = str((data.get("verification") or {}).get("status") or "").lower()
        return FinderResult(email=email, provider_says_verified=status == "valid")
