"""Download public job boards and convert each one into Job objects.

All four boards expose public, unauthenticated JSON endpoints that the
companies themselves publish for their careers pages:

- Greenhouse: https://boards-api.greenhouse.io/v1/boards/<board>/jobs?content=true
- Lever:      https://api.lever.co/v0/postings/<board>?mode=json
- Ashby:      https://api.ashbyhq.com/posting-api/job-board/<board>?includeCompensation=true
- Workable:   https://apply.workable.com/api/v1/widget/accounts/<board>?details=true
"""

import html
import http.client
import json
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from .models import Job

USER_AGENT = "job-radar/0.1 (personal job search tool)"
TIMEOUT_SECONDS = 20

URLS = {
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true",
    "lever": "https://api.lever.co/v0/postings/{board}?mode=json",
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/{board}?includeCompensation=true",
    "workable": "https://apply.workable.com/api/v1/widget/accounts/{board}?details=true",
}


class SourceError(Exception):
    """A board could not be read. The run continues with the other boards."""


def fetch_json(url: str, retries: int = 1):
    """GET a URL and parse JSON. Retries once on network errors and 5xx."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            if error.code == 404:
                raise SourceError("board not found (404): check the board name") from error
            if error.code < 500 or attempt == retries:
                raise SourceError(f"HTTP {error.code}") from error
        except (urllib.error.URLError, TimeoutError) as error:
            if attempt == retries:
                raise SourceError(f"network error: {error}") from error
        except ValueError as error:      # bad JSON or bad text encoding
            raise SourceError("the response was not JSON") from error
        except (OSError, http.client.HTTPException) as error:   # connection reset, incomplete read
            if attempt == retries:
                raise SourceError(f"connection error: {error}") from error
        time.sleep(2)


def html_to_text(raw: str) -> str:
    """Greenhouse sends HTML escaped twice; turn it into plain text.
    Paragraphs, list items and line breaks become one line each, so a
    sentence in one bullet is never read as part of the next one."""
    text = html.unescape(html.unescape(raw or ""))
    text = re.sub(r"\s+", " ", text)     # line breaks in the HTML source are just spaces
    text = re.sub(r"(?i)<br\s*/?>|</(?:li|p|div|h[1-6])\s*>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r" *\n[ \n]*", "\n", text).strip()


def parse_date(value) -> Optional[datetime]:
    """Accept ISO 8601 strings or Lever's milliseconds since 1970."""
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value / 1000, tz=timezone.utc)
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def remote_from_text(*texts: str) -> Optional[bool]:
    joined = " ".join(t for t in texts if t).lower()
    return True if "remote" in joined or "remoto" in joined else None


def normalize_greenhouse(data: dict, company: str) -> list[Job]:
    jobs = []
    for item in data.get("jobs", []):
        location = (item.get("location") or {}).get("name", "")
        offices = [o.get("name", "") for o in item.get("offices") or [] if o.get("name")]
        jobs.append(Job(
            source="greenhouse",
            company=company,
            job_id=str(item.get("id", "")),
            title=item.get("title", ""),
            url=item.get("absolute_url", ""),
            locations=[l for l in [location, *offices] if l],
            remote=remote_from_text(location),
            published=parse_date(item.get("first_published") or item.get("updated_at")),
            description=html_to_text(item.get("content", "")),
        ))
    return jobs


def normalize_lever(data: list, company: str) -> list[Job]:
    jobs = []
    for item in data:
        categories = item.get("categories") or {}
        locations = list(categories.get("allLocations") or [])
        if categories.get("location") and categories["location"] not in locations:
            locations.insert(0, categories["location"])
        if item.get("country"):
            locations.append(item["country"])
        workplace = (item.get("workplaceType") or "").lower()
        salary = item.get("salaryRange") or {}
        salary_text = ""
        if salary.get("min") and salary.get("max"):
            salary_text = f"{salary.get('currency', '')} {salary['min']:,}–{salary['max']:,} {salary.get('interval', '')}".strip()
        jobs.append(Job(
            source="lever",
            company=company,
            job_id=str(item.get("id", "")),
            title=item.get("text", ""),
            url=item.get("hostedUrl", ""),
            locations=locations,
            remote=True if workplace == "remote" else (False if workplace in ("onsite", "on-site", "hybrid") else None),
            published=parse_date(item.get("createdAt")),
            salary=salary_text,
            description=" ".join(filter(None, [item.get("descriptionPlain"), item.get("additionalPlain")])),
        ))
    return jobs


def normalize_ashby(data: dict, company: str) -> list[Job]:
    jobs = []
    for item in data.get("jobs", []):
        if item.get("isListed") is False:
            continue
        locations = [item.get("location", "")]
        locations += [s.get("location", "") for s in item.get("secondaryLocations") or []]
        compensation = item.get("compensation") or {}
        jobs.append(Job(
            source="ashby",
            company=company,
            job_id=str(item.get("id", "")),
            title=item.get("title", ""),
            url=item.get("jobUrl", ""),
            locations=[l for l in locations if l],
            remote=item.get("isRemote"),
            published=parse_date(item.get("publishedAt")),
            salary=compensation.get("compensationTierSummary") or "",
            description=item.get("descriptionPlain", ""),
        ))
    return jobs


def normalize_workable(data: dict, company: str) -> list[Job]:
    jobs = []
    for item in data.get("jobs", []):
        places = [", ".join(filter(None, [l.get("city"), l.get("region"), l.get("country")]))
                  for l in item.get("locations") or [] if not l.get("hidden")]
        if not places:
            places = [", ".join(filter(None, [item.get("city"), item.get("state"), item.get("country")]))]
        jobs.append(Job(
            source="workable",
            company=company,
            job_id=str(item.get("shortcode", "")),
            title=item.get("title", ""),
            url=item.get("url", ""),
            locations=[p for p in places if p],
            remote=item.get("telecommuting"),
            published=parse_date(item.get("published_on") or item.get("created_at")),
            description=html_to_text(item.get("description", "")),
        ))
    return jobs


NORMALIZERS: dict[str, Callable[..., list[Job]]] = {
    "greenhouse": normalize_greenhouse,
    "lever": normalize_lever,
    "ashby": normalize_ashby,
    "workable": normalize_workable,
}


def load_board(source: str, board: str, offline_dir: Optional[Path] = None) -> list[Job]:
    """Read one board, from the internet or from a saved JSON file.

    With offline_dir, the file <offline_dir>/<source>_<board>.json is used
    instead of the network. The tests and the demo use this.
    """
    if source not in NORMALIZERS:
        raise SourceError(f"unknown source '{source}' (use {', '.join(NORMALIZERS)})")
    if offline_dir is not None:
        path = Path(offline_dir) / f"{source}_{board}.json"
        if not path.exists():
            raise SourceError(f"no saved file {path.name}")
        data = json.loads(path.read_text(encoding="utf-8"))
    else:
        data = fetch_json(URLS[source].format(board=board))
    try:
        return NORMALIZERS[source](data, board)
    except (AttributeError, TypeError, ValueError, KeyError) as error:
        # The board answered, but not in the expected shape (for example an
        # error message instead of a list of jobs).
        raise SourceError(f"unexpected data format: {error}") from error
