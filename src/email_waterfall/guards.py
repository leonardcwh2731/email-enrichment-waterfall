"""Guards applied to every candidate address, whatever provider found it.

A provider's answer is only a candidate. Before it can be verified it must:
  * not sit on a URL-shortener domain,
  * sit on a domain that belongs to the person's CURRENT company (a personal webmail
    address fails this test like any other unrelated domain; there is no separate check),
  * name the person (name token, initials or nickname), never a role mailbox.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Iterable, List

SHORTENER_DOMAINS = frozenset({
    "bit.ly", "bitly.com", "t.co", "t.ly", "tinyurl.com", "ow.ly", "buff.ly", "goo.gl",
    "goo.gle", "is.gd", "lnkd.in", "rebrand.ly", "cutt.ly", "rb.gy", "linktr.ee", "dub.sh",
})

FREE_MAIL_DOMAINS = frozenset({
    "gmail.com", "googlemail.com", "yahoo.com", "hotmail.com", "outlook.com", "live.com",
    "icloud.com", "me.com", "aol.com", "proton.me", "protonmail.com",
})

ROLE_LOCAL_PARTS = frozenset({
    "info", "hello", "contact", "team", "admin", "office", "sales", "support", "hi",
    "mail", "press", "jobs", "careers", "help", "billing", "noreply", "no-reply",
})

# example values: a short nickname table; production uses a longer one.
NICKNAMES = {
    "michael": ("mike",), "william": ("will", "bill"), "robert": ("rob", "bob"),
    "katherine": ("kate", "katie"), "elizabeth": ("liz", "beth"), "jennifer": ("jen",),
    "christopher": ("chris",), "alexander": ("alex",), "alexandra": ("alex",),
    "samuel": ("sam",), "thomas": ("tom",), "daniel": ("dan",), "matthew": ("matt",),
}

_COMPANY_STOPWORDS = frozenset({
    "the", "of", "and", "a", "an", "inc", "llc", "ltd", "co", "corp", "company",
    "group", "holdings", "global", "international", "plc", "gmbh",
})
_TITLE_TOKENS = frozenset({"dr", "mr", "mrs", "ms", "jr", "sr", "mba", "phd"})


def fold(text: str) -> str:
    """Lowercase and strip accents (domains are ASCII)."""
    norm = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in norm if not unicodedata.combining(c)).lower()


def normalize_domain(raw: str) -> str:
    """Return a bare host: no scheme, no www, no path or port."""
    d = (raw or "").strip().lower()
    d = re.sub(r"^https?://", "", d).split("/")[0].split(":")[0]
    return d[4:] if d.startswith("www.") else d


def domain_of(email: str) -> str:
    """Domain part of an address, lowercased; '' if there is none."""
    email = (email or "").strip().lower()
    return email.rsplit("@", 1)[1] if "@" in email else ""


def is_shortener(domain: str) -> bool:
    """True for URL-shortener domains (nobody has a mailbox at bit.ly)."""
    return normalize_domain(domain) in SHORTENER_DOMAINS


def is_free_mail(domain: str) -> bool:
    """True for personal webmail domains (they say nothing about the employer).

    Used only for addresses already on the record (stale check, own-domain fallback),
    never to reject a provider's candidate.
    """
    return normalize_domain(domain) in FREE_MAIL_DOMAINS


def company_words(company: str) -> List[str]:
    """All alphanumeric words of a company name, stopwords removed."""
    words = re.split(r"[^a-z0-9]+", fold(company))
    return [w for w in words if w and w not in _COMPANY_STOPWORDS]


def _main_label(domain: str) -> str:
    labels = normalize_domain(domain).split(".")
    label = labels[-2] if len(labels) >= 2 else labels[0]
    return label.replace("-", "")


def _is_subsequence(short: str, long: str) -> bool:
    it = iter(long)
    return all(ch in it for ch in short)


def abbreviates(label: str, words: Iterable[str]) -> bool:
    """True when `label` is the initials of the words, or an in-order abbreviation of one word.

    'wk' -> Whitfield Kerr (initials); 'nthwnd' -> Northwind (letters in order, same first letter).
    """
    words = list(words)
    if not label or not words:
        return False
    if len(words) >= 2 and label == "".join(w[0] for w in words):
        return True
    if len(label) < 3:
        return False
    return any(w[0] == label[0] and _is_subsequence(label, w) for w in words)


def domain_belongs_to_company(domain: str, company: str) -> bool:
    """Does this domain plausibly belong to `company`?

    No company name means nothing to contradict, so the answer is True.
    A label under 3 characters needs acronym evidence: 'wk' is accepted for
    'Whitfield & Kerr' but not for 'Hollis Group'.
    """
    d = normalize_domain(domain)
    if not d or not (company or "").strip():
        return True
    words = company_words(company)
    if not words:
        return True
    label = _main_label(d)
    if len(label) < 3:
        return abbreviates(label, words)
    long_words = [w for w in words if len(w) >= 3]
    if any(w in label or label in w for w in long_words):
        return True
    if "".join(words) in label:
        return True
    return abbreviates(label, words)


def address_names_person(email: str, full_name: str) -> bool:
    """True when the local part plausibly belongs to `full_name`.

    Accepts a name token ('dana', 'okafor'), initials ('do', 'dokafor', 'danao'),
    a known nickname, or the first three letters of the first name.
    Role mailboxes (info@, sales@) never qualify.
    """
    local_raw = fold((email or "").split("@")[0])
    if local_raw in ROLE_LOCAL_PARTS:
        return False
    local = re.sub(r"[^a-z]", "", local_raw)
    if not local or local in ROLE_LOCAL_PARTS:
        return False
    tokens = [t for t in re.split(r"[^a-z]+", fold(full_name)) if t and t not in _TITLE_TOKENS]
    if not tokens:
        return True  # nothing to test against
    if local in tokens or any(len(t) >= 3 and t in local for t in tokens):
        return True
    if any(nick in local for nick in NICKNAMES.get(tokens[0], ())):
        return True
    first, last = tokens[0], tokens[-1]
    initials = "".join(t[0] for t in tokens)
    if local == initials:
        return True
    if len(tokens) >= 2 and local in (first[0] + last, first + last[0]):
        return True
    return len(first) >= 3 and local.startswith(first[:3])


def candidate_rejection(email: str, full_name: str, company: str, refused_domain: str = "") -> str:
    """Return why a candidate address must be rejected, or '' when it passes every guard."""
    dom = domain_of(email)
    if not dom:
        return "no_domain"
    if is_shortener(dom):
        return "shortener_domain"
    if refused_domain and dom == normalize_domain(refused_domain):
        return "stale_domain_refused"
    if not domain_belongs_to_company(dom, company):
        return "not_current_company"
    if not address_names_person(email, full_name):
        return "does_not_name_person"
    return ""
