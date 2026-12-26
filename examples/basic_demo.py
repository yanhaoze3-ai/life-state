# -*- coding: utf-8 -*-
"""最小演示：fresh 状态 → tick → react 几句话 → 时间推进 → 打印 prompt_block。

跑法（在仓库根目录，即含 life_state/ 的目录）：
    python examples/basic_demo.py

数据目录：未设置 LIFE_STATE_DATA 时自动建一个临时目录并在退出时清理，可重复运行。
（分室/开发试跑时可用 LIFE_STATE_SRC 指向包含完整 life_state 包的目录。）
"""
from __future__ import annotations

import atexit
import os
import shutil
import sys
import tempfile
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if os.environ.get("LIFE_STATE_SRC"):
    sys.path.insert(0, os.path.abspath(os.environ["LIFE_STATE_SRC"]))
else:
    sys.path.insert(0, _ROOT)

if not (os.environ.get("LIFE_STATE_DATA") or "").strip():
    _tmp = tempfile.mkdtemp(prefix="life_state_basic_demo_")
    os.environ["LIFE_STATE_DATA"] = _tmp
    atexit.register(shutil.rmtree, _tmp, True)

from life_state import vitals as V  # noqa: E402


def _show(tag, s, keys):
    vals = ", ".join("%s=%.2f" % (k, float(s.get(k) or 0.0)) for k in keys)
    print("  [%s] %s" % (tag, vals))


def main():
    print("数据目录：%s" % V.STATE.rsplit(os.sep, 1)[0])
    now = time.time()

    print("\n1) fresh tick（新状态 + 漂移一轮）")
    s = V.tick(now=now)
    keys = ("thirst", "hunger", "energy", "oxytocin", "arousal", "cortisol")
    _show("fresh", s, keys)

    print("\n2) react：他说的话（who='him'）")
    V.react(s, "抱抱你", now + 1, who="him")
    _show("抱抱你", s, ("oxytocin", "cortisol", "arousal"))

    print("\n3) react：她自己说的话（who='her'）—— 身体词只认她自己")
    V.react(s, "我喝了水", now + 2, who="her")
    _show("我喝了水", s, ("thirst",))
    V.react(s, "我肚子疼", now + 3, who="her")
    _show("我肚子疼", s, ("pain",))
    print("  pain_src =", s.get("pain_src"))

    print("\n4) 时间推进 +2h / +8h（drift）")
    s = V.tick(now=now + 2 * 3600)
    _show("+2h", s, ("thirst", "hunger", "energy"))
    s = V.tick(now=now + 8 * 3600)
    _show("+8h", s, ("thirst", "hunger", "energy"))
    print("  派生键：emotion=%s, body_sense=%s, reply_target=%s" % (
        bool(s.get("emotion")), bool(s.get("body_sense")), s.get("reply_target")))

    print("\n5) prompt_block（只给形容词的生命状态块，可直接注入系统提示词）")
    print(V.prompt_block(s, now + 8 * 3600))


if __name__ == "__main__":
    main()