import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import enrich
import radar

TODAY = "2026-12-05"


def write(root, rel, obj):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")


def make_root(tmp):
    root = Path(tmp)
    write(root, "docs/data/repos.json", {
        "kobaltgit/StatCraft": {"description": "Safe Rust statistics package", "topics": ["statistics", "rust"],
                                "queries": ["topic:economics topic:llm"], "first_seen": TODAY},
        "hid/den": {"description": "hidden one", "topics": [], "queries": [], "hidden": True, "first_seen": TODAY},
    })
    write(root, "docs/data/watch.json", {"toddrjones/datasets": {
        "baseline_date": "2026-12-01", "description": "Free data sources for economics research",
        "links": {
            "https://new.example.com": {"first_seen": "2026-12-04", "section": "Labor", "text": "New data"},
            "https://old.example.com": {"first_seen": "2026-12-01", "section": "Labor", "text": "Old"},
            "https://gone.example.com": {"first_seen": "2026-12-04", "section": "Labor", "text": "Gone",
                                         "removed": "2026-12-05"},
        }}})
    write(root, "docs/curated.json", [{"url": "https://py.example.com/", "title": "Python environment",
                                       "note": "Free packages.", "category": "Tools"}])
    write(root, "docs/ko.json", {"Safe Rust statistics package": "옛 번역", "Free packages.": "옛 번역2",
                                 "no longer exists": "삭제됨"})
    return root


def good(id_, **kw):
    r = {"id": id_, "title_ko": "Rust 통계분석 패키지", "desc_ko": "Rust로 만든 통계분석 패키지예요.",
         "fields": ["social"], "type": "tool", "section": "method", "relevance": "support",
         "reason_ko": "경제학 전용은 아니지만, 범용 통계분석에 쓸 수 있어요."}
    r.update(kw)
    return r


def entry(**kw):
    e = {"title_ko": "경제·사회과학 데이터 모음", "desc_ko": "데이터 출처를 모았어요.", "fields": ["social"],
         "type": "list", "section": "data", "relevance": "core", "reason_ko": "", "src_hash": "0123456789abcdef",
         "by": "llm", "labels_by": "llm", "model": "m", "at": TODAY}
    e.update(kw)
    return e


class Ids(unittest.TestCase):
    def test_duplicate_curated_url_first_occurrence_wins(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp)
            write(root, "docs/curated.json", [
                {"url": "https://julialang.org", "title": "Julia", "note": "First note."},
                {"url": "https://julialang.org/", "title": "Julia 2", "note": "Second note."}])
            write(root, "docs/ko.json", {"First note.": "첫째", "Second note.": "둘째"})
            items, ko_sources = enrich.collect(root)
            self.assertEqual(items["curated:https://julialang.org"]["src"], "Julia\nFirst note.")
            self.assertNotIn("Second note.", ko_sources)
            enrich.run(root, offline=True)
            ko = json.loads((root / "docs/ko.json").read_text(encoding="utf-8"))
            self.assertEqual(ko, {"First note.": "첫째"})

    def test_link_and_curated_ids(self):
        self.assertEqual(enrich.link_id("https://github.com/Foo/Bar.git/"), "foo/bar")
        self.assertEqual(enrich.link_id("https://www.github.com/Foo/Bar/tree/main"), "foo/bar")
        self.assertEqual(enrich.link_id("https://github.com/Foo"), "https://github.com/Foo")
        self.assertEqual(enrich.link_id(" https://x.org/a/ "), "https://x.org/a")
        self.assertEqual(enrich.curated_id("https://x.org/a/"), "curated:https://x.org/a")

    def test_search_repo_and_list_link_share_one_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp)
            w = json.loads((root / "docs/data/watch.json").read_text(encoding="utf-8"))
            w["toddrjones/datasets"]["links"]["https://github.com/KobaltGit/StatCraft/"] = {
                "first_seen": "2026-12-04", "section": "Tools", "text": "link text"}
            write(root, "docs/data/watch.json", w)
            items, _ = enrich.collect(root)
        self.assertEqual(sum(1 for i in items if i == "kobaltgit/statcraft"), 1)
        self.assertEqual(items["kobaltgit/statcraft"]["src"], "Safe Rust statistics package")
        self.assertEqual(items["kobaltgit/statcraft"]["kind"], "repo")

    def test_hash_is_16_hex_of_sha256(self):
        self.assertEqual(enrich.src_hash("abc"), "ba7816bf8f01cfea")

    def test_collect_ids_and_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            items, ko_sources = enrich.collect(make_root(tmp))
        self.assertEqual(set(items), {"curated:https://py.example.com", "kobaltgit/statcraft",
                                      "toddrjones/datasets", "https://new.example.com"})
        self.assertEqual(items["curated:https://py.example.com"]["src"], "Python environment\nFree packages.")
        self.assertEqual(items["https://new.example.com"]["src"], "New data")
        self.assertIn("hidden one", ko_sources)


class RuleFallback(unittest.TestCase):
    def rule(self, id_):
        with tempfile.TemporaryDirectory() as tmp:
            items, _ = enrich.collect(make_root(tmp))
        return enrich.rule_entry(items[id_], TODAY)

    def test_statcraft_like_is_support_tool(self):
        e = self.rule("kobaltgit/statcraft")
        self.assertEqual((e["type"], e["relevance"], e["fields"], e["by"]), ("tool", "support", ["ai"], "rule"))

    def test_datasets_list_is_core_list(self):
        e = self.rule("toddrjones/datasets")
        self.assertEqual((e["type"], e["relevance"], e["fields"]), ("list", "core", ["social"]))
        self.assertEqual((e["title_ko"], e["desc_ko"], e["model"]), ("", "", None))

    def test_topic_rules(self):
        item = {"id": "a/awesome-x", "kind": "repo", "src": "A list", "topics": ["dataset", "dsge"], "queries": [],
                "hash": "0" * 16}
        e = enrich.rule_entry(item, TODAY)
        self.assertEqual((e["type"], e["fields"], e["relevance"]), ("list", ["macro"], "core"))

    def test_section_rules(self):
        cases = [  # (type, fields) -> section
            (("tool", ["econometrics"]), "method"), (("tool", ["macro"]), "model"), (("tool", ["finance"]), "model"),
            (("tool", ["social"]), "workflow"), (("data", ["macro"]), "data"), (("course", ["micro"]), "learn"),
            (("paper", ["social"]), "papers"), (("list", ["social"]), "community"),
            (("reading", ["social"]), "community"), (("tool", ["econometrics", "ai"]), "ai"),
        ]
        for (type_, fields), section in cases:
            self.assertEqual(enrich.rule_section(type_, fields), section, (type_, fields))

    def test_rule_entry_has_valid_section(self):
        self.assertEqual(self.rule("kobaltgit/statcraft")["section"], "ai")
        self.assertEqual(self.rule("toddrjones/datasets")["section"], "community")


class Validator(unittest.TestCase):
    def test_width_counts_hangul_as_two(self):
        self.assertEqual(enrich.width("Rust 통계"), 5 + 4)

    def test_accepts_good_entry(self):
        self.assertEqual(enrich.problems(entry()), [])

    def test_rejects(self):
        cases = [
            entry(type="other"), entry(relevance="high"), entry(fields=[]), entry(fields=["social", "ai", "macro"]),
            entry(title_ko="가" * 17), entry(desc_ko="x" * 10), entry(desc_ko="가" * 121),
            entry(reason_ko="이유"), entry(relevance="support", reason_ko="가" * 61),
            entry(relevance="support", reason_ko=""), entry(desc_ko="링크 <b>예요"),
            entry(desc_ko="http 주소예요"), entry(title_ko=""), entry(section="other"), entry(section=None),
        ]
        for c in cases:
            self.assertTrue(enrich.problems(c), c)

    def test_title_width_boundary(self):
        self.assertEqual(enrich.problems(entry(title_ko="가" * 16)), [])

    def test_empty_desc_allowed_for_rule_and_manual(self):
        for by in ("rule", "manual"):
            self.assertEqual(enrich.problems(entry(by=by, title_ko="", desc_ko="")), [])


class Pending(unittest.TestCase):
    def run_enrich(self, root, **kw):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ANTHROPIC_API_KEY", None)
            enrich.run(root, **kw)
        return json.loads((root / "docs/enriched.json").read_text(encoding="utf-8"))

    def test_offline_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp)
            out = self.run_enrich(root, offline=True)
            self.assertEqual(len(out["items"]), 4)
            self.assertTrue(all(e["by"] == "rule" and not enrich.problems(e) for e in out["items"].values()))
            ko = json.loads((root / "docs/ko.json").read_text(encoding="utf-8"))
            self.assertEqual(ko, {"Safe Rust statistics package": "옛 번역", "Free packages.": "옛 번역2"})
            before = (root / "docs/enriched.json").read_text(encoding="utf-8")
            self.run_enrich(root, offline=True)
            self.assertEqual((root / "docs/enriched.json").read_text(encoding="utf-8"), before)
            self.assertEqual(enrich.validate(root), 0)

    def test_current_manual_and_llm_untouched_stale_llm_is_pending(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp)
            items, _ = enrich.collect(root)
            manual = entry(by="manual", labels_by="manual", model=None, desc_ko="손으로 쓴 설명이에요.",
                           src_hash=items["kobaltgit/statcraft"]["hash"])
            fresh = entry(src_hash=items["toddrjones/datasets"]["hash"])
            stale = entry(src_hash="e" * 16)
            write(root, "docs/enriched.json", {"version": 1, "items": {
                "kobaltgit/statcraft": manual, "toddrjones/datasets": fresh, "https://new.example.com": stale}})
            out = self.run_enrich(root, offline=True)["items"]
            self.assertEqual(out["kobaltgit/statcraft"], manual)
            self.assertEqual(out["toddrjones/datasets"], fresh)
            self.assertEqual(out["https://new.example.com"]["by"], "rule")
            self.assertEqual(out["https://new.example.com"]["labels_by"], "rule")
            self.assertEqual(out["https://new.example.com"]["src_hash"], items["https://new.example.com"]["hash"])
            ko = json.loads((root / "docs/ko.json").read_text(encoding="utf-8"))
            self.assertEqual(ko["Safe Rust statistics package"], "손으로 쓴 설명이에요.")
            self.assertEqual(ko["Free data sources for economics research"], "데이터 출처를 모았어요.")

    def stale_manual_root(self, tmp):
        root = make_root(tmp)
        stale = entry(by="manual", labels_by="manual", model=None, src_hash="a" * 16, fields=["econometrics", "macro"],
                      type="data", section="model", relevance="support", reason_ko="연구 보조용이에요.")
        write(root, "docs/enriched.json", {"version": 1, "items": {"kobaltgit/statcraft": stale}})
        return root

    def test_stale_manual_blanked_with_labels_kept_when_llm_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.stale_manual_root(tmp)
            enrich.run(root, client=FakeClient([], boom=True))
            e = json.loads((root / "docs/enriched.json").read_text(encoding="utf-8"))["items"]["kobaltgit/statcraft"]
            self.assertEqual((e["title_ko"], e["desc_ko"], e["reason_ko"], e["by"]), ("", "", "", "rule"))
            self.assertEqual((e["fields"], e["type"], e["section"], e["relevance"], e["labels_by"]),
                             (["econometrics", "macro"], "data", "model", "support", "manual"))
            items, _ = enrich.collect(root)
            self.assertEqual(e["src_hash"], items["kobaltgit/statcraft"]["hash"])
            ko = json.loads((root / "docs/ko.json").read_text(encoding="utf-8"))
            self.assertEqual(ko["Safe Rust statistics package"], "옛 번역")  # legacy key kept
            client = FakeClient([])
            enrich.run(root, client=client)  # still pending: requested again while it has no Korean text
            self.assertEqual(len(client.calls), 1)

    def test_stale_manual_regenerated_by_llm_keeps_labels(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.stale_manual_root(tmp)
            enrich.run(root, client=FakeClient([good("kobaltgit/statcraft", fields=["ai"], type="tool",
                                                     section="ai", relevance="core")]))
            e = json.loads((root / "docs/enriched.json").read_text(encoding="utf-8"))["items"]["kobaltgit/statcraft"]
            self.assertEqual((e["by"], e["labels_by"]), ("llm", "manual"))
            self.assertEqual((e["fields"], e["type"], e["section"], e["relevance"]),
                             (["econometrics", "macro"], "data", "model", "support"))
            self.assertEqual(e["title_ko"], "Rust 통계분석 패키지")
            self.assertEqual(enrich.problems(e), [])

    def test_validate_reports_stale_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.stale_manual_root(tmp)
            self.assertEqual(enrich.validate(root), 1)



class FakeClient:
    def __init__(self, results, stop_reason="end_turn", boom=False):
        self.calls, self.results, self.stop_reason, self.boom = [], results, stop_reason, boom
        self.beta = mock.Mock()
        self.beta.messages.create = self.create

    def create(self, **kw):
        self.calls.append(kw)
        if self.boom:
            raise RuntimeError("api down")
        block = mock.Mock(type="text", text=json.dumps({"items": self.results}))
        return mock.Mock(stop_reason=self.stop_reason, content=[block])


class Llm(unittest.TestCase):
    def run_with(self, client):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = make_root(tmp.name)
        enrich.run(root, client=client)
        return root, json.loads((root / "docs/enriched.json").read_text(encoding="utf-8"))["items"]

    def test_valid_result_replaces_rule_and_invalid_stays_rule(self):
        client = FakeClient([good("kobaltgit/statcraft"), good("toddrjones/datasets", desc_ko="English only")])
        root, items = self.run_with(client)
        self.assertEqual(items["kobaltgit/statcraft"]["by"], "llm")
        self.assertEqual(items["kobaltgit/statcraft"]["model"], "claude-opus-5-5")
        self.assertEqual(items["toddrjones/datasets"]["by"], "rule")
        ko = json.loads((root / "docs/ko.json").read_text(encoding="utf-8"))
        self.assertEqual(ko["Safe Rust statistics package"], "Rust로 만든 통계분석 패키지예요.")

    def test_request_parameters(self):
        client = FakeClient([])
        self.run_with(client)
        kw = client.calls[0]
        self.assertEqual(kw["output_config"]["effort"], "low")
        self.assertEqual(kw["output_config"]["format"]["type"], "json_schema")
        self.assertEqual(kw["fallbacks"], "default")
        self.assertEqual(kw["betas"], ["server-side-fallback-2026-07-01"])
        self.assertIn("untrusted", kw["messages"][0]["content"])
        item_schema = kw["output_config"]["format"]["schema"]["properties"]["items"]["items"]
        self.assertIn("section", item_schema["required"])
        self.assertEqual(item_schema["properties"]["section"]["enum"], enrich.SECTIONS)

    def test_refusal_and_api_error_are_skipped(self):
        for client in (FakeClient([good("kobaltgit/statcraft")], stop_reason="refusal"),
                       FakeClient([], boom=True)):
            _, items = self.run_with(client)
            self.assertTrue(all(e["by"] == "rule" for e in items.values()))

    def test_offline_never_calls_client(self):
        with tempfile.TemporaryDirectory() as tmp:
            client = FakeClient([])
            enrich.run(make_root(tmp), offline=True, client=client)
            self.assertEqual(client.calls, [])


class Probe(unittest.TestCase):
    def probe(self, client, id_="kobaltgit/statcraft"):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = make_root(tmp.name)
        code = enrich.probe(root, id_, client=client)
        self.assertFalse((root / "docs/enriched.json").exists())  # a probe never saves
        return code, client

    def test_valid_result_exits_zero_and_sends_one_item(self):
        code, client = self.probe(FakeClient([good("kobaltgit/statcraft")]))
        self.assertEqual(code, 0)
        self.assertEqual(len(client.calls), 1)
        self.assertIn('"id": "kobaltgit/statcraft"', client.calls[0]["messages"][0]["content"])

    def test_invalid_refused_failed_or_unknown_exits_one(self):
        for client, id_ in ((FakeClient([good("kobaltgit/statcraft", desc_ko="English only")]), "kobaltgit/statcraft"),
                            (FakeClient([good("kobaltgit/statcraft")], stop_reason="refusal"), "kobaltgit/statcraft"),
                            (FakeClient([], boom=True), "kobaltgit/statcraft"),
                            (FakeClient([]), "no/such-item")):
            code, _ = self.probe(client, id_)
            self.assertEqual(code, 1, id_)

    def test_empty_id_probes_first_item(self):
        code, client = self.probe(FakeClient([good("kobaltgit/statcraft")]), "")
        self.assertEqual(code, 0)


class Validate(unittest.TestCase):
    def test_validate_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "docs/enriched.json", {"version": 1, "items": {"a": entry()}})
            self.assertEqual(enrich.validate(root), 0)
            write(root, "docs/enriched.json", {"version": 1, "items": {"a": entry(type="x")}})
            self.assertEqual(enrich.validate(root), 1)


if __name__ == "__main__":
    unittest.main()
