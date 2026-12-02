"""Email enrichment waterfall: find a contact's current, deliverable work address."""

from __future__ import annotations

from email_waterfall.costs import CostMeter
from email_waterfall.models import Contact, Outcome, Position
from email_waterfall.waterfall import Waterfall

__all__ = ["Contact", "CostMeter", "Outcome", "Position", "Waterfall"]
