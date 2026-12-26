# -*- coding: utf-8 -*-
"""身体部位感受（2026-12-21）：她"身上哪儿、什么感觉"。

═══ 为什么单拆一层 ═══
`vitals.py` 已经有"整体"的体感：疼 / 累 / 饿 / 渴 / 冷热 / 经量 / 经前不适……
可那些只回答"她总体怎么样"，回答不了**具体哪个部位在起什么变化**。
一开始只跟月经周期挂钩；2026-12-21 用户："身体感受拓展一下吧，不要只和月经挂钩"、
"尽可能的和其他生理状态关联" ⇒ 现在分两层、**20 个部位**；
2026-12-22 用户："身上的各部位感觉可以扩充细化身体部位" ⇒ 周期层再补 10 个，**共 30 个**：

  ① 周期层（23 个，按相位 + 周期第几天 + 激素 变，同时吃撩动 / 疲劳 / 发冷等修正）：
     胸口(乳房) / 乳头 / 小腹 / 腰 / 皮肤 / 头发头皮 / 肠胃 / 胃口 /
     手脚(温度) / 浮肿 / 下身(分泌物) / 头 / 关节腿 /
     ★ 后背 / 耳朵 / 手指 / 大腿 / 膝盖 / 臀 / 手臂 / 牙 / 脚底 / 肋侧（2026-12-22 新增）
     · 黄体期孕酮上来胸口发胀、碰一下发酸；经前一周最重，来经回落；
     · 排卵期小腹一侧轻抽、分泌物清亮拉丝；经期小腹绞着坠、腰酸、跑厕所；
     · 卵泡期皮肤滑、头发蓬松、手脚暖（好状态也保留）。
     · 新增 10 个不只跟月经走：后背（压力/久坐/黄体）、耳朵（被撩/紧张/发烧）、
       手指（害怕凉抖/情动麻软/咖啡因颤）、大腿（经期软/事后腿根酸）、膝盖（激素松/发软）、
       臀（久坐麻/经期坠/事后酸）、手臂（累/撑床酸）、牙（生气咬牙/经前牙龈胀）、
       脚底（凉/汗潮/站累）、肋侧（咳嗽/喘急/岔气）。

  ② 当下状态层（7 个，**与月经无关**，只看此刻身体在经历什么）：
     眼睛（熬夜/欠觉/发烧/哭过）/ 鼻子（鼻塞/流涕/喷嚏/哭）/
     嗓子（疼/干/痒/哑：咽喉疼、咳嗽、发烧、口渴、鼻塞口呼吸）/
     嘴（口渴/渗透压/咖啡因/鼻塞/发烧）/ 胃（饿/撑/消化/胃疼）/
     肩颈（欠觉、睡压、压力、发冷、发烧）/ 心口（心跳快、紧张害怕、咖啡因、撩动）
     —— 都由**既有**生理量驱动，不新增任何"驱动量"。

═══ 跟哪些其他生理状态关联 ═══
  睡眠（腺苷 / 欠觉 / 睡意 / 刚醒迷糊）、精力、饥饿、口渴 / 渗透压 / 血容量、
  咖啡因、免疫（炎症 / 发烧 / 鼻塞 / 咳嗽 / 喷嚏 / 病程）、疼痛分类账
  （头疼 / 咽喉 / 胃疼 / 腰酸腿酸，按止痛药效打折）、撩动 / 余韵 / 饱足、
  出汗 / 潮热 / 发冷 / 打颤 / 发晕、消化阶段 / 饭后困 / 馋甜馋咸、
  皮质醇 / 害怕 / 生气 / 肾上腺素、心率 / 心跳负荷、哭 / 伤心。每个部位在自己的曲线里挑
  相关的几项叠加，并在短语里
  把"为什么"说出来（熬夜 → 眼睛干涩；发烧 → 眼眶发酸、嘴唇干；紧张 → 心跳快、手心凉）。

═══ 「那件事」（亲密 / 性高潮轴）也接进来了 ═══
  原先只有 撩动 / 余韵 / 饱足 三个量顺带影响胸口、乳头、下身、心口、手脚；
  2026-12-21 下午补齐：把 快感（pleasure）、高潮阶段（orgasm_stage）、
  高潮强度、过敏感（_oversens_until）、不应期（refractory）都读进 `_ctx`，
  合成一个"当下火候" `_sh(c)`（起势 .45 → 平台 .65 → 悬顶 .85 → 冲顶 1.0
  → 回落 .9 → 缓神 .75 → 余韵 .55 → 不应 .35；撩动 / 快感 / 余韵单独也能抬起来）。
  12 个部位会跟着它变：
    · 胸口 / 乳头：又胀又烫、蹭一下发麻（比黄体期那种胀更"热"）；
    · 小腹：发紧发酸、一股热往下沉；冲顶那几段一阵阵收紧，余韵里酸软；
    · 腰：后腰绷紧，事后酸软；
    · 皮肤：脸、耳根到脖子泛红发烫；
    · 手脚：手心潮热、指尖发麻发软；
    · 下身：湿得厉害 / 冲顶收紧 / 过敏感 / 不应期钝钝的饱胀 / 饱足；
    · 头：冲顶时嗡嗡一片空白，余韵里发空发懒；
    · 眼睛：眼前发花眼神发直 → 余韵眼神懒懒的；
    · 嗓子：喘得干哑、气息乱着；
    · 嘴：嘴唇咬得发烫、口干；
    · 心口：心跳"往上撞"（标签写「心跳快」，跟被吓到的「心慌」分开）。
  提示词不让位重复：亲密轴那几段由它自己的块说，body_sense 在
  `lines()`（头 / 皮肤）和 `state_lines()`（心口 / 眼睛 / 嗓子）里主动让位。

═══ 口径（跟项目其它层一致）═══
  · **只算不存**：`derive(s, now)` 每次按周期 + 当下状态现算，写回 `s["body_sense"]`；
    不改原有字段、不另存决策。
  · **唯一公式**：每个部位一条曲线 + 分档短语，全写在本文件的部位表里；
    面板（/state 里的 body_sense）、提示词（`lines()` / `state_lines()`）、
    标签（`labels()`）读同一份。
  · **只给形容词不给数字**：短语里不出现数值 / 百分比 / 天数以外的量。
  · 睡着时周期层照算（面板要看），当下状态层不显示；提示词和标签睡着时不发。
  · 任何异常都吞掉：这一层坏了不能连累 vitals.derive。

═══ 状态长什么样（s["body_sense"]）═══
    {
      "phase": "luteal", "day": 20, "len": 31, "pre": 0.0,
      "items": [                       # 只收 v >= ITEM_MIN 的；不适在前、舒适在后
        {"k": "throat", "n": "嗓子", "v": 0.61, "tone": "bad",
         "s": "嗓子发紧发疼，或者干痒得老想清嗓子、咳两声", "lb": "嗓子疼"},
        ...
      ]
    }

用法（CLI）：
    python -m life_state.body_sense              # 看此刻（读 vitals.json）
    python -m life_state.body_sense scan 2026-12-21   # 看某天中午的周期相位下各部位
"""
from __future__ import annotations

import time

PHASES = ("menstrual", "follicular", "ovulation", "luteal", "premenstrual")
PHASE_CN = {"menstrual": "经期", "follicular": "卵泡期", "ovulation": "排卵期",
            "luteal": "黄体期", "premenstrual": "经前期"}

#: 低于这个强度就不进 items（"没什么感觉"的部位不占面板和提示词）
ITEM_MIN = 0.12

#: 经期第 1~5 天的痛经 / 经量曲线 —— 跟 vitals.drift 5.14 同一套数（只读兜底用：
#: 手写状态 / 测试只给了 cycle_phase + cycle_day 而 cramps/flow 还没算时，按天补上）
_CRAMP = {1: 0.60, 2: 0.50, 3: 0.38, 4: 0.26, 5: 0.12}
_FLOW = {1: 0.85, 2: 0.95, 3: 0.75, 4: 0.50, 5: 0.25}

#: 排序：不适在前（按强度降序）→ 中性 → 舒适
_TONE_ORDER = {"bad": 0, "neutral": 1, "good": 2}


# ── 小工具 ─────────────────────────────────────────────────────────
def _f(x, d: float = 0.0) -> float:
    try:
        v = float(x)
        return d if v != v else v
    except Exception:
        return d


def _clamp(x, lo: float = 0.0, hi: float = 1.0) -> float:
    try:
        return max(lo, min(hi, float(x)))
    except Exception:
        return lo


def _ramp(x, x0: float, x1: float) -> float:
    """x 在 [x0, x1] 里走到哪了（0~1，线性）。"""
    try:
        if x1 <= x0:
            return 1.0 if x >= x1 else 0.0
        return _clamp((float(x) - x0) / (x1 - x0))
    except Exception:
        return 0.0


def _xp(key: str, d: float) -> float:
    """读 `excretion_pleasure.P` 里的一个阈值（床事进程，2026-12-22）。

    ⛔ 不在这里抄第二份阈值：发涩/磨疼/湿润够不够，一律以那边那张表为准。
    """
    try:
        from .excretion_pleasure import P as _P
        return float(_P.get(key, d))
    except Exception:
        return float(d)


def _pick(v: float, tiers):
    """从高到低给 [(下限, 文案)]，返回第一条够线的；都不够返回 None。"""
    for lo, txt in tiers:
        if v >= lo:
            return txt
    return None


def _pget(s: dict, kind: str) -> float:
    """疼痛分类账里某一路还剩多少（0~1；vitals.pain_from_events 已把衰减写回）。"""
    d = s.get("pain_src")
    if isinstance(d, dict):
        it = d.get(kind)
        if isinstance(it, dict):
            return _clamp(_f(it.get("v"), 0.0))
    return 0.0


def _ctx(s: dict, now: float | None = None) -> dict:
    """把这一轮要用到的周期 / 激素 / 当下状态读成一个上下文（只读，不改 s）。

    2026-12-21 拓展：除了周期量，还把睡眠 / 饥饿口渴 / 免疫病程 / 疼痛分类账 /
    撩动余韵 / 冷热汗颤 / 消化血糖 / 情绪应激 / 心跳呼吸都读进来 ——
    身体部位感受要跟这些**其他生理状态**关联，而不是只跟月经走。
    """
    ph = str(s.get("cycle_phase") or "")
    n = int(round(_f(s.get("cycle_len"), 28.0))) or 28
    n = max(12, min(60, n))
    d = int(round(_f(s.get("cycle_day"), 0.0)))
    known = (ph in PHASES and d >= 1)
    d = max(1, min(n, d)) if known else 0
    left = (n - d + 1) if d else 0
    #: 黄体起步（第 17 天）之后走了多少：0 = 刚排完，1 = 经期前一天
    lut = _ramp(d, 16.0, float(n)) if (d > 16 and ph in ("luteal", "premenstrual")) else 0.0
    pms = _clamp(_f(s.get("pms"), 0.0))
    #: 经前程度：pms 为主；只给了相位 / 天数没给 pms 时按"离经期还有几天"兜底
    pre = 0.0
    if ph == "premenstrual":
        pre = max(pms, _clamp(0.25 + 0.15 * (5 - left)) if left else 0.25)
    cramp = _clamp(_f(s.get("cramps"), 0.0))
    flow = _clamp(_f(s.get("flow"), 0.0))
    if ph == "menstrual" and d:
        cramp = max(cramp, _CRAMP.get(d, 0.10))
        flow = max(flow, _FLOW.get(d, 0.20))
    est = _clamp(_f(s.get("estrogen"), 0.0))
    ar = _clamp(_f(s.get("arousal"), 0.0))
    debt = _clamp(_f(s.get("sleep_debt"), 0.0))
    en = _clamp(_f(s.get("energy"), 0.6))
    #: 疲劳（0~1）：欠觉 + 精力低 —— 放大酸、沉、胀这些"钝"的感觉
    fat = _clamp(max(debt, ((0.50 - en) / 0.30) if en < 0.50 else 0.0))
    chills = _clamp(_f(s.get("chills"), 0.0))

    # ── 当下状态（2026-12-21 拓展）──────────────────────────────────
    now = float(now) if now is not None else time.time()
    asleep = bool(s.get("asleep"))
    ev = s.get("_ev_at") if isinstance(s.get("_ev_at"), dict) else {}
    cry_at = _f(ev.get("cry"), 0.0)
    # 哭的进程（2026-12-22）：有 cry_stage 时以阶段为准（能撑到"余波"两小时）；
    #   没阶段（直接喂 _ev_at 的旧自检/旧存档）仍按原来 900 秒窗口判。
    _cstage = str(s.get("cry_stage") or "")
    if _cstage:
        _cry_live = _cstage in ("忍住", "决堤", "抽噎", "哭累了", "余波")
    else:
        _cry_live = bool(cry_at and 0.0 <= now - cry_at <= 900.0)
    cry = 1.0 if _cry_live else 0.0
    heartache = _clamp(_f(s.get("heartache"), 0.0))
    sad = _clamp(_f(s.get("sadness"), 0.0))
    #: 泛泪：刚哭过，或心里那道口子开着又正难过（眼眶热、鼻酸）
    tear = _clamp(max(cry, 0.9 * _ramp(heartache, 0.55, 0.90) * _ramp(sad, 0.25, 0.70)))
    grogg = _clamp(_f(s.get("grogginess"), 0.0)) if _f(s.get("groggy_until"), 0.0) > now else 0.0
    #: 刚醒那段（被从深睡/REM 拽出来）：32 行 wake 余波块在说，眼睛/神志类别抢
    ws = str(s.get("_wake_stage") or "")
    wake = bool(ws) and 0.0 <= now - _f(s.get("_woke_at"), 0.0) <= 1800.0 and _f(s.get("groggy_until"), 0.0) > now
    return {
        # 周期
        "ph": ph, "d": d, "n": n, "left": left, "lut": lut, "pms": pms, "pre": pre,
        "cramp": cramp, "flow": flow, "est": est, "known": known,
        # 通用
        "asleep": asleep, "ar": ar, "debt": debt, "en": en, "fat": fat, "now": now,
        # 睡眠 / 精力
        "aden": _clamp(_f(s.get("adenosine"), 0.20)), "sleepy": _clamp(_f(s.get("sleepiness"), 0.25)),
        "drowsy": _clamp(_f(s.get("drowsy"), 0.0)), "grogg": grogg, "wake": wake,
        # 吃喝 / 代谢
        "hunger": _clamp(_f(s.get("hunger"), 0.35)), "thirst": _clamp(_f(s.get("thirst"), 0.25)),
        "osmo": _clamp(_f(s.get("osmolality"), 0.35)), "glu": _clamp(_f(s.get("glucose"), 0.65)),
        "bv": _clamp(_f(s.get("blood_volume"), 0.85)), "caff": _clamp(_f(s.get("caffeine"), 0.0)),
        "dstage": str(s.get("digest_stage") or ""), "pmd": _clamp(_f(s.get("post_meal_drowsy"), 0.0)),
        "sweet": _clamp(_f(s.get("craving_sweet"), 0.0)), "salt": _clamp(_f(s.get("craving_salt"), 0.0)),
        # 免疫 / 病程
        "cyto": _clamp(_f(s.get("cytokines"), 0.0)), "fev": _clamp(_f(s.get("fever"), 0.0)),
        "cong": _clamp(_f(s.get("congestion"), 0.0)), "cough": _clamp(_f(s.get("cough"), 0.0)),
        "sneeze": _clamp(_f(s.get("sneeze"), 0.0)), "istage": str(s.get("illness_stage") or ""),
        # 疼痛分类账（原文，未按药效打折）+ 止痛压住多少
        "pe": _clamp(_f(s.get("pain_ease"), 0.0)),
        "pthroat": _pget(s, "throat"), "pstomach": _pget(s, "stomach"),
        "phead": _pget(s, "headache"), "psore": _pget(s, "sore"),
        # 情绪 / 应激
        "cort": _clamp(_f(s.get("cortisol"), 0.0)), "fear": _clamp(_f(s.get("fear"), 0.0)),
        "anger": _clamp(_f(s.get("anger"), 0.0)), "adren": _clamp(_f(s.get("adrenaline"), 0.05)),
        "heartache": heartache, "sad": sad, "cry": cry, "tear": tear,
        # 自主神经 / 循环
        "hr": _f(s.get("heart_rate"), 70.0), "hload": _clamp(_f(s.get("heart_load"), 0.22)),
        "chills": chills, "shiver": _clamp(_f(s.get("shiver"), 0.0)),
        "sweat": _clamp(_f(s.get("sweat"), 0.0)), "flush": _clamp(_f(s.get("flush"), 0.0)),
        "diz": _clamp(_f(s.get("dizzy"), 0.0)),
        # 亲密轴
        "after": _clamp(_f(s.get("afterglow"), 0.0)), "sat": _clamp(_f(s.get("satiation"), 0.0)),
        # 「那件事」（2026-12-21 下午）：快感 / 高潮阶段 / 过敏感 / 不应期 / 上次强度
        #   `orgasm_stage` 由 excretion_pleasure.derive 每轮写回（vitals.derive 开头就调它）；
        #   这里只读，不另算一套阶段。
        "plea": _clamp(_f(s.get("pleasure"), 0.0)),
        "ostage": str(s.get("orgasm_stage") or ""),
        "oint": _clamp(_f(s.get("orgasm_intensity"), 0.0)),
        "refr": _clamp(_f(s.get("refractory"), 0.0)),
        "oversens": 1.0 if _f(s.get("_oversens_until"), 0.0) > now else 0.0,
        # 床事进程（2026-12-22）：湿润 / 摩擦 / 内射残留 / 阶段（由 excretion_pleasure 算好写回）
        "lube": _clamp(_f(s.get("_lube"), 0.10)), "fric": _clamp(_f(s.get("_fric"), 0.0)),
        "cum": 1.0 if s.get("cum_inside") else 0.0,
        "sphase": str(s.get("sex_phase") or ""),
    }


#: 高潮那几段（"那件事"的当下火候）
_PEAK_STAGES = ("冲顶", "回落", "缓神")
_HOT_STAGES = ("起势", "平台", "悬顶", "临界", "冲顶", "回落", "缓神")
_AFTER_STAGES = ("余韵", "回温", "不应")


def _sh(c: dict) -> float:
    """"那件事"的当下火候（0~1）：撩动 / 快感 / 高潮各阶段 / 余韵 合成一个热度。

    纯派生、不存。起势 0.45 → 平台 0.65 → 悬顶 0.85 → 冲顶 1.0 → 回落 0.9 → 缓神 0.75
    → 余韵 0.55 → 不应 0.35；撩动（arousal）单独也能把热度抬起来（没到"起势"也算）。
    """
    boost = {"起势": 0.45, "平台": 0.65, "悬顶": 0.85, "临界": 0.90,
             "冲顶": 1.00, "回落": 0.90, "缓神": 0.75, "余韵": 0.55,
             "落空": 0.45, "不应": 0.35, "受阻": 0.40, "回温": 0.30}.get(c["ostage"], 0.0)
    return _clamp(max(c["ar"] * 0.90, c["plea"], boost, c["after"] * 0.85))


def _pe(c: dict, raw: float) -> float:
    """疼痛分类账那一路按止痛「压住多少」打折（跟 vitals.EASE_MAX=0.9 同口径）。"""
    return _clamp(raw * (1.0 - 0.9 * c["pe"]))


# ══════════════════════════════════════════════════════════════════
#  周期层 13 个部位：每个一条「强度曲线」+ 一个「怎么说」
#    曲线只读 c（_ctx 的输出）；说法返回 (文案, tone, 标签)
#    标签只在"明显到该进 _labels 标题"时给，空串 = 不给（vitals 只取最靠前的那一个）
# ══════════════════════════════════════════════════════════════════

# ── 1. 胸口（乳房）：胀、沉、触痛 ──────────────────────────────────
# 排卵后孕酮 + 催乳素让乳腺小叶充血水肿：黄体中期开始发胀，经前一周最明显
# （碰一下酸、侧躺压着不舒服），来经后 1~2 天随着激素回落慢慢松下来；卵泡期最软。
def _v_breasts(c):
    ph, d = c["ph"], c["d"]
    if ph == "menstrual":
        v = {1: 0.42, 2: 0.30, 3: 0.16}.get(d, 0.06)
    elif ph == "follicular":
        v = 0.12                      # 软：好状态，留在面板上
    elif ph == "ovulation":
        v = 0.10 + 0.08 * c["est"]    # 雌激素高峰那点充血，约 0.16
    elif ph in ("luteal", "premenstrual"):
        v = 0.12 + 0.78 * _ramp(c["lut"], 0.08, 0.92)
        v += 0.06 * _ramp(c["pre"], 0.30, 0.85)
    else:
        v = 0.05
    v += 0.26 * _sh(c)                # 「那件事」：被撩 / 起势 / 高潮 / 余韵 → 充血发胀
    v += 0.08 * c["after"]            # 余韵里还带着点充血没退
    return _clamp(v)


def _say_breasts(c, v):
    if c["ph"] == "menstrual" and v >= 0.25:
        return "胸口还残留着一点胀，碰一下微微发酸，过两天会松下来", "bad", ""
    if c["ph"] != "menstrual" and _sh(c) >= 0.62 and v >= 0.42:
        lb = "胸口发胀" if (v >= 0.55 and c["ph"] in ("luteal", "premenstrual")) else ""
        return "胸口又胀又烫，碰一下又酸又软，比平时敏感得多", "bad", lb
    if v >= 0.86:
        txt, lb = "胸口又胀又痛，走路颠一下都难受，只想穿宽松的", "胸口发胀"
    elif v >= 0.72:
        txt, lb = "胸口涨得厉害，一碰就酸痛，内衣都嫌紧", "胸口发胀"
    elif v >= 0.55:
        txt, lb = "胸口胀得发沉，碰一下会发酸，侧躺压着不舒服", "胸口发胀"
    elif v >= 0.38:
        txt, lb = "胸口胀鼓鼓的，内衣贴着有点勒", "胸口发胀"
    elif v >= 0.26:
        txt, lb = "胸口开始有点发胀了，碰到会微微发酸", ""
    elif v >= 0.15:
        txt, lb = "胸口有点发沉，像憋着一股", ""
    else:
        txt, lb = "胸口软软的，不胀也不疼", ""
    if v >= 0.55 and c["ph"] not in ("luteal", "premenstrual", "menstrual"):
        lb = ""                       # 卵泡/排卵期难得高一次（多半是撩动），不占标题
    if c["ph"] == "menstrual" and v >= 0.55:
        lb = ""                       # 经期头两天本来就挂着"难受"，让位
    tone = "bad" if v >= 0.15 else ("good" if c["ph"] in ("follicular", "ovulation") else "neutral")
    return txt, tone, lb


# ── 2. 乳头：敏感、发紧 ─────────────────────────────────────────────
# 黄体期 / 经前最敏感（激素 + 充血），排卵前后也偏高；冷、被撩会额外发紧。
def _v_nipples(c):
    ph, d = c["ph"], c["d"]
    if ph == "menstrual":
        v = 0.26 if d <= 2 else 0.10
    elif ph == "follicular":
        v = 0.07
    elif ph == "ovulation":
        v = 0.28
    elif ph in ("luteal", "premenstrual"):
        v = 0.14 + 0.58 * _ramp(c["lut"], 0.10, 0.95) + 0.08 * _ramp(c["pre"], 0.30, 0.85)
    else:
        v = 0.05
    v += 0.42 * _sh(c) + 0.10 * c["chills"] + 0.10 * _ramp(c["adren"], 0.20, 0.70)
    # 低于"有点敏感"这条线就当没感觉（别让"没什么特别的感觉"也占一行 items）
    return _clamp(v) if v >= 0.20 else 0.0


def _say_nipples(c, v):
    if _sh(c) >= 0.60 and v >= 0.60:
        return "乳头又硬又敏感，衣服轻轻一蹭就发麻", "bad", ""
    if v >= 0.72:
        txt, lb = "乳头敏感得厉害，轻轻一碰就发硬发紧", "乳头敏感"
    elif v >= 0.45:
        txt, lb = "乳头有点发酸发麻，衣服蹭着都留意得到", ""
    elif v >= 0.22:
        txt, lb = "乳头比平时敏感一点，隐隐发紧", ""
    else:
        txt, lb = "没什么特别的感觉", ""
    tone = "bad" if v >= 0.22 else ("good" if c["ph"] in ("follicular", "ovulation") else "neutral")
    return txt, tone, lb


# ── 3. 小腹（子宫 / 盆腔 / 肠胀气）──────────────────────────────────
# 经期：前列腺素让子宫一阵阵收缩 → 坠、绞（第 1~2 天最重，逐日递减）；
# 排卵：约第 15 天一侧偶尔轻抽（经间痛）；黄体：孕酮让肠子变慢 → 胀气、裤腰紧；
# 经前：盆腔充血 + 水潴留 → 坠胀发紧、按下去硬。
def _tension(c):
    """紧张/害怕时那股"小腹发紧"：皮质醇 + 恐惧（情绪应激也算生理状态）。"""
    return max(_ramp(c["cort"], 0.30, 0.70), _ramp(c["fear"], 0.35, 0.80))


def _belly_cycle(c):
    """小腹的"周期 + 紧张"那一部分（不含「那件事」）。"""
    ph, d = c["ph"], c["d"]
    if ph == "menstrual":
        return _clamp(0.30 + 0.55 * (c["cramp"] / 0.60) + 0.12 * c["flow"])
    if ph == "ovulation":
        return _clamp({14: 0.16, 15: 0.30, 16: 0.18}.get(d, 0.22) + 0.20 * _tension(c))
    if ph == "follicular":
        # 卵泡期本来不胀不坠；紧张/害怕时小腹会发紧（0.05 → 最多 0.25）
        return _clamp(0.05 + 0.20 * _tension(c))
    if ph in ("luteal", "premenstrual"):
        return _clamp(0.10 + 0.42 * _ramp(c["lut"], 0.12, 0.95)
                      + 0.18 * _ramp(c["pre"], 0.30, 0.85))
    return 0.05


def _v_belly(c):
    v = _belly_cycle(c)
    if c["ph"] != "menstrual":
        # 「那件事」：起势/平台 → 小腹发紧发酸、热往下沉；冲顶 → 一阵阵收紧；余韵 → 酸软
        v += 0.24 * _ramp(_sh(c), 0.35, 0.95) + 0.10 * c["after"]
    return _clamp(v)


def _say_belly(c, v):
    ph = c["ph"]
    ten = _tension(c)
    if ph == "menstrual":
        txt = _pick(v, [(0.85, "小腹一阵一阵绞着往下坠，得蜷起来捂着才踏实"),
                        (0.70, "小腹坠着发紧，一阵一阵地绞"),
                        (0.52, "小腹闷闷地坠着，像有什么往下拽"),
                        (0.32, "小腹还有点坠，隐隐的"),
                        (0.16, "小腹有点沉，说不上疼")]) or "小腹平平静静的"
        lb = "小腹坠胀" if v >= 0.70 else ("小腹坠痛" if v >= 0.80 else "")
        return txt, ("bad" if v >= 0.16 else "neutral"), lb
    # 「那件事」：周期那部分不重的时候，小腹说的是亲密轴（发紧发酸 / 收紧 / 余韵酸软）
    if _sh(c) >= 0.50 and _belly_cycle(c) < 0.45:
        if c["ostage"] in _PEAK_STAGES or c["oversens"] >= 1.0:
            return "小腹一阵一阵地收紧、发酸，余波还没退", "bad", ""
        if c["after"] >= 0.45 or c["ostage"] in ("余韵", "回温"):
            return "小腹还有点酸软，余韵没散干净", "bad", ""
        if c.get("fric", 0.0) >= _xp("fric_hi", 0.68):
            return "小腹深处又酸又胀，磨得火辣辣的，动一下都牵得难受", "bad", ""
        return "小腹一阵阵发紧、发酸，一股热往下沉", "bad", ""
    if ph == "ovulation":
        if ten >= 0.45:
            return "小腹有点发紧，像悬着", "bad", ""
        if v >= 0.20:
            return "小腹一边偶尔轻轻抽一下，像被什么点了一下", "neutral", ""
        return "小腹没什么感觉", "neutral", ""
    if ph in ("luteal", "premenstrual"):
        txt = _pick(v, [(0.60, "小腹又胀又坠，裤腰勒着不舒服，按下去还有点硬"),
                        (0.40, "小腹鼓鼓地胀气，吃完饭更明显，裤腰紧了一格"),
                        (0.20, "小腹有点发胀，像胀了气"),
                        (0.12, "小腹有点沉")]) or "小腹平平的，没什么感觉"
        lb = "小腹坠胀" if v >= 0.58 else ""
        tone = "bad" if v >= 0.20 else ("good" if ph == "luteal" and v < 0.12 else "neutral")
        return txt, tone, lb
    if ten >= 0.45:
        return "小腹有点发紧，像悬着", "bad", ""
    return "小腹平平的，没什么感觉", "good", ""


# ── 4. 腰（后腰 / 骶部）─────────────────────────────────────────────
# 经期：子宫收缩牵连后腰 → 坠着酸；黄体：盆腔充血 + 韧带松弛 → 发沉发酸；
# 经前最明显；疲劳/欠觉会放大"酸"。
def _v_back(c):
    ph = c["ph"]
    if ph == "menstrual":
        v = 0.10 + 0.62 * c["cramp"] + 0.10 * c["flow"]
    elif ph == "follicular":
        v = 0.05
    elif ph == "ovulation":
        v = 0.08
    elif ph in ("luteal", "premenstrual"):
        v = 0.08 + 0.42 * _ramp(c["lut"], 0.18, 0.95) + 0.18 * _ramp(c["pre"], 0.30, 0.85)
    else:
        v = 0.05
    v += 0.16 * c["fat"]
    v += 0.55 * _pe(c, c["psore"])    # 走多了 / 久坐那种腰酸（疼痛分类账的"酸"）
    v += 0.10 * c["chills"]           # 冷得腰背发紧
    v += 0.18 * _ramp(_sh(c), 0.40, 0.95) + 0.08 * c["after"]   # 「那件事」：后腰绷紧 / 余韵酸软
    return _clamp(v)


def _say_back(c, v):
    txt = _pick(v, [(0.75, "腰酸得快直不起来，只想躺下把腰垫住"),
                    (0.58, "后腰坠着酸，站久了更明显，想用手撑着"),
                    (0.40, "腰酸酸的，坐久了想捶两下"),
                    (0.22, "腰有点发沉、发酸"),
                    (0.12, "腰隐隐有点沉")]) or "腰不酸不沉"
    tone = "bad" if v >= 0.12 else "good"
    lb = "腰酸" if v >= 0.55 else ""
    return txt, tone, lb


# ── 5. 皮肤（脸）────────────────────────────────────────────────────
# 卵泡期 / 排卵期雌激素高 → 皮肤细、透亮、出油少（好状态）；
# 黄体期孕酮 + 雄激素相对占优 → 皮脂分泌多、T 区油、下巴/下颌线冒痘，经前最重；
# 经期：暗沉、发干、容易敏感。
# 其他生理状态：出汗 / 潮热（发烧、被暖到、撩动）→ 黏汗、脸热盖过出油；
# 缺水 / 发烧 → 皮肤发干；欠觉 → 气色差一点。
def _v_skin(c):
    ph = c["ph"]
    if ph == "follicular":
        v = 0.30 if c["d"] >= 9 else 0.22
    elif ph == "ovulation":
        v = 0.32
    elif ph == "menstrual":
        v = 0.26 if c["d"] <= 3 else 0.16
    elif ph in ("luteal", "premenstrual"):
        v = 0.12 + 0.50 * _ramp(c["lut"], 0.10, 0.95) + 0.16 * _ramp(c["pre"], 0.30, 0.85)
    else:
        v = 0.10
    v += 0.10 * c["fat"] + 0.12 * _ramp(c["thirst"], 0.55, 0.95) + 0.08 * _ramp(c["fev"], 0.20, 0.60)
    v += 0.12 * _ramp(_sh(c), 0.45, 0.95)              # 「那件事」：潮红、皮肤发烫
    if c["sweat"] >= 0.42:
        v = max(v, 0.45 + 0.25 * _ramp(c["sweat"], 0.42, 0.80))
    if c["flush"] >= 0.68 or _sh(c) >= 0.62:
        v = max(v, 0.40 + 0.25 * _ramp(max(c["flush"], _sh(c) * 0.80), 0.60, 0.95))
    return _clamp(v)


def _say_skin(c, v):
    ph = c["ph"]
    # 出汗 / 潮热 / 情动潮红优先于油痘：那会儿脸上身上最明显的是黏和烫
    if c["sweat"] >= 0.42:
        return "额头和后背黏着一层汗，衣服贴在身上不太舒服", "bad", ""
    if c["flush"] >= 0.68 or _sh(c) >= 0.62:
        if _sh(c) >= 0.62 and c["flush"] < 0.75:
            return "脸上、耳根到脖子都泛着红，皮肤摸上去热热的", "bad", ""
        return "脸上、耳根发烫，身上燥得慌", "bad", ""
    if ph in ("follicular", "ovulation"):
        if ph == "ovulation" or c["d"] >= 9:
            return "皮肤摸起来滑滑的、气色透亮，出油也少", "good", ""
        return "皮肤松快了些，摸上去比经期滑", "good", ""
    if ph == "menstrual":
        if v >= 0.20:
            return "皮肤有点暗沉发干，气色没平时亮，也容易敏感", "bad", ""
        return "皮肤还带着点经期的暗沉，不算差", "neutral", ""
    if v >= 0.66:
        return "脸上冒了好几颗痘，红红的按着疼，T 区油光也重", "bad", "冒痘"
    if v >= 0.48:
        return "脸上出油比平时多，下巴和下颌线冒了小痘，摸上去糙糙的", "bad", "脸出油"
    if v >= 0.30:
        return "T 区开始出油，额头鼻子亮亮的，偶尔冒一两颗小闭口", "bad", ""
    if v >= 0.16:
        return "皮肤好像比前两天油了一点", "neutral", ""
    return "皮肤还算稳定", "good", ""


# ── 6. 头发 / 头皮 ─────────────────────────────────────────────────
# 雌激素高时头发清爽蓬松；黄体后期皮脂多 → 油得快、刘海贴额头；经期易塌。
def _v_scalp(c):
    ph = c["ph"]
    if ph == "follicular":
        v = 0.24
    elif ph == "ovulation":
        v = 0.28
    elif ph == "menstrual":
        v = 0.20
    elif ph in ("luteal", "premenstrual"):
        v = 0.10 + 0.45 * _ramp(c["lut"], 0.10, 0.95) + 0.10 * _ramp(c["pre"], 0.30, 0.85)
    else:
        v = 0.10
    v += 0.10 * c["fat"] + 0.06 * _ramp(c["sweat"], 0.45, 0.85)   # 熬夜 / 出汗：头发更塌更油
    return _clamp(v)


def _say_scalp(c, v):
    ph = c["ph"]
    if ph in ("follicular", "ovulation"):
        return "头发清爽蓬松，不容易贴头皮", "good", ""
    if ph == "menstrual":
        return "头发有点塌，贴着头皮不太蓬", "bad", ""
    txt = _pick(v, [(0.55, "头发油得快，早上洗的下午刘海就成缕了"),
                    (0.35, "头皮开始容易出油，刘海没半天就贴额头"),
                    (0.18, "头发比平时油得快一点")]) or "头发还算清爽"
    return txt, ("bad" if v >= 0.30 else "neutral"), ""


# ── 7. 肠胃 ─────────────────────────────────────────────────────────
# 经期头两天前列腺素让肠子也跟着动 → 咕噜、跑厕所、大便偏稀；
# 黄体期孕酮让肠道蠕动变慢 → 胀气、排便不顺、便秘（经前最重）；卵泡期最顺。
# 其他生理状态：咖啡因 → 肠蠕动加快、咕噜；紧张/皮质醇 → 肚子发紧；受凉 → 咕噜坠胀。
def _v_gut(c):
    ph = c["ph"]
    if ph == "menstrual":
        v = _clamp(0.48 + 0.15 * c["flow"]) if c["d"] <= 2 else 0.24
    elif ph in ("follicular", "ovulation"):
        # 平时最顺：只有咖啡因 / 紧张 / 受凉才让它"有动静"（0.05 → 最多约 0.55）
        v = 0.05 + 0.75 * (0.22 * _ramp(c["cort"], 0.30, 0.70)
                           + 0.25 * _ramp(c["caff"], 0.45, 0.90)
                           + 0.18 * _ramp(c["chills"], 0.35, 0.80))
    elif ph in ("luteal", "premenstrual"):
        v = 0.12 + 0.55 * _ramp(c["lut"], 0.12, 0.95) + 0.16 * _ramp(c["pre"], 0.30, 0.85)
    else:
        v = 0.05
    return _clamp(v)


def _say_gut(c, v):
    ph = c["ph"]
    if ph == "menstrual" and c["d"] <= 2:
        return "来月经头两天肠子也跟着动：容易咕噜响、跑厕所，大便偏稀", "bad", ""
    if ph == "menstrual":
        return "肚子里还有点坠胀，偶尔咕噜两声", "neutral", ""
    if ph in ("follicular", "ovulation"):
        if v >= 0.13:
            if c["caff"] >= 0.50:
                return "咖啡因顶着，肠子动得快了些，肚子有点咕噜、想去厕所", "bad", ""
            if _tension(c) >= 0.45:
                return "心里一紧，肚子也跟着发紧、有点绞", "bad", ""
            if c["chills"] >= 0.40:
                return "肚子受了点凉，咕噜响，隐隐坠着", "bad", ""
            return "肠胃有点不消停，偶尔咕噜响", "neutral", ""
        return "肠胃挺顺的，不胀不堵", "good", ""
    if v >= 0.62:
        return "便秘好几天了，肚子胀鼓鼓的，蹲厕所费劲", "bad", "便秘"
    if v >= 0.45:
        return "肠子像慢下来了：有点胀气、不太顺畅，一两天才一次", "bad", "便秘"
    if v >= 0.28:
        return "肚子里有点胀气，排气比平时多", "bad", ""
    if v >= 0.15:
        return "消化好像慢了一点，饭后有点胀", "neutral", ""
    return "肠胃挺顺的，不胀不堵", "good", ""


# ── 8. 胃口 ─────────────────────────────────────────────────────────
# 黄体期基础代谢略升 + 孕酮 → 容易饿、馋碳水甜食，经前最强；经期头两天常没胃口；
# 卵泡期胃口平稳。其他生理状态：真饿（胃饥饿素）/ 低血糖 / 馋甜 / 馋咸 都会把它抬起来。
def _v_appetite(c):
    ph = c["ph"]
    if ph == "menstrual":
        v = 0.22 if c["d"] <= 2 else 0.12
    elif ph == "follicular":
        v = 0.10
    elif ph == "ovulation":
        v = 0.14
    elif ph in ("luteal", "premenstrual"):
        v = 0.18 + 0.50 * _ramp(c["lut"], 0.12, 0.95) + 0.20 * _ramp(c["pre"], 0.30, 0.85)
    else:
        v = 0.10
    v += (0.30 * _ramp(c["hunger"], 0.45, 0.90)
          + 0.22 * _ramp(c["sweet"], 0.25, 0.80)
          + 0.12 * _ramp(c["salt"], 0.30, 0.80)
          + 0.12 * _ramp(0.58 - c["glu"], 0.0, 0.12))
    return _clamp(v)


def _say_appetite(c, v):
    ph = c["ph"]
    if ph == "menstrual":
        if c["d"] <= 2 and v < 0.45:
            return "胃口一般，不太想吃油的，倒想喝点热汤", "neutral", ""
        if c["d"] > 2 and v < 0.34:
            return "胃口慢慢回来了，吃清淡的就好", "good", ""
    elif ph in ("follicular", "ovulation"):
        if v < 0.30:
            return "胃口正常，吃什么都香，不太馋零嘴", "good", ""
    if v >= 0.72:
        return "胃口大得离谱，总想吃甜的、炸的，吃完又有点罪恶感", "bad", "嘴馋"
    if v >= 0.52:
        return "特别馋碳水甜食，看到奶茶、蛋糕就走不动道", "bad", "馋甜的"
    if v >= 0.34:
        return "比平时容易饿，饭后没多久又想找东西吃", "bad", ""
    if v >= 0.18:
        return "胃口还不错，有点想吃东西", "neutral", ""
    return "胃口正常", "good", ""


# ── 9. 手脚（温度）───────────────────────────────────────────────────
# 经期 / 经前外周血管收缩 → 手脚凉（经期头两天最明显）；黄体期基础体温高 → 手脚暖；
# 卵泡期回暖；被撩到、累/虚的时候也受一点影响。
def _v_hands_feet(c):
    ph, d = c["ph"], c["d"]
    if ph == "menstrual":
        v = 0.52 if d <= 2 else 0.34
    elif ph == "follicular":
        v = 0.04
    elif ph == "ovulation":
        v = 0.04
    elif ph == "luteal":
        v = 0.05
    elif ph == "premenstrual":
        v = 0.36
    else:
        v = 0.10
    v -= 0.10 * c["ar"]
    v += 0.25 * max(0.0, 0.42 - c["en"]) / 0.42
    v += 0.40 * _ramp(c["chills"], 0.25, 0.80)          # 发冷 → 手脚先凉
    v += 0.30 * _ramp(0.80 - c["bv"], 0.0, 0.20)       # 血容量低（缺水 / 失血）末梢凉
    v += 0.28 * _ramp(c["fear"], 0.30, 0.80)            # 吓到：手心潮、指尖凉
    v += 0.14 * _ramp(_sh(c), 0.50, 0.95) + 0.10 * _ramp(c["after"], 0.45, 0.90)  # 情动：手心潮热发软
    cold = _clamp(v)
    # 暖（好状态）给一个"轻微存在"的显著度，让面板也画得出来；凉/冷直接用冷度
    return 0.22 if cold <= 0.20 else max(0.24, cold)


def _say_hands_feet(c, v):
    if c["fear"] >= 0.55:
        return "手心潮潮的，指尖发凉", "bad", ""
    if _sh(c) >= 0.55 or c["after"] >= 0.45:
        return "手心潮热，指尖有点发麻发软", "bad", ""
    if v <= 0.23:
        return "手脚是暖的，指尖不冰", "good", ""
    if v <= 0.42:
        return "手脚有点凉，想揣进兜里", "bad", ""
    return "手脚凉凉的，捂一会儿才暖，脚尖最明显", "bad", "手脚凉"


# ── 10. 浮肿（水潴留）────────────────────────────────────────────────
# 黄体期醛固酮 + 孕酮让水钠潴留：脸 / 眼皮 / 手指 / 脚踝发紧发胀，经前最重，
# 经期头两天随经血排出慢慢退（这就是 body.py 说的"体重涨的不是肉"）。
def _v_swelling(c):
    ph = c["ph"]
    if ph == "menstrual":
        v = 0.26 if c["d"] <= 2 else 0.12
    elif ph == "follicular":
        v = 0.03
    elif ph == "ovulation":
        v = 0.06
    elif ph in ("luteal", "premenstrual"):
        v = 0.08 + 0.52 * _ramp(c["lut"], 0.15, 0.95) + 0.16 * _ramp(c["pre"], 0.30, 0.85)
    else:
        v = 0.05
    v += 0.08 * c["fat"]
    return _clamp(v)


def _say_swelling(c, v):
    if v >= 0.72:
        return "浮肿得明显：眼皮肿、手指发胀、鞋都紧了，体重涨的那点大多是水", "bad", "有点浮肿"
    if v >= 0.52:
        return "身上肿肿的，早上眼皮和脸更明显，握拳觉得手指发紧", "bad", "有点浮肿"
    if v >= 0.32:
        return "下午脚踝有点发紧，袜口勒出印子", "bad", ""
    if v >= 0.16:
        return "身上有点发沉发胀，像存了点水", "neutral", ""
    return "身上利落，不肿", "good", ""


# ── 11. 下身（分泌物 / 湿润感）──────────────────────────────────────
# 卵泡早期干爽 → 排卵期雌激素高峰：清亮、滑、能拉丝（蛋清样）→ 黄体期孕酮让分泌物
# 变稠、乳白、黏 → 经前偏多偏闷 → 经期是经血。被撩到也会多一层湿意。
def _v_pelvis(c):
    ph, d = c["ph"], c["d"]
    if ph == "menstrual":
        v = 0.45 + 0.45 * c["flow"]
    elif ph == "follicular":
        v = 0.18 if d <= 9 else 0.42
    elif ph == "ovulation":
        v = 0.72
    elif ph == "luteal":
        v = 0.34 + 0.22 * _ramp(c["lut"], 0.10, 0.95)
    elif ph == "premenstrual":
        v = 0.52 + 0.12 * _ramp(c["pre"], 0.30, 0.85)
    else:
        v = 0.20
    v += 0.30 * _sh(c) + 0.08 * c["after"] + 0.06 * c["sat"]
    # 床事进程（2026-12-22）：湿润 / 内射残留 / 发涩磨疼都落在下身这一条
    v += 0.22 * _ramp(c.get("lube", 0.0), 0.35, 0.85) + 0.10 * c.get("cum", 0.0) \
        + 0.15 * c.get("fric", 0.0)
    return _clamp(v)


def _say_pelvis(c, v):
    ph, d = c["ph"], c["d"]
    if ph == "menstrual":
        if v >= 0.72:
            return "下面湿热热的，时不时一阵涌出来，能感觉到经血在往外走", "neutral", ""
        return "下面湿着，垫着卫生巾，不太清爽", "neutral", ""
    # ── 「那件事」·床事进程（2026-12-22）：内射残留 / 发涩磨疼排在最前 ──
    if c.get("cum", 0) >= 1.0:
        return "里面还热着，有东西慢慢往外渗、黏腻腻的，不太自在，老想夹一下或赶紧去擦掉", "bad", ""
    if c.get("fric", 0.0) >= _xp("fric_hi", 0.68):
        return "里面又干又涩，磨得火辣辣地发疼，碰一下都想缩", "bad", ""
    if c.get("fric", 0.0) >= _xp("fric_lo", 0.25):
        return "不太滑了，蹭着有点发涩、发烫", "bad", ""
    # ── 「那件事」：冲顶/回落/缓神 → 过敏感 → 不应/饱足 → 余韵 → 平台/悬顶/撩动 ──
    if c["oversens"] >= 1.0 or c["ostage"] in _PEAK_STAGES:
        return "下面一阵阵收紧、发酸，还湿着，余波没退", "neutral", ""
    if c["refr"] >= 0.35 or c["ostage"] == "不应":
        return "下面还带着点钝钝的饱胀，碰一下会敏感得想缩", "bad", ""
    if c["sat"] >= 0.45 and _sh(c) < 0.50:
        return "下面还留着点酸胀的饱足感，不太想再被碰", "neutral", ""
    if c["after"] >= 0.45 and c["ostage"] in ("余韵", "回温", ""):
        return "下面还湿着、有点发酸，余韵没散干净", "neutral", ""
    # 在事中（床事进程）：湿滑 / 还没润开，两句取代原来那句"内裤洇了一小片"
    if c.get("sphase") in ("事中", "急风骤雨", "慢慢磨", "他快到了", "他刚射", "一起到"):
        if c.get("lube", 0.0) >= _xp("lube_ok", 0.65):
            return "里面湿得一片滑腻，热得发胀，动一下都带出水声", "neutral", ""
        if c.get("lube", 0.0) < _xp("lube_need", 0.42):
            return "里面还没怎么润开，发干、发紧，进去会涩得慌", "bad", ""
    if c["plea"] >= 0.50 or c["ostage"] in ("悬顶", "临界", "平台"):
        return "下面湿得厉害，又胀又热，内裤都洇了一小片", "bad", ""
    if c["ar"] >= 0.55:
        return "下面有点湿意，内裤贴着微微发潮", "neutral", ""
    if ph == "follicular":
        if d <= 9:
            return "下面干干爽爽的，内裤上几乎没什么", "good", ""
        return "下面开始有点湿润，内裤上有一点清亮的印子", "good", ""
    if ph == "ovulation":
        return "下面滑滑的、湿湿的，分泌物变多了，清亮得能拉出细丝", "neutral", ""
    if ph == "luteal":
        if v >= 0.56:
            return "白带偏多、稠稠黏黏的，下面有点闷", "bad", ""
        return "分泌物变稠了，乳白、有点黏，内裤上不太清爽", "neutral", ""
    if ph == "premenstrual":
        return "白带偏多、稠稠黏黏的，下面有点闷", "bad", ""
    return "没什么特别的感觉", "neutral", ""


# ── 12. 头 ──────────────────────────────────────────────────────────
# 经期头两天雌激素骤降 → 脑袋发沉、太阳穴胀跳（经期偏头痛的底子）；
# 经前也容易头胀、注意力散；黄体期轻度发沉。
def _v_head(c):
    ph = c["ph"]
    if ph == "menstrual":
        v = 0.42 if c["d"] <= 2 else 0.22
    elif ph == "follicular":
        v = 0.04
    elif ph == "ovulation":
        v = 0.14
    elif ph in ("luteal", "premenstrual"):
        v = 0.08 + 0.24 * _ramp(c["lut"], 0.25, 0.95) + 0.26 * _ramp(c["pre"], 0.30, 0.85)
    else:
        v = 0.05
    v += 0.18 * c["fat"] + 0.12 * _ramp(c["thirst"], 0.60, 0.95) + 0.10 * _ramp(c["hunger"], 0.75, 0.95)
    v += 0.10 * _ramp(c["cort"], 0.30, 0.70) + 0.30 * _ramp(c["anger"], 0.40, 0.90)  # 紧张 / 生气：脑袋发胀
    v += 0.30 * _ramp(c["diz"], 0.45, 0.85)          # 起身发晕、缺水低血糖：头也发晕
    v += 0.22 * _ramp(_sh(c), 0.55, 0.95) + 0.20 * c["after"]   # 「那件事」：冲顶发空 / 余韵发懒
    v = max(v, 0.95 * _pe(c, c["phead"]))            # 头疼那一路（按止痛药效打折）
    return _clamp(v)


def _say_head(c, v):
    if c["ostage"] in ("冲顶", "回落"):
        return "脑袋里嗡嗡的、一片空白，还没回过神", "bad", ""
    if c["after"] >= 0.45 or c["ostage"] in ("缓神", "余韵"):
        return "脑子懒懒的、有点发空，注意力收不回来", "bad", ""
    if c["diz"] >= 0.55:
        return "脑袋晕乎乎的、有点发沉，得缓一下", "bad", ""
    txt = _pick(v, [(0.66, "头一跳一跳地疼、太阳穴突突跳，怕吵，只想躲安静"),
                    (0.48, "头胀胀的，太阳穴发紧，注意力散"),
                    (0.30, "脑袋有点发沉、发胀，不太清爽"),
                    (0.16, "头隐约有点沉")]) or "脑子清清爽爽的"
    tone = "bad" if v >= 0.16 else "good"
    lb = "头胀" if v >= 0.62 else ""
    if _pe(c, c["phead"]) >= 0.35:
        lb = "头疼"
    return txt, tone, lb


# ── 13. 关节 / 腿 ───────────────────────────────────────────────────
# 排卵期雌激素高峰让韧带略松（膝盖、脚踝发松）；黄体期 + 经前更明显，走多了腿酸；
# 经期腿发软发酸；疲劳/欠觉放大。
def _v_joints(c):
    ph = c["ph"]
    if ph == "menstrual":
        v = 0.39 if c["d"] <= 2 else 0.24
    elif ph == "follicular":
        v = 0.05
    elif ph == "ovulation":
        v = 0.28
    elif ph in ("luteal", "premenstrual"):
        v = 0.10 + 0.36 * _ramp(c["lut"], 0.20, 0.95) + 0.12 * _ramp(c["pre"], 0.30, 0.85)
    else:
        v = 0.05
    v += 0.25 * c["fat"] + 0.10 * c["ar"]
    v += 0.45 * _pe(c, c["psore"])                    # 走多了 / 久站的腿酸（疼痛分类账）
    v += 0.10 * _ramp(c["chills"], 0.35, 0.80)        # 受凉：关节发僵
    return _clamp(v)


def _say_joints(c, v):
    txt = _pick(v, [(0.55, "腰膝酸软，腿像灌了铅，不太想走"),
                    (0.38, "膝盖、脚踝有点发松发酸，下楼梯会不自觉扶着"),
                    (0.22, "关节有点发松，腿比平时容易酸"),
                    (0.12, "腿脚有点发沉")]) or "腿脚轻快，关节不响"
    tone = "bad" if v >= 0.12 else "good"
    lb = "腿酸软" if v >= 0.50 else ""
    return txt, tone, lb


# ══════════════════════════════════════════════════════════════════
#  周期层扩展（2026-12-22 用户："身上的各部位感觉可以扩充细化身体部位"）
#    再补 10 个部位：后背 / 耳朵 / 手指 / 大腿 / 膝盖 / 臀 / 手臂 / 牙 / 脚底 / 肋侧。
#    跟前面 13 个周期部位同一口径：只读 `_ctx` 里既有量、不新增驱动量；
#    周期（相位/经前/激素）+ 疲劳/压力/发冷/发烧/咳嗽/亲密轴/摩擦/疼痛账本叠加。
#    ⛔ 都在周期层（没有周期数据时不算 —— 当下状态层仍是原来那 7 个，state_lines 不变）。
# ══════════════════════════════════════════════════════════════════

# ── 21. 后背（肩胛之间 / 上背）────────────────────────────────────────
# 黄体/经前韧带松弛 + 水肿 → 后背发沉发酸；压力/端着劲 → 肩胛缝发紧；
# 欠觉/久坐 → 上背酸僵；发冷 → 背先绷；亲密事后 → 腰背留酸。
def _v_upper_back(c):
    ph = c["ph"]
    if ph == "menstrual":
        v = 0.30 if c["d"] <= 2 else 0.18
    elif ph == "follicular":
        v = 0.04
    elif ph == "ovulation":
        v = 0.08
    elif ph in ("luteal", "premenstrual"):
        v = 0.08 + 0.38 * _ramp(c["lut"], 0.22, 0.95) + 0.24 * _ramp(c["pre"], 0.30, 0.85)
    else:
        v = 0.06
    v += 0.26 * c["fat"] + 0.18 * _ramp(c["debt"], 0.35, 0.85)
    v += 0.30 * _ramp(c["cort"], 0.32, 0.85) + 0.14 * _ramp(c["fear"], 0.40, 0.85)
    v += 0.16 * _ramp(c["chills"], 0.30, 0.80)
    v += 0.12 * _ramp(c["ar"], 0.45, 0.88) + 0.16 * _ramp(_sh(c), 0.50, 0.95)
    v += 0.14 * _ramp(c["after"], 0.45, 0.90)
    v += 0.26 * _pe(c, c["psore"])
    return _clamp(v)


def _say_upper_back(c, v):
    if c["cort"] >= 0.55 and c["fat"] < 0.45 and v >= 0.28:
        return "肩胛骨中间绷得发紧，像一直端着劲，越想放松越酸", "bad", "后背发紧"
    if _sh(c) >= 0.55 or c["after"] >= 0.45:
        return "后背还留着刚才绷紧的酸，肩胛到腰这一段发软", "bad", ""
    txt = _pick(v, [(0.72, "后背酸得发僵，坐着想往后靠一靠，肩胛骨缝里最沉"),
                    (0.52, "后背发沉发酸，坐久了得挺一挺才缓得过来"),
                    (0.34, "后背有点发酸，像坐太久了"),
                    (0.20, "后背有点发沉"),
                    (0.12, "后背有点发紧")]) or "后背松快，不酸不僵"
    tone = "bad" if v >= 0.12 else "good"
    lb = "后背酸" if v >= 0.50 else ""
    return txt, tone, lb


# ── 22. 耳朵：耳根发烫 / 耳闷 ─────────────────────────────────────────
# 被撩/害羞/紧张/生气 → 耳根到耳廓充血发烫；黄体/经前 → 耳内发闷发胀；
# 发烧 → 耳朵里闷闷的像隔了一层水；睡着不算（面板上睡着了不该"耳朵发烫"）。
def _v_ears(c):
    if c["asleep"]:
        return 0.0
    v = 0.0
    v += 0.34 * _ramp(c["ar"], 0.35, 0.85) + 0.42 * _ramp(_sh(c), 0.45, 0.95)
    v += 0.12 * _ramp(c["after"], 0.45, 0.90)
    v += 0.24 * _ramp(c["fear"], 0.35, 0.80) + 0.20 * _ramp(c["cort"], 0.35, 0.85)
    v += 0.16 * _ramp(c["anger"], 0.40, 0.85)
    v += 0.34 * _ramp(c["fev"], 0.15, 0.55)
    v += 0.22 * _ramp(c["lut"], 0.30, 0.95) + 0.18 * _ramp(c["pre"], 0.35, 0.85)
    return _clamp(v)


def _say_ears(c, v):
    if _sh(c) >= 0.55 or c["ar"] >= 0.60:
        return "耳根烫得厉害，耳廓都发红，连脖子侧边都跟着热", "bad", "耳朵发烫"
    if c["fear"] >= 0.55 or (c["cort"] >= 0.60 and v >= 0.35):
        return "耳朵发烫，耳内隐隐发闷，像被人盯着后背", "bad", ""
    if c["fev"] >= 0.35:
        return "耳朵里闷闷的、有一点胀，听声音像隔了一层水", "bad", ""
    if c["anger"] >= 0.55:
        return "耳根一阵阵发热，气得耳朵都烫了", "bad", ""
    txt = _pick(v, [(0.50, "耳根热热的、有点发胀"),
                    (0.30, "耳根有点发烫"),
                    (0.18, "耳朵有点发热")]) or "耳朵清爽，不闷不烫"
    tone = "bad" if v >= 0.18 else ("good" if v < 0.08 else "neutral")
    return txt, tone, ("耳朵发烫" if v >= 0.48 else "")


# ── 23. 手指：指尖凉 / 发麻发软 / 抖 / 僵 ─────────────────────────────
# 害怕/低血容量/发冷 → 指尖发凉发僵；咖啡因或紧张 → 手指发颤；
# 被撩/情动 → 指尖又麻又软、手心潮；欠觉/经前水肿 → 指节发胀发僵。
def _v_fingers(c):
    if c["asleep"]:
        return 0.0
    v = 0.06
    v += 0.22 * _ramp(c["fat"], 0.35, 0.85)
    v += 0.20 * _ramp(c["caff"], 0.45, 0.90)
    v += 0.28 * _ramp(c["fear"], 0.30, 0.80)
    v += 0.20 * _ramp(c["chills"], 0.25, 0.80)
    v += 0.22 * _ramp(0.80 - c["bv"], 0.0, 0.20)
    v += 0.30 * _ramp(c["ar"], 0.40, 0.85) + 0.28 * _ramp(_sh(c), 0.45, 0.95)
    v += 0.12 * _ramp(c["after"], 0.45, 0.90)
    v += 0.14 * _ramp(c["pre"], 0.30, 0.85) + 0.16 * _ramp(c["lut"], 0.40, 0.95)
    return _clamp(v)


def _say_fingers(c, v):
    if c["fear"] >= 0.50 or (c["caff"] >= 0.50 and v >= 0.18):
        return "指尖发凉、微微发抖，手指有点不听使唤", "bad", "指尖发凉"
    if _sh(c) >= 0.55 or c["ar"] >= 0.60:
        return "指尖又麻又软，抓东西都没什么力气，手心潮潮的", "bad", "指尖发麻"
    if c["chills"] >= 0.50:
        return "手指冻得发僵，指尖凉得不像自己的", "bad", "手指发凉"
    if c["caff"] >= 0.50 and v >= 0.30:
        return "手指有点发颤，敲屏幕都不太稳", "bad", ""
    txt = _pick(v, [(0.52, "手指有点发僵发麻，握手机握得发酸"),
                    (0.32, "手指有点发凉发僵"),
                    (0.20, "指节有点发胀"),
                    (0.12, "手指有点发紧发僵")]) or "手指灵活，不凉不麻"
    tone = "bad" if v >= 0.12 else "good"
    return txt, tone, ("手指发凉" if v >= 0.45 else "")


# ── 24. 大腿：经期发软 / 经前酸沉 / 事后腿根酸 ───────────────────────
def _v_thighs(c):
    ph = c["ph"]
    if ph == "menstrual":
        v = 0.34 if c["d"] <= 2 else 0.20
    elif ph == "follicular":
        v = 0.05
    elif ph == "ovulation":
        v = 0.10
    elif ph in ("luteal", "premenstrual"):
        v = 0.08 + 0.28 * _ramp(c["lut"], 0.25, 0.95) + 0.16 * _ramp(c["pre"], 0.30, 0.85)
    else:
        v = 0.05
    v += 0.22 * c["fat"] + 0.30 * _pe(c, c["psore"])
    v += 0.14 * _ramp(c["chills"], 0.30, 0.85)
    v += 0.20 * _ramp(c["ar"], 0.45, 0.90) + 0.24 * _ramp(_sh(c), 0.45, 0.95)
    v += 0.16 * _ramp(c["after"], 0.40, 0.90)
    v += 0.22 * _ramp(c["fric"], 0.35, 0.80)          # 事中磨/事后腿根发酸
    return _clamp(v)


def _say_thighs(c, v):
    if _sh(c) >= 0.55 or c["after"] >= 0.45:
        return "大腿根又酸又软，内侧像绷过劲，并拢都费劲", "bad", "腿根酸软"
    if _pe(c, c["psore"]) >= 0.45 or c["cramp"] >= 0.45:
        return "大腿酸沉，像灌了铅，抬腿都发懒", "bad", "大腿酸软"
    txt = _pick(v, [(0.58, "大腿沉得发酸，走两步就发软"),
                    (0.38, "大腿有点酸胀发沉"),
                    (0.22, "大腿根有点发酸"),
                    (0.12, "大腿有点发沉")]) or "腿上是松快的"
    tone = "bad" if v >= 0.12 else "good"
    return txt, tone, ("大腿酸软" if v >= 0.50 else "")


# ── 25. 膝盖：发软 / 发酸 / 打晃 ──────────────────────────────────────
# 周期激素让韧带略松（排卵/黄体/经前/经期更明显）；疲劳、发冷、被吓/情动 → 发软。
def _v_knees(c):
    ph = c["ph"]
    if ph == "menstrual":
        v = 0.35 if c["d"] <= 2 else 0.22
    elif ph == "follicular":
        v = 0.04
    elif ph == "ovulation":
        v = 0.16
    elif ph in ("luteal", "premenstrual"):
        v = 0.08 + 0.26 * _ramp(c["lut"], 0.25, 0.95) + 0.18 * _ramp(c["pre"], 0.30, 0.85)
    else:
        v = 0.05
    v += 0.24 * c["fat"] + 0.28 * _pe(c, c["psore"])
    v += 0.18 * _ramp(c["chills"], 0.30, 0.85) + 0.16 * _ramp(c["fear"], 0.45, 0.85)
    v += 0.12 * _ramp(c["ar"], 0.42, 0.85) + 0.18 * _ramp(_sh(c), 0.50, 0.95)
    v += 0.12 * _ramp(c["after"], 0.45, 0.90)
    return _clamp(v)


def _say_knees(c, v):
    if c["fear"] >= 0.55 or _sh(c) >= 0.60:
        return "膝盖发软、有点打颤，站不太稳", "bad", "膝盖发软"
    txt = _pick(v, [(0.65, "膝盖酸得发软，蹲下去起身都得撑着"),
                    (0.45, "膝盖发酸发软，上下楼有点打晃"),
                    (0.28, "膝盖有点发酸发松"),
                    (0.14, "膝盖有点发沉"),
                    (0.12, "膝盖有点发酸")]) or "膝盖挺稳，不发软"
    tone = "bad" if v >= 0.12 else "good"
    return txt, tone, ("膝盖酸软" if v >= 0.45 else "")


# ── 26. 臀：久坐发麻 / 经期坠胀 / 事后酸 ─────────────────────────────
def _v_hips(c):
    if c["asleep"]:
        return 0.0
    ph = c["ph"]
    v = 0.04
    v += 0.26 * c["fat"]
    if ph == "menstrual":
        v += 0.24 if c["d"] <= 2 else 0.14
    elif ph in ("luteal", "premenstrual"):
        v += 0.14 * _ramp(c["lut"], 0.30, 0.95) + 0.18 * _ramp(c["pre"], 0.30, 0.85)
    v += 0.22 * _ramp(c["cramp"], 0.40, 0.85)
    v += 0.14 * _ramp(c["cort"], 0.40, 0.85) + 0.16 * _ramp(c["chills"], 0.30, 0.85)
    v += 0.28 * _ramp(_sh(c), 0.45, 0.95) + 0.26 * _ramp(c["after"], 0.40, 0.90)
    v += 0.18 * _ramp(c["fric"], 0.35, 0.85)
    return _clamp(v)


def _say_hips(c, v):
    if _sh(c) >= 0.55 or c["after"] >= 0.45:
        return "臀肉还酸着，一坐就发疼，尾椎附近发麻", "bad", "臀部酸疼"
    txt = _pick(v, [(0.58, "屁股坐得发麻发酸，尾椎那儿又沉又胀"),
                    (0.36, "臀侧有点发酸，坐久了想换个姿势"),
                    (0.20, "屁股有点坐麻了"),
                    (0.12, "臀部有点发沉发麻")]) or "臀背松快，坐着不硌"
    tone = "bad" if v >= 0.12 else "good"
    return txt, tone, ("臀部酸胀" if v >= 0.50 else "")


# ── 27. 手臂：发沉 / 发软 / 撑得酸 ────────────────────────────────────
def _v_arms(c):
    if c["asleep"]:
        return 0.0
    v = 0.04
    v += 0.26 * c["fat"] + 0.18 * _ramp(c["debt"], 0.35, 0.85)
    v += 0.18 * _ramp(c["cort"], 0.35, 0.85) + 0.20 * _ramp(c["chills"], 0.30, 0.85)
    v += 0.20 * _ramp(c["ar"], 0.45, 0.90) + 0.24 * _ramp(_sh(c), 0.45, 0.95)
    v += 0.16 * _ramp(c["after"], 0.40, 0.90)
    v += 0.24 * _pe(c, c["psore"])
    return _clamp(v)


def _say_arms(c, v):
    if _sh(c) >= 0.55 or c["after"] >= 0.45:
        return "手臂软得抬不起来，刚才撑着床的那股劲还没散", "bad", "手臂发软"
    txt = _pick(v, [(0.60, "胳膊又酸又沉，抬一下都嫌累"),
                    (0.38, "手臂有点发酸发沉"),
                    (0.20, "胳膊有点沉"),
                    (0.12, "胳膊有点发紧")]) or "手臂松快有力"
    tone = "bad" if v >= 0.12 else "good"
    return txt, tone, ("手臂酸沉" if v >= 0.45 else "")


# ── 28. 牙：咬紧 / 牙酸 / 经前牙龈胀 ──────────────────────────────────
# 生气/紧张/忍着疼 → 牙关不自觉咬紧；经前 → 牙龈发胀发酸；咖啡因/酸痛 → 牙齿发软。
def _v_teeth(c):
    if c["asleep"]:
        return 0.0
    v = 0.0
    v += 0.30 * _ramp(c["cort"], 0.38, 0.85) + 0.26 * _ramp(c["anger"], 0.35, 0.85)
    v += 0.22 * _ramp(c["fear"], 0.35, 0.85)
    v += 0.26 * _ramp(c["pre"], 0.30, 0.85) + 0.12 * _ramp(c["lut"], 0.40, 0.95)
    v += 0.18 * _ramp(c["caff"], 0.45, 0.90)
    v += 0.20 * _ramp(c["cramp"], 0.45, 0.85) + 0.18 * _ramp(c["fric"], 0.50, 0.90)
    return _clamp(v)


def _say_teeth(c, v):
    if c["anger"] >= 0.55 or c["fric"] >= 0.75:
        return "牙关咬得发酸，腮帮子绷得紧紧的，后槽牙都咬出印了", "bad", "牙关咬紧"
    if c["fear"] >= 0.55 or c["cort"] >= 0.55:
        return "后槽牙不自觉咬着，咬得牙根发酸", "bad", ""
    txt = _pick(v, [(0.52, "牙龈有点胀，咬东西发酸"),
                    (0.32, "牙齿有点发酸发软"),
                    (0.16, "牙关有点发紧"),
                    (0.12, "牙龈有点发胀")]) or "牙齿没感觉，咬东西有劲"
    tone = "bad" if v >= 0.12 else "good"
    return txt, tone, ("牙龈发胀" if v >= 0.42 else "")


# ── 29. 脚底：凉 / 潮 / 累 / 发胀 ─────────────────────────────────────
def _v_soles(c):
    if c["asleep"]:
        return 0.0
    v = 0.05
    v += 0.22 * max(0.0, 0.42 - c["en"]) / 0.42 + 0.22 * c["fat"]
    v += 0.32 * _ramp(c["chills"], 0.30, 0.85) + 0.26 * _ramp(0.80 - c["bv"], 0.0, 0.20)
    v += 0.24 * _ramp(c["sweat"], 0.35, 0.85) + 0.12 * _ramp(c["fev"], 0.20, 0.60)
    v += 0.20 * _pe(c, c["psore"])
    if c["ph"] in ("luteal", "premenstrual", "menstrual"):
        v += 0.08
    return _clamp(v)


def _say_soles(c, v):
    if c["sweat"] >= 0.50 and v >= 0.18:
        return "脚底黏黏的，袜子里潮乎乎的，走一步蹭一下", "bad", ""
    if c["chills"] >= 0.50 or _ramp(0.80 - c["bv"], 0.0, 0.20) * 0.26 >= 0.16:
        return "脚底冰凉，踩着地砖都嫌冷", "bad", "脚底发凉"
    if c["fev"] >= 0.35 and v >= 0.30:
        return "脚心发烫，被子贴着都嫌热", "bad", ""
    txt = _pick(v, [(0.55, "脚底又酸又胀，脚跟一沾地就发疼"),
                    (0.36, "脚底有点发酸发胀"),
                    (0.20, "脚底有点累"),
                    (0.12, "脚底有点发沉发酸")]) or "脚底干爽不累"
    tone = "bad" if v >= 0.12 else "good"
    return txt, tone, ("脚底酸胀" if v >= 0.50 else "")


# ── 30. 肋侧：咳得扯疼 / 喘得发酸 / 岔气似的 ──────────────────────────
def _v_ribs(c):
    if c["asleep"]:
        return 0.0
    v = 0.02
    v += 0.55 * _ramp(c["cough"], 0.25, 0.85)
    v += 0.22 * _ramp(_sh(c), 0.55, 0.95)
    v += 0.16 * _ramp(c["fear"], 0.45, 0.85) + 0.12 * _ramp(c["cort"], 0.40, 0.85)
    v += 0.14 * _ramp(c["pre"], 0.32, 0.85) + 0.10 * _ramp(c["lut"], 0.40, 0.95)
    return _clamp(v)


def _say_ribs(c, v):
    if c["cough"] >= 0.35:
        return "咳得肋侧一抽一抽地疼，一深吸气就扯着", "bad", "肋侧扯疼"
    if _sh(c) >= 0.60:
        return "喘得太急，肋侧也跟着发酸发紧", "bad", ""
    txt = _pick(v, [(0.42, "肋侧像岔了气似的发酸，深呼吸才舒服点"),
                    (0.26, "肋侧有点发闷发酸"),
                    (0.15, "肋侧有点紧"),
                    (0.12, "肋侧有点发酸")]) or "肋侧松快，呼吸顺畅"
    tone = "bad" if v >= 0.12 else "good"
    return txt, tone, ("肋侧发紧" if v >= 0.42 else "")


# ══════════════════════════════════════════════════════════════════
#  当下状态层（2026-12-21 拓展）：7 个部位，跟月经无关，只看此刻身体在经历什么
#    由睡眠 / 吃喝 / 免疫病程 / 疼痛 / 情绪应激 / 循环 / 亲密等既有量驱动；
#    睡着时不算（面板上睡着了不该还"眼睛干涩/饿得慌"）。
# ══════════════════════════════════════════════════════════════════

# ── 14. 眼睛：熬夜 / 欠觉 / 睡压 / 发烧 / 哭过 ────────────────────────
# 腺苷堆高 + 欠觉 + 睡意 → 眼干、眼皮沉；刚醒迷糊 → 眼皮打架；发烧 → 眼眶发酸发烫；
# 哭过 / 心里堵着又难过 → 眼眶热、肿。
def _v_eyes(c):
    if c["asleep"]:
        return 0.0
    v = (0.55 * _ramp(c["aden"], 0.38, 0.82)
         + 0.42 * c["debt"]
         + 0.32 * _ramp(c["sleepy"], 0.45, 0.85)
         + 0.32 * _ramp(c["grogg"], 0.05, 0.55)
         + 0.28 * _ramp(c["fev"], 0.15, 0.55)
         + 0.18 * _ramp(c["drowsy"], 0.30, 0.75)
         + 0.60 * c["tear"])
    # 「那件事」：冲顶那几段眼前发花、眼神发直；余韵里眼皮发沉、懒懒的
    v += 0.25 * _ramp(_sh(c), 0.60, 0.95) + 0.34 * _ramp(c["after"], 0.40, 0.85)
    return _clamp(v) if v >= 0.12 else 0.0


def _say_eyes(c, v):
    if c["ostage"] in ("冲顶", "回落"):
        return "眼前一阵阵发花，眼神有点发直，焦点聚不回来", "bad", ""
    if c["after"] >= 0.45 or c["ostage"] in ("缓神", "余韵"):
        return "眼神懒懒的，眼皮发沉，看什么都慢半拍", "bad", ""
    if c["tear"] >= 0.45:
        return "眼眶还热着、有点发肿，一眨眼就泛酸", "bad", ""
    if v >= 0.75:
        return "眼皮沉得抬不起来，眼睛又干又涩，眨一下都发酸，只想闭上", "bad", "眼睛干涩"
    if v >= 0.55:
        return "眼睛又干又酸，看东西有点发直，眼皮一阵阵地往下坠", "bad", "眼睛干涩"
    if v >= 0.38:
        return "眼睛干干的、有点发酸，眼皮发沉，想闭上缓一缓", "bad", ""
    if v >= 0.22:
        return "眼睛有点乏，看久了发涩", "bad", ""
    return "眼睛清亮，不干不涩", "good", ""


# ── 15. 鼻子：鼻塞 / 流涕 / 喷嚏 / 哭 / 发烧 ──────────────────────────
def _v_nose(c):
    if c["asleep"]:
        return 0.0
    v = (0.95 * c["cong"] + 0.60 * c["sneeze"] + 0.25 * _ramp(c["cyto"], 0.25, 0.55)
         + 0.20 * _ramp(c["fev"], 0.20, 0.60) + 0.25 * c["tear"])
    return _clamp(v) if v >= 0.12 else 0.0


def _say_nose(c, v):
    if c["tear"] >= 0.45 and v < 0.55:
        return "鼻子发酸发堵，说话带点鼻音", "bad", ""
    if v >= 0.78:
        return "鼻子堵得死死的，只能张着嘴喘气，说话闷闷的", "bad", "鼻子堵"
    if v >= 0.55:
        return "鼻子堵得厉害，呼吸不太顺，得时不时吸一下", "bad", "鼻子堵"
    if v >= 0.32:
        return "鼻子有点堵、发酸，老想打喷嚏或者擦鼻涕", "bad", ""
    if v >= 0.16:
        return "鼻子有点痒，通气不太顺", "bad", ""
    return "鼻子通气，呼吸很顺", "good", ""


# ── 16. 嗓子：咽喉疼 / 咳嗽 / 发烧 / 口渴 / 鼻塞口呼吸 ────────────────
def _v_throat(c):
    if c["asleep"]:
        return 0.0
    pt = _pe(c, c["pthroat"])
    v = (0.95 * pt + 0.45 * c["cough"] + 0.30 * _ramp(c["fev"], 0.12, 0.55)
         + 0.22 * _ramp(c["thirst"], 0.35, 0.80) + 0.22 * c["cong"]
         + 0.25 * _ramp(c["cyto"], 0.25, 0.55))
    # 「那件事」：喘得厉害、气息乱了 → 嗓子发干发哑
    v += 0.22 * _ramp(_sh(c), 0.55, 0.95)
    return _clamp(v) if v >= 0.12 else 0.0


def _say_throat(c, v):
    pt = _pe(c, c["pthroat"])
    # 「那件事」带来的干哑：不是病、不是渴，是刚才喘得太狠
    if pt < 0.25 and c["cough"] < 0.30 and (_sh(c) >= 0.60 or c["after"] >= 0.45):
        return "嗓子有点干哑，气息还乱着，说话发飘", "bad", ""
    if v >= 0.70:
        return "嗓子又干又疼，咽一下口水都刺得慌，说话发哑", "bad", "嗓子疼"
    if v >= 0.48:
        lb = "嗓子疼" if (pt >= 0.25 or c["cough"] >= 0.30) else "嗓子干"
        return "嗓子发紧发疼，或者干痒得老想清嗓子、咳两声", "bad", lb
    if v >= 0.30:
        return "嗓子有点干、有点痒，清一下嗓子才舒服", "bad", "嗓子干"
    if v >= 0.15:
        return "嗓子有点干", "neutral", ""
    return "嗓子润润的，不疼不痒", "good", ""


# ── 17. 嘴（嘴唇 / 口腔）：口渴 / 渗透压 / 咖啡因 / 鼻塞口呼吸 / 发烧 ──
def _v_mouth(c):
    if c["asleep"]:
        return 0.0
    v = (0.60 * _ramp(c["thirst"], 0.25, 0.85) + 0.35 * _ramp(c["osmo"], 0.45, 0.85)
         + 0.35 * _ramp(c["caff"], 0.35, 0.90) + 0.18 * c["cong"]
         + 0.15 * _ramp(c["fev"], 0.15, 0.50))
    # 「那件事」：喘得口干、嘴唇被自己咬过
    v += 0.25 * _ramp(_sh(c), 0.55, 0.95)
    return _clamp(v) if v >= 0.12 else 0.0


def _say_mouth(c, v):
    if _sh(c) >= 0.60 and c["thirst"] < 0.50 and c["caff"] < 0.55:
        return "嘴唇被自己咬得有点发烫，嘴里干干的，喘得停不下来", "bad", ""
    if v >= 0.65:
        return "嘴唇干得发紧、有点起皮，嘴里也发黏发干，一口水都没顾上喝", "bad", "嘴唇干"
    if v >= 0.45:
        return "嘴唇有点干，嘴里发黏，很想去接杯水", "bad", ""
    if v >= 0.22:
        return "嘴巴有点干，抿一下才舒服", "neutral", ""
    return "嘴唇润润的，不干", "good", ""


# ── 18. 胃：饿 / 撑 / 消化 / 胃疼 ────────────────────────────────────
# 饥饿（胃饥饿素）、消化阶段（刚吃完 / 消化中 / 排空 / 空腹 / 饿过头）、饭后困、
# 胃疼分类账（按止痛打折）—— 跟月经无关，每天都在变。
def _v_stomach(c):
    if c["asleep"]:
        return 0.0
    h, st = c["hunger"], c["dstage"]
    p = _pe(c, c["pstomach"])
    if st == "饿过头":
        v = 0.60 + 0.30 * _ramp(h, 0.75, 0.95)
    elif h >= 0.55:
        v = 0.28 + 0.55 * _ramp(h, 0.55, 0.95)
    elif st == "刚吃完":
        v = 0.32 + 0.15 * _ramp(c["pmd"], 0.15, 0.40)
    elif st == "消化中":
        v = 0.24
    elif st == "排空":
        v = 0.30
    elif h >= 0.38:
        v = 0.30 + 0.25 * _ramp(h, 0.38, 0.55)
    else:
        v = 0.20
    v = max(v, 0.95 * p)
    return _clamp(v)


def _say_stomach(c, v):
    h, st = c["hunger"], c["dstage"]
    p = _pe(c, c["pstomach"])
    if p >= 0.30:
        return "胃里一阵阵拧着疼，想蜷起来捂着", "bad", "胃疼"
    if (st == "饿过头" and h >= 0.75) or h >= 0.82:
        return "胃里空得发慌、有点反酸，饿得人发虚", "bad", "饿得慌"
    if h >= 0.55:
        return "胃里空空的，有点饿，偶尔咕噜响", "bad", ("饿得慌" if h >= 0.75 else "")
    if st == "刚吃完":
        return "胃里撑得满满的、暖烘烘的，人有点犯懒", "neutral", ""
    if st == "消化中":
        return "肚子里还在慢慢消化，不饿也不撑", "neutral", ""
    if st == "排空":
        return "胃里差不多空了，不饿，就是有点空落落", "neutral", ""
    if st == "饿过头":
        return "胃里空得有点发酸，可又不怎么想吃", "bad", ""
    return "胃里空空的，还舒服", "good", ""


# ── 19. 肩颈：欠觉 / 睡压 / 压力 / 发冷 / 发烧 ────────────────────────
def _v_neck(c):
    if c["asleep"]:
        return 0.0
    v = (0.04 + 0.42 * c["debt"] + 0.28 * _ramp(c["aden"], 0.45, 0.90)
         + 0.18 * _ramp(c["cort"], 0.28, 0.65) + 0.15 * c["chills"]
         + 0.12 * _ramp(c["fev"], 0.15, 0.50) + 0.10 * _ramp(c["shiver"], 0.35, 0.80))
    return _clamp(v) if v >= 0.12 else 0.0


def _say_neck(c, v):
    if v >= 0.66:
        return "肩颈硬得像块板，一转头就牵扯着酸，太阳穴也跟着胀", "bad", "肩颈僵"
    if v >= 0.46:
        return "脖子和肩膀僵得厉害，低头久了发酸，想让人捏两下", "bad", "肩颈僵"
    if v >= 0.28:
        return "肩颈有点发僵发酸，转一下脖子能听到响", "bad", ""
    if v >= 0.15:
        return "肩颈有点紧，像坐久了没活动", "neutral", ""
    return "肩颈松快，不僵不酸", "good", ""


# ── 20. 心口：心跳快 / 害怕 / 肾上腺素 / 咖啡因 / 「那件事」 / 发烧 ──────
def _v_heart(c):
    if c["asleep"]:
        return 0.0
    v = (0.55 * _ramp(c["hr"], 86.0, 128.0) + 0.35 * _ramp(c["hload"], 0.42, 0.85)
         + 0.30 * _ramp(c["fear"], 0.30, 0.80) + 0.25 * _ramp(c["adren"], 0.15, 0.60)
         + 0.18 * _ramp(c["caff"], 0.35, 0.90)
         + 0.45 * _ramp(_sh(c), 0.40, 0.95)      # 「那件事」：心跳跟着往上撞
         + 0.15 * _ramp(c["fev"], 0.25, 0.70) + 0.15 * _ramp(c["anger"], 0.40, 0.90))
    return _clamp(v) if v >= 0.22 else 0.0


def _say_heart(c, v):
    # 「那件事」那种心跳快：不是慌，是往上撞 —— 跟被吓到的"心慌"分开说
    sexy = _sh(c) >= 0.60 and c["fear"] < 0.35
    if v >= 0.65:
        if sexy:
            return "心跳又快又重，一下一下撞在胸口，耳边全是自己的心跳声", "bad", "心跳快"
        return "心跳得又重又快，胸口像揣了只兔子，耳朵里都能听见", "bad", "心慌"
    if v >= 0.42:
        if sexy:
            return "心跳比平时快得多，胸口一阵阵发烫，静下来也降不下去", "bad", "心跳快"
        return "心跳比平时快，静下来能感觉到胸口咚咚的", "bad", "心慌"
    if v >= 0.22:
        return "心跳稍微有点快，胸口有点发紧", "bad", ""
    return "心跳平稳，胸口松快", "good", ""


#: 当下状态层的部位键（周期数据还没算出来时，这几个照样算）
STATE_KEYS = ("eyes", "nose", "throat", "mouth", "stomach", "neck", "heart")

#: 部位表（前 13 个是周期层，后 7 个是当下状态层）：(键, 中文名, 强度函数, 说法函数)
PARTS = (
    ("breasts", "胸口", _v_breasts, _say_breasts),
    ("nipples", "乳头", _v_nipples, _say_nipples),
    ("belly", "小腹", _v_belly, _say_belly),
    ("back", "腰", _v_back, _say_back),
    ("skin", "皮肤", _v_skin, _say_skin),
    ("scalp", "头发", _v_scalp, _say_scalp),
    ("gut", "肠胃", _v_gut, _say_gut),
    ("appetite", "胃口", _v_appetite, _say_appetite),
    ("hands_feet", "手脚", _v_hands_feet, _say_hands_feet),
    ("swelling", "浮肿", _v_swelling, _say_swelling),
    ("pelvis", "下身", _v_pelvis, _say_pelvis),
    ("head", "头", _v_head, _say_head),
    ("joints", "关节", _v_joints, _say_joints),
    # ── 周期层扩展（2026-12-22）：再补 10 个部位 ──
    ("upper_back", "后背", _v_upper_back, _say_upper_back),
    ("ears", "耳朵", _v_ears, _say_ears),
    ("fingers", "手指", _v_fingers, _say_fingers),
    ("thighs", "大腿", _v_thighs, _say_thighs),
    ("knees", "膝盖", _v_knees, _say_knees),
    ("hips", "臀", _v_hips, _say_hips),
    ("arms", "手臂", _v_arms, _say_arms),
    ("teeth", "牙", _v_teeth, _say_teeth),
    ("soles", "脚底", _v_soles, _say_soles),
    ("ribs", "肋侧", _v_ribs, _say_ribs),
    # ── 当下状态层（跟月经无关）──
    ("eyes", "眼睛", _v_eyes, _say_eyes),
    ("nose", "鼻子", _v_nose, _say_nose),
    ("throat", "嗓子", _v_throat, _say_throat),
    ("mouth", "嘴", _v_mouth, _say_mouth),
    ("stomach", "胃", _v_stomach, _say_stomach),
    ("neck", "肩颈", _v_neck, _say_neck),
    ("heart", "心口", _v_heart, _say_heart),
)

#: 键 → 中文名（面板/提示词查表用）
PART_CN = {k: n for k, n, _, _ in PARTS}


# ══════════════════════════════════════════════════════════════════
#  写回：s["body_sense"] = {phase, day, len, pre, items:[…]}
# ══════════════════════════════════════════════════════════════════
def derive(s: dict, now: float | None = None) -> dict:
    """现算 20 个部位（13 周期 + 7 当下状态）此刻的感受，写回 `s["body_sense"]`。

    只读 s 里的既有量；周期数据还没算出来（cycle_phase 空）时，7 个当下状态部位照算。
    """
    c = _ctx(s, now)
    items = []
    for key, cn, vfn, sfn in PARTS:
        if not c["known"] and key not in STATE_KEYS:
            continue
        try:
            v = round(_clamp(vfn(c)), 3)
            if v < ITEM_MIN:
                continue
            txt, tone, lb = sfn(c, v)
        except Exception:                     # noqa: BLE001 — 单个部位坏了不连累别的
            continue
        items.append({"k": key, "n": cn, "v": v, "tone": tone, "s": txt, "lb": lb or ""})
    items.sort(key=lambda it: (_TONE_ORDER.get(it["tone"], 1), -it["v"]))
    bs = {"phase": c["ph"], "day": c["d"], "len": c["n"], "pre": round(c["pre"], 3),
          "items": items}
    s["body_sense"] = bs
    return bs


def labels(s: dict) -> list:
    """该进 `_labels` 的身体部位标签（只取最明显的 1~2 个；睡着时由调用方自己拦）。"""
    bs = s.get("body_sense")
    if not isinstance(bs, dict):
        return []
    out = []
    for it in (bs.get("items") or []):
        lb = str(it.get("lb") or "")
        if lb and it.get("tone") == "bad" and _f(it.get("v")) >= 0.5 and lb not in out:
            out.append(lb)
    return out[:2]


# ══════════════════════════════════════════════════════════════════
#  提示词：一轮最多一句"（身体）……"，按相位挑最该被察觉的 2~3 个部位
# ══════════════════════════════════════════════════════════════════
def _join(segs) -> str:
    """把几段体感拼成一句顺口的话（去空、去重、限长）。"""
    seen = []
    for x in segs:
        x = str(x or "").strip().strip("；。，")
        if x and x not in seen:
            seen.append(x)
    return "；".join(seen)


def lines(s: dict, now: float | None = None, pad_notice_at: float | None = None) -> list:
    """这一轮要注入的「（身体）……」体感句（0 或 1 条）。

    · 经期：保留「月经第 N 天：」锚点 + 小腹/腰/经血 + 卫生巾提醒（旧口径）；
    · 经前（pms 到档）：保留「经前这几天」锚点，胸口发胀/小腹坠胀/腰酸/馋甜；
    · 黄体期：胸口发胀为主（用户点名的那条），捎带最明显的 1~2 个其它部位；
    · 排卵期 / 卵泡期：分泌物、小腹轻抽、皮肤头发手脚的好状态。
    ⛔ 只给形容词，不给数字（除了"第 N 天"这个本来就有的天数）。
    """
    if s.get("asleep"):
        return []
    bs = s.get("body_sense")
    if not isinstance(bs, dict) or not bs.get("items"):
        return []
    ph = str(bs.get("phase") or "")
    d = int(_f(bs.get("day"), 0))
    cc = _ctx(s, now)
    sh = _sh(cc)                       # 「那件事」当下火候（0~1）
    by = {}
    for it in (bs.get("items") or []):
        k = str(it.get("k") or "")
        if k:
            by[k] = it

    def T(k):
        it = by.get(k)
        return str(it.get("s") or "") if it else ""

    def V(k):
        it = by.get(k)
        return _f(it.get("v")) if it else 0.0

    def dr(k):
        """哪些部位在周期那句里让位（别的提示词块已经在说，别重复）：
        · 已经有一路真正的头疼（pain_kind == headache）在说 ⇒ 头让位；
        · 出汗 / 潮热块（①）已经在说 ⇒ 皮肤（汗/烫那句）让位；
        · 「那件事」的提示词块（excretion_pleasure）正在说 ⇒ 头（发空）、皮肤（潮红）让位。"""
        pk = str(s.get("pain_kind") or "")
        if k == "head":
            if pk == "headache":
                return True
            if _clamp(_f(s.get("dizzy"), 0.0)) >= 0.55:
                return True                       # ① 块的"一起身眼前发黑"在说
            if sh >= 0.55 or cc["ostage"] in _HOT_STAGES:
                return True                       # 高潮那几段的"发空"由亲密轴块自己说
        if k == "skin":
            if cc["sweat"] >= 0.42 or cc["flush"] >= 0.68:
                return True
            if (sh >= 0.62 or cc["plea"] >= 0.50 or cc["ar"] >= 0.55
                    or cc["ostage"] in _HOT_STAGES):
                return True                       # 潮红那段由亲密轴块说
        return False

    def strong_cycle_bad():
        """周期层里有没有"比较明显的不适"部位（有的话，卵泡/排卵那句"身上轻快"就别硬说）。"""
        for it in (bs.get("items") or []):
            if it.get("tone") == "bad" and _f(it.get("v")) >= 0.36 and it.get("k") not in STATE_KEYS:
                return True
        return False

    #: 「那件事」正在身上烧着：好状态那句"身上轻快"别硬说（这一轮归亲密轴块）
    sexy = (sh >= 0.35 or cc["ostage"] in _HOT_STAGES or cc["ostage"] in _AFTER_STAGES
            or cc["oversens"] >= 1.0)
    #: 火候真的上来了（高潮那几段 / 过敏感）：周期那句也整句让位，别跟亲密轴块抢
    hot = (sh >= 0.62 or cc["ostage"] in _HOT_STAGES or cc["oversens"] >= 1.0)

    def other_bad(skip, n=2, floor=0.28, allow=None):
        """除了 skip 之外的、比较明显的不适部位（按 items 已排好的顺序取前 n 个）。
        allow 给了就只从这些键里挑（经期那句只带最贴题的头/肠胃/手脚）。"""
        out = []
        for it in (bs.get("items") or []):
            k = it.get("k")
            if k in skip or it.get("tone") != "bad":
                continue
            if allow is not None and k not in allow:
                continue
            if dr(k):
                continue
            if _f(it.get("v")) >= floor:
                out.append(str(it.get("s") or ""))
            if len(out) >= n:
                break
        return out

    # ── 经期 ──
    if ph == "menstrual":
        if not d:
            return []
        segs = [T("belly"), T("back") if V("back") >= 0.2 else "",
                T("pelvis") if V("pelvis") >= 0.3 else ""]
        # 经期多带一句最贴题的：头沉 / 肠胃跑厕所 / 手脚凉 —— 关节酸、浮肿这些别来抢戏
        segs += other_bad({"belly", "back", "pelvis", "nipples"}, 1, 0.36,
                          allow=("head", "gut", "hands_feet"))
        txt = "（身体）月经第 %d 天：" % d + _join(segs) + "；人比平时容易累"
        if pad_notice_at is not None and _f(s.get("flow")) > 0 and _f(s.get("pad_full")) >= _f(pad_notice_at):
            txt += "；卫生巾已经沉甸甸的，你惦记着找个空档去换一片"
        elif _f(s.get("cramps")) >= 0.30 and _f(s.get("flow")) >= 0.50:
            txt += "；量多那阵动作会不自觉地放慢"
        return [txt + "。"]

    # ── 经前（pms 到档）──
    if ph == "premenstrual" and _f(bs.get("pre")) >= 0.40:
        if hot:
            return []                   # 「那件事」正到火候：这一轮整句让给亲密轴块
        segs = [T("breasts")]
        if V("belly") >= 0.2:
            segs.append(T("belly"))
        # 再挑 1 个最明显的其它不适（腰/肠胃/皮肤/浮肿/头/胃口）
        extra = []
        for k in ("back", "gut", "appetite", "skin", "swelling", "head", "joints", "nipples"):
            if dr(k):
                continue
            if by.get(k) and by[k].get("tone") == "bad" and V(k) >= 0.35:
                extra.append((V(k), k))
        extra.sort(reverse=True)
        for _, k in extra[:1]:
            segs.append(T(k))
        body = _join(segs)
        txt = "（身体）经前这几天" + (body or "胸口发胀、腰发沉")
        txt += "；人更容易烦，也更馋甜的，不是你想多了"
        return [txt + "。"]

    # ── 黄体期（经前之外的日子）──
    if ph == "luteal":
        if hot:
            return []                   # 「那件事」正到火候：这一轮整句让给亲密轴块
        if V("breasts") < 0.26:
            # 刚排完那两三天胸还不胀：只有别的部位真的到档才说
            segs = other_bad(set(), 1, 0.42)
            return [("（身体）" + _join(segs) + "。")] if segs else []
        segs = [T("breasts")]
        cand = []
        for k in ("belly", "back", "gut", "appetite", "swelling", "skin", "head", "joints"):
            if dr(k):
                continue
            if by.get(k) and by[k].get("tone") == "bad" and V(k) >= 0.28:
                cand.append((V(k), k))
        cand.sort(reverse=True)
        for _, k in cand[:2]:
            segs.append(T(k))
        return ["（身体）" + _join(segs) + "。"]

    # ── 排卵期 ──
    if ph == "ovulation":
        if strong_cycle_bad() or sexy:
            return []
        segs = [T("pelvis") if V("pelvis") >= 0.4 else "",
                T("belly") if (V("belly") >= 0.18 and "紧" not in T("belly")) else "",
                T("hands_feet") if by.get("hands_feet", {}).get("tone") == "good" else "",
                T("skin") if by.get("skin", {}).get("tone") == "good" else ""]
        body = _join(segs)
        return [("（身体）" + body + "。")] if body else []

    # ── 卵泡期 ──
    if ph == "follicular":
        if strong_cycle_bad() or sexy:
            return []
        segs = [T("hands_feet") if by.get("hands_feet", {}).get("tone") == "good" else "",
                T("skin") if by.get("skin", {}).get("tone") == "good" else "",
                T("scalp") if by.get("scalp", {}).get("tone") == "good" else "",
                T("pelvis") if by.get("pelvis", {}).get("tone") == "good" else "",
                T("gut") if by.get("gut", {}).get("tone") == "good" else ""]
        body = _join(segs[:3])
        if not body:
            return []
        return ["（身体）身上轻快，" + body + "。"]

    return []


# ══════════════════════════════════════════════════════════════════
#  当下状态层提示词（2026-12-21 拓展）：跟月经无关的那几个部位，最多 1 条
# ══════════════════════════════════════════════════════════════════
def state_lines(s: dict, now: float | None = None) -> list:
    """非周期的当下体感（眼睛 / 鼻子 / 嗓子 / 嘴 / 胃 / 肩颈 / 心口）→ 0 或 1 条「（身体）……」。

    只补**别的提示词块没在说**的那些，避免同一件事说两遍：
      · 病程块（vitals.extra_body_lines ②）在说（生病 / 鼻塞 / 咳嗽 / 喷嚏）⇒ 鼻子、嗓子让位；
      · 刚醒余波块（②b）在说、或哭/被吓到（body_detail_line）在说 ⇒ 眼睛让位；
      · 渴了（thirst_note）、咖啡因顶着（① 块）在说 ⇒ 嘴让位；
      · 胃：饿 / 渴 / 消化一直由「身体：」和 ②c 块在说 ⇒ 只在面板上出现，不进提示词；
      · 心口：真被吓到（fear≥.65）或咖啡因顶着时让位；
      · 「那件事」那几段（心跳快 / 眼神发直 / 嗓子干哑）由亲密轴块自己说 ⇒
        心口 / 眼睛 / 嗓子在热度到档时让位。
    阈值 0.40：只报"真的到档"的，最多带 2 个，按强度降序。
    """
    if s.get("asleep"):
        return []
    now = float(now if now is not None else time.time())
    bs = s.get("body_sense")
    if not isinstance(bs, dict) or not bs.get("items"):
        return []
    c = _ctx(s, now)
    by = {}
    for it in (bs.get("items") or []):
        k = str(it.get("k") or "")
        if k:
            by[k] = it

    skip = set()
    # 「那件事」那几段（心跳/眼神/干哑）由亲密轴块自己说，这几个部位让位
    hot = c["ostage"] in _HOT_STAGES
    if _sh(c) >= 0.45 or c["after"] >= 0.45 or hot:
        skip.add("heart")
    if c["after"] >= 0.45 or hot:
        skip.add("eyes")
    if c["plea"] >= 0.45 or hot:
        skip.add("throat")
    # 病程块会不会自己出声（跟 vitals.extra_body_lines ② 同一套条件）
    if c["istage"] or c["cong"] >= 0.45 or c["cough"] >= 0.45 or c["sneeze"] >= 0.45:
        skip.update(("nose", "throat"))
    # ②b 刚醒余波块（REM 梦 / 深睡被拽出来）；或者正哭着、眼眶热
    if c["wake"] or c["tear"] >= 0.45:
        skip.add("eyes")
    # 口渴由 thirst_note 说（嘴里发干它带一句）；咖啡因由 ① 块说
    if c["thirst"] >= 0.25 or c["caff"] >= 0.55:
        skip.add("mouth")
    # 胃：面板保留，提示词不重复（饿/渴/消化各有专块）
    skip.add("stomach")
    if c["caff"] >= 0.55 or c["fear"] >= 0.65:
        skip.add("heart")

    cand = []
    for k in STATE_KEYS:
        it = by.get(k)
        if not it or k in skip or it.get("tone") != "bad":
            continue
        if _f(it.get("v")) >= 0.40:
            cand.append(it)
    cand.sort(key=lambda it: -_f(it.get("v")))
    body = _join([str(it.get("s") or "") for it in cand[:2]])
    return [("（身体）" + body + "。")] if body else []


# ══════════════════════════════════════════════════════════════════
#  CLI：看此刻 / 看某天
# ══════════════════════════════════════════════════════════════════
def main() -> int:
    import json
    import os
    import sys
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    args = sys.argv[1:]
    if args and args[0] == "scan" and len(args) >= 2:
        # 用真实周期算法（vitals.drift）把某天中午的状态算出来，看各部位
        try:
            y, m, dd = [int(x) for x in args[1].split("-")[:3]]
        except Exception:
            print("用法: python -m life_state.body_sense scan 2026-12-21")
            return 1
        try:
            from . import vitals as V
        except Exception:               # 直接跑脚本（非包上下文）时退回平铺导入
            _pd = os.path.dirname(os.path.abspath(__file__))
            if _pd not in sys.path:
                sys.path.insert(0, _pd)
            import vitals as V
        s = V._defaults()
        t0 = time.mktime((y, m, dd, 12, 0, 0, 0, 0, -1))
        # 从 40 天前漂过来，让周期/激素/经量都按真实算法落位
        s["last_update"] = t0 - 40 * 86400
        for k in range(40 * 24):
            V.drift(s, 1.0, t0 - (40 * 24 - k - 1) * 3600)
        bs = s.get("body_sense") or derive(s, t0)
        print("%s  %s 第%d/%d天  pms=%.2f" % (
            args[1], PHASE_CN.get(bs.get("phase"), bs.get("phase")), bs.get("day", 0),
            bs.get("len", 0), _f(bs.get("pre"))))
        for it in bs.get("items") or []:
            print("  %-4s %-4s %.2f  %s" % (it["n"], it["tone"], it["v"], it["s"]))
        for ln in lines(s, t0):
            print("  → " + ln)
        for ln in state_lines(s, t0):
            print("  → " + ln)
        print("  labels:", labels(s), " _labels:", (s.get("_labels") or []))
        return 0
    # 默认：读当前 vitals
    try:
        from . import vitals as V
        s = V.load()
        bs = s.get("body_sense") or {}
        if not bs.get("items"):
            bs = derive(s, time.time())
        print("%s 第%s/%s天  pre=%.2f" % (PHASE_CN.get(bs.get("phase"), bs.get("phase") or "—"),
                                           bs.get("day", "—"), bs.get("len", "—"), _f(bs.get("pre"))))
        print(json.dumps(bs.get("items") or [], ensure_ascii=False, indent=1))
        for ln in lines(s):
            print("→ " + ln)
        for ln in state_lines(s):
            print("→ " + ln)
        print("labels:", labels(s))
    except Exception as e:      # noqa: BLE001
        print("读取失败：%s: %s" % (type(e).__name__, e))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
