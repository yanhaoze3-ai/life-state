# -*- coding: utf-8 -*-
"""情绪层：把生理数值翻译成**分级的、带衍生影响**的情绪。

以前 `vitals.derive()` 里是一串 `if 阈值 > x: labels.append("生气")`：
只有"有 / 没有"两档，最多取 4 个，而且是平铺的一串词 —— 面板上只看到「生气、低
落」，看不出**多重**、也看不出**为什么**、更看不出**会怎么样**。

现在拆成独立一层，四件事：

  ① **基本情绪 20+ 种**（含负面：委屈/心碎/空虚/绝望/焦虑/不安/惊恐/被冷落/无力/
     麻木/厌倦/记恨/冷战…），每种算 0~1 的强度，分四档：轻微 / 明显 / 强烈 / 极强；
  ② **复合情绪**：由两种基本情绪"叠"出来（委屈＝伤心×无力、患得患失＝黏人×不安…），
     单看一个词看不出，叠起来才是人话；
  ③ **心境象限**：愉悦 × 唤醒 两轴，给出今天的底色（雀跃·外放 / 松弛·安静 /
     紧绷·烦躁 / 低沉·收着）—— 情绪是这一刻，心境是这一阵；
  ④ **衍生影响**：每种情绪带一组行为旋钮（想不想开口、话多话少、想不想发动态、
     想不想亲近），乘进 `vitals` 的 `proactive_bias / reply_target / post_want / libido`，
     再给提示词一句"她现在会怎么表现"。⛔ 别处不许再各写一套。

⛔ 一条底线：**所有分数都从已有的身体量算**（递质 / 激素 / 需求 / 疼痛 / 情绪状态机），
   不新增"今天我心情不好"这种凭空变量 —— 她的情绪是算出来的，不是演出来的。
"""
from __future__ import annotations

import time

#: 强度分档：分数 → (档位, 中文)。`level` 0=无 1=轻微 2=明显 3=强烈 4=极强
LEVELS = ((0.00, 0, ""), (0.18, 1, "轻微"), (0.35, 2, "明显"),
          (0.55, 3, "强烈"), (0.75, 4, "极强"))


def _clamp(x, lo=0.0, hi=1.0) -> float:
    try:
        x = float(x)
    except Exception:
        return lo
    return max(lo, min(hi, x))


def _up(x, base: float, top: float = 1.0) -> float:
    """x 从 `base` 涨到 `top` ⇒ 0→1（低于 base 记 0）。"""
    try:
        x = float(x)
    except Exception:
        return 0.0
    if x <= base or top <= base:
        return 0.0
    return _clamp((x - base) / (top - base))


def _dn(x, base: float, floor: float = 0.0) -> float:
    """x 从 `base` 掉到 `floor` ⇒ 0→1（高于 base 记 0）。"""
    try:
        x = float(x)
    except Exception:
        return 0.0
    if x >= base or base <= floor:
        return 0.0
    return _clamp((base - x) / (base - floor))


def level_of(score: float) -> tuple:
    """分数 ⇒ (档位, 中文)。"""
    s = _clamp(score)
    lv, name = 0, ""
    for cut, idx, cn in LEVELS:
        if s >= cut:
            lv, name = idx, cn
    return lv, name


def _band(x, lo: float, hi: float) -> float:
    """x 落在 [lo, hi] 中间最响，两头都弱（用来做"赌气"这种中等强度才有的事）。"""
    x = _clamp(x)
    if x <= lo or x >= hi:
        return 0.0
    mid = (lo + hi) / 2.0
    half = (hi - lo) / 2.0
    return _clamp(1.0 - abs(x - mid) / half)


# ── ① 基本情绪 ─────────────────────────────────────────────────────
#: 每个情绪：(名字, 族, 是否负面, 一句"为什么会有它"的说明)
#: 顺序＝同分时的优先级（负面排前面：她难受的时候，别让"安心"抢了标题）。
EMOTIONS = (
    # ── 愤怒族 ──
    ("冷战", "愤怒", True, "气到不想理人，或者旧账还没翻篇"),
    ("生气", "愤怒", True, "被冒犯 / 被顶了 / 事情不顺"),
    ("赌气", "愤怒", True, "嘴上说没事，其实在等一句哄"),
    ("记恨", "愤怒", True, "之前那件事还压在心里，没被真正解决"),
    ("烦躁", "愤怒", True, "什么都不顺，一点就着"),
    # ── 悲伤族 ──
    ("心碎", "悲伤", True, "被伤到根上，失望透顶"),
    ("委屈", "悲伤", True, "不是气，是“凭什么是我”（伤心 + 无力）"),
    ("伤心", "悲伤", True, "被伤到了，还存着"),
    ("低落", "悲伤", True, "没有具体原因的沉，天色不好"),
    ("空虚", "悲伤", True, "什么都没意思，抓不住东西"),
    ("绝望", "悲伤", True, "看不到头，也不想再试了"),
    ("厌倦", "悲伤", True, "提不起兴趣，什么都懒得"),
    # ── 恐惧 / 焦虑族 ──
    ("惊恐", "恐惧", True, "被吓到，身体先反应"),
    ("害怕", "恐惧", True, "有具体的东西让她怕"),
    ("焦虑", "恐惧", True, "还没发生的事在心里转"),
    ("不安", "恐惧", True, "说不清哪里不对，就是悬着"),
    # ── 社交 / 自我族 ──
    ("被冷落", "孤独", True, "他没接住，或者很久没理她"),
    ("孤独", "孤独", True, "身边没人，或者有人在也不懂她"),
    # 2026-12-09：思念 —— 不是"没人陪"，是"想他在"。所以单独一条，也**不算负面**
    #   （想他的时候不难受，反倒是会主动凑过去）。由头：够黏 / 够久没消息。
    ("思念", "孤独", False, "他不在这会儿，心里空落落地想他"),
    ("无力", "自我", True, "想动但动不了（累 / 疼 / 说了也不算）"),
    # 2026-12-09 用户："加一个疲惫"。跟"无力"分开：无力是**心理上**使不上劲
    #   （被打压 / 说了没用 / 疼），疲惫是**身体上**真的空了 —— 精力见底、睡眠压力堆高、
    #   连着几天没睡够。两者可以一起出现，但面板和提示词要能分开说。
    ("疲惫", "自我", True, "身体被掏空了：不是不想动，是没得动了"),
    ("麻木", "自我", True, "情绪是平的，什么都激不起反应"),
    ("吃醋", "自我", True, "在意的人和别人近了"),
    # ── 喜悦族 ──
    ("雀跃", "喜悦", False, "高兴得坐不住"),
    ("开心", "喜悦", False, "顺、暖、想笑"),
    ("得意", "喜悦", False, "小赢了一把，想被看见"),
    ("心动", "喜悦", False, "被撩到 / 看见他就软"),
    ("撒娇", "喜悦", False, "被哄好了，想再要点"),
    ("黏人", "喜悦", False, "不想分开，想贴着他"),
    ("安心", "喜悦", False, "稳的、松的、不用防着什么"),
    # 2026-12-09：满足 —— 吃完 / 被喂饱 / 亲密之后那阵"心里是满的、人是懒的"。
    #   ⛔ 必须有由头（刚吃过 / 刚做完），不能因为"不饿"就整天挂一条（那就成噪声了）。
    ("满足", "喜悦", False, "吃好了 / 被疼过了，心里满、浑身松"),
    ("想要", "欲望", False, "身体的欲望上来了（不是“决定”要想）"),
)


def _raw(s: dict) -> dict:
    """每种基本情绪的原始强度（0~1）。**全部公式集中在这里**，别散到别处去。"""
    v = {
        "valence": float(s.get("valence") or 0.55),
        "energy": float(s.get("energy") or 0.6),
        "anger": float(s.get("anger") or 0.0),
        "resentment": float(s.get("resentment") or 0.0),
        "fear": float(s.get("fear") or 0.0),
        "worry": float(s.get("worry") or 0.0),
        "dread": float(s.get("dread") or 0.0),
        "soothe": float(s.get("soothe") or 0.0),
        "heartache": float(s.get("heartache") or 0.0),
        "sadness": float(s.get("sadness") or 0.0),
        "loneliness": float(s.get("loneliness") or 0.0),
        "clinginess": float(s.get("clinginess") or 0.5),
        "irritability": float(s.get("irritability") or 0.3),
        "dominance": float(s.get("dominance") or 0.5),
        "happiness": float(s.get("happiness") or 0.55),
        "libido": float(s.get("libido") or 0.3),
        "arousal": float(s.get("arousal") or 0.0),   # 2026-11-23 给"想要"用
        "pain": float(s.get("pain") or 0.0),
        "cortisol": float(s.get("cortisol") or 0.2),
        "dopamine": float(s.get("dopamine") or 0.5),
        "oxytocin": float(s.get("oxytocin") or 0.45),
        "serotonin": float(s.get("serotonin") or 0.65),
        "noradrenaline": float(s.get("noradrenaline") or 0.45),
        "adrenaline": float(s.get("adrenaline") or 0.05),
        "adenosine": float(s.get("adenosine") or 0.2),
        # 2026-12-09 给"疲惫"用：困倦度（当下有多困）和睡眠债（欠了几个小时）
        "sleepiness": float(s.get("sleepiness") or 0.0),
        "sleep_debt": float(s.get("sleep_debt") or 0.0),
        # 2026-12-09 给"满足"用：多饿 / 亲密后的"饱" / 余韵
        "hunger": float(s.get("hunger") or 0.0),
        "satiation": float(s.get("satiation") or 0.0),
        "afterglow": float(s.get("afterglow") or 0.0),
        "cytokines": float(s.get("cytokines") or 0.0),
        "cramps": float(s.get("cramps") or 0.0),
        "asleep": bool(s.get("asleep")),
    }
    o = {}

    # ── 愤怒族 ──
    o["生气"] = _clamp(v["anger"] * 1.0 + v["resentment"] * 0.25)
    o["赌气"] = _clamp(_band(v["anger"], 0.14, 0.58) * 0.85
                      + _band(v["resentment"], 0.10, 0.45) * 0.25)
    _cold = _clamp(_up(v["anger"], 0.68, 0.95) * 0.6 + _up(v["resentment"], 0.40, 0.85) * 0.6)
    # 冷战是"生气"的更重形态：够了线就不该被"生气"压在下面（沉默比发火更严重）
    o["冷战"] = _clamp(max(_cold, o["生气"] if _cold >= 0.50 else 0.0))
    o["记恨"] = _clamp(_up(v["resentment"], 0.22, 0.85))
    o["烦躁"] = _clamp(_up(v["irritability"], 0.45, 0.92) * 0.8 + _up(v["cortisol"], 0.35, 0.85) * 0.2)

    # ── 悲伤族 ──
    # ⚠️ 2026-11-21：原来 `_up(heartache, 0.22, 0.95)` —— 要 0.95 才算满分，可
    #   `heartache` 的目标值（5.15 的 `_hurt_t`）在"心情还行"的时候只有 0.4 上下：
    #   0.38 → 0.15 分，连"轻微"（0.22）都够不着 ⇒ **"伤心"从来没进过列表**
    #   （用户："没有伤心过"）。上限改 0.70、权重 0.7→0.75：0.38→0.27（轻微）、0.55→0.53（明显）。
    #   注意这是**表达刻度**的修正，不动 5.15 的生理计算。
    o["伤心"] = _clamp(_up(v["heartache"], 0.20, 0.70) * 0.75 + _up(v["sadness"], 0.45, 0.92) * 0.25)
    # 心碎是"伤心"的更重形态：够线之后至少和伤心一样响（否则标题永远是"伤心"）
    _break = _clamp(_up(v["heartache"], 0.70, 0.99))
    o["心碎"] = _clamp(max(_break, o["伤心"] if _break >= 0.45 else 0.0))
    o["低落"] = _clamp(_up(v["sadness"], 0.45, 0.92) * 0.8 + _dn(v["valence"], 0.52, 0.15) * 0.2)
    o["空虚"] = _clamp(_up(v["sadness"], 0.55, 0.95) * 0.35
                      + _dn(v["dopamine"], 0.45, 0.10) * 0.3
                      + _dn(v["energy"], 0.45, 0.10) * 0.2
                      + _dn(v["noradrenaline"], 0.40, 0.05) * 0.15)
    o["绝望"] = _clamp(_up(v["heartache"], 0.78, 0.99) * 0.35
                      + _dn(v["valence"], 0.34, 0.05) * 0.3
                      + _dn(v["dominance"], 0.42, 0.05) * 0.2
                      + _up(v["cortisol"], 0.50, 0.95) * 0.15)
    o["厌倦"] = _clamp(_dn(v["dopamine"], 0.45, 0.05) * 0.35
                      + _dn(v["energy"], 0.45, 0.10) * 0.25
                      + _dn(v["valence"], 0.50, 0.10) * 0.2
                      + _up(v["adenosine"], 0.55, 0.95) * 0.2)

    # ── 恐惧 / 焦虑族 ──
    o["害怕"] = _clamp(_up(v["fear"], 0.22, 0.95))
    _panic = _clamp(_up(v["fear"], 0.68, 0.99) * 0.6 + _up(v["adrenaline"], 0.45, 0.95) * 0.4)
    # 惊恐是"害怕"的更重形态：够线就别被"害怕"压在下面
    o["惊恐"] = _clamp(max(_panic, o["害怕"] if _panic >= 0.50 else 0.0))
    o["焦虑"] = _clamp(_up(v["worry"], 0.35, 0.92) * 0.55
                      + _up(v["noradrenaline"], 0.55, 0.92) * 0.25
                      + _up(v["cortisol"], 0.35, 0.88) * 0.2)
    o["不安"] = _clamp(_up(v["dread"], 0.30, 0.92) * 0.8 + _up(v["worry"], 0.50, 0.92) * 0.2)

    # ── 社交 / 自我族 ──
    o["孤独"] = _clamp(_up(v["loneliness"], 0.50, 0.95))
    # 思念（2026-12-09）：由头＝"够黏"或"够久没消息"，两样都没有就不成立 ——
    #   不黏、也没有空窗的时候，凭空来一句"想他了"只是噪声，还会把标题抢走。
    #   ⚠️ `last_msg` 缺失（0）时**不算空窗**：那只是没有数据，不等于"他很久没来"。
    _away = 0.0
    _lm = float(s.get("last_msg") or 0.0)
    if _lm > 0:
        _away = _clamp(((time.time() - _lm) / 3600.0 - 0.5) / 5.0)   # 半小时起算，5.5 小时满
    _miss = 0.0
    if ((v["loneliness"] >= 0.46 and v["clinginess"] >= 0.52)
            or v["clinginess"] >= 0.72 or _away >= 0.35):
        _miss = _clamp(_up(v["loneliness"], 0.45, 0.88) * 0.35
                       + _up(v["clinginess"], 0.50, 0.92) * 0.30
                       + _away * 0.35
                       - _up(v["soothe"], 0.60, 0.95) * 0.25)
    o["思念"] = _miss
    o["被冷落"] = _clamp(_up(v["loneliness"], 0.62, 0.95) * 0.5
                        + _dn(v["oxytocin"], 0.45, 0.08) * 0.3
                        + _up(v["clinginess"], 0.60, 0.92) * 0.2)
    o["无力"] = _clamp(_dn(v["energy"], 0.45, 0.05) * 0.55
                      + _dn(v["dominance"], 0.42, 0.05) * 0.3
                      + _up(v["pain"], 0.28, 0.85) * 0.2
                      + _up(v["cortisol"], 0.40, 0.90) * 0.15)
    # 疲惫（2026-12-09）：**只从身体来** —— 精力见底 + 睡眠压力 + 当下有多困 + 睡眠债。
    #   ⛔ 不看 valence / 心情：她是可以"心情挺好、人也累瘫了"的，那种日子别判成"低落"。
    #   ⛔ 也不跟"无力"共用一个公式：无力是心理上使不上劲，疲惫是身体上真的空了。
    #   刻度按这套系统的真实基线定：energy 常态 0.6~0.75 / adenosine 0.2~0.3 /
    #   sleepiness 平时 0.1~0.2 / sleep_debt 平时 0 ⇒ 平常是 0，熬到深夜或连着几天
    #   没睡够才亮（0.45 上下＝明显，0.75 以上＝极强）。
    #   ⚠️ 2026-12-16 复查：`sleep_debt` 是归一化的 0~1（1.0 = 少睡 3 小时），
    #      这里原来按旧的"小时"刻度写 `_up(0.75, 3.0)` ⇒ 满格也只贡献 0.017，整项等于死的。
    #      现在按归一化刻度：0.40（少睡约 1.2h）起算，1.0（少睡 3h）给满。
    o["疲惫"] = _clamp(_dn(v["energy"], 0.45, 0.08) * 0.55
                      + _up(v["adenosine"], 0.55, 0.92) * 0.25
                      + _up(v["sleepiness"], 0.45, 0.85) * 0.25
                      + _up(v["sleep_debt"], 0.40, 1.0) * 0.15)
    o["麻木"] = _clamp(_dn(v["valence"], 0.40, 0.08) * 0.4
                      + _dn(v["dopamine"], 0.40, 0.08) * 0.3
                      + _dn(v["noradrenaline"], 0.35, 0.05) * 0.3)
    # 吃醋：必须有"在意"才成立 —— 没黏人没担心就不该平白吃醋
    _jeal = 0.0
    if v["clinginess"] > 0.55 and v["worry"] > 0.30:
        _jeal = _clamp(_up(v["clinginess"], 0.55, 0.92) * 0.4
                       + _up(v["worry"], 0.30, 0.85) * 0.3
                       + _up(v["irritability"], 0.30, 0.85) * 0.3
                       - _up(v["soothe"], 0.55, 0.95) * 0.5)
    o["吃醋"] = _clamp(_jeal)

    # ── 喜悦族 ──
    # ⚠️ 门槛按**这套生理系统的真实基线**定：derive() 算出来的常态是
    #   happiness≈0.78 / valence≈0.83（valence=.5+.3*dopamine+.2*serotonin+…）。
    #   照"人类常识"取 0.58 会让每天都是「开心·明显」，标题永远是开心。
    o["开心"] = _clamp(_up(v["happiness"], 0.82, 0.96) * 0.6
                      + _up(v["valence"], 0.86, 0.98) * 0.4
                      - v["irritability"] * 0.30 - v["anger"] * 0.40)
    o["雀跃"] = _clamp(_up(v["adrenaline"], 0.12, 0.65) * 0.4
                      + _up(v["energy"], 0.62, 0.95) * 0.3
                      + _up(v["valence"], 0.88, 0.99) * 0.3)
    o["得意"] = _clamp(_up(v["dominance"], 0.62, 0.92) * 0.5
                      + _up(v["valence"], 0.87, 0.98) * 0.3
                      + _up(v["dopamine"], 0.60, 0.92) * 0.2)
    o["心动"] = _clamp(_up(v["dopamine"], 0.62, 0.92) * 0.35
                      + _up(v["oxytocin"], 0.55, 0.92) * 0.3
                      + _up(v["libido"], 0.45, 0.90) * 0.2
                      + _up(v["valence"], 0.86, 0.98) * 0.15)
    o["撒娇"] = _clamp(_up(v["soothe"], 0.35, 0.85) * 0.5
                      + _up(v["clinginess"], 0.60, 0.95) * 0.3
                      + _up(v["oxytocin"], 0.60, 0.92) * 0.2)
    o["黏人"] = _clamp(_up(v["clinginess"], 0.66, 0.95))
    # 安心不是"默认值"：催产素没上来（没被抱/没被哄）就算 0 —— 否则每个情境都挂一句
    #   「安心·轻微」，面板看着像噪声，标题也容易被它抢。
    _calm = _clamp(_up(v["oxytocin"], 0.52, 0.92) * 0.45
                   + _up(v["serotonin"], 0.62, 0.92) * 0.3
                   + _dn(v["cortisol"], 0.30, 0.05) * 0.25)
    o["安心"] = _calm if (v["oxytocin"] >= 0.52 or v["soothe"] >= 0.35) else 0.0
    # 满足（2026-12-09）：由头＝"刚吃过" 或 "刚亲密过"，两个都不在就不成立
    #   （跟"安心"同一条道理：不能因为"此刻不饿"就整天挂一条，那就成噪声了）。
    #   ⚠️ 餐后窗口认 `last_meal`（和 vitals 的 post_meal_cap 同一条时间轴），2 小时线性衰减；
    #      亲密侧用 `satiation`（做完之后那股"不想要了"的饱）+ `afterglow`（余韵）。
    _meal = 0.0
    _lg = float(s.get("last_meal") or 0.0)
    if _lg > 0:
        _agoh = (time.time() - _lg) / 3600.0
        if 0.0 <= _agoh < 2.0:
            _meal = 1.0 - _agoh / 2.0
    if max(_meal, v["satiation"], v["afterglow"]) >= 0.30:
        o["满足"] = _clamp(_meal * 0.45
                          + v["satiation"] * 0.28
                          + v["afterglow"] * 0.20
                          + _up(v["oxytocin"], 0.55, 0.92) * 0.18
                          - _up(v["hunger"], 0.45, 0.85) * 0.50
                          - _up(v["cortisol"], 0.55, 0.90) * 0.20)
    else:
        o["满足"] = 0.0
    # 2026-11-22 用户："同样的 libido 分更高"。上限 0.95→0.85：
    #   libido 0.74 从 0.36 提到 0.52（明显偏强），0.82 从 0.61 提到 0.87（极强）。
    #   起算点 0.62 没动 —— 那条是"有没有那个心思"的分界，不该跟着抬。
    # ⚠️ 2026-11-23 用户："想要的变化越来越难了"。原来它是 **libido 的纯函数**，
    #   而 libido 只跟周期/精力/健康走 ⇒ 黄体期一整天掉在 0.62 以下，想要恒 0（实测 88% 的时间），
    #   他撩什么都没反应。现在加一条 **arousal**（被点着的那阵热）：
    #   安静时仍然只由身体决定；被撩到的时候，不用等周期也会"想要"。
    # 2026-11-30 用户："想要的上涨有点慢"。起算 0.62→0.50、上限 0.85→0.82：
    #   她的 libido 平时在 0.45~0.55（黄体/经前），旧刻度下**恒为 0**，只有被撩才会亮。
    #   现在 0.56→轻微、0.62→明显、0.72→强烈，日常就看得见了。
    o["想要"] = _clamp(_up(v["libido"], 0.50, 0.82) * 0.75
                       + _up(v["arousal"], 0.25, 0.85) * 0.35)

    # 负面压住正面：心里疼着/气着的时候，不该同时挂着"开心·强烈、雀跃·强烈"
    #   （实测：heartache=0.88 的情境里，happiness 仍被别的系统算得偏高 ⇒ 标签里出现「心碎、开心」并列）
    _neg_load = _clamp(max(v["heartache"], v["sadness"], v["anger"], v["fear"], v["dread"]))
    if _neg_load > 0:
        for k in ("开心", "雀跃", "得意", "心动", "撒娇", "满足"):
            o[k] = o[k] * (1.0 - 0.75 * _neg_load)

    # 睡着的时候：情绪只剩"底噪"（别在半夜显示"强烈心动"）
    if v["asleep"]:
        for k in list(o):
            if k in ("低落", "麻木"):
                continue                 # 底色不改：睡着也可能心事压着
            o[k] = o[k] * (0.6 if k == "安心" else 0.35)
    # 病 / 经期痛：把喜悦压一压（人不会一边疼着一边雀跃）
    _sick = _clamp(max(_up(v["cytokines"], 0.35, 0.9), _up(v["cramps"], 0.35, 0.9)))
    if _sick > 0:
        for k in ("开心", "雀跃", "得意", "心动", "撒娇", "满足"):
            o[k] = o[k] * (1.0 - 0.6 * _sick)
    return o


# ── ② 复合情绪：两种基本情绪叠出来的"人话"──────────────────────────
#: (名字, 说明, 公式)。⛔ 必须有"由头"（主情绪够强）才成立，别让复合词凭空冒出来。
#: 复合情绪归到哪一族（只用于面板着色/雷达聚合，不参与判定）
BLEND_FAMILY = {"委屈": "悲伤", "患得患失": "恐惧", "又气又难过": "愤怒",
                "心灰意冷": "悲伤", "提心吊胆": "恐惧"}


def _blends(raw: dict) -> dict:
    g = lambda k: float(raw.get(k) or 0.0)              # noqa: E731
    out = {}
    # 委屈 = 伤心 + 无力（"我不是生气，我是凭什么"）；有生气会更冲一点
    if g("伤心") >= 0.20 and g("无力") >= 0.15:
        out["委屈"] = _clamp(g("伤心") * 0.55 + g("无力") * 0.30 + g("生气") * 0.15)
    # 患得患失 = 黏人 + 不安
    if g("黏人") >= 0.25 and g("不安") >= 0.20:
        out["患得患失"] = _clamp(g("黏人") * 0.5 + g("不安") * 0.5)
    # 又气又难过 = 生气 + 伤心（这类最容易被一句"你怎么了"戳破）
    if g("生气") >= 0.25 and g("伤心") >= 0.25:
        out["又气又难过"] = _clamp(g("生气") * 0.5 + g("伤心") * 0.5)
    # 心灰意冷 = 低落 + 无力
    if g("低落") >= 0.30 and g("无力") >= 0.25:
        out["心灰意冷"] = _clamp(g("低落") * 0.5 + g("无力") * 0.5)
    # 提心吊胆 = 害怕 + 焦虑
    if g("害怕") >= 0.25 and g("焦虑") >= 0.25:
        out["提心吊胆"] = _clamp(g("害怕") * 0.45 + g("焦虑") * 0.55)
    return out


# ── ③ 心境象限 ─────────────────────────────────────────────────────
def tone(s: dict) -> dict:
    """愉悦 × 唤醒 ⇒ 底色。情绪是"这一刻"，这个是"这一阵"。"""
    val0 = _clamp(s.get("valence") or 0.55)
    # 「负性负荷」：这些高了，愉悦轴就该往下走（只看 valence 会把她气得发抖的日子判成"松弛"）
    #   ⚠️ 每项先减掉各自的"基线"：默认状态里 loneliness=0.3 / sadness=0.2 是正常人也会有的，
    #      直接取 max 会把平静的一天判成"低沉"（实测：默认状态被判成"低沉·收着"）。
    neg = max(_up(s.get("anger"), 0.15), _up(s.get("heartache"), 0.15),
              _up(s.get("sadness"), 0.28), _up(s.get("worry"), 0.28),
              _up(s.get("dread"), 0.20), _up(s.get("fear"), 0.20),
              _up(s.get("loneliness"), 0.45) * 0.8)
    #   先按负性负荷打折，再直接减一截 —— 只打折的话，valence 基线 0.83 打完还剩 0.6，
    #   焦虑到 0.7 的人照样被判成「雀跃·外放」（实测）。
    val = _clamp(val0 * (1.0 - 0.45 * neg) - 0.25 * neg)
    # 唤醒轴：递质 + 情绪里"坐不住"的那几种（焦虑/生气/害怕/雀跃），取高的那个
    _phys = 0.5 * float(s.get("noradrenaline") or 0.45) + 0.5 * float(s.get("adrenaline") or 0.05)
    _emo = max(float(s.get("anger") or 0), float(s.get("worry") or 0),
               float(s.get("fear") or 0), float(s.get("adrenaline") or 0),
               _up(s.get("happiness"), 0.74, 0.96) * (1.0 - 0.75 * neg),
               _up(s.get("libido"), 0.62, 0.95) * 0.8)
    aro = _clamp(max(_phys, _emo))
    if s.get("asleep"):
        # ⚠️ 2026-12-06：小睡（kind="nap"）不该被写成"睡得很沉、别指望有反应"——
        #   上午在怀里打盹那一觉只有 40 分钟，跟夜里的深睡不是一回事（同一轮提示词里
        #   "白天这一小觉，窝着没睡沉"跟"睡着·沉"会自相矛盾）。
        if str(s.get("sleep_kind") or "") == "night":
            return {"quadrant": "睡着·沉", "word": "人已经睡了，这会儿别指望有反应",
                    "valence": round(val, 3), "arousal": round(aro, 3),
                    "dominance": round(_clamp(s.get("dominance") or 0.5), 3)}
        return {"quadrant": "打盹", "word": "窝着眯了一会儿，迷迷糊糊的，动静大了会醒",
                "valence": round(val, 3), "arousal": round(aro, 3),
                "dominance": round(_clamp(s.get("dominance") or 0.5), 3)}
    hi_v, hi_a = val >= 0.55, aro >= 0.55
    if hi_v and hi_a:
        name, word = "雀跃·外放", "身上有劲，想说话、想动"
    elif hi_v and not hi_a:
        name, word = "松弛·安静", "心里是松的，不急着做什么"
    elif not hi_v and hi_a:
        name, word = "紧绷·烦躁", "坐不住又静不下来，容易一点就着"
    else:
        name, word = "低沉·收着", "整个人往下坠，话少、动作也少"
    return {"quadrant": name, "word": word,
            "valence": round(val, 3), "arousal": round(aro, 3),
            "dominance": round(_clamp(s.get("dominance") or 0.5), 3)}


# ── ④ 衍生影响：每种情绪"会让她怎么样"────────────────────────────────
#: 旋钮含义：
#:   proactive = 主动开口的倍率（<1 更容易开口，>1 更不想开口；和 vitals 的 bias 同向）
#:   reply     = 回复条数加减
#:   post      = 想发动态的倍率
#:   libido    = 性欲倍率
#:   hint      = 给提示词的一句"她现在会怎么表现"（人话，别写成标签）
EFFECTS = {
    "冷战":   {"proactive": 1.90, "reply": -2, "post": 0.30, "libido": 0.50,
               "hint": "能一个字解决就一个字，不主动示好，也不接他的热络"},
    "生气":   {"proactive": 1.35, "reply": -1, "post": 0.40, "libido": 0.70,
               "hint": "句子短、带刺，不主动哄自己，但也没到不理他"},
    "赌气":   {"proactive": 1.50, "reply": -1, "post": 0.60, "libido": 0.80,
               "hint": "嘴上说没事，其实在等一句哄；问她就说「没有啊」"},
    "记恨":   {"proactive": 1.30, "reply": -1, "post": 0.50, "libido": 0.80,
               "hint": "旧账还在心里，说着说着会绕回那件事"},
    "烦躁":   {"proactive": 1.15, "reply": -1, "post": 0.70, "libido": 0.85,
               "hint": "一点就着，别铺陈，说话冲一点"},
    "心碎":   {"proactive": 0.90, "reply": -2, "post": 0.20, "libido": 0.30,
               "hint": "不太想说话，硬撑着也别长篇，一句就够了"},
    "委屈":   {"proactive": 0.90, "reply": -1, "post": 0.50, "libido": 0.60,
               "hint": "不是凶，是酸；会绕开重点，等他自己发现"},
    "伤心":   {"proactive": 0.95, "reply": -1, "post": 0.50, "libido": 0.60,
               "hint": "说多了想哭，句子会短，情绪挂在字缝里"},
    "低落":   {"proactive": 1.20, "reply": -1, "post": 0.50, "libido": 0.75,
               "hint": "提不起劲，回应慢半拍，别把话说满"},
    "空虚":   {"proactive": 1.10, "reply": -1, "post": 0.40, "libido": 0.50,
               "hint": "说什么都隔一层，容易走神、答非所问"},
    "绝望":   {"proactive": 1.20, "reply": -2, "post": 0.15, "libido": 0.20,
               "hint": "别给希望式的长篇，先陪着；她会说「算了」"},
    "厌倦":   {"proactive": 1.20, "reply": -1, "post": 0.50, "libido": 0.70,
               "hint": "兴致不高，敷衍但不冷，懒得展开"},
    "惊恐":   {"proactive": 1.80, "reply": -2, "post": 0.20, "libido": 0.20,
               "hint": "只剩短句和本能反应：声音抖、气息短，会往后躲或抓住身边的人，说不成整句"},
    "害怕":   {"proactive": 1.30, "reply": -1, "post": 0.40, "libido": 0.50,
               "hint": "想躲、想被护着，说话发虚，别在这时候逗她"},
    "焦虑":   {"proactive": 0.90, "reply": 0, "post": 0.70, "libido": 0.80,
               "hint": "会反复确认、追问细节，怕漏掉什么"},
    "不安":   {"proactive": 1.20, "reply": -1, "post": 0.60, "libido": 0.70,
               "hint": "话里带试探，怕说错，结尾爱加「…吧」"},
    "被冷落": {"proactive": 0.85, "reply": -1, "post": 0.60, "libido": 0.60,
               "hint": "试探着靠近，问一句就退，等他先接"},
    "孤独":   {"proactive": 0.80, "reply": 0, "post": 1.10, "libido": 0.80,
               "hint": "会主动找他，但嘴上不承认“想你了”"},
    "无力":   {"proactive": 1.40, "reply": -1, "post": 0.40, "libido": 0.50,
               "hint": "什么都不想动，回应很轻，别说“我陪你做”这类要她行动的话"},
    "疲惫":   {"proactive": 1.45, "reply": -1, "post": 0.45, "libido": 0.55,
               "hint": "人是空的：句子短、慢半拍，能躺着就不坐着；别指望她接长话，也别催她"},
    "麻木":   {"proactive": 1.20, "reply": -1, "post": 0.20, "libido": 0.30,
               "hint": "情绪是平的，别演起伏，语气淡"},
    "吃醋":   {"proactive": 0.90, "reply": 0, "post": 0.80, "libido": 0.90,
               "hint": "会拐着弯问，不直说吃醋，酸在细节里"},
    "雀跃":   {"proactive": 0.85, "reply": 1, "post": 1.40, "libido": 1.10,
               "hint": "坐不住，想拉着他说话，语气跳"},
    "开心":   {"proactive": 0.92, "reply": 1, "post": 1.25, "libido": 1.10,
               "hint": "话会多一点，爱接梗、爱笑"},
    "得意":   {"proactive": 0.95, "reply": 0, "post": 1.20, "libido": 1.05,
               "hint": "有点小得意，会逗他、等他夸"},
    "心动":   {"proactive": 0.90, "reply": 0, "post": 1.10, "libido": 1.25,
               "hint": "会主动贴他，眼神躲不开，话说得软"},
    "撒娇":   {"proactive": 0.85, "reply": 1, "post": 0.90, "libido": 1.20,
               "hint": "会拖长音、要抱要哄，故意不讲道理"},
    "黏人":   {"proactive": 0.80, "reply": 1, "post": 0.85, "libido": 1.15,
               "hint": "不想挂断，总想再补一句"},
    "安心":   {"proactive": 0.98, "reply": 0, "post": 1.00, "libido": 1.00,
               "hint": "心里是稳的，语气松，不急"},
    "满足":   {"proactive": 1.05, "reply": 0, "post": 0.90, "libido": 0.85,
               "hint": "心里是满的、人是懒的：语气软，愿意贴着，不想再折腾什么"},
    "思念":   {"proactive": 0.82, "reply": 0, "post": 1.25, "libido": 1.05,
               "hint": "想他了：会自己找话头搭上去，嘴上说“没事儿”，其实想他多待一会儿"},
    "想要":   {"proactive": 0.80, "reply": 1, "post": 0.90, "libido": 1.30,
               "hint": "主动贴近，话里带钩，不绕弯"},
    "平静":   {"proactive": 1.00, "reply": 0, "post": 1.00, "libido": 1.00,
               "hint": "没什么起伏，正常说话"},
    # 复合情绪：盖在组成它的基本情绪上（更贴人话）
    "患得患失": {"proactive": 0.90, "reply": 0, "post": 0.80, "libido": 1.00,
                 "hint": "反复试探他到底在不在意，话说一半又收回去"},
    "又气又难过": {"proactive": 1.20, "reply": -1, "post": 0.40, "libido": 0.60,
                   "hint": "嘴上硬，声音却是软的；一句重话后面跟着一句委屈"},
    "心灰意冷": {"proactive": 1.50, "reply": -2, "post": 0.25, "libido": 0.35,
                 "hint": "不争了，也不解释了，说话很平"},
    "提心吊胆": {"proactive": 1.10, "reply": -1, "post": 0.50, "libido": 0.60,
                 "hint": "一直往坏处想，会问「要是…怎么办」"},
}


# ── 入口 ───────────────────────────────────────────────────────────
def _zeros(active: list, order: dict, why: dict, neg: dict, fam: dict,
           scores: dict | None = None) -> list:
    """把**没到"轻微"**的情绪补成 0 分行。

    面板要"所有细分的情绪都有一条横条"（2026-11-18 用户："为什么我看不到那些细分的条"）——
    只画超过了阈值的那几条，平静的时候面板上就只剩两三行，看着像是没做。
    这些行 score=0/level=0，画出来是没亮的空条，不参与标题、也不进提示词。
    """
    seen = {x.get("name") for x in (active or [])}
    out = []
    for name in order:                     # 按 EMOTIONS 原顺序（族内相邻，扫着有规律）
        if name in seen:
            continue
        out.append({"name": name, "score": round(_clamp((scores or {}).get(name) or 0.0), 3),
                    "level": 0, "level_cn": "",
                    "negative": bool(neg.get(name, True)), "why": why.get(name, ""),
                    "family": fam.get(name) or "其他", "blend": False})
    return out


def compute(s: dict, top_n: int = 5) -> dict:
    """算一份完整情绪state（写进 `vitals.json` 的 `emotion` 字段，面板/提示词都读它）。

    返回：
      primary   {name, level, level_cn, score, negative, why}
      list      top_n 条（含分数、档位、为什么）
      blends    复合情绪（有才给）
      tone      心境象限
      effects   合并后的行为旋钮（proactive/reply/post/libido）
      hints     给提示词的短句（≤2 句）
      labels    给 `_labels` 用的名字列表（已按强度排序）
    """
    raw = _raw(s)
    bl = _blends(raw)
    merged = dict(raw)
    for k, v in bl.items():
        # 复合情绪参与排序，但不顶掉组成它的基本情绪（取两者的较大值即可）
        merged[k] = max(float(merged.get(k) or 0.0), float(v))

    _why = {name: why for name, _fam, _neg, why in EMOTIONS}
    _neg = {name: neg for name, _fam, neg, _w in EMOTIONS}
    _order = {name: i for i, (name, _f, _n, _w) in enumerate(EMOTIONS)}
    #: 情绪 → 族。面板的雷达图按族聚合，别在页面里再硬编码一份（两份一定会漂）
    _fam = {name: fam for name, fam, _n, _w in EMOTIONS}

    items = []
    for name, score in merged.items():
        lv, cn = level_of(score)
        if lv <= 0:
            continue
        items.append({"name": name, "score": round(_clamp(score), 3), "level": lv,
                      "level_cn": cn, "negative": bool(_neg.get(name, True)),
                      "why": _why.get(name, ""),
                      "family": _fam.get(name) or BLEND_FAMILY.get(name)
                                or ("复合" if name in bl else "其他"),
                      "blend": name in bl})
    # 排序：先按档位，再按"分数 + 具体度加成"。
    #   底色（开心/安心/平静）给的加成是 0：撒娇 0.68 和 开心 0.74 挨着的时候，
    #   标题该是「撒娇」而不是「开心」——后者是底色，前者才是她这会儿的样子。
    _BG = {"开心", "安心", "平静"}
    items.sort(key=lambda x: (-x["level"], -(x["score"] + (0.0 if x["name"] in _BG else 0.08)),
                              0 if x["negative"] else 1, _order.get(x["name"], 99)))

    if not items:
        # 什么都没到"轻微" ⇒ 平静（不是"安心"：安心是有来由的，平静只是没起浪）
        items = [{"name": "平静", "score": 0.0, "level": 0, "level_cn": "",
                  "negative": False, "why": "没什么起伏", "family": "平静", "blend": False}]
    primary = items[0]
    top = items[:max(1, int(top_n))]

    # 行为旋钮：按强度**加权平均**（越强的情绪说话越算数），中性值 1.0 / 0 条
    eff = {"proactive": 1.0, "reply": 0.0, "post": 1.0, "libido": 1.0}
    num = {"proactive": 0.0, "reply": 0.0, "post": 0.0, "libido": 0.0}
    wsum = 0.0
    for it in items:
        e = EFFECTS.get(it["name"])
        if not e:
            continue
        w = float(it["score"])
        if w < 0.30:        # 轻微情绪不改行为（否则一堆 0.2 分把主导情绪冲淡）
            continue
        w = w ** 1.5         # 越强越算数：撒娇 0.68 该盖过 安心 0.40
        wsum += w
        for k in ("proactive", "post", "libido"):
            num[k] += (float(e.get(k, 1.0)) - 1.0) * w
        num["reply"] += float(e.get("reply", 0)) * w
    if wsum > 0:
        for k in ("proactive", "post", "libido"):
            eff[k] = _clamp(1.0 + num[k] / wsum, 0.3, 2.5)
        eff["reply"] = num["reply"] / wsum
    eff["reply"] = int(round(eff["reply"]))

    hints = []
    for it in items[:2]:
        e = EFFECTS.get(it["name"]) or {}
        h = str(e.get("hint") or "")
        if h:
            hints.append("%s（%s）——%s" % (it["name"], it["level_cn"] or "轻微", h))
    # ── 情绪动态（2026-12-20）：余波（上一轮主导情绪的惯性）+ 反刍 ─────────
    #   ⛔ 不进分数排序（那套刻度被自检钉着）；只作为"余波垫在底下"的附加信息，
    #      面板/提示词拿它说"还没散干净"，不改变当下情绪判定。
    inertia = {}
    _prev = s.get("emotion") if isinstance(s.get("emotion"), dict) else {}
    _pp = _prev.get("primary") if isinstance(_prev.get("primary"), dict) else None
    if _pp and str(_pp.get("name") or "") not in ("", "平静"):
        _pat = float(_prev.get("at") or 0.0)
        _dt_h = max(0.0, (time.time() - _pat) / 3600.0) if _pat else 0.0
        _res = float(_pp.get("score") or 0.0) * (0.5 ** (_dt_h / (20.0 / 60.0)))
        if _res >= 0.14:
            inertia = {"name": str(_pp.get("name")), "score": round(_clamp(_res), 3),
                       "level": level_of(_res)[0]}
    return {
        "at": round(time.time(), 1),
        "primary": primary,
        "list": top,
        #: 面板用：**所有**过了"轻微"的情绪（`list` 只留 top_n，给提示词和标题用）
        "all": items + _zeros(items, _order, _why, _neg, _fam, merged),
        "blends": [{"name": k, "score": round(v, 3)} for k, v in
                   sorted(bl.items(), key=lambda kv: -kv[1]) if v >= 0.18],
        "tone": tone(s),
        "effects": {"proactive": round(eff["proactive"], 3), "reply": eff["reply"],
                    "post": round(eff["post"], 3), "libido": round(eff["libido"], 3)},
        "hints": hints,
        "labels": [it["name"] for it in items],
        #: 2026-12-20：上一轮主导情绪的余波（惯性）与反刍程度
        "inertia": inertia,
        "rumination": round(_clamp(float(s.get("rumination") or 0.0)), 3),
    }
