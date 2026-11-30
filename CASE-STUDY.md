# Case study: job-radar

## Problem

A remote job search from Mexico for implementation and integration roles. The usual job sites repeat the same
postings, link to copies instead of the original, show old dates, and mix in fake offers. Checking each
company's careers page by hand takes about a minute per company and does not tell you what changed since
yesterday.

## What was directed

- **The requirement.** Read the original source: the public feeds of the applicant tracking systems many
  remote-first companies use (Greenhouse, Lever and Ashby; Workable was added after the first version). No scraping, no login, no API keys, no
  third-party packages.
- **The rules, chosen to fit one person's search.** Roles by title keyword, seniority excluded, Mexico or
  Latin America required, and requirements the candidate lacks shown instead of hidden. The public
  `config.example.toml` lists sample requirements (Python, Go, Kubernetes); they are placeholders, not the
  author's profile.
- **Privacy by default.** The personal list of companies and the results stay out of version control
  (`.gitignore`), and requests carry a generic user agent and no personal data.
- **Tests before trusting it.** 31 offline tests against example feeds. They cover each board's format,
  each exclusion rule, the scoring, the "new since last run" memory, the reports, and failure cases (a
  missing board, an unreadable config).

## Result (measured)

- **Live run, 2026-11-25.** Thirteen public boards from the example config were read in about 20 seconds. Six
  matching jobs came out, with no board errors.
- **Each match links to the company's own posting** and shows the real publish date. On Ashby it also shows
  the salary range when the company publishes one.
- **One wrong result was found in that run and fixed.** Two jobs whose location read "Remote, United
  States; North America" had been counted as open to Latin America. "North America" was moved to a separate
  `ambiguous_terms` list that marks a job "check country" instead of counting it. A test reproduces the case
  so it cannot come back unnoticed.
- **An independent code review found eight more problems, all fixed the same day.** The worst: a job
  marked on-site in Mexico City was reported as remote. Others: a board answering with an error message
  instead of jobs crashed the whole run, and a damaged memory file stopped the tool. Seven new tests
  reproduce the code problems; the documentation fixes have no test.

## Limits

- **Only four job boards.** Companies on Workday or their own systems are not covered.
- **Keyword rules are literal.** They need tuning for each search, and "New Mexico" counts as Mexico.
- **Scam flags are simple text patterns.** They help you notice warning signs; they do not prove anything.
- **CI runs on GitHub Actions.** Ubuntu and Windows, Python 3.11 to 3.13; the first run after publishing
  passed on all six combinations.

## Skills shown

Reading REST/JSON APIs and normalizing four formats into one; handling errors per source so one failure
does not stop the run; root-cause debugging from real output; writing regression tests; and writing
documentation for a non-technical user.
