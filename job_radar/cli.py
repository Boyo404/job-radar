"""Command line entry point: python -m job_radar --config config.toml"""

import argparse
import json
import sys
import time
import tomllib
from datetime import datetime, timezone
from pathlib import Path

from .filters import evaluate
from .report import to_csv, to_markdown
from .sources import SourceError, load_board


def load_seen(path: Path) -> set[str]:
    """Jobs from earlier runs. A missing or damaged file starts fresh."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    return set(data) if isinstance(data, list) else set()


def board_lists(config: dict) -> dict[str, list[str]]:
    """The [boards] table, accepting greenhouse = "gitlab" as well as ["gitlab"]."""
    boards = config.get("boards", {})
    return {source: [names] if isinstance(names, str) else list(names) for source, names in boards.items()}


def save_seen(path: Path, keys: set[str]) -> None:
    path.write_text(json.dumps(sorted(keys), indent=0), encoding="utf-8")


def run(config: dict, offline_dir=None, seen_path=None, now=None, pause=0.5, save=True):
    """Read every board, filter, and return (matches, errors). No printing here.

    With save=False the seen file is only read, and the caller saves it after
    the report is written, so a failed write never hides jobs.
    """
    rules = config.get("rules", {})
    matches, errors = [], {}
    seen = load_seen(seen_path) if seen_path else set()

    for source, boards in board_lists(config).items():
        for board in boards:
            try:
                jobs = load_board(source, board, offline_dir)
            except SourceError as error:
                errors[f"{source}/{board}"] = str(error)
                continue
            for job in jobs:
                match = evaluate(job, rules, now=now)
                if match:
                    match.is_new = job.key not in seen
                    matches.append(match)
            if offline_dir is None and pause:
                time.sleep(pause)   # be polite to the public APIs

    matches.sort(key=lambda m: (not m.is_new, -m.score, m.job.company, m.job.title))
    if seen_path and save:
        save_seen(seen_path, seen | {m.job.key for m in matches})
    return matches, errors


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="job_radar",
        description="Find remote jobs open to Mexico on public Greenhouse, Lever, Ashby and Workable boards.",
    )
    parser.add_argument("--config", default="config.toml", help="TOML file with boards and rules")
    parser.add_argument("--out", default="report.md", help="Markdown report to write")
    parser.add_argument("--csv", help="also write a CSV file")
    parser.add_argument("--seen", default=".seen.json",
                        help="file that remembers jobs from earlier runs ('' to disable)")
    parser.add_argument("--offline", metavar="DIR", help="read saved JSON files instead of the internet")
    parser.add_argument("--only-new", action="store_true", help="leave out jobs seen in earlier runs")
    args = parser.parse_args(argv)

    try:
        config = tomllib.loads(Path(args.config).read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as error:
        print(f"Could not read the config: {error}", file=sys.stderr)
        return 2

    seen_path = Path(args.seen) if args.seen else None
    matches, errors = run(
        config,
        offline_dir=Path(args.offline) if args.offline else None,
        seen_path=seen_path,
        save=False,
    )
    all_keys = {m.job.key for m in matches}
    if args.only_new:
        matches = [m for m in matches if m.is_new]

    now = datetime.now(timezone.utc).astimezone()
    Path(args.out).write_text(to_markdown(matches, errors, now), encoding="utf-8")
    if args.csv:
        Path(args.csv).write_text(to_csv(matches), encoding="utf-8", newline="")
    if seen_path:
        save_seen(seen_path, load_seen(seen_path) | all_keys)

    new_count = sum(m.is_new for m in matches)
    print(f"{len(matches)} matches ({new_count} new), {len(errors)} boards with errors -> {args.out}")
    for board, message in sorted(errors.items()):
        print(f"  ! {board}: {message}")
    total_boards = sum(len(b) for b in board_lists(config).values())
    return 1 if total_boards and len(errors) == total_boards else 0
