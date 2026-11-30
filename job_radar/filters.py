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
    "fee for training or onboarding": r"\b(fee|pay|charge)\s+(?:for\s+)?(?:the\s+|a\s+|your\s+)?(training|onboarding|registration)\b",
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
    if job.remote is False:
        return None     # on-site or hybrid: not a remote job
    places = fold(" | ".join(job.locations))
    if any(contains_term(places, t) for t in country_terms):
        return "mexico"
    if any(contains_term(places, t) for t in region_terms):
        return "latam"
    if any(contains_term(places, t) for t in ambiguous_terms or []):
        return "check"
    # Remote with no country at all ("Remote", "Remote - Worldwide"): worth a check.
    # "Remote - France" names another country, so it is not open to us.
    generic = r"\b(remote|remoto|anywhere|worldwide|global|fully)\b|[\s,;|()/-]+"
    leftovers = [re.sub(generic, "", fold(place)) for place in job.locations]
    no_country = not leftovers or any(not rest for rest in leftovers)
    says_remote = re.search(r"\b(remote|remoto|anywhere|worldwide)\b", places) is not None
    if no_country and (says_remote or job.remote):
        return "check"
    return None


def find_keywords(text: str, keywords: list[str]) -> list[str]:
    """Keywords found in the text. A keyword inside a longer one that also
    matched is dropped, so "support" does not count again in "technical support"."""
    folded = fold(text)
    hits = [k for k in keywords if contains_term(folded, k)]
    return [k for k in hits if not any(k != other and contains_term(fold(other), k) for other in hits)]


_NEG = r"(?:never|not|no one will|won't|don't|can't|cannot)"
# "we will never ask you to...", "we won't request...": the whole clause after it is negated.
NEGATED_REQUEST = re.compile(r"\b" + _NEG + r"\s+(?:ever\s+)?(?:ask|request)")
# "we can't send you a check": the negation sits right before the risky phrase.
NEGATION_RIGHT_BEFORE = re.compile(r"\b" + _NEG + r"\s+$")
# Where a negation stops applying: end of a sentence or clause, or a new line.
CLAUSE_END = re.compile(r"[.!?;:]\s|\n")


def _negated(text: str, start: int) -> bool:
    """True if the phrase at `start` sits inside a negated request, or right after
    a negation, in the same clause. Any other "not" ("don't worry, just buy...")
    does not count: when in doubt, the posting is flagged."""
    clause_start = max((b.end() for b in CLAUSE_END.finditer(text, 0, start)), default=0)
    before = text[clause_start:start]
    return NEGATED_REQUEST.search(before) is not None or NEGATION_RIGHT_BEFORE.search(before) is not None


def scam_warnings(job: Job) -> list[str]:
    """A phrase is skipped only when the employer is saying it will never ask for
    it: real postings often warn "we will never ask you to buy equipment", and
    that warning is not itself a red flag. Any other negation ("don't worry, just
    buy a laptop") does not hide it. Phrases are searched in the whole text, so
    the check can only remove a flag that is negated in its own clause."""
    text = fold(job.description).replace("’", "'")
    return [label for label, pattern in SCAM_PATTERNS.items()
            if any(not _negated(text, m.start()) for m in re.finditer(pattern, text))]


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
