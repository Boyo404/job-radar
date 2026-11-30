"""Offline tests: every board is read from tests/fixtures, never from the internet.

Run with:  python -m unittest discover -s tests -v
"""

import csv
import io
import json
import tempfile
import tomllib
import unittest
from datetime import datetime, timezone
from pathlib import Path

from job_radar.cli import main, run
from job_radar.filters import evaluate, fold, location_status
from job_radar.models import Job
from job_radar.report import to_csv, to_markdown
from job_radar.sources import SourceError, html_to_text, load_board, parse_date

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).resolve().parent / "fixtures"
NOW = datetime(2026, 11, 25, 12, 0, tzinfo=timezone.utc)

RULES = tomllib.loads((ROOT / "config.example.toml").read_text(encoding="utf-8"))["rules"]
CONFIG = {
    "boards": {"greenhouse": ["examplegh"], "lever": ["examplelever"], "ashby": ["exampleashby"],
                "workable": ["exampleworkable"]},
    "rules": RULES,
}


class NormalizeTests(unittest.TestCase):
    def test_greenhouse_fields(self):
        jobs = load_board("greenhouse", "examplegh", FIXTURES)
        first = jobs[0]
        self.assertEqual(len(jobs), 5)
        self.assertEqual(first.title, "Technical Support Engineer")
        self.assertEqual(first.locations, ["Remote - Mexico", "Latin America"])
        self.assertTrue(first.remote)
        self.assertEqual(first.description, "Help customers troubleshoot our API . Zendesk experience is a plus.")

    def test_lever_fields(self):
        job = load_board("lever", "examplelever", FIXTURES)[0]
        self.assertEqual(job.title, "Implementation Specialist")
        self.assertIn("Ciudad de México", job.locations)
        self.assertTrue(job.remote)
        self.assertEqual(job.salary, "USD 30,000–40,000 per-year-salary")
        self.assertEqual(job.published.tzinfo, timezone.utc)

    def test_ashby_skips_unlisted(self):
        jobs = load_board("ashby", "exampleashby", FIXTURES)
        self.assertEqual([j.job_id for j in jobs], ["uuid-1"])
        self.assertEqual(jobs[0].salary, "$50K – $60K")

    def test_workable_skips_hidden_locations(self):
        job = load_board("workable", "exampleworkable", FIXTURES)[0]
        self.assertEqual(job.job_id, "AB12CD34")
        self.assertEqual(job.locations, ["Guadalajara, Jalisco, Mexico"])
        self.assertTrue(job.remote)
        self.assertEqual(job.description, "Onboard SaaS customers by video call. Zendesk daily.")

    def test_missing_file_and_unknown_source(self):
        with self.assertRaises(SourceError):
            load_board("ashby", "nope", FIXTURES)
        with self.assertRaises(SourceError):
            load_board("workday", "x", FIXTURES)


class HelperTests(unittest.TestCase):
    def test_html_to_text_handles_double_escaping(self):
        self.assertEqual(html_to_text("&lt;p&gt;A &amp;amp; B&lt;/p&gt;"), "A & B")

    def test_parse_date(self):
        self.assertEqual(parse_date("2026-11-20T10:00:00Z"), datetime(2026, 11, 20, 10, tzinfo=timezone.utc))
        self.assertIsNone(parse_date("not a date"))
        self.assertIsNone(parse_date(None))

    def test_fold_removes_accents(self):
        self.assertEqual(fold("Ciudad de MÉXICO"), "ciudad de mexico")

    def test_location_whole_words_only(self):
        job = Job("x", "c", "1", "Support", "u", locations=["New Mexico, USA"])
        # "New Mexico" contains the word "mexico"; documented limit, see README.
        self.assertEqual(location_status(job, ["mexico"], []), "mexico")
        job = Job("x", "c", "1", "Support", "u", locations=["Mexicali"])
        self.assertIsNone(location_status(job, ["mexico"], []))

    def test_north_america_is_only_a_check(self):
        # Found in a live run: "Remote, United States; North America" is a US-only job.
        job = Job("x", "c", "1", "Customer Success", "u",
                  locations=["Remote, United States", "North America"], remote=True)
        self.assertEqual(location_status(job, RULES["country_terms"], RULES["region_terms"],
                                         RULES["ambiguous_terms"]), "check")
        match = evaluate(job, RULES, now=NOW)
        self.assertIn("check that Mexico is allowed: the posting does not name it", match.warnings)


class FilterTests(unittest.TestCase):
    def setUp(self):
        self.matches, self.errors = run(CONFIG, offline_dir=FIXTURES, now=NOW)
        self.by_title = {m.job.title: m for m in self.matches}

    def test_expected_jobs_kept(self):
        self.assertEqual(self.errors, {})
        self.assertEqual(sorted(self.by_title), [
            "Customer Success Associate",
            "Implementation Specialist",
            "Onboarding Specialist",
            "Support Agent",
            "Technical Support Engineer",
        ])

    def test_excluded_for_the_right_reason(self):
        for title in ("Senior Support Engineer",      # excluded title word
                      "Customer Support Specialist",  # Berlin only
                      "Support Engineer",             # older than 30 days
                      "Account Executive"):           # title not in keywords
            self.assertNotIn(title, self.by_title)

    def test_scores_and_order(self):
        self.assertEqual(self.by_title["Technical Support Engineer"].score, 36)
        self.assertEqual(self.by_title["Customer Success Associate"].score, 24)
        self.assertEqual(self.by_title["Implementation Specialist"].score, 21)
        self.assertEqual(self.by_title["Onboarding Specialist"].score, 26)
        self.assertEqual(self.matches[0].job.title, "Technical Support Engineer")

    def test_location_buckets(self):
        self.assertEqual(self.by_title["Implementation Specialist"].location_status, "mexico")
        self.assertEqual(self.by_title["Customer Success Associate"].location_status, "latam")
        self.assertEqual(self.by_title["Support Agent"].location_status, "check")

    def test_warnings(self):
        agent = self.by_title["Support Agent"].warnings
        self.assertIn("asks to talk on Telegram", agent)
        self.assertIn("asks you to buy equipment", agent)
        self.assertIn("asks for: python", self.by_title["Implementation Specialist"].warnings)
        self.assertEqual(self.by_title["Technical Support Engineer"].warnings, [])

    def test_no_date_is_kept(self):
        job = Job("x", "c", "1", "Support Specialist", "u", locations=["Mexico"])
        self.assertIsNotNone(evaluate(job, RULES, now=NOW))


class ReviewRegressionTests(unittest.TestCase):
    """Cases found by an independent code review on 2026-11-25."""

    def test_on_site_job_in_mexico_is_not_remote(self):
        job = Job("lever", "c", "1", "Support Specialist", "u", locations=["Mexico City"], remote=False)
        self.assertIsNone(evaluate(job, RULES, now=NOW))

    def test_remote_worldwide_is_a_check(self):
        for place in ("Remote - Worldwide", "Remote - Anywhere", "Remote"):
            job = Job("x", "c", "1", "Support Specialist", "u", locations=[place])
            self.assertEqual(evaluate(job, RULES, now=NOW).location_status, "check", place)
        # Found in the live run after the first fix: another country named means not open to us.
        for place in ("Remote - France", "Remote, India"):
            job = Job("x", "c", "1", "Support Specialist", "u", locations=[place], remote=True)
            self.assertIsNone(evaluate(job, RULES, now=NOW), place)

    def test_malformed_feed_is_a_board_error_not_a_crash(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name, body in [("lever_err", '{"ok": false}'), ("greenhouse_none", '{"jobs": null}'),
                               ("ashby_strings", '{"jobs": ["x"]}')]:
                Path(tmp, name + ".json").write_text(body, encoding="utf-8")
            config = {"boards": {"lever": ["err"], "greenhouse": ["none"], "ashby": ["strings"]}, "rules": RULES}
            matches, errors = run(config, offline_dir=Path(tmp), now=NOW)
            self.assertEqual(matches, [])
            self.assertEqual(len(errors), 3)
            self.assertTrue(all("unexpected data format" in e for e in errors.values()))

    def test_board_written_as_text_not_list(self):
        config = {"boards": {"greenhouse": "examplegh"}, "rules": RULES}
        matches, errors = run(config, offline_dir=FIXTURES, now=NOW)
        self.assertEqual(errors, {})
        self.assertEqual(len(matches), 2)

    def test_damaged_seen_file_starts_fresh(self):
        with tempfile.TemporaryDirectory() as tmp:
            seen = Path(tmp) / "seen.json"
            seen.write_text('["greenhouse:examplegh:10', encoding="utf-8")
            matches, _ = run(CONFIG, offline_dir=FIXTURES, seen_path=seen, now=NOW)
            self.assertTrue(all(m.is_new for m in matches))

    def test_ordinary_pay_sentence_is_not_flagged(self):
        job = Job("x", "c", "1", "Support Specialist", "u", locations=["Mexico"],
                  description="Competitive pay and onboarding support.")
        self.assertEqual(evaluate(job, RULES, now=NOW).warnings, [])
        job.description = "You must pay a training fee. Pay for the training before day one."
        self.assertIn("fee for training or onboarding", evaluate(job, RULES, now=NOW).warnings)

    def test_employer_anti_scam_notice_is_not_flagged(self):
        # Found in a live run: a real employer's warning triggered the equipment flag.
        job = Job("x", "c", "1", "Support Specialist", "u", locations=["Mexico"],
                  description="We will never ask you to share bank account information, cash a check "
                              "from us, or purchase software or equipment as part of your interview.")
        self.assertEqual(evaluate(job, RULES, now=NOW).warnings, [])
        job.description = "We won’t ask you to buy a laptop. We can’t send you a check either."
        self.assertEqual(evaluate(job, RULES, now=NOW).warnings, [])

    def test_negation_elsewhere_in_sentence_does_not_hide_a_flag(self):
        # A "not" after the risky phrase, or in an unrelated list item, must not silence it.
        job = Job("x", "c", "1", "Support Specialist", "u", locations=["Mexico"],
                  description="You must purchase your own laptop and we do not reimburse it.")
        self.assertIn("asks you to buy equipment", evaluate(job, RULES, now=NOW).warnings)
        job.description = "Do not worry about experience: we interview on Telegram"
        self.assertIn("asks to talk on Telegram", evaluate(job, RULES, now=NOW).warnings)
        job.description = "Never share your password\nInterview on Telegram"
        self.assertIn("asks to talk on Telegram", evaluate(job, RULES, now=NOW).warnings)
        # A phrase that runs across a colon must still match, as it did before negations were handled.
        job.description = "Interview: we will message you on WhatsApp."
        self.assertIn("interview by WhatsApp or chat app", evaluate(job, RULES, now=NOW).warnings)
        job.description = "Purchase: laptop"
        self.assertIn("asks you to buy equipment", evaluate(job, RULES, now=NOW).warnings)

    def test_list_items_stay_separate_after_html_to_text(self):
        # A "not" in one bullet must not silence a flag in the next bullet.
        self.assertEqual(html_to_text("<p>One\nline</p><ul><li>A</li><li>B<br>C</li></ul>"), "One line\nA\nB\nC")
        job = Job("x", "c", "1", "Support Specialist", "u", locations=["Mexico"],
                  description=html_to_text("&lt;ul&gt;&lt;li&gt;We do not require prior experience&lt;/li&gt;"
                                           "&lt;li&gt;Interview via Telegram&lt;/li&gt;&lt;/ul&gt;"))
        self.assertIn("asks to talk on Telegram", evaluate(job, RULES, now=NOW).warnings)

    def test_negation_must_govern_the_risky_phrase(self):
        # Only "we never ask you to..." style negations hide a flag; an unrelated "not" does not.
        job = Job("x", "c", "1", "Support Specialist", "u", locations=["Mexico"])
        for text, label in [
            ("Don't worry, just buy a laptop from our vendor.", "asks you to buy equipment"),
            ("If you are not on Telegram yet, install it to talk with our recruiter.", "asks to talk on Telegram"),
            ("You do not need experience, but you must purchase your own laptop.", "asks you to buy equipment"),
        ]:
            job.description = text
            self.assertIn(label, evaluate(job, RULES, now=NOW).warnings, text)

    def test_overlapping_title_keywords_count_once(self):
        job = Job("x", "c", "1", "Technical Support Engineer", "u", locations=["Mexico"])
        self.assertEqual(sorted(evaluate(job, RULES, now=NOW).matched_keywords),
                         ["support engineer", "technical support"])


class SeenAndReportTests(unittest.TestCase):
    def test_second_run_marks_jobs_as_seen(self):
        with tempfile.TemporaryDirectory() as tmp:
            seen = Path(tmp) / "seen.json"
            first, _ = run(CONFIG, offline_dir=FIXTURES, seen_path=seen, now=NOW)
            second, _ = run(CONFIG, offline_dir=FIXTURES, seen_path=seen, now=NOW)
            self.assertTrue(all(m.is_new for m in first))
            self.assertFalse(any(m.is_new for m in second))
            self.assertEqual(len(json.loads(seen.read_text(encoding="utf-8"))), 5)

    def test_markdown_and_csv(self):
        matches, _ = run(CONFIG, offline_dir=FIXTURES, now=NOW)
        markdown = to_markdown(matches, {"lever/broken": "HTTP 500"}, NOW)
        self.assertIn("5 matching jobs, 5 new since the last run.", markdown)
        self.assertIn("[Technical Support Engineer](https://job-boards.greenhouse.io/examplegh/jobs/1001)", markdown)
        self.assertIn("- lever/broken: HTTP 500", markdown)
        rows = list(csv.reader(io.StringIO(to_csv(matches))))
        self.assertEqual(rows[0][0:4], ["new", "score", "source", "company"])
        self.assertEqual(len(rows), 6)

    def test_cli_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "config.toml"
            text = (ROOT / "config.example.toml").read_text(encoding="utf-8")
            text = text.replace('greenhouse = ["gitlab", "cloudflare", "twilio", "dropbox", "airtable", "okta"]',
                                'greenhouse = ["examplegh", "missing"]')
            text = text.replace('lever = ["spotify"]', 'lever = ["examplelever"]')
            text = text.replace('ashby = ["deel", "ramp", "notion", "linear", "supabase", "posthog"]',
                                'ashby = ["exampleashby"]')
            text = text.replace('workable = ["huggingface"]', 'workable = ["exampleworkable"]')
            text = text.replace("max_age_days = 30", "max_age_days = 0")
            config.write_text(text, encoding="utf-8")
            out = Path(tmp) / "report.md"
            code = main(["--config", str(config), "--out", str(out), "--csv", str(Path(tmp) / "r.csv"),
                         "--seen", "", "--offline", str(FIXTURES)])
            self.assertEqual(code, 0)
            report = out.read_text(encoding="utf-8")
            self.assertIn("greenhouse/missing: no saved file", report)
            self.assertIn("/jobs/1005", report)   # the old job is kept when max_age_days = 0

    def test_cli_bad_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(main(["--config", str(Path(tmp) / "none.toml")]), 2)


if __name__ == "__main__":
    unittest.main()
