# -*- coding: utf-8 -*-
"""life_state 核心生理引擎测试（标准库 unittest，无第三方依赖）。

跑法（在仓库根目录，即含 life_state/ 的目录）：
    python -m unittest discover -s tests -p "test_engine.py" -v
或：
    python tests/test_engine.py -v

所有落盘都写进本进程临时目录（LIFE_STATE_DATA），不会碰真实 data/。
注意：原项目口径里「吃喝/疼痛」只认她自己说的话（who="her"），
      所以喝水/肚子疼的断言用 who="her"；who="him" 的默认路径单独验证不报错。
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

# ── 必须在 import life_state 之前把数据目录指到临时目录 ────────────────
DATA_DIR = tempfile.mkdtemp(prefix="life_state_engine_test_")
os.environ["LIFE_STATE_DATA"] = DATA_DIR

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from life_state import vitals as V          # noqa: E402
from life_state import excretion_pleasure as X  # noqa: E402
from life_state import body_sense as BS     # noqa: E402
from life_state import body as B            # noqa: E402
from life_state import emotion as E         # noqa: E402
from life_state import scar as S            # noqa: E402
from life_state import vitals_yesterday as VY  # noqa: E402
from life_state import life_bridge as LB    # noqa: E402


def _bind_data_dir() -> None:
    """把各模块的模块级路径常量重新绑到当前 DATA_DIR（防其它测试先 import）。"""
    os.environ["LIFE_STATE_DATA"] = DATA_DIR
    V.STATE = os.path.join(DATA_DIR, "vitals.json")
    V._LOCK_PATH = V.STATE + ".lock"
    V.SAVE_FAIL_PATH = os.path.join(DATA_DIR, "vitals_save_fail.txt")
    B.STATE = os.path.join(DATA_DIR, "body.json")
    B.VITALS = os.path.join(DATA_DIR, "vitals.json")
    B.HISTORY = os.path.join(DATA_DIR, "vitals_history.jsonl")
    S.PATH = os.path.join(DATA_DIR, "scars.json")
    LB.VITALS = os.path.join(DATA_DIR, "vitals.json")
    VY.HIST_DIR = os.path.join(DATA_DIR, "vitals_history")
    VY._CACHE.update(day="", text="")
    LB._cache.update(at=0.0, view=None)
    B._LAST.update(hash="", at=0.0)


def _clean_data_dir() -> None:
    if os.path.isdir(DATA_DIR):
        shutil.rmtree(DATA_DIR, ignore_errors=True)
    os.makedirs(DATA_DIR, exist_ok=True)
    _bind_data_dir()


def setUpModule():
    _bind_data_dir()


class EngineTestBase(unittest.TestCase):
    def setUp(self):
        _clean_data_dir()
        # 关掉随机生病/随机事故对断言的干扰（不改进程外持久配置，只在内存里改开关）
        self.t0 = time.mktime((2026, 6, 15, 10, 0, 0, 0, 0, -1))  # 本地时间 10:00

    def tearDown(self):
        pass


class TestFreshTick(EngineTestBase):
    def test_fresh_tick_creates_state_in_temp_dir(self):
        s = V.tick(now=self.t0)
        self.assertTrue(os.path.isfile(V.STATE))
        self.assertTrue(V.STATE.startswith(DATA_DIR))
        self.assertAlmostEqual(float(s["last_update"]), self.t0, places=3)
        # 关键字段都在
        for k in ("thirst", "hunger", "energy", "pain", "bladder", "bowel",
                  "pleasure", "emotion", "body_sense", "orgasm_stage"):
            self.assertIn(k, s)
        # 默认值基准
        self.assertAlmostEqual(float(s["thirst"]), 0.25, places=6)

    def test_load_after_tick_roundtrip(self):
        s = V.tick(now=self.t0)
        s2 = V.load()
        self.assertAlmostEqual(float(s2["last_update"]), float(s["last_update"]), places=3)
        self.assertAlmostEqual(float(s2["thirst"]), float(s["thirst"]), places=6)


class TestReact(EngineTestBase):
    def _fresh_in_memory(self, now=None):
        s = V._defaults()
        s["last_update"] = now or self.t0
        X.ensure(s)
        return s

    def test_drink_hit_lowers_thirst(self):
        s = self._fresh_in_memory()
        before = float(s["thirst"])
        V.react(s, "我喝了水", self.t0, who="her")
        self.assertLess(float(s["thirst"]), before)
        self.assertEqual(float(s["last_drink"]), self.t0)
        self.assertGreater(float(s.get("urine_boost") or 0.0), 0.0)

    def test_intimate_hug_raises_oxytocin(self):
        s = self._fresh_in_memory()
        ox0, ar0 = float(s["oxytocin"]), float(s["arousal"])
        V.react(s, "抱抱你", self.t0, who="him")
        self.assertGreater(float(s["oxytocin"]), ox0)
        self.assertGreater(float(s["arousal"]), ar0)

    def test_intimate_him_raises_arousal(self):
        s = self._fresh_in_memory()
        ar0 = float(s["arousal"])
        V.react(s, "亲亲你", self.t0, who="him")
        self.assertGreater(float(s["arousal"]), ar0)

    def test_pain_word_records_stomach(self):
        s = self._fresh_in_memory()
        V.react(s, "我肚子疼", self.t0, who="her")
        self.assertIn("stomach", (s.get("pain_src") or {}))
        self.assertGreater(float(s.get("pain") or 0.0), 0.0)

    def test_pain_comfort_words_do_not_match(self):
        s = self._fresh_in_memory()
        V.react(s, "别疼了，不疼不疼", self.t0, who="her")
        self.assertEqual((s.get("pain_src") or {}), {})

    def test_miss_leaves_body_untouched(self):
        s = self._fresh_in_memory()
        snap = {k: s[k] for k in ("thirst", "hunger", "arousal", "oxytocin", "pain")}
        V.react(s, "今天天气真不错", self.t0, who="him")
        for k, v in snap.items():
            self.assertAlmostEqual(float(s[k]), float(v), places=9, msg=k)
        self.assertEqual(float(s["last_msg"]), self.t0)

    def test_who_matters_for_drink(self):
        # 他说"我喝了水"是他喝了 —— 原口径只算她自己，不该喂她的身体
        s = self._fresh_in_memory()
        th0 = float(s["thirst"])
        V.react(s, "我喝了水", self.t0, who="him")
        self.assertAlmostEqual(float(s["thirst"]), th0, places=9)

    def test_default_who_cli_phrases_do_not_raise(self):
        # 验收口径：who 默认 him 的这三句不能抛异常
        for phrase in ("我喝了水", "抱抱你", "肚子好疼"):
            s = self._fresh_in_memory()
            try:
                V.react(s, phrase, self.t0)
            except Exception as e:  # noqa: BLE001
                self.fail("react(%r) 抛异常: %r" % (phrase, e))


class TestTimeAdvanceAndDerive(EngineTestBase):
    def test_tick_advances_over_hours_and_night(self):
        V.tick(now=self.t0)
        # +2h
        s = V.tick(now=self.t0 + 2 * 3600)
        self.assertAlmostEqual(float(s["last_update"]), self.t0 + 2 * 3600, places=3)
        # +8h
        s = V.tick(now=self.t0 + 8 * 3600)
        self.assertAlmostEqual(float(s["last_update"]), self.t0 + 8 * 3600, places=3)
        # 跨夜：从 10:00 推到次日 08:00（+22h），途中可能入睡/醒来
        s = V.tick(now=self.t0 + 22 * 3600)
        self.assertAlmostEqual(float(s["last_update"]), self.t0 + 22 * 3600, places=3)
        for k in ("thirst", "hunger", "energy", "valence", "pain"):
            v = float(s[k])
            self.assertFalse(v != v, msg="%s 是 NaN" % k)
        self.assertIn("emotion", s)
        self.assertIsInstance(s["emotion"], dict)
        self.assertTrue(s["emotion"].get("primary"))

    def test_derive_has_emotion_body_sense_autonomic(self):
        s = V.tick(now=self.t0)
        d = V.derive(s, self.t0)
        # 情绪层
        self.assertIsInstance(d.get("emotion"), dict)
        self.assertIn("primary", d["emotion"])
        self.assertIn("effects", d["emotion"])
        # 身体部位感受（body_sense 派生）
        self.assertIsInstance(d.get("body_sense"), dict)
        self.assertIn("items", d["body_sense"])
        # 自主神经（写回 s 的派生字段）
        for k in ("heart_rate", "breath_rate", "heart_load", "breath_load"):
            self.assertIn(k, d)
        # 排泄/快感派生
        for k in ("bladder_need", "bowel_need", "void_need", "orgasm_stage"):
            self.assertIn(k, d)
        # 情绪层可单独调用
        emo = E.compute(V._defaults())
        self.assertIn("primary", emo)

    def test_body_sense_derive_direct(self):
        s = V._defaults()
        bs = BS.derive(s, self.t0)
        self.assertIsInstance(bs, dict)
        self.assertIn("phase", bs)
        self.assertIsInstance(bs.get("items"), list)

    def test_excretion_defaults(self):
        d = X.defaults()
        self.assertIn("bladder", d)
        self.assertIn("bladder_need", d)
        self.assertIn("orgasm_stage", d)


class TestPromptBlock(EngineTestBase):
    def test_prompt_block_non_empty_chinese_no_raw_table(self):
        s = V.tick(now=self.t0)
        block = V.prompt_block(s, self.t0)
        self.assertIsInstance(block, str)
        self.assertGreater(len(block.strip()), 20)
        self.assertTrue(any("\u4e00" <= ch <= "\u9fff" for ch in block))
        # 不能是 JSON / 状态表：不能把内部字段名直接抛进提示词
        self.assertNotIn("{", block)
        self.assertNotIn("}", block)
        for raw_key in ("thirst", "hunger", "cortisol", "serotonin", "bladder",
                        "body_sense", "last_update", "reply_target"):
            self.assertNotIn(raw_key, block)

    def test_prompt_block_loads_state_when_no_arg(self):
        V.tick(now=self.t0)
        block = V.prompt_block(now=self.t0)
        self.assertGreater(len(block.strip()), 20)


class TestAuxModules(EngineTestBase):
    def test_scar_note_and_block_persist_in_temp_dir(self):
        sc = S.note("测试用的一句话", ts=self.t0)
        self.assertIsNotNone(sc)
        self.assertTrue(os.path.isfile(S.PATH))
        self.assertTrue(S.PATH.startswith(DATA_DIR))
        blk = S.block(now=self.t0)
        self.assertIn("心里的疤", blk)
        st = S.stats()
        self.assertGreaterEqual(st["count"], 1)

    def test_body_record_and_scan_text(self):
        ok, msg = B.add_record(weight=55.0, waist=66.0, src="chat", at=self.t0)
        self.assertTrue(ok, msg)
        self.assertTrue(os.path.isfile(B.STATE))
        dv = B.derived()
        self.assertAlmostEqual(float(dv.get("weight")), 55.0, places=3)
        out = B.scan_text("我体重56.2公斤", who="her", now=self.t0 + 3600)
        self.assertIn("体重", out)
        # 越界拒收
        ok2, _ = B.add_record(weight=20.0, src="chat", at=self.t0 + 7200)
        self.assertFalse(ok2)

    def test_life_bridge_body_view(self):
        s = V.tick(now=self.t0)
        s["cramps"] = 0.5
        s["pain"] = 0.45
        s["pain_src"] = {"stomach": {"v": 0.6, "at": self.t0}}
        V.save(s)
        LB._cache.update(at=0.0, view=None)
        v = LB.body_view(now=self.t0 + 1.0)
        self.assertIn("经期", v["text"])
        # 非经期疼痛也走同一份视图（cramps 归零）
        s["cramps"] = 0.0
        V.save(s)
        LB._cache.update(at=0.0, view=None)
        v2 = LB.body_view(now=self.t0 + 2.0)
        self.assertIn("肚子疼", v2["text"])

    def test_vitals_yesterday_empty_then_data(self):
        _bind_data_dir()
        self.assertEqual(VY.summary(), "")
        yday = (_dt.date.today() - _dt.timedelta(days=1)).isoformat()
        os.makedirs(VY.HIST_DIR, exist_ok=True)
        fp = os.path.join(VY.HIST_DIR, "%s.jsonl" % yday)
        with open(fp, "w", encoding="utf-8") as fh:
            for _ in range(3):
                fh.write(json.dumps({"v": {"sleep_quality": 0.5, "valence": 0.5,
                                           "core_temp": 36.5, "sadness": 0.1,
                                           "fever": 0.0, "sleep_debt": 0.5}},
                                    ensure_ascii=False) + "\n")
        VY._CACHE.update(day="", text="")
        txt = VY.summary()
        self.assertIn("【昨天的身体】", txt)


class TestModuleDecoupling(unittest.TestCase):
    def test_no_active_agent_import_in_sources(self):
        pkg_dir = os.path.join(REPO_ROOT, "life_state")
        hit = []
        for fn in ("vitals.py", "excretion_pleasure.py", "body_sense.py", "body.py",
                   "emotion.py", "scar.py", "vitals_yesterday.py", "life_bridge.py"):
            with open(os.path.join(pkg_dir, fn), encoding="utf-8") as fh:
                for no, line in enumerate(fh, 1):
                    s = line.strip()
                    if s.startswith("#"):
                        continue
                    if s.startswith("from agent") or s.startswith("import agent") \
                            or "from agent import" in s:
                        hit.append("%s:%d:%s" % (fn, no, s))
        self.assertEqual(hit, [], "存在 active 的 agent 导入: %r" % hit)

    def test_no_personal_hardcoded_paths(self):
        pkg_dir = os.path.join(REPO_ROOT, "life_state")
        for fn in ("vitals.py", "excretion_pleasure.py", "body_sense.py", "body.py",
                   "emotion.py", "scar.py", "vitals_yesterday.py", "life_bridge.py"):
            with open(os.path.join(pkg_dir, fn), encoding="utf-8") as fh:
                txt = fh.read()
            for bad in ("C:\\Users\\", "C:/Users/", "LOCALAPPDATA", "QunXiang"):
                self.assertNotIn(bad, txt, msg="%s 含硬编码路径/项目名 %r" % (fn, bad))

    def test_import_does_not_require_agent_package(self):
        env = dict(os.environ)
        env["LIFE_STATE_DATA"] = tempfile.mkdtemp(prefix="life_state_imp_")
        env["PYTHONIOENCODING"] = "utf-8"
        code = ("import sys; import life_state.vitals, life_state.body, life_state.emotion, "
                "life_state.scar, life_state.vitals_yesterday, life_state.life_bridge, "
                "life_state.body_sense, life_state.excretion_pleasure; "
                "assert 'agent' not in sys.modules; print('ok')")
        r = subprocess.run([sys.executable, "-c", code], cwd=REPO_ROOT, env=env,
                           capture_output=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr.decode("utf-8", "replace"))
        self.assertIn("ok", r.stdout.decode("utf-8", "replace"))


class TestCLI(unittest.TestCase):
    def _run(self, args, data_dir):
        env = dict(os.environ)
        env["LIFE_STATE_DATA"] = data_dir
        env["PYTHONIOENCODING"] = "utf-8"
        return subprocess.run([sys.executable, "-m"] + args, cwd=REPO_ROOT, env=env,
                              capture_output=True, timeout=120)

    def test_cli_tick_state_react_prompt(self):
        dd = tempfile.mkdtemp(prefix="life_state_cli_")
        try:
            r = self._run(["life_state.vitals", "tick"], dd)
            self.assertEqual(r.returncode, 0, r.stderr.decode("utf-8", "replace"))
            out = r.stdout.decode("utf-8", "replace")
            obj = json.loads(out)
            self.assertIn("thirst", obj)
            self.assertTrue(os.path.isfile(os.path.join(dd, "vitals.json")))

            r = self._run(["life_state.vitals", "state"], dd)
            self.assertEqual(r.returncode, 0, r.stderr.decode("utf-8", "replace"))
            self.assertIn("thirst", json.loads(r.stdout.decode("utf-8", "replace")))

            for phrase in ("我喝了水", "抱抱你", "肚子好疼"):
                r = self._run(["life_state.vitals", "react", phrase], dd)
                self.assertEqual(r.returncode, 0,
                                 "%s: %s" % (phrase, r.stderr.decode("utf-8", "replace")))
                json.loads(r.stdout.decode("utf-8", "replace"))

            r = self._run(["life_state.vitals", "prompt"], dd)
            self.assertEqual(r.returncode, 0, r.stderr.decode("utf-8", "replace"))
            prompt = r.stdout.decode("utf-8", "replace").strip()
            self.assertGreater(len(prompt), 20)
            self.assertTrue(any("\u4e00" <= ch <= "\u9fff" for ch in prompt))
        finally:
            shutil.rmtree(dd, ignore_errors=True)

    def test_cli_other_modules_run(self):
        dd = tempfile.mkdtemp(prefix="life_state_cli2_")
        try:
            self._run(["life_state.vitals", "tick"], dd)
            for args in (["life_state.body_sense"], ["life_state.body"],
                         ["life_state.excretion_pleasure", "state"],
                         ["life_state.excretion_pleasure", "demo"],
                         ["life_state.vitals_yesterday"]):
                r = self._run(args, dd)
                self.assertEqual(r.returncode, 0,
                                 "%s: %s" % (args, r.stderr.decode("utf-8", "replace")))
        finally:
            shutil.rmtree(dd, ignore_errors=True)


def tearDownModule():
    shutil.rmtree(DATA_DIR, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)