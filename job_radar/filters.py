"""Decide which jobs are worth a look, and flag the ones that look risky."""

import re
import unicodedata
from datetime import datetime, timedelta, timezone
from typing import Optional

from .models import Job, Match

# Phrases that real employers rarely put in a posting and that job scams
# often do. A warning means "read carefully", not "this is a scam".
SCAM_PATTERNS = {
    "asks to talk on Telegram": r"\btelegram\b",
    "interview by WhatsApp or chat app": r"interview[^.]{0,40}\b(whatsapp|signal|wechat)\b",
    "asks you to buy equipment": r"\b(purchase|buy)\b[^.]{0,40}\b(equipment|laptop|software)\b",
    "mentions a check or deposit to you": r"\b(send|mail|deposit)\b[^.]{0,30}\b(check|cheque)\b",
    "fee for training or onboarding": r"\b(fee|pay)\b[^.]{0,30}\b(training|onboarding|registration)\b",
    "asks for ID documents up front": r"\b(passport|national id|curp|ine)\b[^.]{0,40}\b(before|to apply|with your application)\b",
}


def fold(text: str) -> str:
    """Lowercase and drop accents, so 'México' matches 'mexico'."""
    text = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in text if not unicodedata.combining(c)).lower()


def contains_term(text: str, term: str) -> bool:
    return re.search(r"\b" + re.escape(fold(term)) + r"\b", text) is not None


def location_status(job: Job, country_terms: list[str], region_terms: list[str],
                    ambiguous_terms: Optional[list[str]] = None) -> Optional[str]:
    """Return "mexico", "latam", "check" or None (not open to us).

    "check" covers remote jobs with no country, and regions such as
    "North America" that often mean only the United States and Canada.
    """
    places = fold(" | ".join(job.locations))
    if any(contains_term(places, t) for t in country_terms):
        return "mexico"
    if any(contains_term(places, t) for t in region_terms):
        return "latam"
    if any(contains_term(places, t) for t in ambiguous_terms or []):
        return "check"
    if job.remote and (not places.strip() or places.strip() in ("remote", "remoto", "anywhere", "worldwide")):
        return "check"
    return None


def find_keywords(text: str, keywords: list[str]) -> list[str]:
    folded = fold(text)
    return [k for k in keywords if contains_term(folded, k)]


def scam_warnings(job: Job) -> list[str]:
    text = fold(job.description)
    return [label for label, pattern in SCAM_PATTERNS.items() if re.search(pattern, text)]


def evaluate(job: Job, rules: dict, now: Optional[datetime] = None) -> Optional[Match]:
    """Apply the config rules to one job. Returns None if it should be skipped."""
    now = now or datetime.now(timezone.utc)

    max_age = rules.get("max_age_days")
    if max_age and job.published and job.published < now - timedelta(days=max_age):
        return None

    title_hits = find_keywords(job.title, rules.get("title_keywords", []))
    if not title_hits:
        return None
    if find_keywords(job.title, rules.get("exclude_title_keywords", [])):
        return None

    status = location_status(job, rules.get("country_terms", []), rules.get("region_terms", []),
                             rules.get("ambiguous_terms", []))
    if status is None:
        return None

    body_hits = find_keywords(job.description, rules.get("bonus_keywords", []))
    penalty_hits = find_keywords(job.description, rules.get("penalty_keywords", []))

    score = 10 * len(title_hits) + 3 * len(body_hits) - 5 * len(penalty_hits)
    score += {"mexico": 10, "latam": 5, "check": 0}[status]

    warnings = scam_warnings(job)
    if penalty_hits:
        warnings.append("asks for: " + ", ".join(penalty_hits))
    if status == "check":
        warnings.append("check that Mexico is allowed: the posting does not name it")

    return Match(
        job=job,
        score=score,
        location_status=status,
        matched_keywords=title_hits + [k for k in body_hits if k not in title_hits],
        warnings=warnings,
    )
