# -*- coding: utf-8 -*-
"""身体档案（低频）：身高 / 体重 / 三围 / 体脂。

═══ 为什么要单独一层，不塞进 vitals ═══
`data/vitals.json` 是**秒级**的模拟量（激素、体温、睡眠压力），`vitals_history.jsonl`
每小时打一条全量快照（现在 3.6MB / 1480 条）。体格是**低频档案**（一周、一个月才量一次），
塞进去有三个坏处：
  · 历史快照每条都多带一份不变的体格数据 —— 文件白涨；
  · 所有读 `vitals.json` 的地方（prompt、self_panel、live2d 面板、一堆 selftest）
    都要跟着改结构，改动面铺得太开；
  · 两层的时间尺度不同，混在一起以后"这条记录是什么时候量的"就说不清了。
⇒ 单独一份 `data/body.json`，独立读写，谁也不欠谁。

═══ 数据长什么样 ═══
    {
      "schema": 1,
      "profile": {"height_cm":168.0, "birth":"2005-05-20", "cup":"C",
                  "shoe_cm":23.5, "note":"", "at": 1796991293.0},
      "records": [{"t": 1796991293.0, "weight": 51.2, "bust": 86.0, "waist": 62.0,
                   "hip": 90.0, "thigh": 51.0, "arm": 24.0, "fat": null,
                   "note": "他说腰细了", "src": "chat"}],
      "at": 1796991293.0
    }
`records` 只追加、按键升序；每一条可以只填其中几项（今天只称了体重就只记体重）。

═══ 谁写、怎么写 ═══
  · `add_record(...)`：唯一的写入口。**校验范围**后才落盘 —— 她随口说一个 "20kg"
    不许污染档案（这种假数据一旦写进去，之后所有趋势和 BMI 都是错的，而且没人会发现）。
  · 同一天再量 ⇒ 覆盖当天那条（早上一称、晚上一称，不该变成两个点把折线画成锯齿）。
  · 面板走 `POST /body`（白名单字段）、聊天走 `scan_text()`，两条路都收敛到 `add_record`。
  · 异常一律吞掉：录音失败不能影响她回话。

═══ 派生值都是现算的，不落盘 ═══
BMI、腰臀比、体脂估算、与上次的差、经期水肿、睡眠债 —— 全在 `derived()` 里算。
落盘的只有"量出来的数"。理由同 vitals：算出来的东西存两份迟早不一致。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import time

from .paths import data_path

STATE = data_path("body.json")
VITALS = data_path("vitals.json")
HISTORY = data_path("vitals_history.jsonl")

SCHEMA = 1
MAX_RECORDS = 1500          # 一年 365 条用不到；留够四年，超出丢最旧的
DEDUP_WINDOW = 120.0        # 同一条消息 2 分钟内被重复扫到只记一次
SRC_OK = ("panel", "chat", "seed", "import")

#: 字段 → (下限, 上限, 单位, 中文名)。范围是**防错**的，不是医学标准：
#: 只拦"明显是笔误或玩笑"的值（20kg / 168 当体重写 / 腰围 6cm）。
RANGE = {
    "weight": (30.0, 90.0, "kg", "体重"),
    "bust":   (60.0, 130.0, "cm", "胸围"),
    "underbust": (55.0, 120.0, "cm", "下胸围"),
    "waist":  (45.0, 110.0, "cm", "腰围"),
    "hip":    (60.0, 140.0, "cm", "臀围"),
    "thigh":  (30.0, 80.0, "cm", "大腿围"),
    "arm":    (18.0, 45.0, "cm", "上臂围"),
    "calf":   (22.0, 60.0, "cm", "小腿围"),
    "fat":    (8.0, 50.0, "%", "体脂率"),
}
HEIGHT_RANGE = (140.0, 200.0)

#: 记录里允许出现的字段（除了 t / note / src）
NUM_KEYS = tuple(RANGE.keys())

_LAST = {"hash": "", "at": 0.0}


# ── 小工具 ─────────────────────────────────────────────────────────
def _num(v):
    """宽松转 float；转不了返回 None（别用 0 顶替 —— 0 会把折线拉到地板上）。"""
    try:
        if isinstance(v, bool):
            return None
        f = float(v)
        if f != f or f in (float("inf"), float("-inf")):
            return None
        return f
    except Exception:
        return None


def _day(ts: float) -> str:
    """本地自然日（用来判断"同一天量的"）。"""
    try:
        return time.strftime("%Y-%m-%d", time.localtime(float(ts)))
    except Exception:
        return ""


def _norm(text: str) -> str:
    """全角数字/标点转半角，去掉多余空白。"""
    t = str(text or "")
    t = t.translate(str.maketrans("０１２３４５６７８９．：，", "0123456789.:,"))
    return t.strip()


def _defaults() -> dict:
    return {"schema": SCHEMA, "profile": {}, "records": [], "at": 0.0}


# ── 读写 ───────────────────────────────────────────────────────────
def load() -> dict:
    d = _defaults()
    try:
        with open(STATE, encoding="utf-8") as fh:
            raw = json.load(fh)
        if isinstance(raw, dict):
            if isinstance(raw.get("profile"), dict):
                d["profile"] = dict(raw["profile"])
            if isinstance(raw.get("records"), list):
                d["records"] = [r for r in raw["records"] if isinstance(r, dict)]
            d["at"] = _num(raw.get("at")) or 0.0
    except Exception:
        pass
    # 老存档 / 手改过的：排序 + 去非法项（幂等，不改内容）
    d["records"] = _clean_records(d["records"])
    return d


def _clean_records(recs: list) -> list:
    out = []
    for r in recs or []:
        if not isinstance(r, dict):
            continue
        t = _num(r.get("t"))
        if not t or t <= 0:
            continue
        item = {"t": float(t)}
        for k in NUM_KEYS:
            v = _num(r.get(k))
            if v is None:
                continue
            lo, hi = RANGE[k][0], RANGE[k][1]
            if lo <= v <= hi:          # 越界的老数据直接丢掉，别让它带歪趋势
                item[k] = round(v, 1)
        note = str(r.get("note") or "").strip()
        if note:
            item["note"] = note[:120]
        src = str(r.get("src") or "")
        if src in SRC_OK:
            item["src"] = src
        if len(item) > 1:              # 至少得有一个数值
            out.append(item)
    out.sort(key=lambda x: x["t"])
    if len(out) > MAX_RECORDS:
        out = out[-MAX_RECORDS:]
    return out


def save(d: dict) -> None:
    """原子写 + 留一份 .bak（跟 vitals.save 一个路子）。"""
    try:
        d["schema"] = SCHEMA
        d["at"] = time.time()
        os.makedirs(os.path.dirname(STATE), exist_ok=True)
        tmp = STATE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(d, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, STATE)
        try:
            shutil.copy2(STATE, STATE + ".bak")
        except Exception:
            pass
    except Exception:
        pass


def ensure() -> dict:
    """档案不存在就落一份空的（幂等，不覆盖已有内容）。返回当前档案。"""
    d = load()
    if not os.path.exists(STATE):
        save(d)
    return d


# ── 写入口 ─────────────────────────────────────────────────────────
def add_record(weight=None, bust=None, underbust=None, waist=None, hip=None,
               thigh=None, arm=None, calf=None, fat=None,
               note: str = "", src: str = "panel", at: float | None = None) -> tuple:
    """记一条。返回 (ok, msg)。

    · 只填其中几项也行（今天只称了体重就只记体重）；
    · 同一天再量 ⇒ **覆盖**当天那条里对应的字段（不新开一个点）；
    · 任何一项越界 ⇒ 整条拒收，不落盘（宁可少一条，不能污染趋势）。
    """
    vals = {"weight": weight, "bust": bust, "underbust": underbust, "waist": waist,
            "hip": hip, "thigh": thigh, "arm": arm, "calf": calf, "fat": fat}
    picked = {}
    for k, v in vals.items():
        if v is None or v == "":
            continue
        f = _num(v)
        if f is None:
            continue
        lo, hi, unit, cn = RANGE[k]
        if not (lo <= f <= hi):
            return False, "%s %s%s 不在 %g~%g 之间（是不是写错了？）" % (
                cn, ("%.1f" % f).rstrip("0").rstrip("."), unit, lo, hi)
        picked[k] = round(f, 1)
    if not picked:
        return False, "没有可记录的数值"

    now = float(at or time.time())
    d = load()
    recs = d["records"]
    today = _day(now)
    merged = False
    if recs and _day(recs[-1]["t"]) == today:
        recs[-1].update(picked)        # 同一天：并进最后一条
        if note:
            recs[-1]["note"] = str(note).strip()[:120]
        if src in SRC_OK:
            recs[-1]["src"] = src
        merged = True
    else:
        item = {"t": now}
        item.update(picked)
        if note:
            item["note"] = str(note).strip()[:120]
        if src in SRC_OK:
            item["src"] = src
        recs.append(item)
    d["records"] = _clean_records(recs)
    ensure_profile(d)
    save(d)
    bits = "／".join("%s %s%s" % (RANGE[k][3], ("%.1f" % v).rstrip("0").rstrip("."),
                                 RANGE[k][2]) for k, v in picked.items())
    return True, ("已合并今天的记录：" if merged else "已记下：") + bits


def ensure_profile(d: dict | None = None) -> dict:
    """补齐 profile 里的缺省项（身高从 168 起——她自己说过"净身高一米六八"）。"""
    d = d if isinstance(d, dict) else load()
    p = d.get("profile")
    if not isinstance(p, dict):
        p = {}
    h = _num(p.get("height_cm"))
    if h is None or not (HEIGHT_RANGE[0] <= h <= HEIGHT_RANGE[1]):
        p["height_cm"] = 168.0
    for k, v in (("birth", ""), ("cup", ""), ("shoe_cm", ""), ("note", "")):
        if k not in p:
            p[k] = v
    d["profile"] = p
    return p


def set_profile(**kw) -> tuple:
    """改档案（身高/生日/罩杯/鞋码/备注）。身高同样要过范围校验。"""
    d = load()
    p = ensure_profile(d)
    changed = []
    h = kw.get("height_cm")
    if h not in (None, ""):
        f = _num(h)
        if f is None or not (HEIGHT_RANGE[0] <= f <= HEIGHT_RANGE[1]):
            return False, "身高 %s 不在 %g~%g 之间" % (h, HEIGHT_RANGE[0], HEIGHT_RANGE[1])
        p["height_cm"] = round(f, 1)
        changed.append("身高")
    for k, cn in (("birth", "生日"), ("cup", "罩杯"), ("shoe_cm", "鞋码"), ("note", "备注")):
        if k in kw:
            v = kw[k]
            p[k] = v if k in ("birth", "cup", "note") else (_num(v) if v not in (None, "") else "")
            changed.append(cn)
    if not changed:
        return False, "没有可改的项"
    p["at"] = time.time()
    save(d)
    return True, "档案已更新：" + "、".join(changed)


# ── 读 ─────────────────────────────────────────────────────────────
def latest(d: dict | None = None) -> dict | None:
    d = d if isinstance(d, dict) else load()
    recs = d.get("records") or []
    return dict(recs[-1]) if recs else None


def series(days: int = 90, d: dict | None = None) -> list:
    """[(t, weight)] —— 只取有体重的点，按天取当天最后一个值。"""
    d = d if isinstance(d, dict) else load()
    since = time.time() - max(1, int(days)) * 86400.0
    by_day = {}
    for r in d.get("records") or []:
        if r["t"] < since or "weight" not in r:
            continue
        by_day[_day(r["t"])] = (r["t"], r["weight"])
    return [by_day[k] for k in sorted(by_day)]


# ── 派生（现算，不落盘）────────────────────────────────────────────
def bmi_of(w: float, h_cm: float) -> float:
    try:
        h = float(h_cm) / 100.0
        if h <= 0:
            return 0.0
        return round(float(w) / (h * h), 1)
    except Exception:
        return 0.0


def bmi_label(bmi: float) -> str:
    """中国成人标准（不是 WHO 的 25/30 —— 那套对亚洲人偏宽）。"""
    if bmi <= 0:
        return "—"
    if bmi < 18.5:
        return "偏瘦"
    if bmi < 24.0:
        return "正常"
    if bmi < 28.0:
        return "偏重"
    return "肥胖"


def est_fat(bmi: float, age: int) -> float:
    """Deurenberg 估算（女性）：1.20×BMI + 0.23×年龄 − 5.4。

    ⚠️ 只是估算，误差 ±5 个百分点。真正量出来的（`fat` 字段）永远优先显示。
    """
    try:
        if bmi <= 0:
            return 0.0
        return round(max(3.0, min(55.0, 1.20 * bmi + 0.23 * max(0, age) - 5.4)), 1)
    except Exception:
        return 0.0


def age_of(birth: str, now: float | None = None) -> int:
    try:
        s = str(birth or "").strip().replace("/", "-")
        y, m, dd = [int(x) for x in s.split("-")[:3]]
        lt = time.localtime(now or time.time())
        age = lt.tm_year - y - ((lt.tm_mon, lt.tm_mday) < (m, dd))
        return max(0, min(120, age))
    except Exception:
        return 0


def _vitals() -> dict:
    try:
        with open(VITALS, encoding="utf-8") as fh:
            v = json.load(fh)
        return v if isinstance(v, dict) else {}
    except Exception:
        return {}


#: 经期各阶段的水分潴留（kg）。黄体期最明显，这是"体重涨了但不是长肉"的主因。
_SWELL = {"luteal": 0.9, "menstrual": 0.3, "follicular": 0.0, "ovulation": 0.1, "": 0.0}


def _debt_unit() -> float:
    """`sleep_debt` 的 1.0 等于少睡几小时 —— **定义只在 `vitals.SLEEP_DEBT_PER_UNIT`**。

    ⚠️ 懒导入：`vitals` 在 `tick()` 里会 `from . import body`，模块级互相 import 会成环。
       拿不到就退回 3.0（跟 vitals 现值一致），绝不因为取不到常量把面板整页搞崩。
    """
    try:
        from .vitals import SLEEP_DEBT_PER_UNIT as _U
        return float(_U)
    except Exception:                   # noqa: BLE001
        return 3.0


def derived(d: dict | None = None, v: dict | None = None) -> dict:
    """给她自己、也给面板看的一份"现在的体格"（每次现算）。"""
    d = d if isinstance(d, dict) else load()
    v = v if isinstance(v, dict) else _vitals()
    p = ensure_profile(d)
    h = _num(p.get("height_cm")) or 168.0
    lt = latest(d) or {}
    w = _num(lt.get("weight"))
    out = {
        "height_cm": h,
        "birth": p.get("birth") or "",
        "cup": p.get("cup") or "",
        "shoe_cm": _num(p.get("shoe_cm")),
        "age": age_of(p.get("birth") or ""),
        "records": len(d.get("records") or []),
        "last_at": lt.get("t") or 0.0,
    }
    out["weight"] = w
    out["bmi"] = bmi_of(w, h) if w else 0.0
    out["bmi_label"] = bmi_label(out["bmi"]) if w else "—"
    # 围度：每条记录各自取最近一次存在的值（可能上次量了胸围、这次只量了体重）
    for k in ("bust", "underbust", "waist", "hip", "thigh", "arm", "calf", "fat"):
        out[k] = None
        for r in reversed(d.get("records") or []):
            if k in r:
                out[k] = r[k]
                break
    if out["waist"] and out["hip"]:
        out["whr"] = round(out["waist"] / out["hip"], 3)
    else:
        out["whr"] = None
    out["fat_est"] = est_fat(out["bmi"], out["age"] or 20) if out["bmi"] else None
    out["fat_show"] = out["fat"] if out["fat"] is not None else out["fat_est"]

    # 与上一条有体重的记录比
    out["delta"] = None
    if w:
        weighed = [r for r in (d.get("records") or []) if "weight" in r]
        prev = weighed[-2] if len(weighed) >= 2 else None
        if prev:
            out["delta"] = {
                "kg": round(w - prev["weight"], 1),
                "days": round((lt.get("t", 0) - prev["t"]) / 86400.0, 1),
                "from": prev["weight"],
                "at": prev["t"],
            }

    # 经期：解释"这几天为什么重了"（跟 vitals 的 cycle 字段对齐，不另算一套）
    ph = str(v.get("cycle_phase") or "")
    out["cycle"] = {
        "phase": ph,
        "day": _num(v.get("cycle_day")) or 0,
        "len": _num(v.get("cycle_len")) or 0,
        "swell_kg": _SWELL.get(ph, 0.0),
    }

    # 作息：欠觉会拖代谢、也会让水肿更明显
    # ⛔ 2026-12-13 修（复查 P1-5）：`vitals.sleep_debt` 是**归一化**的 0~1 —— 1.0 = 少睡
    #   `SLEEP_DEBT_PER_UNIT`（3）小时，不是"1 小时"。原来直接当小时显示，面板上
    #   "欠觉 0.8h" 实际是 2.4h（差 3 倍）；下面 `debt >= 1.5` 那条提示更是**永远不触发**
    #   （0~1 的值域到不了 1.5）。现在先换算成小时再显示/判断。
    debt = round((_num(v.get("sleep_debt")) or 0.0) * _debt_unit(), 1)
    slept = 0.0
    try:
        # ⛔ 2026-12-16 复查：原来拿 `wake_after - sleep_started` 当已睡时长 ——
        #   可 `wake_after = sleep_started + sleep_need×3600`（这是"打算睡多久"），
        #   于是刚躺下 1 小时，面板就显示"上回睡 4.0h"，醒来 wake_after 清零又变 0。
        #   现在：睡着时报**已经睡了多久**（实时按 last_update 算，最多到 need）；
        #   醒着时报上一觉真实睡了多久（`_wake_up` 落的 `_last_slept_h`）。
        if v.get("asleep"):
            st = _num(v.get("sleep_started")) or 0.0
            nw = _num(v.get("last_update")) or time.time()
            if st and nw > st:
                slept = round(min(float(_num(v.get("sleep_need")) or 24.0),
                                  (nw - st) / 3600.0), 1)
        else:
            slept = round(_num(v.get("_last_slept_h")) or 0.0, 1)
    except Exception:
        pass
    out["sleep"] = {"debt_h": round(debt, 1), "slept_h": slept}

    # 一句人话（面板上那行小字，也给她自己用）
    tips = []
    if out["delta"] and abs(out["delta"]["kg"]) >= 0.3:
        tips.append("%s%.1fkg（%g 天前 %.1f）" % (
            "比上次少 " if out["delta"]["kg"] < 0 else "比上次多 ",
            abs(out["delta"]["kg"]), out["delta"]["days"], out["delta"]["from"]))
    if out["cycle"]["swell_kg"] >= 0.5:
        tips.append("%s里约 %.1fkg 是水，不是长肉" % (
            {"luteal": "黄体期", "menstrual": "经期", "ovulation": "排卵期"}.get(ph, "这段时期"),
            out["cycle"]["swell_kg"]))
    if debt >= 1.5:
        tips.append("欠觉 %.1fh，代谢会慢、水肿更明显" % debt)
    out["tip"] = "；".join(tips)
    return out


def prompt_line() -> str:
    """一行给她自己（要接进提示词时用这一句，别拼一大堆）。"""
    try:
        x = derived()
        if not x.get("weight"):
            return "体格：%gcm（还没量过体重）" % (x.get("height_cm") or 168)
        s = "体格：%gcm / %.1fkg / BMI %.1f（%s）" % (
            x["height_cm"], x["weight"], x["bmi"], x["bmi_label"])
        if x.get("waist") and x.get("bust") and x.get("hip"):
            s += " / 三围 %.0f-%.0f-%.0f" % (x["bust"], x["waist"], x["hip"])
        return s
    except Exception:
        return ""


# ── 聊天里自动记（她说出来的才算）────────────────────────────────
#: 体重：必须有单位。没有单位的数字**一律不抓** —— "我 51" 可能是身高、可能是鞋码，
#:   抓错的代价是档案里多一个假点，而且之后所有趋势都歪。
_RE_W = re.compile(r"(?<![\d.])(\d{2,3}(?:\.\d)?)\s*(kg|KG|公斤|千克|斤)")
#: 围度：必须带部位词，否则 "62" 太容易撞上别的数字
_RE_C = re.compile(r"(胸围|下胸围|腰围|臀围|大腿围|上臂围|臂围|小腿围)"
                   r"\s*[:：]?\s*(\d{2,3}(?:\.\d)?)\s*(?:cm|厘米|公分)?")
#: 体脂
_RE_F = re.compile(r"体脂(?:率)?\s*[:：]?\s*(\d{2}(?:\.\d)?)\s*(?:%|％|个点)?")

_CN_PART = {"胸围": "bust", "下胸围": "underbust", "腰围": "waist", "臀围": "hip",
            "大腿围": "thigh", "上臂围": "arm", "臂围": "arm", "小腿围": "calf"}
_ASK_WORDS = ("多少", "多重", "多高", "几斤", "几公斤", "吗", "呢", "？", "?", "猜")


def scan_text(text: str, who: str = "him", now: float | None = None) -> str:
    """从她这句话里抓体格数据。返回一条说明（没抓到返回空串）。

    ⛔ 只认 `who == "her"`：他说"我称了 70kg"是他自己的体重，不该写进她的档案。
       （他量她？现实里没法量，所以这条不问 who 的另一半。）
    ⛔ 疑问句不抓：「你多重」「多少斤」是在问，不是报告。
    """
    if str(who or "") != "her":
        return ""
    raw = str(text or "")
    t = _norm(raw)
    if not t:
        return ""
    h = hash((t, int((now or time.time()) // DEDUP_WINDOW)))
    if _LAST["hash"] == h:
        return ""
    # 疑问句：整句里出现"多少/多重/吗/?"就不抓（"你猜我多重"也是问）
    if any(w in t for w in _ASK_WORDS):
        _LAST.update(hash=h, at=time.time())
        return ""

    found = {}
    m = _RE_W.search(t)
    if m:
        val = float(m.group(1))
        if m.group(2) == "斤":
            val = val / 2.0
        found["weight"] = round(val, 1)
    for m in _RE_C.finditer(t):
        key = _CN_PART.get(m.group(1))
        if key:
            found[key] = round(float(m.group(2)), 1)
    m = _RE_F.search(t)
    if m:
        found["fat"] = round(float(m.group(1)), 1)
    if not found:
        return ""

    # 指代过滤：数字所在的小句里有"你"却没有"我" ⇒ 说的是他，不是她
    if "你" in t and "我" not in t:
        _LAST.update(hash=h, at=time.time())
        return ""

    ok, msg = add_record(note="她说：" + raw.strip()[:60], src="chat",
                         at=now, **found)
    _LAST.update(hash=h, at=time.time())
    return msg if ok else ""


# ── CLI ────────────────────────────────────────────────────────────
def main() -> int:
    import sys
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    a = sys.argv[1:]
    if not a or a[0] in ("show", "state", "现在"):
        x = derived()
        print(json.dumps(x, ensure_ascii=False, indent=1))
        print()
        print(prompt_line())
        for r in (load().get("records") or [])[-8:]:
            print(" ", time.strftime("%m-%d %H:%M", time.localtime(r["t"])),
                  {k: v for k, v in r.items() if k != "t"})
        return 0
    if a[0] in ("add", "记"):
        kw = {}
        note = ""
        for item in a[1:]:
            if "=" in item:
                k, _, val = item.partition("=")
                if k == "note":
                    note = val
                elif k in NUM_KEYS:
                    kw[k] = val
        ok, msg = add_record(note=note, src="import", **kw)
        print(("✅ " if ok else "❌ ") + msg)
        return 0 if ok else 1
    if a[0] in ("profile", "档案"):
        kw = {}
        for item in a[1:]:
            if "=" in item:
                k, _, val = item.partition("=")
                kw[k] = val
        ok, msg = set_profile(**kw)
        print(("✅ " if ok else "❌ ") + msg)
        return 0 if ok else 1
    print("用法：\n  python -m life_state.body            看现在\n"
          "  python -m life_state.body add weight=51.2 waist=62\n"
          "  python -m life_state.body profile height_cm=168 cup=C")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
