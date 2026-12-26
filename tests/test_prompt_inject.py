# -*- coding: utf-8 -*-
"""life_state 提示词注入层（prompt_inject）测试 —— 标准库 unittest。

跑法（仓库根目录，含 life_state/ 与 tests/）：
    python -m unittest discover -s tests -p "test_prompt_inject.py" -v
或：
    python tests/test_prompt_inject.py -v

全部使用临时 LIFE_STATE_DATA 目录，不碰真实 data/。
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

DATA_DIR = tempfile.mkdtemp(prefix="life_state_prompt_test_")
os.environ["LIFE_STATE_DATA"] = DATA_DIR

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from life_state import prompt_inject as PI   # noqa: E402
from life_state import vitals as V           # noqa: E402
from life_state import vitals_yesterday as VY  # noqa: E402


def _bind() -> None:
    os.environ["LIFE_STATE_DATA"] = DATA_DIR
    V.STATE = os.path.join(DATA_DIR, "vitals.json")
    V._LOCK_PATH = V.STATE + ".lock"
    V.SAVE_FAIL_PATH = os.path.join(DATA_DIR, "vitals_save_fail.txt")
    VY.HIST_DIR = os.path.join(DATA_DIR, "vitals_history")
    VY._CACHE.update(day="", text="")


def _clean() -> None:
    if os.path.isdir(DATA_DIR):
        shutil.rmtree(DATA_DIR, ignore_errors=True)
    os.makedirs(DATA_DIR, exist_ok=True)
    _bind()


class _FakeStore:
    """YunXiang 风格消息库：recent(chat_key, limit) -> [{"self","text","ts"}]。"""

    def __init__(self, rows):
        self.rows = list(rows)
        self.calls = []

    def recent(self, chat_key, limit=20):
        self.calls.append((chat_key, limit))
        return self.rows[-limit:]


class PromptInjectTestBase(unittest.TestCase):
    def setUp(self):
        _clean()
        self.t0 = time.mktime((2026, 6, 15, 10, 0, 0, 0, 0, -1))


class TestFeedSelfVitals(PromptInjectTestBase):
    def test_texts_string_list_settles_as_her(self):
        vs = V._defaults()
        vs["last_update"] = self.t0
        before_ghrelin = float(vs["ghrelin"])
        n = PI.feed_self_vitals(vs, texts=["我吃过了"], now=self.t0)
        self.assertEqual(n, 1)
        self.assertEqual(float(vs["last_meal"]), self.t0)
        self.assertLess(float(vs["ghrelin"]), before_ghrelin)
        self.assertEqual(int(vs["_last_self_ts"]), int(self.t0 * 1000))

    def test_texts_does_not_roll_back_talk_at_or_last_msg(self):
        vs = V._defaults()
        vs["_talk_at"] = self.t0 + 100
        vs["last_msg"] = self.t0 + 100
        PI.feed_self_vitals(vs, texts=["我喝了一口水"], now=self.t0)
        self.assertEqual(float(vs["_talk_at"]), self.t0 + 100)
        self.assertEqual(float(vs["last_msg"]), self.t0 + 100)

    def test_store_first_run_seeds_watermark_only(self):
        now = self.t0
        store = _FakeStore([
            {"self": False, "text": "他说的话", "ts": int((now - 60) * 1000)},
            {"self": True, "text": "我吃过了", "ts": int((now - 30) * 1000)},
        ])
        vs = V._defaults()
        vs["last_update"] = now
        n = PI.feed_self_vitals(vs, store=store, chat_key="k1", now=now)
        self.assertEqual(n, 0)
        self.assertEqual(int(vs["_last_self_ts"]), int((now - 30) * 1000))
        self.assertEqual(float(vs["last_meal"]), 0.0)

    def test_store_settles_new_self_messages_after_watermark(self):
        now = self.t0
        store = _FakeStore([
            {"self": True, "text": "旧的一句", "ts": int((now - 30) * 1000)},
        ])
        vs = V._defaults()
        vs["last_update"] = now
        PI.feed_self_vitals(vs, store=store, chat_key="k1", now=now)  # seed
        store.rows.append({"self": True, "text": "我吃过了", "ts": int((now - 5) * 1000)})
        store.rows.append({"self": False, "text": "他说吃了", "ts": int((now - 4) * 1000)})
        n = PI.feed_self_vitals(vs, store=store, chat_key="k1", now=now)
        self.assertEqual(n, 1)
        self.assertAlmostEqual(float(vs["last_meal"]), now - 5, places=3)
        self.assertEqual(int(vs["_last_self_ts"]), int((now - 5) * 1000))

    def test_stale_message_skipped_without_advancing_watermark(self):
        now = self.t0
        mark = int((now - 13 * 3600) * 1000)   # 13 小时前的水位
        vs = V._defaults()
        vs["last_update"] = now
        vs["_last_self_ts"] = mark
        store = _FakeStore([
            {"self": True, "text": "我吃过了", "ts": int((now - 12 * 3600 - 60) * 1000)},
        ])
        n = PI.feed_self_vitals(vs, store=store, chat_key="k1", now=now)
        self.assertEqual(n, 0)
        self.assertEqual(int(vs["_last_self_ts"]), mark)     # 太旧：不推水位
        self.assertEqual(float(vs["last_meal"]), 0.0)

    def test_texts_recent_message_dicts(self):
        now = self.t0
        vs = V._defaults()
        vs["last_update"] = now
        msgs = [{"self": True, "text": "我吃过了", "ts": int((now - 10) * 1000)}]
        n = PI.feed_self_vitals(vs, texts=msgs, now=now)   # 首次：只对水位不补历史
        self.assertEqual(n, 0)
        self.assertEqual(int(vs["_last_self_ts"]), int((now - 10) * 1000))
        msgs.append({"self": True, "text": "我吃了", "ts": int((now - 2) * 1000)})
        n2 = PI.feed_self_vitals(vs, texts=msgs, now=now)
        self.assertEqual(n2, 1)
        self.assertAlmostEqual(float(vs["last_meal"]), now - 2, places=3)

    def test_no_input_returns_zero(self):
        vs = V._defaults()
        self.assertEqual(PI.feed_self_vitals(vs), 0)
        self.assertEqual(PI.feed_self_vitals(vs, store=_FakeStore([]), chat_key="k"), 0)


class TestRunTurn(PromptInjectTestBase):
    def test_run_turn_drink_as_her_lowers_thirst(self):
        res = PI.run_turn("我喝了水", who="her", now=self.t0)
        self.assertIsInstance(res, dict)
        self.assertLess(float(res["state"]["thirst"]), 0.25)
        self.assertTrue(res["block"].strip())
        self.assertIsInstance(res["reply_target"], int)
        self.assertGreaterEqual(res["reply_target"], 1)
        # 落盘了
        self.assertTrue(os.path.isfile(V.STATE))
        loaded = V.load()
        self.assertLess(float(loaded["thirst"]), 0.25)
        # 返回结构齐备
        for k in ("state", "block", "post_text", "wake_text", "yesterday_text",
                  "reply_target", "sections"):
            self.assertIn(k, res)

    def test_run_turn_default_who_him_does_not_feed_her(self):
        # 原口径：他说"我喝了水"是他喝了，不该降她的渴
        res = PI.run_turn("我喝了水", now=self.t0)
        self.assertAlmostEqual(float(res["state"]["thirst"]), 0.25, places=6)

    def test_run_turn_her_texts_settles(self):
        res = PI.run_turn("", now=self.t0, her_texts=["我吃过了"])
        self.assertAlmostEqual(float(res["state"]["last_meal"]), self.t0, places=3)
        self.assertEqual(int(res["state"]["_last_self_ts"]), int(self.t0 * 1000))

    def test_run_turn_store_settles_and_session_reply_target(self):
        now = self.t0
        store = _FakeStore([
            {"self": True, "text": "早先一句", "ts": int((now - 30) * 1000)},
        ])
        # 首次 seed：只对水位
        res0 = PI.run_turn("", now=now, store=store, chat_key="c1")
        self.assertEqual(float(res0["state"]["last_meal"]), 0.0)
        store.rows.append({"self": True, "text": "我吃过了", "ts": int((now - 3) * 1000)})
        session = {"sent": ["我喝了水"]}
        res = PI.run_turn("你好", who="him", now=now, store=store, chat_key="c1",
                          session=session)
        self.assertAlmostEqual(float(res["state"]["last_meal"]), now - 3, places=3)
        # session["sent"] 也回填了（她刚发的"我喝了水"）
        self.assertGreater(float(res["state"]["last_drink"]), 0)
        self.assertIsInstance(session.get("reply_target"), int)
        self.assertEqual(session["reply_target"], res["reply_target"])

    def test_run_turn_with_session_sent_string_and_dict(self):
        res = PI.run_turn("", now=self.t0,
                          session={"sent": [{"text": "我吃过了"}, "我喝了水"]})
        self.assertAlmostEqual(float(res["state"]["last_meal"]), self.t0, places=3)
        self.assertGreater(float(res["state"]["last_drink"]), 0)

    def test_run_turn_includes_wake_and_yesterday_flags(self):
        now = time.time()
        # 造一份昨天的日结数据
        yday = (_dt.date.today() - _dt.timedelta(days=1)).isoformat()
        os.makedirs(VY.HIST_DIR, exist_ok=True)
        with open(os.path.join(VY.HIST_DIR, "%s.jsonl" % yday), "w", encoding="utf-8") as fh:
            for _ in range(3):
                fh.write(json.dumps({"v": {"sleep_quality": 0.5, "valence": 0.5,
                                           "core_temp": 36.5, "sadness": 0.1,
                                           "fever": 0.0, "sleep_debt": 0.5}},
                                    ensure_ascii=False) + "\n")
        VY._CACHE.update(day="", text="")
        # 造一个"刚睡醒"状态：醒着 + groggy_until 在未来
        s = V._defaults()
        s["last_update"] = now
        s["asleep"] = False
        s["groggy_until"] = now + 600
        V.save(s)
        sess = {}
        res = PI.run_turn("", now=now, session=sess, unread=3)
        self.assertIn("【刚睡醒】", res["wake_text"])
        self.assertIn("3 条", res["wake_text"])
        self.assertIn("【昨天的身体】", res["yesterday_text"])
        self.assertEqual(sess.get("wake_vitals_day"), _dt.date.today().isoformat())
        # 同一醒来周期第二次：yesterday 不再重复
        res2 = PI.run_turn("", now=now + 5, session=sess, unread=1)
        self.assertIn("【刚睡醒】", res2["wake_text"])
        self.assertEqual(res2["yesterday_text"], "")
        # include_yesterday=False 时无论如何不给 yesterday
        _clean()
        s = V._defaults()
        s["last_update"] = now
        s["groggy_until"] = now + 600
        V.save(s)
        res3 = PI.run_turn("", now=now, session={}, unread=1, include_yesterday=False)
        self.assertEqual(res3["yesterday_text"], "")

    def test_sections_follow_prompt_order(self):
        res = {
            "wake_text": "W", "yesterday_text": "Y", "block": "B", "post_text": "P",
        }
        self.assertEqual(PI.build_sections(res), ["W", "Y", "B", "P"])
        self.assertEqual(PI.build_sections({"block": " B ", "wake_text": ""}), [" B "])
        self.assertEqual(PI.build_sections({}), [])


class TestWakeAndPost(PromptInjectTestBase):
    def test_wake_block_requires_groggy_and_unread(self):
        now = self.t0
        vs = {"asleep": False, "groggy_until": now + 300}
        w, y = PI.wake_block(vs, session=None, unread=0, now=now)
        self.assertEqual(w, "")
        w, y = PI.wake_block(vs, session=None, unread=2, now=now)
        self.assertIn("他刚才发了 2 条消息", w)
        # 已经醒了（窗口过了）⇒ 不给
        w, y = PI.wake_block(vs, session=None, unread=2, now=now + 400)
        self.assertEqual(w, "")
        # 还在睡 ⇒ 不给
        vs2 = {"asleep": True, "groggy_until": now + 300}
        w, y = PI.wake_block(vs2, session=None, unread=2, now=now)
        self.assertEqual(w, "")

    def test_wake_block_yesterday_once_per_wake_cycle(self):
        now = time.time()
        yday = (_dt.date.today() - _dt.timedelta(days=1)).isoformat()
        os.makedirs(VY.HIST_DIR, exist_ok=True)
        with open(os.path.join(VY.HIST_DIR, "%s.jsonl" % yday), "w", encoding="utf-8") as fh:
            fh.write(json.dumps({"v": {"sleep_quality": 0.5, "valence": 0.5,
                                       "core_temp": 36.5, "sadness": 0.1,
                                       "fever": 0.0, "sleep_debt": 0.5}},
                                ensure_ascii=False) + "\n")
        VY._CACHE.update(day="", text="")
        vs = {"asleep": False, "groggy_until": now + 300}
        sess = {}
        w1, y1 = PI.wake_block(vs, session=sess, unread=1, now=now)
        self.assertIn("【昨天的身体】", y1)
        self.assertEqual(sess["wake_vitals_day"], _dt.date.today().isoformat())
        w2, y2 = PI.wake_block(vs, session=sess, unread=1, now=now + 1)
        self.assertEqual(y2, "")
        # session=None：无状态，每次都可给
        w3, y3 = PI.wake_block(vs, session=None, unread=1, now=now + 1)
        self.assertIn("【昨天的身体】", y3)

    def test_post_text_threshold(self):
        self.assertEqual(PI.post_text_for({"post_want": 0.3}), "")
        self.assertEqual(PI.post_text_for({"post_want": 0.45}), "")
        txt = PI.post_text_for({"post_want": 0.6})
        self.assertEqual(txt, PI.POST_TEXT)
        self.assertIn("【想发点什么】", txt)
        self.assertIn("moments_publish", txt)
        self.assertIn("不想发就略过", txt)

    def test_post_text_in_sections_after_block(self):
        res = {"wake_text": "", "yesterday_text": "", "block": "身体块",
               "post_text": PI.post_text_for({"post_want": 0.8})}
        secs = PI.build_sections(res)
        self.assertEqual(secs, ["身体块", PI.POST_TEXT])


class TestInject(PromptInjectTestBase):
    def test_inject_replaces_slot(self):
        sp = "你是小助手。\n{{VITALS}}\n请自然回应。"
        out = PI.inject(sp, "【生命状态】今天有点累")
        self.assertNotIn("{{VITALS}}", out)
        self.assertIn("【生命状态】今天有点累", out)
        self.assertTrue(out.startswith("你是小助手。"))
        self.assertTrue(out.endswith("请自然回应。"))

    def test_inject_appends_when_no_slot(self):
        sp = "你是小助手。"
        out = PI.inject(sp, "身体块")
        self.assertEqual(out, "你是小助手。\n\n身体块")
        # 幂等：同样文本再拼一次不重复
        out2 = PI.inject(out, "身体块")
        self.assertEqual(out2, out)
        self.assertEqual(out2.count("身体块"), 1)

    def test_inject_accepts_list_or_result_dict(self):
        sp = "系统提示\n{{VITALS}}"
        lst = ["段一", "", "段二"]
        out = PI.inject(sp, lst)
        self.assertIn("段一\n\n段二", out)
        self.assertNotIn("{{VITALS}}", out)
        res = {"wake_text": "", "yesterday_text": "", "block": "生命块",
               "post_text": "【想发点什么】x", "sections": ["生命块", "【想发点什么】x"]}
        out2 = PI.inject("前缀\n{{VITALS}}\n后缀", res)
        self.assertIn("生命块\n\n【想发点什么】x", out2)
        self.assertNotIn("{{VITALS}}", out2)

    def test_inject_empty_block_keeps_original(self):
        sp = "原样。\n{{VITALS}}\n结束"
        self.assertEqual(PI.inject(sp, ""), sp)
        self.assertEqual(PI.inject(sp, "   "), sp)
        self.assertEqual(PI.inject(sp, []), sp)
        self.assertEqual(PI.inject(sp, None), sp)

    def test_inject_modes(self):
        self.assertEqual(PI.inject("无占位", "块", mode="replace"), "无占位")
        out = PI.inject("无占位", "块", mode="append")
        self.assertEqual(out, "无占位\n\n块")
        # 空系统提示词直接作为块
        self.assertEqual(PI.inject("", "块"), "块")

    def test_inject_custom_slot(self):
        out = PI.inject("A\n<<BODY>>\nB", "块", slot="<<BODY>>")
        self.assertEqual(out, "A\n块\nB")


class TestModuleDecoupling(unittest.TestCase):
    def test_prompt_inject_imports_relative_only(self):
        p = os.path.join(REPO_ROOT, "life_state", "prompt_inject.py")
        with open(p, encoding="utf-8") as fh:
            for no, line in enumerate(fh, 1):
                s = line.strip()
                if s.startswith("#"):
                    continue
                self.assertFalse(s.startswith("from agent") or s.startswith("import agent"),
                                 "prompt_inject.py:%d active agent import" % no)
        with open(p, encoding="utf-8") as fh:
            txt = fh.read()
        for bad in ("C:\\Users\\", "C:/Users/", "LOCALAPPDATA"):
            self.assertNotIn(bad, txt)

    def test_exports(self):
        for name in ("SELF_FEED_WINDOW_S", "feed_self_vitals", "run_turn", "wake_block",
                     "inject", "build_sections", "POST_TEXT"):
            self.assertIn(name, PI.__all__)
            self.assertTrue(hasattr(PI, name))
        self.assertEqual(PI.SELF_FEED_WINDOW_S, 12 * 3600)


def tearDownModule():
    shutil.rmtree(DATA_DIR, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)