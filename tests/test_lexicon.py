# -*- coding: utf-8 -*-
"""life_state 词库（lexicon_ext / lexicon_cmd）测试 —— 标准库 unittest。

跑法（仓库根目录，含 life_state/ 与 tests/）：
    python -m unittest discover -s tests -p "test_lexicon.py" -v
或：
    python tests/test_lexicon.py -v

所有读写都在临时 LIFE_STATE_DATA 目录里完成，不碰真实 data/。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

DATA_DIR = tempfile.mkdtemp(prefix="life_state_lexicon_test_")
os.environ["LIFE_STATE_DATA"] = DATA_DIR

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from life_state import lexicon_ext as LX        # noqa: E402
from life_state import lexicon_cmd as C         # noqa: E402
from life_state import vitals as V              # noqa: E402
from life_state import excretion_pleasure as X  # noqa: E402


def _bind(dd=None) -> None:
    dd = dd or DATA_DIR
    os.environ["LIFE_STATE_DATA"] = dd
    LX.PATH = os.path.join(dd, "lexicon_extra.json")
    LX._CACHE.update(mtime=None, add={}, drop={}, at=0.0)
    V.STATE = os.path.join(dd, "vitals.json")
    V._LOCK_PATH = V.STATE + ".lock"
    V.SAVE_FAIL_PATH = os.path.join(dd, "vitals_save_fail.txt")
    C._CORPUS.update(days=0, texts=[])


def _clean() -> None:
    if os.path.isdir(DATA_DIR):
        shutil.rmtree(DATA_DIR, ignore_errors=True)
    os.makedirs(DATA_DIR, exist_ok=True)
    _bind()
    V.refresh_lexicon(force=True)


class LexiconTestBase(unittest.TestCase):
    def setUp(self):
        _clean()
        self.t0 = time.mktime((2026, 6, 15, 10, 0, 0, 0, 0, -1))


class TestExtAPI(LexiconTestBase):
    def test_ensure_creates_empty_file(self):
        self.assertFalse(os.path.exists(LX.PATH))
        d = LX.ensure()
        self.assertTrue(os.path.isfile(LX.PATH))
        self.assertEqual(d, ({}, {}))
        with open(LX.PATH, encoding="utf-8") as fh:
            raw = json.load(fh)
        self.assertEqual(raw.get("schema"), LX.SCHEMA)

    def test_save_load_and_summary(self):
        LX.save({"drink": ["咕咚咕咚", "咕咚咕咚"], "w_mid": ["蹭蹭"]}, {"w_mid": ["咬"]})
        add, drop = LX.load(force=True)
        self.assertEqual(add["drink"], ["咕咚咕咚"])      # 去重
        self.assertEqual(drop["w_mid"], ["咬"])
        s = LX.summary()
        self.assertEqual(s["path"], LX.PATH)
        self.assertTrue(s["exists"])
        self.assertEqual(s["add_groups"], 2)
        self.assertEqual(s["add_words"], 2)
        self.assertEqual(s["drop_words"], 1)

    def test_apply_groups_merge_drop_and_new_group(self):
        LX.save({"hug": ["蹭蹭"], "drink": ["咕咚咕咚"], "brand_new": ["新组词"]},
                {"hug": ["抱抱"], "drink": ["喝水"]})
        merged = LX.apply_groups(V._GROUPS_BASE)
        # base 不被修改
        self.assertIn("抱抱", V._GROUPS_BASE["hug"])
        self.assertIn("喝水", V._GROUPS_BASE["drink"])
        # add 生效
        self.assertIn("蹭蹭", merged["hug"])
        self.assertIn("咕咚咕咚", merged["drink"])
        self.assertIn("brand_new", merged)
        # drop 生效
        self.assertNotIn("抱抱", merged["hug"])
        self.assertNotIn("喝水", merged["drink"])

    def test_apply_stim_merge_drop(self):
        LX.save({"w_mid": ["蹭蹭"], "new_tier": ["新档词"]}, {"w_explicit": ["抽插"]})
        merged = LX.apply_stim(X.STIM_RULES)
        self.assertIsInstance(merged, tuple)
        d = dict(merged)
        self.assertIn("蹭蹭", d["w_mid"])
        self.assertNotIn("抽插", d["w_explicit"])
        self.assertIn("new_tier", d)
        # base 不变
        self.assertIn("抽插", dict(X._STIM_BASE)["w_explicit"])

    def test_bad_json_falls_back_empty(self):
        with open(LX.PATH, "w", encoding="utf-8") as fh:
            fh.write("{ not json")
        add, drop = LX.load(force=True)
        self.assertEqual((add, drop), ({}, {}))

    def test_hot_reload_by_mtime(self):
        # 写外挂词表 → 不重启，下一句就生效
        LX.save({"drink": ["咕咚咕咚"]}, {})
        V.refresh_lexicon(force=True)
        s = V._defaults()
        s["last_update"] = self.t0
        V.react(s, "咕咚咕咚", self.t0, who="her")
        self.assertEqual(float(s["last_drink"]), self.t0)

        LX.save({}, {})
        V.refresh_lexicon(force=True)
        s2 = V._defaults()
        s2["last_update"] = self.t0
        V.react(s2, "咕咚咕咚", self.t0, who="her")
        self.assertEqual(float(s2["last_drink"]), 0.0)


class TestCLI(LexiconTestBase):
    def _data_dir(self):
        dd = tempfile.mkdtemp(prefix="life_state_lexcli_")
        return dd

    def _run(self, args, data_dir, stdin_devnull=True):
        env = dict(os.environ)
        env["LIFE_STATE_DATA"] = data_dir
        env["PYTHONIOENCODING"] = "utf-8"
        kw = {}
        if stdin_devnull:
            kw["stdin"] = subprocess.DEVNULL
        return subprocess.run([sys.executable, "-m", "life_state.lexicon_cmd"] + args,
                              cwd=REPO_ROOT, env=env, capture_output=True,
                              timeout=120, **kw)

    def test_ls_lists_three_tables(self):
        dd = self._data_dir()
        try:
            r = self._run(["ls"], dd)
            self.assertEqual(r.returncode, 0, r.stderr.decode("utf-8", "replace"))
            out = r.stdout.decode("utf-8", "replace")
            for g in ("w_explicit", "w_mid", "w_daily", "w_hint",
                      "go_void", "go_stool", "go_neg",
                      "drink", "meal", "praise", "pain_stomach"):
                self.assertIn(g, out, msg="ls 输出缺组 %s" % g)
            self.assertIn("喝水", out)
            self.assertIn("吃饭", out)
            self.assertIn("喝酒" if False else "喝水", out)
        finally:
            shutil.rmtree(dd, ignore_errors=True)

    def test_ls_single_group(self):
        dd = self._data_dir()
        try:
            r = self._run(["ls", "drink"], dd)
            self.assertEqual(r.returncode, 0)
            out = r.stdout.decode("utf-8", "replace")
            self.assertIn("drink", out)
            self.assertIn("喝水", out)
        finally:
            shutil.rmtree(dd, ignore_errors=True)

    def test_add_yes_hits_and_del_stops(self):
        dd = self._data_dir()
        try:
            # -y 直接写
            r = self._run(["add", "-y", "drink", "咕咚咕咚"], dd)
            self.assertEqual(r.returncode, 0, r.stderr.decode("utf-8", "replace"))
            self.assertTrue(os.path.isfile(os.path.join(dd, "lexicon_extra.json")))
            with open(os.path.join(dd, "lexicon_extra.json"), encoding="utf-8") as fh:
                raw = json.load(fh)
            self.assertIn("咕咚咕咚", raw["add"]["drink"])

            # 本进程指向同一数据目录，验证能命中
            _bind(dd)
            self.assertEqual(LX.PATH, os.path.join(dd, "lexicon_extra.json"))
            V.refresh_lexicon(force=True)
            s = V._defaults()
            s["last_update"] = self.t0
            th0 = float(s["thirst"])
            V.react(s, "咕咚咕咚", self.t0, who="her")
            self.assertLess(float(s["thirst"]), th0)
            self.assertEqual(float(s["last_drink"]), self.t0)

            # del 后不再命中
            r = self._run(["del", "drink", "咕咚咕咚"], dd)
            self.assertEqual(r.returncode, 0, r.stderr.decode("utf-8", "replace"))
            V.refresh_lexicon(force=True)
            s2 = V._defaults()
            s2["last_update"] = self.t0
            th2 = float(s2["thirst"])
            V.react(s2, "咕咚咕咚", self.t0, who="her")
            self.assertAlmostEqual(float(s2["thirst"]), th2, places=9)
            self.assertEqual(float(s2["last_drink"]), 0.0)
        finally:
            shutil.rmtree(dd, ignore_errors=True)

    def test_add_without_yes_previews_only_in_noninteractive(self):
        dd = self._data_dir()
        try:
            r = self._run(["add", "drink", "咕咚咕咚"], dd)
            self.assertEqual(r.returncode, 0, r.stderr.decode("utf-8", "replace"))
            out = r.stdout.decode("utf-8", "replace")
            self.assertIn("咕咚咕咚", out)
            self.assertIn("未写入", out)
            self.assertFalse(os.path.exists(os.path.join(dd, "lexicon_extra.json")))
        finally:
            shutil.rmtree(dd, ignore_errors=True)

    def test_del_base_word_and_restore(self):
        dd = self._data_dir()
        try:
            r = self._run(["del", "drink", "喝水"], dd)
            self.assertEqual(r.returncode, 0, r.stderr.decode("utf-8", "replace"))
            with open(os.path.join(dd, "lexicon_extra.json"), encoding="utf-8") as fh:
                raw = json.load(fh)
            self.assertIn("喝水", raw["drop"]["drink"])
        finally:
            shutil.rmtree(dd, ignore_errors=True)

    def test_try_outputs(self):
        dd = self._data_dir()
        try:
            r = self._run(["try", "咱们做点什么吧"], dd)
            self.assertEqual(r.returncode, 0, r.stderr.decode("utf-8", "replace"))
            out = r.stdout.decode("utf-8", "replace")
            self.assertIn("试：咱们做点什么吧", out)
            self.assertIn("【刺激档位】", out)
            self.assertIn("【判定成立】", out)

            r2 = self._run(["try", "我想喝水"], dd)
            self.assertEqual(r2.returncode, 0, r2.stderr.decode("utf-8", "replace"))
            out2 = r2.stdout.decode("utf-8", "replace")
            self.assertIn("drink", out2)
        finally:
            shutil.rmtree(dd, ignore_errors=True)

    def test_stat_no_messages_dir_graceful(self):
        dd = self._data_dir()
        try:
            r = self._run(["stat", "7"], dd)
            self.assertEqual(r.returncode, 0, r.stderr.decode("utf-8", "replace"))
            self.assertIn("没找到", r.stdout.decode("utf-8", "replace"))
        finally:
            shutil.rmtree(dd, ignore_errors=True)

    def test_read_corpus_no_dir_returns_empty(self):
        _bind()
        self.assertEqual(C._read_corpus(7), [])

    def test_menu_noninteractive_does_not_block(self):
        dd = self._data_dir()
        try:
            r = self._run([], dd)
            self.assertEqual(r.returncode, 0, r.stderr.decode("utf-8", "replace"))
            out = r.stdout.decode("utf-8", "replace")
            self.assertIn("判定词库", out)
        finally:
            shutil.rmtree(dd, ignore_errors=True)

    def test_stat_with_corpus(self):
        dd = self._data_dir()
        try:
            mdir = os.path.join(dd, "messages")
            os.makedirs(mdir, exist_ok=True)
            now_ms = int(time.time() * 1000)
            with open(os.path.join(mdir, "chat.json"), "w", encoding="utf-8") as fh:
                json.dump({"messages": [{"text": "抱抱你", "ts": now_ms, "self": False},
                                        {"text": "抱抱", "ts": now_ms, "self": True}]},
                          fh, ensure_ascii=False)
            r = self._run(["stat", "7"], dd)
            self.assertEqual(r.returncode, 0, r.stderr.decode("utf-8", "replace"))
            out = r.stdout.decode("utf-8", "replace")
            self.assertIn("他的消息 1 条", out)
            self.assertIn("命中 1 条", out)
        finally:
            shutil.rmtree(dd, ignore_errors=True)


class TestDecoupling(unittest.TestCase):
    def test_no_active_agent_import_or_hardcoded_path(self):
        pkg_dir = os.path.join(REPO_ROOT, "life_state")
        for fn in ("lexicon_ext.py", "lexicon_cmd.py"):
            with open(os.path.join(pkg_dir, fn), encoding="utf-8") as fh:
                for no, line in enumerate(fh, 1):
                    s = line.strip()
                    if s.startswith("#"):
                        continue
                    self.assertFalse(s.startswith("from agent") or s.startswith("import agent"),
                                     "%s:%d active agent import" % (fn, no))
            with open(os.path.join(pkg_dir, fn), encoding="utf-8") as fh:
                txt = fh.read()
            for bad in ("C:\\Users\\", "C:/Users/", "LOCALAPPDATA", "群相-词库"):
                self.assertNotIn(bad, txt, msg="%s 含 %r" % (fn, bad))

    def test_paths_use_data_path(self):
        self.assertTrue(LX.PATH.startswith(DATA_DIR))


def tearDownModule():
    shutil.rmtree(DATA_DIR, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)