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
        self.assertNotIn("https://old", xml)
        self.assertLess(xml.index("New data"), xml.index("o/r"))  # newest first


if __name__ == "__main__":
    unittest.main()
