"""The one data shape every job board is converted into."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


@dataclass
class Job:
    source: str                 # "greenhouse", "lever", "ashby" or "workable"
    company: str                # board name as written in the config
    job_id: str
    title: str
    url: str
    locations: list[str] = field(default_factory=list)
    remote: Optional[bool] = None   # None = the board does not say
    published: Optional[datetime] = None
    salary: str = ""
    description: str = ""       # plain text, used for scoring and warnings

    @property
    def key(self) -> str:
        """Stable id across runs, used to tell new jobs from seen ones."""
        return f"{self.source}:{self.company}:{self.job_id or self.url}"


@dataclass
class Match:
    job: Job
    score: int
    location_status: str        # "mexico", "latam" or "check"
    matched_keywords: list[str]
    warnings: list[str]
    is_new: bool = True
