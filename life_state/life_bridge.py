# -*- coding: utf-8 -*-
"""身体视图：把 `data/vitals.json` 归一化成一份**只读**的状态（阈值只有一份）。

**为什么只剩这一层**（2026-11-18 日程子系统下线）：
它原本叫"三系统的桥"——身体 ⇄ 日程 ⇄ 记忆。日程删掉以后，桥的那三件事
（`settle` 日程→身体 / `sync_sleep` 身体→日程 / `commitments` 记忆→日程 / `archive_day` 日程→记忆）
**全部没有落脚点了**，留着就是一堆读不到数据的死代码，所以一起拆了。
现在身体的状态**只由 vitals 自己的漂移 + 聊天反应**决定，不再被任何"作息表"推着走。

留下的是被别的模块当**唯一事实源**用的那部分：
  · `body_view()`  归一化视图（统一阈值 + 2 秒缓存）—— `home_space` / 面板 / `whereabouts` 都读它；
  · `LIMITS`       阈值表 —— 别在别处再写一份数字；
  · `sleep_window()` 夜间睡眠时段（跟 vitals 配置同源）。

⛔ 这里**不写盘**，也不做决策：它只是把 vitals 已经算好的东西翻译成好读的形状。
"""
from __future__ import annotations

import json
import os
import time

from .paths import data_path

VITALS = data_path("vitals.json")

#: 统一阈值 —— **别在别处再写一份数字**（面板、地图、提示词都看这里）。
LIMITS = {
    "cramps_notice": 0.30,   # 有痛经：别安排久站/出门太久
    "cramps_force": 0.40,    # 痛到这个程度：直接躺着
    "sick": 0.35,            # cytokines ≥ 这个 = 在生病
    "pain_notice": 0.30,
    "ease_notice": 0.30,     # 止痛到这个程度：排事时要当"她好了一截"
    "hunger_high": 0.62,
    "thirst_high": 0.62,
    "energy_low": 0.35,
    "sleep_night_hours": 1.5,
}

#: 止痛来源的中文（2026-12-03）：⛔ 别在这里再抄一份词表 —— 认的是 vitals 那张 `PAIN_EASE`
#:   的键，标签也从它那里拿；导入失败才用兜底（life_bridge 不该因为 vitals 起不来就崩）。
try:                                     # pragma: no cover
    from .vitals import (EASE_LABEL as _EASE_LABEL, PAIN_LABEL as _PAIN_LABEL,
                         top_ease_kind as _top_ease_kind, pain_src_top as _pain_src_top)
except Exception:                        # noqa: BLE001
    _EASE_LABEL = {"med": "吃了药", "heat": "敷过了", "rub": "被揉了一阵", "sleep": "睡了一觉"}
    _PAIN_LABEL = {"headache": "头疼", "stomach": "肚子疼", "throat": "嗓子疼",
                   "sore": "身上发酸", "injury": "磕碰的地方疼", "hit": "挨过的地方疼"}
    _top_ease_kind = None
    _pain_src_top = None

_cache = {"at": 0.0, "view": None}


# ── 小工具 ─────────────────────────────────────────────────────────
def _clamp(x, lo=0.0, hi=1.0):
    try:
        return max(lo, min(hi, float(x)))
    except Exception:
        return lo


def _load_json(fp, default=None):
    try:
        with open(fp, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {} if default is None else default


def _to_min(x) -> int:
    try:
        h, m = str(x).split(":")[:2]
        return int(h) * 60 + int(m)
    except Exception:
        return 0


def sleep_window() -> tuple:
    """睡眠时段（分钟）：(睡点, 醒点)。跟 vitals 共用同一份配置。"""
    st, en = "23:10", "07:20"
    try:
        from .config import get_config
        v = (get_config() or {}).get("vitals") or {}
        st = str(v.get("sleep_start") or st)
        en = str(v.get("sleep_end") or en)
    except Exception:
        pass
    return _to_min(st), _to_min(en)


# ── 读：身体（带缓存，避免一次提示词里读三遍盘） ────────────────────
def body_view(now=None, ttl: float = 2.0) -> dict:
    """归一化的身体视图（`home_space` / 面板 / `whereabouts` 都读这一份）。"""
    now = now or time.time()
    if _cache["view"] is not None and (now - _cache["at"]) < ttl:
        return _cache["view"]
    v = _load_json(VITALS, {})
    cramps = float(v.get("cramps") or 0)
    pain = float(v.get("pain") or 0)
    ease = float(v.get("pain_ease") or 0)      # 2026-12-03：止痛压住了多少
    sick = float(v.get("cytokines") or 0) >= LIMITS["sick"]
    # 止痛提到前面来（2026-12-03）：经期那句得知道"她刚吃了药、压下去一截"，
    #   不然排事的人会一直按"疼得动不了"来安排，跟面板上那根掉下去的条子对不上。
    # ⛔ 2026-12-16 复查：这里原来直接比 `ease_src` 的原始峰值（不按半衰期衰减）——
    #   4 小时前吃的那片药早过劲了，还可能被当成"刚吃了药"。改走 vitals.top_ease_kind（同一口径）。
    _es = ""
    try:
        _es = _top_ease_kind(v, now) if _top_ease_kind else ""
        if not _es and isinstance(v.get("ease_src"), dict):
            _ev = 0.0
            for _k, _it in v["ease_src"].items():
                _val = float((_it or {}).get("v") or 0.0) if isinstance(_it, dict) else 0.0
                if _val > _ev:
                    _es, _ev = _k, _val
    except Exception:                     # noqa: BLE001
        _es = ""
    _eased = ease >= LIMITS["ease_notice"]
    lines = []
    if cramps >= LIMITS["cramps_notice"]:
        if _eased:
            lines.append("她这几天在经期，但刚%s、疼被压下去一截：别安排久站/搬东西，"
                         "坐着能做的事照常" % _EASE_LABEL.get(_es, "处理过"))
        else:
            lines.append("她这几天在经期（小腹坠痛 %.0f%%），别安排久站/出门太久/搬东西" % (cramps * 100))
    if sick:
        lines.append("她有点不舒服（免疫反应高），安排成躺着养病、喝热水")
    if pain >= LIMITS["pain_notice"] and not cramps:
        # 2026-11-08：疼痛不再只来自经期，所以这句得说**疼在哪**，
        # 不然提示词里只有"她身上有疼痛"，她自己也说不出是头疼还是哪儿。
        # 2026-12-16：改跟 vitals.pain_src_top 同一口径（按 v×权重 选、原始峰值判 0.2）。
        _top, _tv = "", 0.0
        try:
            if _pain_src_top:
                _top, _tv, _ = _pain_src_top(v, now)
            else:
                _ps = v.get("pain_src") or {}
                for _k, _it in (_ps.items() if isinstance(_ps, dict) else ()):
                    _val = float((_it or {}).get("v") or 0.0) if isinstance(_it, dict) else 0.0
                    if _val > _tv:
                        _top, _tv = _k, _val
        except Exception:                 # noqa: BLE001
            _top, _tv = "", 0.0
        if _top and _tv >= 0.2:
            lines.append("她现在**%s**（%.0f%%），动作少一点，别安排要走要搬的事"
                         % (_PAIN_LABEL.get(_top, "身上疼"), pain * 100))
        else:
            lines.append("她身上有疼痛（%.0f%%），动作少一点" % (pain * 100))
    if _eased and pain >= 0.06:
        # 经期那句已经说了"刚吃了药、压下去一截"，这里只补数值，别连读两遍同样的句子
        if cramps >= LIMITS["cramps_notice"]:
            lines.append("疼还剩 %.0f%%：别当她还疼得动不了，也别当已经全好了" % (pain * 100))
        else:
            lines.append("她刚%s，疼被压下去一截（还剩 %.0f%%）：别当她还疼得动不了，"
                         "也别当已经全好了" % (_EASE_LABEL.get(_es, "处理过"), pain * 100))
    if bool(v.get("asleep")):
        lines.append("她这会儿在睡觉（%s），别排清醒的事" % ("午睡" if str(v.get("sleep_kind")) == "nap" else "夜里睡着了"))
    view = {"cramps": cramps, "sick": sick, "pain": pain, "pain_ease": ease,
            "melatonin": float(v.get("melatonin") or 0),
            "asleep": bool(v.get("asleep")), "sleep_kind": str(v.get("sleep_kind") or ""),
            "energy": float(v.get("energy") or 0.5),
            "hunger": float(v.get("hunger") or 0.0), "thirst": float(v.get("thirst") or 0.0),
            "text": "；".join(lines)}
    _cache.update({"at": now, "view": view})
    return view
