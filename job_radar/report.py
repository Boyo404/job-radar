"""Turn the matches into a Markdown report and an optional CSV file."""

import csv
import io
from datetime import datetime

from .models import Match

LOCATION_LABEL = {"mexico": "Mexico", "latam": "LatAm / Americas", "check": "Remote, check country"}


def _cell(text: str) -> str:
    return (text or "").replace("|", "/").replace("\n", " ").strip()


def to_markdown(matches: list[Match], errors: dict[str, str], generated: datetime) -> str:
    new = [m for m in matches if m.is_new]
    lines = [
        f"# Job radar — {generated:%Y-%m-%d %H:%M}",
        "",
        f"{len(matches)} matching jobs, {len(new)} new since the last run.",
        "",
    ]
    if matches:
        lines += [
            "| New | Score | Company | Title | Where | Published | Salary | Notes |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for m in matches:
            published = f"{m.job.published:%Y-%m-%d}" if m.job.published else "?"
            notes = "; ".join(m.warnings)
            lines.append(
                f"| {'yes' if m.is_new else ''} | {m.score} | {_cell(m.job.company)} "
                f"| [{_cell(m.job.title)}]({m.job.url}) | {LOCATION_LABEL[m.location_status]} "
                f"| {published} | {_cell(m.job.salary)} | {_cell(notes)} |"
            )
    if errors:
        lines += ["", "## Boards that could not be read", ""]
        lines += [f"- {board}: {message}" for board, message in sorted(errors.items())]
    lines += [
        "",
        "Apply only through the company's own careers page. A note in the last column is a reason",
        "to read the posting carefully, not proof of a scam.",
        "",
    ]
    return "\n".join(lines)


def to_csv(matches: list[Match]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["new", "score", "source", "company", "title", "url", "where",
                     "locations", "published", "salary", "keywords", "notes"])
    for m in matches:
        writer.writerow([
            "yes" if m.is_new else "", m.score, m.job.source, m.job.company, m.job.title,
            m.job.url, LOCATION_LABEL[m.location_status], "; ".join(m.job.locations),
            f"{m.job.published:%Y-%m-%d}" if m.job.published else "", m.job.salary,
            ", ".join(m.matched_keywords), "; ".join(m.warnings),
        ])
    return buffer.getvalue()
