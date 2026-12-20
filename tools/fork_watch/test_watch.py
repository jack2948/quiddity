import unittest
from unittest.mock import patch

import watch


class WatchTests(unittest.TestCase):
    def test_no_repeat_or_upstream_sync(self):
        old = {watch.UP: {"main": "a"}, "other": {"main": "a"}}
        new = {"other": {"main": "b", "new": "c"}, watch.UP: {"main": "b"}}
        self.assertEqual(list(watch.change_list(old, new)),
                         [(watch.UP, "main", "a", "b"), ("other", "new", None, "c")])
        self.assertEqual(list(watch.change_list(new, new)), [])

    def test_pagination(self):
        with patch.object(watch, "api", side_effect=[list(range(100)), [100]]):
            self.assertEqual(list(watch.pages("org/project/branches")), list(range(101)))

    def test_ranking(self):
        self.assertEqual(watch.classify("fix hole", ["README.md"])[0], "低")
        self.assertEqual(watch.classify("whole ellipse revolved", [])[1], "实体体积")
        self.assertEqual(watch.classify("format change: plate schema", [])[0], "兼容性")
        self.assertEqual(watch.classify("hole fix", ["src/a.rs"])[0], "值得评估")

    def test_failed_comparison_is_retried(self):
        refs = {watch.UP: {"main": "a"}, "fork": {"feature": "new"}}
        old = {"refs": {watch.UP: {"main": "a"}, "fork": {"feature": "prev"}}}
        warnings = []
        with patch.object(watch, "run", return_value="a"), patch.object(watch, "collect", return_value=refs), \
                patch.object(watch, "pages", return_value=[]), patch.object(watch, "api", side_effect=RuntimeError):
            result = watch.scan(old, [], warnings)
        self.assertTrue(warnings)
        self.assertEqual(result["refs"]["fork"]["feature"], "prev")

    def test_delta_and_pr(self):
        old = {"refs": {watch.UP: {"main": "a"}}}
        new = {watch.UP: {"main": "a"}, "fork": {"feature": "c"}}
        pr = dict(updated_at="2099-01-01T00:00:00Z", number=17, merged_at=None,
                  state="open", head={"sha": "c"}, title="Fix hole", html_url="https://github.com/")
        delta = dict(ahead_by=1, commits=[{"commit": {"message": "Fix hole"}}], files=[])
        lines = []
        with patch.object(watch, "run", return_value="a"), patch.object(watch, "collect", return_value=new), \
                patch.object(watch, "pages", return_value=[
                    pr, dict(pr, number=18, merged_at="2026", merge_commit_sha="a")
                ]), patch.object(watch, "api", return_value=delta):
            result = watch.scan(old, lines, [])
        self.assertIn("fork / feature", str(lines))
        self.assertIn("待合并", str(lines))
        self.assertEqual(sum("本地已有" in line for line in lines), 1)
        self.assertEqual(result["refs"], new)
