import datetime as dt
import unittest

import radar


README = """# Awesome Econ

Intro [not a link](#local)

## Datasets
- [IPUMS](https://www.ipums.org/) - census microdata
- [FRED](https://fred.stlouisfed.org) and [FRED API](https://fred.stlouisfed.org/docs/api/)

## Tools
| Name | Link |
|---|---|
| <a href="https://github.com/foo/bar">bar</a> | x |
"""


class ParseLinks(unittest.TestCase):
    def test_finds_markdown_and_html_links_with_section(self):
        links = radar.parse_links(README)
        self.assertEqual(links["https://www.ipums.org"]["section"], "Datasets")
        self.assertEqual(links["https://www.ipums.org"]["text"], "IPUMS")
        self.assertIn("https://fred.stlouisfed.org/docs/api", links)
        self.assertEqual(links["https://github.com/foo/bar"]["section"], "Tools")

    def test_ignores_relative_and_anchor_links(self):
        links = radar.parse_links(README)
        self.assertFalse(any(u.startswith("#") for u in links))

    def test_badges_are_skipped(self):
        links = radar.parse_links("[![x](https://img.shields.io/a.svg)](https://awesome.re)")
        self.assertNotIn("https://img.shields.io/a.svg", links)


RST = """Agriculture
-----------

* |OK_ICON| `Crop data <https://crops.example.org/>`_ [`Meta <https://github.com/x/meta.yml>`_]

Economics
---------

* |OK_ICON| `AI Career Threat Index <https://github.com/Jott2121/ai-career-threat-index>`_
"""

TABLE = """## Models
| Country | Institution | Model | Link |
|---|---|---|---|
| Australia | Reserve Bank of Australia | MARTIN | https://www.rba.gov.au/publications/rdp/2019/ |
| Chile | [BCCh](https://www.bcentral.cl) | MSEP | see site |

<img src="https://img.example.org/logo.png"> ![badge](https://img.shields.io/x.svg)
"""


class ParseFormats(unittest.TestCase):
    def test_rst_links_and_underlined_headings(self):
        links = radar.parse_links(RST)
        self.assertEqual(links["https://crops.example.org"]["section"], "Agriculture")
        self.assertEqual(links["https://github.com/Jott2121/ai-career-threat-index"],
                         {"text": "AI Career Threat Index", "section": "Economics"})

    def test_bare_urls_in_tables_use_row_text(self):
        links = radar.parse_links(TABLE)
        row = links["https://www.rba.gov.au/publications/rdp/2019"]
        self.assertEqual(row["section"], "Models")
        self.assertIn("Reserve Bank of Australia", row["text"])
        self.assertEqual(links["https://www.bcentral.cl"]["text"], "BCCh")

    def test_bare_url_in_bibtex_ends_before_braces(self):
        links = radar.parse_links("url = {https://github.com/o/r}}")
        self.assertEqual(set(links), {"https://github.com/o/r"})

    def test_images_are_not_links(self):
        links = radar.parse_links(TABLE)
        self.assertNotIn("https://img.example.org/logo.png", links)
        self.assertNotIn("https://img.shields.io/x.svg", links)

    def test_section_filter(self):
        links = radar.filter_sections(radar.parse_links(RST), ["economics"])
        self.assertEqual(list(links), ["https://github.com/Jott2121/ai-career-threat-index"])

    def test_watch_entry_forms(self):
        self.assertEqual(radar.watch_spec("o/r"), ("o/r", None, []))
        self.assertEqual(radar.watch_spec({"repo": "o/r", "sections": ["Economics"], "exclude": ["apd-core"]}),
                         ("o/r", ["Economics"], ["apd-core"]))

    def test_exclude_drops_matching_urls(self):
        links = radar.parse_links(RST)
        kept = radar.exclude_urls(links, ["/meta.yml"])
        self.assertNotIn("https://github.com/x/meta.yml", kept)
        self.assertIn("https://crops.example.org", kept)


class RunWatch(unittest.TestCase):
    def test_drops_self_links_and_workflows(self):
        from unittest import mock

        readme = """https://github.com/o/r
https://github.com/o/r.git
https://github.com/o/r/commits/main
https://github.com/o/r/
https://GitHub.com/O/R
https://github.com/o/r#readme
https://github.com/o/r?tab=readme
https://github.com/o/r-extra/actions/workflows/parity.yml
https://github.com/o/r-extra
https://github.com/o/r.github.io
https://example.org/paper
"""
        watch = {}
        with mock.patch.object(radar, "gh", side_effect=[{"html_url": "https://github.com/o/r"}, readme]):
            radar.run_watch({"watch": ["o/r"]}, watch, "2026-12-04", [])
        self.assertEqual(set(watch["o/r"]["links"]), {
            "https://github.com/o/r-extra", "https://github.com/o/r.github.io", "https://example.org/paper",
        })


class Retry(unittest.TestCase):
    def test_search_retries_once_after_rate_limit(self):
        import io, urllib.error
        from unittest import mock
        calls = []

        def fake(req, timeout):
            calls.append(req.full_url)
            if len(calls) == 1:
                raise urllib.error.HTTPError(req.full_url, 403, "rate limit", {}, io.BytesIO(b""))
            return io.BytesIO(b'{"items": []}')

        with mock.patch("urllib.request.urlopen", fake), mock.patch("time.sleep") as slept:
            self.assertEqual(radar.gh("/search/repositories?q=x"), {"items": []})
        self.assertEqual(len(calls), 2)
        slept.assert_called_once()


class RunDate(unittest.TestCase):
    def test_scheduled_run_is_the_day_after_the_baseline_in_seoul(self):
        baseline = dt.datetime(2026, 12, 4, 2, 57, tzinfo=dt.timezone.utc)
        scheduled = dt.datetime(2026, 12, 4, 21, 17, tzinfo=dt.timezone.utc)
        self.assertEqual(radar.today_kst(baseline), "2026-12-04")
        self.assertEqual(radar.today_kst(scheduled), "2026-12-05")


class MergeLinks(unittest.TestCase):
    def test_first_run_is_baseline(self):
        entry = radar.merge_watch(None, {"https://a": {"text": "a", "section": "S"}}, "2026-12-04")
        self.assertEqual(entry["baseline_date"], "2026-12-04")
        self.assertEqual(entry["links"]["https://a"]["first_seen"], "2026-12-04")

    def test_new_link_gets_today_and_old_link_keeps_date(self):
        old = radar.merge_watch(None, {"https://a": {"text": "a", "section": "S"}}, "2026-12-01")
        new = radar.merge_watch(old, {"https://a": {"text": "a", "section": "S"},
                                      "https://b": {"text": "b", "section": "T"}}, "2026-12-04")
        self.assertEqual(new["baseline_date"], "2026-12-01")
        self.assertEqual(new["links"]["https://a"]["first_seen"], "2026-12-01")
        self.assertEqual(new["links"]["https://b"]["first_seen"], "2026-12-04")

    def test_removed_link_is_marked_not_deleted(self):
        old = radar.merge_watch(None, {"https://a": {"text": "a", "section": "S"}}, "2026-12-01")
        new = radar.merge_watch(old, {}, "2026-12-04")
        self.assertEqual(new["links"]["https://a"]["removed"], "2026-12-04")


class MergeRepos(unittest.TestCase):
    def test_keeps_first_seen_and_updates_stars(self):
        item = {"full_name": "o/r", "html_url": "u", "description": "d", "stargazers_count": 5,
                "topics": ["economics"], "created_at": "2026-11-01T00:00:00Z",
                "pushed_at": "2026-11-02T00:00:00Z", "language": "Python"}
        repos = radar.merge_repo({}, item, "topic:economics", "2026-12-01")
        item = dict(item, stargazers_count=9)
        repos = radar.merge_repo(repos, item, "economists in:description", "2026-12-04")
        r = repos["o/r"]
        self.assertEqual(r["first_seen"], "2026-12-01")
        self.assertEqual(r["stars"], 9)
        self.assertEqual(r["queries"], ["topic:economics", "economists in:description"])


class Hidden(unittest.TestCase):
    def repos(self):
        return {
            "a/nba": {"queries": ["topic:econometrics"], "description": "basketball"},
            "b/mag": {"queries": ["economists in:name,description"], "description": "The Economist reader"},
            "c/mag2": {"queries": ["economists in:name,description", "topic:economics"],
                       "description": "The Economist data"},
            "d/ok": {"queries": ["economists in:name,description"], "description": "tools for economists"},
        }

    def test_hide_list_and_magazine_rule(self):
        repos = self.repos()
        radar.mark_hidden(repos, ["A/NBA"])
        self.assertTrue(repos["a/nba"]["hidden"])
        self.assertTrue(repos["b/mag"]["hidden"])     # keyword-only hit naming the magazine
        self.assertFalse(repos["c/mag2"]["hidden"])   # also found by a topic query: keep
        self.assertFalse(repos["d/ok"]["hidden"])

    def test_unhiding_when_removed_from_list(self):
        repos = self.repos()
        radar.mark_hidden(repos, ["a/nba"])
        radar.mark_hidden(repos, [])
        self.assertFalse(repos["a/nba"]["hidden"])

    def test_feed_skips_hidden(self):
        repos = {"o/r": {"url": "u", "description": "d", "stars": 7, "topics": [], "first_seen": "2026-12-04",
                         "created_at": "2026-12-01", "hidden": True}}
        self.assertNotIn("o/r", radar.build_feed(repos, {}, "https://x/"))


class Feed(unittest.TestCase):
    def test_feed_has_new_repos_and_new_links_but_not_baseline_links(self):
        repos = {"o/r": {"url": "https://github.com/o/r", "description": "econ & data", "stars": 7,
                         "topics": [], "first_seen": "2026-12-04", "created_at": "2026-12-01"}}
        watch = radar.merge_watch(None, {"https://old": {"text": "old", "section": "S"}}, "2026-12-01")
        watch = radar.merge_watch(watch, {"https://old": {"text": "old", "section": "S"},
                                          "https://new": {"text": "New data", "section": "Labor"}}, "2026-12-05")
        watch["url"] = "https://github.com/a/list"
        xml = radar.build_feed(repos, {"a/list": watch}, "https://example.org/radar/")
        self.assertIn("<title>[새 저장소] o/r</title>", xml)
        self.assertIn("econ &amp; data", xml)
        self.assertIn("<title>[a/list › Labor] New data</title>", xml)
        self.assertIn("<pubDate>Sat, 05 Dec 2026 00:00:00 +0900</pubDate>", xml)
        self.assertNotIn("https://old", xml)
        self.assertLess(xml.index("New data"), xml.index("o/r"))  # newest first


if __name__ == "__main__":
    unittest.main()
