# -*- coding: utf-8 -*-
"""演示提示词注入：`prompt_inject.run_turn` + `inject` 拼进一段示例系统提示词。

跑法（在仓库根目录，即含 life_state/ 的目录）：
    python examples/inject_demo.py

数据目录：未设置 LIFE_STATE_DATA 时自动建一个临时目录并在退出时清理，可重复运行。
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
    _tmp = tempfile.mkdtemp(prefix="life_state_inject_demo_")
    os.environ["LIFE_STATE_DATA"] = _tmp
    atexit.register(shutil.rmtree, _tmp, True)

from life_state import prompt_inject as PI  # noqa: E402

BASE_PROMPT = """你是小助手「阿绫」，用自然、简短的中文陪用户聊天。
下面是你此刻的身体感受（只给形容词，不要对用户提数值或激素）：
{{VITALS}}
请结合你的状态自然回应，不要逐条复述上面的内容。"""


def main():
    now = time.time()

    print("1) run_turn：她喝了水（who='her'）+ 本轮她刚说完一句话")
    res = PI.run_turn(
        "我喝了水", who="her", now=now,
        her_texts=["我喝了一口水"],
        session={}, unread=0,
    )
    print("  reply_target =", res["reply_target"])
    print("  wake_text    =", repr(res["wake_text"]))
    print("  post_text    =", repr(res["post_text"]))
    print("  sections 数量 =", len(res["sections"]))
    print("  ---- block ----")
    print(res["block"])

    print("\n2) inject：替换系统提示词里的 {{VITALS}} 占位符")
    out = PI.inject(BASE_PROMPT, res)
    assert "{{VITALS}}" not in out
    print(out)

    print("\n3) inject：没有占位符时追加到末尾（幂等）")
    out2 = PI.inject("你是小助手。", res["block"])
    out3 = PI.inject(out2, res["block"])
    assert out2 == out3
    print(out2)

    print("\n4) 想发点什么（post_want > 0.45 时的原文提示）")
    print("  低冲动:", repr(PI.post_text_for({"post_want": 0.2})))
    print("  高冲动:", PI.post_text_for({"post_want": 0.8}))


if __name__ == "__main__":
    main()