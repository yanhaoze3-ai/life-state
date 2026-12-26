# -*- coding: utf-8 -*-
"""昨日身体-情绪日结（2026-12-26 p1-23）。

为什么要有：
  `data/vitals_history/YYYY-MM-DD.jsonl`（每 5 秒一条、一天几百 MB 级之前上百 KB…实际 5MB/天）
  之前只被 `scripts/vitals_trend.py` / `scripts/live2d_panel.py` 拿去画折线图 ——
  **聊天那条线一个字没读过**。于是昨天她一整天的睡眠质量、情绪基线、体温，
  到了今天开场时没有任何入口；「昨天没睡好 → 今天蔫」只能靠当场重算，没有来处。
  这里把昨天整天压成 ≤80 字的一句，只在【刚睡醒】那第一轮（asleep→醒）注入一次。

口径：
  · 只读、不改任何文件；缺文件 / 坏行 / 没数据 ⇒ 返回空串（不占位、不硬凑）；
  · 只给形容词与一两个数（同 vitals 的「给形容词不给数值表」口径），不教她怎么演；
  · 按日期缓存：一天只算一次（文件 5MB 上下，别每轮都读）。
"""
from __future__ import annotations

import datetime as _dt
import json
import os

from .paths import data_path

HIST_DIR = data_path("vitals_history")

_CACHE = {"day": "", "text": ""}
MAX_CHARS = 80


def _read_day(day):
    """读某一天日文件 → 需要的几个量的均值/极值（流式逐行，只认需要的键）。"""
    fp = os.path.join(HIST_DIR, "%s.jsonl" % day)
    acc = {"sq": [0.0, 0], "val": [0.0, 0], "temp": [0.0, 0], "fever": 0.0,
           "debt": 0.0, "sad": [0.0, 0]}
    if not os.path.isfile(fp):
        return None
    try:
        with open(fp, encoding="utf-8", errors="ignore") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    d = json.loads(line)
                except Exception:
                    continue
                v = d.get("v") if isinstance(d, dict) else None
                if not isinstance(v, dict):
                    continue
                for key, slot in (("sleep_quality", "sq"), ("valence", "val"),
                                  ("core_temp", "temp"), ("sadness", "sad")):
                    x = v.get(key)
                    if isinstance(x, (int, float)) and not isinstance(x, bool):
                        acc[slot][0] += float(x)
                        acc[slot][1] += 1
                for key, slot in (("fever", "fever"), ("sleep_debt", "debt")):
                    x = v.get(key)
                    if isinstance(x, (int, float)) and not isinstance(x, bool):
                        if float(x) > acc[slot]:
                            acc[slot] = float(x)
    except Exception:
        return None
    if not any(acc[k][1] for k in ("sq", "val", "temp", "sad")):
        return None
    return acc


def _mean(pair):
    return (pair[0] / pair[1]) if pair[1] else None


def summary(day=None) -> str:
    """昨天（或指定日期 YYYY-MM-DD）的一天日结，≤80 字；没数据返回空串。"""
    try:
        d = day or (_dt.date.today() - _dt.timedelta(days=1)).isoformat()
        if _CACHE["day"] == d:
            return _CACHE["text"]
        acc = _read_day(d)
        text = ""
        if acc:
            bits = []
            sq = _mean(acc["sq"])
            if sq is not None:
                if sq < 0.45:
                    bits.append("昨夜睡得浅")
                elif sq < 0.60:
                    bits.append("昨夜睡得一般")
                else:
                    bits.append("昨夜睡得还行")
            val = _mean(acc["val"])
            sad = _mean(acc["sad"])
            if val is not None:
                if val < 0.40 or (sad is not None and sad > 0.35):
                    bits.append("心情偏低")
                elif val > 0.66:
                    bits.append("心情不错")
                else:
                    bits.append("心情平稳")
            if acc["fever"] >= 0.3:
                bits.append("有点低烧")
            else:
                temp = _mean(acc["temp"])
                if temp is not None:
                    if temp >= 37.0:
                        bits.append("体温偏高")
                    else:
                        bits.append("体温正常")
            if acc["debt"] >= 0.45:
                bits.append("还欠着觉")
            if bits:
                text = ("【昨天的身体】%s。（只是你昨天剩下的底子，不是让你照着演；"
                        "今天状态怎样仍以此刻为准）" % "、".join(bits))
                if len(text) > MAX_CHARS:
                    text = text[:MAX_CHARS - 1].rstrip("，、；") + "…"
        _CACHE.update(day=d, text=text)
        return text
    except Exception:
        return ""


if __name__ == "__main__":
    import sys
    a = sys.argv[1] if len(sys.argv) > 1 else None
    print(summary(a) or "（昨天没有体征日文件）")