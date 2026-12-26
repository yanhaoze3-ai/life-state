# -*- coding: utf-8 -*-
"""心里的疤：真被吓到的那件事，不随时间消失。

## 为什么要有

`vitals` 里的 `fear` 半衰期是 **30 分钟**、`dread` 是 12 小时 —— 那两个数是"这一刻有多怕"，
用来决定语气是对的。但"有人拿刀架住你、把你爸脖子划破"这种事，两小时后就跟没发生过一样，
心里干干净净 —— 这不是人。
（2026-12-04 用户："这种事情应该让人很害怕到记一辈子吧"）

⇒ 本模块补的是**另一半**：把"真出过事"记下来（**永久，不删**），并让它一直带着重量：

  · 平时：**不留痕** —— 不主动提，只在 `dread` 上垫一层很薄的底；
  · 被碰到：看到刀 / 血 / 半夜敲门 / 有人说"打劫" ⇒ 当场一激灵（`fear` 抬一截），
    提示词里也会多一行"你怎么了"；
  · 时间越久越淡，但**永远不归零**（salience 有 0.35 的地板）—— 这就是"记一辈子"。

## 口径

1. ⛔ **不编情节**：记的是**原话**（≤3 句）+ 时间 + 群名，一个字的推断都不加。
2. ⛔ **不主动提**：没被碰到就不进提示词 —— 否则她会天天提，像祥林嫂。
3. ⛔ **只在真危险时记**：判定沿用 `vitals` 的 danger 词族（刀/劫/伤人），清谈不算。
4. ⛔ 读写失败一律降级（返回空 / None），**绝不抛** —— 它在每一轮的热路径上。
"""
from __future__ import annotations

import json
import logging
import os
import time

log = logging.getLogger(__name__)

from .paths import data_path

PATH = data_path("scars.json")

#: 一次最多留几条（老的不删，只压到最底下；超过这个数才丢最不痛的那条）
MAX_SCARS = 24

#: 同一场戏的判定窗：这么久的危险原话合并成**一件事**（不然一场戏会记 10 条）
MERGE_WINDOW_S = 6 * 3600

#: 被这些词碰到 ⇒ 一激灵（只对已有的疤生效，没疤时这些词什么都不做）
CUE_WORDS = ("刀", "血", "脖子", "半夜", "敲门", "劫", "绑", "警车", "伤口", "划破")
#: ⛔ 但"刀"这个字在生活里太常见（切菜、削面、剪刀）—— 这些**不算**。
#:   实据：加了疤之后，一句"拿刀切个菜"会让她无缘无故发紧（`danger_selftest` 当场抓到）。
#:   宁可漏掉一次，也别让她从此怕做饭。
BENIGN_WORDS = ("切", "削", "剪", "做饭", "做菜", "菜", "水果", "苹果", "西瓜", "面条", "削皮")

#: 越痛的事越接近 1.0
_SEV_HARD = ("血", "划", "口子", "脖子", "捅", "砍", "枪")
_SEV_MID = ("刀", "劫", "绑", "抢")


def _now(ts=None) -> float:
    try:
        return float(ts if ts is not None else time.time())
    except Exception:
        return time.time()


def _load() -> list:
    try:
        raw = json.load(open(PATH, "r", encoding="utf-8"))
        items = raw.get("scars") if isinstance(raw, dict) else raw
        return [x for x in (items or []) if isinstance(x, dict)]
    except FileNotFoundError:
        return []
    except Exception as e:      # noqa: BLE001
        log.warning("疤记录读取失败（按空处理，不覆盖原文件）：%s", str(e)[:80])
        return []


def _save(items: list) -> None:
    try:
        raw = json.dumps({"scars": items}, ensure_ascii=False, indent=1).encode("utf-8")
        try:
            from . import atomic_io as _aio
        except Exception:           # 独立包不带原项目的 atomic_io ⇒ 退化成同目录原子替换
            _aio = None
        if _aio is not None:
            _aio.atomic_write_bytes(PATH, raw, halt_check=False)
        else:
            os.makedirs(os.path.dirname(PATH), exist_ok=True)
            tmp = "%s.%d.tmp" % (PATH, os.getpid())
            with open(tmp, "wb") as fh:
                fh.write(raw)
            os.replace(tmp, PATH)
    except Exception as e:      # noqa: BLE001
        log.debug("疤记录落盘失败：%s", str(e)[:80])


def _severity(text: str) -> float:
    t = str(text or "")
    if any(w in t for w in _SEV_HARD):
        return 1.0
    if any(w in t for w in _SEV_MID):
        return 0.85
    return 0.70


def salience(sc: dict, now: float = None) -> float:
    """这条疤**此刻**有多重（0~1）。随时间衰减（半衰期 45 天），但**永远不低于 0.35×weight**。

    ⛔ 别改成"归零"：那等于好了伤疤忘了疼，正是这一层要修的东西。
    """
    try:
        w = max(0.0, min(1.0, float((sc or {}).get("weight") or 0.8)))
        t0 = float((sc or {}).get("ts") or 0) or _now()
        days = max(0.0, (_now(now) - t0) / 86400.0)
        return w * (0.35 + 0.65 * (0.5 ** (days / 45.0)))
    except Exception:
        return 0.0


def note(text: str, ts: float = None, chat: str = "", people: str = "") -> dict | None:
    """记下"刚刚真出事了"。同一场戏（6 小时内）合并成一条。返回这条疤。"""
    line = str(text or "").strip().replace("\n", " ")
    if not line:
        return None
    line = line[:60]
    now = _now(ts)
    items = _load()
    # 同一场：合并（只补原话、抬高权重，不新开一条）
    for sc in items:
        try:
            if now - float(sc.get("last_ts") or sc.get("ts") or 0) <= MERGE_WINDOW_S:
                lines = list(sc.get("lines") or [])
                if line not in lines and len(lines) < 6:
                    lines.append(line)
                sc["lines"] = lines
                sc["last_ts"] = now
                sc["weight"] = max(float(sc.get("weight") or 0.7), _severity(line))
                _save(items)
                return sc
        except Exception:
            continue
    sc = {"id": "s%d" % int(now), "ts": now, "last_ts": now, "chat": str(chat or ""),
          "people": str(people or ""), "lines": [line], "weight": _severity(line), "hits": 0}
    items.append(sc)
    if len(items) > MAX_SCARS:
        items.sort(key=lambda x: salience(x))
        items = items[-MAX_SCARS:]
    _save(items)
    return sc


def touch(s: dict, text: str, now: float = None) -> dict | None:
    """被碰到就一激灵：命中线索词且确有疤时，抬 `fear`。返回命中的那条疤。"""
    t = str(text or "")
    if not t or not s:
        return None
    items = _load()
    if not items:
        return None
    best, best_sal = None, 0.0
    for sc in items:
        sal = salience(sc, now)
        if sal < 0.22:
            continue
        if any(w in t for w in CUE_WORDS) and not any(b in t for b in BENIGN_WORDS) and sal > best_sal:
            best, best_sal = sc, sal
    if best is None:
        return None
    try:
        # 已经怕着的时候**少加一点**：一激灵是一下子，不是把人一直按在 1.0 上
        _gain = (0.10 + 0.25 * best_sal) * (1.0 - 0.6 * float(s.get("fear") or 0.0))
        s["fear"] = min(1.0, float(s.get("fear") or 0.0) + _gain)
        s["noradrenaline"] = min(1.0, float(s.get("noradrenaline") or 0.0) + 0.08 * best_sal)
        s["_scar_at"] = _now(now)
        s["_scar_id"] = best.get("id")
        best["hits"] = int(best.get("hits") or 0) + 1
        best["last_hit"] = _now(now)
        _save(items)
    except Exception:           # noqa: BLE001
        pass
    return best


def residual(s: dict, now: float = None) -> None:
    """垫一层很薄的底：疤越重，`dread` 的地板越高（只抬不压）。"""
    try:
        items = _load()
        if not items:
            return
        top = max(salience(sc, now) for sc in items)
        floor = min(0.45, 0.40 * top)
        if float(s.get("dread") or 0.0) < floor:
            s["dread"] = floor
    except Exception:           # noqa: BLE001
        pass


def _rank(line: str) -> float:
    """这句原话"有多扎人"（只用于**挑哪两句写进提示词**，不参与权重计算）。

    ⛔ 为什么不是"取前两句"：一场戏的第一句往往是「打劫」这种干巴巴的开场，
       真正让人记一辈子的是「（掏出长刀）」「不然别怪我刀子不长眼睛」。
    """
    t = str(line or "")
    w = 0.0
    for kw, v in (("刀", 3), ("枪", 3), ("砍", 3), ("捅", 3), ("划", 2), ("血", 2),
                  ("脖子", 2), ("钱", 1), ("命", 1), ("劫", 1)):
        if kw in t:
            w += v
    return w + min(1.0, len(t) / 30.0)


#: "过了多少天" ⇒ "现在还会不会主动提起"（2026-12-04 用户："明天早上就问，过几天几年就不提"）。
#: ⛔ 这里是**说话**的衰减，跟 `salience`（心里有多重）是两个刻度：
#:   疤可以一辈子留着，但"主动问"必须停 —— 三个月后还每早问一遍"你脖子疼吗"，那是病，不是人。
#:   (天数上限, 一句"你现在会怎么样")
_SAY_STAGES = (
    (2.0, "就这两三天，你还会惦记：见到他会想问一句「你脖子还疼吗」「昨晚没做噩梦吧」——"
          "问过就够了，**别每轮都问**。"),
    (14.0, "过了几天了：偶尔会想起来，但**不主动提**了；他提起才会顺着说一句。"),
    (90.0, "已经过去一阵子了：**不会主动提**；只有被提到刀 / 血 / 半夜敲门这类，心里才会紧一下。"),
    (None, "很久以前的事了：**你不再提它**，平时也想不起来；"
           "只有真被戳到（刀、血、半夜有人敲门）才会心里一紧、话变短。"),
)


def say_stage(days: float) -> str:
    """按"过了多少天"给一句现在的说法（纯函数，判据可直接测）。"""
    try:
        d = max(0.0, float(days))
    except Exception:
        d = 0.0
    for cap, txt in _SAY_STAGES:
        if cap is None or d <= cap:
            return txt
    return _SAY_STAGES[-1][1]


def block(limit: int = 2, now: float = None) -> str:
    """给提示词的一段（**没有疤 ⇒ 返回空串，什么都不加**）。"""
    items = _load()
    if not items:
        return ""
    now = _now(now)
    items = sorted(items, key=lambda x: -salience(x))[:max(1, int(limit))]
    _days = min((now - float(x.get("ts") or now)) / 86400.0 for x in items)
    # ⛔ 三年以上：**这一块整个不出现**。她不会主动想，平时也想不起来；
    #   只有 `touch()` 还在起作用（真被刀/血/敲门戳到，身体还是会紧一下）——
    #   那才是"记一辈子"的正确形态：身体记得，嘴上不提。
    if _days > 365 * 3:
        return ""
    lines = ["【心里的疤（真发生过的事）】"]
    # 三个月以内才写"哪一天、原话是什么"；再久就只剩一句"以前出过事"——
    # 细节还在 `data/scars.json` 里，被 recall 问到还能说出来，但不再每轮挂在眼前。
    if _days <= 90:
        for sc in items:
            try:
                when = time.strftime("%m-%d %H:%M", time.localtime(float(sc.get("ts") or 0)))
                raw = [str(x) for x in (sc.get("lines") or [])]
                picked = sorted(raw, key=lambda x: -_rank(x))[:2]
                quotes = "」「".join(x for x in picked if x)
                head = "%s · 有人拿刀/伤人" if any(w in quotes for w in ("刀", "砍", "捅")) else "%s · 那件事"
                lines.append("- " + (head % when) + "：「%s」" % quotes)
            except Exception:
                continue
    lines.append("（**别照着念**。" + say_stage(_days) +
                 " 被戳到的时候，身体先反应：手心发凉、说话变短。）")
    return "\n".join(lines)


def stats() -> dict:
    items = _load()
    return {"count": len(items), "top": [
        {"id": sc.get("id"), "at": time.strftime("%m-%d %H:%M", time.localtime(float(sc.get("ts") or 0))),
         "salience": round(salience(sc), 2), "lines": (sc.get("lines") or [])[:2]}
        for sc in sorted(items, key=lambda x: -salience(x))[:3]]}
