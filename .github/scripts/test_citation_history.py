import json
import unittest
from unittest.mock import Mock, patch

import citation_history as history
import update_metrics as metrics


class HistoryTests(unittest.TestCase):
    def test_union_bridges_title_and_preprint_versions(self):
        works = [{"title": "Title A", "arxiv": "2610.10000"},
                 {"title": "Title B", "doi": "10.48550/arXiv.2610.10000"},
                 {"title": "TITLE B."}, {"title": "Other work"}]
        self.assertEqual(history.union_count(works), 2)

    def test_match_by_paper_and_deduplicate_versions(self):
        catalogs = {}
        a, b, c = [{"title": title} for title in "abc"]
        rows = {"googleScholar": [{"id": "g1", "title": "Study", "count": 2, "works": [a, b]}],
                "semanticScholar": [{"id": "s1", "title": "Study.", "count": 2, "works": [b, c]},
                                    {"id": "s2", "title": "Study", "count": 1, "works": [c]},
                                    {"id": "s3", "title": "Other", "count": 1, "works": [a]}]}
        counts, partial = history.paper_counts(catalogs, rows)
        self.assertEqual(counts["combined"], {"g1": 3, "s3": 1})
        self.assertEqual(partial, [])
        rows["googleScholar"][0]["works"] = []
        counts, partial = history.paper_counts(catalogs, rows)
        self.assertEqual(partial, ["g1"])
        self.assertEqual(counts["combined"]["g1"], 2)

    def test_no_invented_baseline_or_combined_total(self):
        data = {"history": [], "papers": {}}
        history.record(data, {"value": 101}, "2026-10-28T10:00:00Z", {})
        self.assertEqual(data["history"][0], {"at": "2026-10-28T10:00:00Z", "googleScholar": 101})
        for _ in range(2):
            history.record(data, {"value": 100}, "2026-10-29T10:00:00Z",
                           {"googleScholar": [{"id": "g", "title": "A", "count": 100}]})
        self.assertEqual(len(data["history"]), 2)
        self.assertNotIn("combined", data["history"][-1])

    def test_semantic_pagination_and_cache(self):
        fetch = Mock(side_effect=[
            {"offset": 0, "data": [{"citingPaper": {"paperId": "a", "title": "A"}}], "next": 1},
            {"offset": 1, "data": [{"citingPaper": {"paperId": "b", "title": "B"}}]}])
        cache = {}
        with patch.object(history.time, "sleep"):
            for _ in range(2):
                papers = [{"id": "p", "count": 2}]
                history.refresh_semantic(papers, cache, fetch, "2026-12-14T02:00:00Z")
                self.assertEqual(len(papers[0]["works"]), 2)
        self.assertEqual(fetch.call_count, 2)

    def test_optional_upload_validates_author_date_and_complete_totals(self):
        config = json.loads((metrics.OUTPUT / "config.json").read_text())
        sources = {}
        details = {}
        upload = {"schema": "citation.snapshot", "schemaVersion": 1,
                  "source": {"provider": "scholar", "authorId": config["scholarId"],
                             "fetchedAt": "2026-12-14T01:00:00Z"},
                  "metrics": {"citations": 2, "paperCount": 1},
                  "papers": [{"id": "new", "title": "Study", "citations": 2}]}
        def ingest():
            metrics.use_browser_snapshot(upload, config, sources, details, "2026-12-14T03:00:00Z")
        ingest()
        self.assertEqual(sources["googleScholar"]["value"], 2)
        upload["metrics"]["citations"] = 3
        ingest()
        self.assertEqual(sources["googleScholar"]["value"], 2)
        upload["source"]["fetchedAt"] = "2026-12-14T02:00:00Z"
        with self.assertRaises(ValueError):
            ingest()
        upload["source"]["authorId"] = "someone else"
        with self.assertRaises(ValueError):
            ingest()
