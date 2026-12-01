# job-radar

A small command-line tool that checks the public job boards of the companies you choose and lists the
remote jobs that are open to people in Mexico (or Latin America) and match the roles you want, for example
implementation, integrations, onboarding or customer success.

It reads the same public JSON feeds the companies use for their own careers pages (Greenhouse, Lever and
Ashby and Workable), so there is no scraping, no login and no API key. It uses only the Python standard library.

```
$ python -m job_radar --config config.toml --csv jobs.csv
5 matches (5 new), 0 boards with errors -> report.md
```

The report is a Markdown table: new jobs first, then by score.

| New | Score | Company | Title | Where | Published | Salary | Notes |
|---|---|---|---|---|---|---|---|
| yes | 36 | examplegh | Technical Support Engineer | Mexico | 2026-11-20 | | |
| yes | 24 | exampleashby | Customer Success Associate | LatAm / Americas | 2026-11-18 | $50K – $60K | |
| yes | 10 | examplegh | Support Agent | Remote, check country | 2026-11-22 | | asks to talk on Telegram; asks you to buy equipment |

*(Rows from the test fixtures, not real postings.)*

## Why

Job aggregators repeat the same postings, hide the original link and often lag by days. Many companies that
hire remotely publish their openings on an applicant tracking system that exposes a public feed.
Reading those feeds directly gives the original posting, the real publish date and, on Ashby, the salary
range, and it sends you to apply on the company's own page, which is also the safest place to apply.

## What it does

- **Reads four job boards.** Greenhouse, Lever, Ashby and Workable feeds are turned into one common format
  (`job_radar/sources.py`).
- **Filters by location.** Each job is put in one of three groups: Mexico is named; a Latin America or
  Americas region is named; or the job is remote but the allowed countries are unclear, which the report
  marks "check country". Accents and case are ignored, so `Ciudad de México` matches `mexico`.
- **Scores the fit.** Points come from keywords in the title and description that you define in the config.
  Requirements you do not have (the example config lists `golang` and `kubernetes`) subtract points and
  appear in the Notes column.
  A keyword inside a longer one that also matched counts once ("support" inside "technical support").
  Jobs marked on-site or hybrid are left out.
- **Flags risky postings.** It marks phrases that are common in job scams: moving the interview to
  Telegram, buying your own equipment, fees for training, asking for ID documents before applying. A flag
  means "read carefully", not "this is a scam". A phrase is not flagged when the employer says it will
  never ask for it ("we will never ask you to buy equipment"); any other "not" in the posting does not
  hide a flag.
- **Remembers what you have seen.** Jobs from earlier runs are kept in `.seen.json`, so each report says
  what is new. `--only-new` leaves the rest out.
- **Keeps going when one board fails.** A wrong board name or a server error is listed at the end of the
  report and the run continues with the other boards.

## Use

Requires Python 3.11 or newer. Nothing to install.

```
cp config.example.toml config.toml      # then edit the companies and keywords
python -m job_radar --config config.toml
python -m job_radar --config config.toml --only-new --csv jobs.csv
```

The board name is the last part of the company's careers URL: `job-boards.greenhouse.io/<board>`,
`jobs.lever.co/<board>`, `jobs.ashbyhq.com/<board>` or `apply.workable.com/<board>`.

| Option | What it does |
|---|---|
| `--config FILE` | TOML file with the boards and the rules (default `config.toml`) |
| `--out FILE` | Markdown report to write (default `report.md`) |
| `--csv FILE` | Also write a CSV file, for a spreadsheet |
| `--seen FILE` | Where to remember earlier jobs (default `.seen.json`; `""` turns it off) |
| `--only-new` | Leave out jobs seen in earlier runs |
| `--offline DIR` | Read saved JSON files instead of the internet (used by the tests) |

Exit codes: `0` finished, `1` every board failed, `2` the config could not be read.

`config.toml`, `.seen.json` and the reports are in `.gitignore`, so your own list of companies stays on
your machine.

## Tests

```
python -m unittest discover -s tests -v
```

The 31 tests run offline against small example feeds in `tests/fixtures/`, so they do not depend on the
internet or on what any company is hiring for today. The GitHub Actions workflow in
`.github/workflows/tests.yml` is set up to run them on Linux and Windows with Python 3.11 to 3.13.

## Limits

- **Only four job boards.** Companies on Workday, SmartRecruiters, BambooHR or their own systems are not
  covered.
- **Keyword matching is literal.** "New Mexico, USA" counts as Mexico, and a title like "Customer
  Champion" is missed unless you add the word. Read the posting before applying.
- **Location data is only as good as the posting.** Many companies write just "Remote". The tool marks
  those "check country" instead of guessing.
- **Scam flags are simple patterns.** A posting with no flags can still be fake. Apply only on the
  company's own site and never pay or send ID documents to get a job.
- **Greenhouse does not say whether a job is on-site.** On Lever, Ashby and Workable, on-site and hybrid
  jobs are left out; on Greenhouse they can appear if the location names Mexico.
- **Greenhouse, Lever and Workable rarely include salary in their feeds.** The column is often empty for them.

## How it was built

Its author wrote this tool and its tests with Claude Code for his own remote job search, and ran the tests
with its help. Review agents check each change first; then he reviews it himself before it ships. The tool was
then run against real job boards, and what the real data showed was wrong was fixed. One example: in the first
live run, jobs listed as "North America" were counted as open to Mexico, but one of them was US-only. Those
are now marked "check country", and a test covers it. The details are in [CASE-STUDY.md](CASE-STUDY.md).

## Help

Questions and bug reports: open an issue at https://github.com/Boyo404/job-radar/issues.

## License

MIT
