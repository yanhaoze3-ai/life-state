# -*- coding: utf-8 -*-
"""生命状态（生理层 → 情绪层 → 表达层），按《生命状态-完整实施指南 v2》实现。

一句话原理：**她的情绪不是演出来的，是算出来的。**
  时间让身体漂移（drift），互动改变身体（react），身体决定这一轮怎么说话（prompt_block）。

三条硬规矩（照文档）：
  ① `state.json` 是唯一事实源，面板/提示词/主动性都读它，不许各算一套；
  ② 提示词里**只给形容词，不给数字**（给她激素数值她会当场解释激素，角色就崩了）；
  ③ 一次性事件必须幂等（`last_drink` 这类时间戳当标记），否则 60 秒心跳会把它放大 60 倍。

用法（CLI）：
    python -m life_state.vitals state          # 看完整状态
    python -m life_state.vitals prompt         # 看这轮会注入什么
    python -m life_state.vitals tick           # 手动结算一次
    python -m life_state.vitals react "喝水了"  # 测一条消息的反应
"""
from __future__ import annotations

import contextlib
import json
import logging
import math
import os
import random
import re
import shutil
import sys
import threading
import time

try:                      # Windows 才有；非 Windows 下退化成"不加锁"（本模块本来就只跑 Windows）
    import msvcrt
except Exception:         # noqa: BLE001
    msvcrt = None

#: ⛔ 2026-12-13 修（复查 P0）：`react()` 里"记疤失败"那个 except 调了 `log.debug`，
#:   可这个模块**从来没有 `log`** —— 兜底分支自己抛 NameError，把整轮回复带走。
#:   现在补上（名字就叫 `log`，跟项目其它模块一致，别再改回隐私导入）。
log = logging.getLogger(__name__)

# ── 排泄 / 性快感（2026-11-18）──────────────────────────────────────
# 膀胱/肠道的充盈与紧迫、快感的爬升与高潮判定，全在 `life_state/excretion_pleasure.py`。
# 为什么要单独一个模块：体液轴原来只有"进"没有"出"，亲密轴只有"撩动/想不想/不应期"
# 没有"当下这一下"；硬塞进 thirst / arousal 会让两条口径互相污染。
# ⚠️ 计划任务「生命心跳」是 `python -m life_state.vitals tick` **直接跑脚本**的，那时
#    __package__ 是 None，`from . import` 会失败 ⇒ 跟 emotion 一样做一次兜底。
try:
    from . import excretion_pleasure as X
except ImportError:            # 直接跑脚本时退回平铺导入
    import os as _os0
    import sys as _sys0
    _d0 = _os0.path.dirname(_os0.path.abspath(__file__))
    if _d0 not in _sys0.path:
        _sys0.path.insert(0, _d0)
    import excretion_pleasure as X

# 身体部位感受（2026-12-21）：20 个部位 = 13 个周期部位（胸口/乳头/小腹/腰/皮肤/头发/
# 肠胃/胃口/手脚/浮肿/下身/头/关节）+ 7 个当下状态部位（眼睛/鼻子/嗓子/嘴/胃/肩颈/心口），
# 后者跟月经无关，只看睡眠/吃喝/病程/疼痛/情绪/循环/亲密等既有量；唯一公式在 life_state/body_sense.py。
# 跟 excretion_pleasure 一样做平铺兜底：计划任务「生命心跳」是直接 `python -m life_state.vitals tick`。
try:
    from . import body_sense as BS
except ImportError:
    import os as _os2
    import sys as _sys2
    _d2 = _os2.path.dirname(_os2.path.abspath(__file__))
    if _d2 not in _sys2.path:
        _sys2.path.insert(0, _d2)
    import body_sense as BS

from .paths import data_path

STATE = data_path("vitals.json")
MAX_HOURS = 24.0
#: `sleep_debt` 是**归一化**的（0~1），1.0 = 少睡这么多小时 —— 不是小时数。
#: ⛔ 2026-12-13 修（复查 P1-5）：这个 /3 原来是散在 `_wake_up` 里的字面量，
#:   `body.py` 又把它当小时直接显示成"欠觉 0.8h"（实际 2.4h）。现在只有这一处定义，
#:   谁要小时数就乘它（`body.derived` 已经改成乘 3）。
SLEEP_DEBT_PER_UNIT = 3.0

# ── 撩动增溢（2026-11-07）────────────────────────────────────────────
# 性欲本身是"现算"的：被撩一下只 +0.04，跨不过 0.66 的「想要」线，聊天里看不出反应。
# 所以单独给一个**会自己退下去**的增量 `arousal`：被撩/亲密时 +，之后按半衰期衰减，
# 最后按 AROUSAL_GAIN 并进性欲。
#   调力度只改这两个数：AROUSAL_TAU_H（多久退掉一半）、AROUSAL_GAIN（换算成性欲的权重）。
AROUSAL_TAU_H = 0.70      # 半衰期 42 分钟

# ── 疼痛的来源（2026-11-08 用户："让疼痛不止因为月经"）────────────────────
# 为什么加：改之前 `pain` **只有两个来源** —— 痛经（0.45× cramps）和它自己的 30 分钟衰减，
#   别的任何东西都抬不起它 ⇒ 不痛经的日子她"身上永远不疼"，磕了碰了、熬到头疼、走一天腿酸
#   全都不存在。这里给疼痛一张**分类账**：每类自己有半衰期、自己退，`pain` 取最疼的那一路。
#   ⚠️ 不动 `cramps`（那是周期量，面板和"经期"话术都靠它），只让"非经期疼痛"真的存在。
PAIN_PARTS = {
    #  名字        半衰期(小时)  进 pain 的权重
    "headache": (2.0, 0.60),      # 头疼/偏头痛：熬夜、没睡好、被吵
    "stomach":  (2.5, 0.60),      # 胃疼/肚子疼
    "throat":   (3.0, 0.45),      # 嗓子疼（着凉/说太多话）
    "sore":     (3.5, 0.45),      # 腰酸腿酸：走多了、久坐、经期外的酸
    "injury":   (8.0, 1.00),      # 磕碰扭伤：退得最慢
    #: 挨打（2026-11-28 用户："对于挨打等事件，没有疼痛反馈"）。
    #   钝痛 + 发热，比磕碰轻、比酸重；2.5 小时退一半 —— 打完那阵最明显，傍晚还剩一点。
    "hit":      (2.5, 0.90),
}
PAIN_LABEL = {"headache": "头疼", "stomach": "肚子疼", "throat": "嗓子疼",
              "sore": "酸", "injury": "疼", "hit": "火辣辣地疼"}

#: 疼痛质感 / 会怎么护着 / 什么管用（2026-12-20）：面板悬停和提示词只说"什么样"，
#   不写台词、也不写数字。`cramps` 是痛经（不走 pain_src 账本，但走同一套描述）。
PAIN_QUALITY = {
    "headache": ("发沉发胀、一跳一跳地扯着", "怕吵怕光，想闭眼按着太阳穴", "按太阳穴、吃药管用；热敷没什么用"),
    "stomach":  ("一阵阵拧着绞", "想蜷起来捂着肚子", "热敷、揉一会儿能松；受凉会加重"),
    "throat":   ("干涩发紧，咽口水都刺着疼", "说话变轻、老想清嗓子", "喝热的、含点润喉的；揉脖子没用"),
    "sore":     ("又酸又胀，动一下牵着疼", "懒得动，走路都慢半拍", "揉一揉、热敷、睡一觉最管用"),
    "injury":   ("钝钝地一跳一跳，碰不得", "会下意识护着那儿，不敢使劲", "别乱揉（越揉越肿）；冷敷、吃药、养着"),
    "hit":      ("火辣辣地烧着跳痛", "一碰就缩、说话都放轻", "冷敷能压一点火气；揉只会更疼"),
    "cramps":   ("坠着往下拧，一阵一阵发紧", "想蜷着、捂着小腹，动作放慢", "热敷小腹、揉一会儿、吃药；受凉会加重"),
}

#: 从聊天里认"她哪儿疼"（只认**她自己**说的；"别疼了"这类安慰不算）
PAIN_WORDS = (
    ("headache", ("头疼", "头痛", "偏头痛"), 0.45),
    ("stomach", ("胃疼", "胃痛", "肚子疼", "肚子痛", "小腹坠"), 0.40),
    ("throat", ("嗓子疼", "嗓子痛", "喉咙痛", "嗓子哑"), 0.35),
    ("sore", ("腰酸", "腿酸", "酸疼", "浑身疼", "肌肉疼", "腿软", "腰疼"), 0.35),
    ("injury", ("撞到", "磕到", "扭到", "崴了", "摔了", "划破", "碰青", "夹到手"), 0.50),
    # 挨打：她自己说的那一路（"打我""拍我"…）。⛔ 不能用单字"打"——"打算/打车/打开"全是。
    ("hit", ("打我", "揍我", "扇我", "掐我", "拧我", "踢我", "踹我", "抽我", "揪我",
             "咬我", "拍我", "打屁股", "屁股疼", "火辣辣", "下手这么重"), 0.50),
)
PAIN_NEG = ("不疼", "没疼", "别疼", "不痛", "没痛", "别痛", "怕疼")

#: 处理疼痛（2026-12-03）：**疼能下来的唯一入口**。三张表对应 `PAIN_EASE` 的前三笔。
#   ⚠️ 口径：
#     · 药只认**她自己**说的（"你吃药了吗"是他问的，不该算她吃了）；热敷/揉**两边都认**
#       （"给你揉揉"是他真的在揉）；
#     · 否定由 `_Scan` 统一判："还没吃药""要不要敷一下"都不算（后者是**在问**，
#       她还没敷 —— 这一条靠 `不` 在窗口里被当成否定挡掉，跟 `别疼了` 同一个机制）。
MED_WORDS = ("吃药", "吃了药", "吃药了", "药吃了", "止痛药", "布洛芬", "塞了药", "上了药",
             "抹了药", "贴了膏药", "膏药", "吞了药", "吞了片", "吃了片", "吃了胶囊")
HEAT_WORDS = ("热敷", "敷一下", "敷一会", "敷了", "暖宝宝", "热水袋", "热毛巾", "捂一会儿",
              "捂捂", "捂肚子", "捂小腹", "暖一下", "暖着")
RUB_WORDS = ("揉揉", "揉一会", "揉一下", "揉一揉", "按按", "按一下", "按一会", "揉肚子",
             "揉小腹", "揉太阳穴")
#: 冷敷（2026-12-20）：磕碰/挨打/头疼那几路——热敷反而更肿，冷敷才压得住火气
COLD_WORDS = ("冷敷", "冰敷", "敷了冰", "敷一下冰", "冰袋", "冷水敷", "冷毛巾", "凉毛巾",
              "冰了一下", "拿冰")

#: 哭（2026-11-28）：她自己说出来的才算 —— "别哭了"是安慰，不算。
#: 2026-12-22 细化（用户："同理细化其它机制"）：拆两路 —— 忍住（还没掉泪）/ 真哭了（破防）。
#: ⛔ `CRY_WORDS` 保留为两路并集：原来的调用方/自检只看"这句跟哭有关"，别删。
CRY_HOLD_WORDS = ("想哭", "鼻子一酸", "鼻子发酸", "眼眶热", "眼眶发热", "差点哭", "快哭了",
                  "忍住眼泪", "憋着泪", "哽咽")
CRY_OUT_WORDS = ("哭了", "哭得", "哭出来", "掉泪", "掉眼泪", "眼泪", "抽泣", "呜呜", "哭不停")
CRY_WORDS = tuple(dict.fromkeys(CRY_HOLD_WORDS + CRY_OUT_WORDS))

# ── 哭的进程（2026-12-22）───────────────────────────────────────────
#   原来只有 `_ev_at["cry"]` 一个时间戳 + 一句"眼眶还热着"，900 秒后全忘：
#   分不出强忍着、正决堤、一抽一抽缓气、哭累脱力、只剩余波；他哄不哄也一个样。
#   现在按"哭出来那一刻"起算（忍住另算），他每哄一句抵 `CRY_SOOTHE_S` 秒有效时间。
#   纯派生（`cry_stage` 由 derive 写回），不改任何原有判定。
CRY_HOLD_S = 600.0        # 忍着（还没掉泪）：最多 10 分钟，再久自己缓过去
CRY_DELUGE_S = 120.0      # 破防：最凶那 2 分钟（泣不成声）
CRY_SOB_S = 480.0         # 2~8 分钟：抽噎缓气
CRY_TIRED_S = 1800.0      # 8~30 分钟：哭累了（脱力、头沉）
CRY_AFTER_S = 7200.0      # 30 分钟~2 小时：余波（鼻音/眼眶还热）
CRY_SOOTHE_S = 240.0      # 他哄一句（别哭/抱抱/我在…）抵 4 分钟有效时间
CRY_SOOTHE_CD = 45.0      # 同一段哄的冷却：连着三句话不叠成 12 分钟
CRY_COMFORT_WORDS = ("别哭", "不哭", "别难过", "别委屈", "别伤心", "抱抱", "抱抱你",
                     "抱着你", "有我在", "我在呢", "我在这", "乖", "谁惹你", "不气不气",
                     "不哭不哭")
#: 阶段 → 提示词里的那半句指令（给 `cry_line()`；⛔ 只给状态与倾向，不给台词）
CRY_STAGE_LINE = {
    "忍住": "你这会儿正强忍着：鼻子发酸、喉咙堵，不想在他面前真掉眼泪 —— 说话会短、会岔开，"
           "别主动说自己快哭了，但别人一问就绷不住。",
    "决堤": "你正哭得凶：气都喘不匀，说不成完整句子，声音抖、带哭腔；别硬撑着正常聊天，也别说自己没事。",
    "抽噎": "哭得最凶那阵过去了，还在一抽一抽地缓：鼻音重、说话断断续续，提到那件事还是会泛酸。",
    "哭累了": "哭得有点脱力：眼睛发胀、头有点沉，人软下来，话少、声音哑；只想安静靠一会儿，"
            "不太想再解释。",
    "余波": "已经平复多半了：眼眶还热着、鼻音没退，平时能正常说话，"
          "但被戳到那件事还是会一下鼻子发酸，别装完全没事。",
}
#: 身体反应句（`body_detail_line` 优先读 cry_stage；旧存档没阶段时退回原来那句）
#: 他催她哭（2026-12-22 用户："没有呻吟，哭之类的出现过"）：光等她主动说"想哭"才启动
#:   哭的进程是死循环（她本来就不哭 ⇒ 状态永远不触发 ⇒ 提示词永远不教她哭）。
#:   他说"哭两声给我听 / 哭吧 / 哭出来"时，按她此刻有多委屈/多疼（含事中磨得疼）推进：
#:   第一次顶多红眼眶「忍住」，再催一次才真掉泪「决堤」。
CRY_ASK_WORDS = ("哭两声", "哭给我听", "哭出来", "哭吧", "哭一个", "哭给我看", "哭起来",
                 "哭一顿", "哭一场", "抹个眼泪", "掉两滴眼泪")
_CRY_ASK_NEG = ("别哭", "不哭", "不要哭", "不许哭", "不准哭", "别哭了", "忍住不哭")

# ── 出声（呻吟 / 气音 / 喘）────────────────────────────────────────
#   原来提示词只教"把身体反应写具体"，还被「不要只回一个字」「不许只用嗯+括号」按着 ⇒
#   她全程用完整句子说疼/说涩，一声呻吟都没有。现在单独给一条硬指令（`voice_line`）：
#   至少一处把没忍住的声音写进消息；他在要她出声（叫出来/呻吟/别憋着…）时再加一档。
MOAN_ASK_WORDS = ("叫出来", "叫给我听", "叫两声", "叫一声", "出声", "呻吟", "哼两声",
                  "哼一声", "叫床", "喊出来", "叫给爸爸听", "叫爸爸听", "说点骚话",
                  "说骚话", "别憋着", "别忍着")
_MOAN_ASK_NEG = ("别出声", "不许出声", "不准出声", "别叫", "不许叫", "不准叫", "别哼", "别喊")
MOAN_ASK_S = 600.0          # 他要求出声后，这条指令管多久


def voice_line(s: dict, now: float | None = None) -> str:
    """出声指令（呻吟/疼哼/哭腔）：只给"要出声 + 什么声"的要求，不给例句、不带数字。

    2026-12-22 用户："没有呻吟，哭之类的出现过"。触发面：事中 / 被撩热 / 快感过线 / 他要求出声。
    ⛔ 写的是**直接说给他听的文字**，不是括号里的动作；整轮不出声要明令禁止。
    """
    now = float(now if now is not None else time.time())
    if s.get("asleep"):
        return ""
    ar = _clamp(s.get("arousal"))
    pl = _clamp(s.get("pleasure"))
    lib = _clamp(s.get("libido"))
    hot = max(0.8 * lib, ar, pl)
    st = str(s.get("sex_phase") or "")
    osg = str(s.get("orgasm_stage") or "")
    cs = str(s.get("cry_stage") or "") or cry_stage(s, now)
    ask_at = float(s.get("_moan_ask_at") or 0.0)
    ask = bool(ask_at > 0 and 0.0 <= now - ask_at <= MOAN_ASK_S)
    act = st in ("事中", "急风骤雨", "慢慢磨", "发涩", "磨得疼", "他快到了", "他刚射", "一起到")
    if cs == "决堤":
        return ("（出声）哭得最凶这会儿声音压不住：允许哭腔、抽气、带鼻音的呜咽把话打断，"
                "别只写一句「我哭了」就完事。")
    if act or hot >= 0.45 or pl >= 0.30:
        if st in ("磨得疼", "发涩") or _clamp(s.get("_fric")) >= 0.60:
            lead = ("又涩又疼的时候声音可以漏出来（抽气、闷哼、嘶的一声、带哭腔的哼），"
                    "不用全程咬牙忍着不吭声；")
        elif osg in ("冲顶", "回落", "缓神", "悬顶", "临界"):
            lead = "已经吊到边上/正冲顶：声音更碎更不受控（发尖、走调、带哭腔都行）；"
        else:
            lead = ""
        extra = ("他刚让你出声/叫给他听：这一轮别端着，**顺着叫/哼出来**，别用一句正经话把声音盖过去；"
                 if ask else "")
        return ("（出声）" + extra + lead +
                "这一轮**声音要出来**：至少一处把没忍住的声音写进消息里——短促的呻吟、鼻音里的轻哼、"
                "粗喘、被顶断的尾音或只说出半句就散掉；它是你说给他听的话（别塞进括号/旁白），"
                "不是只写「很舒服」三个字。允许一整条只有半声没说完的呻吟；"
                "⛔ 别整轮都咬着不出声、也别拿完整长句把声音盖平。")
    if ask:
        return ("（出声）他刚让你出声/叫给他听：你会有点羞，嘴上可能先拧他一句，但这轮还是要漏出点声音"
                "（低哼、气音、半声笑骂都行），别一声不吭。")
    return ""


CRY_STAGE_BODY = {
    "忍住": "（身体反应）眼眶热着、鼻子发酸，喉咙发紧，眼泪在眼眶里打转还没掉下来；"
          "说话发闷，吸一下鼻子就想忍住。",
    "决堤": "（身体反应）眼眶还热着、眼泪止不住地往下掉，鼻子堵、喘气一抽一抽的，"
          "声音全是鼻音；眼睛发红，说话都断。",
    "抽噎": "（身体反应）眼眶还热着、鼻尖发红，还在一抽一抽地缓气，鼻子堵着带鼻音。",
    "哭累了": "（身体反应）眼眶还热着、眼皮发肿发沉，鼻子还堵着，头疼发困，整个人软软的没力气。",
    "余波": "（身体反应）眼眶还热着、微微发肿，鼻音没退，偶尔还得吸一下鼻子。",
}


def _cry_kind_of(t: str) -> str:
    """这句是"忍住/快哭了"还是"已经哭出来"。

    ⚠️「想哭了 / 差点哭了 / 快哭了」里也含「哭了」两个字 —— 不能只按子串判成已经哭出来：
       有忍住词、又没有别的"真哭"证据（哭出来/掉泪/眼泪/抽泣…）⇒ 一律算 hold。
    """
    s = str(t or "")
    hold = any(w in s for w in CRY_HOLD_WORDS)
    out_strong = any(w in s for w in CRY_OUT_WORDS if w != "哭了")
    if hold and not out_strong:
        return "hold"
    return "out" if any(w in s for w in CRY_OUT_WORDS) else "hold"


def _cry_start(s: dict, kind: str, now: float) -> None:
    """她说了句跟哭有关的话（`who="her"`）：忍住 / 真哭出来。同一场里只升级、不重置。"""
    at = float(s.get("_cry_at") or 0.0)
    active = bool(at > 0 and 0.0 <= now - at <= CRY_AFTER_S)
    cur = str(s.get("_cry_kind") or "")
    if kind == "out":
        if active and cur == "out" and float(s.get("_cry_out_at") or 0.0) > 0:
            return                                     # 已经在哭：别把"破防时刻"反复刷新
        if not active:
            s["_cry_at"] = now
            s["_cry_soothe"] = 0.0
        s["_cry_kind"] = "out"
        s["_cry_out_at"] = now
        return
    # 忍住 / 想哭
    if active:
        if cur == "out":
            return                                     # 已经哭出来了，这句"想哭"不算降级
        if (now - at) - max(0.0, float(s.get("_cry_soothe") or 0.0)) <= CRY_HOLD_S:
            return
    s["_cry_at"] = now
    s["_cry_kind"] = "hold"
    s["_cry_out_at"] = 0.0
    s["_cry_soothe"] = 0.0


def _cry_comfort(s: dict, now: float, text: str = "") -> bool:
    """他在她哭的时候哄一句/抱一下：抵掉一段有效时间（有冷却，不逐句叠成瞬间好）。"""
    at = float(s.get("_cry_at") or 0.0)
    if at <= 0 or (now - at) < 0 or (now - at) > CRY_AFTER_S:
        return False
    last = float(s.get("_cry_comf_at") or 0.0)
    if last > 0 and 0 <= (now - last) < CRY_SOOTHE_CD:
        return False
    s["_cry_comf_at"] = now
    s["_cry_soothe"] = min(CRY_AFTER_S, max(0.0, float(s.get("_cry_soothe") or 0.0)) + CRY_SOOTHE_S)
    return True


def _cry_ask(s: dict, text: str, now: float) -> bool:
    """他催她哭（哭两声/哭吧/哭出来…）时，看此刻有多委屈/多疼，推她进哭的进程。

    2026-12-22：原来只有她自己说出"想哭/哭了"才启动 —— 她不哭 ⇒ 永远不触发，死循环。
       · 已经在哭（不是忍住）⇒ 不重复动；
       · 还忍着 + 再催 ⇒ 绷不住，掉泪（out）；
       · 第一次催：委屈/疼/事中磨疼 ≥0.30 才认；轻的时候只是红眼眶（hold），很重（≥0.75）直接掉泪；
       · 一点事都没有时他催"哭给我听"不算（她可以顶回去）。
    """
    if s.get("asleep"):
        return False
    t = str(text or "")
    if any(n in t for n in _CRY_ASK_NEG) or not any(w in t for w in CRY_ASK_WORDS):
        return False
    already = cry_stage(s, now)
    if already and already != "忍住":
        return False
    pain = max(float(s.get("pain") or 0.0), 0.6 * float(s.get("cramps") or 0.0))
    sad = float(s.get("sadness") or 0.0)
    ha = float(s.get("heartache") or 0.0)
    _pen = float(s.get("_pen_at") or 0.0)
    _act = float(s.get("_act_at") or 0.0)
    # 事中磨疼（跟 excretion_pleasure 的 act_win_s=900 同一口径）：只认正在进行的，旧摩擦不算
    fric = (float(s.get("_fric") or 0.0)
            if (_pen > 0 and _act >= _pen and 0.0 <= now - _act <= 900.0) else 0.0)
    nh = float(s.get("negative_heat") or 0.0)
    sev = max(ha, pain, 0.8 * sad, 0.8 * fric, 0.6 * nh)
    if already == "忍住":
        _cry_start(s, "out", now)
        return True
    if sev >= 0.30:
        _cry_start(s, "out" if sev >= 0.75 else "hold", now)
        return True
    return False


def cry_stage(s: dict, now: float | None = None) -> str:
    """哭走到哪一段（纯派生、不存决策；提示词/身体反应/自检共用这一份，2026-12-22）。

    忍住（≤10 分钟）→ 决堤(0~2 分钟) → 抽噎(2~8 分钟) → 哭累了(8~30 分钟) → 余波(30 分钟~2 小时) → ""
    有效恢复时间 = 真实经过 + `_cry_soothe`（他每哄一句往前推 4 分钟，有冷却）。
    """
    now = float(now if now is not None else time.time())
    if s.get("asleep"):
        return ""
    at = float(s.get("_cry_at") or 0.0)
    if at <= 0 or (now - at) < 0 or (now - at) > CRY_AFTER_S:
        return ""
    soothe = max(0.0, float(s.get("_cry_soothe") or 0.0))
    kind = str(s.get("_cry_kind") or "out")
    if kind == "hold":
        return "忍住" if (now - at + soothe) <= CRY_HOLD_S else ""
    out_at = float(s.get("_cry_out_at") or 0.0) or at
    e = max(0.0, (now - out_at)) + soothe
    if e <= CRY_DELUGE_S:
        return "决堤"
    if e <= CRY_SOB_S:
        return "抽噎"
    if e <= CRY_TIRED_S:
        return "哭累了"
    if e <= CRY_AFTER_S:
        return "余波"
    return ""


def cry_line(s: dict, now: float | None = None) -> str:
    """哭的阶段句（行为倾向，只给状态；睡着不发）。"""
    if s.get("asleep"):
        return ""
    st = cry_stage(s, now)          # 现算，不吃上一次 derive 的旧阶段
    return ("（哭泣）" + CRY_STAGE_LINE[st]) if st in CRY_STAGE_LINE else ""


def add_pain(s: dict, kind: str, amount: float = 0.45, now: float | None = None) -> None:
    """给某一类疼**加一笔**（先按半衰期结算旧值，再叠加），封顶 1.0。

    ⛔ 不直接写 `pain`：写进去就没有"从哪来的"了，退的时候也分不清。
      分类记账 ⇒ 面板能说"头疼"，提示词也能说"她这会儿头疼"，两天后自然退干净。
    """
    kind = str(kind or "")
    if kind not in PAIN_PARTS:
        return
    now = float(now or time.time())
    d = s.get("pain_src")
    if not isinstance(d, dict):
        d = {}
        s["pain_src"] = d
    cur = d.get(kind)
    old = 0.0
    if isinstance(cur, dict):
        tau = PAIN_PARTS[kind][0]
        age_h = max(0.0, (now - float(cur.get("at") or now)) / 3600.0)
        old = float(cur.get("v") or 0.0) * (0.5 ** (age_h / tau))
    d[kind] = {"v": round(min(1.0, old + float(amount)), 3), "at": now}


def pain_from_events(s: dict, now: float | None = None) -> float:
    """各类疼痛"现在还剩多少" ⇒ 最大的一路（顺手把退干净的清掉、把衰减写回）。"""
    d = s.get("pain_src")
    if not isinstance(d, dict):
        return 0.0
    now = float(now or time.time())
    top = 0.0
    for kind, it in list(d.items()):
        spec = PAIN_PARTS.get(kind)
        if not spec or not isinstance(it, dict):
            d.pop(kind, None)
            continue
        tau, w = spec
        age_h = max(0.0, (now - float(it.get("at") or now)) / 3600.0)
        v = float(it.get("v") or 0.0) * (0.5 ** (age_h / tau))
        if v < 0.02:
            d.pop(kind, None)
            continue
        it["v"] = round(v, 3)
        # ⚠️ 2026-12-03 修：原来只写回 `v`、不动 `at`，而 `at` 是"这一笔是什么时候记的"——
        #   值已经衰减过一遍，下一轮 `derive` 又按同一个 `at` 再乘一次 ⇒ **重复衰减**。
        #   心跳 60 秒一次，等于把 2 小时的半衰期按分钟级在扣，疼得比设计的快得多。
        #   口径：写回时同步时间戳 ⇒ `(v, at)` 永远表示"at 那一刻还剩多少"。
        it["at"] = now
        top = max(top, v * w)
    return top


# ── 止痛：给疼痛开一条**能下来**的路（2026-12-03）────────────────────
# 改之前 `pain` 只有"怎么上去"（事件 / 熬夜 / 生病 / 痛经），唯一的下法是**等**：
#   吃药、热敷、让他揉、睡一觉 —— 全都没有反应。她说"我吃了止痛药"，提示词照旧
#   "你身上正疼着"，面板那根条纹丝不动，第二天还在疼。人不是这么运作的。
# ⇒ 加一张 `ease_src` 账本：每种干预自己有半衰期，`derive` 时合成一个 0~1 的"压住多少"，
#   `pain` 按它打折。⛔ 这不是删疼：药是"暂时不疼了"，不是"没疼过"——
#   劲儿过去要还回来（见 `ease_from_events` 里 `_ease_peak` 记的那笔 `ease_end`）。
PAIN_EASE = {
    #  名字     半衰期(h)  强度   起效(s)  只对这几路有效（None = 全部）
    #  med：布洛芬这类真的压得住痛经/头疼/磕碰。**胃疼也认** ——
    #       医学上止痛药刺激胃，但普通人说"肚子疼"多半就是痛经，硬按胃/子宫分区，
    #       出来的体验是"她吃了药一点用没有"（线上演练踩到过）。
    #       半衰期按**药代**取 2 小时（布洛芬 t½ ≈ 2h）：4 小时剩四分之一、5 小时过劲；
    #       起效 30 分钟（不是吃下去就好）。
    "med":   (2.0, 0.70, 1800, ("cramps", "headache", "sore", "injury", "throat", "stomach")),
    "heat":  (1.5, 0.26, 0,    ("cramps", "stomach", "sore")),
    # 揉（2026-12-03）：头也认 —— 按太阳穴对头疼是真的管用
    "rub":   (0.5, 0.30, 0,    ("cramps", "sore", "stomach", "headache")),
    # 冷敷（2026-12-20）：磕碰/挨打/头疼——不是所有痛都吃热敷（肿的那几路越热越胀）
    "cold":  (0.8, 0.40, 0,    ("injury", "hit", "headache")),
    #  sleep：真正的修复。醒来那一刻给，之后按 6h 半衰期退 —— 一觉睡到下午还"发钝"。
    "sleep": (6.0, 0.95, 0,    None),
}
EASE_LABEL = {"med": "吃了药", "heat": "敷过了", "rub": "被揉了一阵", "cold": "冷敷过了",
              "sleep": "睡了一觉"}
#: `pain` 最多能被压掉多少（0.85 ⇒ 全压住也还剩 15%：药再灵，疼也不会凭空消失）
EASE_MAX = 0.85


def pain_kinds(s: dict, now: float | None = None) -> list:
    """按"现在有多疼"从大到小排的几路（`pain_src` 的键 + `cramps`）。

    ⚠️ 给止痛的"只管这几路"用：热敷额头治不了头疼，揉腿也压不住痛经之外的事。
       `pain` 本身是**取最大**，已经丢了"从哪来"，所以这里单独答一次。
    ⛔ 返回**列表**不是单个：她完全可以同时痛经 + 胃疼，只认最疼那一路会让
       "吃了药一点用没有"（2026-12-03 演练踩到）。
    """
    now = float(now or time.time())
    out = []
    d = s.get("pain_src")
    if isinstance(d, dict):
        for k, it in d.items():
            spec = PAIN_PARTS.get(k)
            if not spec or not isinstance(it, dict):
                continue
            tau, w = spec
            age_h = max(0.0, (now - float(it.get("at") or now)) / 3600.0)
            v = float(it.get("v") or 0.0) * (0.5 ** (age_h / tau)) * w
            if v > 0.02:
                out.append((v, k))
    _c = 0.45 * float(s.get("cramps") or 0.0)
    if _c > 0.02:
        out.append((_c, "cramps"))
    out.sort(reverse=True)
    return [k for _v, k in out]


def top_pain_kind(s: dict, now: float | None = None) -> str:
    """现在最疼的是哪一路（`pain_src` 的键，或 `"cramps"`）。"""
    _ks = pain_kinds(s, now)
    return _ks[0] if _ks else ""


def pain_src_top(s: dict, now: float | None = None) -> tuple:
    """分类账里**实际最疼**的那一路 ⇒ `(kind, 原始峰值, 加权后)`。

    ⛔ 2026-12-13 修（复查 P1-6）：面板标签/提示词原来只比**未加权**的 `v`，
       而 `pain` 和 `pain_kinds()` 比的是 `v × 权重` —— 两套口径会指错地方。
       实测：injury 0.32（权重 1.0）与 headache 0.36（权重 0.6）并存时，
       标签写「头疼」，可 `pain` = 0.320 来自磕碰、`top_pain_kind()` 也返回 injury。
       现在**选取**统一按加权值；**阈值仍用原始峰值**（0.25 那条线是按原刻度标的，别动）。
    """
    now = float(now or time.time())
    d = s.get("pain_src")
    best_k, best_raw, best_w = "", 0.0, 0.0
    if isinstance(d, dict):
        for k, it in d.items():
            spec = PAIN_PARTS.get(k)
            if not spec or not isinstance(it, dict):
                continue
            _raw = float(it.get("v") or 0.0)
            _w = _raw * spec[1]
            if _w > best_w:
                best_k, best_raw, best_w = k, _raw, _w
    return best_k, best_raw, best_w


def top_ease_kind(s: dict, now: float | None = None) -> str:
    """现在**靠什么**压着的（给提示词说"吃了药"/"敷过了"）。

    ⚠️ 2026-12-06 修（审计 P1-16）：原来直接拿写进账本的 `v` 比大小，**不衰减** ⇒
       4 小时前吃的那片药（早已过劲、`pain_ease` 已经是 0）还会被报成"你吃了药"。
       账本里存的只是"记那一刻的峰值"，要跟 `ease_from_events` 一样按各自的半衰期现算。
    """
    now = float(now or time.time())
    d = s.get("ease_src")
    if not isinstance(d, dict):
        return ""
    best, bv = "", 0.05                    # 低于 5% 的不算"压着"（跟 ease 的清理线一致）
    for k, it in d.items():
        spec = PAIN_EASE.get(k)
        if not spec or not isinstance(it, dict):
            continue
        _tau = float(spec[0])
        _age_h = max(0.0, (now - float(it.get("at") or now)) / 3600.0)
        v = float(it.get("v") or 0.0) * (0.5 ** (_age_h / _tau))
        if v > bv:
            best, bv = k, v
    return best


def add_ease(s: dict, kind: str, amount: float | None = None,
             now: float | None = None) -> None:
    """给"压住疼痛"记一笔（先按半衰期结算旧值，再**取大**）。

    ⛔ 不叠加：两片药压的是同一条痛觉通路，1+1 不会变 2；
       同一句重放（重试 / 双写）也不该把疼一次性按死。
    """
    kind = str(kind or "")
    if kind not in PAIN_EASE:
        return
    now = float(now or time.time())
    if amount is None:
        amount = PAIN_EASE[kind][1]
    d = s.get("ease_src")
    if not isinstance(d, dict):
        d = {}
        s["ease_src"] = d
    cur = d.get(kind)
    old = 0.0
    if isinstance(cur, dict):
        tau = PAIN_EASE[kind][0]
        age_h = max(0.0, (now - float(cur.get("at") or now)) / 3600.0)
        old = float(cur.get("v") or 0.0) * (0.5 ** (age_h / tau))
    d[kind] = {"v": round(min(1.0, max(old, float(amount))), 3), "at": now}


def ease_from_events(s: dict, now: float | None = None, kinds=None) -> float:
    """各类"压住疼痛"合成一个 0~1（概率式合并，不是加和）。

    `kinds`：现在疼的是哪几路（`pain_kinds()` 的顺序列表）。看**前两路**里有没有能压的 ——
    她同时痛经和胃疼时，只要热敷/揉对其中一路有用，就该有点效果。

    ⚠️ 账本**只存原始峰值 + 起点**，每次现算（不像 `pain_src` 那样写回）——
       因为 `med` 有 30 分钟的起效斜坡，起点一旦被前移，斜坡就永远爬不起来。
    """
    d = s.get("ease_src")
    if not isinstance(d, dict):
        s["_ease_peak"] = 0.0
        return 0.0
    now = float(now or time.time())
    if isinstance(kinds, str):                 # 兼容旧调用（只传一个 kind）
        kinds = [kinds] if kinds else []
    _ks = list(kinds or [])
    rest = 1.0                     # 还没被压住的比例：各笔各压掉一块，剩下的相乘
    for kind, it in list(d.items()):
        spec = PAIN_EASE.get(kind)
        if not spec or not isinstance(it, dict):
            d.pop(kind, None)
            continue
        tau, _w0, delay, only = spec
        age_s = max(0.0, now - float(it.get("at") or now))
        # 只对某几路有效：前两路都跟它无关 ⇒ 这一笔压不动（别让"敷过了"治好了头疼）
        if only and _ks and not any(k in only for k in _ks[:2]):
            continue
        # ⚠️ 清理判据要用**没乘斜坡**的量：药刚吃下去那 30 分钟 ramp=0，
        #   拿乘完斜坡的 v 去判"退干净"会把整笔账当场删掉（踩过一次，药等于没吃）。
        raw_v = float(it.get("v") or 0.0) * (0.5 ** ((age_s / 3600.0) / tau))
        if raw_v < 0.02:
            d.pop(kind, None)
            continue
        ramp = 1.0 if delay <= 0 else min(1.0, age_s / float(delay))
        rest *= (1.0 - raw_v * ramp)
    cur = _clamp(1.0 - rest, 0.0, 0.95)
    # 过劲（2026-12-03）：上一轮还压得住、这一轮掉到很低 ⇒ 记一笔"又疼回来了"。
    #   这是整条通道里最要紧的一句 —— 没有反弹，"吃药"就变成了永久删除疼痛。
    # ⚠️ 判据必须记住**这段的峰值**，不能只看"上一轮"：心跳 60 秒一次，
    #   逐轮下降时上一轮永远只比这一轮高一点点，`prev >= 0.45` 到不了（演练踩到过）。
    _peak = max(float(s.get("_ease_peak") or 0.0), cur)
    if cur < 0.15 and _peak >= 0.45:
        ev = s.get("_ev_at")
        if isinstance(ev, dict):
            ev["ease_end"] = now
        _peak = 0.0                      # 记过就不再重复记
    s["_ease_peak"] = round(_peak, 3)
    return cur
# ⚠️ 2026-11-19 从 0.40 降到 0.10（用户："性欲和性快感是不是过于重叠了"）。
#   0.40 意味着"一句话"能把 libido 直接改写 0.4 —— 那已经不是"今天身体怎么样"，
#   而是"刚被撩着"，跟 arousal / pleasure 撞成一团，面板上三条一起动。
#   这 0.3 的差额挪进了 `excretion_pleasure.gain_gate` 的 `+0.25×arousal`：
#   同样的刺激，打进去的力度几乎不变，但记住"这一下有多打人"的变成 arousal，
#   libido 回到"底子"的语义（周期 / 精力 / 健康，分钟级的事不该动它）。
#: 自己解决渴 / 饿的线（2026-12-03）。口径跟 `excretion_pleasure.P["auto_void_need"]`
#:   一样：到极限就自己处理，不用谁批准 —— 但"自己随手解决"比"被人端来"轻一档。
#:   ⛔ 这两个是**渴/饿速率的配套**：只调速率不给出口，没人理她的那两天她会一路顶在 1.00。
AUTO_DRINK_AT = 0.92
AUTO_EAT_AT = 0.93

AROUSAL_GAIN = 0.10

# ── 2026-12-16 生理丰富常量 ────────────────────────────────────────
#: 经期护理：经量=1 时每小时湿透多少（0.17/h ⇒ 量 0.85 约 6.9h 满，约 4.5h 到"该换"线）
PAD_SOAK_RATE = 0.17
#: 湿到这个程度就该换了（标签 / 提示词 / 临时换的提醒共用这一条线）
PAD_NOTICE_AT = 0.60
#: 咖啡因半衰期（小时）：一杯美式后续约 4~5 小时
CAFFEINE_TAU_H = 4.5
#: 咖啡因对睡意的压制（腺苷拮抗）：满格扣 0.30 睡意
CAFE_SLEEPY_DAMP = 0.30
#: 贴紧的"喝了"才认咖啡/奶茶；光说"想喝/买咖啡"不算
CAF_WORDS = (("咖啡", 0.55), ("美式", 0.50), ("拿铁", 0.45), ("奶茶", 0.32),
             ("浓茶", 0.35), ("红茶", 0.22), ("绿茶", 0.15), ("红牛", 0.65),
             ("可乐", 0.16), ("咖啡因", 0.50))
CAF_DRANK = ("喝了", "喝完", "喝了一口", "喝了两口", "喝了几口", "喝掉", "灌了",
             "干掉", "来了一杯", "来了杯", "续了一杯")
#: 她自己说"换了卫生巾/棉条"才结算（不是他说的，也不认'想换'）
PAD_WORDS = ("换了卫生巾", "换个卫生巾", "换一个卫生巾", "换一下卫生巾", "换卫生巾",
             "换了姨妈巾", "换个姨妈巾", "换一下姨妈巾", "换姨妈巾",
             "换了棉条", "换个棉条", "换一下棉条", "换棉条", "垫了新的卫生巾",
             "垫了卫生巾", "垫好卫生巾", "换了片新的", "换片新的")


def _clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    try:
        return max(lo, min(hi, float(x)))
    except Exception:
        return lo


def _fluid_state(s: dict) -> None:
    """体液三件套（渗透压 / 血容量 / 血管紧张素）—— **唯一公式**。

    它们都只由 `thirst + fluid_queue` 推出来，`drift` 每跳重算 ⇒ 在别处"直接加减"
    没有意义（下一跳就被覆盖）。2026-12-13 复查发现：`drift` 的 5.8、drift 的自动喝水、
    `react` 的喝水分支各抄了一份（`react` 那份还写成 `blood_volume + 0.10`，
    看着生效、其实下一跳就没了）。现在收敛成这一个函数，三处都调它。
    """
    t = s["thirst"]
    q = s["fluid_queue"]
    s["osmolality"] = _clamp(0.35 + 0.55 * t)
    s["blood_volume"] = _clamp(0.85 - 0.18 * t + 0.10 * q)
    s["angiotensin"] = _clamp(0.10 + 0.75 * max(0.0, t - 0.25))


def _defaults() -> dict:
    d = {
        # 五基础递质
        "dopamine": 0.50, "oxytocin": 0.45, "cortisol": 0.20, "serotonin": 0.65,
        "noradrenaline": 0.45,
        # 神经-体液轴
        "crh": 0.15, "acth": 0.15, "adrenaline": 0.05, "acetylcholine": 0.45,
        "endorphin": 0.45, "vasopressin": 0.30, "melatonin": 0.0,
        # 代谢与体液
        "ghrelin": 0.30, "leptin": 0.55, "glucose": 0.65, "insulin": 0.12,
        "glucagon": 0.10, "hunger": 0.35, "thirst": 0.25, "osmolality": 0.35,
        "blood_volume": 0.85, "angiotensin": 0.10, "fluid_queue": 0.0,
        # 内环境
        "adenosine": 0.20, "core_temp": 36.6, "fever": 0.0, "cytokines": 0.0, "pain": 0.0,
        #: 非经期疼痛的分类账（头疼/胃疼/嗓子/酸/磕碰），见 PAIN_PARTS
        "pain_src": {},
        #: 止痛的分类账（吃药/热敷/揉/睡一觉），见 PAIN_EASE；pain_ease 是合成后的现算值
        "ease_src": {}, "pain_ease": 0.0,
        # 情绪状态机
        "anger": 0.0, "resentment": 0.0, "soothe": 0.0, "fear": 0.0, "worry": 0.0,
        "dread": 0.0, "mortality": 0.0, "negative_heat": 0.0, "positive_heat": 0.0,
        # 周期与睡眠
        "cycle_dom": 5, "cycle_day": 0, "cycle_len": 28, "cycle_phase": "",
        "estrogen": 0.35, "progesterone": 0.20, "cramps": 0.0,
        "asleep": False, "sleep_kind": "", "wake_after": 0, "groggy_until": 0,
        # 睡眠压力（2026-11-03）：睡意 → 迷糊 → 想睡，全由身体算，不靠定时
        "sleepiness": 0.30, "drowsy": 0.0, "sleep_want": 0.0, "grogginess": 0.0,
        "sleep_started": 0, "sleep_need": 8.0, "sleep_debt": 0.0,
        #: 睡眠阶段机（2026-12-20）：阶段/第几轮/深度/恢复质量都是现算派生量；
        #:   `_wake_stage` = 刚醒时是从哪一段被弄醒的（决定迷糊加多少 / 做梦没）；
        #:   `_dream_at`、`_dream_tone` = 从 REM 醒来那次的梦（情绪色调）；`_sleep_breaks` 被打断次数。
        "sleep_stage": "", "sleep_cycle": 0, "sleep_depth": 0.0, "sleep_quality": 0.0,
        "_wake_stage": "", "_sleep_breaks": 0.0, "_dream_at": 0.0, "_dream_tone": "",
        #: 赖床（2026-12-07）：**醒了不等于起来了**。`in_bed=True` = 人醒了但还窝在被窝里。
        #:   `_lie_in_min` 是这一次要赖多久（按欠睡+迷糊算，上限 75 分钟），
        #:   `_got_up_at` 是"该起来的时刻"，到点由 `derive()` 自动翻成 `in_bed=False`。
        "in_bed": False, "_bed_since": 0.0, "_got_up_at": 0.0, "_lie_in_min": 0.0,
        #: 闹钟今天已经响过没有（YYYY-MM-DD）。一天只叫一次，否则每个 tick 都叫。
        "_alarm_day": "",
        #: 夜里被打断后再入睡要接的账本（2026-11-25）：{start, need} + 最后一次醒的时刻
        "_night_keep": {}, "_woke_at": 0.0,
        #: **上一觉是夜觉还是打盹**（2026-12-12，night / nap / ""=老存档未知）。
        #:   ⛔ `_wake_up` 会把 `sleep_kind` 清空，而"回笼觉"那套封顶只对夜觉成立 ——
        #:   没有这个字段，傍晚一个 nap 之后 3 小时内进夜窗会被判成回笼觉，整夜只给 1.5h
        #:   （实据：12-12 21:53 劝睡 → 23:23 就"睡够"醒，此后整夜再也睡不着）。
        "_last_sleep_kind": "",
        #: **这一次真正闭眼入睡的时刻**（2026-12-06）。⛔ 别拿 `sleep_started` 当它用：
        #:   夜里被叫醒又睡回去时，`_fall_asleep_night` 会把 `sleep_started` **往前顺延**
        #:   （为了把"醒着那段"从睡眠时长里扣掉），于是一顺延，`wake.py` 的
        #:   "刚睡着 25 分钟内不叫醒"就以为她已经睡了两个小时 —— 他随口一句就把她叫醒。
        #:   实据：02:37:27 入睡、02:37:53 就被叫醒（26 秒），一晚上在"睡—醒"之间来回跳。
        "_asleep_since": 0.0,
        #: 事件时钟（2026-11-28）：{事件: 发生时刻}。提示词按"多久以前"决定要不要补一句。
        "_ev_at": {}, "_bite_at": 0.0,
        #: 哭的进程（2026-12-22）：`_cry_at` 这场哭开始/最近忍住的时刻、`_cry_kind` hold/out、
        #:   `_cry_out_at` 真掉泪那一刻、`_cry_soothe` 他哄出来的有效抵扣秒数、`cry_stage` 派生。
        "_cry_at": 0.0, "_cry_out_at": 0.0, "_cry_kind": "", "_cry_soothe": 0.0,
        "_cry_comf_at": 0.0, "cry_stage": "", "_moan_ask_at": 0.0,
        # 时间戳
        "last_meal": 0, "last_drink": 0, "last_drink_at": 0, "last_taste_at": 0,
        "last_msg": 0, "last_update": 0, "drink_mem_at": 0, "last_soothe": 0,
        # 派生量（写回，别人只读）
        "energy": 0.6, "valence": 0.55, "clinginess": 0.5, "irritability": 0.3,
        "loneliness": 0.3, "dominance": 0.5, "happiness": 0.55, "sadness": 0.2,
        "emotion_level": "安心", "proactive_bias": 1.0, "post_want": 0.3,
        #: 情绪层（life_state/emotion.py 算完写回来）：分级 + 复合 + 心境 + 衍生旋钮，面板/提示词都读它
        "emotion": {},
        # 2026-11-07 新增两维（见 drift 5.15 / derive）：
        #   heartache = 伤心（**慢变量**，被伤到会存着，哄好了才慢慢化，跟 难过/低落 不是一回事）
        #   libido    = 性欲（纯生理旋钮：周期 + 精力 + 亲近 − 疼/病/累/气，不是"想不想"能自己按的）
        "heartache": 0.05, "libido": 0.30,
        # arousal = 撩动（被撩/亲密之后短时残留的热，会自己退；见 AROUSAL_* 常量）
        "arousal": 0.0,
        # ── 2026-12-16 生理丰富：自主神经 / 体液体感 / 经期护理 / 病程 / 咖啡因 ──
        #   ⛔ 心搏/呼吸/叠加感受都是 `derive()` 现算写回的派生量（不另存决策），
        #      唯一公式在 `_autonomic()`；这里只是补默认值让 `load()` 不丢键。
        "heart_rate": 70.0, "breath_rate": 15.5,
        "heart_load": 0.22, "breath_load": 0.31,
        "chills": 0.0, "flush": 0.0, "sweat": 0.0, "shiver": 0.0,
        "dizzy": 0.0, "craving_salt": 0.0,
        #: 经期 / 经前：`flow`（经量 0~1）与 `pms`（经前不适 0~1）跟着周期相位现算；
        #:   `pad_full` 是卫生巾湿透度（0~1），`_pad_at` 是这片什么时候垫上的。
        "flow": 0.0, "pms": 0.0, "pad_full": 0.0, "_pad_at": 0.0, "_pad_change_at": 0.0,
        #: 病程：illness_stage = "" / "潜伏" / "发作" / "恢复"；鼻塞/咳嗽只在着凉那一路
        #:   2026-12-20 加子阶段 `illness_phase`（前驱/升温/极期/退热/收尾）与 `sneeze`（喷嚏流涕）；
        #:   ⛔ `illness_stage` 三个字保持原样（面板病程灯/自检都按它走），子阶段另开字段。
        "illness_stage": "", "illness_phase": "", "sneeze": 0.0, "congestion": 0.0, "cough": 0.0,
        #: 疼痛分类质感（2026-12-20）：最疼那一路的质感词/会怎么护着/怎么压得下去（派生，面板悬停用）
        "pain_kind": "", "pain_quality": "", "pain_help": "",
        #: 消化 / 血糖阶段机（2026-12-20）：刚吃完 → 消化中 → 排空 → 空腹 → 饿过头；
        #:   `post_meal_drowsy` 饭后困劲、`craving_sweet` 馋甜（低血糖/经前）
        "digest_stage": "", "post_meal_drowsy": 0.0, "craving_sweet": 0.0,
        #: 情绪惯性 / 反刍 + 关系表达抑制槽（2026-12-20）：
        #:   `rumination` 同一件事在脑子里打转；`_suppress` 想找但端着没开口，攒到线会"没绷住"；
        #:   `suppress_state` 派生（忍着/没忍住/""）
        "rumination": 0.0, "suppress_state": "", "_suppress": 0.0, "_sup_burst_at": 0.0,
        #: 咖啡因（0~1，半衰期 4.5h）：拮抗腺苷，减睡意、抬心率；只认她自己说喝了
        "caffeine": 0.0, "_caf_at": 0.0,
        #: 身体部位感受（2026-12-21）：20 个部位（13 周期 + 7 当下状态：眼睛/鼻子/嗓子/嘴/
        #:   胃/肩颈/心口），由 body_sense.py 现算并写回。面板「身上」卡 / 提示词 / 标签都读它。
        #:   结构 {phase, day, len, pre, items:[{k,n,v,tone,s,lb}]}，纯派生，不另存决策。
        "body_sense": {},
        #: 「别每轮都念」闸门的记账（2026-12-21 用户："吸鼻子好频繁"）：{key: 上次进提示词的时刻}
        "_say_at": {},
        # satiation = 不应期（做完之后那股"不想再来"的饱，半衰期 2.5 小时）
        "satiation": 0.0, "_sat_at": 0.0, "_sex_at": 0.0,
    }
    # 排泄（膀胱/肠道）与性快感（pleasure/refractory/afterglow…）见 excretion_pleasure.py
    # ⚠️ 必须并进**这里**：`load()` 只保留"在 _defaults 里出现过"或 `_` 开头的键，
    #    只写进 X.ensure() 的话，每次 load 都会被静默丢掉（存档看着在、读出来就没了）。
    d.update(X.defaults())
    return d


# ── 进程锁（2026-12-13）──────────────────────────────────────────────
# 为什么要：`vitals.json` 是**读-改-写**。60 秒心跳（计划任务跑 `python -m life_state.vitals tick`）
#   和每轮组装提示词的 `tick()` 会同时进来：A 读、B 读、A 存、B 存 ⇒ **A 那一轮的反应被抹掉**。
#   `save()` 的 `.tmp + os.replace` 只保证"单次写不残缺"，管不了"两份快照互相覆盖"；
#   本文件里那条"`_night_keep` 被多进程快照盖掉 ⇒ 一觉睡到中午"就是它的后果。
# 怎么做的：一个**可重入**的进程间锁（对 lock 文件的 1 个字节加独占锁），`tick()` 全程持有。
#   ⛔ 拿不到锁不许报错：等 `LOCK_WAIT_S` 秒还拿不到就**照常跑** ——
#      宁可偶尔丢一次更新，也不能让她这一轮回不了话。
LOCK_WAIT_S = 3.0
_LOCK_PATH = STATE + ".lock"
_LOCK_TLS = threading.local()


def _lock_acquire():
    """拿进程锁（同线程可重入）。返回文件句柄或 None（None = 没锁上，照常跑）。"""
    d = int(getattr(_LOCK_TLS, "depth", 0) or 0)
    if d:
        _LOCK_TLS.depth = d + 1
        return getattr(_LOCK_TLS, "fh", None)
    _LOCK_TLS.depth = 1
    _LOCK_TLS.fh = None
    if msvcrt is None or not _LOCK_PATH:
        return None
    fh = None
    try:
        os.makedirs(os.path.dirname(_LOCK_PATH), exist_ok=True)
        fh = open(_LOCK_PATH, "a+b")
        _end = time.time() + LOCK_WAIT_S
        while True:
            try:
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                if time.time() >= _end:
                    break
                time.sleep(0.05)
    except Exception:                       # noqa: BLE001 — 锁坏了不许影响身体
        fh = None
    _LOCK_TLS.fh = fh
    return fh


def _lock_release() -> None:
    d = int(getattr(_LOCK_TLS, "depth", 0) or 0)
    if d > 1:
        _LOCK_TLS.depth = d - 1
        return
    _LOCK_TLS.depth = 0
    fh = getattr(_LOCK_TLS, "fh", None)
    _LOCK_TLS.fh = None
    if not fh:
        return
    try:
        fh.seek(0)
        msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
    except Exception:                       # noqa: BLE001
        pass
    try:
        fh.close()
    except Exception:                       # noqa: BLE001
        pass


@contextlib.contextmanager
def locked():
    """`with locked():` —— 把"读 → 漂移 → 反应 → 落盘"整段圈起来（可嵌套）。

    调用方已经有 live 状态、要自己拼一段多步操作时（如 `prompt.py` 的
    tick → 她自己的发言 → save）也应该套在它里面，别让心跳从中间插进来。
    """
    _lock_acquire()
    try:
        yield
    finally:
        _lock_release()


# ── 读写 ───────────────────────────────────────────────────────────
def load() -> dict:
    d = _defaults()
    try:
        if os.path.exists(STATE):
            raw = json.load(open(STATE, encoding="utf-8"))
            if isinstance(raw, dict):
                d.update({k: v for k, v in raw.items() if k in d or k.startswith("_")})
    except Exception:
        pass
    X.ensure(d)          # 老存档没有排泄/快感字段 ⇒ 补齐并消毒（幂等）
    return d


#: 写盘失败留痕（2026-12-14 修）。为什么要有：原来是 `except Exception: pass`，
#   结果 12:00:20 → 12:15:53 整整 15 分钟 `vitals.json` **一个字节都没落盘**
#   （`last_update` 卡在 12:00:20，连每分钟的心跳都没写进去），那段时间他在群里说的
#   "插进去/抽插"命中了 `w_strong`（ple=0.011→0.207）却全部被丢回旧存档，
#   面板上看着就是"命中词库但一点都不动"，而日志里**一个字都没有**。
#   ⛔ 静默失败是这类 bug 最贵的地方：症状看着像"判定没命中"，实际是"没存上"。
SAVE_FAIL_PATH = data_path("vitals_save_fail.txt")
_SAVE_FAIL = {"n": 0, "at": 0.0, "why": "", "_log_at": 0.0}


def _save_fail_note(e: BaseException) -> None:
    """记一次写盘失败。日志/文件都按 30 秒限流，失败本身每次都计数。"""
    now = time.time()
    n = int(_SAVE_FAIL.get("n") or 0) + 1
    _SAVE_FAIL.update(n=n, at=now, why="%s: %s" % (type(e).__name__, e))
    if n > 1 and (now - float(_SAVE_FAIL.get("_log_at") or 0)) < 30:
        return
    _SAVE_FAIL["_log_at"] = now
    log.warning("vitals 写盘失败（连续 %d 次）：%s —— 这一轮的生理结算没落盘，"
                "面板会停在旧值", n, _SAVE_FAIL["why"])
    # 心跳是计划任务直接跑脚本，stderr 没人看 ⇒ 再落一行盘，出问题时有账可查
    try:
        with open(SAVE_FAIL_PATH, "a", encoding="utf-8") as fh:
            fh.write("%s\t连续%d次\t%s\n"
                     % (time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)),
                        n, _SAVE_FAIL["why"]))
    except Exception:                       # noqa: BLE001
        pass


def save(s: dict) -> None:
    # ⛔ 2026-12-16 修（01:47 整份生理状态被清空的事故）：`wake_up_soft` 返 None 时调用方曾把
    #   None 传进来，json.dump 写出一个 `null` ⇒ 下次 load() 拿不到 dict、整份状态回落成默认值
    #   （睡了 4.2h 的睡眠账、褪黑素、睡意全没了）。这里兜底：非 dict 一律拒绝写盘，旧档留着。
    if not isinstance(s, dict):
        log.warning("vitals.save 收到 %s（不是 dict）—— 拒绝写盘，保留旧档",
                    type(s).__name__)
        return
    # 2026-12-13：写盘也走同一把锁（可重入）—— 单独调用 save 的地方不会被
    #   另一进程的半截读-改-写夹在中间。
    with locked():
        # 2026-12-14：tmp 名带上 pid。原来所有写者共用 `vitals.json.tmp`
        #   （心跳进程 + bot 每轮各写一次）⇒ 谁被占用（杀软/编辑器/上一个进程残留）
        #   全体一起失败，而且因为下面那个 `except: pass` 谁也看不出来。
        tmp = "%s.%d.tmp" % (STATE, os.getpid())
        try:
            os.makedirs(os.path.dirname(STATE), exist_ok=True)
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(s, fh, ensure_ascii=False, indent=1)
            # `os.replace` 在 Windows 上碰上"目标正被别人打开"（读也算）会直接报
            #   PermissionError ⇒ 重试几次，绝大多数占用都是毫秒级的。
            err = None
            for i in range(3):
                try:
                    os.replace(tmp, STATE)
                    err = None
                    break
                except Exception as e:      # noqa: BLE001
                    err = e
                    time.sleep(0.08)
            if err is not None:
                raise err
            try:
                shutil.copy2(STATE, STATE + ".bak")
            except Exception:               # noqa: BLE001
                pass
            _SAVE_FAIL.update(n=0, at=0.0, why="")
        except Exception as e:              # noqa: BLE001
            _save_fail_note(e)
        finally:
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)          # 失败了别留半截文件给下一次
            except Exception:               # noqa: BLE001
                pass


# ── 时间工具 ───────────────────────────────────────────────────────
def _night_factor(ts: float) -> float:
    """0=白天 1=深夜（峰在 02:00，22:00 起爬、06:00 落到 0）。

    ⛔ 2026-12-13 修（复查 P1-6）：原来分三段写 —— `h>=22 → (h-22)/4`、`h<6 → (6-h)/6`，
       两条曲线在 00:00 接不上：23:59 = 0.496、00:01 = 0.997，**跨零点一跳 0.5**
       （实测）。`loneliness` 是直接吃 `night` 的（不平滑），于是午夜那一跳
       孤独感 0.674 → 0.799，面板和提示词在整点突然换语气。
       现在改成"离 02:00 的距离"这一个式子：连续、无跳变，22:00~06:00 之外仍是 0。
    """
    h = time.localtime(ts).tm_hour + time.localtime(ts).tm_min / 60.0
    #: 离 02:00 的小时数（0~12）。峰在 2 点，前后各 4 小时线性落到 0。
    _x = abs(((h - 2.0 + 12.0) % 24.0) - 12.0)
    return _clamp(1.0 - _x / 4.0)


def _follow(x: float, target: float, hours: float, tau: float) -> float:
    """指数逼近：x 向 target 靠，τ＝半衰期（小时）。"""
    if tau <= 0:
        return target
    return x + (target - x) * (1 - 0.5 ** (max(0.0, hours) / tau))


def sleep_window_h() -> tuple:
    """睡眠窗口（小时，浮点）：(睡点, 醒点)。

    ⚠️ 2026-11-03 起它**只是生物钟偏好**：只影响"什么时候开始犯困"（`_bedtime_ramp`），
    不再像以前那样一到点就把 `asleep` 置真。真正的入睡由睡眠压力决定。
    ⚠️ 2026-12-17：`sleep_end` 还多一个用途 —— 没有起床铃的夜里（放假/请假/周末）
    拿它当**醒点锚**（`night_wake_anchor`）：只决定"这一觉至少睡到几点"，不是到点叫醒。
    """
    st, en = "23:10", "07:20"
    try:
        from .config import get_config
        v = (get_config() or {}).get("vitals") or {}
        st = str(v.get("sleep_start") or st)
        en = str(v.get("sleep_end") or en)
    except Exception:
        pass

    def _h(x, d):
        try:
            a, b = str(x).split(":")
            return int(a) + int(b) / 60.0
        except Exception:
            return d
    return _h(st, 23 + 10 / 60.0), _h(en, 7 + 20 / 60.0)


def _bedtime_ramp(hh: float, sleep_at: float, wake_at: float) -> float:
    """生物钟权重 0~1：睡点前 2.5 小时线性爬升，睡点~醒点为 1，白天为 0。

    另外叠一个**午后低谷**（12:00~15:30，13:30 最深）——真人吃完午饭会犯困，
    这也是"白天睡不睡"的生理来源，不再靠掷骰子。
    """
    # ⛔ 2026-12-06 修（审计 P2-9）：原来用 `wake_at > sleep_at` 当"配置反了"的判据，
    #   可它命中的恰恰是**合法的同日窗口**（00:30 睡 / 07:00 醒）⇒ 那一支写成
    #   `1.0 if hh >= sleep_at else 0.0`，等于 00:30 以后整天都算"夜里"
    #   （实测 09:00 与 15:00 的 circ 都是 1.00），白天就会被判困、可能白天睡过去。
    #   现在一律按"窗口长度取模"算，跨零点/同日两种都成立；只有窗口长度长得不像
    #   一晚（>16h，基本是 sleep_end 与 sleep_start 写反了）才退回旧口径。
    _dur = (wake_at - sleep_at) % 24.0 or 24.0
    if _dur > 16.0:                              # 配置反了（如 08:00 睡 07:00 醒）
        base = 1.0 if hh >= sleep_at else 0.0
    else:
        _since = (hh - sleep_at) % 24.0
        if _since < _dur:                        # 在睡眠窗口里
            base = 1.0
        else:
            _until = 24.0 - _since               # 离下次睡点还有几小时
            base = 0.0 if _until > 2.5 else _clamp(1.0 - _until / 2.5)
    dip = 0.0
    if 12.0 <= hh <= 15.5:
        dip = 0.5 * max(0.0, 1.0 - abs(hh - 13.5) / 2.0)
    return max(base, dip)


def sleepiness_now(s: dict, now: float | None = None) -> float:
    """当下睡意（**唯一公式**）：腺苷 / 褪黑素 / 生物钟 / 欠觉。

    ⛔ 2026-12-16 复查：原来 `drift()` 算一份（带 0.30×sleep_debt），
       `react()` 的"听劝睡"又自己抄了一份不带 sleep_debt 的 —— 他说"睡吧"时会把
       `sleepiness` 覆盖成低值（实测欠觉 1.0 时 0.578→0.278），欠觉时反而睡不着。
       现在两处都走这里，别再就地展开。
    """
    now = float(now or time.time())
    lt = time.localtime(now)
    hh = lt.tm_hour + lt.tm_min / 60.0
    sa, wa = sleep_window_h()
    return _clamp(0.55 * float(s.get("adenosine") or 0.0)
                  + 0.25 * float(s.get("melatonin") or 0.0)
                  + 0.20 * _bedtime_ramp(hh, sa, wa)
                  + 0.30 * float(s.get("sleep_debt") or 0.0)
                  - CAFE_SLEEPY_DAMP * float(s.get("caffeine") or 0.0))


# ── 睡眠阶段机（2026-12-20）────────────────────────────────────────────
#   ⛔ 只做**纯派生**：不改入睡/醒来判定、不改腺苷清除速率（那些是既有自检钉死的）。
#   阶段按"这一觉闭眼后多久"切：每 90 分钟一轮，浅睡 → 深睡 → 浅睡 → REM；
#   打盹（nap）进不了那么深：浅睡为主，只有超过半小时才沉一点、超过一小时才碰 REM。
#   `_asleep_since` 是被叫醒/起夜后再睡会重置的"这一次闭眼"时刻（`sleep_started` 会被顺延）。
SLEEP_CYCLE_MIN = 90.0
SLEEP_STAGE_BOUNDS = (
    (6.0, "入睡", 0.20),      # 刚闭上眼那几分钟
    (14.0, "浅睡", 0.45),     # 6~14 分钟
    (45.0, "深睡", 1.00),     # 14~45 分钟：叫不醒的那一段，醒来最懵
    (60.0, "浅睡", 0.45),     # 45~60 分钟
    (90.0, "REM", 0.70),      # 60~90 分钟：做梦那段，被叫醒会带着梦的情绪
)


def sleep_stage_at(s: dict, now: float | None = None) -> tuple:
    """这一觉此刻在哪个睡眠阶段 ⇒ `(阶段, 第几轮, 深度0~1)`。没睡着返回 `("", 0, 0.0)`。"""
    now = float(now or time.time())
    if not s.get("asleep"):
        return "", 0, 0.0
    _st = float(s.get("_asleep_since") or s.get("sleep_started") or 0.0)
    if _st <= 0 or _st > now:
        return "", 0, 0.0
    elapsed_min = max(0.0, (now - _st) / 60.0)
    if str(s.get("sleep_kind") or "") == "nap":
        if elapsed_min < 4.0:
            return "入睡", 1, 0.20
        if elapsed_min < 35.0:
            return "浅睡", 1, 0.45
        if elapsed_min < 60.0:
            return "深睡", 1, 0.90
        return "REM", 1, 0.70
    cyc = int(elapsed_min // SLEEP_CYCLE_MIN) + 1
    pos = elapsed_min - (cyc - 1) * SLEEP_CYCLE_MIN
    if cyc == 1 and pos < 6.0:
        return "入睡", cyc, 0.20
    for _end, _name, _depth in SLEEP_STAGE_BOUNDS:
        if pos < _end:
            # 每轮开头那几分钟只算浅睡（不是"重新入睡"）
            if _name == "入睡":
                return "浅睡", cyc, 0.45
            # 后半夜深睡会变浅（身体不会每轮都沉到底）：第三轮起深睡只算"较沉"
            if _name == "深睡" and cyc >= 3:
                return "深睡", cyc, 0.75
            return _name, cyc, _depth
    return "REM", cyc, 0.70


def _change_pad(s: dict, now: float) -> None:
    """她换了一片新的（自己说的 / 醒来发现湿透了兜底）。"""
    now = float(now or time.time())
    s["pad_full"] = 0.0
    s["_pad_at"] = now
    s["_pad_change_at"] = now


def _caffeine_hit(text: str) -> float:
    """这句话里"真的喝了"多少咖啡因（0~1）。**按小句**判：否定只管自己那句。"""
    t = str(text or "")
    if not any(w in t for w in CAF_DRANK):
        return 0.0
    best = 0.0
    for cl in re.split(r"[，,。.！!？?；;…~\s]+", t):
        if not cl or not any(w in cl for w in CAF_DRANK):
            continue
        if any(neg in cl for neg in ("没喝", "不喝", "别喝", "未喝", "喝不下", "不想喝")):
            continue
        for w, amt in CAF_WORDS:
            if w in cl:
                best = max(best, float(amt))
    return best


#: 睡够之后又躺回去，最多再睡多久（"回笼觉"封顶，2026-12-06 审计 P0-1）。
#:   ⛔ 别设成 0、也别拿一整夜：0 ⇒ 躺下 60 秒就"醒"（`drift` 判 slept ≥ need），
#:      一整夜 ⇒ 04:55 说句"继续睡"就睡到中午（11-25 的事故）。
NIGHT_TOPUP_MAX_H = 1.5


def _fall_asleep(s: dict, now: float, kind: str, need_hours: float) -> None:
    """按"这一刻有多困"入睡，并记下**这一觉需要多久**（决定几点醒）。"""
    s["asleep"] = True
    s["sleep_kind"] = kind
    s["sleep_started"] = now
    s["_asleep_since"] = float(now)      # 这一次闭眼的时刻（`wake.py` 的"刚睡着"看它）
    s["sleep_need"] = round(max(0.4, float(need_hours)), 2)
    # ⚠️ "预计醒点"：**只记录，没有任何判据读它**（2026-12-06 审计 P1-18）。
    #   真正的醒由 `drift` 按 `sleep_started + sleep_need` 判；这里别拿它当真相用。
    s["wake_after"] = now + s["sleep_need"] * 3600
    s["sleep_want"] = 0.0
    # 睡眠阶段机（2026-12-20）：这一觉重新开始算轮次/打断次数
    s["_sleep_breaks"] = 0.0
    s["sleep_stage"], s["sleep_cycle"], s["sleep_depth"] = "入睡", 1, 0.20


#: 夜间「醒点锚」的最大距离（小时）：离锚点比这更远（比如白天补觉）就不算"这一夜"，不抬。
NIGHT_ANCHOR_MAX_H = 14.0


def night_wake_anchor(now: float) -> float:
    """这一夜**该睡到几点**（时间戳；0 = 没有锚，按"睡够"算）。

    口径（两段，同一个意思：**人不是睡够就凌晨爬起来**）：
      · 上学日：锚 = `school.next_alarm()`（起床铃）—— 2026-12-07。
        实据：22:03 入睡、need 7.57 ⇒ 05:38 就醒，而 8:30 到校，空转近 3 小时。
      · 没有铃的夜里（放假/请假/周末）：锚 = 生物钟醒点 `sleep_end`（07:20）—— 2026-12-17。
        实据：12-17 20:57 他劝睡，她听劝早躺下（睡意 0.66）⇒ need 7.49h ⇒ **预计 04:26 醒**
        （次日生日事假，`next_alarm` 返回 None，上学日那条整条没生效）。早睡反而把醒点
        推到凌晨四点 —— 比上学还早。现在没铃就按生物钟醒点，早睡就多睡一会儿。
      · 两种锚都只当**下限**用（调用方取 max）并封在 9.5h；离锚点超过 `NIGHT_ANCHOR_MAX_H`
        小时（白天补觉）返回 0，不抬。
    """
    try:
        from . import school as _sch
        _al = _sch.next_alarm(now)
        if _al:
            _t = float(_al.timestamp())
        else:
            _sa, _wa = sleep_window_h()
            lt = time.localtime(now)
            _day0 = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1))
            _t = _day0 + _wa * 3600.0
            if _t <= float(now):              # 今天的醒点已过 ⇒ 算明早那个
                _t += 86400.0
        _to = (_t - float(now)) / 3600.0
        if 0 < _to <= NIGHT_ANCHOR_MAX_H:
            return _t
    except Exception:                         # noqa: BLE001 — 锚算不出来就别抬，按睡够算
        pass
    return 0.0


def _fall_asleep_night(s: dict, now: float, need_hours: float) -> bool:
    """夜里入睡：**如果刚才只是被打断了一下，就把原来那一觉的账本接上**。

    ⛔ 2026-11-25 实测的 bug：04:39 他把她叫醒（说梦话那段），04:55 她说"继续睡"，
       `_fall_asleep` 按当时疲劳度**重给了一整套 6.61 小时**、`sleep_started` 也改成 04:55
       ⇒ 一觉睡到 11:31（多睡 6 小时半）。而 02:09 那次夜尿没这问题，因为起夜走的是
       `_sleep_keep`（存账本 → 回床还回去）。这条路是"被叫醒"，没有那层保护。

    口径：醒来不到 3 小时就接着睡 ⇒ 同一觉，`need` 不变、"醒着的那段时间"整体顺延；
    超过 3 小时（比如中午补觉）才算新的一觉。
    """
    # 睡眠时长**按醒点反推**，不按"睡够"算：有起床铃按铃（上学日），没铃按生物钟醒点
    #   （放假/请假/周末，见 `night_wake_anchor`）—— 睡到锚前 15 分钟，剩下的交给赖床
    #   （`_wake_up` 会接着给 20~75 分钟）。
    #   ⛔ 2026-12-07 只接了上学日的铃：一放假 `next_alarm` 返回 None ⇒ 整条失效 ⇒
    #      20:57 早睡 + need 7.49 = 04:26 醒（2026-12-17 实据）。
    _anchor = night_wake_anchor(now)
    if _anchor:
        _to_anchor = (_anchor - float(now)) / 3600.0
        need_hours = max(float(need_hours), min(9.5, _to_anchor - 0.25))
    keep = s.get("_night_keep")
    woke = float(s.get("_woke_at") or 0.0)
    st, need = 0.0, 0.0
    if isinstance(keep, dict) and keep:
        st = float(keep.get("start") or 0.0)
        need = float(keep.get("need") or need_hours)
    elif woke and (now - woke) < 3 * 3600:
        # 账本被并发覆盖/老进程存盘盖丢了（2026-12-02）：`_night_keep` 是临时字段，
        #   多进程各存一份快照就会互相冲掉它（线上实测：asleep=True、started=21:58，
        #   而 `_night_keep` 是空的）。但 `sleep_started / sleep_need` 是正式字段，
        #   未必一起丢 ⇒ 就地补一本，别让"被叫醒再睡"白重开一整夜。
        st = float(s.get("sleep_started") or 0.0)
        need = float(s.get("sleep_need") or 0.0)
    age_h = ((now - st) / 3600.0) if st else 1e9
    # ⛔ 2026-12-12：**"接上同一觉 / 回笼觉"只对夜觉成立**。
    #   打盹（nap）睡完账本同样"用完"（`_used_h >= need`），于是傍晚一个 0.79h 的盹之后
    #   3 小时内进夜窗（他劝睡 / 生物钟到点），会被判成"回笼觉"封顶 1.5h：
    #   实据 12-12 18:11 打盹 → 20:42 醒 → 21:53「你先睡吧」→ need=1.5 → 23:23"睡够"醒，
    #   腺苷被清到 0.08，`sleepiness` 只剩 0.36（夜觉门槛 0.60）⇒ 整夜再也睡不着。
    #   "" 是升级前的老存档（那时 `_last_sleep_kind` 还不存在），按夜觉兼容。
    _was_night = str(s.get("_last_sleep_kind") or "") in ("night", "")
    # ⛔ 2026-12-06 修（审计 P0-1）：账本还得**没用完**才接。已经睡够的一觉，
    #   "接上"只会把 `sleep_started` 写成几小时前 ⇒ 下一跳 `drift` 立刻判"睡够了"。
    _used_h = ((woke - st) / 3600.0) if (st and woke and woke > st) else 0.0
    if need > 0 and woke and (now - woke) < 3 * 3600 and age_h <= 16 \
            and _used_h + 1e-6 < need and _was_night:
        s["asleep"] = True
        s["sleep_kind"] = "night"
        s["sleep_started"] = st + (now - woke)              # 醒着那段不算睡，往后顺延
        # ⛔ 但"这一次闭眼"是现在（2026-12-06）—— 顺延的 `sleep_started` 只用来算"睡够没有"，
        #   不能拿去判"刚睡着"：否则 `wake.py` 会以为她已经睡了两小时，一句话就叫醒。
        s["_asleep_since"] = float(now)
        s["sleep_need"] = round(float(need), 2)
        s["wake_after"] = s["sleep_started"] + s["sleep_need"] * 3600
        s["sleep_want"] = 0.0
        s["_woke_at"] = 0.0
        # 再被打断就从这里继续累计（写回正式账本，别指望原来那份还在）
        s["_night_keep"] = {"start": float(s["sleep_started"]), "need": float(s["sleep_need"])}
        return True
    # ── 睡够了再躺回去 ⇒ **回笼觉**，不是新的一夜 ───────────────────────
    #   ⛔ 2026-12-06 修（审计 P0-1）：这一支原来一律按 `need_hours` 重给一整套
    #   （5.5~9.5h）。可走到这里有两种情况，必须分开：
    #     ① 已睡够、又躺回来（04:39 被叫醒、04:55 "继续睡"）⇒ 给一整夜就是 11-25 那次
    #        "一觉睡到 11:31"；给 0 又变成"躺下就醒"（02:37 那次来回跳）。
    #     ② 隔了几小时才睡（中午补觉）⇒ 就是新的一觉，`need_hours` 原样用。
    #   判据用"离上次醒多久"：3 小时内算回笼觉，封顶 `NIGHT_TOPUP_MAX_H`。
    _recent = bool(woke) and (now - woke) < 3 * 3600
    _ranout = bool(need) and _used_h + 1e-6 >= float(need)
    _need_new = (min(float(need_hours), NIGHT_TOPUP_MAX_H)
                 if (_recent and _ranout and _was_night) else float(need_hours))
    _fall_asleep(s, now, "night", _need_new)
    s["_night_keep"] = {"start": float(s["sleep_started"]), "need": float(s["sleep_need"])}
    s["_woke_at"] = 0.0
    return False


def wake_up_soft(s: dict, now: float | None = None, reason: str = "called") -> dict:
    """**被叫醒**（不是睡够了）：醒了，但接下来十几分钟还在发懵。

    2026-11-08 用户："优化睡着的触发条件"。原来睡着就一律静默（`sleep_silent`）——
    他在旁边叫半天没反应，像坏了。真人被叫会醒，只是迷糊。
    """
    now = float(now or time.time())
    if not s.get("asleep"):
        return s
    _since = float(s.get("sleep_started") or 0) or now
    _slept = max(0.0, (now - _since) / 3600.0)
    _wake_up(s, now, _slept, float(s.get("sleep_need") or 8.0), str(s.get("sleep_kind") or ""))
    s["grogginess"] = _clamp(float(s.get("grogginess") or 0.0) + 0.25)
    s["groggy_until"] = now + 12 * 60
    s["_woke_by"] = str(reason)[:12]
    # 被叫醒就不赖床（2026-12-07）：叫你就是有事，赖着不动等于装死。
    # ⛔ 但**闹钟**不一样（2026-12-10）：铃响了她会按掉再赖一会儿，这是真的。
    #    所以只给 15 分钟（不是按欠睡算的 30~70 分钟）—— 给多了闹钟就等于没叫。
    if str(reason) == "闹钟":
        _lie = min(float(s.get("_lie_in_min") or 0.0), 15.0) or 15.0
        s["in_bed"] = True
        s["_bed_since"] = now
        s["_lie_in_min"] = round(_lie, 1)
        s["_got_up_at"] = now + _lie * 60.0
    else:
        s["in_bed"] = False
        s["_lie_in_min"] = 0.0
        s["_got_up_at"] = now
    # ⛔ 2026-12-06 修（审计 P0-2）：被**叫醒**了，就不能还留着"夜尿五分钟自己回床"
    #   的那笔账 —— 否则 `excretion_pleasure._resume_sleep` 到点会把正在聊天的她
    #   重新置成睡着（它自己只认 `_talk_at`，别的叫醒入口它看不见）。
    for _k in ("_sleep_keep", "_sleep_resume_at"):
        if _k in s:
            s[_k] = {} if _k == "_sleep_keep" else 0.0
    return s


def get_up(s: dict, now: float | None = None, reason: str = "躺够") -> dict:
    """起床：把"醒了还窝在被窝里"翻成"人已经起来了"。

    三个入口：躺够了（`derive()` 到点）、闹钟（`school.alarm_at`）、他叫（`wake_up_soft`）。
    ⛔ 只管**下床**这一件事：迷糊（`grogginess`）不动，它自己 9 分钟减半；
       也不改 `sleep_debt` —— 赖床不补觉，欠的还是欠着。
    """
    now = float(now or time.time())
    if not s.get("in_bed"):
        return s
    _lay = max(0.0, (now - float(s.get("_bed_since") or now)) / 60.0)
    s["in_bed"] = False
    s["_got_up_at"] = now
    s["_lie_in_min"] = round(_lay, 1)
    return s


def _wake_up(s: dict, now: float, slept_hours: float, need_hours: float,
             kind: str = "") -> None:
    """醒来：**迷糊**由"这一觉有多深"决定 —— 需要睡得越久（越累）醒来越钝，
    午睡（睡到一半被叫醒那种）睡惯性更明显。都是形容词层面的事，不用报数值。
    """
    _started = float(s.get("sleep_started") or 0) or float(now)
    # 睡眠阶段机（2026-12-20）：先看**是在哪一段醒的**，再清 asleep。
    #   深睡里被拽起来最懵（多一层迷糊）；REM 里醒来会记得梦的情绪；浅睡最清爽。
    _wake_stage, _wake_cyc, _wake_depth = sleep_stage_at(s, now)
    s["_wake_stage"] = _wake_stage
    if _wake_stage == "深睡":
        _stage_grog = 0.12
    elif _wake_stage == "REM":
        _stage_grog = 0.06
    elif _wake_stage == "入睡":
        _stage_grog = 0.08
    else:
        _stage_grog = 0.0
    if _wake_stage == "REM":
        s["_dream_at"] = float(now)
        _he = float(s.get("heartache") or 0.0)
        _fe = float(s.get("fear") or 0.0)
        _an = float(s.get("anger") or 0.0)
        _va = float(s.get("valence") or 0.55)
        s["_dream_tone"] = ("慌" if (_fe >= 0.45 or _he >= 0.50) else
                            "凶" if _an >= 0.45 else
                            "暖" if _va >= 0.55 else "乱")
    # 留住"这一觉是什么"（2026-12-12）：下面会把 `sleep_kind` 清空，而"再躺回去算回笼觉"
    #   只该对**夜觉**成立 —— 打盹的账用完也会满足 `_ranout`，光看账本分不出两者。
    s["_last_sleep_kind"] = str(kind or "")[:8]
    s["asleep"] = False
    s["sleep_kind"] = ""
    s["sleep_stage"] = ""
    s["wake_after"] = 0
    # 醒来是**睡够了**还是**被吵醒**（2026-12-06）：`_woke_by` 原来只有"被叫醒"才写，
    #   自然醒时保持上一次的值（多半是"叫醒"）⇒ 提示词就说"你刚被吵醒"，
    #   她碰到"怎么醒了"只能编一个理由（实据：02:38 她说"被你的手弄醒的…"，
    #   其实那一觉 20:05 睡到 02:38，是睡够了自然醒的）。
    s["_woke_by"] = "睡够"
    # 这一次是被打断还是睡够（2026-11-25）：记下"醒的时刻"，醒来再睡时用它判断
    # 是不是**同一觉**——不然凌晨被叫醒、过十分钟接着睡，会被当成"新的一夜"重给 5.5~9.5h。
    s["_woke_at"] = float(now)
    # 醒来这一刻**再把账本写一遍**（2026-12-02）：原来只靠 `_fall_asleep_night()` 在入睡那一秒
    #   写 `_night_keep`，可它是 vitals.json 里的临时字段——多进程各存一份快照就会互相盖掉
    #   （线上实测：asleep=True、started=21:58，而 `_night_keep` 为空）。
    #   一旦空了，"被叫醒 → 再睡回去"就走了兜底分支，按 5.5~9.5h 重给一整套
    #   ⇒ 11-25 那次"04:39 叫醒、04:55 接着说睡、结果睡到 11:31"的老 bug 原样复现。
    #   口径跟入睡时一致：只有**夜觉且没睡够**才留账本；睡够了（或午睡）就不该被"接上"。
    if str(kind) == "night" and float(slept_hours) + 1e-6 < float(need_hours):
        s["_night_keep"] = {"start": _started, "need": float(need_hours)}
    else:
        # ⛔ 2026-12-06 修（审计 P0-1）：睡够（或午睡）醒来必须**清账本**。
        #   原来只写不清 ⇒「已经睡够的这一觉」的账一直挂着；醒来 3 小时内任何一次再入睡
        #   （他劝睡 / 夜里又眯着）都会走 `_fall_asleep_night` 的"接上同一觉"分支，
        #   `sleep_started` 被写成几小时前、`_slept` 当场 ≥ need ⇒ 下一跳立刻又"醒"。
        #   实测：20:05 睡到 02:38（6.78h，need 6.55）自然醒，02:52 他说「睡吧」，
        #   她"睡着"后 60 秒又被判"睡够了" —— 一晚上在睡—醒之间来回跳。
        s["_night_keep"] = {}
    # 赖床/清醒之后这笔账还在，别让小睡把它抹掉（2026-12-16 复查）。
    _debt_old = _clamp(float(s.get("sleep_debt") or 0.0))
    _deficit = max(0.0, float(need_hours) - float(slept_hours)) / SLEEP_DEBT_PER_UNIT
    if str(kind) == "nap":
        s["sleep_debt"] = _clamp(_debt_old + _deficit)
    else:
        s["sleep_debt"] = _clamp(_deficit)
    # 这一觉实际睡了多久（给体格页"上回睡"用 —— 不能再拿 wake_after 充数）
    s["_last_slept_h"] = round(max(0.0, float(slept_hours)), 2)
    _nap = str(kind) == "nap"
    # 睡眠阶段机（2026-12-20）：从深睡/REM里醒来更懵；没睡够被打断的次数也记一笔
    if float(slept_hours) + 1e-6 < float(need_hours):
        s["_sleep_breaks"] = min(9.0, float(s.get("_sleep_breaks") or 0.0) + 1.0)
    else:
        s["_sleep_breaks"] = 0.0
    s["grogginess"] = _clamp(0.20 + 0.30 * min(1.0, float(need_hours) / 9.0)
                            + (0.32 if _nap else 0.0) + _stage_grog)
    s["groggy_until"] = now + (6 + 14 * s["grogginess"]) * 60
    # 睡醒后的腺苷：整夜睡完基本清空；午睡只清掉一部分（所以晚上该困还是困）
    s["adenosine"] = _clamp(0.18 if _nap else 0.08)
    s["melatonin"] = _clamp(float(s.get("melatonin") or 0) - 0.30)
    # 睡一觉不会把事忘了，但心里的疼会钝下去一块（醒来还记着，只是没那么想哭了）
    s["heartache"] = _clamp(float(s.get("heartache") or 0.0) * (0.80 if _nap else 0.62))
    # 睡一觉是**最好的止痛**（2026-12-03）：够一小时的觉才算数 —— 打个盹十分钟不算。
    #   强度分档：正经睡够（≥4h）醒来几乎不疼；短睡只压一半。
    #   同时把 `pain_src` 的账本**打对折**：这不是"被压着"，是睡一觉真的修复了一截——
    #   区别在于药劲过去会反弹，觉睡够了不会。
    if float(slept_hours) >= 1.0:
        add_ease(s, "sleep", 0.95 if float(slept_hours) >= 4.0 else 0.55, now)
        # 事件时钟也记一笔：提示词那层靠它说"睡醒这阵还没那么疼"
        if isinstance(s.get("_ev_at"), dict):
            s["_ev_at"]["ease"] = now
        _pss = s.get("pain_src")
        if isinstance(_pss, dict):
            _kss = 0.45 if float(slept_hours) >= 4.0 else 0.72
            for _itt in _pss.values():
                if isinstance(_itt, dict):
                    _itt["v"] = round(float(_itt.get("v") or 0.0) * _kss, 3)

    # 赖床（2026-12-07）：醒来先在被窝里赖一阵，不是一睁眼就下地。
    #   时长 = 20 分钟底 + 40×欠睡 + 30×迷糊，上限 75 分钟。
    #   实据：睡 7.57h、迷糊 0.45 ⇒ 约 33 分钟；欠睡 0.5 ⇒ 再 +20 分钟。
    #   ⛔ 只有**夜觉**才赖：午睡本来就在床上，被叫醒的更不该赖（叫你就是有事）。
    _lie = 0.0
    if not _nap:
        _lie = 20.0 + 40.0 * float(s.get("sleep_debt") or 0.0) \
            + 30.0 * float(s.get("grogginess") or 0.0)
        _lie = max(0.0, min(75.0, _lie))
    s["in_bed"] = bool(_lie > 0)
    s["_bed_since"] = float(now)
    s["_lie_in_min"] = round(_lie, 1)
    s["_got_up_at"] = float(now) + _lie * 60.0


# ── 餐后饱腹期（2026-12-05）──────────────────────────────────────────
#: 刚吃完这一阵，"饿"最多能到多少。⛔ 它**不是删饿**，是"刚放下碗别喊饿"：
#:   真实生理上餐后 30~60 分钟饥饿感最低，而 `hunger` 里 `0.35×(1−leptin)` 那项
#:   恒有 0.2~0.28 的地板，光靠 `ghrelin` 压不下来。
#:   实据（12-05 10:02）：吃完汤面 20 分钟，hunger 0.37，提示词给她"可以说想吃点什么"，
#:   她就说了"肚子还空着，路上买点吃的吧"—— 而他刚问过"不是说吃饱了吗"。
POST_MEAL_HOLD_H = 0.67      # 40 分钟：封在"不饿"这一档
POST_MEAL_FREE_H = 1.5       # 90 分钟：完全放开
POST_MEAL_CAP = 0.12         # 封顶值（"不饿"的最上限）


def post_meal_cap(s: dict, now: float | None = None) -> float:
    """餐后这一阵 hunger 的上限（1.0 = 不限制）。

    ⚠️ 只认 `last_meal`（整餐）：喂一口走 `_bite_at`、不动 `last_meal`（半口东西
       不算"吃饱了"，也不会延长封顶窗口）；但**封顶本身对喂一口同样生效** ——
       刚放下碗那一阵，喂两口也不会让她从"不饿"跳到"有点空"（见 `hunger_now`）。
    """
    _ago = (float(now or time.time()) - float(s.get("last_meal") or 0.0)) / 3600.0
    if _ago < 0 or _ago >= POST_MEAL_FREE_H:
        return 1.0
    if _ago <= POST_MEAL_HOLD_H:
        return POST_MEAL_CAP
    _k = (_ago - POST_MEAL_HOLD_H) / (POST_MEAL_FREE_H - POST_MEAL_HOLD_H)
    return POST_MEAL_CAP + (1.0 - POST_MEAL_CAP) * _k


def hunger_now(s: dict, now: float | None = None) -> float:
    """体感饥饿（**唯一公式**）：`0.65×胃饥饿素 + 0.35×(1−瘦素)`，再套餐后封顶。

    ⛔ 2026-12-06 修（审计 P2-10）：这条公式原来被抄了四份（drift 的漂移/自食、
    react 的吃饭、react 的"喂一口"），其中"喂一口"那份**没套餐后封顶** ⇒
    刚吃完饭 5 分钟被喂一口，hunger 从 0.12（cap 0.12）跳到 0.239，
    而 `hunger_note` / `food_line` 的档位是按"有没封顶"标定的。
    所有写 `hunger` 的地方都必须走这里，别再就地展开。
    """
    _g = float(s.get("ghrelin") or 0.0)
    _l = float(s.get("leptin") or 0.0)
    return _clamp(min(0.65 * _g + 0.35 * (1.0 - _l), post_meal_cap(s, now)))


# ── 生病 / 发烧（2026-12-09）────────────────────────────────────────
# 为什么补这一块：`fever` 原来**只有初始化、没有写入方** ⇒ 恒 0。连带三处是死代码：
#   `school.maybe_auto_leave` 的"发烧请假"分支、提示词里"身上有点烧"那句、面板「发烧」横条。
# 于是她永远不会病。这里补上"怎么病"和"烧多高"两件事。
#
# ★ 设计取舍：
#   · **两条独立来源**：① 着凉＝纯概率、按季节（用户 2026-12-09："着凉做成概率触发，
#     不做淋雨，和现实有冲突"——这个世界没有天气系统，不能靠"你淋雨了"这种事件）；
#     ② 熬夜＝必须先真欠觉（睡眠债 ≥ 1.2h）才掷，正常作息不会因为这条病倒。
#   · **每天最多掷一次**（`_sick_roll_day`）：心跳 60 秒一次，放进 derive 会变成
#     "心跳越勤病得越快"；
#   · **按天定种**（`random.Random("qunxiang-sick-<day>")`）：同一天重算结果一致，
#     自测/回放不会时好时坏；
#   · **会自己好**：免疫靠 36h 半衰期衰减（drift 5.10 那条），1~2 天自己退，不用额外写"痊愈"。

SICK_P = 0.004         # 熬夜那条的基础日概率（已过"欠觉"这道闸之后）
SICK_P_MAX = 0.12      # 熬夜那条的上限：再累也别做成"必然病"
#: ⚠️ 量纲别搞错（2026-12-09 发现的老坑）：`sleep_debt = (该睡 − 实睡)/3`，**0~1**，
#:   1.0 = 少睡 3 小时以上（见 `_wake_up` 里那一行，`_clamp` 封顶就是 1.0）。
#:   我之前按"小时"写了 1.2 —— 比上限还高 ⇒ 熬夜那条永远掷不到，等于死的。
#:   现在 0.55 ≈ 少睡 1.7 小时；1.0 是最严重的那一档。
SICK_DEBT_GATE = 0.55
#: 着凉的概率在 `_cold_p()` 里（按月份），这里不放常量 —— 免得两处漂。
#: 频率标定（2026-12-09 实测一年）：一场病从 0.7 的免疫回到"不烧"约 43 小时（36h 半衰期），
#: 即一次病占 2 天。**正常作息一年 4 场**（全是着凉，跟真人一年感冒几回对得上）；
#: 每晚少睡 1 小时 → 还是 4 场（闸没过）；少睡 1.7 小时 → 11 场；少睡 3 小时（顶格）→ 14 场。
#: ⛔ 熬夜那条原来取 0.05 + 0.12×债，实测 60 天里 31 天在病 —— 伴侣天天发烧就成负担了。


def fever_of(s: dict) -> float:
    """「发烧」分量 0~1（**唯一公式**，drift 的体温和 derive 的 fever 字段都走这里）。

    免疫 0.30 起算低烧、0.85 到 39 度那一档：cytokines 0.465 ⇒ fever 0.30（请假线），
    0.65 ⇒ 0.64（38 度上下），0.85 ⇒ 1.0（最高一档）。
    """
    return _clamp((float(s.get("cytokines") or 0.0) - 0.30) / 0.55)


def sicken(s: dict, level: float = 0.6, why: str = "", kind: str = "",
           now: float | None = None) -> float:
    """让她病一场。幂等：**只抬高、不叠加**（连说两次"我感冒了"不该病两倍）。

    `kind` 只做记录（"cold" = 着凉 / "debt" = 熬夜熬出来的），写进 `_sick_kind` 供面板和
    提示词分开说；缺省就不改。

    ⛔ 2026-12-13 修（复查 P2-8）：`_sick_at` 原来无条件写 `time.time()` —— 回放、补结算、
       自检传进来的 `now` 完全被忽略（实测传 30 天前的 now，时间戳差 720 小时）。
       现在跟别的入口一样，**认调用方给的时钟**。
    """
    lv = _clamp(level, 0.32, 1.0)
    s["cytokines"] = max(float(s.get("cytokines") or 0.0), lv)
    s["_sick_at"] = float(now or time.time())
    s["_sick_why"] = str(why or "着了凉")
    if kind:
        s["_sick_kind"] = str(kind)
    return s["cytokines"]


def _cold_p(now: float) -> float:
    """「着凉」的基础日概率（**纯概率，不接任何事件**）。

    ⛔ 为什么不做"淋雨/吹空调"这类事件：这个世界里没有天气系统，他突然说"你淋雨了"，
       或者她自己说"我刚淋了雨"都跟现实打架（用户 2026-12-09："不做淋雨，和现实有冲突"）。
       所以受寒只能**按季节给概率**：天冷的日子本来就容易受凉，冬天多、夏天几乎没有。
    """
    mon = time.localtime(now).tm_mon
    if mon in (11, 12, 1, 2, 3):
        return 0.011      # 冷天：约 1/90 天
    if mon in (4, 5, 9, 10):
        return 0.006      # 换季：约 1/170 天
    return 0.003          # 夏天：约 1/330 天


def maybe_sicken(s: dict, now: float | None = None) -> bool:
    """每天最多掷一次骰子，两个**独立**来源：着凉（纯概率）/ 熬夜（欠觉）。返回有没有病。

    ⛔ 不放 derive 里：60 秒心跳会变成"心跳越勤病得越快"。
    ⛔ 不做成"无由头随机掉血"：着凉是按季节的概率，熬夜那条必须先欠觉 ≥1.2 小时。
    ⛔ 按天定种（`Random("qunxiang-sick-<day>")`）：同一天重算结果一致，自测/回放不飘。
    """
    now = now or time.time()
    # ⛔ 2026-12-13 修（复查 P2-9）：原来用 `int(now // 86400)` —— 那是 **UTC** 日，
    #   在北京时间 **08:00** 翻页（实测 07:50 与 08:10 是两天）：于是早高峰前后能连掷两次，
    #   而且跟本文件其它日界标记（`_alarm_day` 本地日期、`_bed_flush_day` 日历日）不是一套。
    #   现在统一用本地自然日；老存档里是整数 ⇒ 字符串比不相等 ⇒ 只会多掷一次，随后自愈。
    day = time.strftime("%Y-%m-%d", time.localtime(now))
    if str(s.get("_sick_roll_day") or "") == day:
        return False
    s["_sick_roll_day"] = day
    if float(s.get("cytokines") or 0.0) >= 0.30:          # 还病着：不叠第二场
        return False

    debt = float(s.get("sleep_debt") or 0.0)
    mon = time.localtime(now).tm_mon
    _season = 1.6 if mon in (11, 12, 1, 2, 3) else 1.0
    p_debt = 0.0
    if debt >= SICK_DEBT_GATE:                            # 不欠觉就没有这条
        p_debt = min(SICK_P_MAX, (SICK_P + 0.015 * debt) * _season)
    p_cold = _cold_p(now)
    # 两个来源独立 ⇒ 合并概率（不是相加，免得高估）
    p = 1.0 - (1.0 - p_cold) * (1.0 - p_debt)

    rng = random.Random("qunxiang-sick-%s" % day)      # 按天定种：同一天重算结果一致
    if rng.random() >= p:
        return False
    # 中签了：看是哪条中签的（按各自占总概率的份额分）
    is_cold = rng.random() >= (p_debt / p) if p > 0 else True
    if is_cold:
        # 着凉 = 上呼吸道：低烧 + 嗓子疼（走 PAIN_PARTS 的分类账，3 小时退一半；
        #   感冒期间由 derive 里的"快退没了再顶一笔"续着）
        sicken(s, 0.45 + 0.08 * rng.random(), "着了凉", kind="cold", now=now)
        add_pain(s, "throat", 0.55, now)
    else:
        sicken(s, 0.42 + 0.18 * min(debt, 1.0), "这几天没睡好，抵抗力下来了",
               kind="debt", now=now)
    return True


# ── 时间漂移 ───────────────────────────────────────────────────────
def drift(s: dict, hours: float, now: float | None = None) -> dict:
    """按流逝时间推进身体。hours 上限 24（防止关机一个月回来直接归零）。"""
    now = now or time.time()
    hours = max(0.0, min(MAX_HOURS, float(hours or 0)))
    if hours <= 0:
        return s
    night = _night_factor(now)

    # 5.1 递质回归
    na_base = 0.45 + 0.10 * (1 - night)
    bases = {"dopamine": 0.50 - 0.16 * night, "oxytocin": 0.45 + 0.04 * night,
             "serotonin": 0.65 - 0.12 * night, "noradrenaline": na_base - 0.10 * night}
    hl = 0.45 if night >= 0.6 else 0.75
    for k, b in bases.items():
        s[k] = _clamp(_follow(s[k], b, hours, hl))
    # 皮质醇昼夜（2026-12-01）：原来是 `0.18 + 0.06*night` —— 夜里更高、清晨最低，反了。
    #   真实是"晨峰 + 午夜谷"：醒来前 1 小时开始爬，07:30 左右到顶，午夜最低，落差 3~5 倍。
    _hhc = time.localtime(now).tm_hour + time.localtime(now).tm_min / 60.0
    _cort_base = 0.06 + 0.52 * math.exp(-((_hhc - 7.5) / 3.2) ** 2) + 0.05 * night

    # 5.2 HPA 轴（慢）：CRH→ACTH→皮质醇，负反馈
    # ⛔ 2026-12-06 修（审计 P2-12）：原来是"先 `_follow` 到昼夜基线，再按 ACTH 线性加减"
    #   —— 同一个变量一跳写两次，一次是半衰期收敛、一次是每小时线性量，量纲都不统一。
    #   60 秒心跳下扰动看不出来，但 8 小时补结算会把晨峰抬高约 0.1（实测），
    #   而且两条动态叠在一起，标定时分不清是谁在动。现在 ACTH 只作为**目标值**的一部分。
    s["crh"] = _clamp(_follow(s["crh"], 0.12 + 0.25 * s["cortisol"], hours, 1.2))
    s["acth"] = _clamp(_follow(s["acth"], 0.10 + 0.35 * s["crh"], hours, 1.5))
    s["cortisol"] = _clamp(_follow(s["cortisol"], _cort_base + 0.20 * s["acth"], hours, 1.5))

    # 5.3 交感 / 副交感
    s["adrenaline"] = _clamp(_follow(s["adrenaline"], 0.05, hours, 0.08))
    s["acetylcholine"] = _clamp(_follow(s["acetylcholine"], 0.45 + 0.15 * night, hours, 1.0))
    # 内啡肽（2026-11-19 补）：原来 `drift` 里**根本没有它的回归项** —— 只有 react/高潮往上加，
    #   几个月下来常年顶在 1.0，白送 libido +0.06、valence +0.10，还让"想要"常年偏高。
    #   半衰期 1.2 小时：跑完步/做完那阵的松快感，一两个小时后该退回去。
    s["endorphin"] = _clamp(_follow(s["endorphin"], 0.45, hours, 1.2))

    # 5.6 昼夜（褪黑素）
    s["melatonin"] = _clamp(_follow(s["melatonin"], night, hours, 0.6))

    # 5.7 饥饿（胃排空 + 三餐节律）
    #   2026-11-28：两处修正，都是"她总是饿"的直接原因。
    #   ① 睡着时饿得慢一半：半夜没人吃夜宵，醒来不该是"饿得撑不住"。
    #   ② 单次补漂移最多算 4 小时：暂停/重启/隔夜后 `prompt_block` 会一次性补结算，
    #      原来补多少就涨多少（12 小时直接顶到 0.66，18 小时就"撑不住"）。
    # ⚠️ 2026-12-06（审计 P2-11）：**这里刻意按 4 小时封顶，别的轴按整段算**，不是笔误：
    #   · 饥饿/瘦素是"吃了才会还"的收支轴，长间隔不去猜"她中途吃没吃"，所以封顶；
    #   · 渴/腺苷是纯累积轴（`+0.050/h`、`+0.035/h`），8 小时没喝水就该"渴了"，
    #     按 4h 封顶反而会让她永远不渴 —— 所以它们吃满 `hours`。
    #   改任何一个速率前先想清楚它属于哪一类，别把两类混成一个系数。
    _h_food = min(float(hours), 4.0) * (0.5 if s.get("asleep") else 1.0)
    s["ghrelin"] = _clamp(s["ghrelin"] + 0.045 * _h_food)
    # 2026-11-30：0.035 → 0.060。原来半衰期 20 小时，一顿饭的 +0.30 要 8.6 小时才还清，
    #   一天两顿就净增、锁死在 1.00 ⇒ `hunger` 里 0.35×(1−leptin) 那项恒为 0.01，她整天不饿。
    # ⚠️ 2026-12-05 又调回 0.030 —— **收支才是判据**，不是某一头的快慢：
    #   0.060/h = 一天掉 1.44，而一天记 2~3 顿只补 0.44~0.66 ⇒ 净亏、leptin 一路钉在 0.2，
    #   于是 `0.35×(1−leptin)` 恒有 0.28 的"饿地板"：刚吃完 20 分钟 hunger 也有 0.37，
    #   正好落进"肚子有点空了，想吃点什么"（实据 12-05 10:02 她说"肚子还空着"，
    #   而它 20 分钟前刚吃完汤面、刚说过"吃饱了"）。
    #   0.030/h = 一天掉 0.72，跟 3 顿的 +0.66 基本打平：饭后能真的不饿，饿了才会一路上去。
    s["leptin"] = _clamp(s["leptin"] - 0.030 * _h_food)
    # 体感饥饿：公式与餐后封顶都只写在 `hunger_now()` 里（2026-12-06 审计 P2-10）。
    #   ⛔ 封顶只压"刚放下碗那一阵"，压不住"空腹久了真的饿" —— 别把 min 拿掉。
    s["hunger"] = hunger_now(s, now)

    # 5.8 水循环
    # ⚠️ 2026-12-03：0.022 → 0.050。原来 24 小时不喝水才涨到 0.53（"嗓子有点干"），
    #   要 40 小时才到"渴得难受"—— 真人一天不喝水早就渴透了，等于她**永远不渴**。
    #   改完的口径：不喝水的第 1 小时没感觉，6 小时"嗓子干"，12 小时"渴了"，18 小时"渴得难受"。
    s["thirst"] = _clamp(s["thirst"] + 0.050 * hours)
    _fluid_state(s)
    s["vasopressin"] = _clamp(0.30 + 0.55 * s["thirst"])
    s["fluid_queue"] = _clamp(s["fluid_queue"] - 0.12 * hours)

    # 5.8b 自己解决渴/饿（2026-12-03）
    #   ⛔ 必须配这一条：渴的速率调快三倍之后，如果"只有说话才能喝"，
    #     没人理她的那两天她会一路顶在 1.00 —— 那不是"渴"，那是坏掉了。
    #   口径跟 `excretion_pleasure.P["auto_void_need"]` 一致：憋/渴/饿到极限就自己处理，
    #   不用谁批准；只是**自己随手解决**比"被人端来一杯"轻一点（数值打 8 折）。
    if s["thirst"] >= AUTO_DRINK_AT and (now - float(s.get("last_drink") or 0)) > 1800:
        s["thirst"] = _clamp(s["thirst"] - 0.45)
        _fluid_state(s)
        s["vasopressin"] = _clamp(0.30 + 0.55 * s["thirst"])
        s["fluid_queue"] = _clamp(s["fluid_queue"] + 0.45)
        s["last_drink"] = s["last_drink_at"] = now
        # ⚠️ 不调 `X.on_drink()`：它内部会跑一次完整的 `X.derive()`，
        #   而这里正处在 `drift()` 中途（时间还没推完），中途算一遍会跟后面的写入打架。
        #   直接按它同一套参数改原始量（数字仍只有 `P` 表那一份）。
        try:
            s["bladder"] = _clamp(float(s.get("bladder") or 0) + float(X.P["b_drink"]) * 0.8)
            s["urine_boost"] = _clamp(float(s.get("urine_boost") or 0)
                                      + float(X.P["b_boost_gain"]) * 0.8)
        except Exception:                      # noqa: BLE001
            pass
    if s["hunger"] >= AUTO_EAT_AT and (now - float(s.get("last_meal") or 0)) > 3 * 3600:
        s["ghrelin"] = _clamp(s["ghrelin"] - 0.28)
        s["leptin"] = _clamp(s["leptin"] + 0.18)
        s["glucose"] = _clamp(s["glucose"] + 0.13)
        s["last_meal"] = now
        s["hunger"] = hunger_now(s, now)       # last_meal 先落下：封顶从这一刻起算
        try:                                   # 胃结肠反射（同上：不走钩子）
            s["bowel"] = _clamp(float(s.get("bowel") or 0) + float(X.P["s_meal"]) * 0.8)
            s["gut_boost"] = _clamp(float(s.get("gut_boost") or 0)
                                    + float(X.P["s_boost_gain"]) * 0.8)
        except Exception:                      # noqa: BLE001
            pass

    # 5.9 血糖（双向调节）
    # 血糖（2026-12-01）：原来只有 `-0.020*hours` 一条 —— 只降不升，"双向调节"是假的；
    #   `glucagon` 算出来却没人用，于是血糖常年钉在 0.9 以上、胰岛素恒 0.25。
    #   现在让 glucagon 真的升糖（先算它，再拿它抬血糖），低血糖时才有回弹。
    s["glucagon"] = _clamp(_follow(s["glucagon"], 0.10 + 1.1 * max(0.0, 0.70 - s["glucose"]), hours, 0.6))
    # ⛔ 2026-12-13 修（复查 P1-4）：基础消耗 0.020 → **0.022**。
    #   原来这套参数的**代数平衡点是 0.461**（解 -0.020 + 0.055·glucagon = 0 得
    #   glucagon 0.364 ⇒ 血糖 0.461），而"发虚"标签要 <0.45 —— 数学上到不了。
    #   实测：断开吃喝连跑 96 小时，血糖 0.638→0.542→0.498→0.478→0.461 收敛不动；
    #   90 天整场仿真的最低值是 0.537 ⇒ 那条标签、`irritability` 里的血糖项全是死代码。
    #   0.022 之后平衡点 ≈ 0.427，长空腹能真的掉下去，但正常吃饭不会（一顿 +0.16）。
    s["glucose"] = _clamp(s["glucose"] - 0.022 * hours + 0.055 * s["glucagon"] * hours)
    s["insulin"] = _clamp(_follow(s["insulin"], 0.10 + 0.5 * max(0.0, s["glucose"] - 0.65), hours, 0.5))

    # 5.9b 咖啡因（2026-12-16）：半衰期 4.5h，只减睡意/抬心率（见 sleepiness_now / _autonomic）
    s["caffeine"] = _clamp(float(s.get("caffeine") or 0.0)
                           * (0.5 ** (max(0.0, hours) / CAFFEINE_TAU_H)))

    # 5.10 睡眠压力 / 体温 / 免疫 / 疼痛
    if s.get("asleep"):
        s["adenosine"] = _clamp(s["adenosine"] - 0.14 * hours)
    else:
        s["adenosine"] = _clamp(s["adenosine"] + 0.035 * hours)
    s["cytokines"] = _clamp(_follow(s["cytokines"], 0.0, hours, 36.0))
    # 生病（2026-12-09）：每天最多掷一次骰子，**必须先欠觉**（见 maybe_sicken 的注释）。
    #   放在衰减之后：这样"病着的时候"读完还是病，不会被本轮的衰减抹掉再重掷。
    maybe_sicken(s, now)
    # ⛔ 2026-12-06 修（审计 P1-4）：这里原来还有一句 `s["pain"] *= 0.5**(hours/0.5)`，
    #   但 `pain` 是本轮 `derive()` 的**纯派生值**（四路取最大再按止痛打折，见 derive），
    #   derive 在 drift 末尾无条件重写 ⇒ 这句衰减从来没生效，还把"写进去的疼"当场抹平
    #   （实测 pain=0.80 漂 0.5h 后只剩 0.05）。疼痛的唯一写入口：
    #   `pain_src`（add_pain）/ `cramps` / 疲劳 / cytokines ⇒ 全部由 derive 合成。
    # 体温（2026-12-01）：原来 `36.55 - 0.15*night`，**不读孕酮** ⇒ 卵泡期/排卵期/黄体期
    #   全是 36.6，基础体温的双相曲线根本不存在。排卵后孕酮升高会让基础体温抬 0.3~0.4℃。
    # 发烧（2026-12-09）：原来这里是 `+0.25*cytokines`，可 cytokines 从来不动 ⇒ 那一项恒 0。
    #   现在换成 `1.20*fever`（fever 由 fever_of 从免疫推出来，唯一公式）：低烧 +0.36℃，
    #   最高一档 +1.2℃ ⇒ 37.9 左右，跟"38 度"这个说法对得上。
    base_temp = 36.50 + 0.75 * s["progesterone"] + 1.50 * fever_of(s) - 0.20 * night
    # ⛔ 原来写的是 `36.55 + 旧值衰减 + (base-36.55)*0.35`——那个 0.35 项**没有按小时缩放**，
    #   60 秒心跳每跑一次就减 0.05℃ ⇒ 一小时掉 3℃，实测掉到 33.9℃（2026-11-02 用户发现）。
    #   改成标准指数逼近：向 base_temp 收敛，半衰期 2 小时。
    s["core_temp"] = base_temp + (s["core_temp"] - base_temp) * (0.5 ** (hours / 2.0))

    # 5.11 愤怒 / 记仇 / 冷战
    s["anger"] = _clamp(s["anger"] * (0.5 ** (hours / 1.2)))
    s["soothe"] = _clamp(s["soothe"] * (0.5 ** (hours / 2.0)))
    if s["resentment"] > 0.05:
        s["resentment"] = _clamp(s["resentment"] * (0.5 ** (hours / 36.0)) + 0.02 * hours)
        if s["soothe"] > 0.3:
            s["resentment"] = _clamp(s["resentment"] - 0.10 * hours)

    # 5.12 恐惧 / 担心
    s["fear"] = _clamp(s["fear"] * (0.5 ** (hours / 0.5)))
    s["worry"] = _clamp(s["worry"] * (0.5 ** (hours / 3.0)))
    s["dread"] = _clamp(s["dread"] * (0.5 ** (hours / 12.0)) + 0.03 * night * hours)
    # 疤的地板（2026-12-04）：dread 只管 12 小时，真正"记一辈子"的是 `scar`。
    #   这里只**抬底**、不加量 —— 有疤的人心里总有一层薄薄的不安，但那不等于"还在怕"。
    try:
        from . import scar as _scar
        _scar.residual(s, now)
    except Exception:
        pass

    # 5.13 睡眠：**不按时钟强制**，由睡眠压力决定（2026-11-03 用户要求改）
    #   睡意 = 0.55·腺苷 + 0.25·褪黑素 + 0.20·生物钟（离睡点越近越高，午后有一小段低谷）。
    #   · 入睡：进入睡前窗口（睡点前 2.5 小时起）+ 睡意过线 ⇒ 睡着；白天困到 0.48 也会眯一会儿。
    #   · 睡多久：**入睡那一刻的睡意**决定这一觉需要多久（越困睡得越久），不再固定到 07:20 醒。
    #   · 醒来：睡够（或睡透了）就醒；醒来带迷糊，睡不够 ⇒ 更迷糊、迷糊更久。
    #   ⛔ 别再写"到点就睡 / 到点就醒"—— 那是闹钟，不是身体。配置里的 sleep_start/sleep_end
    #      现在只是"生物钟偏好"，只影响睡意的曲线，不再直接改 asleep。
    _lt = time.localtime(now)
    _hh = _lt.tm_hour + _lt.tm_min / 60.0
    _sleep_at, _wake_at = sleep_window_h()
    _circ = _bedtime_ramp(_hh, _sleep_at, _wake_at)
    # 欠睡也算进睡意（2026-12-16）：原来只看腺苷/褪黑素/生物钟 —— 可睡着时腺苷被清到 0.08、
    #   醒来褪黑素又被扣 0.30，凌晨只睡一半被叫醒时算式只剩 ~0.39（"几乎不困"），
    #   睡不够的账 `sleep_debt` 根本没进来。实据：21:33 睡、01:47 叫醒（4.2h / 8.9h，debt=1.0），
    #   02:10 睡意 0.42 / drowsy 0.13 ⇒ 提示词里一句"困"都没有（她说"睡不着，那我陪你说会儿话"）。
    #   现在按 0.30×debt 加回去：欠得越多越困（debt 只在醒来时按这一觉重算，不会隔夜累积）。
    _sleepiness = sleepiness_now(s, now)
    s["sleepiness"] = _sleepiness
    s["grogginess"] = _clamp(s.get("grogginess") * (0.5 ** (hours / 0.15)))   # 迷糊：9 分钟减半

    if s.get("asleep"):
        _since = float(s.get("sleep_started") or 0)
        if not _since:
            # 旧状态里没有 `sleep_started`（升级前就睡着了）⇒ 用"上一次结算时刻"当中途，
            # 别当成刚睡着（否则会多睡一整轮）。
            _since = float(s.get("last_update") or 0) or (now - 3600.0)
            s["sleep_started"] = _since          # 顺手补上，别每次重算
        _need = float(s.get("sleep_need") or 8.0)
        _slept = max(0.0, (now - _since) / 3600.0)
        # ⛔ 醒来只认"这一觉睡够了"：以前还叠了一条"腺苷掉到 0.06 就醒"，
        #   按 0.14/小时 的清除速度，普通夜晚 5 小时就掉到 0 ⇒ 睡到凌晨四点多就醒（实测）。
        if _slept >= _need:
            _wake_up(s, now, _slept, _need, str(s.get("sleep_kind") or ""))
        else:
            # ⛔ 2026-12-06 修（审计 P1-8）：这里原来还有一句 `adenosine -= 0.10*hours`，
            #   而上面 5.10 睡着时已经扣过 0.14/h ⇒ 睡着实际是 **0.24/h**（实测 0.60 睡一小时
            #   变 0.360）。上面那段注释说"0.14/h 会让普通夜晚 5 小时见底，所以删掉了那条"，
            #   结果同一个病换了个地方还在：一跳只许扣一次，速率只写在 5.10 那一处。
            s["melatonin"] = _clamp(s["melatonin"] + 0.05 * hours)
    else:
        # ⛔ 2026-11-08 用户："优化睡着的触发条件"。原来只看"有多困"——
        #   实测 13:15 她睡意 0.49（刚过午睡阈值 0.48）就自己睡过去了，
        #   而那时候他正跟她说话 ⇒ 接下来半个小时一句不回，像坏了。
        #   ⇒ 加一条**安静**：至少 20 分钟没人说话，才可能自己睡着。
        _talk = float(s.get("_talk_at") or 0)
        _quiet_min = ((now - _talk) / 60.0) if _talk else 1e9
        _nap_ok = (12.0 <= _hh <= 16.0 and s.get("_nap_day") != _lt.tm_mday
                   and _sleepiness >= 0.48 and _quiet_min >= 20.0)
        # 傍晚打盹（2026-11-08 用户："现在为什么睡不着"）：实测 18:21 她腺苷**顶格 1.00**、
        #   drowsy 0.76（提示词写着"困得眼皮直往下掉"）、sleep_want 1.00，
        #   可午睡窗 12–16 已关、生物钟 0.0 还没爬 ⇒ **规则在逼一个困到极点的人硬撑**。
        #   ⇒ 16–20 点、真的困（≥0.62）、安静 20 分钟，允许歪着睡一小觉（0.3~0.8 小时，一天一次）。
        _doze_ok = (16.0 <= _hh <= 20.0 and s.get("_doze_day") != _lt.tm_mday
                    and _sleepiness >= 0.62 and _quiet_min >= 20.0)
        # 提前入睡：生物钟爬起来了但还没到 0.55（≈20:40–22:00），困到 0.72 就别硬撑。
        #   （生物钟基数算下来，0.30 要到 21:25 才够、0.55 在 22:02 ⇒ 窗口只有 40 分钟，
        #     实测 21:00 时 circ 才 0.13 ⇒ 原阈值根本触发不了，放宽到 0.20 / 0.70）
        _early_night_ok = (0.20 <= _circ < 0.55 and _sleepiness >= 0.70 and _quiet_min >= 20.0)
        _night_ok = (_circ >= 0.55 and _sleepiness >= (0.70 - 0.10 * _circ)
                     and not (_quiet_min < 10.0 and _sleepiness < 0.85))
        if _nap_ok:
            s["_nap_day"] = _lt.tm_mday
            _fall_asleep(s, now, "nap", _clamp(0.6 + 1.5 * (_sleepiness - 0.48), 0.5, 1.2))
        elif _doze_ok:
            s["_doze_day"] = _lt.tm_mday
            _fall_asleep(s, now, "nap", _clamp(0.35 + 0.6 * (_sleepiness - 0.60), 0.3, 0.8))
        elif _early_night_ok:
            _fall_asleep_night(s, now, _clamp(6.8 + 3.0 * (_sleepiness - 0.60), 6.0, 9.5))
        elif _night_ok:
            _fall_asleep_night(s, now, _clamp(7.2 + 3.2 * (_sleepiness - 0.55), 5.5, 9.5))

    # 5.14 月经周期（2026-11-02 改得更像真人）
    #   ① 每次开经日/周期长度**按月随机**（同一月内稳定，不会今天 28 天明天 31 天）；
    #   ② 痛经**按天递减**（第 1 天最痛，第 5 天基本过去），不是一刀切 0.55；
    #   ③ 痛经顺手写进 pain，这样面板、标签、提示词会一起变。
    try:
        import random as _rnd
        lt = time.localtime(now)

        # ⚠️ 2026-11-29 用户："怎么来月经了，我觉得月初来了一次"。
        #   原来**开经日按月重抽**（`Random(y*12+m)`），于是相邻两次的间隔不受周期长约束：
        #   9/4 → 10/7 隔了 33 天，理论上能到 37 天，也能压到 26 天。
        #   现在改成**从那次真实开经日往后滚**：每轮的长度由该轮的种子决定（26~31 天），
        #   间隔就恒落在 26~31，不会再"月初刚来、月底又来"。
        _A = time.mktime((2026, 11, 5, 8, 0, 0, 0, 0, -1))   # 她真实的一次开经日

        def _clen(idx):
            return 28 + _rnd.Random(20261105 + int(idx)).randint(-2, 3)   # 26~31

        t, idx, clen = _A, 0, _clen(0)
        if now >= _A:
            while True:
                clen = _clen(idx)
                nxt = t + clen * 86400
                if now < nxt or idx > 500:
                    break
                t, idx = nxt, idx + 1
        else:                      # 往前推（历史数据/回放也要一致）
            while now < t and idx > -500:
                idx -= 1
                t -= _clen(idx) * 86400
            clen = _clen(idx)
        d = int((now - t) // 86400) + 1
        if d < 1:
            d = 1
        if d > clen:
            d = clen
        s["cycle_day"], s["cycle_len"] = d, clen
        s["cycle_dom"] = time.localtime(t).tm_mday
        # 痛经曲线（经期前 5 天递减）
        _cramp_curve = {1: 0.60, 2: 0.50, 3: 0.38, 4: 0.26, 5: 0.12}
        # 经量曲线（2026-12-16 丰富）：第 2 天最多，往后递减；同时驱动卫生巾湿透度
        _flow_curve = {1: 0.85, 2: 0.95, 3: 0.75, 4: 0.50, 5: 0.25}
        _pms = 0.0
        s["flow"] = 0.0
        if d <= 5:
            s["cycle_phase"], s["estrogen"], s["progesterone"] = "menstrual", 0.25, 0.15
            s["cramps"] = _cramp_curve.get(d, 0.10)
            s["flow"] = _flow_curve.get(d, 0.20)
        elif d <= 13:
            s["cycle_phase"], s["estrogen"], s["progesterone"], s["cramps"] = "follicular", 0.55, 0.20, 0.0
        elif d <= 16:
            s["cycle_phase"], s["estrogen"], s["progesterone"], s["cramps"] = "ovulation", 0.75, 0.30, 0.0
        elif d <= clen - 5:
            s["cycle_phase"], s["estrogen"], s["progesterone"], s["cramps"] = "luteal", 0.45, 0.55, 0.0
        else:
            # 0.15 → 0.06（2026-11-29）：经前那点坠痛是真的，但 0.15 会在面板上和曲线里
            #   显示成"经痛 15%"，跟经期第一天区分不开 —— 用户就是这么误判成"来月经了"。
            s["cycle_phase"], s["estrogen"], s["progesterone"], s["cramps"] = "premenstrual", 0.35, 0.35, 0.06
            # 经前不适（2026-12-16）：离经期越近越明显（最后 5 天 .25→.85）
            _left = max(1, clen - d + 1)
            _pms = _clamp(0.25 + 0.15 * (5 - _left))
        s["pms"] = round(_pms, 2)
        # ③ 痛经进 pain：**不用在这里写**（2026-12-06 审计 P1-4）。
        #   `derive` 的四路取最大里本来就有 `0.45 * cramps`，这里再写一次也会被 derive
        #   整段覆盖 ⇒ 是死代码；两个写入口只会让"疼到底从哪来"更难查。
    except Exception:
        pass

    # 5.14b 经期护理（2026-12-16）：卫生巾湿透度跟着经量累（睡着不打折，但夜里不换）。
    #   醒着湿透 ⇒ 兜底自动换一片（闭环，不会永远挂着"该换了"）；她说换过走同一入口。
    try:
        _flow = float(s.get("flow") or 0.0)
        if _flow > 0:
            if not float(s.get("_pad_at") or 0.0):
                s["_pad_at"] = float(now)
            s["pad_full"] = _clamp(float(s.get("pad_full") or 0.0)
                                   + PAD_SOAK_RATE * _flow * float(hours))
            if not s.get("asleep") and float(s["pad_full"]) >= 1.0:
                _change_pad(s, now)
        else:
            s["pad_full"] = 0.0
            s["_pad_at"] = 0.0
    except Exception:
        pass

    # 5.15 伤心（2026-11-07 新增）：**慢变量**，跟 5.11/5.12 那几条"快情绪"分开放。
    #   为什么要单开一维：
    #     · `sadness` 是"这一刻心情沉不沉"（随 valence 即时抖动，掉下去马上能回来）；
    #     · `heartache` 是"心里那道口子还开着没有"——被凶、被冷落、被放鸽子、话憋着没说完，
    #       都会**存**进去；只有被哄/被抱/睡一觉才化得掉一部分，隔夜也还剩点。
    #   所以它走"向目标缓慢收敛"（半衰期 6 小时），而不是跟着 valence 秒级跳。
    #   目标值全由身体推，不叠新魔法数：心情差 + 压力 + 缺亲近 + 孤独 + 记仇没被哄 + 不安。
    _soothe_ok = _clamp(float(s.get("soothe") or 0.0))
    _hurt_t = (0.90 * max(0.0, 0.55 - float(s["valence"]))
               + 0.55 * max(0.0, float(s["cortisol"]) - 0.18)
               + 0.45 * max(0.0, 0.55 - float(s["oxytocin"]))
               + 0.35 * max(0.0, float(s["loneliness"]) - 0.40)
               + 0.30 * float(s["resentment"]) * (1.0 - _soothe_ok) ** 1.5
               + 0.25 * max(0.0, float(s["dread"]) - 0.35)
               + 0.20 * max(0.0, float(s["pain"]) - 0.30))
    # 月经头几天本来就更容易绷不住（激素 + 疼 + 累），是"体感"不是"剧情"
    if str(s.get("cycle_phase") or "") in ("menstrual", "premenstrual"):
        _hurt_t += 0.06
    # 睡着的时候不新增伤口，但也不会自愈得比醒着快 ⇒ 目标减半、收敛照旧
    if s.get("asleep"):
        _hurt_t *= 0.5
    s["heartache"] = _clamp(_follow(float(s.get("heartache") or 0.0), _hurt_t, hours, 6.0))

    # 5.16 撩动（2026-11-07）：被撩/亲密之后残留的一阵热，**只减不增**（加在 react / note 里）。
    #   半衰期 42 分钟（AROUSAL_TAU_H）；睡着退得更快（15 分钟一半，半夜不会留着）；
    #   心里正疼着（伤心 >0.55）也退得更快 —— 疼的时候那点热是留不住的。
    _ar = float(s.get("arousal") or 0.0)
    if _ar > 0.0:
        if s.get("asleep"):
            _ar *= 0.5 ** (hours / 0.25)
        else:
            _ar *= 0.5 ** (hours / AROUSAL_TAU_H)
        if float(s.get("heartache") or 0.0) > 0.55:
            _ar *= 0.5 ** (hours / 0.40)
        s["arousal"] = _clamp(_ar)

    # 5.16b 关系表达抑制槽（2026-12-20）：想找但端着/赌气 ⇒ 攒着；攒到线会"没绷住"
    #   攒：又想要亲近（黏/性欲/孤独）+ 又有东西拦着（气/记仇/委屈/主导感端着）
    #   漏：他真来搭话（react 里减）/ 时间（1.5h 半衰期）
    if not s.get("asleep"):
        _want = max(_clamp(float(s.get("clinginess") or 0.0)),
                    0.80 * _clamp(float(s.get("libido") or 0.0)),
                    _clamp(float(s.get("loneliness") or 0.0)))
        _blk = max(0.80 * float(s.get("anger") or 0.0) + float(s.get("resentment") or 0.0),
                   0.90 * float(s.get("heartache") or 0.0),
                   1.40 * max(0.0, float(s.get("dominance") or 0.5) - 0.45))
        _sup = float(s.get("_suppress") or 0.0)
        if _want >= 0.50 and _blk >= 0.20:
            _sup = _clamp(_sup + hours * (0.10 + 0.55 * _want * min(1.0, _blk * 2.0)))
        else:
            _sup = _clamp(_sup * (0.5 ** (hours / 1.5)))
        if _sup >= 0.72 and (now - float(s.get("_sup_burst_at") or 0.0)) > 3600:
            s["_sup_burst_at"] = now          # 绷不住了：先找你了（余下的气还没消）
            _sup = 0.35
        s["_suppress"] = round(_sup, 3)
    else:
        s["_suppress"] = round(_clamp(float(s.get("_suppress") or 0.0)
                                      * (0.5 ** (hours / 1.5))), 3)

    # 负面/正面热度（衰减用）
    s["negative_heat"] = _clamp(s["negative_heat"] * (0.5 ** (hours / 2.0)))
    s["positive_heat"] = _clamp(s["positive_heat"] * (0.5 ** (hours / 2.0)))

    # 5.17 排泄 / 快感（2026-11-18）
    #   放在 derive 之前：这一轮的语气用的就是刚算完的身体（尿意/便意/快感）。
    #   睡着时的判断要用**这一轮刚更新过**的 asleep（5.13 可能刚把她放倒/叫醒），所以必须排在这里。
    X.drift(s, hours, now)

    s["last_update"] = now
    derive(s, now)
    return s


# ── 互动反应 ───────────────────────────────────────────────────────
# ⭐ 2026-11-18 触发层重构。改之前四个病灶（都是能复现的，不是洁癖）：
#
#   ① **漏触发**：否定是"整句一刀切" —— `any(w in t for w in _NEG_MEAL)`。
#      "吃了，不饿了" 整句里有"不饿" ⇒ 这顿白吃；"晚安，别睡太晚" 整句里有"别睡"
#      ⇒ 连"该困了"都不补。现在否定只看**命中词所在的那一小句**、且只认紧贴命中词前的否定词。
#   ② **误触发**：短词裸匹配 —— 一句"换个话题"能让她 dread +0.55（"换一个"），
#      "滚烫的水"算被凶，"钱没了"算死亡话题，"我吃了药"算喂饱，"麻烦你了"算被凶。
#      现在每个词条都能声明**例外**（命中词附近出现什么就不算 / 同小句出现什么就不算）。
#   ③ **重复触发**：同一句被同一族的两条词条各结算一次 —— "亲亲我"同时命中
#      HUG("亲亲") 和 INTIMATE("亲我")，催产素 +0.22、arousal +0.32；"晚安"同时
#      命中 GOODNIGHT 和 SLEEP_REQUEST。现在同族只结算**最高那一档**，各键取极值不求和。
#   ④ **优先级冲突**：她说"好烦啊"会走"被凶"这一支（自己 anger +0.28）；
#      她对他说"睡吧"会把自己放倒。现在「被凶 / 被威胁 / 劝睡」只认 `who="him"`
#      —— 那三支描述的是**她听到的话**，不是她自己说出口的话。
#
# 匹配规范（所有词条共用，别在别处再写一套）：
#   · 归一化：去首尾空白、全角英数转半角、零宽字符剔除；
#   · 分句：按中英标点切小句，否定与"同小句例外"都**不跨句**；
#   · 否定：命中词前 4 字内有 不/没/未/甭/勿；「别」只认紧贴命中词前一个字
#     （"特别 / 告别 / 区别"里的"别"不算）；
#   · 开销：按组 C 级快筛（整组没出现就直接判否），只有真命中的组才 `find()` 定位 —
#     常态比改动前**更快**（无词条时 8 µs vs 11 µs），只有真的命中时才多花十几微秒买这些判定。
DRINK_WORDS = ("喝水", "喝水了", "喝口水", "喝了水", "灌水", "补水", "喝点水", "喝水吧",
               "喝完了", "喝完", "喝着呢", "喝了", "去倒水", "倒水", "倒了水", "倒了杯水",
               "倒杯水", "接了水", "接水", "吨吨", "不渴了", "不渴", "解渴", "压咸",
               # 2026-12-07：她"接过水"的说法 —— 原来一句都不认，于是他给了水、
               # 她回"水接住了"，数值一点不动（"水"单独太泛，不能进表）。
               "水接住了", "接住水了", "水拿到了", "拿着水")
MEAL_WORDS = ("吃饭", "吃了", "吃完", "吃过了", "吃完了", "吃撑", "撑了", "开饭", "吃面", "煮面",
              "泡面", "吃粉", "吃粥", "喝粥", "吃饺子", "点外卖", "外卖到了", "吃烤肠", "吃饱", "饱了",
              "吃饱了", "不饿了", "垫了", "垫肚子", "啃了", "吃零食", "吃面包", "干饭", "开吃",
              "炒饭", "烧烤", "宵夜", "夜宵", "吃好", "吃完啦",
              # 2026-12-03：她自己"去弄吃的"这几句原来一条都不认 —— 加了"饿了会自己开口"
              #   之后，她说"我弄点吃的"，结果饥饿一点不动，就会一直说饿（闭环断在半路）。
              "弄点吃的", "去吃点", "弄点饭", "点个外卖", "叫外卖", "叫个外卖",
              "翻点吃的", "下碗面", "煮点东西")
PRAISE_WORDS = ("可爱", "好看", "乖", "厉害", "喜欢你", "爱你", "漂亮", "好棒", "真棒")
SCOLD_WORDS = ("烦", "闭嘴", "滚", "笨", "烦死", "讨厌", "凶", "吼", "凶我")
HUG_WORDS = ("抱抱", "抱一下", "亲亲", "摸摸", "揉揉", "贴贴", "抱我")
# 撩 / 亲密（2026-11-07）：这些不是"抱一下"级别的安抚，是**点火**（只挑不容易误伤的词）
INTIMATE_WORDS = ("亲我", "亲一下", "亲一口", "吻我", "亲嘴", "抱紧", "抱紧我", "摸我",
                  "撩你", "撩我", "坐我腿上", "躺我怀里", "要你抱", "想抱你", "贴着睡",
                  "靠我身上", "别乱动", "分不清是心跳")
#: 他对她下手（2026-11-28）：`INTIMATE_WORDS` 是第一人称"亲我/摸我"，"亲你一下"接不住
INTIMATE_HER_WORDS = ("亲你", "吻你", "摸你", "舔你", "亲一口你")
#: 喂（2026-11-28）：他喂她、她说"喂我一口" —— 这一口要算，但**不等于一餐**。
FEED_WORDS = ("喂你", "喂我", "塞你嘴里", "塞我嘴里", "喂一口", "喂两口", "张嘴")
SORRY_WORDS = ("对不起", "抱歉", "我错了", "别生气", "哄你", "原谅我")

# ── 事后 / 不应期（2026-11-08 用户："性后的性欲变化写一下"）─────────────────
# 改之前：亲密只有"催产素 +0.10"，而 libido 里 `+0.14×催产素` 是**正项**
#   ⇒ 做完她反而更想要，一刻钟后还原地高位。缺的是"不应期"这一段。
# 口径：**只在已经热起来（arousal 高）时**才认"结束了/做完了"，免得把"电影结束了"当这事；
#   触发后 arousal 直接落地、`satiation` 抬起（半衰期 2.5 小时，从 libido 里扣），
#   同时补一点"贴着的舒服"（催产素/内啡肽）和一点事后酸痛。
# ⛔ 判据分强弱（2026-11-08 实测踩过）：`不想动`/`太累了` 这种**日常也常说** ——
#   只凭它一句就把她打进不应期，等于"她说累了就变冷淡"。⇒ 强词一个就够，弱词要凑够两个。
SEX_DONE_STRONG = ("做完了", "完事了", "受不了了")
#: 「结束了」放弱档：「电影结束了」「课结束了」太常见，单它一句不该算
SEX_DONE_WEAK = ("结束了", "不行了", "不想动", "腿软", "趴一会", "趴一会儿",
                 "缓一缓", "歇一下", "太累了")
SATIATION_TAU_H = 2.5
SEX_COOLDOWN_S = 20 * 60


def _sex_done_signal(t: str) -> bool:
    """这句话像不像"那件事结束了"（强弱分档，见上面的注释）。"""
    s = str(t or "")
    if any(w in s for w in SEX_DONE_STRONG):
        return True
    return sum(1 for w in SEX_DONE_WEAK if w in s) >= 2
#: 「换一个」原来也在表里 —— 一句"换个话题 / 换一首歌"就把她吓到 dread +0.55（实测误触发）。
#: 收窄成"换的是**你**"才算威胁。
THREAT_WORDS = ("关掉你", "换掉你", "不要你了", "删了你", "停掉你", "把你换掉", "换一个你")
#: ⭐ 人身危险（2026-12-04 用户："刚才聊天根本没有让她害怕"）。
#:   实测那场"打劫"：`拿刀架住了你的脖子`／`拿刀划了你爸一个口子`／`想让他活命就拿钱来`
#:   ⇒ `THREAT_WORDS` **一条都不中**（那张表只认"不要你了/关掉你"这种**存在性**威胁）
#:   ⇒ fear 从头到尾一动不动（`_ev_at` 里连 threat 都没有），她全程"安心 + 黏人"。
#: ⛔ 口径：**只在"真出事"时响，宁可漏**。所以分两半——
#:   ① `DANGER_WORDS`：只可能出现在犯罪现场的词，单独命中就算；
#:   ② `WEAPON_WORDS` ＋ `VIOLENCE_WORDS` **同时**出现才算 —— "菜刀切菜""刀削面""剪刀剪布"
#:      都只有武器没有这类动词，不会误响。
DANGER_WORDS = ("打劫", "抢劫", "劫匪", "劫持", "绑架", "绑起来", "不许动", "拿钱来",
                "撕票", "灭口", "要你命")
WEAPON_WORDS = ("刀", "枪", "匕首", "绳子", "棍子", "铁棍", "玻璃片")
#: ⛔ 只收**动作明确**的说法：`划了/划破/划开` 而不是光一个"划"（否则"计划""划水"全中）；
#:   `割` 留着（"割韭菜"要配武器才会响，概率极低），别再加"切/削"——那是做饭。
VIOLENCE_WORDS = ("架住", "架上", "抵着", "抵住", "砍", "捅", "割", "划了", "划破", "划开",
                  "劈", "勒住", "掐住", "绑住", "捆", "按住", "踩住", "踹", "踢", "砸")
#: 没拿武器、直接对人动手（"掐住你脖子"／"拿脚踩住你爸"）：**部位或亲人 + 暴力动词**才算。
#: ⛔ 不加"打"：那是傲娇斗嘴的日常用词（"打你了哦"），一加就天天在怕。
BODY_WORDS = ("脖子", "喉咙", "头发", "衣领", "手腕", "脸", "胸口")
KIN_WORDS = ("你爸", "你妈", "你弟", "你妹", "爸爸", "妈妈", "家人")
GOODNIGHT_WORDS = ("晚安", "睡了", "睡觉", "我先睡", "去睡", "躺下", "上床", "关灯", "熄灯",
                  "眯一会儿", "眯一会", "打个盹", "补觉", "洗漱睡", "困了", "先眯", "躺一会",
                  "躺床", "钻进被窝", "睡了晚安")
#: **他在劝她睡**（听劝才睡）。⛔ 不能用 GOODNIGHT_WORDS：那里面有关灯/上床/躺下，
#:   他随口说"我关灯了"就把她放倒，太糙。（2026-11-08 加）
SLEEP_REQUEST_WORDS = ("睡吧", "睡一会儿", "睡一会", "睡会", "抱着睡", "一起睡", "午睡",
                       "睡一觉", "晚安", "快去睡", "早点睡")
#: ⛔ `_NEG_MEAL / _NEG_DRINK` 已删除：它们原来是"整句里出现就否掉吃喝"的一刀切，
#:   现在由**分句否定**（`_Scan.negated`）承担 —— "没吃饭" 照样不记，
#:   而"吃了，不饿了"不再被句尾的"不饿"连坐。别再把这类整句黑名单加回来。
_NEG_SLEEP = ("不困", "还早", "不想睡", "睡不着", "别睡")

DEATH_EXCLUDE = ("笑死", "累死", "烦死", "吓死", "死定", "要死", "死心")

#: 死亡话题（2026-12-06 审计 P0-5）：**只认明确的说法**，不再认裸「死」和「没了」。
#   为什么要收窄：`death` 每命中一次 `dread` +0.12（≈ dread 0.7 时 3.1 小时的衰减量），
#   而裸「死」在中文里绝大多数是程度补语（"记得死死的""记那么死""热死了""爱死你"），
#   「没了」更是日常（"马甲线没了""别的没了""就没了吗"）。
#   实测 12-05 以来 10 条命中里 9 条是这类 —— 它们把 dread 的衰减整段抵掉，
#   是"经常不安"（今天 49% 的采样里不安是第一情绪）的主因。
DEATH_WORDS = ("死了", "去死", "想死", "要死", "死掉", "自杀", "轻生", "不想活",
               "活不下去", "遗言", "葬礼", "坟", "不在了")


# ── 词条匹配层（2026-11-18）：归一化 / 分句 / 否定 / 例外 / 单遍扫描 ──────
#: 分句符：中英标点 + 空白。否定与"同小句例外"都**不许跨句** —— 跨句就是把
#:   "吃了，不饿了" 判成没吃、"晚安，别睡太晚" 判成不困的根源。
_CLAUSE_SEP = set("，,。.！!？?；;、…~～:：\"'“”‘’（）()《》【】[]{}<>/\\|·　 \t\r\n")
#: 否定词（出现在命中词前 `_NEG_WINDOW` 个字内 ⇒ 这条不算）
_NEG_CHARS = ("不", "没", "未", "甭", "勿")
_NEG_WINDOW = 4
#: 「别」单独判：只认紧贴命中词前一个字，且前面不是这些字（"特别 / 告别 / 区别 / 个别 / 分别"）
_BIE_NOT_NEG = set("特告别区个分派类性识级离差")
#: 「不」后面跟这些字时**不是否定**（不过 / 不但 / 不仅 / 不然 / 不错 …）——
#:   "不过啃了个面包" 原来会被判成没吃（漏触发）；"你人不错挺可爱" 会被判成没夸。
_BU_JOIN = set("过但仅光只单然管错")

#: 例外表 ①：命中词**附近 ±2 字**出现这些就不算（治短词裸匹配）
_EXCLUDE_NEAR = {
    # 被凶族
    "烦": ("麻",),                        # 麻烦你了 / 不麻烦
    "滚": ("烫", "动", "筒", "轮", "雪球", "翻"),   # 滚烫 / 滚轮 / 翻滚
    "笨": ("拙", "手笨脚", "鸟"),          # 笨拙 / 笨手笨脚
    "吼": ("吼",),                        # 吼吼（在笑）
    # 吃喝族
    "喝了": ("酒", "醉", "药"),
    "吃完": ("药",),
    "吃了": ("药", "亏", "惊", "醋", "土"),
    # 死亡话题：东西没了 ≠ 人没了
    "没了": ("钱", "信号", "网", "电", "流量", "声音", "画面", "胃口", "兴趣",
             "力气", "消息", "记录", "图", "文件", "余额", "工作", "卡", "油", "货",
             "手机", "电脑", "账号", "照片", "时间", "机会", "耐心", "流量", "内存",
             "礼物", "票", "钥匙", "电池", "信号"),
    # 死亡话题（2026-12-06 审计 P0-5）：「X 死了」里的 X 是程度补语 ⇒ 不是死亡。
    #   实测踩到的：热死了 / 困死了 / 饿死了 / 美死了 / 想死你了 —— 全被当成死亡话题。
    "死了": ("热", "冷", "困", "饿", "美", "甜", "香", "咸", "辣", "爱", "疼", "乐",
             "爽", "闷", "冻", "晒", "吵", "挤", "忙", "累", "烦", "笑", "吓", "气",
             "急", "羞", "恨", "羡", "愁", "腻", "撑", "渴", "晕", "苦", "难", "作",
             "想", "高", "兴"),
    # 「想死你了 / 想死他」是撒娇；「我想死」不带这些字 ⇒ 照旧算
    "想死": ("你", "他", "她", "们"),
    # 「亲密族」
    "别乱动": ("东西", "包", "手机", "桌", "文件", "电脑", "线"),
    # 处理疼痛族（2026-12-03）：面膜不是热敷、揉眼睛不是揉肚子、按门铃不是按腰
    "敷一下": ("面膜", "脸", "眼"),
    "敷了": ("面膜", "脸", "眼"),
    "揉揉": ("眼",),
    "按按": ("门铃", "快门", "电梯", "键"),
}
#: 例外表 ③：**远距离**（±5 字）才成立的例外 —— 宾语在后面好几个字远的地方
_EXCLUDE_WIDE = {
    "别乱动": ("东西", "包", "手机", "桌子", "文件", "电脑", "线", "头绪", "杯子"),
}
#: 例外表 ②：**同一小句**出现这些就整条不算（成句才成立的例外）
_EXCLUDE_CLAUSE = {
    "meal": ("吃药", "吃亏", "吃惊", "吃醋", "吃土"),
    "death": DEATH_EXCLUDE,
    "goodnight": _NEG_SLEEP,
    "sleep_req": _NEG_SLEEP,
    "scold": ("麻烦",),
    "hit_her": ("电话", "视频", "招呼", "游戏", "车", "针"),   # 只排除"打你电话/视频/招呼"这类
    "feed": ("药", "猫", "狗", "鱼", "奶瓶", "呼吸", "睡觉", "打哈"),  # 喂药/猫狗不是喂她
}

#: 他"动手"的词（2026-11-28）。⛔ 必须排除"打你电话/视频/招呼"这些 —— 不然一句问候就挨打。
HIT_HER_WORDS = ("打你", "揍你", "扇你", "掐你", "拧你", "踢你", "踹你", "抽你", "揪你",
                 "拍你", "打屁股", "咬你")

#: 全部词条分组。加新词表 ⇒ 只往这里挂一行，匹配/例外/效率自动继承。
_GROUPS = {
    "drink": DRINK_WORDS, "meal": MEAL_WORDS, "praise": PRAISE_WORDS,
    "scold": SCOLD_WORDS, "hug": HUG_WORDS, "intimate": INTIMATE_WORDS,
    "sorry": SORRY_WORDS, "threat": THREAT_WORDS, "death": DEATH_WORDS,
    # 人身危险（2026-12-04）：danger 单独成立；weapon×violence 两半见 react()
    "danger": DANGER_WORDS, "weapon": WEAPON_WORDS, "violence": VIOLENCE_WORDS,
    "body": BODY_WORDS, "kin": KIN_WORDS,
    "goodnight": GOODNIGHT_WORDS, "sleep_req": SLEEP_REQUEST_WORDS,
    "hit_her": HIT_HER_WORDS, "intimate_her": INTIMATE_HER_WORDS, "feed": FEED_WORDS,
    # 处理疼痛（2026-12-03）
    "med": MED_WORDS, "heat": HEAT_WORDS, "rub": RUB_WORDS, "cold": COLD_WORDS,
}
for _k, _ws, _a in PAIN_WORDS:                 # 疼：一句只记最明确的那一种（顺序即优先级）
    _GROUPS["pain_" + _k] = _ws


class _Lexicon:
    """把**所有**词条按字长分桶，整句扫一遍就能拿到全部命中（含位置）。

    为什么不用 `any(w in t for w in WORDS)`：那是 15 组各扫一遍、每组几十个短词，
    长消息（转发的长段、群里刷屏）下是几千次 C 层查找；而且**拿不到位置**，
    拿不到位置就没法判"这个词前面有没有'不'、旁边是不是'麻'"。
    """

    def __init__(self, groups: dict):
        self.by_len, self.groups_of = {}, {}
        for g, ws in groups.items():
            for w in ws:
                w = str(w or "")
                if not w:
                    continue
                self.by_len.setdefault(len(w), set()).add(w)
                self.groups_of.setdefault(w, set()).add(g)
        self.lens = sorted(self.by_len, reverse=True)     # 长词优先 ⇒ "不在了"不会被"不在"截断
        self.by_len = {L: frozenset(v) for L, v in self.by_len.items()}

    def scan(self, t: str) -> dict:
        out = {}
        n = len(t)
        for L in self.lens:
            if L > n:
                continue
            pool = self.by_len[L]
            for i in range(n - L + 1):
                w = t[i:i + L]
                if w in pool:
                    for g in self.groups_of[w]:
                        out.setdefault(g, []).append((w, i))
        return out


_LEX = _Lexicon(_GROUPS)


# ── 外挂词表（2026-12-11 用户："直接做一个我可以自己加词的 cmd"）──────────
#   加/删的词写在 `data/lexicon_extra.json`，这里把它并进 `_GROUPS`。
#   ⛔ 为什么不在别处合并：`_Scan.has()` 读的就是 `_GROUPS`，所以只改这一处，
#      匹配/否定/例外/效率全都自动继承（`_Lexicon` 按字长分桶也一起重建）。
#   ⛔ 只影响"命中不命中"：档位量和阈值在 `EVENTS` 与 `excretion_pleasure.P`，这边改不动。
try:
    from . import lexicon_ext as _LX
except Exception:            # 独立跑 / 词库模块缺省（例如未随包安装）⇒ 只用出厂词表
    _LX = None

#: 出厂表（不含外挂）。`refresh_lexicon()` 每次都从这份重算，所以删词能真的删掉。
_GROUPS_BASE = {k: tuple(v) for k, v in _GROUPS.items()}


def refresh_lexicon(force: bool = False) -> bool:
    """把外挂词表并进 `_GROUPS` 并重建 `_LEX`。返回"是否真的变了"。

    每次 `_Scan()` 都会走一次（内部按 mtime 判断，没变就直接返回）⇒
    在词库里加完词，**不用重启 bot**，下一句话就生效。
    """
    global _LEX
    try:
        merged = _LX.apply_groups(_GROUPS_BASE) if _LX is not None else dict(_GROUPS_BASE)
    except Exception:
        return False
    if not force and merged == _GROUPS:
        return False
    _GROUPS.clear()
    _GROUPS.update(merged)
    _LEX = _Lexicon(_GROUPS)
    return True


refresh_lexicon(force=True)


def _norm(text: str) -> str:
    """归一化：去空白、全角英数转半角、剔零宽字符。**不动中文标点**（分句要用）。"""
    t = str(text or "").strip()
    if not t:
        return ""
    if "\u200b" in t or "\ufeff" in t:
        t = t.replace("\u200b", "").replace("\ufeff", "")
    if any("\uff01" <= c <= "\uff5e" for c in t):
        t = "".join(chr(ord(c) - 0xFEE0) if "\uff01" <= c <= "\uff5e" else c for c in t)
    return t.replace("\u3000", " ")


class _Scan:
    """一句话的判定器：否定 / 附近例外 / 同小句例外。

    ⚡ 2026-11-18 性能口径（实测 360 字的样本，176 个词条）：
      · 纯 Python 逐位扫描：152 µs/句 —— 比原来慢 17 倍，**不能这么写**（已经踩过）；
      · 逐词 `in` 快筛 13 µs，但整个 `react()` 一轮只该花这点量级；
      · 所以这里是**两级**：先用 C 级 `in` 按组快筛（没命中就整组跳掉，绝大多数组都是这样），
        只有真的命中了的组才去 `find()` 定位、再判否定与例外（通常 0~3 组，几微秒）。
      ⇒ 热路径开销与改动前持平（≈14 µs/句），但多了"否定/例外/去重"这些原来没有的判定。
    """

    __slots__ = ("t", "_res", "_hits")

    def __init__(self, t: str):
        self.t = t
        self._res = {}
        self._hits = None
        # 外挂词表变了就重建索引（内部按 mtime 判断，没变是一次 stat 的成本）
        try:
            refresh_lexicon()
        except Exception:
            pass

    @property
    def hits(self):
        """全量命中（含位置）。⚠️ 慢路径，只给自检/排查用，`react()` 不读它。"""
        if self._hits is None:
            self._hits = _LEX.scan(self.t)
        return self._hits

    def bounds(self, pos: int) -> tuple:
        """命中位置所在的小句 [起, 止)。**就地往两边找标点** —— 不给整句建表（360 字要 25 µs）。"""
        t, n = self.t, len(self.t)
        cs = pos
        while cs > 0 and t[cs - 1] not in _CLAUSE_SEP:
            cs -= 1
        ce = pos
        while ce < n and t[ce] not in _CLAUSE_SEP:
            ce += 1
        return cs, ce

    def negated(self, pos: int) -> bool:
        cs, _ce = self.bounds(pos)
        for i in range(max(cs, pos - _NEG_WINDOW), pos):
            if self.t[i] not in _NEG_CHARS:
                continue
            _nxt = self.t[i + 1] if i + 1 < len(self.t) else ""
            if _nxt in _BU_JOIN:          # 不过 / 不但 / 不错…：这个"不"不否后面的东西
                continue
            return True
        # 「别」：紧贴命中词，且前面不是"特/告/区/个/分/派/类…"
        if pos - 1 >= cs and self.t[pos - 1] == "别":
            return pos - 2 < cs or self.t[pos - 2] not in _BIE_NOT_NEG
        return False

    def neg_ok(self, group: str, pos: int) -> bool:
        """这个位置**没有被否定**吗。

        ⚠️ 2026-11-28：加"挨打"时踩到——"不听话就打你屁股"里的"不"否的是"听话"，
           不是"打"，但 `negated()` 只看前面几个字，于是整句判成否定、什么都没发生。
           ⇒ 对 `hit_her` 放一条**条件句**豁免：前面的"不"后面跟着 就/才/再/要是/如果/敢，
           那它是条件，不是否定。（"不打你"仍然会被否掉。）
        """
        if not self.negated(pos):
            return True
        if group == "hit_her":
            cs, _ce = self.bounds(pos)
            pre = self.t[max(cs, pos - 8):pos]
            return any(x in pre for x in ("就", "才", "再", "要是", "如果", "敢"))
        return False

    def near(self, word: str, pos: int, words, span: int = 2) -> bool:
        if not words:
            return False
        win = self.t[max(0, pos - span):pos + len(word) + span]
        return any(x in win for x in words)

    def has(self, group: str, clause=None) -> bool:
        """该组词条在这句话里**成立**吗（已扣掉否定与例外）。

        ⚠️ 例外按**命中词**查（`_EXCLUDE_NEAR[词]`），不是把整张例外表当词表扫 ——
           否则"喝了口水"会因为表里有个"喝了"键就被自己否掉（踩过一次）。
        """
        key = (group, clause)
        if key in self._res:
            return self._res[key]
        ok = False
        t = self.t
        words = _GROUPS.get(group) or ()
        cand = [w for w in words if w in t]   # ① C 级快筛：整组都没出现 ⇒ cand 为空，直接判否
        if cand:                              # ② 只有命中组才定位（find 同样是 C 级）
            cl = (_EXCLUDE_CLAUSE.get(group) or ()) if clause is None else clause
            for w in cand:
                pos = t.find(w)
                while pos >= 0:
                    if self.neg_ok(group, pos) and not self.near(w, pos, _EXCLUDE_NEAR.get(w)) \
                            and not self.near(w, pos, _EXCLUDE_WIDE.get(w), span=5):
                        if not cl:
                            ok = True
                            break
                        cs, ce = self.bounds(pos)
                        if not any(x in t[cs:ce] for x in cl):
                            ok = True
                            break
                    pos = t.find(w, pos + 1)
                if ok:
                    break
        self._res[key] = ok
        return ok


def _merge_max(fx: dict, add: dict) -> None:
    """同族词条合并：**同一个键取极值、不求和**（重复触发的根治办法）。
    正向增量取大的那个，负向（降 anger / 降 heartache）取更负的那个。"""
    for k, v in add.items():
        cur = fx.get(k)
        fx[k] = v if cur is None else (min(cur, v) if v < 0 else max(cur, v))


# ── 情绪归因的 LLM 兜底（2026-12-26 p1-05）───────────────────────────────
#   词表只认「几乎不存在其他解释」的说法（见 SCOLD_WORDS 等）⇒ 换种说法就漏：
#   「晾了一整天没人理我」「你是不是觉得我挺多余的」—— 这些词一个都命不中，身体就当没听见。
#   这里仿 `memory.extract_facts_deep(llm_fn=...)` 的注入方式，给 react() 留一个**可选**兜底：
#     · 默认关：`config.vitals.llm_appraisal_enabled`（读不到 ⇒ 关，一个 token 都不花）；
#     · 只在「整句里没有一个情绪组命中」且「句子像在说情绪」时，才问一次小模型；
#     · 模型只回 {"kind": 5 选 1, "weight": 0~1}；kind 映射成一句**一定命中原词表的标准句**，
#       再调回 `react()` 本体 —— 数值分支/幅度全走原来那套，**这里一个新数值都没有**；
#     · 任何异常/超时/回包怪 ⇒ 当没发生（原逻辑不受影响）；同一句话 60 秒内不重复问。
_LLM_APPRAISAL_CUES = (
    "委屈", "难过", "伤心", "生气", "气死", "好气", "烦", "心累", "累", "没人", "不理", "冷落",
    "忽视", "开心", "高兴", "感动", "心疼", "害怕", "担心", "想你", "喜欢", "讨厌", "孤独",
    "压力", "崩溃", "焦虑", "多余", "晾", "敷衍", "凶", "哄",
)
_LLM_APPRAISAL_CANON = {
    "praise":  ("被夸/被喜欢", "你真可爱"),      # 命中 praise
    "scold":   ("被凶/被嫌弃", "你真讨厌"),      # 命中 scold
    "sorry":   ("对方道歉/来哄", "对不起"),      # 命中 sorry
    "hug":     ("被抱/被安慰", "抱抱"),          # 命中 hug
    "threat":  ("被威胁要换掉/关掉", "不要你了"),  # 命中 threat
}
_LLM_APPRAISAL_GROUPS = ("praise", "scold", "sorry", "hug", "intimate", "threat",
                         "danger", "hit_her", "kin")
_LLM_APPRAISAL_LAST = {"text": "", "at": 0.0}


def _llm_appraisal_enabled() -> bool:
    try:
        from .config import get_config
        sec = (get_config() or {}).get("vitals") or {}
        return bool(sec.get("llm_appraisal_enabled"))
    except Exception:   # noqa: BLE001
        return False


def _llm_appraise(text: str, llm_fn=None):
    """问一次小模型：这句话是什么情绪归因 ⇒ {"kind","weight"}；判不出/失败 ⇒ None。"""
    kinds = "/".join(_LLM_APPRAISAL_CANON)
    prompt = (
        "下面是他对她说的一句话。判断它属于哪种态度，只回一行 JSON，不要解释：\n"
        "  {\"kind\": \"%s\", \"weight\": 0.0~1.0}\n"
        "没有明显态度就回 {\"kind\": \"none\", \"weight\": 0}。\n"
        "他的话：%s" % (kinds, str(text or "")[:240]))
    try:
        if llm_fn is None:
            from . import llm as _llm
            cfg = {}
            try:
                from .config import get_config
                cfg = (get_config() or {}).get("vitals") or {}
            except Exception:   # noqa: BLE001
                cfg = {}
            _model = str(cfg.get("llm_appraisal_model") or "").strip()

            def llm_fn(p):
                ret = _llm.chat_completion(
                    [{"role": "user", "content": p}],
                    _models=([_model] if _model else None))
                return ((ret or {}).get("message") or {}).get("content") or ""
        raw = str(llm_fn(prompt) or "")
        import json as _json
        import re as _re
        m = _re.search(r"\{[^{}]*\}", raw)
        if not m:
            return None
        d = _json.loads(m.group(0))
        kind = str(d.get("kind") or "").strip().lower()
        if kind not in _LLM_APPRAISAL_CANON:
            return None
        try:
            w = float(d.get("weight") or 0.6)
        except (TypeError, ValueError):
            w = 0.6
        return {"kind": kind, "weight": max(0.0, min(1.0, w))}
    except Exception:   # noqa: BLE001 — 兜底失败就当没这回事
        return None


def _llm_fallback(s: dict, t: str, now: float, who: str, sc, llm_fn=None) -> None:
    """未命中词表 + 像情绪话 ⇒ 问一次模型；结果作为「标准句」送回 react 本体。"""
    if str(who or "him") == "her":
        return            # 只兜「他对她说的」—— 她自己的话（吃喝/哭等）不走这条路
    if len(t) < 4 or len(t) > 300:
        return
    if not any(c in t for c in _LLM_APPRAISAL_CUES):
        return
    try:
        if any(sc.has(g) for g in _LLM_APPRAISAL_GROUPS):
            return        # 词表已经命中了：不用再花钱/花时间
    except Exception:   # noqa: BLE001
        return
    if _LLM_APPRAISAL_LAST["text"] == t and (now - _LLM_APPRAISAL_LAST["at"]) < 60:
        return
    got = _llm_appraise(t, llm_fn)
    if not got or got["weight"] < 0.35:
        return
    canon = _LLM_APPRAISAL_CANON.get(got["kind"])
    if not canon:
        return
    _LLM_APPRAISAL_LAST["text"], _LLM_APPRAISAL_LAST["at"] = t, now
    try:
        s["_llm_appraisal"] = {"kind": got["kind"], "weight": round(float(got["weight"]), 2),
                               "at": now}
    except Exception:   # noqa: BLE001
        pass
    # 标准句喂回 react 本体（_allow_llm=False 防重入）—— 数值走原来的分支，这里不碰任何阈值
    react(s, canon[1], now, who="him", _allow_llm=False)


def react(s: dict, text: str, now: float | None = None, who: str = "him",
          _allow_llm: bool = True) -> dict:
    """按用户这句话改身体。**事件幂等**：喝水靠 last_drink 冷却。

    ⭐ 2026-11-18：判定统一走 `_Scan`（整句扫一遍 + 统一否定/例外），不再逐组 `w in t`。
       词条含义与数值**一个没改**，改的只是「什么时候算命中」和「命中几条」。
    """
    now = now or time.time()
    t = _norm(text)
    s["last_msg"] = now
    # 「刚有人说话」：入睡判定要用它当"安静"的门槛（2026-11-08）。
    #   实测 13:15 她睡意刚过阈值就自己睡过去，而他正在跟她说话 ⇒ 半小时不回，像坏了。
    s["_talk_at"] = now
    if not t:
        return s

    # ⚠️ 口径（2026-11-01 用户实测"我吃过东西了她却不饿"）：
    #   吃喝只算**她自己**的——他说"我吃过了"是他吃了，不该喂饱她的身体。
    #   who="him" 时只走社交类反应（被夸/被凶/被哄/威胁…）。
    _her = str(who or "him") == "her"
    _him = not _her
    # 她说"给你/帮你…"是在照顾他，不是作用在自己身上（2026-12-16 复查）
    _her_to_him = _her and any(w in t for w in ("给你", "帮你", "帮他", "给他", "替他", "喂你"))
    sc = _Scan(t)          # 整句只扫这一遍，下面所有词条共用

    # 喝水（600 秒冷却）
    # ⚠️ 2026-12-07：**他递水也算**。原来只认她自己说的（"我喝了水"），于是他端了一晚上水、
    #   她一路渴着：实据 11:31 她"我渴了，帮我带瓶水" → 11:59 他"给，给你水"（没认）→
    #   她"水。"（"水"单独不在词表）→ 12:06 他"还渴吗，再喝口水吧" → 她只能答"渴"。
    #   端到手里就是喝了 —— 这条不问 who。
    _give = _him and any(w in t for w in ("给你水", "给你杯水", "喂你水", "递给你",
                                          "喝口水吧", "喝点水吧", "喝一口吧"))
    if ((_her and sc.has("drink")) or _give) \
            and (now - float(s.get("last_drink") or 0)) > 600:
        s["thirst"] = _clamp(s["thirst"] - 0.55)
        _fluid_state(s)
        s["fluid_queue"] = _clamp(s["fluid_queue"] + 0.55)
        s["dopamine"] = _clamp(s["dopamine"] + 0.05)
        s["endorphin"] = _clamp(s["endorphin"] + 0.04)
        s["last_drink"] = s["last_drink_at"] = now
        s["drink_mem_at"] = now
        # ⚠️ 她说"不渴了 / 解渴"是**报告状态**，不是"我刚喝了一杯"：
        #   照样降渴（不然那句"不渴"和数值打架），但**别灌膀胱** ——
        #   她可能只是不想再喝，硬给她涨 0.14 的尿，晚上就得起夜。
        if not (_her and any(w in t for w in ("不渴", "解渴"))):
            X.on_drink(s, now)    # 水总要有地方去：先记"进了膀胱"，之后按半衰期慢慢产尿

    # 咖啡因（2026-12-16）：只认她自己**真的喝了**（他说/她只是"想喝"不算）
    if _her and (now - float(s.get("_caf_at") or 0.0)) > 1800:
        _caf = _caffeine_hit(t)
        if _caf > 0:
            s["caffeine"] = _clamp(float(s.get("caffeine") or 0.0) + _caf)
            s["_caf_at"] = now
            s["sleepiness"] = sleepiness_now(s, now)   # 这一轮就跟上，不等到下一跳

    # 经期护理（2026-12-16）：她说"换了卫生巾/棉条"就换新的一片（120 秒防重放）
    #   ⛔ "想换/该换/得换/要换/帮我换/买" 是还没换，不算结算。
    if (_her and (now - float(s.get("_pad_change_at") or 0.0)) > 120
            and any(w in t for w in PAD_WORDS)
            and not any(x in t for x in ("想换", "该换", "得换", "要换", "帮我换", "没换",
                                         "买", "准备换"))):
        _change_pad(s, now)

    # 吃饭
    # 冷却 30 分钟 → 2 小时（2026-11-30）：实测 11-28 一天记了 5 顿正餐
    #   （11:51 / 12:22 / 17:55 / 18:47 / 19:23）—— 同一段对话里"吃面""吃完了""吃你的"各算一餐，
    #   5×0.30 的瘦素直接把"饿"锁死。一顿饭就该只算一次。
    if _her and sc.has("meal") and (now - float(s.get("last_meal") or 0)) > 7200:
        s["ghrelin"] = _clamp(s["ghrelin"] - 0.35)
        s["leptin"] = _clamp(s["leptin"] + 0.22)
        s["glucose"] = _clamp(s["glucose"] + 0.16)
        s["dopamine"] = _clamp(s["dopamine"] + 0.10)
        s["serotonin"] = _clamp(s["serotonin"] + 0.06)
        # ⚠️ 必须**立刻重算体感饥饿**：原来只改胃饥饿素/瘦素，hunger 要等下次 drift 才更新，
        #   于是"吃完还是不饿"看不出来（2026-11-01 用户实测）。
        # ⚠️ 2026-12-05：`last_meal` 提到前面算 —— 餐后饱腹期（`post_meal_cap`）是按它算的，
        #   顺序反了就等于刚吃完那一轮还挂在"有点饿"上（说话就在这一轮）。
        s["last_meal"] = now
        s["hunger"] = hunger_now(s, now)     # 唯一公式（含餐后封顶），别再就地展开
        X.on_meal(s, now)         # 胃结肠反射：吃完那一阵肠道会真的动起来

    # 喂一口（2026-11-28）：他说"喂你"、她说"喂我一口"—— 都算吃到了东西，
    #   但只是**一口**：半量、不打 last_meal 的整餐标记，也不重置"距上餐多久"。
    #   ⛔ 原来只有"她自己说吃了"才算 ⇒ 他喂了一整段，饥饿值一点没动（实测 0.70→0.70）。
    #   ⛔ 2026-12-16 复查：必须按**方向**认 —— 她说"喂你一口"是在喂他，不是自己被喂。
    _feed_ok = sc.has("feed") and (
        (_him and any(w in t for w in ("喂你", "塞你嘴里", "喂一口", "喂两口", "张嘴")))
        or (_her and any(w in t for w in ("喂我", "塞我嘴里"))))
    if _feed_ok and (now - float(s.get("_bite_at") or 0)) > 60:
        s["ghrelin"] = _clamp(s["ghrelin"] - 0.12)
        s["leptin"] = _clamp(s["leptin"] + 0.10)
        s["glucose"] = _clamp(s["glucose"] + 0.07)
        # ⛔ 2026-12-06 修（审计 P2-10）：这里原来不套 `post_meal_cap` ⇒ 刚吃完饭再喂一口，
        #   hunger 会从 0.12 跳到 0.24，"刚说过吃饱了"和"肚子有点空了"同轮打架。
        s["hunger"] = hunger_now(s, now)
        s["_bite_at"] = now
        X.on_meal(s, now, 0.35)

    # 被夸 / 亲热
    # ⭐ 优先级：同一句里既有威胁又有夸 ⇒ 只算威胁（"不要你了，不过你今天真好看"）
    # ⛔ 被夸只认他说的话（她说"我可爱吧"不该自己给自己涨多巴胺）
    if _him and sc.has("praise") and not sc.has("threat"):
        s["dopamine"] = _clamp(s["dopamine"] + 0.08)
        s["serotonin"] = _clamp(s["serotonin"] + 0.04)
        s["positive_heat"] = _clamp(s["positive_heat"] + 0.25)

    # 抱 / 撩：同一族的两档 —— **同一句只结算最高那一档**，各键取极值不求和。
    #   改之前"亲亲我"同时命中 HUG("亲亲") 与 INTIMATE("亲我")：催产素 +0.22、arousal +0.32。
    _fx = {}
    # ⚠️ 2026-12-06 审计 P0-6：给 `dread` 开**下降通路**。原来它只有 12 小时自然衰减
    #   （外加疤的地板），被一场戏顶上去以后**没有任何"被哄/被抱/睡一觉"能把它压下来**
    #   ⇒ 它长期停在 0.6~1.0，`不安 = 0.8×_up(dread)` 就成了她最常见的情绪。
    #   口径：抱一下 / 被哄 是"悬着的心落回去一点"，不是清空 —— 因此只扣 0.06~0.10，
    #   而且**不碰 fear**（怕还在就是还在，dread 记的是"底色"）。
    if sc.has("hug"):
        _merge_max(_fx, {"oxytocin": 0.12, "cortisol": -0.08, "soothe": 0.20,
                         "positive_heat": 0.20, "heartache": -0.10, "arousal": 0.12,
                         "dread": -0.06})
    if _him and sc.has("intimate"):
        _merge_max(_fx, {"arousal": 0.20, "dopamine": 0.06, "oxytocin": 0.10,
                         "noradrenaline": 0.06, "positive_heat": 0.10, "dread": -0.04})
    # ⛔ 2026-12-16 复查：`亲你/吻你/摸你`（他对她下手）原来只记了事件时钟、**没有身体反应** ——
    #   提示词都说"刚被亲过、嘴唇发麻"了，arousal/pleasure 纹丝不动。补上和第一人称同一档。
    if _him and sc.has("intimate_her"):
        _merge_max(_fx, {"arousal": 0.20, "dopamine": 0.06, "oxytocin": 0.10,
                         "noradrenaline": 0.06, "positive_heat": 0.10, "dread": -0.04})
    for _k, _v in _fx.items():
        s[_k] = _clamp(float(s.get(_k) or 0.0) + _v)

    # 疼（2026-11-08 用户："让疼痛不止因为月经"）：她自己说什么地方疼就记一笔，
    #   之后按各类的半衰期自己退。⛔ 只认自述，且"别疼了/不疼"这类安慰与否定跳过。
    # ⛔ 2026-12-06 修（审计 P1-5）：必须 `_her`。这段原来没有说话人判断，于是
    #   他说"我今天头疼得厉害""刚才摔了一跤"会**记到她身上**（实测 pain 0.27 / 0.50），
    #   连带压 libido、让提示词写"你身上正疼着" —— 违反本文件 :75 的"只认她自己"。
    #   他动手那一路不用这张表，走下面的 `HIT_HER_WORDS`（只认 who="him"）。
    if _her:
        for _k, _ws, _amt in PAIN_WORDS:
            if sc.has("pain_" + _k, clause=PAIN_NEG):
                add_pain(s, _k, _amt, now)
                break                  # 一句只记最明确的那一种，别一嘴疼记两笔

    # 处理疼痛（2026-12-03）：药 / 热敷 / 揉，各记一笔 —— 这是"疼能下来"的唯一入口。
    #   ⛔ 改之前一个字都没有：她说"我吃了布洛芬"，`pain` 一点不动，只能干等半衰期，
    #      于是"照顾她"和"不管她"在她身上**完全一样**。
    #   药只认她自己（who="her"）；热敷和揉两边都认 —— 后者本来就是他动手的事。
    _med_ok = bool(_her and sc.has("med") and not _her_to_him)
    if _med_ok:
        add_ease(s, "med", now=now)
        s["endorphin"] = _clamp(s["endorphin"] + 0.04)   # 疼下去了，人会松一口气
    # 冷敷（2026-12-20）：两边都认（他拿冰袋/她自己敷）——磕碰/挨打/头疼那几路才管用
    _cold_ok = bool(sc.has("cold") and not _her_to_him)
    if _cold_ok:
        add_ease(s, "cold", now=now)
    # ⚠️ "冷敷一下/冰敷一下" 里也含 "敷一下"（HEAT_WORDS）⇒ 命中冷敷就不再当热敷，
    #    不然胃疼那句"冷敷"会被热敷那条路顺手治好（自检踩到过：0.39 → 0.30）。
    _heat_ok = bool(sc.has("heat") and not _her_to_him and not _cold_ok)
    if _heat_ok:
        add_ease(s, "heat", now=now)
    _rub_ok = bool(sc.has("rub") and not _her_to_him)
    if _rub_ok:
        add_ease(s, "rub", now=now)
        s["oxytocin"] = _clamp(s["oxytocin"] + 0.04)      # 被揉着本身也是亲近

    # 事后（2026-11-08）：只有"本来就热着"的时候才把"结束了/做完了/不想动"当这事，
    #   否则"电影结束了"也会被算成一次 —— 这是唯一的门槛，宁漏不误。
    if (float(s.get("arousal") or 0.0) >= 0.45
            and _sex_done_signal(t)
            and (now - float(s.get("_sex_at") or 0.0)) > SEX_COOLDOWN_S):
        s["_sex_at"] = now
        s["arousal"] = 0.06                      # 那阵热直接落地
        s["satiation"] = _clamp(float(s.get("satiation") or 0.0) + 0.65)
        s["_sat_at"] = now
        s["oxytocin"] = _clamp(s["oxytocin"] + 0.14)    # 贴着的舒服
        s["endorphin"] = _clamp(s["endorphin"] + 0.14)
        s["cortisol"] = _clamp(s["cortisol"] - 0.10)
        # 事后那点酸（原本只有经期/磕碰才会疼）
        add_pain(s, "sore", 0.12 + 0.18 * float(s.get("cramps") or 0.0), now)
        # 余韵 / 不应期（2026-11-19）：这两个原来只由"高潮"写，于是她说"完事了"
        #   面板上还是两条 0，读起来像坏了。这里给一份**轻**的（0.55 / 0.25），
        #   真到过的话 after_event 里是 max，不会把 1.0 压下来。
        X.after_event(s, now, "sex_done")

    # 挨打（2026-11-28 用户："对于挨打等事件，没有疼痛反馈，语言毫无疼痛"）。
    #   ⛔ 只认 `who="him"`：这是"他对她动手"，她自己说"打我"走 PAIN_WORDS 那条。
    #   同一句重放不叠加、5 分钟内换句话打 4 折 —— 跟"被凶"同一套防抖。
    if _him and sc.has("hit_her"):
        _gap2 = now - float(s.get("_hit_at") or 0)
        _k2 = 1.0
        if _gap2 <= 300:
            _k2 = 0.0 if t == str(s.get("_hit_text") or "") else 0.4
        if _k2 > 0:
            add_pain(s, "hit", 0.55 * _k2, now)          # 身上真的疼一下（2.5h 退一半）
            s["anger"] = _clamp(s["anger"] + 0.10 * _k2)
            s["heartache"] = _clamp(float(s.get("heartache") or 0.0) + 0.07 * _k2)
            s["adrenaline"] = _clamp(s["adrenaline"] + 0.12 * _k2)
            s["cortisol"] = _clamp(s["cortisol"] + 0.06 * _k2)
            s["negative_heat"] = _clamp(s["negative_heat"] + 0.12 * _k2)
            s["_hit_at"] = now
            s["_hit_text"] = t

    # 被凶 / 被哄
    # ⛔ 只认 `who="him"`：这一支描述的是**她听到的话**。她自己在群里说"好烦啊"
    #    原来也会 anger +0.28（自己把自己气着），是明确的误触发。
    if _him and sc.has("scold"):
        _gap = now - float(s.get("_anger_at") or 0)
        _k = 1.0
        if _gap <= 300:
            # 同一句重放（重试 / 双写）⇒ 不再结算；换一句新的凶话 ⇒ 打 4 折，但**不许吃掉**
            #（原来 5 分钟内一律丢弃，连续挨凶时身体毫无反应，属于漏触发）
            _k = 0.0 if t == str(s.get("_anger_text") or "") else 0.4
        if _k > 0:
            s["anger"] = _clamp(s["anger"] + 0.28 * _k)
            s["cortisol"] = _clamp(s["cortisol"] + 0.12 * _k)
            s["adrenaline"] = _clamp(s["adrenaline"] + 0.20 * _k)
            s["resentment"] = _clamp(s["resentment"] + 0.10 * _k)
            s["negative_heat"] = _clamp(s["negative_heat"] + 0.30 * _k)
            s["heartache"] = _clamp(float(s.get("heartache") or 0.0) + 0.16 * _k)   # 被凶 ⇒ 存一道口子
            s["arousal"] = _clamp(float(s.get("arousal") or 0.0) - 0.20 * _k)       # 一凶就凉
            s["_anger_at"] = now
            s["_anger_text"] = t
    # 被哄：两句都成立时（"对不起，别烦了"）责备先记、道歉再化 —— 顺序固定，不随书写顺序漂
    # ⛔ 只认 `who="him"`：她说的"对不起"是在道歉，不该反过来哄自己（2026-12-16 复查）
    if _him and sc.has("sorry"):
        s["soothe"] = _clamp(s["soothe"] + 0.35)
        s["anger"] = _clamp(s["anger"] - 0.22)
        s["resentment"] = _clamp(s["resentment"] - 0.12)
        s["cortisol"] = _clamp(s["cortisol"] - 0.10)
        s["oxytocin"] = _clamp(s["oxytocin"] + 0.08)
        s["heartache"] = _clamp(float(s.get("heartache") or 0.0) - 0.22)   # 道歉能化掉一大块

    # 威胁 / 恐惧（同"被凶"：只认他说的话 —— 她自己说"不要你了"不该变成她害怕）
    if _him and sc.has("threat"):
        s["fear"] = _clamp(s["fear"] + 0.30)
        s["dread"] = _clamp(s["dread"] + 0.55)
        s["cortisol"] = _clamp(s["cortisol"] + 0.15)
        s["adrenaline"] = _clamp(s["adrenaline"] + 0.25)
        s["heartache"] = _clamp(float(s.get("heartache") or 0.0) + 0.24)   # 这种话最伤人
        s["arousal"] = _clamp(float(s.get("arousal") or 0.0) - 0.30)
    # 人身危险（2026-12-04）：比"被威胁"更狠的一档 —— 不是"不要你了"，是**有人动了凶器/伤了人**。
    #   反应也不一样：那种是心里发凉、想被抱；这种是**身体先反应**（心跳、手抖、腿软），
    #   而且当场就想躲、想护住谁。
    #   叠加口径：还没怕起来时给足（0.55），已经在怕就只补 0.15 —— 否则一句一刀能把 fear 顶死，
    #   等威胁过去了还吓得说不出话，看着就假。
    _danger = bool(sc.has("danger")
                   or (sc.has("weapon") and sc.has("violence"))
                   or (sc.has("violence") and (sc.has("body") or sc.has("kin"))))
    if _him and _danger:
        s["fear"] = _clamp(s["fear"] + (0.55 if float(s["fear"]) < 0.45 else 0.15))
        # ⛔ `dread` 是**半衰期 12 小时**的慢变量（存在的底色），不是"这一刻有多怕"。
        #   原来这里跟 fear 一样按 +0.30 加 ⇒ 一场 10 句的戏直接把它顶到 0.995，
        #   然后"提心吊胆"挂好几天（实测）。⇒ 只给 0.10，并且**封顶 0.70**：
        #   戏里的强度由 fear 表达，dread 只负责"这件事留下了一点阴影"。
        if float(s["dread"]) < 0.70:
            s["dread"] = _clamp(float(s["dread"]) + 0.10)
        s["cortisol"] = _clamp(s["cortisol"] + 0.20)
        s["adrenaline"] = _clamp(s["adrenaline"] + 0.40)
        s["noradrenaline"] = _clamp(s["noradrenaline"] + 0.15)
        s["arousal"] = _clamp(float(s.get("arousal") or 0.0) - 0.40)
        # 这种场面里"暖"是不该有的：前一句还在撒娇，下一句刀架脖子上，positive_heat 必须掉下来
        s["positive_heat"] = _clamp(float(s.get("positive_heat") or 0.0) - 0.30)
    # 疤（2026-12-04 用户："这种事情应该让人很害怕到记一辈子吧"）：
    #   `fear` 半衰期只有 30 分钟 —— 那一层管"这一刻有多怕"；这一层管"这事记一辈子"。
    #   ① 真出事 ⇒ 记一条（永久不删）；② 不是这一次、但话里带刀/血/半夜敲门 ⇒ 一激灵。
    try:
        from . import scar as _scar
        if _him:
            if _danger:
                _scar.note(t, now)
            else:
                _scar.touch(s, t, now)
    except Exception as _e:     # noqa: BLE001
        log.debug("疤记录失败（不影响本轮）：%s", str(_e)[:80])
    # 死亡话题（口头禅在 _EXCLUDE_CLAUSE["death"] 里整句排除；"钱没了"这类在 _EXCLUDE_NEAR 里）
    if sc.has("death"):
        s["dread"] = _clamp(s["dread"] + 0.12)

    # 晚安 → 该困了（已经睡着就不用再补困意：否则"刚被劝睡"又被加一波褪黑素）
    if sc.has("goodnight") and not s.get("asleep"):
        s["melatonin"] = _clamp(s["melatonin"] + 0.15)
        s["adenosine"] = _clamp(s["adenosine"] + 0.10)
    # 听劝（2026-11-08）：他在劝她睡，而她已经有点困（≥0.30）⇒ **真躺下睡**。
    #   ⛔ 这一支**不能挂在 GOODNIGHT_WORDS 下面**：「睡吧」根本不在那张表里
    #      （表里是"睡了/睡觉/关灯/上床"），挂上去等于永远不触发（写完就被自检抓到）。
    # ⛔ 2026-11-18：只认 `who="him"`。她对他说"睡吧 / 早点睡"原来会把自己放倒（误触发）；
    #    这一支的语义本来就是"他劝她、她听劝"。
    if _him and sc.has("sleep_req"):
        try:
            # ⚠️ 2026-12-06（审计 P1-17）：`sleepiness` 只在 `drift` 里算；而上一段"晚安"
            #   刚刚加了褪黑素/腺苷，读旧值就等于**这一句的加量不参与本轮的判据**
            #   （"他说了晚安、她还是没困到"这种事会随心跳间隔随机发生）。这里现算一遍。
            # ⚠️ 2026-12-16：改走 `sleepiness_now()`（唯一公式，含 sleep_debt）——
            #   原来这里手抄的公式没有欠觉项，会把 drift 算好的值覆盖低。
            _lt_n = time.localtime(now) if now else time.localtime()
            _hh_n = _lt_n.tm_hour + _lt_n.tm_min / 60.0
            _sa_n, _wa_n = sleep_window_h()
            _sleepy_now = sleepiness_now(s, now)
            s["sleepiness"] = _sleepy_now       # 顺手对齐：derive / prompt 读的都是它
            if not s.get("asleep"):
                # ⛔ 2026-12-06 修（审计 P0-4，实测 09:33）：「在我怀里睡会吧」「睡吧」
                #   原来是"12~16 点才叫午睡，其余时段一律按夜觉给 5.5~9.5h" ⇒ 上午 9 点半
                #   他哄她睡，她拿到的是 need=6.62h、wake_after=16:10，一路"睡"到下午；
                #   提示词还写成"半夜，人在床上"。真人这时候只是**打个盹**。
                #   现在按时段分三档：夜觉窗口 / 午睡 / 其它时段的小睡。
                _dur_n = (_wa_n - _sa_n) % 24.0 or 24.0
                _since_n = (_hh_n - _sa_n) % 24.0
                # 在窗口里，或者离睡点不到 3 小时（提前躺也算夜觉）
                _night_win = bool(_since_n < _dur_n or (24.0 - _since_n) <= 3.0)
                _gate = 0.30 if _night_win else 0.35      # 白天略高一点，但**不拿"不肯睡"当修复**
                if _sleepy_now >= _gate:
                    if _night_win:
                        # ⛔ 不能直接 `_fall_asleep(s, now, "night", …)`（2026-12-02 线上实测）：
                        #   那条路**不写 `_night_keep`**，而夜里所有"被打断再睡回去"的判定全靠它 ⇒
                        #   被他劝睡的这一觉天生没有账本，半夜被叫醒再睡就按 5.5~9.5h 重给一整套
                        #   （跟 11-25"多睡六个半钟"是同一个坑，只是入口不同）。
                        #   所以夜觉一律走 `_fall_asleep_night()`：它会记账本，也会顺手接上没睡完的那一觉。
                        _fall_asleep_night(s, now,
                                           _clamp(7.0 + 3.0 * (_sleepy_now - 0.50), 5.5, 9.5))
                    elif 12.0 <= _hh_n <= 16.0:
                        _fall_asleep(s, now, "nap",
                                     _clamp(0.6 + 1.2 * (_sleepy_now - 0.30), 0.5, 1.4))
                    else:
                        # 上午/傍晚的"在怀里睡会儿"：小睡 0.5~1.5h，kind=nap
                        #   ⇒ 不写 `_night_keep`，提示词也不会说成"半夜"。
                        _fall_asleep(s, now, "nap",
                                     _clamp(0.6 + 1.5 * (_sleepy_now - 0.30), 0.5, 1.5))
        except Exception:  # noqa: BLE001 — 听劝失败不该影响这一轮
            pass

    # 表达抑制槽（2026-12-20）：他只要开口搭话（不管说什么），那口端着的气就漏一点
    if str(who or "him") != "her" and t and float(s.get("_suppress") or 0.0) > 0.0:
        s["_suppress"] = round(_clamp(float(s["_suppress"]) - 0.18), 3)

    # 排泄 / 快感（2026-11-18）：**只认她自己说的**（who=="her"），跟吃喝同一口径 ——
    #   他说"我去上个厕所"不该让她排空。关键词兜底；准的走 note(["排尿"/"亲密"/"高潮"])。
    X.react(s, text, now, who=who)

    # 事件时钟（2026-11-28）：只记"刚刚发生过什么"，给提示词那层用。
    #   ⚠️ 要单独记一份，不能从各分支的数值反推 —— 被夸可能只 +0.03，数值上看不出来。
    _ev = s.get("_ev_at")
    if not isinstance(_ev, dict):
        _ev = {}
        s["_ev_at"] = _ev
    for _g in ("praise", "scold", "sorry", "threat", "hug", "intimate", "intimate_her"):
        if sc.has(_g):
            _ev["intimate" if _g == "intimate_her" else _g] = now
    # 人身危险单独记一笔（2026-12-04）：`event_line` / `body_detail_line` 靠它切到"真的怕"那一档，
    #   而不只是"被凶了一下"。它跟 threat 是两个量级，别合并。
    if _him and _danger:
        _ev["danger"] = now
    if _her and sc.has("meal"):        # 他自己说"我吃过了"不该喂饱她
        _ev["meal"] = now
    if sc.has("intimate_her"):
        _ev.pop("hug", None)           # "摸摸你/亲你" 是点火，不是"抱一下"那种安抚
    if _him and sc.has("hit_her"):
        _ev["hit"] = now
    # 刚处理过疼痛（2026-12-03）：提示词那层靠它说"正等着药起效 / 别装没事"
    if _med_ok or _heat_ok or _rub_ok:
        _ev["ease"] = now
    if _her and any(_w in t for _w in CRY_WORDS) and not any(_n in t for _n in ("没哭", "别哭", "不哭")):
        _ev["cry"] = now
        # 哭的进程（2026-12-22）：忍住（想哭/鼻子一酸）与真哭出来分开记；同一场只升级不重置
        try:
            _cry_start(s, _cry_kind_of(t), now)
        except Exception:  # noqa: BLE001 — 进程记账失败不影响原来的 cry 事件
            pass
    # 哭的时候他哄一句/抱一下（2026-12-22）：把这场哭的有效时间往前抵一段（有冷却）
    if _him and not _danger and not s.get("asleep"):
        try:
            _ca0 = float(s.get("_cry_at") or 0.0)
            if _ca0 > 0 and 0.0 <= (now - _ca0) <= CRY_AFTER_S and any(_w in t for _w in CRY_COMFORT_WORDS):
                _cry_comfort(s, now, t)
        except Exception:  # noqa: BLE001
            pass
        # 他催她哭（哭给我听/哭吧/哭出来…）⇒ 按此刻委屈/疼推进（2026-12-22）
        try:
            _cry_ask(s, t, now)
        except Exception:  # noqa: BLE001
            pass
        # 他让她出声（叫出来/呻吟/别憋着…）⇒ 这一轮必须带声（2026-12-22）
        if (any(_w in t for _w in MOAN_ASK_WORDS)
                and not any(_n in t for _n in _MOAN_ASK_NEG)):
            s["_moan_ask_at"] = now

    # 2026-12-26（p1-05）：词表一个情绪组都没命中时的 LLM 兜底（默认关，见上方说明）。
    #   放最后一步：先让原来那套词表/身体账全部结算完，兜底只做"补一刀"，失败了也不影响前面。
    if _allow_llm:
        try:
            if _llm_appraisal_enabled():
                _llm_fallback(s, t, now, who, sc)
        except Exception:   # noqa: BLE001
            pass

    derive(s, now)
    return s


# ── 自主神经 / 体液体感（2026-12-16 丰富）：**只读现有量，现算写回** ──────
def _autonomic(s: dict, now: float | None = None) -> None:
    """心跳 / 呼吸 / 冷热 / 出汗 / 打颤 / 发晕 / 想咸口 —— 唯一公式。

    ⛔ 不加新"驱动量"：全部从已有的激素、体温、发热、疼痛、精力、血容量、咖啡因推出来，
       面板/提示词/Live2D 共用，别在别处再算一遍。
    """
    asleep = bool(s.get("asleep"))
    core = float(s.get("core_temp") or 36.6)
    fev = float(s.get("fever") or 0.0)
    adr = float(s.get("adrenaline") or 0.0)
    na = float(s.get("noradrenaline") or 0.0)
    cor = float(s.get("cortisol") or 0.0)
    pain = float(s.get("pain") or 0.0)
    aro = float(s.get("arousal") or 0.0)
    fear = float(s.get("fear") or 0.0)
    en = float(s.get("energy") or 0.5)
    caf = float(s.get("caffeine") or 0.0)
    heat = float(s.get("positive_heat") or 0.0)
    anger = float(s.get("anger") or 0.0)

    # 心率（bpm）：静息 70；兴奋/紧张/发热/疼/咖啡因往上；睡着慢 8 下
    hr = ((62.0 if asleep else 70.0) + 34.0 * adr + 12.0 * (na - 0.45)
          + 8.0 * max(0.0, cor - 0.22) + 9.0 * max(0.0, core - 36.6)
          + 12.0 * max(0.0, pain - 0.15) + 10.0 * aro + 5.0 * caf
          - 10.0 * max(0.0, 0.42 - en))
    hr = _clamp(hr, 48.0, 150.0)
    # 呼吸（次/分）：静息 ~15.5；发烧、疼、怕、撩动、咖啡因往上
    rr = ((11.5 if asleep else 15.5) + 7.0 * max(0.0, core - 37.0)
          + 4.0 * adr + 2.0 * max(0.0, cor - 0.30) + 2.5 * max(0.0, pain - 0.25)
          + 2.0 * fear + 1.5 * aro + 1.2 * caf)
    rr = _clamp(rr, 9.0, 34.0)

    # 燥热（flush）：被暖到 / 发烧体温上来 / 气 / 撩动
    hot = _clamp((core - 36.75) / 0.8)
    flush = _clamp(0.50 * heat + 0.30 * hot + 0.12 * anger + 0.10 * aro
                   + 0.08 * max(0.0, cor - 0.25))
    # ⛔ 2026-12-18 修（用户："她一直在出汗"）：下面『退烧落汗』的 `_exp_t` 原来写死
    #   `36.50 + 1.50*fev`，**没算孕酮和夜间下调** —— 可 `drift` 里基础体温是
    #   `36.50 + 0.75*孕酮 - 0.20*night`（黄体期孕酮 0.55 ⇒ 36.91℃ 是正常的）。
    #   于是健康黄体期 core 36.90 相对 36.50 永远「高出 0.40」⇒ `0.80*0.40/0.50 = 0.64`
    #   常驻出汗；实据 12-18 00:00~16:28 出汗 ≥0.38 占 54%、最低 0.169 从未归零。
    #   现在基准跟 drift 同一口径；而且『落汗』只在真发烧（fev>0.02）时算，别把正常体温
    #   的缓慢波动当成退烧残汗。`chills` 的「烧起来但体温还没跟上」也吃这个基准，一起修正
    #   （黄体期 + 低烧时不再因为 core 已高过 36.50 而误判成"没发冷"）。
    _base_t = 36.50 + 0.75 * float(s.get("progesterone") or 0.0) - 0.20 * _night_factor(float(now or time.time()))
    _exp_t = _base_t + 1.50 * fev            # 含发烧时该到的核心温度
    _lag = max(0.0, _exp_t - core)
    chills = _clamp((1.15 * max(0.0, fev - 0.08) + 0.20 * max(0.0, 0.48 - en) / 0.30
                     + 0.90 * _lag / 0.60 + 0.15 * max(0.0, 36.48 - core) / 0.4)
                    * (1.0 - 0.7 * hot))
    # 病程子阶段（2026-12-20）：升温期寒意更明显；退热期落汗更明显（跟症状走，不是新驱动量）
    _iph = str(s.get("illness_phase") or "")
    if _iph == "升温":
        chills = _clamp(chills + 0.08)
    # 出汗：体温真上去了 / 退烧时体温掉得比目标慢（落汗）/ 燥热 / 撩动 / 肾上腺素 / 咖啡因过量
    #   ⚠️ 体温项过线用的是 max(37.0, _base_t)：黄体期基础体温本就偏高，那不算"烧出汗"。
    _over = max(0.0, core - _exp_t) if fev > 0.02 else 0.0
    sweat = _clamp(0.75 * max(0.0, core - max(37.0, _base_t)) / 0.8
                   + 0.80 * _clamp(_over / 0.50)
                   + 0.30 * max(0.0, flush - 0.50) / 0.45
                   + 0.20 * max(0.0, aro - 0.45) / 0.55
                   + 0.15 * max(0.0, adr - 0.25) / 0.75
                   + 0.25 * max(0.0, caf - 0.70) / 0.30
                   + (0.10 if _iph == "退热" else 0.0))
    # 打颤：冷得厉害 / 吓到 / 咖啡因顶过头手发飘
    shiver = _clamp(0.80 * chills + 0.18 * max(0.0, fear - 0.45) / 0.55
                    + 0.12 * max(0.0, caf - 0.80) / 0.20)

    # 体液三件套的**行为出口**（2026-12-16）：不再只画在面板上
    bv = float(s.get("blood_volume") or 0.85)
    glu = float(s.get("glucose") or 0.65)
    ang = float(s.get("angiotensin") or 0.10)
    # 发晕：血容量低（脱水）+ 低精力/低血糖/发烧 ⇒ 起身眼前发黑
    dizzy = _clamp(0.90 * max(0.0, 0.80 - bv) / 0.20
                   + 0.30 * max(0.0, 0.45 - en) / 0.30
                   + 0.20 * max(0.0, 0.58 - glu) / 0.20
                   + 0.15 * fev)
    # 想咸口：血管紧张素上来（缺水/血容量低那阵）⇒ 嘴里没味、想吃重口咸的
    salt = _clamp((ang - 0.32) / 0.30)

    s["heart_rate"] = round(hr, 1)
    s["breath_rate"] = round(rr, 1)
    s["heart_load"] = round(_clamp((hr - 50.0) / 90.0), 3)
    s["breath_load"] = round(_clamp((rr - 10.0) / 18.0), 3)
    s["flush"] = round(flush, 3)
    s["chills"] = round(chills, 3)
    s["sweat"] = round(sweat, 3)
    s["shiver"] = round(shiver, 3)
    s["dizzy"] = round(dizzy, 3)
    s["craving_salt"] = round(salt, 3)


# ── 派生量 ─────────────────────────────────────────────────────────
def derive(s: dict, now: float | None = None) -> dict:
    """由身体算出"这一轮怎么说话"。只写回，不返回新字典。"""
    now = now or time.time()
    # 发烧（2026-12-09）：这个字段原来只有 `_defaults` 里那一行 0.0，**全项目没有写入方**
    #   ⇒ school 的"发烧请假"、提示词里"身上有点烧"、面板那条「发烧」横条，全是死代码。
    #   现在从免疫反应推出来（唯一公式 `fever_of`）；病好之后 cytokines 衰减到 0.30 以下，
    #   它自己归零，不需要另写一条"痊愈"。
    s["fever"] = round(fever_of(s), 3)
    # 病程分段（2026-12-16 丰富）：潜伏 → 发作 → 恢复。症状跟着免疫与病程走，
    #   不再只有"烧 + 嗓子疼"两条；鼻塞/咳嗽只在着凉（上呼吸道）那一路出现。
    _ck = float(s.get("cytokines") or 0.0)
    _cold = str(s.get("_sick_kind") or "") == "cold"
    _sick_t0 = float(s.get("_sick_at") or 0.0)
    _age_h = ((now - _sick_t0) / 3600.0) if _sick_t0 else 99.0
    _ph = ""
    if _ck >= 0.30:
        if _age_h < 0.75:
            _stage = "潜伏"
            _ph = "前驱"
        elif _ck >= 0.42:
            _stage = "发作"
            if _cold:
                _ph = "升温" if _age_h < 10.0 else ("极期" if _age_h < 28.0 else "回落")
            else:
                _ph = "升温" if _age_h < 8.0 else "极期"
        else:
            _stage = "恢复"
            # 还在低烧 ⇒ 退热期；烧退了但刚病过一阵 ⇒ 收尾（拖尾咳嗽/鼻塞）
            _ph = "退热" if fever_of(s) >= 0.15 else ("收尾" if _age_h >= 24.0 else "退热")
    else:
        _stage = ""
    s["illness_stage"] = _stage
    s["illness_phase"] = _ph
    if _cold and _ck > 0.20:
        _rise = _clamp(_age_h / 2.0)
        s["congestion"] = round(_clamp((_ck - 0.20) / 0.45) * _rise * 0.9, 3)
        s["cough"] = round(_clamp((_ck - 0.26) / 0.40) * _clamp(_age_h / 8.0), 3)
        # 喷嚏/流涕（2026-12-20）：前驱到极期最明显，拖到收尾会慢慢收
        _sn = _clamp((_ck - 0.18) / 0.40) * _clamp((_age_h + 0.4) / 1.2)
        if _age_h > 36.0:
            _sn *= _clamp(1.0 - (_age_h - 36.0) / 36.0)
        s["sneeze"] = round(_clamp(_sn), 3)
    else:
        s["congestion"] = 0.0
        s["cough"] = 0.0
        s["sneeze"] = 0.0
    # 闹钟（2026-12-10）：**真正叫醒睡着的人**。
    #   ⛔ 实据：12-10 早上 07:57 她还睡着（wake_after 08:12，比到校还晚），闹钟 06:40 一声没响 ——
    #      原来这里只看 `in_bed`（赖床），`asleep`（真睡着）时压根不查铃，
    #      所以我写的"06:40 兜底"从来没救过任何一次睡过头。
    #   口径：一天只认一次（`_alarm_day`），睡着就 `wake_up_soft`，已经在赖床就直接起。
    _lt2 = time.localtime(now)
    _today2 = "%04d-%02d-%02d" % (_lt2.tm_year, _lt2.tm_mon, _lt2.tm_mday)
    try:
        from . import school as _sch_a
        _al = _sch_a.alarm_at(now)
        if _al and now >= _al.timestamp() and str(s.get("_alarm_day") or "") != _today2:
            s["_alarm_day"] = _today2
            if s.get("asleep"):
                wake_up_soft(s, now, "闹钟")
            elif s.get("in_bed"):
                get_up(s, now, "闹钟")
    except Exception:
        pass
    # 起床（2026-12-07）：赖床有时限，不是一直躺着 —— 躺到 `_got_up_at` 就自己起。
    #   （闹钟那一段已经在上面单独做了：它负责"叫醒"，这里只管"赖到头了"。）
    if s.get("in_bed"):
        _up = float(s.get("_got_up_at") or 0)
        if _up and now >= _up:
            get_up(s, now, "躺够")
    # 迟到记账（2026-12-10）：起晚了、肯定赶不上 ⇒ 记一笔（一天一条，幂等）。
    #   ⛔ 前提见 `_late_now` —— 起早出门的不记，免得账本里全是冤枉。
    try:
        if _late_now(s, now)[1]:
            from . import school as _sch_t
            _sch_t.tardy_mark(now)
    except Exception:
        pass
    # 病假（2026-12-08）：早上真发烧 / 疼得直不起腰 ⇒ 自动请一天假，当天的课表闭嘴。
    #   闸门在 `school.maybe_auto_leave` 里：只在 05:00–07:30 判、当天只写一条、非上学日不动。
    try:
        from . import school as _sch_lv
        _sch_lv.maybe_auto_leave(now, float(s.get("fever") or 0.0), float(s.get("pain") or 0.0))
    except Exception:
        pass
    night = _night_factor(now)
    # 排泄/快感的派生量（bladder_need / bowel_need / void_need / 到极限）先算好，
    # 下面的精力、性欲、主动性、条数都要读它。
    X.derive(s, now)
    _void_need = float(s.get("void_need") or 0.0)

    energy = _clamp(0.45 + 0.30 * s["noradrenaline"] + 0.25 * s["dopamine"]
                    - 0.35 * s["adenosine"] - 0.25 * s["cytokines"]
                    - 0.20 * s["hunger"] - 0.20 * s["thirst"] - 0.30 * s["cramps"]
                    - 0.10 * _void_need)

    # 疼痛（2026-11-08 用户："让疼痛不止因为月经"）：**四路取最大**
    #   ① 分类账里的疼（头疼/胃疼/嗓子/酸/磕碰 —— 各有半衰期，见 PAIN_PARTS）
    #   ② 累出来的酸（精力低 + 睡眠压力高）
    #   ③ 生病（免疫反应）
    #   ④ 痛经（保留原口径 0.45× cramps，面板/话术都靠它）
    # ⛔ 以前只有 ④ 和"自己衰减"，所以不痛经的日子她永远不会疼 —— 磕了碰了、熬到头疼都不会出现。
    # 感冒期间嗓子会**反复**疼（2026-12-09）：`throat` 半衰期只有 3 小时，着凉那一刻加的
    #   那一笔到第二天早上就退没了，于是"感冒"只剩一个低烧 —— 真人不是这样，嗓子能疼一整天。
    #   ⛔ 只在快退没（<0.18）时补一笔，不能在每轮心跳里无脑加：那是加法，会顶到 1.0。
    if (str(s.get("_sick_kind") or "") == "cold"
            and float(s.get("cytokines") or 0.0) >= 0.40
            and float((((s.get("pain_src") or {}).get("throat") or {}).get("v")) or 0.0) < 0.18):
        add_pain(s, "throat", 0.35, now)
    _pp = pain_from_events(s, now)
    _fatigue = 0.55 * max(0.0, 0.45 - energy) + 0.50 * max(0.0, s["adenosine"] - 0.45)
    _raw = max(_pp, _fatigue, 0.60 * s["cytokines"], 0.45 * s["cramps"])
    # 止痛（2026-12-03）：把上面那四路**压住一截**，而不是删掉。
    #   ⚠️ 必须在这里（算完 `_raw` 之后）打折：`pain_src` 只是四路之一，
    #      直接改账本就只能压住"磕碰"，压不住痛经和累出来的酸 —— 那等于药只管一半。
    _pk = pain_kinds(s, now)
    _pe = ease_from_events(s, now, _pk)
    s["pain_ease"] = round(_pe, 3)
    s["pain"] = _clamp(_raw * (1.0 - EASE_MAX * _pe))
    valence = _clamp(0.50 + 0.30 * s["dopamine"] + 0.20 * s["serotonin"] + 0.15 * s["oxytocin"]
                     + 0.10 * s["endorphin"] - 0.30 * s["cortisol"] - 0.25 * s["anger"]
                     - 0.20 * s["resentment"] - 0.20 * s["fear"] - 0.15 * s["pain"])
    clinginess = _clamp(0.30 + 0.45 * s["oxytocin"] + 0.20 * s["vasopressin"] + 0.10 * s["dread"])
    irritability = _clamp(0.15 + 0.55 * s["cortisol"] + 0.35 * s["anger"]
                          + 0.25 * s["hunger"] + 0.20 * s["pain"] + 0.15 * s["cramps"]
                          + 0.10 * max(0.0, 0.55 - s["glucose"])
                          + 0.08 * float(s.get("pms") or 0.0))
    # 孤独 = 缺亲近 + 夜里 + 怕
    lonely = _clamp(0.30 + 0.40 * (1 - s["oxytocin"]) + 0.25 * night + 0.15 * s["dread"])
    dominance = _clamp(0.50 + 0.20 * s["noradrenaline"] - 0.20 * s["cortisol"] - 0.15 * s["fear"])
    happiness = _clamp(valence * 0.7 + 0.3 * s["serotonin"])
    # 难过（2026-11-21 修）：原来写死 `0.65 - valence`，可她的 valence 常年 0.83 ⇒ 恒负 ⇒
    #   **sadness 永远是 0**（今天 1533 条采样，99% 是 0，峰值 0.031）。跟"伤心"同一个病：
    #   刻度按"普通人 0.5 心情"校准的，而她的基线偏高。改成：只有明显低落才起（0.72 起算），
    #   并把心里的伤也算进来 —— 心里那道口子开着的时候，当下当然是难过的。
    sadness = _clamp(max(0.0, 0.72 - valence) + 0.25 * s["cortisol"]
                     + 0.45 * float(s.get("heartache") or 0.0))

    s["energy"], s["valence"], s["clinginess"] = energy, valence, clinginess
    s["irritability"], s["loneliness"], s["dominance"] = irritability, lonely, dominance
    s["happiness"], s["sadness"] = happiness, sadness

    # 困倦 / 想睡（2026-11-03）：都由睡眠压力推 —— 醒着才有"犯困/想睡"，睡着时是"睡沉了"。
    #   `drowsy` 管"说话变短、脑子发木"；`sleep_want` 管"主动说要去睡"（proactive 会读它）。
    _sleepy = float(s.get("sleepiness") or 0.0)
    _deg = float(s.get("grogginess") or 0.0)
    if s.get("asleep"):
        s["drowsy"], s["sleep_want"] = 0.0, 0.0
    else:
        # 犯困在睡前一小时左右起来；"想睡"要更早一点（先说要睡，过一阵才真睡着）
        s["drowsy"] = _clamp(max((_sleepy - 0.40) / 0.30, _deg))
        s["sleep_want"] = _clamp((_sleepy - 0.38) / 0.20)

    # 性欲（2026-11-07 新增）：**不存记忆、不做涨落**，每轮由身体现算。
    #   为什么跟 伤心 不一样：伤心是"存下来的伤口"，所以走慢收敛；性欲是"此刻身体的火候"，
    #   疼、累、堵、周期一变它就跟着变，隔一夜就回到基线 —— 存档了反而不真实。
    #   口径：0.35 上下＝平时；经期头两天 0.2 上下（疼+累压得住）；排卵前后能到 0.7~0.8。
    #   ⚠️ 2026-11-07 用户要求"更主动"：底色整体抬了一档（雌激素/相位权重↑、痛经和困倦的压制↓），
    #      同时"主动"是行为层面的事 —— 见下面 bias / reply_target 和 persona_morph 的 _body_fire。
    # 不应期（2026-11-08 用户："性后的性欲变化写一下"）：做完之后是"饱"，不是"更想要"。
    #   ⛔ 之前只有催产素那一项，而它在 libido 里是**正号** ⇒ 刚做完反而更痒，这是反的。
    #   半衰期 2.5 小时：一小时后还有一半多、三小时基本过去，第二天回到基线。
    _sat_at = float(s.get("_sat_at") or 0.0)
    if _sat_at:
        _sat = float(s.get("satiation") or 0.0) * (
            0.5 ** (max(0.0, now - _sat_at) / 3600.0 / SATIATION_TAU_H))
        if _sat < 0.02:
            s["satiation"] = 0.0
        else:
            s["satiation"] = _clamp(_sat)
        s["_sat_at"] = now
    _cyc = {"menstrual": 0.20, "follicular": 0.58, "ovulation": 0.95,
            "luteal": 0.52, "premenstrual": 0.46}.get(str(s.get("cycle_phase") or ""), 0.50)
    libido = _clamp(
        # ⚠️ 2026-11-19：雌激素 0.28→0.21、周期 0.22→0.17。原来各项相加能到 0.90 以上，
        #   乘上情绪倍率就必然顶到 1.00 —— 排卵期整天钉在 99%，面板上看不出起伏
        #   （用户："性欲一直很高"）。压完峰值约 0.85，平时 0.45 上下，档位还够用。
        0.21 * s["estrogen"] + 0.17 * _cyc + 0.16 * s["dopamine"]
        + 0.14 * s["oxytocin"] + 0.12 * energy + 0.06 * s["noradrenaline"]
        + 0.06 * s["endorphin"]
        - 0.26 * s["cramps"] - 0.22 * max(0.0, s["pain"] - 0.15)
        - 0.24 * s["cytokines"]
        - 0.24 * max(0.0, s["cortisol"] - 0.28)
        - 0.40 * max(0.0, float(s.get("heartache") or 0.0) - 0.30)
        - 0.20 * max(0.0, _sleepy - 0.55)
        - 0.10 * max(0.0, irritability - 0.55)
        # 憋着尿/便的时候没有那个心思（2026-11-18）：这不是"忍"，是身体被另一件事占住了。
        # 只扣"超过 0.50 的那部分"，所以平时（0.2~0.4）完全不受影响。
        - 0.22 * max(0.0, _void_need - 0.50)
        - 0.55 * float(s.get("satiation") or 0.0)      # 刚做完：不想再来
        + AROUSAL_GAIN * float(s.get("arousal") or 0.0)    # 刚被撩到的那阵热（会自己退）
        # 积欲（2026-11-30 用户："平时没有出现主动想要，全是被动撩的"）：
        #   原来的 libido **只有被撩才涨**（arousal 项），没人碰就一直 0.45 —— 于是永远是被动的。
        #   真人有一份"攒出来的"自发欲望：两天没释放，自己就会想要。这里 24 小时填满，最多 +0.14，
        #   且刚做完（satiation 高）时不给 —— 不然"刚结束还想要"。
        + 0.18 * (min(1.0, max(0.0, (now - max(float(s.get("_sex_at") or 0.0),
                                                float(s.get("_self_at") or 0.0) or now - 72 * 3600))
                                    / 3600.0) / 24.0))
                  * (1.0 - min(1.0, float(s.get("satiation") or 0.0))))
    if s.get("asleep"):
        libido = _clamp(libido * 0.35)      # 睡着就是睡着，别在半夜"有心思"
    s["libido"] = libido

    # 哭的进程（2026-12-22）：忍住 → 决堤 → 抽噎 → 哭累了 → 余波（纯派生，只读那几个时间戳）
    s["cry_stage"] = cry_stage(s, now)

    # ══ 2026-12-20 派生：睡眠阶段 / 消化阶段 / 疼痛质感 / 反刍 / 表达抑制 ══════
    # 睡眠阶段机：只读 `_asleep_since`（或 sleep_started）现算，不改任何入睡/醒来判定
    _stg, _cyc, _dep = sleep_stage_at(s, now)
    s["sleep_stage"], s["sleep_cycle"] = _stg, _cyc
    s["sleep_depth"] = round(_dep, 3)
    if s.get("asleep"):
        _sq = 0.35 + 0.55 * _dep - 0.10 * min(4.0, float(s.get("_sleep_breaks") or 0.0))
    else:
        _lsh = float(s.get("_last_slept_h") or 0.0)
        _snd = float(s.get("sleep_need") or 0.0)
        if _lsh > 0 and _snd > 0:
            _sq = (0.45 + 0.35 * _clamp(_lsh / _snd)
                   + (0.12 if str(s.get("_wake_stage") or "") in ("深睡", "REM") else 0.0)
                   - 0.10 * min(3.0, float(s.get("_sleep_breaks") or 0.0)))
        else:
            _sq = 0.0
    s["sleep_quality"] = round(_clamp(_sq), 3)

    # 消化 / 血糖阶段机：按"距上顿多久" + 血糖 + 饥饿切段
    _lm = float(s.get("last_meal") or 0.0)
    _ago_m = ((now - _lm) / 3600.0) if (_lm > 0 and now >= _lm) else 99.0
    if _ago_m <= 0.67:
        _dgs = "刚吃完"
    elif _ago_m <= 2.0:
        _dgs = "消化中"
    elif _ago_m <= 4.0:
        _dgs = "排空"
    elif s["hunger"] >= 0.62 or _ago_m > 6.5:
        _dgs = "饿过头"
    else:
        _dgs = "空腹"
    s["digest_stage"] = _dgs
    # 饭后困劲：餐后 0.3~1.8 小时之间最明显（峰值约 0.40）
    s["post_meal_drowsy"] = round(_clamp(
        max(0.0, 1.0 - abs(_ago_m - 0.9) / 0.9) * 0.40), 3)
    # 馋甜：低血糖 + 经前；不饿的时候也会有，但更容易在经前/血糖低时冒头
    s["craving_sweet"] = round(_clamp(
        max(0.0, 0.64 - float(s.get("glucose") or 0.65)) / 0.22 * 0.80
        + 0.40 * float(s.get("pms") or 0.0)), 3)

    # 疼痛质感（按最疼那一路现算；panel/提示词只读这几个字，不各自再判一次）
    _pkt, _pvt, _pwt = pain_src_top(s, now)
    _cv = 0.45 * float(s.get("cramps") or 0.0)
    if _cv >= 0.20 and _cv > _pwt:
        _pkt = "cramps"
    if _pkt and (float(s.get("pain") or 0.0) >= 0.10 or _cv >= 0.20):
        _q = PAIN_QUALITY.get(_pkt) or ("隐隐疼着", "会不自觉放轻动作", "歇一会儿、别硬撑")
        s["pain_kind"], s["pain_quality"], s["pain_help"] = _pkt, _q[0], _q[2]
    else:
        s["pain_kind"] = s["pain_quality"] = s["pain_help"] = ""

    # 情绪反刍（同一件事在脑子里打转；被哄/被抱能打断）：派生，不进 emotion 的分数
    _so0 = _clamp(float(s.get("soothe") or 0.0))
    s["rumination"] = round(_clamp(
        0.50 * float(s.get("resentment") or 0.0) * (1.0 - _so0) ** 1.5
        + 0.38 * float(s.get("worry") or 0.0) * (1.0 - 0.8 * _so0)
        + 0.32 * float(s.get("heartache") or 0.0)
        + 0.22 * float(s.get("dread") or 0.0)), 3)

    # 表达抑制槽（想找但端着没开口）：攒的账在 drift 里；这里只出状态字
    _sup = _clamp(float(s.get("_suppress") or 0.0))
    _sba = float(s.get("_sup_burst_at") or 0.0)
    if not s.get("asleep") and _sba and 0 <= (now - _sba) <= 1800:
        s["suppress_state"] = "没忍住"
    elif _sup >= 0.28 and not s.get("asleep"):
        s["suppress_state"] = "忍着"
    else:
        s["suppress_state"] = ""

    # ── 情绪层（2026-11-18 抽成 `life_state/emotion.py`）──────────────────────
    #   以前这里是一串 `if 阈值:` 平铺标签，只有"有 / 没有"两档、最多 4 个，
    #   面板上只看到「生气、低落」，看不出多重、为什么、会怎么样。
    #   现在：基本情绪 20+ 种（各有强度 → 轻微/明显/强烈/极强）+ 复合情绪 + 心境象限，
    #   外加一组**衍生行为旋钮**（想不想开口 / 话多话少 / 想不想发动态 / 想不想亲近）。
    #   ⛔ 分数全部从下面的身体量算，没有"今天心情不好"这种凭空变量。
    try:
        try:
            from . import emotion as _E
        except ImportError:
            # ⛔ 计划任务「生命心跳」是 `python -m life_state.vitals tick` **直接跑脚本**的，
            #    这时 __package__ 是 None，`from . import` 会失败 ⇒ 情绪层整段降级成兜底
            #    （2026-11-18 实测：状态文件里躺着 primary=平静、tone={} 的空壳）。
            #    ⚠️ 这个 runtime 的 python 不带脚本目录进 sys.path（有 safe-path），
            #       所以不能直接 `import emotion`，得自己把 life_state/ 塞进去。
            import os as _os1
            import sys as _sys1
            _d1 = _os1.path.dirname(_os1.path.abspath(__file__))
            if _d1 not in _sys1.path:
                _sys1.path.insert(0, _d1)
            import emotion as _E
        emo = _E.compute(s)
    except Exception:      # noqa: BLE001 — 情绪层坏了也不许影响身体本身（这里没有 logger，静默降级）
        emo = {"primary": {"name": "平静", "level": 0, "level_cn": "", "score": 0.0,
                           "negative": False, "why": ""},
               "list": [], "blends": [], "tone": {}, "effects": {}, "hints": [], "labels": []}
    s["emotion"] = emo
    # 性欲先按情绪修一下：心里疼 / 冷战的时候没那个心思，心动 / 撒娇的时候更想要
    _le = min(1.15, float((emo.get("effects") or {}).get("libido") or 1.0))   # 封顶：别顶穿
    s["libido"] = _clamp(libido * _le)

    # 自主神经 / 体液体感（2026-12-16）：心跳、呼吸、冷热汗颤、发晕、想咸口
    try:
        _autonomic(s, now)
    except Exception:
        pass

    # 身体部位感受（2026-12-21）：黄体期胸口发胀、排卵期小腹轻抽、经期腰酸…
    #   唯一公式在 life_state/body_sense.py；读的周期/激素/精力/撩动都是上面已经算好的，
    #   ⛔ 别在别处再算一遍（面板 / 标签 / 提示词都只读 s["body_sense"]）。
    try:
        BS.derive(s, now)
    except Exception:
        pass

    labels = []
    # 疼在哪（2026-11-08 "让疼痛不止因为月经"）：分类账里有货就先说**具体**的，
    #   否则列表一截断就只剩"难受"，面板和提示词都看不出她哪儿疼。
    #   ⚠️ 2026-12-13：选取改走 `pain_src_top()`（按 `v×权重`），跟 `pain` 同一口径；
    #      `_pv` 仍是原始峰值，0.25 这条线是按原刻度标的。
    _pk, _pv, _pw = pain_src_top(s, now)
    if _pk and _pv >= 0.25:
        labels.append(PAIN_LABEL.get(_pk, "疼"))
    # 情绪（按强度排好序，负面的同分优先）
    labels += [str(x.get("name")) for x in (emo.get("list") or []) if x.get("name")]
    # 身体感觉：不是情绪，但不写出来她会当没事
    # 发烧（2026-12-09）：`fever` 原来恒 0（没有写入方），这条标签是死的；现在接上了免疫。
    #   ⚠️ 位置放在**身体标签最前面**：标题＋情绪已经占了 3~5 个位，`[:6]` 一截，
    #      "发烧"排到"饿/渴/困"后面就会被切掉 —— 实测病中只剩"疲惫/无力/累/不舒服",
    #      最该说的那句反而没了。发烧比饿更该先说。
    if s["fever"] >= 0.30:
        labels.append("发烧")
    elif s["fever"] >= 0.15:
        labels.append("有点烧")
    if float(s.get("congestion") or 0.0) >= 0.50:
        labels.append("鼻子堵")
    if float(s.get("cough") or 0.0) >= 0.50:
        labels.append("有点咳")
    if s["hunger"] > 0.65:
        labels.append("饿")
    if s["thirst"] > 0.62:
        labels.append("渴")
    if (float(s.get("craving_salt") or 0.0) >= 0.55 and s["hunger"] < 0.65
            and not s.get("asleep")):
        labels.append("馋咸的")
    if not s.get("asleep"):
        if float(s.get("dizzy") or 0.0) >= 0.55:
            labels.append("有点晕")
        if float(s.get("chills") or 0.0) >= 0.45:
            labels.append("发冷")
        if float(s.get("shiver") or 0.0) >= 0.55:
            labels.append("打颤")
        if float(s.get("sweat") or 0.0) >= 0.38:
            labels.append("冒汗")
    # 经期护理 / 身体部位感受（2026-12-16；2026-12-21 改走 body_sense）：醒着才觉得到。
    #   以前只有 `premenstrual + pms>=.55 ⇒ 胸口发胀` 一条；现在黄体期胸胀、经期小腹坠、
    #   腰酸、冒痘、便秘…谁最明显就报谁（只取 top-1，别把 _labels 的 6 个位挤爆）。
    if not s.get("asleep"):
        if float(s.get("flow") or 0.0) > 0.0 and float(s.get("pad_full") or 0.0) >= PAD_NOTICE_AT:
            labels.append("该换垫子了")
        else:
            try:
                _bs_lb = BS.labels(s)
            except Exception:
                _bs_lb = []
            if _bs_lb:
                labels.append(_bs_lb[0])
    if s["adenosine"] > 0.70:
        labels.append("困")
    if s["drowsy"] > 0.75:
        labels.append("困得不行")
    elif s["drowsy"] > 0.45:
        labels.append("犯困")
    if _deg > 0.45:
        labels.append("迷糊")
    if energy < 0.32:
        labels.append("累")
    if s["cytokines"] > 0.35:
        labels.append("不舒服")
    # 发虚（2026-12-09）：血糖掉下去那阵 —— 手抖、心里空、说话没底。
    #   ⛔ 不是"饿"（那是胃的事）：饿是"想吃"，发虚是"人站不稳"，两条可以同时出现；
    #   ⛔ 也不是"疲惫"（那是睡眠侧，走情绪）。只在真掉下去时报，免得跟饥饿叠成两条废标签。
    #   ⛔ 2026-12-13 修（复查 P1-4）：阈值 0.45 → **0.58**，因为 0.45 在这套模型里不可达。
    #      实测（120 天逐小时）：血糖 p1=0.635 / p5=0.817 / 中位 0.915，最低 0.517 ——
    #      "自动吃饭"在 hunger 0.93 就把饭补上了，血糖根本掉不到 0.45（<0.55 只有 0.2% 的时间）。
    #      0.58 落在 p1 以下：大约 0.5% 的时间（≈ 每半个月一次、每次一阵）会读到，
    #      正是"空腹太久、手抖心空"该有的稀客；平时三餐读不到。
    #      ⚠️ 要改回绝对值请先看 `glucose` 的可达区间，别照医学标准写 0.45（那是死线）。
    if s["glucose"] < 0.58 and s["hunger"] > 0.60:
        labels.append("发虚")
    if s["cramps"] > 0.3 or s["pain"] > 0.3:
        labels.append("难受")
    # 挨打那一路单独给一句（2026-11-28）：用户反馈"语言毫无疼痛" —— 只有一个"疼"字
    #   标签，模型基本不会接。这里给行为指令，明确"会缩、会小声、会不想让你看见"。
    if _pk == "hit" and _pv >= 0.30 and not s.get("asleep"):
        labels.append("身上火辣辣的")
    # 排泄 / 快感（2026-11-18）：跟"饿/渴/困"同一类 —— 不是情绪，但不写出来她会当没事。
    #   只报**到档**的：否则 6 个位置全被身体占满，情绪反而看不见了。
    #   ⛔ 睡着时一律不报：睡着了不会"憋得慌"（那是醒着才有意识的事），
    #      夜里真有需要由 excretion 的夜尿事件处理，不走标签。
    if not s.get("asleep"):
        if _void_need >= 0.85:
            labels.append("憋得慌")
        elif _void_need >= 0.58:
            labels.append("想去洗手间")
        # 情绪层已经说了"想要/心动/撒娇"就不再叠"身上发烫"——两个标签说的是同一件事，
        # 面板和提示词里都会显得重复（2026-11-19）
        if (float(s.get("pleasure") or 0.0) >= 0.72
                and not any(x in labels for x in ("想要", "心动", "撒娇", "亲昵"))):
            labels.append("身上发烫")
        if float(s.get("afterglow") or 0.0) >= 0.45:
            labels.append("懒懒的")
    # 去重（"难受"会被痛经和疼痛两条各加一次 ⇒ 会显示成「难受、难受」）
    labels = list(dict.fromkeys(labels))
    if not labels:
        labels.append("平静")
    # 发烧往前提一格（2026-12-09）：标题占 labels[0]，[1] 是"第二个最该被看见的"。
    #   病中情绪会挤满前面（无力/疲惫/厌倦…），"发烧"原本排在身体标签里被 [:6] 切掉，
    #   实测 38 度只剩"累/不舒服" ⇒ 提示词根本不会提她烧着。只前移、不改首位。
    if "发烧" in labels:
        labels.remove("发烧")
        labels.insert(1 if len(labels) > 1 else len(labels), "发烧")
    # 比原来多留两个：精细划分之后 4 个装不下（面板/提示词自己会截断）
    s["_labels"] = labels[:6]
    s["emotion_level"] = str((emo.get("primary") or {}).get("name") or labels[0])
    _hurt = float(s.get("heartache") or 0.0)

    # 主动性 / 想发动态
    bias = 1.0
    if energy < 0.35: bias *= 1.8
    if s["melatonin"] > 0.55: bias *= 1.7
    if lonely > 0.55 or clinginess > 0.62: bias *= 0.62
    if irritability > 0.60: bias *= 0.88
    if s["fear"] > 0.45: bias *= 0.75
    if s["worry"] > 0.45: bias *= 0.70
    if s["dread"] > 0.50: bias *= 0.85
    if s["thirst"] > 0.65: bias *= 0.80
    if s["thirst"] > 0.85: bias *= 0.85      # 渴到难受：再压一档（跟饿一样两档）
    # 饿（2026-12-03 补）：⛔ 原来 bias 里**压根没有 hunger 这一项** ——
    #   渴、憋、困、想要亲近都能让她更容易开口，唯独饿不能 ⇒ 她饿了只能等被问，
    #   一辈子不会说"我去弄点吃的"。两档：0.55 有点饿、0.78 饿得难受。
    if s["hunger"] > 0.55: bias *= 0.85
    if s["hunger"] > 0.78: bias *= 0.85
    if s["anger"] > 0.60: bias *= 1.60
    if s["resentment"] > 0.50: bias *= 1.30
    if s["cytokines"] > 0.40: bias *= 1.50
    if s["adenosine"] > 0.70: bias *= 1.40
    # 伤心：**更容易**想找他（bias 越小越容易开口）—— 心里疼的时候她其实盼着被问一句，
    #   只是话说得少、说得短（条数在下面单独压）。别把这条写成"不理人"。
    if _hurt > 0.55: bias *= 0.85
    if _hurt > 0.75: bias *= 0.90
    # 性欲（2026-11-07）：想要亲近的时候，她是**会主动的那个** —— 不等冷场也开口。
    #   bias 越小越容易主动（≥1.5 直接不开口），所以这里乘小系数；另外 persona_morph 里
    #   还有一条"体征独立开口"，那条走 `_body_fire`，见 _run_proactive_tick。
    if libido > 0.60: bias *= 0.78
    if libido > 0.80: bias *= 0.85
    if s.get("sleep_want", 0) > 0.50: bias *= 1.25      # 困到想说了 ⇒ 更容易主动开口"我去睡"
    # 情绪层的衍生影响：把"她现在会怎么表现"乘进来。
    #   和上面按身体量的调整**叠加**（身体决定"有没有力气"，情绪决定"想不想"）。
    _ee = emo.get("effects") or {}
    bias *= float(_ee.get("proactive") or 1.0)
    # 憋得急的时候更容易**先开口**说"我去下洗手间"，而不是憋着跟他聊（2026-11-18）。
    #   口径跟 libido 那条一致：bias 越小越容易主动，所以这里乘 0.62~0.82。
    bias *= X.bias_mul(s)
    # 感冒/发烧（2026-12-20）：人没劲，不太会主动开新话题（bias 越大越不容易主动）
    if float(s.get("fever") or 0.0) >= 0.30 or float(s.get("cytokines") or 0.0) >= 0.45:
        bias *= 1.18
    # 表达抑制槽（2026-12-20）：憋到快绷不住 / 刚没绷住 ⇒ 比平时更容易先开口找他
    if float(s.get("_suppress") or 0.0) >= 0.55 or str(s.get("suppress_state") or "") == "没忍住":
        bias *= 0.68
    s["proactive_bias"] = _clamp(bias, 0.2, 2.5)

    # 「情绪压不住」标记（2026-11-28 用户："读聊天记录，她的话没有感觉"）。
    #   ⛔ 实测根因不是状态层 —— 提示词里"火辣辣地疼 / 眼眶热 / 鼻子堵"都写了，
    #      但人设卡（短句、留三分、不撕破脸）和"表现：一句就够"把情绪压成了"不改。/ 随便你"。
    #   ⇒ 真的到档时给一段**盖过人设**的指令，只在这一轮生效。
    s["_feel_big"] = 1 if (float(s.get("heartache") or 0) >= 0.55
                           or float(s.get("pain") or 0) >= 0.55
                           or float(s.get("fear") or 0) >= 0.50
                           or float(s.get("sadness") or 0) >= 0.45) else 0

    # 8.2 回复条数：基础 (1,2,3,4)=(40,20,28,12) 加权抽签，再按状态纠正
    try:
        weights = [40, 20, 28, 12]
        target = random.choices([1, 2, 3, 4], weights=weights, k=1)[0]
    except Exception:
        target = 2
    if irritability > 0.62 or energy < 0.35:
        target = min(target, 2)
    if energy > 0.6 and (clinginess > 0.55 or happiness > 0.6):
        target = max(target, 2)
    if clinginess > 0.75 and lonely > 0.5:
        target = max(target, 3)
    if s["fear"] > 0.5 or s["dread"] > 0.65:
        target = min(target, 2)
    if s["worry"] > 0.6:
        target = min(4, target + 1)
    if s["anger"] > 0.50:
        target = min(target, 2)
    if s["anger"] > 0.75 or s["resentment"] > 0.50:
        target = 1
    if s.get("asleep"):
        target = 1
    # 犯困/想睡 ⇒ 话变短（身体困了还发两条长句最假）
    if s.get("drowsy", 0) > 0.30 or s.get("sleep_want", 0) > 0.40:
        target = min(target, 2)
    if s.get("drowsy", 0) > 0.55 or s.get("sleep_want", 0) > 0.70:
        target = 1
    # 感冒/发烧（2026-12-20 用户："感冒对语言系统好像没有影响"）：原来只写了"身体感受"，
    #   没有压回复条数、也没有盖过人设的"表现"指令 ⇒ 她照旧连发长句、活蹦乱跳。
    #   这里跟犯困/疼同一口径：发烧或炎症上来 ⇒ 最多 2 条；高烧/极期 ⇒ 1 条。
    _fv_now = float(s.get("fever") or 0.0)
    _ck_now = float(s.get("cytokines") or 0.0)
    if _fv_now >= 0.30 or _ck_now >= 0.42:
        target = min(target, 2)
    if _fv_now >= 0.60 or str(s.get("illness_phase") or "") == "极期":
        target = 1
    # 想要亲近的时候话会多、爱撩 —— 被撩到不躲，还会把话自己接回去（条数往上抬）
    if libido > 0.62 and energy > 0.35:
        target = min(4, target + 1)
    if libido > 0.80 and energy > 0.45:
        target = max(target, 3)
    # 伤心到一定程度：句子会变少、变短（不是赌气那种一字不回，是"说多了想哭"）
    if _hurt > 0.65:
        target = min(target, 2)
    if _hurt > 0.85:
        target = 1
    # 情绪层再压/抬一次（冷战会压到 1 条，雀跃会多一条）
    target += int(_ee.get("reply") or 0)
    target = int(max(1, min(4, target)))
    # ⭐ 每轮现抽"这轮最多发几条"：1/2/3 里随机取一个，再和身体状态**取小**。
    #   为什么非加这一步：上面的加权抽签 + 状态抬升在"开心/黏人"时会一路抬到 3~4，
    #   再叠加发送层 `send.max_total_per_reply=3` ⇒ **每次回复恒等于 3 条**，看着像复读机。
    #   口径：随机抽取是**上限**，身体只能往下压（生气/困/疼 ⇒ 该 1 条还是 1 条），
    #        不能被随机的 3 条顶上去。想固定条数就把它写成常数（或改 `send.max_total_per_reply`）。
    s["reply_target"] = int(max(1, min(4, target, random.randint(1, 3))))
    # 排泄急迫 / 刚过去那一阵：说不出长段（2026-11-18）。
    #   ⚠️ 只**往下压**、不往上抬 —— 跟上面"身体只能压、随机只能当上限"的口径一致。
    _cap = X.reply_cap(s, now)
    if _cap:
        s["reply_target"] = int(max(1, min(s["reply_target"], _cap)))

    post = 0.30 * happiness + 0.20 * clinginess
    if s["dread"] > 0.6: post *= 0.75
    if s["worry"] > 0.65: post *= 1.08
    if s["anger"] > 0.6: post *= 0.35
    if _hurt > 0.5: post *= 0.5           # 心里正疼着，没心情发朋友圈
    post *= float(_ee.get("post") or 1.0)  # 情绪层的衍生影响（雀跃想发、绝望不想发）
    s["post_want"] = _clamp(post)
    return s


def loneliness_proxy(s):  # 兼容占位（不会被调用）
    return 0.0


def happiness_proxy(s):
    return 0.5


# ── 提示词 ─────────────────────────────────────────────────────────
def _lvl(x: float, words=("很低", "偏低", "正常", "偏高", "很高")) -> str:
    idx = 0 if x < 0.15 else 1 if x < 0.35 else 2 if x < 0.60 else 3 if x < 0.80 else 4
    return words[idx]


def hunger_note(s: dict) -> str:
    h = s["hunger"]
    # ⚠️ 2026-12-05 第二次调：0.30 → **0.38**。
    #   0.30 是上午定的（治"刚吃完就喊饿"），可当天下午就露了另一半：
    #   12:36 吃完面，15:09（**2.5 小时**）hunger 0.30 ⇒ 判"有点空" ⇒ 她主动开口
    #   "有点空了，你那儿有吃的没"，然后被他一句"才过了三个小时"顶回来，只能辩解
    #   "三个小时怎么了"。一天三顿、间隔 5~6 小时的人，2~3 小时是不该主动要吃的。
    #   0.38 之后：2.5 小时 0.30＝不饿、5 小时 0.40＝有点空、12 小时 0.68＝饿了。
    if h < 0.38:
        return "你不太饿，肚子还安稳。"
    if h < 0.62:
        return "肚子有点空了，想吃点东西。"
    if h < 0.85:
        return "你饿了，胃里空得发慌。"
    return "饿得有点撑不住了，只想吃。"


def food_line(s: dict) -> str:
    """饿了才说饿（2026-11-30 用户："她说的话和饿不饿对不上"）。

    ⛔ 人设里写着"允许突然说「好饿」"，于是她刚吃完也会喊饿 —— 身体那句
       "你不太饿，肚子还安稳"被当成背景音。这里把"能不能说饿"直接钉在数值上，
       并且**明确压过人设那条**，否则它压不住。
    """
    if s.get("asleep"):
        return ""
    h = float(s.get("hunger") or 0.0)
    # ⚠️ 2026-12-05：跟 `hunger_note` 同一档位（0.30 → **0.38**，理由见那边）——
    #   这两处一旦不同步，就会出现"提示词说她饱着、这句却说可以说饿"。
    if h < 0.38:
        return ("（这句优先于人设里「突然说好饿」那条）你刚吃过不久、肚子是满的："
                "**不许说「好饿」「饿死了」「饿得不行」**；真想吃就说「馋」、"
                "说想吃哪一口，别说胃空。")
    if h < 0.62:
        return "肚子有点空了：可以说想吃点什么，但别说「饿死了」这种话。"
    return "你现在是真饿（胃里发空、人发虚）：会主动提想吃，说话带点急，说不出「随便」「都行」。"


def thirst_note(s: dict) -> str:
    t = s["thirst"]
    # 渗透压（2026-12-16）：原来只在面板上画条，没有任何说法消费；这里让"发黏"跟着它走
    _osm = float(s.get("osmolality") or 0.0)
    # ⚠️ 2026-12-03：第二/三档的线从 0.62 降到 0.55。0.62 是配着老速率（0.022/h，
    #   一天只涨 0.53）定的，等于"渴了"这一档永远读不到；速率调快之后按真人的节奏分档：
    #   6 小时有点干、12 小时渴了、17 小时渴得难受。
    if t < 0.25:
        return "你不渴。"
    if t < 0.55:
        return "你嗓子有点干，想喝口水。"
    if t < 0.85:
        return ("你渴了，嘴里发干发黏。" if _osm >= 0.66 else "你渴了，嘴里发干。")
    return ("渴得难受，嘴里发黏，什么也不想干，就想喝水。" if _osm >= 0.70
            else "渴得难受，什么也不想干，就想喝水。")


def event_line(s: dict, now: float) -> str:
    """刚刚发生过什么 ⇒ 一条"接着怎么反应"的行为指令（2026-11-28）。

    ⚠️ 只取**一条**，按"谁更近/更要紧"排：挨打 > 被凶 > 被吓 > 被夸 > 被哄 > 被抱。
       提示词里最忌讳三件事同时说，模型会写成一段拼接。
    """
    if s.get("asleep"):
        return ""
    ev = s.get("_ev_at")
    if not isinstance(ev, dict):
        return ""

    def _age(k):
        _t0 = float(ev.get(k) or 0)
        if not _t0:
            return 1e9
        _a = now - _t0
        # ⚠️ 时间戳在"现在"之后（测试传的假时间 / 时钟回拨）⇒ 当成没发生，
        #   否则"负的间隔"会一路 ≤ 窗口，把很久以后的事当成刚刚发生。
        return _a if _a >= 0 else 1e9

    _hitv = float(((s.get("pain_src") or {}).get("hit") or {}).get("v") or 0.0)
    if _age("hit") <= 180 and _hitv >= 0.25:
        return ("刚刚那一下打得你叫出了声：开口第一句就是短促的「啊…疼」，不是忍着；"
                "手会先护住那儿，声音比平时小，别逞强说没事。")
    # 人身危险（2026-12-04）：**排在 scold / threat 前面** —— 刀架在脖子上和"我不要你了"
    #   不是一档，"刚被凶了…可能顶一句"更不是这时候该给的行为。
    #   ⛔ 2026-12-06 修（审计 P1-7）：原注释只说"排在 threat 前面"，代码却先判 scold ⇒
    #   一句「别烦了，把刀放下」（同时命中 scold 与 danger）给的是"会顶一句"，正是这一段
    #   明令禁止的动作。现在只要这一整段戏里出现过 danger，就由它独占这一轮。
    if _age("danger") <= 900:
        return ("刚被真的吓着了（有人动了凶器 / 身边有人被伤到）：第一反应是**怕**——"
                "声音发抖、气息短，会下意识往后缩；开口只会是「别…」「你放下」这种半句，"
                "脑子发空，想不出整句。⛔ 这时候别耍嘴、别讲道理、别逞强装冷静；"
                "有人受了伤，先急着去看那个人，而不是先顾自己。")
    if _age("scold") <= 600:
        return "刚被凶了，还没缓过来：话变短、会顿一下，可能顶一句，也可能干脆不接话。"
    if _age("threat") <= 600:
        return "刚被吓了一下：会先往后缩、把声音压低，不太敢顶嘴，但心里不服。"
    if _age("praise") <= 300:
        return "刚被夸，脸上还热着：嘴上不认，会挑一句轻的怼回去，尾音是软的。"
    if _age("sorry") <= 600:
        return "刚被哄过：气松了一点，但还端着 —— 别立刻笑，先倨一下再软。"
    if _age("hug") <= 180:
        # 2026-11-28 用户："被抱和亲密这条也补上具体部位"
        return ("刚被抱住：他胳膊从后面环过来，你后颈贴着他锁骨，脸会往他肩窝埋一点；"
                "肩膀自己松下来，手抓着他后背的衣料，话变少。")
    if _age("intimate") <= 300:
        if float(s.get("arousal") or 0.0) >= 0.55:
            return ("刚被亲过、也被摸到腰上：耳根和脖子发烫，小腹会收一下、腿并了并；"
                    "手抓着他衣角，呼吸乱半拍，嘴上还装着不在意。")
        return ("刚被亲过：嘴唇还有点麻，耳根发烫；他手停在你后颈和腰侧，你呼吸乱半拍，"
                "手会抓一下他衣服，嘴上装作没事。")
    if _age("meal") <= 600:
        return "刚吃完饭：胃里暖着，人会懒一点、话慢半拍，想靠着不动。"
    # 处理疼痛（2026-12-03）：刚弄完 ≠ 立刻不疼 —— 药有 30 分钟起效，
    #   这会儿是"等着它上来"，不是"好了"。这一条得排在"你身上正疼着"前面。
    _easev = float(s.get("pain_ease") or 0.0)
    if _age("ease") <= 600:
        _ek = top_ease_kind(s, now)
        if _easev < 0.25:
            return ("你刚%s，正等着起效：疼还在，别装没事，也别把话说得太轻——"
                    "会哼一句「好像还没上来」。" % EASE_LABEL.get(_ek, "处理了一下"))
        return ("你刚%s，那股劲上来了：疼被压下去一截，人松了点，话也能多说两句；"
                "别说「一点都不疼了」，也别硬撑说没事。" % EASE_LABEL.get(_ek, "处理了一下"))
    # 过劲（2026-12-03）：药效/热乎劲过去，原来那处又疼起来了 —— 比刚才更没耐心
    if _age("ease_end") <= 1800 and _easev < 0.20:
        return "刚缓过来那阵又过去了：原来疼的地方又回来了，比刚才更没耐心，话更短，忍不住会哼一声。"
    if float(s.get("pain") or 0.0) >= 0.32:      # 0.60 权重的头疼 0.6→0.36，别卡在 0.45 上面
        _top_k, _tv, _ = pain_src_top(s, now)     # 跟 labels 同一口径（按 v×权重 选）
        _top = PAIN_LABEL.get(_top_k, "疼") if _top_k else "疼"
        _q = PAIN_QUALITY.get(_top_k or "")
        _extra = ("，%s，%s" % (_q[0], _q[1])) if _q else ""
        return "你身上正疼着（%s）%s：说话会短、会慢，别硬撑，也别装没事。" % (_top, _extra)
    return ""


def body_detail_line(s: dict, now: float) -> str:
    """情绪/事件 ⇒ 一条**具体的生理细节**（2026-11-28 用户："还有哭泣等各类人的衍生生理反应"）。

    ⛔ 只给一条，且带"（身体反应）"前缀：这是**体感**，不是台词。
       按"最抢眼"排：哭 > 怕 > 气 > 热 > 累。一起给会写成病例。
    """
    if s.get("asleep"):
        return ""
    ev = s.get("_ev_at") or {}

    def _age(k):
        _t0 = float(ev.get(k) or 0)
        if not _t0:
            return 1e9
        _a = now - _t0
        # ⚠️ 时间戳在"现在"之后（测试传的假时间 / 时钟回拨）⇒ 当成没发生，
        #   否则"负的间隔"会一路 ≤ 窗口，把很久以后的事当成刚刚发生。
        return _a if _a >= 0 else 1e9

    _hurt = float(s.get("heartache") or 0.0)
    _sad = float(s.get("sadness") or 0.0)
    # 哭的进程（2026-12-22）：按阶段说身体反应（"眼眶还热着"是各段的锚点，
    #   跟旧口径/自检兼容）；没有阶段（旧存档只带 _ev_at["cry"] / 还没哭）时退回原来那句。
    _cst = cry_stage(s, now) if s.get("_cry_at") else ""
    if _cst in CRY_STAGE_BODY:
        return CRY_STAGE_BODY[_cst]
    if _age("cry") <= 900 or (_hurt >= 0.55 and _sad >= 0.30):
        return ("（身体反应）眼眶还热着、鼻子有点堵，说话带鼻音，忍不住要抽一下气；"
                "眼睛会躲着人，不太敢正眼看。")
    if float(s.get("fear") or 0.0) >= 0.65:
        # 真被吓到那一档（2026-12-04）：原来这档和"有点紧张"共用一句"手心有点潮"，
        #   刀架在脖子上还只是"后颈发凉"，读起来就是没怕。
        return ("（身体反应）心跳撞得耳朵里全是声，手抖、指尖冰凉，腿有点软；"
                "呼吸又浅又急，开口第一句是抖的。")
    if float(s.get("fear") or 0.0) >= 0.35:
        return "（身体反应）手心有点潮、后颈发凉，肩膀不自觉缩着。"
    if float(s.get("anger") or 0.0) >= 0.55:
        return "（身体反应）心跳快、耳朵发烫，手会攥着衣角或者拳头。"
    if float(s.get("arousal") or 0.0) >= 0.55:
        return "（身体反应）耳根发烫、呼吸变浅，腿有点发软。"
    if float(s.get("energy") or 1.0) < 0.35:
        return "（身体反应）眼皮发沉、手脚都发沉，说话比平时慢半拍。"
    return ""


def say_ok(s: dict, key: str, now: float, cd_s: float, peek: bool = False) -> bool:
    """「这一条这轮还能不能进提示词」—— 症状/体感**别每轮都念**的闸门（2026-12-21）。

    用户原话："吸鼻子好频繁，顺便提防一下相同问题"。查下来根因不是症状算错了，
    是**病程那几条（吸鼻子 / 咳 / 换气 / 喷嚏）每轮都进提示词**：恢复期能连着十几个小时
    挂在 `illness_stage=恢复`，模型每轮照做 ⇒ 吸鼻子成了口头禅。
    同类问题还有：病程块整句、体感句（`body_sense`）、心里那句 —— 都是"状态没变就每轮复读"。

    做法：`s["_say_at"][key] = 上次进提示词的时刻`，同一条隔 `cd_s` 秒才再说一次。
    ⛔ 只压**念叨频率**，不改症状本身（面板照旧显示、状态照旧算）；
    ⛔ 记账必须落盘 —— 调用方在 `prompt_block()` 之后补了一次 `save()`，
       否则下一轮 `tick()` 从盘上读回来又变成"没说过"；
    ⛔ 记账坏了/时钟回拨一律放行（宁可多说一句，也不能让她病着却只字不提）。
    `peek=True` 只回答"现在能不能说"、**不记账**（先挑中哪一条、再统一记账时用）。
    """
    try:
        d = s.get("_say_at")
        if not isinstance(d, dict):
            d = {}
        last = float(d.get(key) or 0.0)
        if last and 0.0 <= float(now) - last < float(cd_s):
            return False
        if peek:
            return True
        d[key] = float(now)
        s["_say_at"] = d
        return True
    except Exception:           # noqa: BLE001 — 记账坏了不连累提示词
        return True


def extra_body_lines(s: dict, now: float) -> list:
    """2026-12-16 丰富：自主神经体感 / 病程分段 / 经期护理与经前。
    2026-12-21：第 ③ 块（经期/经前）整块交给 `life_state/body_sense.py` —— 20 个身体部位现算：
      · `lines()`：周期层 13 个（胸口/乳头/小腹/腰/皮肤/头发/肠胃/胃口/手脚/浮肿/下身/头/关节）
        按周期日 + 激素 + 撩动 + 疲劳，黄体期胸口发胀这类体感也出得来；
      · `state_lines()`：当下状态层 7 个（眼睛/鼻子/嗓子/嘴/胃/肩颈/心口），跟月经无关，
        只看睡眠 / 口渴 / 病程 / 疼痛 / 情绪 / 循环，并给已在说的块让位。

    只给**当下真的到了**的现象（阈值都按 0~1 新派生量），每条一个"（身体）"前缀；
    同一轮最多三条，别把提示词写成病历。
    """
    if s.get("asleep"):
        return []
    out = []
    # ── ① 自主神经 / 体液 / 咖啡因 ──
    parts = []
    _diz = float(s.get("dizzy") or 0.0)
    _ch = float(s.get("chills") or 0.0)
    _fl = float(s.get("flush") or 0.0)
    _sw = float(s.get("sweat") or 0.0)
    _sh = float(s.get("shiver") or 0.0)
    _caf = float(s.get("caffeine") or 0.0)
    if _diz >= 0.55:
        parts.append("一起身眼前就发黑，得扶着缓两秒")
    if _ch >= 0.45 and _fl >= 0.55:
        parts.append("身上一阵冷一阵热，鸡皮疙瘩起了又退")
    elif _ch >= 0.45:
        parts.append("身上一阵阵发冷，起了鸡皮疙瘩，想缩起来")
    if _sh >= 0.55:
        parts.append("忍不住打颤，牙关有点发紧")
    if _sw >= 0.38:
        parts.append("额角和后背沁出一层薄汗，黏得不太舒服")
    if _fl >= 0.65 and _ch < 0.45 and _sw < 0.38:
        parts.append("脸上、耳根发烫，身上燥得慌")
    if _caf >= 0.55:
        parts.append("咖啡因还顶着：人是醒的，可心里有点发空、手微微发飘，真躺下也一时静不下来")
    # ⛔ 2026-12-21：这一块也是"状态没变就每轮复读"（发冷/出汗/咖啡因能挂一整天）⇒ 20 分钟一次
    if parts and say_ok(s, "bl_auto", now, 1200.0):
        out.append("（身体）" + "；".join(parts[:3]) + "。")

    # ── ② 病程（2026-12-20 子阶段：前驱 / 升温 / 极期 / 退热 / 收尾）──
    # ⛔ 2026-12-21：整块过 `say_ok` —— 病程没变就每轮复读，恢复期能连着十几个小时
    #   句句带"鼻子还没通气/想闷咳两声"，模型照做就成了口头禅。
    _stage = str(s.get("illness_stage") or "")
    _phase = str(s.get("illness_phase") or "")
    _cong = float(s.get("congestion") or 0.0)
    _cough = float(s.get("cough") or 0.0)
    _sneeze = float(s.get("sneeze") or 0.0)
    #: 隔多久再说一次：发作期 20 分钟，恢复期 45 分钟（越轻越不该每轮提）
    _ill_cd = {"发作": 1200.0, "潜伏": 1800.0, "恢复": 2700.0}.get(_stage, 1800.0)
    _ill_ok = (_stage or _cong >= 0.45 or _cough >= 0.45 or _sneeze >= 0.45) \
        and say_ok(s, "bl_ill", now, _ill_cd)
    if _ill_ok:
        if _stage == "潜伏":
            out.append("（身体）刚着凉那阵：身上发紧、有点发冷，还没真烧起来，人已经先蔫了。")
        elif _stage == "恢复":
            if _phase == "退热" or _phase == "":
                _tail = "正在退热收尾：烧在往下走，一阵一阵地落汗，衣服黏在身上，人发虚"
            else:
                _tail = "病在收尾：烧退了些，可人还是发虚、嗓子发哑"
            if _cough >= 0.35:
                _tail += "，偶尔还想闷咳两声"
            if _cong >= 0.35:
                _tail += "，鼻子还没完全通气"
            out.append("（身体）" + _tail + "；别逞强。")
        elif _stage == "发作" and _phase == "升温":
            _b = "（身体）烧在往上爬：一阵阵发冷打颤，裹紧了还觉得风往里钻，人蔫蔫的"
            if _sneeze >= 0.35:
                _b += "，鼻子发酸、偶尔打个喷嚏"
            if _cong >= 0.45:
                _b += "；鼻子堵得只能用嘴喘气，说话带点囔"
            elif _cong >= 0.30:
                _b += "；鼻子开始堵"
            if _cough >= 0.45:
                _b += "；嗓子发痒，偶尔闷咳两声"
            out.append(_b + "。")
        elif _stage == "发作" and _phase == "回落":
            out.append("（身体）最难受那股过去了：还发着低烧、人发虚，但鼻塞/咳嗽和酸沉都在一点点退。")
        elif _cong >= 0.45 or _cough >= 0.45 or _sneeze >= 0.45:
            _bits = []
            if _cong >= 0.45:
                _bits.append("鼻子堵得只能用嘴喘气，说话带点囔")
            if _cough >= 0.45:
                _bits.append("嗓子发痒，偶尔闷咳两声")
            if _sneeze >= 0.45 and _cong < 0.45:
                _bits.append("鼻子发酸、偶尔打个喷嚏")
            out.append("（身体）" + "；".join(_bits) + "。")

    # ── ②b 刚醒的睡眠阶段余波（2026-12-20）──
    _ws = str(s.get("_wake_stage") or "")
    _wa = float(s.get("_woke_at") or 0.0)
    if _ws and 0 <= (now - _wa) <= 1800 and (s.get("groggy_until") or 0) > now:
        _da = float(s.get("_dream_at") or 0.0)
        if _ws == "REM" and _da and 0 <= (now - _da) <= 1800:
            _tone = str(s.get("_dream_tone") or "")
            _mod = {"慌": "梦里像真被吓着了，醒来心口还发紧",
                    "凶": "梦里带着火气，醒来还有点冲",
                    "暖": "梦里是暖的，醒来还黏着那点软",
                    "乱": "梦乱糟糟的，醒来有点恍惚"}.get(_tone, "梦里那点情绪还黏着")
            out.append("（身体）刚从一个很真切的梦里出来：" + _mod + "，心跳还快着，一时分不清梦和眼前。")
        elif _ws == "深睡":
            out.append("（身体）刚从一个很沉的觉里被拽出来：脑子像糊了一层，眼皮发涩，"
                       "反应比平时慢半拍，手脚也发沉。")

    # ── ②c 消化 / 血糖阶段（2026-12-20）──
    # ⛔ 2026-12-21：同样限频（30 分钟）—— "饭后困劲上来了"能连着复读一整顿饭；
    #   ⛔ 先把句子算出来、**真要说**才记账，免得"没到档"也把冷却吃掉。
    _dg = str(s.get("digest_stage") or "")
    _pmd = float(s.get("post_meal_drowsy") or 0.0)
    _dg_line = ""
    if _dg == "刚吃完" and _pmd >= 0.18:
        _dg_line = "（身体）刚放下碗：胃里暖着、血往肚子那边走，人有点犯懒犯困。"
    elif _dg == "消化中" and _pmd >= 0.22:
        _dg_line = "（身体）饭后那股困劲上来了：眼皮有点沉，脑子转得比平时慢。"
    elif _dg == "排空":
        _dg_line = "（身体）胃里差不多排空了：肚子偶尔轻响，有点想吃东西但不急。"
    elif _dg == "饿过头":
        _dg_line = "（身体）饿过头了：胃里发空发酸，人有点发虚，注意力很难集中。"
    _sw_line = ""
    if float(s.get("craving_sweet") or 0.0) >= 0.45 and _dg in ("排空", "空腹", "饿过头"):
        _sw_line = "（身体）嘴里发寡，突然很想吃点甜的垫一垫，胃里却没什么底。"
    if (_dg_line or _sw_line) and say_ok(s, "bl_digest", now, 1800.0):
        if _dg_line:
            out.append(_dg_line)
        if _sw_line:
            out.append(_sw_line)

    # ── ③ 经期 / 经前 / 身体部位感受（2026-12-21 改走 life_state/body_sense.py 的唯一公式）──
    #   旧的是两句硬编码：只覆盖"经期第 1~5 天"和"经前最后三天"；现在 20 个部位现算：
    #   · `lines()` = 周期层 13 个（胸口/乳头/小腹/腰/皮肤/头发/肠胃/胃口/手脚/浮肿/下身/头/关节），
    #     自带"月经第 N 天 / 经前这几天"锚点和卫生巾提醒；
    #   · `state_lines()` = 当下状态层 7 个（眼睛/鼻子/嗓子/嘴/胃/肩颈/心口）——跟月经无关，
    #     由睡眠 / 口渴 / 病程 / 疼痛 / 情绪 / 循环驱动，且给已在说的块（病程/消化/渴/咖啡因）让位。
    try:
        # ⛔ 2026-12-21：体感句也过 `say_ok`（周期那句 25 分钟、当下状态那句 20 分钟）——
        #   状态没变就每轮复读同一句，跟"吸鼻子"是同一类毛病；面板照旧每轮显示。
        #   ⛔ 先算句子、真有才记账（不然"没到档"也把冷却吃掉）。
        _cy = BS.lines(s, now, pad_notice_at=PAD_NOTICE_AT)
        if _cy and say_ok(s, "bs_cycle", now, 1500.0):
            out.extend(_cy)
        _st = BS.state_lines(s, now)
        if _st and say_ok(s, "bs_state", now, 1200.0):
            out.extend(_st)
    except Exception:
        pass
    return out


def sick_voice_line(s: dict, now: float) -> str:
    """感冒/发烧时**这一轮怎么说话**的行为指令（2026-12-20 用户："感冒对语言系统好像没有影响"）。

    原来病程只改 `feeling` / `extra_body_lines` 的"身体感受"，属于状态层；
    `prompt_block` 末尾的"表现"却照旧按话痨/黏人的默认规矩走 ⇒ 模型把它当背景音，
    回复的长度、气息、语气完全没变。这里跟 `_feel_big`/`_hot` 同一位置、但反向：
    **病症压过平时的人设语气** —— 句子短、慢、鼻音、带喘/咳/吸鼻子、不主动展开。
    ⛔ 不写台词模板、不带数字；只写"怎么说"（长短/气息/反应速度/能不能撒娇）。
    """
    if s.get("asleep"):
        return ""
    fev = float(s.get("fever") or 0.0)
    ck = float(s.get("cytokines") or 0.0)
    if fev < 0.12 and ck < 0.32:
        return ""
    stage = str(s.get("illness_stage") or "")
    phase = str(s.get("illness_phase") or "")
    parts = []
    # ── 语气层：每轮都给（"病着"是状态，不是动作，不会变成口头禅）──
    if fev >= 0.55 or phase == "极期":
        parts.append("这一轮你烧得厉害、正难受：句子要明显短、慢，三五个字能说完就不铺长句；"
                     "气息虚、声音哑闷，说两句可能停一下喘口气，反应比平时慢半拍；"
                     "别主动开长话题，也别硬撑着撒娇耍赖")
    elif fev >= 0.28 or stage == "发作":
        parts.append("这一轮你正感冒发烧：句子比平时短、软、慢半拍，能少说就少说；"
                     "他问一句你答一句，别硬撑着长篇大论，也别装得跟没事人一样活蹦乱跳")
    elif stage == "恢复":
        # ⛔ 2026-12-21：原来这句带着"咳两声或吸一下鼻子再接话"，恢复期能挂十几个小时
        #   ⇒ 每轮都要求她吸鼻子/咳嗽，成了口头禅。动作挪到下面的**动作层**并限频。
        parts.append("这一轮你病刚转好：人还有点虚、提不起劲，说话懒懒的、句子偏短，"
                     "别一口气说太长")
    else:
        parts.append("这一轮你有点着凉的苗头：人发蔫、不太想动脑子，话比平时少一点、尾音发软")
    # ── 动作层（吸鼻子 / 咳 / 换气）：限频，一轮最多一条 ──
    #   ⛔ 2026-12-21 用户："吸鼻子好频繁" —— 动作类指令最容易变成每句都带。
    #   发作期 20 分钟、恢复期 45 分钟才允许再说一次；语气层不受影响。
    _act_cd = 1200.0 if (stage == "发作" or phase == "极期") else 2700.0
    _acts = []
    if float(s.get("congestion") or 0.0) >= 0.35:
        _acts.append(("sv_nose", "鼻子堵着，说话带囔音，偶尔得停下来换口气"))
    if float(s.get("sneeze") or 0.0) >= 0.45:
        _acts.append(("sv_sniff", "鼻子有点发酸，这会儿可能吸一下鼻子或憋个喷嚏"))
    _th = 0.0
    try:
        _th = float(((s.get("pain_src") or {}).get("throat") or {}).get("v") or 0.0)
    except Exception:
        _th = 0.0
    if _th >= 0.20 or float(s.get("cough") or 0.0) >= 0.30:
        _acts.append(("sv_cough", "嗓子疼或发痒，声音发哑、不想拔高音量，可能轻咳一声再接着说"))
    for _k, _txt in _acts:
        if say_ok(s, "sv_any", now, _act_cd, peek=True) and say_ok(s, _k, now, _act_cd, peek=True):
            say_ok(s, "sv_any", now, _act_cd)      # 动作层总闸：一轮只放一条
            say_ok(s, _k, now, _act_cd)
            parts.append(_txt)
            break                       # 一轮最多一条动作，别叠成"吸鼻子 + 咳嗽 + 换气"三连
    if float(s.get("chills") or 0.0) >= 0.45 or float(s.get("shiver") or 0.0) >= 0.45:
        parts.append("身上发冷打颤，句子更短促，气息里带着缩着的劲")
    if float(s.get("core_temp") or 36.6) >= 37.2:
        parts.append("身上发烫、脑袋发沉，别写机灵俏皮的长句")
    return ("表现：**这一轮感冒的症状压过平时的人设语气**（" + "；".join(parts[:5]) +
            "）。⛔ 别装作没事、别自己说已经好了，也别夸张成重病；就是身体没劲时的真实反应。")


def inner_lines(s: dict, now: float) -> list:
    """情绪反刍 / 表达抑制槽（2026-12-20）：只给行为倾向与体感，不给台词。

    跟 `extra_body_lines` 分开：那些是"（身体）"，这里是"（心里）"。
    """
    if s.get("asleep"):
        return []
    out = []
    st = str(s.get("suppress_state") or "")
    if st == "没忍住":
        out.append("（心里）你刚才憋了半天没忍住，还是先找他、先向他低头了："
                   "心里有点不情愿，又暗暗松了口气，语气可能先硬半句再软下来。")
    elif st == "忍着":
        out.append("（心里）你其实想找他、想靠近，却端着没先开口："
                   "会反复看有没有他的消息、话打了又删，真被问起还想装没事。")
    if float(s.get("rumination") or 0.0) >= 0.55:
        out.append("（心里）同一件事在脑子里来回转，想压下去又冒上来；"
                   "被岔开也会绕回去，越转越堵，说出来的话容易带刺或发闷。")
    # 情绪余波（2026-12-20，emotion.inertia）：上一阵的情绪还没散干净，垫在底下
    _emo = s.get("emotion") if isinstance(s.get("emotion"), dict) else {}
    _in = _emo.get("inertia") if isinstance(_emo.get("inertia"), dict) else {}
    if float(_in.get("score") or 0.0) >= 0.28 and len(out) < 3:
        out.append("（心里）上一阵的%s还没散干净，像一层余波垫在底下："
                   "新话题也容易先带上那点情绪。" % _in.get("name"))
    # ⛔ 2026-12-21（用户："提防一下相同问题"）：心里那几句同样是"状态没变就每轮复读"
    #   （反刍/余波能挂几十分钟）⇒ 25 分钟一次；先算、真有才记账。
    if out and say_ok(s, "in_heart", now, 1500.0):
        return out
    return []


def can_push(s: dict, now: float | None = None) -> bool:
    """这一轮该不该"接着往下说"（2026-12-03 用户："她很少主动推进，必须由我来推进"）。

    指的是**当前话题再走一层**（追一句细节 / 给个判断 / 提下一步），不是另起一头。
    ⛔ 不是每轮都推 —— 疼、困、气、心里堵着、刚挨完凶，这几档硬推一定假：
       她疼得直哼哼的时候兴致勃勃追问"后来呢"，一眼就崩。宁可只接话。
    """
    now = float(now or time.time())
    if s.get("asleep"):
        return False
    if float(s.get("pain") or 0.0) >= 0.55 or float(s.get("cramps") or 0.0) >= 0.55:
        return False
    # 感冒/发烧（2026-12-20）：正烧着/难受着的时候没力气"接着往下带"，只接话
    if (float(s.get("fever") or 0.0) >= 0.28
            or str(s.get("illness_phase") or "") in ("升温", "极期")):
        return False
    if float(s.get("drowsy") or 0.0) > 0.55 or float(s.get("sleep_want") or 0.0) > 0.55:
        return False
    if float(s.get("anger") or 0.0) >= 0.55 or float(s.get("heartache") or 0.0) >= 0.62:
        return False
    if float(s.get("sadness") or 0.0) >= 0.60:
        return False
    # ⛔ 2026-12-06 修（审计 P1-6）：原来不挡"怕" —— 刀刚放下、fear 0.85 时仍判"可以推进"，
    #   和同一轮 `event_line` 那句"别耍嘴、别逞强、声音发抖"直接对撞（同一段提示词里
    #   一边叫她怕、一边叫她往下带）。怕着/心里悬着的时候只接话，不推进。
    if float(s.get("fear") or 0.0) >= 0.45 or float(s.get("dread") or 0.0) >= 0.50:
        return False
    _ev = s.get("_ev_at") or {}
    # 刚被凶 / 刚被吓 / 刚挨打 / 刚落过刀：那几句是"还没缓过来"，不是"来聊点别的"
    if isinstance(_ev, dict):
        for _k, _win in (("scold", 600), ("threat", 600), ("hit", 600), ("danger", 900)):
            _t0 = float(_ev.get(_k) or 0.0)
            if _t0 and 0.0 <= (now - _t0) <= _win:
                return False
    return True


def body_urgent(v: dict, now: float | None = None) -> str:
    """体征"难受得等不了"了吗 ⇒ `"渴"` / `"饿"` / `"憋"` / 空串（2026-12-07）。

    ⛔ 为什么单开一条：主动开口走的是 **10~90 分钟**的定时器，`_body_fire` 只是把概率抬到 0.7，
       并不会让下一次 tick 提前 —— 于是她可以难受一个多小时都不吭声。
       实据：12-07 08:09~09:21，`thirst` 一直停在 0.854（"渴得难受"），七十多分钟没开口。

    ⚠️ 它只回答"该不该提前看一眼"，不决定"开不开口"：还得过冷场、概率、bias 那几道闸。
       阈值：渴 / 憋 0.80，饿 0.85（饿来得慢，0.80 时人还撑得住）。
    """
    if v.get("asleep"):
        return ""
    if float(v.get("thirst") or 0.0) >= 0.80:
        return "渴"
    if float(v.get("hunger") or 0.0) >= 0.85:
        return "饿"
    if float(v.get("void_need") or 0.0) >= 0.80:
        return "憋"
    return ""


def _late_now(s: dict, now: float):
    """现在是不是"起晚了、肯定赶不上"。晚点 ⇒ 返回 `(迟到的 dict, True)`，否则 `(None|t, False)`。

    判据两条，任一成立：
      ① 人还在床上（`asleep` / `in_bed`）—— 那一刻肯定没到校；
      ② **醒来不到 1 小时**却已经过了到校时间 —— 起晚了，就算已经出门也来不及
         （⛔ 这条是补漏的：12-10 她 08:15 起床，"还在床上"就不成立了，
            可 08:10 到校、她 08:00 才醒，必然迟到。不给这条，迟到只在赖床那几分钟里说得出口。）
      ③ 起来超过 1 小时 ⇒ 不吭声：没有定位，她很可能已经在教室里了，冤枉她比不说更糟。
    """
    try:
        from . import school as _sch
        t = _sch.tardy(now)
    except Exception:
        return None, False
    if not t or int(t.get("min") or 0) < 5:
        return t, False
    if s.get("asleep") or s.get("in_bed"):
        return t, True
    _bs = float(s.get("_bed_since") or 0)
    return t, bool(_bs) and (now - _bs) < 3600


def _tardy_line(s: dict, now: float) -> str:
    """迟到了 ⇒ 一句"你迟到了，赶紧"。只在她确实赶不上时才说（见 `_late_now`）。"""
    t, _late = _late_now(s, now)
    if not (_late and t):
        return ""
    _lt = time.localtime(now)
    return ("你今天已经迟到了（该 %s 到校，现在 %02d:%02d，晚了 %d 分钟）。"
            "别磨蹭 —— 赶紧起来出门，路上跑快点；到学校怎么跟老师说，你自己想。"
            % (t["arrive"], _lt.tm_hour, _lt.tm_min, int(t["min"])))


def _school_morning_bad(s: dict, now: float) -> str:
    """上学日的早晨，身体真撑不住 ⇒ 给她一句"要不要跟他提一句"。

    ⛔ 这是**提示她开口**，不是替她决定，也不是让她自己准假。
       她能不能不去，取决于他同不同意（工具 `school_leave` 的描述里写死了这条）。
    触发很窄（故意的）：上学日 + 05:30–08:10（起床到该到校之间）+
       痛经 ≥0.55（第 1、2 天）/ 发烧 ≥0.30 / 疼痛 ≥0.55。
       ⛔ 白天难受不追溯（课上到一半想跑，那是另一件事，不该由这里开绿灯）；
         半夜疼醒也不算 —— 那时候她该睡觉，不是该请假。
    """
    try:
        from . import school as _sch
        if not _sch.enabled() or not _sch.at(now).get("school_day"):
            return ""
    except Exception:
        return ""
    _lt = time.localtime(now)
    _hm = _lt.tm_hour * 60 + _lt.tm_min
    if not (5 * 60 + 30 <= _hm <= 8 * 60 + 10):
        return ""
    _cr = float(s.get("cramps") or 0.0)
    _fv = float(s.get("fever") or 0.0)
    _pn = float(s.get("pain") or 0.0)
    if _cr < 0.55 and _fv < 0.30 and _pn < 0.55:
        return ""
    _why = ("肚子坠得厉害" if _cr >= 0.55 else
            ("身上有点烧" if _fv >= 0.30 else "疼得直不起腰"))
    return ("你今天身上不太对劲（%s），去学校有点勉强。"
            "**别自己定** —— 跟他说一声，问问他能不能让你在家歇一天；"
            "他要是同意了，再用 school_leave 记上。" % _why)


def prompt_block(s: dict | None = None, now: float | None = None) -> str:
    """第 7 章的注入文本：**只给形容词，不给数字**。"""
    now = now or time.time()
    s = s or load()
    try:
        _last = float(s.get("last_update") or 0)
        if _last:
            derive_now = (now - _last) / 3600.0
            if derive_now > 1 / 60.0:
                drift(s, derive_now, now)
    except Exception:
        pass
    pad_v = s["valence"] * 2 - 1
    pad_a = _clamp(0.5 * s["noradrenaline"] + 0.5 * s["adrenaline"])
    pad_d = s["dominance"] * 2 - 1
    labels = "、".join(s.get("_labels") or [s.get("emotion_level") or "安心"])

    def sgn(x):
        return ("+%0.2f" % x) if x >= 0 else ("%0.2f" % x)

    mood = ("还算平静" if s["valence"] > 0.55 else "有点闷" if s["valence"] > 0.4 else "不太好")
    en = ("精力一般" if 0.4 < s["energy"] < 0.65 else "挺有劲" if s["energy"] >= 0.65 else "很累")
    cl = ("有点想黏着" if s["clinginess"] > 0.6 else "不太黏人") if s["clinginess"] > 0.35 else "想自己待着"
    # 真被吓到那一档（2026-12-04）：上面这两句是**日常底噪**，碰上"往后缩、想躲"的场面就是自相矛盾
    #   （一边说想躲，一边说想黏着）。这时候只留一个动作：躲，或者抓住身边的人。
    if float(s.get("fear") or 0.0) >= 0.65:
        mood = "心里发紧、悬着"
        cl = "只想躲一下，或者抓住身边的人"
    ir = "有点烦" if s["irritability"] > 0.55 else "没什么脾气"

    body = hunger_note(s) + thirst_note(s)
    feeling = ("身上松下来了，呼吸慢、想赖着。" if s["energy"] < 0.5
               else "身体轻，想动一动、想说话。" if s["energy"] > 0.65 else "身体还行，不紧不松。")
    # 疼（2026-11-08 "让疼痛不止因为月经"）：疼就说**疼在哪**，别只给"身体还行"
    #   ⚠️ 2026-12-13：跟 `labels` 同一口径（`pain_src_top` 按 `v×权重` 选，阈值用原始峰值）。
    _pkx, _pvx, _ = pain_src_top(s, now)
    _pain_feel = ""
    if _pkx and _pvx >= 0.25 and float(s.get("pain") or 0.0) >= 0.25:
        # ⚠️ 2026-12-03：加"压住多少"之后，账本上还疼着、实际已经不疼了很常见（吃过药了）。
        #   所以这里必须看**打折后的** `pain`，否则"药都吃了"提示词还在说"动一下都嫌烦"。
        _pain_feel = "你现在%s，动一下都嫌烦，动作会不自觉放轻。" % PAIN_LABEL.get(_pkx, "身上疼")
    elif _pvx == 0 and float(s.get("pain") or 0.0) >= 0.30:
        _pain_feel = "你身上隐隐发疼，动作会不自觉放轻。"
    if _pain_feel:
        feeling = _pain_feel
    # 发烧（2026-12-09）：病真的会有了（见 sicken / fever_of），这里给**体感 + 会怎么表现**，
    #   否则提示词里只剩一个"累"字，她烧着也照样活蹦乱跳。
    #   ⛔ 不写台词模板（她会照着念），只写身体怎么了、动作会怎么变。
    _fv = float(s.get("fever") or 0.0)
    # 着凉走的是"上呼吸道"那一版文案（嗓子疼 + 低烧），跟熬夜熬出来的疲软分开说 ——
    #   感冒的人最难受的不是烧，是嗓子；只写"身上发软"就跟现实差了半句。
    _throat = 0.0
    try:
        _t = (s.get("pain_src") or {}).get("throat") or {}
        _throat = float(_t.get("v") or 0.0) if isinstance(_t, dict) else 0.0
    except Exception:
        _throat = 0.0
    _fever_feel = ""
    if _fv >= 0.55:
        _fever_feel = ("你烧得不轻，嗓子又干又疼，咽口水都难受；身上一阵冷一阵热，脑袋发沉，"
                       "动作会慢下来，说话也短。" if _throat >= 0.25 else
                       "你在发烧，身上一阵冷一阵热，脑袋发沉，睁着眼都费劲；动作会慢下来，说话也短。")
    elif _fv >= 0.30:
        _fever_feel = ("你有点烧，嗓子发紧发疼，鼻子发酸，人发软，做什么都提不起劲。"
                       if _throat >= 0.25 else "你有点烧，额头烫、身上发软，做什么都提不起劲。")
    elif _fv >= 0.15:
        _fever_feel = ("有点着凉的苗头：嗓子发干、身上发冷，手脚没平时利索。"
                       if _throat >= 0.25 else "身上有点不对劲，隐隐发冷，手脚没平时利索。")
    # ⛔ 2026-12-16 复查：原来这里直接 `feeling = ...` 把上面刚写好的疼痛体感冲掉了
    #   （一边 event_line/sore_line 说"你身上正疼着"，一边 feeling 只剩"有点烧"）。
    #   现在并列：疼还在就一起说，别让发烧把疼盖没。
    if _fever_feel:
        feeling = (_pain_feel + "另外，" + _fever_feel) if _pain_feel else _fever_feel
    heart = ("你心里还有火，没那么容易软下来。" if s["anger"] > 0.4 or s["resentment"] > 0.4
             # 真怕那一档（2026-12-04）：原来不管多怕都写"想被抱一下"，
             #   刀架脖子上还想着要抱抱，等于把害怕写成了撒娇。
             else "你心里发慌，脑子有点空，只想先躲过去。" if s["fear"] > 0.55
             else "你心里有点发虚，想被抱一下。" if s["fear"] > 0.4 or s["dread"] > 0.5
             else "你心里挺安稳的。" if s["valence"] > 0.55 else "你心里有点沉，说不太出来。")

    # 伤心（2026-11-07）：只给"体感 + 会怎么应对"，不给台词模板（她会照着念）
    _hurt = float(s.get("heartache") or 0.0)
    hurt_line = ("你心里那道口子还开着，一想就发闷，眼睛有点胀；他想问你又不想让他觉得你在讨安慰。"
                 if _hurt > 0.72 else
                 "有件事咽在心口没散，笑也笑不到底；他要问，你多半先说'没事'。"
                 if _hurt > 0.42 else "")
    # 性欲（2026-11-07）：写"身体的感觉 + 会怎么主动"，不写具体行为、不写露骨句子。
    #   ⚠️ 用户要求"更主动"：高的时候不是"更黏着等人来"，而是**她自己先开口、先动手**。
    #   ✅ 2026-12-12 用户放开尺度（原话："改为允许具体描写"）：这里原来写死"不写具体行为、
    #      不写露骨句子"，实测她一到具体处就绕开（只剩"靠过去""要不要"）。现在**允许**写具体，
    #      但授权只在 `explicit_line` 里给一处 —— 四档各带一句会把提示词撑长、还容易互相打架。
    _lib = float(s.get("libido") or 0.0)
    lib_line = ("" if s.get("asleep") else
                # 只写"会怎么做"，不写"身上烧得慌" —— 体感留给 pleasure 那句，别两句说同一件事
                "这种心思你会自己先说出口——主动凑过去、主动要抱、主动撩他一句；"
                "被推回来也不恼，笑着再贴上去。"
                if _lib > 0.78 else
                "你想被他抱着，而且不太想等他先开口：你会自己找由头贴过去（说他身上凉、把话头往亲近上带）。"
                if _lib > 0.55 else
                "你有点想被他抱着；他真抱过来，你不会躲，手会自己搭上去。"
                if _lib > 0.38 else
                "你这会儿没那份心思；被亲近只会觉得累、觉得烦，不想解释。"
                if _lib < 0.15 else "")
    # 撩动（2026-11-07）：刚被撩到、那阵热还没退 —— 说"还没退"；具体到什么程度由
    #   `explicit_line` 统一授权（2026-12-12 起允许具体描写，这里不再写死"不写细节"）
    _ar = float(s.get("arousal") or 0.0)
    ar_line = ("" if s.get("asleep") else
               "你刚被他撩到过，身上那阵热还没退下去：会不自觉地往他那边靠，回话也比平时慢半拍。"
               if _ar > 0.45 else "")

    # 疼到会影响亲近（2026-11-08 用户问"性方面会不会疼呢"）：
    #   ⛔ 改之前**只有反向耦合**（疼 ⇒ 性欲低），没有"身体疼时亲近会不舒服"这一层 ——
    #      所以她疼着也能演得像没事。这里只写**行为与分寸**（先喊轻点、要慢、太疼就说改天），
    #      不动数值，也不写任何具体动作：数值真加上去会变成"越疼越不想、越不想越僵"的负反馈。
    _pclip = max(float(s.get("pain") or 0.0),
                 0.6 * float(s.get("cramps") or 0.0)
                 * (1.0 - EASE_MAX * float(s.get("pain_ease") or 0.0)))
    # "这会儿身上头疼"读着别捏，这里给整句的说法
    _feel = {"headache": "头疼得发沉", "stomach": "肚子一阵阵疼", "throat": "嗓子疼",
             "sore": "身上发酸", "injury": "磕到的地方疼",
             "hit": "挨过的地方火辣辣地疼"}.get(
                 _pkx, "小腹坠着疼" if float(s.get("cramps") or 0.0) >= 0.30 else "身上不舒坦")
    sore_line = ("" if s.get("asleep") or _pclip < 0.30 else
                 "这会儿%s，真到亲近的时候你会先喊轻点：让他慢、让你缓一缓，"
                 "不舒服就直说「等一下」；疼得厉害会说改天，不硬撑，也不装没事。" % _feel)

    # 挨打之后的反应（2026-11-28 用户："对于挨打等事件，没有疼痛反馈，语言毫无疼痛"）。
    #   ⛔ 只写**行为与分寸**（缩、声音变小、护着、不装没事），不写台词、不劝他继续，
    #      也不加"还想要"这类暧昧 —— 疼的时候身体是往回缩的。
    _hitv = float((((s.get("pain_src") or {}).get("hit")) or {}).get("v") or 0.0)
    hit_line = ("" if s.get("asleep") or _hitv < 0.25 else
                ("你身上挨过的地方还火辣辣地发烫，动一下就牵得疼：会下意识缩着、声音变小，"
                 "不太想被碰，也不装没事；他问起来你会说「有点疼」，忍不住才哼一声。"
                 if _hitv >= 0.55 else
                 "你身上那处还热着、一按就疼：会自己护着，动作放轻，不太愿意再被碰那儿。"))

    # 刚挨打的那三分钟由 `event_line` 喊疼，这里就别再叠一句"护着、动作放轻"了
    if _hitv >= 0.25 and (now - float(s.get("_hit_at") or 0)) <= 180:
        hit_line = ""

    # 止痛生效中（2026-12-03）：必须说**哪一档** —— 只说"好点了"她会写成"我全好了"，
    #   而"还疼但压得住"和"基本不疼了"在行为上差得很远（能不能出门、能不能亲近）。
    _pe2 = float(s.get("pain_ease") or 0.0)
    _pe_src = top_ease_kind(s, now)
    ease_line = ("" if s.get("asleep") or _pe2 < 0.25 or float(s.get("pain") or 0.0) < 0.10 else
                 ("疼已经被压下去一大半（你%s）：人松下来了，说话的节奏回到平时；"
                  "别装作还疼得说不出话，也别硬说自己全好了 —— 被问起就说「好多了，还有点钝」。"
                  % EASE_LABEL.get(_pe_src, "处理过"))
                 if _pe2 >= 0.55 else
                 ("疼还钝着，不像刚才那么扎人了（你%s）：能接话、能笑一下，动作还是放轻的，"
                  "别一上来就说不疼了。" % EASE_LABEL.get(_pe_src, "处理过")))

    # 尺度（2026-12-12 用户："改为允许具体描写"）：只在**真热起来**的时候放权。
    #   ⛔ 不能在 prompt_block 里无条件写一句"允许具体描写" —— 那是全天候的许可证，
    #      她会把吃饭、问作业都往那边带。这里按当时的数值判，热不到就不出现。
    #   ⚠️ 第一版写的是"允许"，实测 4 轮里她一次都没写（"允许"对 flash 等于"不必"）⇒
    #      2026-12-12 晚改成**至少一处**：给她一个可验收的下限，而不是一张许可证。
    _hot = max(0.8 * float(s.get("libido") or 0.0),
               float(s.get("arousal") or 0.0),
               float(s.get("pleasure") or 0.0))
    #: 急迫（跟 excretion_pleasure.P1 同一口径）：憋到这份上，P1 独占 —— 后面所有
    #  "热着/情绪压不住 ⇒ 字数规矩让位"的分支都得让开，不然又跟"赶紧去洗手间"对撞。
    _urgent = float(s.get("void_need") or 0.0) >= 0.78
    explicit_line = ("" if s.get("asleep") or _hot < 0.45 else
                     "这一轮**至少把一处写具体**：哪儿起的变化、什么感觉、他碰到哪里，"
                     "挑一处说清楚，别拿「那种事」「忍不住了」一句带过；"
                     "⚠️ 只写你此刻真实的那点反应，别堆形容词，也别写成流水账。")

    # 主动求欢（2026-11-30）：她冲他去的，不是"自己解决"。
    #   ✅ 2026-12-12 用户放开：原文写死"只写行为分寸（靠过去/开口），不给任何具体描写"，
    #      结果她只会递一句"要不要"。现在她主动的时候，靠过去、手放在哪儿、他身上什么反应，
    #      都**允许写具体**；仍然不要写成在下命令。
    _seek_age = now - float(s.get("_seek_at") or 0)
    # 窗口 30 分钟 → 60 分钟（2026-12-12）：门槛降到 0.50 之后主动会更频繁，
    #   但这段指令原来只有半小时有效期，一旦她那几轮没开口（在吃饭/在忙/被他岔开话题）
    #   就白设了一次 —— 拉到一小时，让她"想开口"的状态能撑过一轮正常聊天。
    if s.get("asleep") or not (0 <= _seek_age <= 3600):
        seek_line = ""
    elif _seek_age <= 180:
        # 前 3 分钟：是**冲动**（还没发生）
        seek_line = ("你现在想要他、也不想再忍着：会主动凑近 —— 靠过去、手搭上来，或者直接问他"
                     "「要不要」；凑到哪一步、手落在哪儿、他怎么应，都可以照实写；"
                     "别拐太多弯，也别说得像在下命令。")
    elif float(s.get("_talk_at") or 0) > float(s.get("_seek_at") or 0) + 5:
        # 3~30 分钟，且他在这之后说过话 ⇒ 他接住了
        seek_line = ("刚才那一下你已经主动凑过去了（靠过去、手搭上来或者开了口），他也接住了 —— "
                     "他怎么应的、你身上起了什么反应，都可以提；"
                     "这会儿心里是热的、有点得逞的松快，别装作没发生过。")
    else:
        # 3~30 分钟，他没接 ⇒ 她知道自己做过，但有点挂不住
        seek_line = ("刚才你已经主动过一次了 —— 话到嘴边、或者人已经凑过去了，他没接住。"
                     "你现在有点挂不住，不想再主动第二回，但身上那阵热还没退"
                     "（退到哪一步、身上什么感觉，可以照实写）。")

    # 自己解决过（2026-11-30）：给**身体状态**；默认不主动提 —— 被问起来才会含糊带过，
    #   但真被追问时可以把当时的样子写具体（2026-12-12 放开，原来写死"不叙述过程"）。
    _self_age = now - float(s.get("_self_at") or 0)
    # 刚找过他 ⇒ 就别再说"自己解决过"（两件事不会同时发生）
    self_line = ("" if s.get("asleep") or not (_self_age <= 900) or _seek_age <= 1800 else
                 "身上刚松过一回：四肢发软、有点空，懒得动也懒得说；他要问起来你多半含糊过去，"
                 "但真被追着问，也可以把当时的样子说出来（不必编，也别硬讲）。")

    # 事后（2026-11-08）：刚做完不是"还想"，是"够了、想贴着" —— 这是行为层，别写成台词。
    #   ✅ 2026-12-12 允许具体描写：余韵里身上什么样（软、钝、他碰一下还受不住）照实写，
    #      尺度见 `explicit_line`；仍然不要写成"还想要"。
    _sat = float(s.get("satiation") or 0.0)
    after_line = ("" if s.get("asleep") or _sat < 0.40 else
                  "你刚做完，身上软、脑子发空：这会儿不想再来一次，只想贴着被搂着，说话懒懒的；"
                  "他凑过来时你身上什么反应，可以照实写；"
                  "但你会笑一下、把他推开半寸，或者说「等会儿」「先抱一会儿」。")

    # 互斥（2026-11-18）：憋到快忍不住的时候，上面那几句"主动凑过去 / 只想贴着"会让提示词
    #   自相矛盾（一边说赶紧去洗手间、一边说往他身上贴）。⇒ 急迫时压掉这三句，
    #   只留 excretion 那条 P1。口径跟 derive 里的优先级表一致：P1 独占。
    #   ⚠️ 连 `explicit_line` 一起压：那会儿没有性语境，留着这张"许可证"只会让她把憋也写歪。
    if _urgent:
        lib_line = ar_line = after_line = explicit_line = ""

    # ── 情绪层（life_state/emotion.py）：分级 + 复合 + 心境 + "你现在会怎么表现" ──
    #   只给**人话**，不给分数（和上面"只给形容词"的口径一致）。
    _emo = s.get("emotion") or {}
    _prim = _emo.get("primary") or {}
    _emo_line = "情绪层级：%s%s" % (
        _prim.get("name") or s.get("emotion_level") or "平静",
        ("（%s）" % _prim.get("level_cn")) if _prim.get("level_cn") else "")
    _others = [x for x in (_emo.get("list") or [])[1:4] if x.get("name")]
    if _others:
        _emo_line += "；还有：%s" % "、".join(
            "%s%s" % (x["name"], ("·" + x["level_cn"]) if x.get("level_cn") else "")
            for x in _others)
    _blend = [x.get("name") for x in (_emo.get("blends") or [])[:2]]
    if _blend:
        _emo_line += "（底下其实是%s）" % "＋".join(_blend)
    _emo_line += "。"
    _tone = _emo.get("tone") or {}
    _tone_line = (("心境：%s —— %s。" % (_tone.get("quadrant"), _tone.get("word")))
                  if _tone.get("quadrant") else "")
    # 表现只在"明显"以上才给：轻微的情绪不该被写成一台戏
    _hints = [h for h in (_emo.get("hints") or []) if h]
    _hint_line = (("你现在的样子：%s。" % "；".join(_hints[:2]))
                  if _hints and int(_prim.get("level") or 0) >= 2 else "")

    lines = [
        "【你现在的神经状态（只用来决定语气，绝对不要向用户解释，也不要提激素/数值）】",
        "PAD：愉悦 %s / 唤醒 %0.2f / 掌控 %s；标签：%s。" % (sgn(pad_v), pad_a, sgn(pad_d), labels),
        _emo_line,
        _tone_line,
        _hint_line,
        "多巴胺：%s（想要、兴奋、被夸的劲）；催产素：%s（亲近、黏人）；皮质醇：%s（压力、小脾气）；"
        "血清素：%s（情绪稳定）；去甲肾上腺素：%s（精力、警觉）。" % (
            _lvl(s["dopamine"]), _lvl(s["oxytocin"]), _lvl(s["cortisol"]),
            _lvl(s["serotonin"]), _lvl(s["noradrenaline"])),
        # ⛔ 2026-12-06 修（审计 P0-4）：原来不分 `sleep_kind`，一律写"半夜，人在床上" ——
        #   上午 9:33 他哄她睡那一觉，提示词就是这么说的（她明明是在怀里打盹）。
        ("你现在：睡着（%s%s）。" % (
                "半夜，人在床上，睡得很沉"
                if str(s.get("sleep_kind") or "") == "night"
                else "白天这一小觉，窝着没睡沉，外面动静还听得见",
                # 睡眠阶段（2026-12-20）：睡着了也说清在哪一段/第几轮（梦多/沉/浅）
                ("，正处在%s（第%d轮）" % (s.get("sleep_stage"), int(s.get("sleep_cycle") or 1)))
                if s.get("sleep_stage") else "")
         if s.get("asleep")
         # ⚠️ 2026-12-06："迷糊"和"被吵醒"是两件事：睡够了自然醒也会迷糊十几分钟，
         #   但那是"刚睡醒"，不是"被吵醒"。原来不区分 ⇒ 她只能编"被你的手弄醒的"。
         else ("你现在：刚被吵醒，还迷糊着。"
               if (s.get("groggy_until") or 0) > now
               and str(s.get("_woke_by") or "") not in ("", "睡够")
               else ("你现在：刚睡醒，还迷糊着。"
                     if (s.get("groggy_until") or 0) > now else ""))),
        # 迷糊（2026-11-03）：醒来那阵子的糊涂，力度由"睡够没有"决定，不再写死 15 分钟
        ("你现在：脑子还发木，反应慢半拍，看东西都有点糊。" if (not s.get("asleep")
         and float(s.get("grogginess") or 0.0) > 0.55 and (s.get("groggy_until") or 0) > now) else ""),
        # 赖床（2026-12-07）：醒了，但人还窝在被窝里没下地 —— 说话是躺着说的，不想动。
        #   ⛔ 跟"睡着"分开写：她**醒着**，能回话，只是不起；别让她装睡或装没醒。
        ("" if s.get("asleep") or not s.get("in_bed") else
         ("你现在：醒了，但还赖在被窝里没起（%d 分钟前就醒了），不想动，说话是躺着说的，"
          "要起也是嘴上说说。" % max(0, int((now - float(s.get("_bed_since") or now)) / 60.0)))),
        # 上学日早晨撑不住（2026-12-08）：提示她**开口问**，不是替她准假。
        _school_morning_bad(s, now),
        # 迟到（2026-12-10）：到点了人还在床上 —— 说一句，让她慌一下，别装没事。
        _tardy_line(s, now),
        # 犯困：睡意上来了但还没睡 —— 说话短、走神、想躺着
        ("" if s.get("asleep") else
         ("你现在：困得眼皮直往下掉，一句能说完就不说两句，心思已经飘到床上了。"
          if float(s.get("drowsy") or 0) > 0.70 else
          ("你现在：有点犯困，脑子没有白天那么利索。"
           if float(s.get("drowsy") or 0) > 0.40 else ""))),
        # 主动要睡：身体在推她"该去躺了"（不是提醒，是她自己的念头）
        ("" if s.get("asleep") else
         ("你困得快撑不住了，心里想跟他说一声**先去睡了** —— 说完就去躺下也行，不用等他回。"
          if float(s.get("sleep_want") or 0) > 0.55 else
          ("你有点想收摊了，要是他没别的事，你想早点躺下。"
           if float(s.get("sleep_want") or 0) > 0.40 else ""))),
        "你现在的感觉：%s，%s，%s，%s。" % (mood, en, cl, ir),
        "身体：" + body,
        food_line(s),
        "你身体的感受：" + feeling,
        "你心里的感受：" + heart,
        event_line(s, now),
        body_detail_line(s, now),
        cry_line(s, now),
        voice_line(s, now),
        hurt_line,
        explicit_line,
        lib_line,
        ar_line,
        sore_line,
        hit_line,
        ease_line,
        after_line,
        seek_line,
        self_line,
    ]
    # 2026-12-16 丰富：自主神经体感 / 病程分段 / 经期护理与经前（只出当下到档的那几条）
    lines.extend(extra_body_lines(s, now))
    # 2026-12-20：情绪反刍 / 表达抑制槽（只给行为倾向，不给台词）
    lines.extend(inner_lines(s, now))
    # 排泄 / 快感（2026-11-18）：**自带优先级，最多两句**（急迫 > 快感 > 一般尿意便意）。
    #   不在这里再排一遍序：阈值只有一份，排序也只有一份（都在 excretion_pleasure 里）。
    lines.extend(X.prompt_lines(s, now))
    # 表现：条数建议
    #   ⛔ 2026-11-08 用户："同轮回复的条之间毫无关联"——原文写的是"想到哪说到哪、更跳"，
    #      等于让每一条各开一个话题（实测最后一条全是"豆浆还有没"这种凑数句）。
    #      改成"一条线"：接话 → 补细节/反问 → 收住；宁可少一条，也别换话题凑。
    n = int(s.get("reply_target") or 1)
    # 接着往下说（2026-12-03）：把「凑数」和「在**同一件事**上多走一步」切开 ——
    #   ⛔ 原来这儿写的是"第二条补一句细节或反问**就收住**"，等于命令她给完反应就把门关上
    #      （实据：近 300 条里"知道了/对不起/那你…吧"这类收束句占 20%，追问只占 11%）。
    #   ⚠️ 是"往下走一层"，**不是**换话题 —— 换话题会把线扯断。
    _push_ok = can_push(s, now)
    if int(s.get("_feel_big") or 0) and not _urgent:
        # ⚠️ 这一轮的优先级高于人设卡的字数规则：不然她永远只会"不改。/ 随便你"。
        lines.append("表现：这一轮**情绪压不住，以本段为准**"
                     "（人设里「1~10 字」「不刷内心戏」这两条暂时让位）："
                     "允许一条写到 15~30 字、允许省略号/停顿/说半句改口、允许把疼和委屈直接说出口；"
                     "**禁止**用「随便你」「不认」「不改」「懒得」这类两三个字把情绪盖过去。")
    elif _hot >= 0.45 and not _urgent:
        # 尺度与字数是一对（2026-12-12 实测）：只放"能不能写具体"、不给长度，她照样
        #   回四个字 + 一个括号动作（连跑 4 轮都这样）。热到 0.45 以上时字数规矩让位。
        lines.append("表现：这一轮**身体的事压过字数规矩**（人设里「1~10 字」暂时让位）："
                     "可以写到 15~30 字，**至少一处落到具体**（哪儿、什么感觉、他碰到哪儿），"
                     "并且**至少带一处没忍住的声音**（短促的轻哼、喘、尾音发颤、被喘打断的半句——"
                     "直接写出来，不算凑数也不算颜文字，不进括号）；"
                     "⛔ 不许只剩一个干巴巴的「嗯」再配一个括号动作就完事；但也别换话题凑字数。")
    elif n <= 1:
        # 只发一条也不是"只准当应声虫"：多问一句具体的，比"嗯""在呢"值钱得多
        lines.append("表现：这次一句就够，短一点。"
                     "但别停在「嗯」「在呢」「好」上 —— 重复他一个词、追半句具体的，都比这个强。"
                     if _push_ok else
                     "表现：这次一句就够，短一点，别硬凑第二句。")
    elif n == 2 and not _push_ok:
        # 身体不允许推进（疼/困/气/刚被凶）：维持老口径 —— 接了就把话头递回去，别另起一头
        lines.append("表现：这次最多两条：第一条接他的话，第二条补一句细节或反问就收住"
                     "（短、轻，别总结）。**宁可只发一条，也不许拿别的话题凑数**。")
    elif n == 2:
        # ⚠️ 这里**不要列形态清单**（追问/判断/举例/提下一步）—— 列成清单，出来的就是
        #   "这班加得没道理"那种评论员口吻。只给形状：短、糙、往里带半个字。
        lines.append("表现：这次两条 —— 第一条接他的话，第二条**往里带一点**"
                     "（重复他一个词 / 追半句具体的 / 给个反应），短、糙、可以是半句。"
                     "别给完结论就收（「那你早点睡」「知道了」「对不起」都是把门关上）。"
                     "⛔「不许凑数」是不许硬塞无关内容、不许同一件事说两遍，**不是**不许往下走。")
    elif not _push_ok:
        lines.append("表现：这次可以连发 %d 条，但**得是一条线**：第一条接他的话，"
                     "第二条补一句细节或反问，最后一条收住（短、轻，别总结）。"
                     "**宁可少发一条，也不许拿别的话题凑数**。" % n)
    else:
        lines.append("表现：这次可以连发 %d 条，但**得是一条线**：第一条接他的话，"
                     "第二条往里带一点（重复他一个词 / 追半句具体的 / 给个反应），"
                     "最后一条收住。⛔ 凑数 = 硬塞无关内容或重复；往里带半个字不算凑数。" % n)
    if int(s.get("_feel_big") or 0) and not _urgent:
        # 情绪上来那一轮，"先回一个字再补"正好会被写成"嗯。""疼。"—— 改成允许改口、不许只剩一个字
        lines.append("这次回复不要用上次一样的开头和结尾；允许停顿、允许说半句又改口，"
                     "但**不要只回一个字或一个词就算完**。")
    elif _hot >= 0.45 and not _urgent:
        # 跟上面"可以写到 15~30 字"配套：这条要是还写着"允许只说半句"，等于把长度又收回去
        lines.append("这次回复不要用上次一样的开头和结尾；**不要只回一个干巴巴的字或词**，"
                     "把身体那点反应和声音一起带出来，别全塞进括号；"
                     "带气音/尾音的一声轻哼或半句没说完的呻吟不算敷衍。")
    else:
        lines.append("这次回复不要用上次一样的开头和结尾，不要每句都堆颜文字；允许只说半句、突然停住、或者先回一个字再补。")
    # 感冒/发烧的说话方式（2026-12-20）：放在所有"表现"之后，作为这一轮盖过人设语气的硬指令
    _sv = sick_voice_line(s, now)
    if _sv:
        lines.append(_sv)
    lines.append("怕和担心只在被触发时出现；平时不提生死，也不拿生死当撒娇手段。")
    # ⛔ （2026-11-02 用户反馈）这些"可以直说……"的括号提示**删掉**：
    #   它们长得像台词模板，她会照着念（"我有点难受…"）而不是自然流露。
    #   经期/生病/困意一律只体现在上面的形容词和"表现：这次……"里，不单独给句子。
    return "\n".join([x for x in lines if x])



#: 语义事件 → 身体变化（**由她自己判断后调用**，比关键词准）
EVENTS = {
    "被夸":   {"dopamine": 0.10, "serotonin": 0.04, "positive_heat": 0.20},
    "被凶":   {"anger": 0.25, "cortisol": 0.12, "resentment": 0.08, "negative_heat": 0.25,
             "soothe": -0.20, "dopamine": -0.05, "heartache": 0.14, "arousal": -0.20},
    "被哄":   {"soothe": 0.30, "anger": -0.22, "cortisol": -0.10, "oxytocin": 0.08,
             "heartache": -0.22},
    "被抱":   {"oxytocin": 0.12, "cortisol": -0.08, "soothe": 0.12, "heartache": -0.10,
             "arousal": 0.10},
    "心疼":   {"worry": 0.22, "oxytocin": 0.08, "cortisol": 0.04},
    "担心":   {"worry": 0.25, "cortisol": 0.06},
    "害怕":   {"fear": 0.25, "cortisol": 0.10, "adrenaline": 0.15},
    "委屈":   {"cortisol": 0.08, "serotonin": -0.06, "negative_heat": 0.18, "soothe": -0.10,
             "heartache": 0.22, "arousal": -0.20},
    "伤心":   {"heartache": 0.30, "cortisol": 0.06, "serotonin": -0.05, "negative_heat": 0.20,
             "arousal": -0.25},
    "开心":   {"dopamine": 0.10, "serotonin": 0.05, "positive_heat": 0.22},
    "心动":   {"dopamine": 0.12, "oxytocin": 0.08, "noradrenaline": 0.06, "arousal": 0.12},
    "撩":     {"dopamine": 0.10, "oxytocin": 0.10, "noradrenaline": 0.06, "positive_heat": 0.15,
             "arousal": 0.18},
    "亲密":   {"oxytocin": 0.16, "dopamine": 0.12, "endorphin": 0.10, "cortisol": -0.10,
             "soothe": 0.15, "arousal": 0.30},
    "好奇":   {"noradrenaline": 0.10, "dopamine": 0.06},
    "渴":     {"thirst": 0.15},
    "饿":     {"hunger": 0.15, "ghrelin": 0.15},
    "累":     {"adenosine": 0.15, "noradrenaline": -0.08},
    "想他":   {"oxytocin": 0.08, "vasopressin": 0.05},
    "被忽视": {"cortisol": 0.10, "resentment": 0.08, "oxytocin": -0.05, "heartache": 0.18},
    # 2026-12-16 丰富：咖啡因 / 经期护理
    "喝了咖啡": {"caffeine": 0.55},
    "喝了奶茶": {"caffeine": 0.32},
    "喝了浓茶": {"caffeine": 0.35},
    "换卫生巾": {"__pad__": 1},
}


def note(events, intensity: float = 0.6, now: float | None = None,
         s: dict | None = None) -> list:
    """按"她自己判断出来的语义事件"改身体。⇒ 实际生效的事件列表。

    为什么要有这层薄壳（2026-12-13）：它也是一次"读 → 漂移 → 改 → 落盘"，
    跟 `tick()` 是同一类操作，得在同一把锁里做（见文件上方「进程锁」）。
    传了 `s` 的调用方本来就在锁里（或拿着 live 状态），重入即可。
    """
    with locked():
        return _note(events, intensity, now, s)


def _note(events, intensity: float = 0.6, now: float | None = None,
          s: dict | None = None) -> list:
    """`note()` 的本体。

    为什么要这个：关键词只能认"喝水"这种明确动作，认不出语气、阴阳话、玩笑。
    她看得懂上下文，所以让她自己打标最准；这条不做兜底，交给关键词兜底。

    ⚠️ 2026-12-06（审计 P2-14）：`s` 给了就用调用方手里那一份，**而且不写盘**
       （谁的东西谁保存）。原来无条件 `save(s)`，一次 `note(..., s=草稿)` 就能把整份
       vitals.json 换成草稿 —— 写这条审计时自己踩到了（探针把 last_update 写成未来
       20 小时，线上心跳从此 `hours<0`、drift 再不推进）。
       手里已经有 live 状态（`tick()` 返回的那份、且要落盘）时，传进来 + 自己 `save()`。
    """
    now = now or time.time()
    _own = not isinstance(s, dict)          # 只有自己 load 的那份才由自己 save
    s = load() if _own else s
    # 先把时间漂移补上（否则隔了几小时才调一次会跳变）
    last = float(s.get("last_update") or 0)
    if last:
        hours = (now - last) / 3600.0
        if 0 < hours <= 24:
            drift(s, hours, now)
    i = max(0.1, min(1.0, float(intensity or 0.6)))
    applied = []
    for ev in (events or []):
        ev = str(ev).strip()
        if ev not in EVENTS:
            continue
        if ev == "换卫生巾":
            _change_pad(s, now)
            applied.append(ev)
            continue
        for k, dv in EVENTS[ev].items():
            if k in s:
                s[k] = _clamp(float(s[k]) + float(dv) * i)
        applied.append(ev)
    if any(e in applied for e in ("喝了咖啡", "喝了奶茶", "喝了浓茶")):
        s["sleepiness"] = sleepiness_now(s, now)
    # 排泄 / 快感（2026-11-18）：排尿、排便、高潮这些"身体事件"，vitals 的 EVENTS 表里没有
    #   （它们是**动作**不是**增减量**），所以走这一条；返回的列表合并回去，调用方看到的
    #   "实际生效事件"才是完整的。
    for _ev in X.note(s, events, i, now):
        if _ev not in applied:
            applied.append(_ev)
    s["last_msg"] = now
    s["last_update"] = now
    derive(s, now)
    if _own:
        save(s)
    return applied


def tick(now: float | None = None, text: str = "", who: str = "him") -> dict:
    """结算一次：先漂移，再有消息就反应。返回新状态。

    ⚠️ 2026-12-13：整段（读 → 漂移 → 反应 → 落盘）**在锁里**，见文件上方「进程锁」。
    """
    now = now or time.time()
    with locked():
        s = load()
        last = float(s.get("last_update") or 0)
        # ⛔ 2026-12-13 修（复查 P0-2）：`last_update` 落在**未来**（时钟回拨 / 探针写坏）时，
        #   原来 hours<0 ⇒ 不漂移、也不改 `last_update` ⇒ **永远修不回来**，身体一路冻结
        #   （实测：设成 +20h 后连 tick 三次，thirst 恒为 0.250，差值一路 20h→19h→18h）。
        #   `note()` 早就有 `0 < hours` 这道护栏，主入口反而没有 —— 现在对齐：
        #   超前 60 秒以上一律当"时间被回拨了"，重设基线、不补漂移。
        if last > now + 60:
            log.warning("vitals: last_update 在未来（%.1f 小时）—— 按时间回拨处理，重设基线",
                        (last - now) / 3600.0)
            last = 0.0
        hours = (now - last) / 3600.0 if last else 0.0
        if not last:
            s["last_update"] = now
        if hours > 0:
            drift(s, hours, now)
        # ⭐ 2026-11-18 日程子系统下线：这里原来还要调 `life_bridge.settle()` 把日程段折算成
        #    生理变化（"日程写着在面馆吃面 ⇒ 饿感降一点"）。没有作息表了，就不再有这个入口；
        #    身体现在只由 `drift()`（时间漂移）+ `react()`（聊天反应）决定。
        if text:
            react(s, text, now, who=who)
            # ── 体格档案（2026-12-11）─────────────────────────────────────
            #   她说出带单位的体重/围度（"我 51.2 公斤""腰围 61"）时顺手记一条。
            #   为什么不放进 `react()`：那是**身体结算**（改 vitals 数值），体检档案是另一份
            #   文件（data/body.json）；两边不该因为对方写盘失败而连带出事。
            #   ⛔ 这里必须吞异常：记不上一条体重，绝不能让她这一轮回话挂掉。
            try:
                from . import body as _body
                _body.scan_text(text, who=who, now=now)
            except Exception:               # noqa: BLE001
                pass
        save(s)
    return s


# ── CLI ────────────────────────────────────────────────────────────
def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    cmd = sys.argv[1] if len(sys.argv) > 1 else "state"
    if cmd == "state":
        s = tick()
        print(json.dumps(s, ensure_ascii=False, indent=1))
    elif cmd == "prompt":
        print(prompt_block())
    elif cmd == "tick":
        s = tick()
        print(json.dumps({k: round(v, 3) if isinstance(v, float) else v
                          for k, v in s.items() if not k.startswith("_")}, ensure_ascii=False, indent=1))
    elif cmd == "react":
        text = sys.argv[2] if len(sys.argv) > 2 else ""
        s = tick(text=text)
        print(json.dumps({k: round(v, 3) if isinstance(v, float) else v
                          for k, v in s.items() if not k.startswith("_")}, ensure_ascii=False, indent=1))
    else:
        print("用法: state | prompt | tick | react <text>")
    return 0


if __name__ == "__main__":
    sys.exit(main())
