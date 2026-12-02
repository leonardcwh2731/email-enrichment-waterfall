"""Serper (Google search API): find a company's own domain from its name.

Used only when neither the stored company domain nor the work-email domain belongs to the
current company. Directories, social networks and job boards are skipped.
"""

from __future__ import annotations

import json
import os
import re
import urllib.request
from typing import Any, Callable, Dict, Optional

SERPER_URL = "https://google.serper.dev/search"
_SKIP = ("linkedin.com", "facebook.com", "instagram.com", "twitter.com", "x.com",
         "wikipedia.org", "crunchbase.com", "glassdoor.com", "indeed.com", "bloomberg.com",
         "zoominfo.com", "youtube.com", "yelp.com")
_HOST = re.compile(r"https?://(?:www\.)?([a-z0-9-]+(?:\.[a-z0-9-]+)+)", re.I)

Post = Callable[[str, Dict[str, Any], Dict[str, str]], Dict[str, Any]]


def _urllib_post(url: str, body: Dict[str, Any], headers: Dict[str, str]) -> Dict[str, Any]:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers,
                                 method="POST")
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read() or b"{}")


class SerperDomainLookup:
    """Returns the first organic result's host that is not a directory, or ''."""

    name = "serper"

    def __init__(self, api_key: Optional[str] = None, post: Optional[Post] = None) -> None:
        self.api_key = api_key if api_key is not None else os.environ.get("SERPER_API_KEY", "")
        self._post = post or _urllib_post

    def find_domain(self, company_name: str) -> str:
        """Search '<company> official website' and return a bare host."""
        if not self.api_key or not company_name.strip():
            return ""
        try:
            data = self._post(SERPER_URL, {"q": f"{company_name} official website", "num": 5},
                              {"X-API-KEY": self.api_key, "Content-Type": "application/json"})
        except Exception:  # noqa: BLE001 - a failed lookup just means "no domain"
            return ""
        for hit in data.get("organic") or []:
            m = _HOST.match(str(hit.get("link") or ""))
            host = m.group(1).lower() if m else ""
            if host and not any(host == s or host.endswith("." + s) for s in _SKIP):
                return host
        return ""
