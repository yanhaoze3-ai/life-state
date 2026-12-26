# -*- coding: utf-8 -*-
"""排泄（排尿 / 排便）与性快感：给 `life_state/vitals.py` 补的三个维度。

为什么单开一个模块：
  `vitals.py` 的体液轴只有"进"（thirst / fluid_queue / blood_volume），没有"出"；
  亲密轴只有 arousal（撩动）/ libido（想不想）/ satiation（不应期），没有"当下这一下"。
  硬塞进 thirst 会让"喝了水"和"该去一趟"共用同一个数，两条口径互相污染；
  硬塞进 arousal 会让"被撩了一下"和"快到了"分不开。所以按原文件的习惯分账。

三条跟原机制一致的硬规矩：
  ① 只读写**同一个 dict**（vitals.json），不另存文件、不各算一套；
  ② 只给 prompt_block() 送**形容词**，不送数字（她会当场解释数值，角色就崩了）；
  ③ 一次性事件必须**幂等**：靠时间戳 + 冷却，别让 60 秒心跳把一次"上厕所"放大 60 倍。

调用顺序（跟 drift → react → derive → prompt_block 对齐）：
    from . import excretion_pleasure as X
    X.ensure(s)                       # load()/_defaults() 之后补字段
    X.drift(s, hours, now)            # vitals.drift() 末尾（derive 之前）
    X.react(s, text, now, who)        # vitals.react() 末尾
    X.on_drink(s, now) / X.on_meal(s, now)   # vitals.react() 的喝水/吃饭分支里
    X.derive(s, now)                  # vitals.derive() 里
    lines += X.prompt_lines(s, now)   # vitals.prompt_block() 的 lines
    X.note(s, events, i, now)         # vitals.note() 里

自检：selftest_excretion_pleasure.py
"""
from __future__ import annotations

import math
import random
import re

try:                          # 外挂词表（2026-12-11）：同包优先；缺省时只用出厂词表
    from . import lexicon_ext as _LX
except Exception:
    _LX = None
import time

# ══════════════════════════════════════════════════════════════════
# 参数：**只有这一张表**。标定就改这里，别在函数里写魔法数。
# ══════════════════════════════════════════════════════════════════
P = {
    # ── 膀胱（排尿）──────────────────────────────────────────────
    "b_init": 0.25,          # 初始充盈度（刚去过 / 早晨）
    "b_rate": 0.095,         # 基础产尿 /h（≈60ml/h ÷ 500ml 容量 ⇒ 0→满约 10.5h）
    "b_drink": 0.14,         # 每次喝水**立刻**进膀胱的量（250~300ml 折算）
    "b_boost_gain": 0.55,    # 喝水给的短时产尿加成
    "b_boost_rate": 0.14,    # boost=1 时额外 /h
    "b_boost_tau": 1.5,      # 加成半衰期(h)
    # ⚠️ 2026-12-17 用户："我记得有个尿床机制啊"。复查：机制在、开关也开着，但**一次都没触发过**
    #   （`_accident_day=-1`）。原因是数值上到不了：b_night=0.45 时整夜只涨 ~0.35（实据
    #   12-17 整夜最高 0.67 < 0.88），而 `nocturia_deep=0.90` 在睡着时从没出现过
    #   （实据整夜睡意最高 0.66，睡意按腺苷清除约 -0.055/h 走，前半夜 0.6~0.7 就是深睡段、
    #   后半夜 0.3~0.45 是浅睡段）。`_scratch/sim_bedwetting.py` 模拟现实的一夜：原值 0% 出事。
    #   重标：b_night 0.45→0.56、nocturia_deep 0.90→0.50 ⇒ 约 3.7% 的夜晚出事（≈一月一次），
    #   集中在"睡前憋得偏满（0.55~0.67）+ 睡前喝了几口 + 前半夜睡沉"这一类；
    #   平时只多一点点夜尿（28%→39% 的夜晚会起夜一趟），后半夜浅睡时照样醒得过来。
    "b_night": 0.56,         # 夜间抗利尿：睡着时产尿打 0.56 折
    "b_adh": 0.35,           # 抗利尿激素(vasopressin)对产尿的最大压制
    "b_sick": 0.20,          # 生病时产尿 +20%
    "b_lo": 0.42,            # 紧迫度起算的充盈度
    "b_hi": 0.92,            # 紧迫度到 1 的充盈度
    "b_gamma": 0.85,         # 映射曲率 <1 ⇒ 后半段更"顶"
    "b_clear": 0.86,         # 一次排空的比例
    "b_left": 0.04,          # 残余尿
    "b_min_void": 0.15,      # 低于这个不认"去上厕所"（防刷事件）
    "b_cd_s": 12 * 60,       # 排尿冷却（秒）
    "b_full_h": 0.5,         # 顶格(1.0)持续多久算"到极限"
    "b_nocturia": 0.88,      # 夜里涨到这个充盈度 ⇒ 夜尿事件（一夜一次）
    "auto_void_need": 0.95,  # 自主排尿：憋到这个紧迫度她就自己去了（不用谁批准）
    #: 夜里真的起夜（2026-11-19 用户："她真的起夜，再加上意外尿床"）
    "nocturia_wake": True,   # 夜尿真的把人弄醒（醒 → 去 → 五分钟回床）
    "nocturia_deep": 0.50,   # 睡得比这还沉 ⇒ 叫不醒（膀胱继续涨，可能出事）
    #   ⚠️ 2026-12-17：0.90→0.50。睡着时的睡意由 `vitals.sleepiness_now` 给（0.55·腺苷+
    #   0.25·褪黑素+0.20·生物钟+0.30·欠觉），入睡后腺苷 -0.14/h ⇒ 睡意约 -0.055/h。
    #   前半夜深睡段 0.6~0.7，后半夜浅睡 0.3~0.45 —— 0.90 只有"极累"才够得着，
    #   实据里从没到过（12-17 整夜最高 0.66）⇒ deep 那条路是死的。0.50 = 前半夜深睡段
    #   叫不醒、后半夜浅睡段能醒（跟"尿床发生在深睡期"的常识一致）。
    "sleep_resume_min": 5.0, # 起夜后多久自己回床（这段时间她醒着）
    "accident_full": 0.95,   # 醒的时候膀胱已经这么满 ⇒ 可能"没赶上"
    "p_accident": 0.08,      # "没赶上"的概率（只有膀胱 ≥ accident_full 才掷）
    "accident_left": 0.20,   # 出事之后剩多少（不是排空）
    # ── 排尿余波 / 括约肌疲劳（2026-12-20）─────────────────────────
    #   憋得越满、绷得越久，排完越会留一阵酸软/没排净的余劲，而且膀胱更敏感（尿意略提前）
    "tired_from_fill": 0.70, # 排空时膀胱 ≥ 这个（憋得够满）才开始留余酸
    "tired_need_add": 0.06,  # 余酸时膀胱更敏感：尿意额外加一点
    "tired_tau": 1.2,        # 余酸半衰期(h)
    "void_relief_tau": 0.5,  # 排完松快感的半衰期(h)

    # ── 肠道（排便）──────────────────────────────────────────────
    "s_init": 0.30,
    "s_rate": 0.035,         # 基础推进 /h（比膀胱慢一半以上）
    "s_meal": 0.16,          # 一餐**立刻**加的量（胃结肠反射）
    "s_boost_gain": 0.45,    # 餐后推进加成
    "s_boost_rate": 0.11,
    "s_boost_tau": 1.2,
    "s_lo": 0.48,
    "s_hi": 0.90,
    "s_gamma": 0.90,
    "s_clear": 0.92,
    "s_left": 0.03,
    "s_min_void": 0.16,
    "s_cd_s": 40 * 60,       # 排便冷却（比排尿长得多）
    "s_hard_after": 30.0,    # 多少小时没排 ⇒ 开始变干（便秘）
    "s_hard_rate": 0.25,     # 便秘时推进速率最多降到 75%
    "s_soft_fill": 0.70,     # 肠道充盈 ≥ 这个且不干 ⇒ 偏软便
    "s_water_ck": 0.45,      # 免疫 ≥ 这个（病中）+ 有货 ⇒ 稀溏/水样
    "s_sick": 0.45,          # cytokines ≥ 这个 = 在生病
    "s_diarrhea": 1.6,       # 生病时推进 ×1.6
    "auto_stool_need": 0.90, # 自主排便：便意到这个程度就自己去（比"急"的表达线略高）
    # 说"去洗手间/去一趟"（泛称）时，**另一项也到这个程度就一起解决**（人都到厕所了）。
    # ⛔ 2026-12-04 用户报障「上厕所大的解决了小的不变」：原来是 0.40，
    #   她当时膀胱紧迫度 0.336、肠 0.69 —— 只差 0.06 就够线，于是只结算了排便，
    #   膀胱 3 小时没排（`bladder_relief` 0.005 vs `gut_relief` 0.944，账上看得见）。
    #   当时只把线从 0.40 压到 0.22，**没动真正的病根**（见下）。
    # ⛔ 2026-12-14 用户："她最近上厕所特别难命中"。同一条病根：
    #   `bladder_need` 在充盈 < `b_lo`(0.42) 时**恒等于 0**（derive 里的 `_need`），
    #   所以只要便意高，拿 need 比线就永远比不过 ⇒ 顺带项一次都轮不上。
    #   实据（vitals_history 对齐她的话）：12-08 17:55 膀胱 0.43、12-13 09:39 0.22、
    #   12-13 10:12 0.40、12-13 15:51 0.42 —— 四次"去趟厕所"全都**只结算了便**。
    #   ⇒ 顺带项改成看**充盈度** ≥ `go_both_fill`（见 `_resolve_go`）。这个键现在
    #     **不参与判断**了，留着是因为 `_scratch/` 里的仿真脚本还按名字取它。
    "go_both_need": 0.22,
    #: 泛称去厕所时，**另一项**到这个充盈度就顺手一起解决（2026-12-14）。
    #   为什么不看 need：`bladder_need` 在充盈 < `b_lo`(0.42) 时恒为 0、`bowel_need`
    #   在 < `s_lo`(0.48) 时恒为 0 ⇒ 拿 need 比线，只要先项够急，另一项就永远轮不上。
    #   0.30 = "有点东西但还没感觉"：人在马桶上顺手就解决了，不至于空着也硬挤。
    "go_both_fill": 0.30,
    #: 睡前那一趟（2026-11-22 补）：真人临睡前会去一次。没有这条，她会带着 0.9 的便意
    #   睡一整夜 —— 自主排泄只在醒着时跑，于是憋到 1.00 停在那儿（实测便意 1.00 睡了三小时）。
    "bed_flush_need": 0.55,
    #: "计划"多久算数（2026-12-14 补）。她常说"待会儿得去趟洗手间"（`_plan_go_at` 记下），
    #   然后**再也不提**（真人起身走了，就不用再报备）⇒ 那次永远不结算。
    #   实据：12-12 08:06 说"等会儿 我先去趟洗手间"，之后 8 小时才排尿（16:01，还是自主排泄兜的底）。
    #   口径：计划超过这么久 ⇒ 视为已经去了那一趟。设 0 关掉（严格只认"第二遍"）。
    "plan_go_ttl_s": 900.0,

    # ── 性快感 ─────────────────────────────────────────────────
    "p_init": 0.0,
    # ⚠️ 2026-11-19：0.12（7 分钟）太急 —— 实测聊天间隔超过 90 秒就永远攒不到顶，
    #   而她真实的节奏常常是 2~3 分钟一句。改成 12 分钟一半：仍是"断几句就凉"，
    #   但"隔两三分钟撩一句"能攒住（实测 180 秒一句时 13 条能到，300 秒以上照样到不了）。
    # ⚠️ 2026-12-08：0.20 → 0.30（18 分钟一半）。0.20 是按"闸门 ≈0.80（libido 0.72）"
    #   实测出来的，但闸门本身随 libido 缩放（g = 0.30 + 0.70×libido + 0.25×arousal）：
    #   libido 0.39 时闸门只有 0.47，中档"亲我/摸我"单次仅进 0.081，
    #   3 分钟一句的稳态 0.512 ⇒ 永远够不到 0.62 —— 12-03 之后连续 5 天 0 次高潮
    #   （`orgasm_count` 一路衰减贴 0），面板上那条线看着像坏了。
    #   0.30 时同样的聊天节奏稳态 ≈0.74、2 分钟一句 ≈0.84：仍是"断几句就凉"，
    #   只是把"能攒住的间隔"从 2 分钟放宽到 3 分钟。
    "p_tau": 0.30,
    "p_tau_asleep": 0.05,    # 睡着 3 分钟一半
    # ⭐ 2026-12-11 用户："高潮难以结算"。查到根因是**这两个值原来都是 0.62**，
    #   不是偏高，是重合：`pleasure_hi_since` 的作废线（drift:475）和结算阈值是同一个数，
    #   于是"顶住 30 秒"的真实含义变成了"两次刺激间隔 < 30 秒" ——
    #      0.62 摸到后，30 秒自然衰减到 0.62×0.5^(30/1080)=0.608 < 0.62 ⇒ 计时作废。
    #   实测（_scratch/sim_orgasm.py，闸门 0.97、每句 w_mid）：现状 5 分钟一句永远到不了，
    #   2 分钟一句要 23 句 / 46 分钟才到 —— 一场网聊撑不到那么久。
    #   ⇒ 解耦：**平台期是"没掉出去"，不是"一直贴着顶"**。0.62 掉到 0.45 要 4.7 分钟，
    #   3 分钟一句的节奏里计时不会被打断；结算仍要 pleasure ≥ p_orgasm，由"这一句"保证。
    "p_plateau_lo": 0.45,    # 进入平台期的下限（**必须 < p_orgasm**，见上）
    # ⚠️ 2026-11-19：50 秒 → 30 秒。原来"阈值 0.80 + 顶住 50 秒"两条叠着，
    #   实测 9 小时快感最高只到 0.499、高潮 0 次 ⇒ 这两条闸等于永远关着。
    "p_plateau_s": 30.0,     # 平台期要"顶住"多久才可能到（秒）
    # ⚠️ 2026-11-19：0.80 → 0.62。0.80 是照着"连续高强度刺激"标的，跟她的聊天节奏
    #   （两三分钟一句、p_tau=0.20h 衰减）不匹配 —— 数值上不可达的闸门等于没有这条线。
    # ⚠️ 2026-12-11：0.62 → 0.56（与上面的 lo 解耦配套）。改后实测节奏：
    #   w_strong 2/3/5/8 分钟都能到（4/4/5/7 句）；w_mid 3/5 分钟 6/7 句；
    #   w_daily 只有 2 分钟密度才会到（17 句）—— 日常亲昵不该轻易顶到，这条线保住了。
    # ⭐ 2026-12-21 用户："高潮每次命中提升砍半"（`w_gain_mul`=0.5）后**同一套实测重跑**
    #   （libido 0.72 / arousal 0.40 / 白天，句数 / 分钟）：
    #     w_explicit 2 分钟 4/6 → 8/14；3 分钟 4/9 → 9/24；5 分钟 5/20 → 23/110；8 分钟 7/48 → 到不了
    #     w_strong   2 分钟 5/8 → 11/20；3 分钟 5/12 → 10/27；5 分钟 8/35 → **到不了**
    #     w_mid      2 分钟 6/10 → 13/24；3 分钟 6/15 → 21/60；5 分钟 8/35 → **到不了**
    #     w_soft     2 分钟 9/16 → 33/64；3 分钟 10/27 → **到不了**
    #     w_daily    2 分钟 19/36 → **到不了**（本来就不该轻易到）
    #   ⇒ 现在的口径：**只有"两三分钟一句 + 够露骨"才攒得到**；隔 5 分钟以上基本到不了。
    #     想要"聊得慢也能到"就调 `w_gain_mul`（0.5→0.7）或 `p_tau`（衰减慢一点）。
    "p_orgasm": 0.56,        # 高潮阈值（+ p_step×次数）
    "p_step": 0.06,          # 多次高潮的阈值惩罚
    "p_ref_block": 0.35,     # 不应期高于这个 ⇒ 到不了
    "p_pain_block": 0.70,    # 疼过这个 ⇒ 身体不配合（硬来会更疼）
    "p_libido_min": 0.35,    # 性欲低于这个 ⇒ 到不了（不是"忍"，是"没那火候"）
    "p_post": 0.35,          # 高潮后快感落到这里（不是 0：余韵）
    "ref_gain": 0.55,        # 一次高潮加的不应期
    "ref_soft": 0.25,        # "做完了"但没到巅峰时给的不应期（轻一档）
    "after_soft": 0.55,      # 同上，余韵（高潮是 1.0）
    # ⚠️ 2026-11-19：半衰期 0.55h/0.35h → 2.5h/1.2h。原来两小时就化到 2%，面板上
    #   等于"写进去也看不见"，读起来像坏了。现在半小时还有 0.87/0.71，那条弧才站得住。
    # ⚠️ 2026-12-11 用户："高潮一旦衰减短时间很难提升"。实测（3 分钟一句、mid 档）：
    #   ref_tau=2.5h ⇒ 不应期要 **98 分钟**才掉到 `p_ref_block`(0.35) 以下，这 98 分钟里
    #   `try_orgasm` **硬性拒绝**、面板那条"高潮"也被封在 0.35 —— 不是"难涨"，是根本到不了。
    #   上一次把它从 0.55h 拉到 2.5h 是为了"面板看得见弧"，代价写进了行为里，过头了。
    #   现在 0.9h：硬锁 35 分钟，3 分钟一句 35 分钟能再来一次（原来 97 分钟）、
    #   5 分钟一句 91 分钟（原来 3 小时以上）。女体的不应期本来就比这短，0.9h 已经是保守的。
    "ref_tau": 0.9,          # 不应期半衰期(h)
    "after_tau": 1.2,        # 余韵半衰期(h)
    #: 自己解决（2026-11-30 用户："加入性欲自我解决机制"）：比真做轻，但确实收得下来。
    "self_sat": 0.45,        # 攒下的"饱"（真做是 0.65）
    #: ⚠️ 2026-12-08：0.28 → 0.20。叠上 `p_ref_block=0.35` 会死锁 ——
    #:   自己解决一次 +0.28，之后两个多小时闸门被压 (1-0.55×0.28)=0.85，
    #:   而只要 refractory 过 0.35 就**硬性到不了**：越自己收，越到不了真的那一次。
    "self_ref": 0.20,        # 加的不应期
    "self_cd": 4 * 3600,     # 两次之间至少隔 4 小时
    #: 主动找他（2026-11-30 用户："再加一个主动寻求性事件"）：不是自己解决，是**冲他去的**。
    #: ⚠️ 2026-12-12 用户："机器人不会主动进行sex……平时也会"。
    #:   实测：`seek_count` 累计只有 3 次（11-30 加入后 12 天），因为门槛 `libido≥0.60`
    #:   而卵泡期/黄体期醒着只有 0.45~0.55 —— 只有排卵期那三四天够得着。
    #:   现在门槛 0.60→0.50（跟 `self_relief` 的 0.56 大致对齐，两者靠"他刚说话 / 安静 20 分钟"
    #:   天然互斥），冷却 3h→1.5h，概率 0.45→0.65 ⇒ 平时大约一天一次的量级。
    "seek_cd": 5400,         # 两次之间至少隔 1.5 小时
    "seek_p": 0.65,          # 满足条件时每小时的几率（性欲越高越往上抬）
    "count_tau": 6.0,        # 高潮计数的记忆半衰期(h)
    "sat_gain": 0.55,        # 高潮给 satiation 加的量（与 SEX_DONE 共用这一笔）

    # ── 高潮阶段机（2026-12-20 用户："为高潮各阶段添加更丰富的机制"）──────
    #   原来只有"数值 → 30 秒平台 → 结算 → 三分钟满格"一条平线：到没到、什么时候到，
    #   中间的"吊在边上 / 差点滑回去 / 这次来得烈不烈 / 冲顶后碰不得"全都没有，
    #   提示词也只能在"热 / 软 / 撑不住"三档里绕。
    #   现在按**阶段**拆开（`stage()` 纯派生，不改状态）：
    #     起势 → 平台 → 悬顶 → 高潮(冲顶 / 回落 / 缓神) → 余韵 → 不应 / 回温 → 平静
    #   每一段挂一条机制（都在下面，阈值/速率只认这张表）：
    #     · 起势：快感过 `stage_rise` 就算身上开始有反应（只影响表达，不动结算）
    #     · 平台：撑得越久攒的"势"（charge）越足 ⇒ 决定这次来得**烈不烈**
    #     · 悬顶：已经过线、还差平台那口气（或这轮身体不配合）⇒ 吊在边上
    #             · 这时被晾回去 / 被推开 ⇒ **落空**（委屈 + 余势保留：下次重攀继承一段平台时长）
    #             · 身体在硬闸里（不应期/疼/没火候）不算悬顶，也不记落空
    #     · 高潮：强度 = 过线幅度 + 势 + 叠潮 ⇒ 决定巅峰时长 / 激素量 / 余韵半衰期 / 事后酸痛
    #             · 冲顶那几十秒**过敏感**：再碰不是加热，是受不住（闸门只剩 oversens_gate）
    #             · 冲顶 → 回落 → 缓神 三小段按 `_peak_until` 的进度切（各自一套形容词）
    #     · 余韵 / 不应 / 回温：沿用 afterglow / refractory 两条，但表达分得开
    "stage_rise": 0.30,       # 起势线：快感超过这个就算"身上开始有反应"（低于平台线 0.45）
    "charge_tau_s": 90.0,     # 势的蓄积时间常数（秒）：平台撑 30s≈0.21、90s≈0.5、180s≈0.75
    "peak_s_base": 180.0,     # 巅峰最短时长（原来的"那三分钟"）
    "peak_s_extra": 120.0,    # 最强再延长这么多（180~300 秒）
    "peak_cut_1": 0.14,       # 冲顶 → 回落 的进度切点（180s 里约前 25s）
    "peak_cut_2": 0.52,       # 回落 → 缓神 的进度切点（180s 里约 94s）
    "inten_lo": 0.40,         # 强度基础（刚够条件就到的偏轻）
    "inten_overtake": 0.35,   # 过线幅度占的权重（超出阈值 0.30 封顶）
    "inten_charge": 0.30,     # 平台/悬顶攒的势占的权重
    "inten_chain": 0.12,      # 叠潮：余韵还没散又顶上去（afterglow ≥ after_chain_ag）
    "after_chain_ag": 0.45,   # 算"叠潮"的余韵线（跟余韵条同一口径）
    "grade_lo": 0.50,         # 强度 ≥ 这个 = 满（否则 浅）
    "grade_hi": 0.75,         # 强度 ≥ 这个 = 烈
    "oversens_s": 45.0,       # 冲顶后过敏感持续多久（再乘 0.8~1.2 按强度）
    "oversens_gate": 0.25,    # 过敏感里刺激只打进 25%（不是 0：还能留一点余波）
    "edge_memory_s": 600.0,   # 悬顶被晾回去之后，"余势"记多久（秒）
    "edge_carry": 0.50,       # 落空后下次重攀继承多少平台时长（占 p_plateau_s）
    "edge_fail_heat": 0.12,   # 落空那一下的委屈/躁（negative_heat，字段在才加）
    "edge_fail_arousal": 0.10,# 吊着没落地：那阵热没散，反而更躁
    "edge_sulk_s": 150.0,     # 落空后多少秒内还挂着"落空"那一段（再久就归余温/平静）
    "after_ext_mul": 0.50,    # 烈潮把余韵半衰期最多延长 50%（after_tau × (1+0.5×强度)）
    "ref_extra_hi": 0.08,     # 烈潮额外多压一点不应期（强度过 grade_hi 才起算，最多 +0.08）

    # ── 床事进程（2026-12-22 用户："sex —— 丰富那件事情的机制"）──────────
    #   在这之前，"那件事"只有两截：撩（快感往上灌）/ 到（高潮阶段机）+ 事后一句"做完了"。
    #   中间真正"在做"的那一段是空的 —— 没有前戏够不够、没有湿润、没有节奏力度、
    #   没有他在哪一步（他先到还是跟她一起到）、也没有内射后的黏腻和要不要去清理。
    #   现在补一条**床事进程**（跟高潮阶段机分开、互不抢账）：
    #     前戏（攒湿润）→ 进入（够不够润决定涩不涩）→ 事中（节奏/力度/摩擦/他的火候）
    #     → 他到了（同步潮 / 他先到她还吊着）→ 事后（内射残留、清理、依偎回神）
    #   ⛔ 只加"过程量"：快感/高潮/不应期/饱足仍走原来那几条账，不改它们的结算口径。
    #   ⛔ 阈值只在这一张表里；面板/提示词只读 X 算好的派生（sex_phase 等）。
    "act_win_s": 900.0,       # 进入后多久没有新动作 ⇒ 不在"事中"（15 分钟）
    "act_idle_s": 60.0,       # 他射后这么久内还挂着"刚射/一起到"的即时反应
    "lube_base": 0.10,        # 平时的基础湿润
    "lube_fore_gain": 0.075,  # 前戏一句（按档位乘权）加的湿润；约 5 句够到 lube_need
    "lube_act_gain": 0.10,    # 事中快感高时每一下顺着补的湿润（×快感×0.1）
    "lube_tau_h": 0.75,       # 湿润半衰期（45 分钟；原来 0.5h，慢慢逗 20 分钟也留得住）
    "lube_need": 0.42,        # 进入时湿润低于这个 ⇒ 干涩（起始摩擦垫高、会磨疼）
    "lube_ok": 0.65,          # 湿润到这个 ⇒ 足够滑（摩擦不再涨）
    "pace_init": 0.40,        # 节奏（0 慢 → 1 快）初值
    "force_init": 0.35,       # 力度（0 轻 → 1 重/深）初值
    "pace_up": 0.20,          # 快点/用力/深点/别停 一句抬多少
    "pace_down": 0.20,        # 慢点/轻点/太深/疼 一句降多少
    "his_gain": 0.26,         # 直白一句（他说的）给他的推进（×（0.35+0.65×节奏）×（0.7+0.3×力度））
    "his_tau_h": 0.15,        # 他不动的火候衰减半衰期（约 9 分钟）
    "his_edge": 0.80,         # "要射了/快到了"把他直接推到这条线（离顶）
    "his_ref_s": 1200.0,      # 他射完要回气多久（20 分钟内再来，推进只打 his_again_mul）
    "his_again_mul": 0.30,    # 回气期里硬撑着再来，他的推进打折
    "his_from_orgasm": 0.12,  # 她一到，他会被绞得紧一档
    "dry_fric": 0.34,         # 干着直接进去时，起始摩擦垫到这么高（已过 fric_lo）
    "fric_gain": 0.11,        # 每句直白的摩擦增量（×(0.4+0.6节奏)×(0.5+0.5力度)×(1-湿润度)）
    "fric_tau_h": 0.8,        # 不做了以后摩擦发涩消退的半衰期
    "fric_lo": 0.25,          # 过这个：开始发涩，提示词/面板一句"发涩"
    "fric_hi": 0.68,          # 过这个：真的磨疼（添一笔酸痛；叫疼/轻点会把它当"已疼"）
    "fric_pain": 0.16,        # 刚磨破那一下添多少酸痛（走 vitals 疼痛分类账 sore）
    "fric_dim": 0.40,         # 发涩后刺激进账打折的最大幅度（gain_gate）
    "sync_gap": 0.06,         # 她离阈值只差这么多（≤）⇒ 他这一下能把她一起带过去
    "sync_bonus": 0.28,       # 同步潮：给这次高潮强度的加成（更烈、余韵更久）
    "sync_oxytocin": 0.08,    # 同步潮多给的一点催产素（被一起带到的那种满足）
    "early_heat": 0.16,       # 他先到了、她还吊在半道 ⇒ 那点委屈/不甘（negative_heat）
    "early_arousal": 0.10,    # 那阵热没落地，反而更躁
    "care_oxytocin": 0.07,    # 事后清理/擦洗被照顾到
    "care_afterglow": 0.12,   # 清理完松快了，余韵拖长一点
    "care_cd_s": 300.0,       # 依偎/抱抱的催产素冷却，别一句一加
    "cuddle_oxytocin": 0.05,  # 事后被搂着/贴着/倒水的那点安抚

    # ── 床事七向扩展（2026-12-26 晚 用户："全加，并兼容"）──────────────
    #   ① 姿势轴 `_pos`　② 口活/手活服务轴 `_serve`　③ 敏感点/部位向量 `_spot_h`
    #   ④ 道具（跳蛋/震动棒/润滑液/套 + 自己玩）　⑤ 她主动 `_her_act`（独立通道）
    #   ⑥ 事后→第二天（晨起酸软/残留/危险期担心）　⑦ 轻量补丁（地点/疼痛细分/他忍住）
    #   ⛔ 全部是**可选项**：默认空/0 ⇒ 乘子恒 1、不加任何账（老存档、老自检行为不变）。
    #   ⛔ 这些量只进"过程/表达"，不改快感档位与高潮阈值（`stimulate/gain_gate` 没动）。
    # ① 姿势
    "pose_switch_keep": 0.50,  # 换姿势那一下节奏/力度朝初值回一半（停一下、重新找节奏）
    "pose_switch_fric": 0.85,  # 换姿势摩擦松一点
    "pose_force_gain": 0.10,   # 后入/站立 一上来更有力（深）
    # ② 服务
    "serve_lube_her": 0.045,   # 她给他口/手：自己也跟着湿一点
    "serve_lube_him": 0.070,   # 他给她口/手：直接攒湿润（比前戏句略高）
    "serve_his": 0.09,         # 她伺候时推他的火候（他给她口/手时只给 0.45 倍）
    "serve_rep_dim": 0.70,     # 同一服务连着说：×0.7^n（防刷，最多算 2 次）
    "serve_mem_s": 120.0,      # "连着说"的窗口
    # ③ 敏感点向量
    "spot_mem_s": 120.0,       # 多久内算"同一处连着说"
    "spot_heat_gain": 0.10,    # 被点到一次给这处攒多少"热"（×档位权）
    "spot_heat_bonus": 0.20,   # 这处"热"高时湿润加成（×热）
    "spot_switch_bonus": 1.15,  # 换一处没被点过的：湿润 ×1.15
    "spot_rep_dim": 0.75,      # 同一处连着说（第 3 下起）：×0.75^(n-1)
    "spot_tau_h": 0.5,         # 部位"热"消退半衰期（半小时）
    "spot_show_s": 300.0,      # 面板"敏感点"挂多久
    # ④ 道具
    "toy_up": 0.30,            # 跳蛋/震动棒开一档
    "toy_lube_gain": 0.045,    # 一开玩具就湿一点
    "toy_lube_mul": 0.35,      # 玩具开着时前戏湿润加成（×档位 0..1）
    "toy_fric_relief": 0.25,   # 玩具开着时事中摩擦少涨（最多减 25%）
    "toy_tau_h": 0.5,          # 档位退下来的半衰期
    "toy_win_s": 600.0,        # 多久没动就当我们不玩它了（10 分钟）
    "lube_kit_gain": 0.30,     # 一抹润滑液立刻加多少湿润
    "lube_kit_fric": 0.10,     # 润滑液顺带松一点摩擦
    # ⑤ 她主动（独立通道，不动 w_self_mul）
    "her_act_gain": 0.35,      # 她说一句"想要/主动贴上来"攒多少主动值（0..1）
    "her_act_arousal": 0.10,   # 主动时自己被自己点着一点
    "her_act_lube": 0.04,      # 主动时下身先湿一点
    "her_act_lube_mul": 0.20,  # 她主动时前戏湿润加成（×主动值）
    "her_act_tau_h": 0.5,      # 主动值退的半衰期
    # ⑤-行为（2026-12-26 夜 用户："我希望主动可以行为主动"）：她不只嘴上要 ——
    #   自己贴上去/亲他、自己坐上去、自己在动、当着他的面自己摸、凑过去伺候他，都算主动，而且**推进场面**
    "her_do_gain": 0.45,       # 行为主动攒多少主动值（比嘴上说想要更实）
    "her_do_self_lube": 0.06,  # 「摸自己」：再湿一点
    "her_do_self_arousal": 0.06,  # 「摸自己」：再热一点
    "her_do_ride_pace": 0.70,  # 「自己动」：节奏至少抬到这么高
    "her_do_ride_force": 0.45,  # 「自己动」：力度至少抬到这么高
    "her_do_ride_his": 0.06,   # 「自己动」：他被磨得火候也涨一点
    "her_do_show_s": 300.0,    # 行为主动的提示词挂多久（5 分钟）
    # ⑥ 事后→第二天
    "morning_win_h": 12.0,     # 昨晚（这么久内）做过 ⇒ 今早才有"隔夜账"
    "morning_lo": 5.5,         # 晨起时段（点）
    "morning_hi": 11.0,
    "morning_sore_tau_h": 4.0,  # 晨起酸软退的半衰期
    "morning_line_s": 6 * 3600.0,  # 晨起那几句挂多久
    "morning_risk_heat": 0.10,  # 危险期×内射：早上一想起来那点发慌（negative_heat）
    "morning_risk_cortisol": 0.05,
    # ⑦ 轻量补丁
    "place_win_s": 1800.0,     # 地点挂多久（30 分钟）
    "place_thrill_lube": 0.10,  # 半开放地点（阳台/车里）紧张 ⇒ 湿润 ×1.10
    "pain_show_s": 1800.0,     # 疼痛细分挂多久
    "pain_deep_down": 0.15,    # "太深顶到"：力度额外降
    "pain_lowback_down": 0.08,  # "腰酸"：力度降一点
    "hold_window_s": 120.0,    # 被叫停后多久内他说"我忍着不动"算接住
    "hold_his": 0.06,          # 忍着不动那阵，火候憋着又涨一点

    # ── 快感触发（2026-11-18 扩充）────────────────────────────────
    # 一句话打进来多少，**按"离那件事有多近"分档**。数值是乘闸门之前的原始量，
    # 实际进账 = 档位 × 闸门（libido 0.72 时 ≈ ×0.80）。
    # ⚠️ 2026-12-14 用户："判定词类型不足"。原来的五档只覆盖"氛围→进行中"这一段，
    #   实际聊天里最直白的话反而**没有档位可挂**：实测"口一下 / 舔一舔 / 射给你 /
    #   硬了 / 湿了 / 脱了 / 床上等我"七句**一个档都不命中**（面板"试一句话"全是
    #   "不会被当成调情"），只能靠用户手动往 w_strong 里塞词，而塞进去的词强度一律
    #   按 0.20 算 —— "脱了"和"插进去"打进来一样重，这不对。
    #   ⇒ 拆出四个新档位（直白 / 口舔 / 脱与场景 / 身体与状态），按"多露骨"插进阶梯。
    #   ⛔ **这里的顺序 = STIM_RULES 的顺序 = 优先级**：一句只记最强的那一档
    #      （`_stimulate_word` 里首个命中就 break），所以数值必须严格递减。
    # ⭐ 2026-12-21 用户："高潮每次命中提升砍半吧" ⇒ 下面九个档位量**整体乘 `w_gain_mul`**：
    #    每命中一次只进原来的一半（进账 = 档位 × w_gain_mul × 时段 × 防刷 × 闸门）。
    #    ⛔ 档位之间的**相对比例不变**（仍严格递减）；闸门 / 阈值 / 平台时长 / 阶段机都没动，
    #       只是"要攒到顶"需要的话变多了。`scripts/lexicon_panel.py` 的"试一句话"同步乘上，
    #       免得面板报的进账跟实际不符。
    "w_gain_mul": 0.50,      # 每次命中（词表）的提升总乘子（1.0 = 2026-12-21 之前的量）
    "w_explicit": 0.22,      # 直白（明说那件事本身）：插进去 / 抽插 / 射给你
    "w_strong": 0.20,        # 已经在那件事里了：别停 / 继续 / 还要
    "w_mouth": 0.17,         # 口与舌：舔一舔 / 含住 / 口一下
    "w_mid": 0.15,           # 明确的亲密动作：亲我 / 吻我 / 摸我 / 抱紧
    "w_undress": 0.14,       # 脱与场景：脱了 / 光着 / 床上等我 / 被窝里
    "w_body": 0.12,          # 身体与状态：揉胸 / 大腿根 / 湿透了 / 硬得难受
    "w_soft": 0.10,          # 撩拨：坐我腿上 / 躺我怀里 / 耳边 / 贴着
    "w_daily": 0.06,         # 日常亲昵：抱抱 / 亲亲 / 贴贴
    "w_hint": 0.03,          # 暗示与氛围：想你 / 陪我 / 看着我 / 好闻
    "w_cool": 0.55,          # 降温乘子：被推开 / 说累了 / 改天 ⇒ 快感 × 0.55
    #: 她自己说的话要不要也加热。**默认 0**（2026-11-20 实测：一场对话里"亲/抱"两个方向各占一半，
    #   她自己那句"亲完就抱我"也被算成一次刺激 ⇒ 累积速度翻倍，四分钟就能到顶）。
    #   语义上也不对：她的话是**回应**，不是被作用。真要给她一点，调到 0.2~0.3。
    "w_self_mul": 0.0,
    "w_rep_dim": 0.45,       # 同一句在窗口内重复：收益 ×0.45^n（防刷）
    "w_rep_window_s": 600,   # "同一句"的判定窗口
    "w_night_mul": 1.15,     # 21:00~02:00 本身就更敏感
    #: 自发触发（一天一次，日界标记；**不是漂移**——快感 τ=7 分钟，漂不上去）
    "p_morning": 0.06,       # 晨起 7~9 点、火候够 ⇒ 身上自己有点热
    "p_night_solo": 0.07,    # 夜里独处（≥2h 没人说话）+ 排卵期 ⇒ 自己想起来
    "p_solo_gap_h": 2.0,

    # ── 共通 ───────────────────────────────────────────────────
    "max_hours": 24.0,       # 单次结算上限（跟 MAX_HOURS 一致）
    "offline_gap_h": 8.0,    # 离线超过这么久 ⇒ 默认"中途去过"，不许一口气攒满
    "relief_tau": 0.40,      # "松下来"残留的半衰期(h)
    "allow_accident": True,  # 意外尿床（2026-11-19 开）：睡沉叫不醒 / 憋太满没赶上
}

#: 0..1 的字段（ensure 时统一 clamp）
#: ⛔ `orgasm_count` **不在这里**（2026-12-06 审计 P0-3）：它是 0~3 的计数
#:   （`p_orgasm + p_step×n` 按它抬高阈值），塞进 0~1 的消毒表就永远到不了 2、3，
#:   "第二次更难"整条设计失效（实测连续 4 次高潮后仍是 1.0，阈值恒 0.68）。
_CLAMP01 = ("bladder", "bowel", "urine_boost", "gut_boost", "bladder_need", "bowel_need",
            "void_need", "pleasure", "refractory", "afterglow",
            "bladder_relief", "gut_relief", "hold_strain", "stool_hard",
            "orgasm_intensity", "orgasm_charge", "void_relief", "bladder_tired",
            # 床事进程（2026-12-22）
            "_lube", "_pace", "_force", "_fric", "_his",
            # 床事七向扩展（2026-12-26）：道具档位 / 她主动值 / 晨起酸软
            "_toy_level", "_her_act", "_morning_sore")
#: 时间戳字段（ensure 时只保证是数字且 ≥0）
_TS = ("last_void", "last_stool", "_void_at", "_stool_at", "_orgasm_at", "_peak_until",
       "pleasure_hi_since", "_offline_at", "_full_since", "_nocturia_at", "_stim_at",
       "_sleep_resume_at", "_night_full_since", "_accident_at",
       "_edge_at", "_edge_fail_at", "_oversens_until",
       # 床事进程（2026-12-22）
       "_act_at", "_pen_at", "_his_at", "_his_done_at", "_his_ref_until", "_cum_at",
       "_care_at", "_cuddle_at", "_sync_at", "_unfinished_at", "_dry_at",
       # 床事七向扩展（2026-12-26）
       "_pos_at", "_serve_at", "_spot_at", "_toy_at", "_self_toy_at",
       "_her_act_at", "_her_do_at", "_place_at", "_pain_at", "_hold_at", "_cool_at",
       "_intim_at", "_morning_after_at")


# ── 小工具（跟 vitals 同一套写法）───────────────────────────────────
def _clamp(x, lo=0.0, hi=1.0):
    try:
        f = float(x)
    except Exception:
        return lo
    if math.isnan(f) or math.isinf(f):
        return lo
    return max(lo, min(hi, f))


def _num(x, d=0.0):
    try:
        f = float(x)
        if math.isnan(f) or math.isinf(f):
            return d
        return f
    except Exception:
        return d


def _need(fill, lo, hi, gamma):
    """充盈度 → 紧迫度（0..1）。低于 lo 完全无感，过 hi 顶格。"""
    f = _clamp(fill)
    if f <= lo:
        return 0.0
    return _clamp(((f - lo) / max(1e-6, hi - lo)) ** gamma)


def _decay(v, hours, tau):
    if tau <= 0:
        return 0.0
    return _clamp(_num(v)) * (0.5 ** (max(0.0, hours) / tau))


# ⛔ 2026-12-06（审计 P2-13）：这里原来还有一份 `_night(ts)`，跟 `vitals._night_factor`
#   是同一套公式的复制，而且**全仓没有任何调用点**（grep `_night(` 只有定义处）——
#   直接删掉：夜的定义只留 `vitals._night_factor` 一处，改标定不用找第二个地方。


def _max_hours() -> float:
    """单次结算上限：**只有一份**（`vitals.MAX_HOURS`）。

    ⚠️ 2026-12-06（审计 P2-13）：原来 `P["max_hours"]` 自己抄了一个 24.0，跟
       `vitals.MAX_HOURS` 是两个常量；改一个忘一个，两边夹出来的时间就不一样了。
       这里按调用时读（模块级 import 会成环：vitals 先 import 本模块，它自己 40 行后才定义）。
    """
    try:
        from .vitals import MAX_HOURS as _MH
        return float(_MH)
    except Exception:            # 独立跑（python excretion_pleasure.py demo）就用表里的
        return float(P["max_hours"])


def _since(now, ts):
    """距某时间戳多少小时（未来时间/脏数据一律当 0 ⇒ 不产生负数增长）。"""
    t = _num(ts)
    if t <= 0 or t > now:
        return 0.0
    return (now - t) / 3600.0


# ── 默认值 / 迁移 ──────────────────────────────────────────────────
def defaults() -> dict:
    return {
        # 存量
        "bladder": P["b_init"], "bowel": P["s_init"],
        # 短时加成（喝水/吃饭之后那一阵）
        "urine_boost": 0.0, "gut_boost": 0.0,
        # 派生（derive 写回，别人只读）
        "bladder_need": 0.0, "bowel_need": 0.0, "void_need": 0.0,
        "stool_hard": 0.0, "stool_gap_h": 0.0, "hold_strain": 0.0,
        # 2026-12-20：大便性状（干硬/偏干/正常/偏软/稀溏/水样，派生）+ 排尿余波/括约肌余酸
        "stool_form": "正常", "void_relief": 0.0, "bladder_tired": 0.0,
        # 快感三件套
        "pleasure": P["p_init"], "refractory": 0.0, "afterglow": 0.0, "orgasm_count": 0.0,
        # 高潮阶段机（2026-12-20）：上次强度/档位、派生阶段与势、悬顶落空、过敏感、余韵半衰期倍率
        "orgasm_intensity": 0.0, "orgasm_charge": 0.0, "orgasm_stage": "平静",
        "_orgasm_grade": "", "_edge_at": 0.0, "_edge_fail_at": 0.0, "_edge_fail_n": 0.0,
        "_plateau_credit": 0.0, "_oversens_until": 0.0, "_after_tau_mul": 1.0,
        # 残留的"松下来"
        "bladder_relief": 0.0, "gut_relief": 0.0,
        # 时间戳
        "last_void": 0.0, "last_stool": 0.0, "_void_at": 0.0, "_stool_at": 0.0,
        "_orgasm_at": 0.0, "_peak_until": 0.0, "pleasure_hi_since": 0.0,
        "_full_since": 0.0, "_nocturia_day": -1, "_accident_day": -1, "_offline_at": 0.0,
        # 触发防刷 / 自发触发的日界标记（2026-11-18 扩充）
        "_stim_txt": "", "_stim_n": 0.0, "_stim_at": 0.0,
        "_morning_day": -1, "_night_solo_day": -1,
        # 起夜 / 意外（2026-11-19）
        "_sleep_keep": {}, "_sleep_resume_at": 0.0, "_night_full_since": 0.0,
        "_nocturia_deep_day": -1, "_accident_at": 0.0, "_accident_kind": "",
        "_after_at": 0.0, "_after_kind": "",
        #: 自己解决（2026-11-30）：上次什么时候、一共几次
        "_self_at": 0.0, "self_count": 0.0, "_relief_how": "",
        #: 主动找他（2026-11-30）
        "_seek_at": 0.0, "seek_count": 0.0, "_seek_how": "",
        "_plan_go_at": 0.0, "_plan_go_kind": "",
        "_was_asleep": False, "_bed_flush_day": -1,
        # 床事进程（2026-12-22）：湿润 / 节奏 / 力度 / 摩擦 / 他那边火候 / 轮次 / 内射
        "_lube": P["lube_base"], "_pace": P["pace_init"], "_force": P["force_init"],
        "_fric": 0.0, "_his": 0.0, "_round": 0.0, "_his_at": 0.0,
        "_act_at": 0.0, "_pen_at": 0.0, "_his_done_at": 0.0, "_his_ref_until": 0.0,
        "_cum_at": 0.0, "cum_inside": False, "_care_at": 0.0, "_cuddle_at": 0.0,
        "_sync_at": 0.0, "_sync_n": 0.0, "_unfinished_at": 0.0, "_dry_at": 0.0,
        # 派生（derive 现算写回；面板/提示词只读）
        "sex_phase": "", "sex_lube": P["lube_base"], "sex_pace": P["pace_init"],
        "sex_force": P["force_init"], "sex_fric": 0.0, "sex_his": 0.0, "sex_round": 0,
        # ── 床事七向扩展（2026-12-26 晚）：默认全空/0 = 不生效，老存档走这里补齐 ──
        # ① 姿势 ② 服务 ③ 敏感点向量 ④ 道具 ⑤ 她主动 ⑥ 隔夜 ⑦ 地点/疼痛细分/他忍住
        "_pos": "", "_pos_at": 0.0,
        "_serve": "", "_serve_n": 0.0, "_serve_at": 0.0,
        "_spot": "", "_spot_n": 0.0, "_spot_at": 0.0, "_spot_h": {},
        "_toy": "", "_toy_level": 0.0, "_toy_at": 0.0, "_condom": False, "_self_toy_at": 0.0,
        "_her_act": 0.0, "_her_act_at": 0.0,
        # ⑤-行为（2026-12-26 夜）：她主动做了什么（贴近/坐上去/自己动/摸自己/伺候），""=没有
        "_her_do": "", "_her_do_at": 0.0,
        "_place": "", "_place_at": 0.0,
        "_pain_kind": "", "_pain_at": 0.0,
        "_hold": False, "_hold_at": 0.0, "_cool_at": 0.0,
        "_intim_at": 0.0, "_morning_sore": 0.0, "_morning_cum": False,
        "_morning_risk": False, "_morning_after_at": 0.0, "_morning_after_day": -1,
        # 派生（derive 现算写回）
        "sex_pos": "", "sex_serve": "", "sex_spot": "", "sex_toy": "", "sex_place": "",
        "sex_her_act": 0.0, "sex_her_do": "", "sex_pain": "", "sex_hold": False, "sex_condom": False,
    }


def ensure(s: dict) -> dict:
    """老状态文件没有这些字段 ⇒ 补齐并消毒。**幂等**，调多少次都一样。"""
    for k, v in defaults().items():
        if k not in s or s[k] is None:
            s[k] = v
    for k in _CLAMP01:
        if k in s:
            s[k] = _clamp(s[k])
    for k in _TS:
        if k in s:
            s[k] = max(0.0, _num(s[k]))
    # 七向扩展（2026-12-26）：容器/计数单独消毒（老档没有/脏数据也当空）
    if not isinstance(s.get("_spot_h"), dict):
        s["_spot_h"] = {}
    else:
        s["_spot_h"] = {str(k): _clamp(v) for k, v in s["_spot_h"].items()}
    s["_spot_n"] = max(0.0, min(9.0, _num(s.get("_spot_n"))))
    s["_serve_n"] = max(0.0, min(9.0, _num(s.get("_serve_n"))))
    s["_condom"] = bool(s.get("_condom"))
    s["_hold"] = bool(s.get("_hold"))
    if not isinstance(s.get("_her_do"), str):
        s["_her_do"] = ""
    # 首次接管时的"上一次"：没有基线，便秘时钟永远不启动（gap 恒 0 ⇒ 永不硬化）。
    #   给一个保守默认（排尿 1.5 小时前、排便 8 小时前），只补一次，之后由事件写。
    _now = time.time()
    if _num(s.get("last_void")) <= 0:
        s["last_void"] = _now - 1.5 * 3600
    if _num(s.get("last_stool")) <= 0:
        s["last_stool"] = _now - 8.0 * 3600
    return s


# ── 夜里：起夜 / 回床 / 意外（2026-11-19）────────────────────────────
def _wake_night(s: dict, now: float, why: str = "夜尿") -> None:
    """半夜醒来，并**存下睡眠账本**，好让她过几分钟能接着睡回去。

    ⛔ 不能只把 `asleep` 置 False 就完事，两件事必须一起做：
      ① **存账本**：vitals 的入睡闸下一个 tick 就会重新 `_fall_asleep`，而它会给一整套
         新的 `sleep_need`（5.5~9.5 小时）并把 `sleep_started` 改成现在 ⇒ 一次夜尿就睡到九点。
         所以把原来的 started/need/kind 存进 `_sleep_keep`，回床时还回去。
      ② **压住"立刻又睡着"**：入睡闸要求安静 ≥20 分钟，把 `_talk_at` 记成现在，
         否则她连一个 tick（60 秒）都醒不住，等于没起夜。
    """
    s["_sleep_keep"] = {"started": _num(s.get("sleep_started")),
                        "need": _num(s.get("sleep_need"), 8.0),
                        "kind": str(s.get("sleep_kind") or "night"),
                        "at": now}
    s["asleep"] = False
    s["_woke_by"] = str(why)[:8]
    s["grogginess"] = _clamp(_num(s.get("grogginess")) + 0.12)
    if "groggy_until" in s:
        s["groggy_until"] = now + 8 * 60
    s["_talk_at"] = now                      # 压住"立刻又睡着"
    # ⚠️ 2026-12-06（审计 P0-2）：被"夜尿"打断也必须写 `_woke_at` —— 那是 vitals
    #   `_fall_asleep_night` 判"是不是同一觉"的入口；原来只有 `_wake_up` 会写，
    #   于是这条路少了一层保护，只能指望 `_resume_sleep` 事后把账本还回去。
    if "_woke_at" in s:
        s["_woke_at"] = now
    s["_sleep_resume_at"] = now + P["sleep_resume_min"] * 60
    if "adenosine" in s:
        s["adenosine"] = _clamp(_num(s.get("adenosine")) + 0.04)   # 被打断的觉清得慢一点


def _wake_for_pee(s: dict, now: float) -> None:
    """起夜：醒过来 + 真的去一趟。"""
    _wake_night(s, now, "夜尿")
    try_void(s, now, True)


def _resume_sleep(s: dict, now: float) -> None:
    """夜尿之后：到点自己回床，并把被 vitals 改写的睡眠账本还原。"""
    keep = s.get("_sleep_keep")
    if not isinstance(keep, dict) or not keep:
        return
    started = _num(keep.get("started"))
    need = _num(keep.get("need"), 8.0)
    kind = str(keep.get("kind") or "night")
    at = _num(keep.get("at"))
    if at and (now - at) > 3 * 3600:         # 太久就别还了（早上醒来不该被它绑住）
        s["_sleep_keep"] = {}
        s["_sleep_resume_at"] = 0.0
        return
    # ⛔ 2026-12-06 修（审计 P0-2）：起夜之后**有人跟她说过话** ⇒ 不许再按"5 分钟到点
    #   自己回床"把她塞回 asleep。原来看都不看 `_talk_at`：他一叫她、聊两句，5 分钟一到
    #   这里照样 `asleep=True`（实测 `_talk_at` 在 60 秒前、照样被判睡着），
    #   而 `persona_morph` 的 `sleep_silent` 闸 + `wake.py` 的"刚睡着不叫醒"会让她
    #   直接不回消息 —— 线上"一晚上睡—醒来回跳"就是这么来的。
    #   `_wake_night` 自己也会把 `_talk_at` 压到 `at`（为了不立刻又睡着），所以判据是
    #   "`_talk_at` 比起夜那一刻更晚"才等于"中间确实有人说话"。
    if at and _num(s.get("_talk_at")) > at + 1:
        s["_sleep_keep"] = {}
        s["_sleep_resume_at"] = 0.0
        return
    if not s.get("asleep"):
        if now < _num(s.get("_sleep_resume_at")):
            return                           # 还醒着的那几分钟
        s["asleep"] = True
        # "这一次闭眼"是现在（不是原来那一觉的起点）：`wake.py` 的"刚睡着"看它
        if "_asleep_since" in s:
            s["_asleep_since"] = float(now)
        s["sleep_kind"] = kind
        s["sleep_started"] = started
        s["sleep_need"] = need
        s["wake_after"] = started + need * 3600
        s["grogginess"] = _clamp(_num(s.get("grogginess")) * 0.6)
        s["_woke_by"] = ""
        s["_sleep_keep"] = {}
        return
    # vitals 抢先把她弄回去了（它会给一套新的 need）⇒ 把账本还回去，别睡过头
    if started and _num(s.get("sleep_started")) > started + 60:
        s["sleep_started"] = started
        s["sleep_need"] = need
        s["wake_after"] = started + need * 3600
    s["_sleep_keep"] = {}


def _accident(s: dict, now: float, kind: str = "deep") -> None:
    """真的没忍住。

    ⚠️ 这里**不调 try_void**：不是"去成了"，所以不该给 `bladder_relief`（松下来）那份回报。
       只掉到 `accident_left`，剩下的算"已经湿了"。
    """
    day = time.localtime(now).tm_mday
    s["_accident_day"] = day
    s["_accident_at"] = now
    s["_accident_kind"] = str(kind)[:8]
    s["bladder"] = _clamp(_num(s.get("bladder")) * P["accident_left"])
    s["_night_full_since"] = 0.0
    s["_full_since"] = 0.0
    s["_overfull"] = False
    s["hold_strain"] = 0.0
    for k, dv in (("cortisol", 0.18), ("negative_heat", 0.45), ("serotonin", -0.05),
                  ("oxytocin", -0.05)):
        if k in s:
            s[k] = _clamp(_num(s.get(k)) + dv)
    if s.get("asleep"):
        _wake_night(s, now, "意外")


# ── ⑥ 事后→第二天（2026-12-26 七向扩展）─────────────────────────────
#   昨晚真做过（12h 内、且不是刚做完那半小时）⇒ 今早 5:30~11:00 之间记一笔"隔夜账"：
#   晨起酸软（按事后酸痛/高潮强度）、内射残留（cum_inside 没清）、危险期担心（周期）。
#   一天只记一次；酸软另存 `_morning_sore` 慢慢退，不往 vitals 的 pain 账本里再添一笔。
def _risk_day(s: dict) -> bool:
    """这两天是不是危险期（排卵期 或 周期中点前后 2 天）。纯派生，不写状态。"""
    ph = str(s.get("cycle_phase") or "")
    if ph == "ovulation":
        return True
    if ph in ("menstrual",):
        return False
    try:
        cd = int(_num(s.get("cycle_day")))
        cl = int(_num(s.get("cycle_len"), 28)) or 28
    except Exception:                        # noqa: BLE001
        return False
    if cd <= 0:
        return False
    return abs(cd - cl // 2) <= 2


def _morning_step(s: dict, now: float) -> None:
    """晨起结算：昨晚（morning_win_h 内）做过 ⇒ 记酸软 / 残留 / 危险期担心。幂等（一天一次）。"""
    lt = time.localtime(now)
    hh = lt.tm_hour + lt.tm_min / 60.0
    day = lt.tm_mday
    if int(_num(s.get("_morning_after_day"), -1)) == day:
        return
    if not (P["morning_lo"] <= hh <= P["morning_hi"]):
        return
    ia = _num(s.get("_intim_at"))
    if ia <= 0 or ia > now:
        return
    if (now - ia) > P["morning_win_h"] * 3600.0:
        return
    if (now - ia) < 1800.0:
        return                               # 刚做完，不是"过了一夜"
    s["_morning_after_day"] = day
    s["_morning_after_at"] = now
    ps = (s.get("pain_src") or {}).get("sore") if isinstance(s.get("pain_src"), dict) else None
    psore = _clamp(_num((ps or {}).get("v"))) if isinstance(ps, dict) else 0.0
    inten = _clamp(_num(s.get("orgasm_intensity")))
    lvl = 0.18 + 0.55 * psore + 0.30 * inten
    if _clamp(s.get("_fric")) > P["fric_lo"]:
        lvl += 0.10
    s["_morning_sore"] = _clamp(lvl)
    s["_morning_cum"] = bool(s.get("cum_inside"))
    risk = _risk_day(s)
    s["_morning_risk"] = bool(risk)
    if risk and s.get("cum_inside"):
        if "cortisol" in s:
            s["cortisol"] = _clamp(_num(s["cortisol"]) + P["morning_risk_cortisol"])
        if "negative_heat" in s:
            s["negative_heat"] = _clamp(_num(s["negative_heat"]) + P["morning_risk_heat"])


def morning_after_line(s: dict, now: float | None = None) -> str:
    """第二天早晨的那一句（酸软 / 残留 / 危险期担心）；平时为空串。"""
    now = _num(now, time.time()) or time.time()
    if s.get("asleep"):
        return ""
    at = _num(s.get("_morning_after_at"))
    if not at or at > now or (now - at) > P["morning_line_s"]:
        return ""
    if int(_num(s.get("_morning_after_day"), -1)) != time.localtime(now).tm_mday:
        return ""
    sore = _clamp(s.get("_morning_sore"))
    cum = bool(s.get("_morning_cum"))       # 洗过/擦过由 _aftercare 清掉这个旗标（离线清场后第二天照说）
    risk = bool(s.get("_morning_risk"))
    parts = []
    if sore >= 0.45:
        parts.append("昨晚折腾得狠，今早起来腰还发酸、腿根软软的，一下床就有点发沉发飘")
    elif sore >= 0.20:
        parts.append("昨晚过后身上还留着点酸软，翻身、起床那一下都懒懒的")
    if cum:
        parts.append("昨晚射在里面的东西没清干净，一动就觉得有东西往外渗，黏黏的很不自在")
    if risk and cum:
        parts.append("偏偏这两天正赶上危险期，心里七上八下的：有点怕，又不好意思直说，"
                     "会忍不住偷偷算日子")
    elif risk:
        parts.append("这两天正赶上危险期，一想起昨晚的事心里就有点打鼓")
    return ("；".join(parts) + "。") if parts else ""


# ══════════════════════════════════════════════════════════════════
# 一、时间漂移
# ══════════════════════════════════════════════════════════════════
def drift(s: dict, hours: float, now: float | None = None) -> dict:
    """按流逝时间推进：充盈 / 加成消退 / 快感与不应期衰减 / 夜尿。"""
    now = _num(now, time.time()) or time.time()
    hours = max(0.0, min(_max_hours(), _num(hours)))
    if hours <= 0:
        return s
    ensure(s)
    _resume_sleep(s, now)      # 起夜后到点自己回床（会改 asleep，所以放在取快照之前）
    asleep = bool(s.get("asleep"))

    # ── 0. 离线保护：关机一夜回来，不能让她"憋了 24 小时"─────────────
    #   口径跟 vitals 的 MAX_HOURS 一致：时间可以漂，事件不能补。
    if hours >= P["offline_gap_h"] and not asleep:
        s["_offline_at"] = now
        _morning_step(s, now)      # 七向：先用"昨晚的残留状态"结算晨起账（酸软/残留/危险期），再清场
        s["bladder"] = _clamp(P["b_rate"] * 3.5)          # 假定 3.5 小时前刚去过
        s["bowel"] = _clamp(0.18 + P["s_rate"] * 6.0)
        s["last_void"] = s["last_void"] or (now - 3.5 * 3600)
        s["last_stool"] = s["last_stool"] or (now - 14 * 3600)
        s["urine_boost"] = 0.0
        s["gut_boost"] = 0.0
        # 床事进程（2026-12-22）：关机一夜回来，不会还"在事中/还含着/他火候满着"
        s["_his"] = 0.0
        s["_lube"] = P["lube_base"]
        s["_fric"] = 0.0
        s["_pen_at"] = 0.0
        s["_act_at"] = 0.0
        s["_his_done_at"] = 0.0
        s["_unfinished_at"] = 0.0
        s["cum_inside"] = False
        # 七向扩展（2026-12-26）离线一夜同样全清（晨起酸软另外由 _morning_step 记）
        s["_pos"] = ""
        s["_serve"] = ""
        s["_spot"] = ""
        s["_spot_n"] = 0.0
        s["_spot_h"] = {}
        s["_toy"] = ""
        s["_toy_level"] = 0.0
        s["_condom"] = False
        s["_place"] = ""
        s["_pain_kind"] = ""
        s["_hold"] = False
        s["_her_act"] = 0.0
        s["_her_do"] = ""
        # ⛔ 这里**不再**补漂移：上面那个值已经把"这段时间"折算完了，
        #   再叠加 4 小时就成了双记（实测会顶到 0.71）。
        derive(s, now)
        return s

    # ── 1. 膀胱充盈 ────────────────────────────────────────────────
    rate = P["b_rate"]
    if asleep:
        rate *= P["b_night"]
    # 抗利尿：越渴、渗透压越高 ⇒ 尿越浓、量越少
    adh = _clamp((_num(s.get("vasopressin"), 0.30) - 0.30) / 0.70)
    rate *= (1.0 - P["b_adh"] * adh)
    if _num(s.get("cytokines")) >= P["s_sick"]:
        rate *= (1.0 + P["b_sick"])
    # 喝水之后那一阵（会自己退）
    rate += P["b_boost_rate"] * _clamp(s.get("urine_boost"))
    s["urine_boost"] = _decay(s.get("urine_boost"), hours, P["b_boost_tau"])
    s["bladder"] = _clamp(_num(s.get("bladder"), P["b_init"]) + rate * hours)

    # ── 2. 肠道充盈（餐后胃结肠反射）────────────────────────────────
    srate = P["s_rate"]
    gap = _since(now, s.get("last_stool")) if _num(s.get("last_stool")) > 0 else 0.0
    hard = _clamp((gap - P["s_hard_after"]) / 24.0)
    srate *= (1.0 - P["s_hard_rate"] * hard)
    if _num(s.get("cytokines")) >= P["s_sick"]:
        srate *= P["s_diarrhea"]
    srate += P["s_boost_rate"] * _clamp(s.get("gut_boost"))
    s["gut_boost"] = _decay(s.get("gut_boost"), hours, P["s_boost_tau"])
    s["bowel"] = _clamp(_num(s.get("bowel"), P["s_init"]) + srate * hours)

    # 便秘硬化度：跟着"多久没排"走，排完归零
    s["stool_gap_h"] = round(gap, 2) if gap else 0.0
    s["stool_hard"] = hard

    # ── 3. 快感 / 不应期 / 余韵 ────────────────────────────────────
    p = _clamp(s.get("pleasure"))
    _p_before_decay = p
    if p > 0:
        tau = P["p_tau_asleep"] if asleep else P["p_tau"]
        s["pleasure"] = _decay(p, hours, tau)
    # 平台期计时：掉下 plateau_lo 就作废（断一下得重新爬）
    if _clamp(s.get("pleasure")) < P["p_plateau_lo"]:
        if asleep:
            # 睡着时凉下去不算"落空"：那不是被晾回去，是没意识了 —— 余势也一起清掉
            s["_edge_at"] = 0.0
            s["_plateau_credit"] = 0.0
        else:
            # 悬顶被晾回去 / 被推开 ⇒ 落空 + 余势留底（见 P 表）。
            # ⚠️ tick 间隔可能很长（离线/大跳）：按半衰期反推"真正掉下平台线的那一刻"，
            #    不然 12 分钟一跳会被当成 12 分钟前才掉下去 —— 余势白丢、落空也错过窗口。
            _t_fall = now
            if _p_before_decay >= P["p_plateau_lo"] and hours > 0 and not s.get("asleep"):
                _hold_h = float(P["p_tau"]) * math.log(
                    max(1e-9, _p_before_decay) / P["p_plateau_lo"], 2)
                _t_fall = now - max(0.0, hours - _hold_h) * 3600.0
                _t_fall = max(now - hours * 3600.0, min(now, _t_fall))
            _edge_drop(s, _t_fall)
        s["pleasure_hi_since"] = 0.0
        _ef = _num(s.get("_edge_fail_at"))
        if _num(s.get("_plateau_credit")) > 0 and _ef and (now - _ef) > P["edge_memory_s"]:
            s["_plateau_credit"] = 0.0
    s["refractory"] = _decay(s.get("refractory"), hours, P["ref_tau"])
    # 余韵半衰期：烈潮拖得久一点（`_after_tau_mul` 只在 `_orgasm` 写，1.0~1.5）
    _amul = _clamp(_num(s.get("_after_tau_mul"), 1.0), 1.0, 2.0)
    s["afterglow"] = _decay(s.get("afterglow"), hours, P["after_tau"] * _amul)

    # ── 自己解决（2026-11-30）──────────────────────────────────────
    #   条件：醒着、真的想要（libido ≥0.66）、还没攒着、距离上次 ≥4 小时、
    #        而且**这会儿没人说话**（安静 20 分钟）—— 正聊着天不会突然"自己来一场"。
    #   几率随 libido 走：0.10~0.65 每小时，按 hours 换算成"这段时间内发生的概率"。
    # ── 到点（2026-12-01）──────────────────────────────────────────
    #   ⛔ 原来 `try_orgasm()` **只在 `stimulate()` 里调** —— 也就是"每来一下刺激"才判一次。
    #      于是：最后那一下正好把她推过 0.62 时，平台计时才刚开始（0 秒）⇒ 判不过；
    #      之后再没人"刺激"，就再也不会判 —— 她会卡在 0.78 慢慢退下去，而不是到。
    #      实测：今天 12:51 与 18:01 两次过线，都没结算。
    #   现在每跳都判：平台够 30 秒就该到，不依赖"下一句话"。
    if float(s.get("pleasure") or 0.0) >= P["p_plateau_lo"]:
        try_orgasm(s, now, "peak")

    # ── 主动找他（2026-11-30）──────────────────────────────────────
    #   条件：醒着、想要（libido ≥0.72）、还没攒着、**他刚在说话**（安静 ≤15 分钟）、
    #        距上次 ≥3 小时。几率 0.45/h 起，性欲越高越往上抬。
    _lib0 = float(s.get("libido") or 0.0)
    _sat_seek = float(s.get("satiation") or 0.0)
    _talk_s = float(s.get("_talk_at") or 0.0)
    _quiet_s = ((now - _talk_s) / 60.0) if _talk_s else 1e9
    _seek_gap = now - float(s.get("_seek_at") or 0.0)
    # 门槛 0.72→0.66（2026-11-30），再 0.60→0.50（2026-12-12，见 P 表上面的注释）：
    #   0.66 只有排卵期够得着 ⇒ 平时永远不会主动找他；0.50 覆盖了平时的 0.45~0.55。
    if (not s.get("asleep")) and _lib0 >= 0.50 and _sat_seek < 0.30 \
            and _seek_gap > P["seek_cd"] and _quiet_s <= 15.0 and hours > 0:
        # 概率按"超出门槛多少"线性抬：刚够 0.50 → seek_p；顶到 1.0 → seek_p+0.5
        # ⛔ 2026-12-16 修（线上冻结 01:53–02:07）：seek_p=0.65，性欲 ≥0.85 时 `_ps` 会到
        #   1.00~1.15 ⇒ `1.0 - _ps` 变负，再取 0~3 的分数次幂得**复数**
        #   ⇒ `random.random() < complex` 抛 TypeError ⇒ 整轮 tick 炸掉、vitals 不落盘
        #   （而且 prompt.py 把异常吞了，日志里一个字都没有）。每小时概率 >1 本来就没意义：
        #   夹到 0.95 封顶。
        _ps = min(0.95, P["seek_p"] + 0.5 * (min(1.0, _lib0) - 0.50) / 0.50)
        if random.random() < 1.0 - (1.0 - _ps) ** min(3.0, hours):
            seek_sex(s, now, "auto")

    _lib = float(s.get("libido") or 0.0)
    _sat0 = float(s.get("satiation") or 0.0)
    _self_gap = now - float(s.get("_self_at") or 0.0)
    _talk0 = float(s.get("_talk_at") or 0.0)
    _quiet0 = ((now - _talk0) / 60.0) if _talk0 else 1e9
    if (not s.get("asleep")) and _lib >= 0.56 and _sat0 < 0.25 \
            and _self_gap > P["self_cd"] and _quiet0 >= 20.0 and hours > 0:
        _p = min(0.95, 0.10 + 0.55 * (min(1.0, _lib) - 0.56) / 0.44)
        if random.random() < 1.0 - (1.0 - _p) ** min(3.0, hours):
            self_relief(s, now, "auto")
    # 计数本身按 6h 半衰期"忘掉"，但上限是 3（不是 _decay 的 0~1）
    s["orgasm_count"] = min(3.0, _num(s.get("orgasm_count")) *
                            (0.5 ** (hours / P["count_tau"])))
    s["bladder_relief"] = _decay(s.get("bladder_relief"), hours, P["relief_tau"])
    s["gut_relief"] = _decay(s.get("gut_relief"), hours, P["relief_tau"])
    # 排尿余波 / 括约肌余酸（2026-12-20）：排完那一阵松快，和憋狠了留下的酸软，各自退
    s["void_relief"] = _decay(s.get("void_relief"), hours, P["void_relief_tau"])
    s["bladder_tired"] = _decay(s.get("bladder_tired"), hours, P["tired_tau"])

    # 事后→第二天（七向）：昨晚真做过 ⇒ 今早记一笔酸软 / 残留 / 危险期担心（一天一次）
    #   ⛔ 要赶在下面"床事进程 decay"之前算（不然 _fric/_lube 已被退掉，判断走样）
    try:
        _morning_step(s, now)
    except Exception:                       # noqa: BLE001 — 隔夜账坏了不能连累漂移
        pass

    # 床事进程（2026-12-22）：湿润往基础回、他的火候退、摩擦发涩慢慢消
    _lb = P["lube_base"]
    s["_lube"] = _clamp(_lb + (_num(s.get("_lube"), _lb) - _lb) * (0.5 ** (hours / P["lube_tau_h"])))
    s["_his"] = _decay(s.get("_his"), hours, P["his_tau_h"])
    s["_fric"] = _decay(s.get("_fric"), hours, P["fric_tau_h"])

    # 床事七向扩展（2026-12-26）：各自慢慢退
    _sh = 0.5 ** (hours / max(1e-6, P["spot_tau_h"]))
    if isinstance(s.get("_spot_h"), dict):
        for _k in list(s["_spot_h"].keys()):
            s["_spot_h"][_k] = _clamp(_num(s["_spot_h"].get(_k)) * _sh)
    s["_toy_level"] = _decay(s.get("_toy_level"), hours, P["toy_tau_h"])
    if _clamp(s.get("_toy_level")) < 0.05:
        s["_toy"] = ""
    s["_her_act"] = _decay(s.get("_her_act"), hours, P["her_act_tau_h"])
    s["_morning_sore"] = _decay(s.get("_morning_sore"), hours, P["morning_sore_tau_h"])

    # ── 4. 憋太久：张力（不是"疼"，是"绷着"）──────────────────────
    #   只统计**醒着**的憋：睡着时没这么"有意识"，别把夜里算成煎熬。
    b_need = _need(s["bladder"], P["b_lo"], P["b_hi"], P["b_gamma"])
    if not asleep and b_need >= 0.70:
        s["hold_strain"] = _clamp(_num(s.get("hold_strain")) + 0.35 * hours * (b_need - 0.60))
    else:
        s["hold_strain"] = _decay(s.get("hold_strain"), hours, 1.2)

    # ── 4.9 睡前那一趟（2026-11-22）──────────────────────────────────
    #   刚睡着那一刻：膀胱/肠道要是已经"有点想去"（≥0.55），就去一趟再睡。
    #   ⛔ 必须挂在"入睡"这个事件上：自主排泄只在醒着时执行（睡着不该往厕所跑），
    #      睡前不去，她就带着 0.9 的便意睡一整夜、一路涨到 1.00 停着
    #      （实测 11-21 20:27 入睡，便意 1.00 挂了三小时）。
    #   ⚠️ 只认"刚睡着的那一小时"，免得半夜重启被当成"刚躺下"误清一次。
    _prev_asleep = bool(s.get("_was_asleep"))
    s["_was_asleep"] = bool(asleep)
    if asleep and not _prev_asleep:
        _day = time.localtime(now).tm_mday
        _started = _num(s.get("sleep_started"))
        # 没有 sleep_started 就判断不了"刚躺下"，宁可不做（老存档/测试里常见）
        _fresh_bed = bool(_started) and (now - _started) <= 3600
        _bn = _clamp(_need(s["bladder"], P["b_lo"], P["b_hi"], P["b_gamma"]))
        _sn = _clamp(_need(s["bowel"], P["s_lo"], P["s_hi"], P["s_gamma"]))
        if (_fresh_bed and int(_num(s.get("_bed_flush_day"), -1)) != _day
                and max(_bn, _sn) >= P["bed_flush_need"]):
            s["_bed_flush_day"] = _day
            _resolve_go(s, now, "auto")      # 更急的先去；另一个够急就一起

    # ── 5. 夜尿 / 起夜 / 意外（2026-11-19 改成"真的起来一趟"）──────────
    #   三种结局，一个夜晚最多一种：
    #     ① 叫得醒（sleepiness < nocturia_deep）⇒ 醒 → 去 → 五分钟回床；
    #        但如果**醒的时候膀胱已经 ≥ accident_full**，有一小段概率"没赶上"（意外）。
    #     ② 睡太沉（≥ nocturia_deep）⇒ 这一夜叫不醒，膀胱继续涨；
    #        涨到 1.0 且持续 b_full_h ⇒ 一定出事（睡沉 + 满 + 没醒，这是尿床的真实机制）。
    #     ③ 没到阈值 ⇒ 什么都不发生。
    if asleep and s["bladder"] >= P["b_nocturia"]:
        day = time.localtime(now).tm_mday
        if int(_num(s.get("_nocturia_day"), -1)) != day:
            s["_nocturia_day"] = day
            s["_nocturia_at"] = now
            if "adenosine" in s:                     # 睡眠被打断的代价：清得慢一点
                s["adenosine"] = _clamp(_num(s.get("adenosine")) + 0.05)
            _deep = _clamp(_num(s.get("sleepiness"))) >= P["nocturia_deep"]
            if _deep:
                # 睡得沉：这一夜叫不醒（少见，通常是刚睡着那阵/太累）
                s["_nocturia_deep_day"] = day
            elif P["nocturia_wake"]:
                _full = _clamp(s["bladder"]) >= P["accident_full"]
                if (_full and P["allow_accident"]
                        and int(_num(s.get("_accident_day"), -1)) != day
                        and random.random() < P["p_accident"]):
                    _accident(s, now, "missed")      # 憋太满，没赶上
                else:
                    _wake_for_pee(s, now)

    # 睡沉那条路的兜底：满到顶 + 撑过 b_full_h ⇒ 出事（清醒状态下不会走到这里）
    if asleep and P["allow_accident"] and s["bladder"] >= 0.995:
        if not _num(s.get("_night_full_since")):
            s["_night_full_since"] = now
        elif (now - _num(s.get("_night_full_since"))) / 3600.0 >= P["b_full_h"]:
            day = time.localtime(now).tm_mday
            if int(_num(s.get("_accident_day"), -1)) != day:
                _accident(s, now, "deep")
    elif not asleep:
        s["_night_full_since"] = 0.0

    # ── 6. 自发触发（2026-11-18 扩充）：一天一次，日界标记 ──────────────
    #   ⛔ 为什么**不做成漂移**：pleasure 的 τ 只有 7 分钟，任何"每小时零点几"的持续输入
    #      都会被半衰期立刻吃掉（算下来平衡点 ≈0.005，等于没有）。所以照原机制的
    #      "日界标记"范式做成**事件**：一天最多一次，幅度也压在平台线（0.62）以下。
    if not asleep:
        _lt = time.localtime(now)
        _hh = _lt.tm_hour + _lt.tm_min / 60.0
        _day = _lt.tm_mday
        _lib = _clamp(_num(s.get("libido"), 0.30))
        if 7.0 <= _hh <= 9.0 and _lib >= 0.55:
            # ① 晨起：身上本来就有点火候，早上那阵最容易自己起来
            if int(_num(s.get("_morning_day"), -1)) != _day:
                s["_morning_day"] = _day
                stimulate(s, P["p_morning"], now, "morning")
        elif _hh >= 21.0 and _lib >= 0.60:
            _talk = _num(s.get("_talk_at"))
            _gap = ((now - _talk) / 3600.0) if _talk else 99.0
            # ② 夜里一个人待久了 + 正好是排卵/卵泡期 ⇒ 自己想起来（不是被撩的）
            if (_gap >= P["p_solo_gap_h"]
                    and str(s.get("cycle_phase") or "") in ("ovulation", "follicular")
                    and int(_num(s.get("_night_solo_day"), -1)) != _day):
                s["_night_solo_day"] = _day
                stimulate(s, P["p_night_solo"], now, "solo")

    derive(s, now)

    # ── 6.5 计划过期（2026-12-14）───────────────────────────────────
    #   ⛔ 她"说了要去"之后往往不再提（真人起身就走，不必回来报备），而 `_go` 只在
    #      "第二遍带目的词"或"去了/去完了"时才结算 ⇒ 那条计划就悬着，膀胱白憋一场。
    #      实据：12-12 08:06「等会儿 我先去趟洗手间」（膀胱 0.51、尿意 0.23），
    #      下一笔排尿是 16:01 —— 8 小时间隔，还是 `auto_void_need` 兜的底。
    #   口径：超过 `plan_go_ttl_s` 视为去了那一趟（`0` 关掉）。睡着时不算，别在梦里"去"。
    if not asleep:
        _pe = _num(s.get("_plan_go_at"))
        _ttl = _num(P.get("plan_go_ttl_s"), 900.0)
        if _pe and _ttl > 0 and (now - _pe) >= _ttl:
            _resolve_go(s, now, str(s.get("_plan_go_kind") or "auto"))
            s["_plan_go_at"] = 0.0
            s["_plan_go_kind"] = ""
            derive(s, now)

    # ── 7. 自主排泄（2026-11-18 补）────────────────────────────────
    #   ⛔ 为什么必须有：原来只有"聊天里说了才排"这一条路。没人提，她就会一直涨到 1.0
    #      停在那儿 —— 面板上一条死线，提示词还会永远挂着"憋得快炸了"。真人不会等谁批准。
    #   阈值压在**表达线之上**（0.95 / 0.90）：先把"憋"说出口，实在没人接才自己去，
    #   所以"憋着"这个状态依然看得见，只是不会无限持续。
    if not asleep:
        if _clamp(s.get("bladder_need")) >= P["auto_void_need"]:
            try_void(s, now, True)
        elif _clamp(s.get("bowel_need")) >= P["auto_stool_need"]:
            try_stool(s, now, True)

    return s


# ══════════════════════════════════════════════════════════════════
# 二、派生量（每轮现算，不存"决策"）
# ══════════════════════════════════════════════════════════════════
def derive(s: dict, now: float | None = None) -> dict:
    now = _num(now, time.time()) or time.time()
    ensure(s)

    # 排尿余酸（2026-12-20）：刚憋狠了排完那阵，膀胱更敏感 ⇒ 尿意略提前一点
    s["bladder_need"] = _clamp(
        _need(s["bladder"], P["b_lo"], P["b_hi"], P["b_gamma"])
        + P["tired_need_add"] * _clamp(s.get("bladder_tired")))
    # 便秘：胀感加成（不是"急"，是"堵着"）⇒ 只加到软性偏移上
    s["bowel_need"] = _clamp(
        _need(s["bowel"], P["s_lo"], P["s_hi"], P["s_gamma"])
        + 0.12 * _clamp(s.get("stool_hard")))
    # 大便性状（2026-12-20）：干硬 ↔ 正常 ↔ 偏软 / 稀溏 / 水样（按硬化、充盈、病中现算）
    _hard = _clamp(s.get("stool_hard"))
    _ck = _num(s.get("cytokines"))
    _bw = _num(s.get("bowel"))
    if _hard >= 0.55:
        _form = "干硬"
    elif _hard >= 0.25:
        _form = "偏干"
    elif _ck >= P["s_water_ck"] and _bw >= 0.35:
        _form = "水样" if _bw >= 0.70 else "稀溏"
    elif _bw >= P["s_soft_fill"] or _ck >= P["s_water_ck"]:
        _form = "偏软"
    else:
        _form = "正常"
    s["stool_form"] = _form
    # 合并紧迫度：肠道权重更高（同样程度，憋便比憋尿更坐不住）
    s["void_need"] = _clamp(max(s["bladder_need"], 1.15 * s["bowel_need"]))

    # 绷着的那股劲：给情绪层/表达层用（不单独成"疼"，避免跟 PAIN_PARTS 打架）
    s["hold_strain"] = _clamp(max(_num(s.get("hold_strain")),
                                  0.90 * max(0.0, s["bladder_need"] - 0.62)))

    # 到极限：顶格 + 已持续太久 —— **只算醒着的那段**
    #   ⛔ 睡着时不累计、还要清掉：夜里涨到 1.0 是"满"，不是"憋到极限"。真人睡着时没这层
    #      意识；而且一旦在这里累计，醒来那一瞬间 `_overfull` 就已经是 True，
    #      开了 `allow_accident` 就会**每天早上都判一次"意外"**（2026-11-19 实测过）。
    if s.get("asleep"):
        s["_full_since"] = 0.0
        s["_overfull"] = False
    elif s["bladder"] >= 0.995:
        if not _num(s.get("_full_since")):
            s["_full_since"] = now
        elif (now - _num(s.get("_full_since"))) / 3600.0 >= P["b_full_h"]:
            s["_overfull"] = True
    else:
        s["_full_since"] = 0.0
        s["_overfull"] = False

    # 意外分支（默认关）：真憋到顶格太久、而且**人醒着**，才会发生；一次一天
    if P["allow_accident"] and s.get("_overfull") and not s.get("asleep"):
        day = time.localtime(now).tm_mday
        if int(_num(s.get("_accident_day"), -1)) != day:
            s["_accident_day"] = day
            s["bladder"] = _clamp(s["bladder"] * 0.25)
            s["_accident_at"] = now
            s["hold_strain"] = 0.0
            if "cortisol" in s:
                s["cortisol"] = _clamp(_num(s.get("cortisol")) + 0.18)
            if "negative_heat" in s:
                s["negative_heat"] = _clamp(_num(s.get("negative_heat")) + 0.45)

    # 高潮阶段机（2026-12-20）：派生量每轮现算 —— 面板/提示词只读，不各自再推一遍
    s["orgasm_charge"] = round(_charge(s, now), 4)
    s["orgasm_stage"] = stage(s, now)
    # 床事进程（2026-12-22）：派生量每轮现算 —— 面板/提示词只读这一份，不各自再推
    s["sex_lube"] = round(_clamp(s.get("_lube")), 4)
    s["sex_pace"] = round(_clamp(s.get("_pace")), 4)
    s["sex_force"] = round(_clamp(s.get("_force")), 4)
    s["sex_fric"] = round(_clamp(s.get("_fric")), 4)
    s["sex_his"] = round(_clamp(s.get("_his")), 4)
    s["sex_round"] = int(_num(s.get("_round")))
    s["sex_phase"] = sex_phase(s, now)
    # 床事七向扩展（2026-12-26）：派生只读这一份（过期自动当空/关）
    _p = str(s.get("_pos") or "")
    s["sex_pos"] = _p if (_p and 0 <= now - _num(s.get("_pos_at")) <= P["act_win_s"]) else ""
    _sv = str(s.get("_serve") or "")
    s["sex_serve"] = (_sv if (_sv and _num(s.get("_serve_at"))
                             and 0 <= now - _num(s.get("_serve_at")) <= P["act_win_s"]) else "")
    _sp = str(s.get("_spot") or "")
    s["sex_spot"] = (_sp if (_sp and _num(s.get("_spot_at"))
                             and 0 <= now - _num(s.get("_spot_at")) <= P["spot_show_s"]) else "")
    _ty = str(s.get("_toy") or "")
    _ty_on = bool(_ty and _num(s.get("_toy_at"))
                  and 0 <= now - _num(s.get("_toy_at")) <= P["toy_win_s"])
    s["sex_toy"] = _ty if _ty_on else ""
    s["sex_condom"] = bool(s.get("_condom"))
    _pl = str(s.get("_place") or "")
    s["sex_place"] = (_pl if (_pl and _num(s.get("_place_at"))
                              and 0 <= now - _num(s.get("_place_at")) <= P["place_win_s"]) else "")
    s["sex_her_act"] = round(_clamp(s.get("_her_act")), 4)
    _hd = str(s.get("_her_do") or "")
    s["sex_her_do"] = (_hd if (_hd and _num(s.get("_her_do_at"))
                               and 0 <= now - _num(s.get("_her_do_at")) <= P["her_do_show_s"]) else "")
    _pk = str(s.get("_pain_kind") or "")
    s["sex_pain"] = (_pk if (_pk and _num(s.get("_pain_at"))
                             and 0 <= now - _num(s.get("_pain_at")) <= P["pain_show_s"]) else "")
    s["sex_hold"] = bool(s.get("_hold"))
    return s


# ══════════════════════════════════════════════════════════════════
# 三、事件入口（全部幂等）
# ══════════════════════════════════════════════════════════════════
def on_drink(s: dict, now: float | None = None, amount: float = 1.0) -> None:
    """喝水：立刻进一点膀胱 + 一段短时产尿加成。由 vitals.react 的喝水分支调。"""
    now = _num(now, time.time()) or time.time()
    ensure(s)
    s["bladder"] = _clamp(_num(s.get("bladder")) + P["b_drink"] * _clamp(amount))
    s["urine_boost"] = _clamp(_num(s.get("urine_boost")) + P["b_boost_gain"] * _clamp(amount))
    derive(s, now)


def on_meal(s: dict, now: float | None = None, amount: float = 1.0) -> None:
    """吃饭：胃结肠反射 ⇒ 肠道推进。由 vitals.react 的吃饭分支调。"""
    now = _num(now, time.time()) or time.time()
    ensure(s)
    s["bowel"] = _clamp(_num(s.get("bowel")) + P["s_meal"] * _clamp(amount))
    s["gut_boost"] = _clamp(_num(s.get("gut_boost")) + P["s_boost_gain"] * _clamp(amount))
    derive(s, now)


def try_void(s: dict, now: float | None = None, who_is_her: bool = True) -> bool:
    """她去排尿。⚠️ 只认**她自己**说的；冷却内/量不足不认（幂等）。"""
    now = _num(now, time.time()) or time.time()
    ensure(s)
    if not who_is_her:
        return False
    if _num(s.get("bladder")) < P["b_min_void"]:
        return False
    if now - _num(s.get("_void_at")) < P["b_cd_s"]:
        return False
    # 余波（2026-12-20）：排前有多满、绷得多紧 ⇒ 排完会不会留余酸
    _fill0 = _clamp(s.get("bladder"))
    _strain0 = _clamp(s.get("hold_strain"))
    _tired = (0.05
              + 0.55 * _clamp((_fill0 - P["tired_from_fill"]) / max(1e-6, 1.0 - P["tired_from_fill"]))
              + 0.30 * _strain0)
    s["bladder_tired"] = _clamp(max(_num(s.get("bladder_tired")) * 0.4, _tired))
    s["void_relief"] = 1.0
    s["bladder"] = _clamp(_num(s.get("bladder")) * (1.0 - P["b_clear"]) + P["b_left"])
    s["_void_at"] = s["last_void"] = now
    s["urine_boost"] = _clamp(_num(s.get("urine_boost")) * 0.5)
    s["hold_strain"] = 0.0
    s["bladder_relief"] = 1.0
    # 排空的生理回报：一点点多巴胺/内啡肽（真实存在，但很轻）
    if "dopamine" in s:
        s["dopamine"] = _clamp(_num(s.get("dopamine")) + 0.04)
    if "endorphin" in s:
        s["endorphin"] = _clamp(_num(s.get("endorphin")) + 0.03)
    derive(s, now)
    return True


def try_stool(s: dict, now: float | None = None, who_is_her: bool = True) -> bool:
    """她去排便。冷却 40 分钟；便秘时"排出来"回报更多，也可能带点酸。"""
    now = _num(now, time.time()) or time.time()
    ensure(s)
    if not who_is_her:
        return False
    if _num(s.get("bowel")) < P["s_min_void"]:
        return False
    if now - _num(s.get("_stool_at")) < P["s_cd_s"]:
        return False
    hard = _clamp(s.get("stool_hard"))
    s["bowel"] = _clamp(_num(s.get("bowel")) * (1.0 - P["s_clear"]) + P["s_left"])
    s["_stool_at"] = s["last_stool"] = now
    s["gut_boost"] = _clamp(_num(s.get("gut_boost")) * 0.5)
    s["gut_relief"] = 1.0
    s["stool_hard"] = 0.0
    s["stool_gap_h"] = 0.0
    if "dopamine" in s:
        s["dopamine"] = _clamp(_num(s.get("dopamine")) + 0.05 + 0.05 * hard)
    if "endorphin" in s:
        s["endorphin"] = _clamp(_num(s.get("endorphin")) + 0.05)
    if "serotonin" in s:
        s["serotonin"] = _clamp(_num(s.get("serotonin")) + 0.03)
    # 便秘排完：一点"撕扯"的酸（复用 vitals 的分类账，不新开疼痛源）
    if hard > 0.35:
        _add_pain(s, "sore", 0.10 + 0.12 * hard, now)
    derive(s, now)
    return True


def _add_pain(s: dict, kind: str, amount: float, now: float) -> None:
    """优先用 vitals.add_pain（分类账）；独立跑（自检）时退化成直接写 pain。"""
    try:
        from .vitals import add_pain as _ap
        _ap(s, kind, amount, now)
        return
    except Exception:
        pass
    if "pain_src" in s or "pain" in s:
        d = s.get("pain_src")
        if not isinstance(d, dict):
            d = {}
            s["pain_src"] = d
        cur = d.get(kind) if isinstance(d.get(kind), dict) else {}
        d[kind] = {"v": _clamp(_num(cur.get("v")) + amount), "at": now}


# ── 性快感 ────────────────────────────────────────────────────────
def gain_gate(s: dict, now: float | None = None) -> float:
    """这一下刺激能打进多少（0..1）。所有"身体不配合"的理由都在这一个函数里。

    `now`（2026-12-20）：用来判"冲顶后过敏感那几十秒"—— 不传就按当前时钟
    （老调用方/自检仍然只传 s，不受影响）。
    """
    if s.get("asleep"):
        return 0.0                                    # 睡着就是没这条线
    if now is None:
        now = time.time()
    lib = _clamp(_num(s.get("libido"), 0.30))
    ref = _clamp(s.get("refractory"))
    sat = _clamp(_num(s.get("satiation")))
    pain = max(_num(s.get("pain")), 0.6 * _num(s.get("cramps")))
    hurt = _clamp(_num(s.get("heartache")))
    dis = _clamp(_num(s.get("void_need")))

    # 火候两项：底子（libido，天/小时级）+ 当下被点着（arousal，42 分钟）。
    #   2026-11-19：arousal 原来只经 libido 的 0.40 系数间接起作用（用户："性欲和快感太重叠"），
    #   现在直接进闸门 —— libido 只管"今天身体怎么样"，"刚被撩到"记在 arousal 上。
    g = 0.30 + 0.70 * lib + 0.25 * _clamp(s.get("arousal"))
    # ⚠️ 2026-12-11：`0.55 → 0.35`。同一个"刚做完"在别处已经被算了两次
    #   （`try_orgasm` 的硬闸 `p_ref_block` + 面板把条子封在 0.35），这里再乘一道 0.55，
    #   等于一件事罚三遍 ⇒ 高潮后那阵子"怎么撩都不动"。留 0.35 只作轻微阻尼。
    g *= (1.0 - 0.35 * ref)                          # 不应期（轻微阻尼；硬闸在 try_orgasm）
    g *= (1.0 - 0.30 * sat)                          # 刚做完的"饱"
    g *= (1.0 - 0.85 * _clamp((pain - 0.30) / 0.70))          # 疼 ≥0.30 起扣：0.65→六折，0.90→三折
    g *= (1.0 - 0.85 * _clamp((hurt - 0.30) / 0.70))          # 心里疼：比身上疼更狠（0.75→四折）
    g *= (1.0 - 0.35 * _clamp((dis - 0.50) / 0.50))           # 憋着尿/便：分神
    # 冲顶后过敏感（2026-12-20）：那几十秒里再碰不是"加热"，是**受不住** ——
    #   剩一点点余波（oversens_gate=0.25），别直接 0（那样像"没这条线"）。
    if _num(s.get("_oversens_until")) > now:
        g *= P["oversens_gate"]
    # 发涩/磨疼（2026-12-22 床事进程）：干着磨得难受时，同样的撩拨打进快感要打折
    #   （摩擦只在事中/事后那阵非零，平时是 0，不影响原有节奏）
    g *= (1.0 - P["fric_dim"] * _clamp(s.get("_fric")))
    return _clamp(g)


# ── 高潮阶段机（2026-12-20）────────────────────────────────────────
def _thr(s: dict) -> float:
    """当前这一次的结算阈值（+ p_step×次数，次数按 3 封顶）。唯一一份。"""
    return P["p_orgasm"] + P["p_step"] * min(3.0, _num(s.get("orgasm_count")))


def _release_block(s: dict) -> str:
    """`try_orgasm` 里那几道"身体不配合"的硬闸（不含阈值 / 平台时长）。

    "" = 没挡；否则返回原因。抽出来是为了让 `stage()` / 悬顶记录跟结算**同一口径**：
    不应期里被撩到再高也只是"余韵/不应"，不算悬顶、不记落空。
    """
    if s.get("asleep"):
        return "asleep"
    if _clamp(s.get("refractory")) > P["p_ref_block"]:
        return "refractory"
    pain = max(_num(s.get("pain")), 0.6 * _num(s.get("cramps")))
    if pain >= P["p_pain_block"]:
        return "pain"
    if _clamp(_num(s.get("libido"), 0.30)) < P["p_libido_min"]:
        return "libido"
    return ""


def _charge(s: dict, now: float) -> float:
    """平台 / 悬顶期攒下的"势"（0..1）：撑得越久越足，按 charge_tau_s 指数逼近 1。

    只影响"这次来得烈不烈"（强度 / 巅峰时长 / 余韵），**不动结算阈值和时长** ——
    原来 30 秒平台那套节奏一点不改（自检钉着 10~25 分钟第一次、35 分钟第二次）。
    """
    if s.get("asleep") or _clamp(s.get("pleasure")) < P["p_plateau_lo"]:
        return 0.0
    hold = _plateau_s(s, now)
    if hold <= 0:
        return 0.0
    return _clamp(1.0 - 0.5 ** (hold / P["charge_tau_s"]))


def _peak_phase(s: dict, now: float) -> str:
    """高潮那一段里的三小段：冲顶（最敏感那一下）/ 回落 / 缓神。空串 = 不在高潮里。"""
    pu = _num(s.get("_peak_until"))
    if pu <= now:
        return ""
    oa = _num(s.get("_orgasm_at"))
    dur = (pu - oa) if (oa and pu > oa) else P["peak_s_base"]
    f = _clamp((now - oa) / dur) if dur > 0 else 1.0
    if f < P["peak_cut_1"]:
        return "冲顶"
    if f < P["peak_cut_2"]:
        return "回落"
    return "缓神"


def stage(s: dict, now: float | None = None) -> str:
    """当前处在这轮高潮周期的哪一段（**纯派生，不改状态**；一份口径给提示词/面板/自检）。

    顺序：冲顶/回落/缓神（到顶后按进度）> 悬顶/平台（正被推着且身体配合）> 起势
          > 落空（悬顶被晾回去那阵）> 余韵 > 不应/受阻 > 回温 > 平静。
    ⛔ 被硬闸挡着（不应期 / 疼 / 没火候）时哪怕快感数值还高，也只算余韵/不应/受阻 ——
       不能叫"悬顶"：那是在骗面板（她根本到不了，见 live2d_panel `_orgasm_need` 的封顶）。
    """
    now = _num(now, time.time()) or time.time()
    if s.get("asleep"):
        return "睡着"
    pp = _peak_phase(s, now)
    if pp:
        return pp
    p = _clamp(s.get("pleasure"))
    ag = _clamp(s.get("afterglow"))
    ref = _clamp(s.get("refractory"))
    blk = _release_block(s)
    if not blk and p >= P["p_plateau_lo"] and _num(s.get("pleasure_hi_since")) > 0:
        if p >= _thr(s):
            return "悬顶" if _plateau_s(s, now) < P["p_plateau_s"] else "临界"
        return "平台"
    # 落空（在起势之前判）：刚吊到边上又滑回去的那阵，快感还在 0.3~0.45 也照样是"落空"，
    #   不能因为还带点热气就报"起势"（那是另一段了）
    ef = _num(s.get("_edge_fail_at"))
    if p < P["p_plateau_lo"] and ef and 0 <= (now - ef) <= P["edge_sulk_s"]:
        return "落空"
    if not blk and p >= P["stage_rise"]:
        return "起势"
    if ag >= 0.45:
        return "余韵"
    if blk == "refractory" or ref > P["p_ref_block"]:
        return "不应"
    if blk and p >= P["stage_rise"]:
        return "受阻"
    if ag >= 0.08 or ref >= 0.08:
        return "回温"
    return "平静"


def _edge_drop(s: dict, now: float) -> bool:
    """悬顶时掉回平台线以下：记一次「落空」，并留下余势（下次重攀继承一段平台时长）。

    只认 `_edge_at` 在 `edge_memory_s` 以内 —— 太久前吊过的那次不算（早凉透了）。
    返回是否真的记了一笔。
    """
    ea = _num(s.get("_edge_at"))
    if not ea:
        return False
    s["_edge_at"] = 0.0
    if ea > now or (now - ea) > P["edge_memory_s"]:
        return False
    s["_edge_fail_at"] = now
    s["_edge_fail_n"] = min(99.0, _num(s.get("_edge_fail_n")) + 1.0)
    # 余势：下次一进入平台就抵掉这段时长（`stimulate()` 里消费；过期由 drift 清）
    s["_plateau_credit"] = _clamp(P["edge_carry"], 0.0, 1.0) * P["p_plateau_s"]
    if "negative_heat" in s:
        s["negative_heat"] = _clamp(_num(s.get("negative_heat")) + P["edge_fail_heat"])
    if "arousal" in s:
        # 吊着没落地：那阵热没散，反而更躁（不是"凉了"）
        s["arousal"] = _clamp(_num(s.get("arousal")) + P["edge_fail_arousal"])
    return True


def stimulate(s: dict, amount: float, now: float | None = None, kind: str = "") -> float:
    """打一下刺激。返回实际进账（调试用）。"""
    now = _num(now, time.time()) or time.time()
    ensure(s)
    g = gain_gate(s, now)
    if g <= 0 or amount <= 0:
        return 0.0
    before = _clamp(s.get("pleasure"))
    s["pleasure"] = _clamp(before + amount * g)
    if s["pleasure"] >= P["p_plateau_lo"] and not _num(s.get("pleasure_hi_since")):
        # 余势（2026-12-20）：上次悬顶落空后留的平台时长，这次一进来就继承一段
        _cr = _num(s.get("_plateau_credit"))
        _f = _num(s.get("_edge_fail_at"))
        if _cr > 0 and _f and 0 <= (now - _f) <= P["edge_memory_s"]:
            s["pleasure_hi_since"] = now - min(_cr, P["p_plateau_s"])
        else:
            s["pleasure_hi_since"] = now
        s["_plateau_credit"] = 0.0
    # 悬顶（2026-12-20）：已经过线、还差平台那口气（或身体这轮被挡着不算）⇒ 记一笔"吊在边上"。
    #   ⛔ 必须过 `_release_block`：不应期里被撩到超过阈值不是悬顶（见 `stage()` 注释）。
    if (not _release_block(s)) and _clamp(s.get("pleasure")) >= _thr(s) \
            and not _num(s.get("_edge_at")):
        s["_edge_at"] = now
    try_orgasm(s, now, kind)
    return s["pleasure"] - before


def _stim_repeat(s: dict, text: str, now: float) -> float:
    """同一句话在窗口内重复 ⇒ 收益递减（防刷）。

    ⚠️ 只惩罚**一字不差**的重复：真实的那种对话本来就是一句接一句，
       要是按"次数"衰减，认真聊的人反而被罚。刷同一句才该没收益。
    """
    key = "".join(ch for ch in str(text or "") if not ch.isspace())[:40]
    prev = str(s.get("_stim_txt") or "")
    n = int(_num(s.get("_stim_n")))
    if key and key == prev and (now - _num(s.get("_stim_at"))) < P["w_rep_window_s"]:
        n += 1
    else:
        n = 0
    s["_stim_txt"] = key
    s["_stim_n"] = n
    s["_stim_at"] = now
    return P["w_rep_dim"] ** min(4, n)


def _stim_mul(now: float) -> float:
    """时段乘子：晚上 21 点到凌晨 2 点，同样的撩拨更打人。"""
    h = time.localtime(now).tm_hour + time.localtime(now).tm_min / 60.0
    return P["w_night_mul"] if (h >= 21.0 or h < 2.0) else 1.0


def _stimulate_word(s: dict, text: str, now: float, mul: float = 1.0,
                    her: bool = False) -> float:
    """按词表打一下。返回实际进账。

    一句只记**一档**（先匹配最强的那档）；命中降温词才算降温。
    ⛔ 所以 `STIM_RULES` 的**顺序就是优先级**（2026-12-14 加档位时确认过这点）：
       新档位必须按强度插进阶梯里，随手 append 到末尾 = 它永远被前面所有档位吃掉。
    ⭐ 2026-12-22：命中后顺手记一笔床事进程（`_scene_on_stim`：进入/湿润/摩擦/他的火候）。
    """
    t = str(text or "")
    if mul <= 0:
        return 0.0                        # 她自己说的话不加热（见 w_self_mul）
    hit_key, hit_words = "", ()
    for key, words in stim_rules():
        if any(w in t for w in words):
            hit_key, hit_words = key, words
            break
    if hit_key:
        amt = (_num(P.get(hit_key)) * _num(P.get("w_gain_mul"), 1.0)   # 2026-12-21：每次命中砍半
               * _stim_mul(now) * _stim_repeat(s, t, now) * _clamp(mul, 0.0, 1.0))
        try:
            _scene_on_stim(s, hit_key, t, now, her)      # 床事进程（不改刺激量，只记过程量）
        except Exception:                                # noqa: BLE001 — 进程坏了不能连累快感
            pass
        return stimulate(s, amt, now, "word:" + hit_key)
    # 没命中刺激词，才看是不是"被推开"
    if any(w in t for w in STIM_COOL) and not any(w in t for w in STIM_SAFE):
        before = _clamp(s.get("pleasure"))
        s["pleasure"] = before * P["w_cool"]
        s["_stim_n"] = 0                     # 凉下来就不再累计"同一句"的罚
        s["_stim_txt"] = ""
        if _clamp(s.get("pleasure")) < P["p_plateau_lo"]:
            _edge_drop(s, now)               # 正吊在边上被推凉了 ⇒ 也算落空（余势留着）
            s["pleasure_hi_since"] = 0.0
        _scene_cool(s, now)                  # 推开/喊停 ⇒ 退出事中（2026-12-22）
        return s["pleasure"] - before
    return 0.0


def _plateau_s(s: dict, now: float) -> float:
    """平台期已经攒了多久（秒）。掉下 `p_plateau_lo` 会被 drift 清零。

    2026-12-20：`pleasure_hi_since` 除了"刚过平台线"那一刻，还会在悬顶落空后
    用余势回拨（见 `stimulate` / `_edge_drop`），所以这里可能一上来就有十几秒。
    """
    t = _num(s.get("pleasure_hi_since"))
    if not t or t > now:
        return 0.0
    return now - t


def try_orgasm(s: dict, now: float | None = None, kind: str = "") -> bool:
    """判定并结算。四道闸全过才算：阈值 / 平台时长 / 不应期 / 身体配合度。"""
    now = _num(now, time.time()) or time.time()
    ensure(s)
    if _release_block(s):                 # 睡着 / 不应期 / 疼 / 没火候（同一份硬闸）
        return False
    if _clamp(s.get("pleasure")) < _thr(s):
        return False
    if _plateau_s(s, now) < P["p_plateau_s"]:
        return False
    _orgasm(s, now, kind)
    return True


def self_relief(s: dict, now: float | None = None, how: str = "auto") -> bool:
    """自己解决（2026-11-30 用户："加入性欲自我解决机制"）。

    ⛔ 为什么要有：`libido` 只有"做一场"才降得下来。没人碰她的时候，它就一直挂在高位，
       面板上那条线从早到晚不动 —— 现实里不会这样。
    ⚠️ 比真做**轻**：satiation 0.65→0.45、不应期 0.55→0.28、余韵只到"轻"那档；
       催产素只给一点点（自己给不了"被抱着"的那种）。
    """
    now = _num(now, time.time()) or time.time()
    ensure(s)
    s["arousal"] = min(float(s.get("arousal") or 0.0), 0.10)
    s["satiation"] = max(float(s.get("satiation") or 0.0), P["self_sat"])
    s["_sat_at"] = now
    s["refractory"] = _clamp(float(s.get("refractory") or 0.0) + P["self_ref"])
    s["afterglow"] = max(float(s.get("afterglow") or 0.0), P["after_soft"])
    s["_after_at"] = now
    s["_after_kind"] = "self"
    s["_self_at"] = now
    s["self_count"] = float(s.get("self_count") or 0.0) + 1.0
    s["endorphin"] = _clamp(float(s.get("endorphin") or 0.0) + 0.10)
    s["dopamine"] = _clamp(float(s.get("dopamine") or 0.0) + 0.04)
    s["oxytocin"] = _clamp(float(s.get("oxytocin") or 0.0) + 0.02)
    # ④ 自己玩分支（2026-12-26 七向扩展）：用玩具自己解决 —— 比用手"满"一点、余韵拖一点
    #   ⛔ 不动上面 satiation/refractory/afterglow 的结算口径（self_selftest 钉着）；
    #      只额外记一笔 `_self_toy_at` 并把多巴胺/内啡肽各添一点。
    if str(how) in ("玩具", "toy"):
        s["_self_toy_at"] = now
        s["endorphin"] = _clamp(_num(s.get("endorphin")) + 0.02)
        s["dopamine"] = _clamp(_num(s.get("dopamine")) + 0.02)
        s["_lube"] = _clamp(max(_num(s.get("_lube"), P["lube_base"]),
                                P["lube_base"] + 0.12))
        s["_relief_how"] = "玩具"
    else:
        s["_relief_how"] = str(how)[:8]
    derive(s, now)
    return True


def seek_sex(s: dict, now: float | None = None, how: str = "auto") -> bool:
    """主动求欢（2026-11-30 用户："再加一个主动寻求性事件"）。

    ⛔ 跟"自己解决"是**相反的两件事**：
       · 自己解决 = 没人、安静、收下来；
       · 找他     = 他刚在说话、她想要他，**攒不下**（不给 satiation），一晚上越撩越热。
    所以这里只抬唤醒和热度，不结账 —— 真做了由 SEX_DONE 那条路收尾。
    """
    now = _num(now, time.time()) or time.time()
    ensure(s)
    s["arousal"] = _clamp(float(s.get("arousal") or 0.0) + 0.28)
    s["positive_heat"] = _clamp(float(s.get("positive_heat") or 0.0) + 0.15)
    s["oxytocin"] = _clamp(float(s.get("oxytocin") or 0.0) + 0.03)
    s["_seek_at"] = now
    s["seek_count"] = float(s.get("seek_count") or 0.0) + 1.0
    s["_seek_how"] = str(how)[:8]
    derive(s, now)
    return True


def after_event(s: dict, now: float | None = None, kind: str = "after") -> None:
    """"做完了"但没到巅峰 ⇒ 给一份**轻**的余韵 + 不应期。

    ⛔ 为什么必须有：这两个变量原来只由高潮写。于是她说"完事了"，`satiation` 抬起来了，
       `refractory` / `afterglow` 还是 **0** —— 面板上两条一直平着，读起来像坏了
       （2026-11-19 用户："不应期和余韵没有变过"）。
    ⛔ 为什么是"轻"的：没到就是没到。余韵 0.55（高潮是 1.0）、不应期 0.25（高潮是 0.55），
       所以她还"到得了"，只是这会儿有点懒、有点钝 —— 这是两种不同的收尾。
    ⚠️ 一律取 `max`：如果刚刚真的到过，绝不能把 1.0 压回 0.55。
    """
    now = _num(now, time.time()) or time.time()
    ensure(s)
    s["afterglow"] = max(_clamp(s.get("afterglow")), P["after_soft"])
    s["refractory"] = max(_clamp(s.get("refractory")), P["ref_soft"])
    s["pleasure"] = max(_clamp(s.get("pleasure")), 0.20)
    # 账本（2026-12-09 跟 `_orgasm` 一起补）：结账就得记 `_sex_at`，否则 libido 的积欲项
    #   一直按"从来没释放过"取满额。⚠️ 只在**本来就热着**的时候记（撩动 ≥0.30）：
    #   "电影结束了"这种也会走到这里，不能让它白清一次账。satiation 给一份"轻"的 0.35
    #   （没到就是没到，但"不想再来了"是真的），一律取 max，不会压掉 vitals 那条的 0.65。
    if float(s.get("arousal") or 0.0) >= 0.30 and "_sex_at" in s:
        s["_sex_at"] = now
        s["satiation"] = max(_clamp(s.get("satiation")), 0.35)
        # ⛔ 2026-12-16 复查：抬了 satiation 必须同时记起点，否则 `derive()` 的
        #   "按 _sat_at 衰减"永远不生效 —— 0.35 会挂一整天（libido 一直被扣、闸门一直打折）。
        if "_sat_at" in s:
            s["_sat_at"] = now
    s["_after_at"] = now
    s["_after_kind"] = str(kind)[:12]
    # 床事进程（2026-12-22）：做完了 ⇒ 退出事中；磨得厉害的，事后额外添一笔酸辣
    #   （原本高潮那条路只按强度/痛经给 sore；长时间发涩磨出来的收尾也该算进去）
    _fr = _clamp(s.get("_fric"))
    if _fr > P["fric_lo"]:
        _add_pain(s, "sore", 0.06 + 0.14 * _fr, now)
    s["_pen_at"] = 0.0
    s["_act_at"] = 0.0
    s["_his"] = 0.0
    s["_unfinished_at"] = 0.0
    # 七向扩展（2026-12-26）：这一场收了 ⇒ 清过程态；记下"昨晚做过"给第二天晨起用
    s["_pos"] = ""
    s["_serve"] = ""
    s["_hold"] = False
    s["_condom"] = False
    s["_intim_at"] = now
    derive(s, now)


def _orgasm(s: dict, now: float, kind: str = "auto", bonus: float = 0.0) -> None:
    """结算一次高潮。⚠️ 跟 vitals 的"事后(SEX_DONE)"共用同一笔 satiation，别加两次。

    2026-12-20：高潮不再是"一种" —— 先按**过线幅度 + 平台/悬顶攒的势 + 是否叠潮**算强度
    （`orgasm_intensity` 0..1 → 档位 浅/满/烈），再让强度落到真正有体感的地方：
      巅峰时长 `_peak_until`（180~300 秒）、神经内分泌剂量、事后酸痛、
      余韵半衰期倍率 `_after_tau_mul`、过敏感窗口、烈潮额外一点不应期。
    ⛔ `satiation` / 基础 `refractory` 不跟强度走：那两条是结算口径（共用账本，
       自检/面板/恢复节奏都钉着），强度只动"余波"。
    """
    sat_before = _clamp(_num(s.get("satiation")))
    # ── 强度（先算，随手清掉悬顶/余势）──────────────────────────────
    p_before = _clamp(s.get("pleasure"))
    over = _clamp((p_before - _thr(s)) / 0.30)                 # 过线多少（0.30 封顶）
    charge = _charge(s, now)                                   # 平台/悬顶攒的势
    chain = 1.0 if _clamp(s.get("afterglow")) >= P["after_chain_ag"] else 0.0
    inten = _clamp(P["inten_lo"] + P["inten_overtake"] * over
                   + P["inten_charge"] * charge + P["inten_chain"] * chain
                   + max(0.0, _num(bonus)))     # 同步潮（2026-12-22）走 bonus 加成
    s["orgasm_intensity"] = inten
    s["_orgasm_grade"] = ("烈" if inten >= P["grade_hi"]
                          else "满" if inten >= P["grade_lo"] else "浅")
    # ── 结算 ──────────────────────────────────────────────────────
    s["pleasure"] = P["p_post"]                       # 峰值落地，不是归零
    _ref_add = P["ref_gain"] + P["ref_extra_hi"] * _clamp(
        (inten - P["grade_hi"]) / max(1e-6, 1.0 - P["grade_hi"]))
    s["refractory"] = _clamp(_num(s.get("refractory")) + _ref_add)
    s["afterglow"] = 1.0
    s["_after_tau_mul"] = 1.0 + P["after_ext_mul"] * inten     # 烈潮余韵拖得久一点
    s["orgasm_count"] = min(3.0, _num(s.get("orgasm_count")) + 1.0)   # 0~3，见 _CLAMP01 注释
    s["_orgasm_at"] = now
    s["_peak_until"] = now + P["peak_s_base"] + P["peak_s_extra"] * inten
    s["pleasure_hi_since"] = 0.0
    s["_edge_at"] = 0.0                               # 真到了：悬顶清掉，不算落空
    s["_plateau_credit"] = 0.0
    # 过敏感：冲顶那几十秒（按强度 0.8~1.2 倍），`gain_gate` 把刺激压到 oversens_gate
    s["_oversens_until"] = now + P["oversens_s"] * (0.8 + 0.4 * inten)
    # `_sex_at` 也要记（2026-12-09 修）：libido 的"积欲"项只认 `_sex_at` / `_self_at`，
    #   而这两个原来**只有**"她说做完了"（vitals.py 的 SEX_DONE）和"自己解决"会写 ——
    #   走高潮这条路结账,账本上是空的 ⇒ 一辈子按"从来没释放过"取满额 +0.18，
    #   刚高潮完的下午 libido 照样顶在 0.96（实测 12-09）。同一个事件两条结算路径必须留同一本账。
    #   ⚠️ 副作用是 vitals 那边"事后(SEX_DONE)"会被 `SEX_COOLDOWN_S`(20 分钟)挡住 ——
    #     那正是想要的：satiation 已经在上面结过，别再加第二笔。
    if "_sex_at" in s:
        s["_sex_at"] = now
    # satiation 取 **max** 不取加：跟她自己说"做完了"那条路径互斥，避免双记
    s["satiation"] = _clamp(max(sat_before, P["sat_gain"]))
    if "_sat_at" in s:
        s["_sat_at"] = now
    # 神经内分泌结算（量级跟 vitals.EVENTS["亲密"] 同一档，只是更集中；按强度 0.75~1.25 倍）
    _nk = 0.75 + 0.50 * inten
    for k, dv0 in (("oxytocin", 0.22), ("endorphin", 0.20), ("dopamine", 0.18),
                   ("cortisol", -0.08), ("noradrenaline", 0.06)):
        if k in s:
            s[k] = _clamp(_num(s.get(k)) + dv0 * _nk)
    if "arousal" in s:                                # 那阵热跟着退，但留一点余温
        s["arousal"] = _clamp(min(_num(s.get("arousal"), 0.0), 0.30))
    if "pain_src" in s:                               # 事后那点酸（复用分类账；烈潮更明显）
        _add_pain(s, "sore", (0.10 + 0.10 * _num(s.get("cramps"))) * (0.8 + 0.4 * inten), now)
    s["bladder"] = _clamp(_num(s.get("bladder")) + 0.03)   # 盆底放松：尿意抬头
    s["_orgasm_kind"] = str(kind)[:12]
    if "positive_heat" in s:
        s["positive_heat"] = _clamp(_num(s.get("positive_heat")) + 0.25)
    # 床事进程（2026-12-22）：她到了会把他绞紧一档（只在他本轮还没射的时候）
    if _is_inside(s, now) and _num(s.get("_his_done_at")) < _num(s.get("_pen_at")):
        s["_his"] = _clamp(_num(s.get("_his")) + P["his_from_orgasm"])
    derive(s, now)


# ══════════════════════════════════════════════════════════════════
# 四、床事进程（2026-12-22 用户："sex —— 丰富那件事情的机制"）
# ══════════════════════════════════════════════════════════════════
# 这一段只做**过程**：湿润 / 进入 / 节奏力度 / 摩擦发涩 / 他的火候 / 同步或早到 /
# 内射残留与清理 / 挨着回神。快感、高潮阶段、不应期、饱足还是原来那几条账
# （见上文"性快感 / 高潮阶段机 / 事后"），这里不替它们结算：
#   · 同步潮由 `_organ` 走 `_orgasm(..., kind="sync", bonus=...)` —— 仍是同一个结算口；
#   · 磨疼只是 `_add_pain("sore")` 添一笔酸痛（vitals 的疼痛分类账）；
#   · 事后清理只清 `cum_inside`、把余韵/催产素添一点。
#
#   `_lube`   湿润（前戏攒、事中补，不做了自己退；进得去够不够滑看它）
#   `_pace`   节奏（0 慢 → 1 快）        `_force` 力度/深浅（0 轻 → 1 重）
#   `_fric`   摩擦不适（干/糙/太久攒出来；过 fric_lo 发涩、过 fric_hi 磨疼）
#   `_his`    他那边的火候（直白动作推着走，不动会退；"要射了"直接推近顶）
#   `_round`  本场第几轮（他射过之后再进去 = 第二轮）
#   `cum_inside` 内射未清理（去洗/擦过才清掉）
#
# 词表分组（可被 `data/lexicon_extra.json` 增删，跟如厕那套一致；改完热生效）：
SEX_GROUPS = {
    "sex_pen": ("插进去", "插进来", "插到", "插着", "顶进来", "顶进去", "顶到底",
                "整根没入", "进去一点", "塞进去", "插着没动"),
    "sex_fast": ("快点", "快一点", "再快点", "加速", "用力", "用力点", "深一点",
                 "再深点", "顶深", "重一点", "狠一点", "别停", "不要停"),
    "sex_slow": ("慢点", "慢一点", "慢些", "轻点", "轻一点", "轻些", "别那么深",
                 "太深了", "别那么用力", "温柔点", "慢慢来", "疼", "痛", "受不了",
                 "撑不住", "停一下", "等一下", "退一点"),
    "sex_his_edge": ("要射了", "快射了", "忍不住了", "快到了", "要到了",
                     "憋不住了", "快忍不住", "不行了快"),
    "sex_his_done": ("射了", "射给你", "射在", "射外面", "拔出来", "我到了",
                     "射出来", "射进去", "射里面", "射在里面", "内射", "射满"),
    "sex_cum_in": ("射进去", "射里面", "射在里面", "射在里", "内射", "射满",
                   "射到里", "全射进去", "射进来"),
    "sex_care": ("去洗", "洗一下", "洗洗", "擦一下", "擦擦", "清理", "冲一下",
                 "洗澡", "洗个澡", "去趟厕所", "去尿", "尿一下", "洗掉", "擦了"),
    "sex_cuddle": ("抱着", "搂着", "靠着你", "贴着你", "抱我一会", "抱一会儿",
                   "倒杯水", "喝口水", "喝点水", "亲一下"),
    # ═══════════════════════════════════════════════════════════════
    # 七向扩展（2026-12-26 晚 用户："全加，并兼容"）
    #   ⚠️ 这些组**只进 `_scene_react` 的床事进程**，不进 `STIM_RULES`（不改快感档位）
    #   ⚠️ 词都挑得比较具体，避免跟日常闲聊/旧自检句子撞车（撞了会让老自检的数值变）
    # ═══════════════════════════════════════════════════════════════
    # ① 姿势轴 `_pos`
    "sex_pose_missionary": ("传教士", "面对面", "正面压着", "压在我身下", "压在身下"),
    "sex_pose_doggy": ("后入", "从后面", "后面进", "趴着", "跪趴", "翘着屁股", "从背后"),
    "sex_pose_ride": ("女上位", "骑上来", "骑在我身上", "坐上来", "坐我身上",
                      "你在上面", "我在下面"),
    "sex_pose_side": ("侧躺", "侧着身", "从侧面", "侧躺着"),
    "sex_pose_stand": ("站着做", "站着来", "靠墙", "扶着墙", "站着抱"),
    # ② 口活 / 手活服务轴 `_serve`（谁在服务谁）
    "sex_serve_her_mouth": ("帮我口", "给我口", "用嘴帮我", "含住我", "舔我", "口我",
                            "用嘴含", "嘴里含", "吹一下"),
    "sex_serve_her_hand": ("用手帮我", "帮我用手", "用手弄", "用手撸", "套弄",
                           "撸一下", "手给我", "用手握", "手活"),
    "sex_serve_him_mouth": ("我给你舔", "帮你舔", "舔你下面", "舔你那里", "我口你",
                            "给你口", "用嘴舔你", "亲你下面", "嘴给你"),
    "sex_serve_him_hand": ("用手摸你", "手指给你", "指交", "用手给你", "手指进去",
                           "手摸下面", "我用手弄你"),
    # ③ 敏感点 / 部位向量（每组 = 一个部位，见 `_SPOT_GROUPS`）
    "sex_spot_nipple": ("乳头", "奶子", "乳尖", "胸前", "胸口上", "咪咪"),
    "sex_spot_clit": ("阴蒂", "豆豆", "花蒂", "小豆豆"),
    "sex_spot_pussy": ("小穴", "穴口", "花穴", "骚穴", "里面好紧", "穴里"),
    "sex_spot_neck": ("耳垂", "耳朵", "脖颈", "脖子", "耳根", "耳后", "锁骨"),
    "sex_spot_waist": ("腰侧", "腰窝", "小腹", "腰上", "后腰", "腰线"),
    "sex_spot_thigh": ("大腿根", "腿根", "大腿内侧", "腿间", "大腿"),
    # ④ 道具：跳蛋 / 震动棒 / 润滑液 / 套
    "sex_toy_vibe": ("跳蛋", "震动棒", "按摩棒", "小玩具", "假阳具", "玩具"),
    "sex_toy_lube": ("润滑液", "润滑剂", "润滑油", "抹点润滑", "涂点润滑",
                     "抹润滑", "涂润滑", "加点润滑"),
    "sex_toy_condom": ("戴套", "戴上套", "带套", "带上套", "安全套", "避孕套",
                       "套子", "戴上安全套", "套上"),
    # ⑤ 她主动（只认她说的话；独立通道，不动 `w_self_mul`）
    "sex_her_act": ("想要你", "我想要了", "想要了", "好想要", "我要你", "想要嘛",
                    "操我", "干我", "插我", "要我吧", "进来吧", "快进来",
                    "要我好不好", "亲我", "摸我", "抱我上床", "我湿了",
                    "下面湿了", "想要你抱", "今晚别睡了", "来嘛", "我想你了"),
    # ⑦ 轻量补丁：地点
    "sex_place_bed": ("床上", "被窝", "卧室", "房间里"),
    "sex_place_bath": ("浴室", "淋浴", "花洒", "浴缸", "洗澡间"),
    "sex_place_sofa": ("沙发", "客厅", "地毯"),
    "sex_place_kitchen": ("厨房", "餐桌", "料理台", "灶台"),
    "sex_place_car": ("车里", "车上", "后座", "车内", "副驾"),
    "sex_place_out": ("阳台", "窗边", "露台", "楼梯间", "公园", "野外", "楼道"),
    "sex_place_desk": ("书桌", "桌子", "办公桌", "椅子上", "电脑前"),
    # ⑦ 轻量补丁：疼痛细分（太深顶到 / 腿抽筋 / 腰酸）
    "sex_pain_deep": ("太深", "顶到", "顶得太深", "深得疼", "顶疼", "撞到里面", "顶到最里面"),
    "sex_pain_cramp": ("腿抽筋", "抽筋", "小腿抽", "脚抽筋", "腿发麻抽"),
    "sex_pain_lowback": ("腰酸", "腰好酸", "腰有点酸", "腰发酸", "腰疼", "腰痛", "后腰酸", "腰要断了"),
    # ⑦ 轻量补丁：他"被叫停忍住"（停着不动 / 憋在边上）
    "sex_hold": ("忍着", "忍住", "我不动", "不动了", "先不动", "停住", "憋着不动",
                 "憋住", "不敢动", "我憋着", "憋回去", "停在里面"),
    # ═══════════════════════════════════════════════════════════════
    # ⑤-行为（2026-12-26 夜 用户："我希望主动可以行为主动"）
    #   只认**她那边说出来的动作**（"我亲你/我坐上去/我自己动…"）⇒ 由 `_her_initiative`
    #   与 `_scene_react(her=True)` 消费：算行为主动、并且真的推进场面（坐上去=进入、
    #   自己动=她带节奏）。⚠️ 不进 STIM_RULES（不给 pleasure、w_self_mul 不动）。
    # ═══════════════════════════════════════════════════════════════
    "sex_her_touch": ("我亲你", "我吻你", "亲上去", "吻上去", "我摸你", "伸手摸", "手伸过去",
                      "摸你的", "解你的扣", "解开扣", "解扣子", "脱你的衣服", "扒你衣服",
                      "我脱了", "我脱掉", "拉你的手", "拉着你的手", "我拉住你", "抱住你",
                      "抱紧你", "搂住你", "我贴上去", "贴上来", "我凑过去", "凑过去",
                      "我蹭", "蹭了蹭", "把腿缠", "缠上去", "坐到你腿上", "坐到你腿",
                      "跨坐", "跨上去", "我趴上去", "趴到你身上", "我覆上去", "压到你身上",
                      "手伸进你衣服", "摸进去"),
    "sex_her_mount": ("我坐上去", "我自己坐上去", "我坐下去", "我慢慢坐", "扶着坐下去",
                      "我对准", "对准了", "自己沉下去", "慢慢沉下去", "我扶着他坐",
                      "我把它放进去", "我扶着放进去", "我扶着坐下", "我翻身上去"),
    "sex_her_ride": ("我自己动", "我自己来", "我来动", "我扭腰", "我扭着腰", "我抬着腰",
                     "我慢慢动", "我顶着你", "夹着你", "我上下动", "我蹭着你",
                     "我扭起来", "自己动起来", "我带着你", "腰自己动", "我摆着腰"),
    "sex_her_self": ("我自己摸", "我摸自己", "手伸下去", "我伸手下去", "我碰自己", "揉自己",
                     "我揉自己", "我按着自己", "我按着下面", "伸手到下面", "我摸下面",
                     "手自己伸下去", "我夹紧腿", "我自己揉"),
    "sex_her_serve_mouth": ("我帮你口", "我帮你舔", "我给你口", "我含住", "含着你",
                            "我用嘴帮你", "我用嘴", "我帮你含着", "我舔你"),
    "sex_her_serve_hand": ("我用手帮你", "我用手给你", "我用手弄你", "我握着", "我帮你撸",
                           "我用手握", "我给你撸"),
}
#: 敏感点组 → 给人看的部位名（`_spot_hit` 按"最后提到的"取）
_SPOT_GROUPS = (
    ("sex_spot_clit", "阴蒂"),
    ("sex_spot_pussy", "小穴"),
    ("sex_spot_nipple", "乳头"),
    ("sex_spot_neck", "耳颈"),
    ("sex_spot_thigh", "大腿"),
    ("sex_spot_waist", "腰"),
)
#: 姿势组 → 姿势名（数值/表达都按这个名字查）
_POSE_GROUPS = (
    ("sex_pose_missionary", "传教士"),
    ("sex_pose_doggy", "后入"),
    ("sex_pose_ride", "女上位"),
    ("sex_pose_side", "侧躺"),
    ("sex_pose_stand", "站立"),
)
#: 服务组 → 服务名（"她口" = 她给他口 …）
_SERVE_GROUPS = (
    ("sex_serve_her_mouth", "她口"),
    ("sex_serve_her_hand", "她手"),
    ("sex_serve_him_mouth", "他口"),
    ("sex_serve_him_hand", "他手"),
)
#: 地点组 → 地点名
_PLACE_GROUPS = (
    ("sex_place_bed", "床上"),
    ("sex_place_bath", "浴室"),
    ("sex_place_sofa", "沙发"),
    ("sex_place_kitchen", "厨房"),
    ("sex_place_car", "车里"),
    ("sex_place_out", "阳台"),
    ("sex_place_desk", "书桌"),
)
#: 半开放地点：心里悬着、更敏感一点（只给湿润一个小加成 + 文案）
_THRILL_PLACES = ("阳台", "车里")
#: 疼痛细分组 → 疼痛名
_PAIN_GROUPS = (
    ("sex_pain_deep", "太深顶到"),
    ("sex_pain_cramp", "腿抽筋"),
    ("sex_pain_lowback", "腰酸"),
)
#: 她主动（行为）组 → 行为名（⑤-行为 2026-12-26 夜；`_her_do_hit` 按"最后提到的"取）
_HER_DO_GROUPS = (
    ("sex_her_touch", "贴近"),
    ("sex_her_mount", "坐上去"),
    ("sex_her_ride", "自己动"),
    ("sex_her_self", "摸自己"),
)
#: 连"伺候他"一起：她主动口活/手活（她自己说的"我帮你口/我用手帮你"）也算行为主动
_HER_DO_ALL = _HER_DO_GROUPS + (
    ("sex_her_serve_mouth", "伺候"),
    ("sex_her_serve_hand", "伺候"),
)
#: 姿势对摩擦/力度的修正（只在事中、换到这个姿势时用一次）
_POSE_EFFECT = {
    "传教士": {"force": 0.0, "pace": 0.0},
    "后入": {"force": 0.10, "pace": 0.0},
    "女上位": {"force": -0.05, "pace": 0.10},
    "侧躺": {"force": -0.05, "pace": -0.08},
    "站立": {"force": 0.06, "pace": 0.04},
}
#: 姿势对事中摩擦的倍率（后入撞得深、更磨；侧躺省力）
_POSE_FRIC_MUL = {"传教士": 1.0, "后入": 1.15, "女上位": 0.95, "侧躺": 0.85, "站立": 1.05}
#: 否定 / 还没发生（先把这些排除，免得"还没射呢""别射"被当成射了）
_SEX_NEG = ("没射", "不射", "射不出", "还没", "别射", "不想射", "不要射",
            "没到", "没进去", "不进去", "别进去", "没插", "没射进去")
#: 「插进去」这类词出现在**问句/否定/吊胃口**里不算真的进入（2026-12-22 晚实测：
#:   "想要我插进去吗" 被当成进入 ⇒ 干涩起摩擦、后面的前戏全被当成事中而不再攒湿润）。
_PEN_NO = ("不插", "别插", "不要插", "没插", "还没", "先不", "不进去", "别进去",
           "没进去", "不想", "要不要", "想不想", "想要我", "想让我", "要我",
           "要吗", "吗", "？", "?", "吊着你",
           # 2026-12-26：心思/计划/否定（"想操你了""还不打算操你""没好好操你"）不是真进去了
           #   —— 旧表只认问号，这些被当成"直接操你" ⇒ 假进入 + 垫干摩擦 + 前戏不再攒湿润。
           "想操", "想干", "想插", "想挨", "打算", "没好好", "没真")
#: 前戏里的"弱档"：还要有火（arousal / pleasure）才攒湿润 —— "没火时抱一下不算前戏"。
#: 真前戏档（w_mouth / w_mid / w_body / w_undress）不看这道闸（2026-12-26 修"湿润无法触发"）。
_FORE_WEAK = ("w_strong", "w_soft", "w_daily", "w_hint")

_SEX_BASE = {k: tuple(v) for k, v in SEX_GROUPS.items()}
_SEX_CACHE = {"add": None, "drop": None, "groups": None}


def sex_groups() -> dict:
    """床事各组的当前生效词表（出厂 + 外挂词表，改完热生效）。"""
    if _LX is None:
        return dict(_SEX_BASE)
    add, drop = _LX.load()
    if (_SEX_CACHE["groups"] is not None and _SEX_CACHE["add"] is add
            and _SEX_CACHE["drop"] is drop):
        return _SEX_CACHE["groups"]
    try:
        merged = _LX.apply_groups(_SEX_BASE)
    except Exception:
        merged = dict(_SEX_BASE)
    _SEX_CACHE.update(add=add, drop=drop, groups=merged)
    return merged


def _pen_cue_ok(t: str) -> bool:
    """这句「插进去/插到…」是真动作令/陈述，不是问句、否定或"吊着你"（2026-12-22 晚）。"""
    t = str(t or "")
    return not any(w in t for w in _PEN_NO)


def _is_inside(s: dict, now: float) -> bool:
    """在事中：进入过、最近 act_win_s 内还有事中动作，而且**他这一轮还没射**。

    ⛔ 他射过之后（`_his_done_at ≥ _pen_at`）就不算"在事中"了 —— 再进去由 `_enter_act`
       记成同场第二轮（`_pen_at` 重新写到射之后，才又算在事中）。
    """
    pen = _num(s.get("_pen_at"))
    act = _num(s.get("_act_at"))
    return bool(pen > 0 and act >= pen and 0 <= (now - act) <= P["act_win_s"]
                and _num(s.get("_his_done_at")) < pen)


def _enter_act(s: dict, now: float) -> None:
    """进入（或再进入）。新一场清过程账；他射过之后又进来 = 同一场第二轮。"""
    pen = _num(s.get("_pen_at"))
    act = _num(s.get("_act_at"))
    active = bool(pen > 0 and act >= pen and 0 <= (now - act) <= P["act_win_s"])
    if active:
        if _num(s.get("_his_done_at")) >= pen:       # 他射过又进来 ⇒ 第二轮
            s["_round"] = min(9.0, _num(s.get("_round"), 1.0) + 1.0)
            s["_unfinished_at"] = 0.0
            s["_his"] = 0.0
    else:
        s["_round"] = 1.0
        s["_fric"] = 0.0
        s["_unfinished_at"] = 0.0
        s["_pace"] = P["pace_init"]
        s["_force"] = P["force_init"]
        s["_his"] = 0.0
        # 七向扩展（2026-12-26）：换新一场 ⇒ 上一场过期的姿势/忍着不动清掉
        #   （刚在前戏里说过的姿势还新着呢，留着并在进去这一刻生效）
        if now - _num(s.get("_pos_at")) > P["act_win_s"]:
            s["_pos"] = ""
        _pp = str(s.get("_pos") or "")
        if _pp:
            _ef = _POSE_EFFECT.get(_pp) or {}
            s["_pace"] = _clamp(_num(s.get("_pace"), P["pace_init"]) + float(_ef.get("pace") or 0.0))
            s["_force"] = _clamp(_num(s.get("_force"), P["force_init"]) + float(_ef.get("force") or 0.0))
    s["_pen_at"] = now
    s["_act_at"] = now
    s["_hold"] = False
    # 干着就进来：湿润不够 ⇒ 起始摩擦垫高（已过 fric_lo，紧接着就会磨疼）
    if _num(s.get("_lube"), P["lube_base"]) < P["lube_need"]:
        s["_fric"] = max(_num(s.get("_fric")), P["dry_fric"])
        s["_dry_at"] = now


def _his_finish(s: dict, now: float, cum_in: bool) -> bool:
    """他射了：记他的回气、内射残留，再看她是「一起到」还是「还吊在半道」。

    返回是否同步结算了高潮。⛔ 同步仍走 `_orgasm`（同一个结算口），只是多给 bonus；
    没同步的**不结算她的高潮**，只记 `_unfinished_at`（表达层会说"还吊着"）。
    """
    s["_his_done_at"] = now
    s["_his_ref_until"] = now + P["his_ref_s"]
    s["_his"] = 0.0
    s["_cum_at"] = now
    s["cum_inside"] = bool(cum_in)
    # 七向扩展（2026-12-26）：射完 = 这一场有过；套用掉了、忍着不动的状态也结束
    s["_intim_at"] = now
    s["_condom"] = False
    s["_hold"] = False
    p = _clamp(s.get("pleasure"))
    blk = _release_block(s)
    synced = False
    if not blk and p >= P["p_plateau_lo"] and p >= _thr(s) - P["sync_gap"]:
        # 同步：她本来就吊在临界/悬顶，被他这一下带过去 —— 补过阈值线再按 sync 结算
        s["pleasure"] = max(p, _thr(s))
        if not _num(s.get("pleasure_hi_since")):
            s["pleasure_hi_since"] = now
        _orgasm(s, now, "sync", bonus=P["sync_bonus"])
        if "oxytocin" in s:
            s["oxytocin"] = _clamp(_num(s.get("oxytocin")) + P["sync_oxytocin"])
        s["_sync_at"] = now
        s["_sync_n"] = _num(s.get("_sync_n")) + 1.0
        synced = True
    elif not blk and p >= P["p_plateau_lo"]:
        # 他先到了、她还吊在平台/悬顶（没到 sync_gap）⇒ 撂在半道：落空 + 余势留给下一次
        s["_edge_at"] = 0.0
        s["_edge_fail_at"] = now
        s["_plateau_credit"] = _clamp(P["edge_carry"], 0.0, 1.0) * P["p_plateau_s"]
        s["_unfinished_at"] = now
        if "negative_heat" in s:
            s["negative_heat"] = _clamp(_num(s.get("negative_heat")) + P["early_heat"])
        if "arousal" in s:
            s["arousal"] = _clamp(_num(s.get("arousal")) + P["early_arousal"])
    derive(s, now)
    return synced


def _aftercare(s: dict, now: float) -> None:
    """事后清理：去了/擦了 ⇒ 内射残留清掉、湿润回落、发涩松一截、余韵添一点。"""
    was_cum = bool(s.get("cum_inside"))
    s["cum_inside"] = False
    s["_care_at"] = now
    s["_morning_cum"] = False           # 清过了 ⇒ 隔天早上不再说"没清干净"
    s["_lube"] = max(P["lube_base"], _num(s.get("_lube"), P["lube_base"]) * 0.35)
    s["_fric"] = _clamp(_num(s.get("_fric")) * 0.40)
    ag = _clamp(s.get("afterglow"))
    if ag > 0:
        s["afterglow"] = _clamp(ag + P["care_afterglow"])
    if "oxytocin" in s and was_cum:
        s["oxytocin"] = _clamp(_num(s.get("oxytocin")) + P["care_oxytocin"])


def _scene_cool(s: dict, now: float) -> None:
    """被推开/喊停：退出事中（湿润/摩擦留着慢慢退，内射残留不清）。"""
    s["_pen_at"] = 0.0
    s["_act_at"] = 0.0
    s["_his"] = 0.0
    s["_unfinished_at"] = 0.0
    # 七向扩展（2026-12-26）：喊停 ⇒ 姿势/服务/忍着不动都收；记下喊停时刻，
    #   好让"他忍着不动"（`sex_hold`）能在下一秒接住这个茬。
    s["_hold"] = False
    s["_pos"] = ""
    s["_serve"] = ""
    s["_cool_at"] = now
    s["_her_do"] = ""                  # ⑤-行为：她自己撤了 ⇒ "她主动做了什么"也清掉


# ── 七向扩展的小工具（2026-12-26 晚）──────────────────────────────────
def _last_hit(g: dict, pairs, t: str) -> str:
    """在若干 (组名, 值) 里找**这句最后提到**的那个值；没提到 ⇒ ""。"""
    best, best_i = "", -1
    for grp, name in pairs:
        for w in (g.get(grp) or ()):
            if not w:
                continue
            i = t.rfind(w)
            if i > best_i:
                best, best_i = name, i
    return best


def _spot_hit(g: dict, t: str) -> str:
    """这句最后提到的敏感部位（乳头 / 阴蒂 / 小穴 / 耳颈 / 大腿 / 腰）。"""
    return _last_hit(g, _SPOT_GROUPS, t)


def _pose_hit(g: dict, t: str) -> str:
    return _last_hit(g, _POSE_GROUPS, t)


def _serve_hit(g: dict, t: str) -> str:
    return _last_hit(g, _SERVE_GROUPS, t)


def _place_hit(g: dict, t: str) -> str:
    return _last_hit(g, _PLACE_GROUPS, t)


def _pain_hit(g: dict, t: str) -> str:
    return _last_hit(g, _PAIN_GROUPS, t)


def _her_do_hit(g: dict, t: str) -> str:
    """她主动（行为）：这句里她**自己做了什么**（贴近 / 坐上去 / 自己动 / 摸自己 / 伺候）；
    没提 / 只是嘴上想要 ⇒ ""。⚠️ 只在 who="her" 时调用（他的话里出现同样的词不算她的行为）。
    """
    return _last_hit(g, _HER_DO_ALL, t)


def _toy_level_now(s: dict, now: float) -> float:
    """跳蛋/震动棒现在开着的档位（0..1）；没开 / 过期 / 是别的"道具" ⇒ 0。"""
    if str(s.get("_toy") or "") not in ("跳蛋", "震动棒", "小玩具"):
        return 0.0
    ta = _num(s.get("_toy_at"))
    if not ta or ta > now or (now - ta) > P["toy_win_s"]:
        return 0.0
    return _clamp(s.get("_toy_level"))


def _scene_rich(s: dict, g: dict, t: str, now: float, her: bool, inside: bool) -> bool:
    """七向扩展的过程账：地点 / 道具 / 服务 / 姿势 / 疼痛细分 / 他忍住不动。

    返回更新后的 inside。⛔ 不动 pleasure（那是 stimulate 的事）；
       ⛔ 这些量默认空/0 时这里一个字节都不写（老自检数值不变）。
    """
    # ── 地点（谁提都记；只是场景 + 半开放地点一点紧张加成）──
    pl = _place_hit(g, t)
    if pl:
        s["_place"] = pl
        s["_place_at"] = now

    # ── 道具：跳蛋 / 震动棒 / 润滑液 / 套 ─────────────────────────
    if _last_hit(g, (("sex_toy_vibe", "v"),), t):
        name = ("跳蛋" if "跳蛋" in t else
                ("震动棒" if any(w in t for w in ("震动棒", "按摩棒", "假阳具")) else "小玩具"))
        lvl0 = _toy_level_now(s, now) if str(s.get("_toy") or "") == name else 0.0
        s["_toy"] = name
        s["_toy_at"] = now
        s["_toy_level"] = _clamp(lvl0 + P["toy_up"])
        s["_lube"] = _clamp(_num(s.get("_lube"), P["lube_base"]) + P["toy_lube_gain"])
    if _last_hit(g, (("sex_toy_lube", "v"),), t):
        s["_toy"] = "润滑液"
        s["_toy_at"] = now
        s["_toy_level"] = 0.0
        s["_lube"] = _clamp(_num(s.get("_lube"), P["lube_base"]) + P["lube_kit_gain"])
        s["_fric"] = _clamp(_num(s.get("_fric")) - P["lube_kit_fric"])
    if _last_hit(g, (("sex_toy_condom", "v"),), t):
        s["_condom"] = True

    # ── 服务轴：口活 / 手活（谁在伺候谁）─────────────────────────
    sv = _serve_hit(g, t)
    if her:
        # ⑤-行为（2026-12-26 夜）：她自己说的"我帮你口/我用手帮你" ⇒ 归成 她口/她手
        #   （原词表是照他那边的说法写的："我给你舔"=他口；她主动时有她自己的说法）
        _hsv = _last_hit(g, (("sex_her_serve_mouth", "她口"), ("sex_her_serve_hand", "她手")), t)
        if _hsv:
            sv = _hsv
    if sv:
        same = (sv == str(s.get("_serve") or "")
                and 0 <= now - _num(s.get("_serve_at")) <= P["serve_mem_s"])
        n = int(_num(s.get("_serve_n"))) + 1 if same else 0
        s["_serve"] = sv
        s["_serve_n"] = float(min(9, n))
        s["_serve_at"] = now
        mul = P["serve_rep_dim"] ** min(2, n)
        if sv in ("他口", "他手"):
            s["_lube"] = _clamp(_num(s.get("_lube"), P["lube_base"]) + P["serve_lube_him"] * mul)
        else:
            s["_lube"] = _clamp(_num(s.get("_lube"), P["lube_base"]) + P["serve_lube_her"] * mul)
        if not her:
            hg = P["serve_his"] * mul * (1.0 if sv in ("她口", "她手") else 0.45)
            if _num(s.get("_his_ref_until")) > now:
                hg *= P["his_again_mul"]
            s["_his"] = _clamp(_num(s.get("_his")) + hg)
            s["_his_at"] = now
        elif sv in ("她口", "她手"):
            # ⑤-行为（2026-12-26 夜）：她自己说的"我帮你口/我用手帮你"——是她真的在做，
            #   他的火候照样被伺候起来（他说的那路不变）
            hg = P["serve_his"] * mul
            if _num(s.get("_his_ref_until")) > now:
                hg *= P["his_again_mul"]
            s["_his"] = _clamp(_num(s.get("_his")) + hg)
            s["_his_at"] = now

    # ── 姿势轴：事中才动数值；前戏里说过的先记下，进的时候正好用上 ──
    p = _pose_hit(g, t)
    if p:
        prev = str(s.get("_pos") or "")
        fresh_prev = bool(prev and 0 <= now - _num(s.get("_pos_at")) <= P["act_win_s"])
        if inside and fresh_prev and prev == p:
            s["_pos_at"] = now            # 同一姿势再说一遍：只续命，不重复叠数值
        else:
            s["_pos"] = p
            s["_pos_at"] = now
            if inside:
                if fresh_prev:
                    # 换姿势：停一下、重新找节奏（节奏/力度朝初值回一半），摩擦松一点
                    s["_pace"] = _clamp(P["pace_init"] + (_num(s.get("_pace"), P["pace_init"])
                                                         - P["pace_init"]) * P["pose_switch_keep"])
                    s["_force"] = _clamp(P["force_init"] + (_num(s.get("_force"), P["force_init"])
                                                           - P["force_init"]) * P["pose_switch_keep"])
                    s["_fric"] = _clamp(_num(s.get("_fric")) * P["pose_switch_fric"])
                ef = _POSE_EFFECT.get(p) or {}
                s["_pace"] = _clamp(_num(s.get("_pace"), P["pace_init"]) + float(ef.get("pace") or 0.0))
                s["_force"] = _clamp(_num(s.get("_force"), P["force_init"]) + float(ef.get("force") or 0.0))

    # ── 疼痛细分（只在事中认；一句只记最后提到的那一种）──────────
    pk = _pain_hit(g, t)
    if pk and (inside or (0 <= now - _num(s.get("_act_at")) <= P["act_win_s"]
                          and _num(s.get("_act_at")) > 0)):
        s["_pain_kind"] = pk
        s["_pain_at"] = now
        if pk == "太深顶到":
            s["_force"] = _clamp(_num(s.get("_force"), P["force_init"]) - P["pain_deep_down"])
            _add_pain(s, "sore", 0.05, now)
        elif pk == "腰酸":
            s["_force"] = _clamp(_num(s.get("_force"), P["force_init"]) - P["pain_lowback_down"])
            _add_pain(s, "sore", 0.03, now)
        elif pk == "腿抽筋":
            _add_pain(s, "sore", 0.06, now)
            _scene_cool(s, now)          # 抽筋了，这一场先停下来
            inside = False

    # ── 他"被叫停忍住"：她刚喊停，他说忍着/不动/憋回去 ⇒ 还留在里面，只是不敢动 ──
    if (not her) and any(w in t for w in (g.get("sex_hold") or ())):
        recent_cool = 0 <= now - _num(s.get("_cool_at")) <= P["hold_window_s"]
        if inside or recent_cool:
            if not inside:
                s["_pen_at"] = now
                s["_act_at"] = now
            s["_pace"] = 0.0
            s["_force"] = 0.0
            s["_hold"] = True
            s["_hold_at"] = now
            s["_his"] = _clamp(_num(s.get("_his")) + P["hold_his"])
            inside = True
    return inside


def _scene_on_stim(s: dict, hit_key: str, text: str, now: float, her: bool) -> None:
    """直白/亲密命中之后的进程账。**不动 pleasure**（那是 stimulate 的事）。"""
    if s.get("asleep"):
        return
    g = sex_groups()
    t = str(text or "")
    inside = _is_inside(s, now)
    if hit_key == "w_explicit":
        gd = tuple(g.get("sex_his_done") or ()) + tuple(g.get("sex_cum_in") or ())
        if any(w in t for w in gd) and abs(now - _num(s.get("_his_done_at"))) < 1.0:
            return                         # 刚结算过的"射了/射进去"那句，别再当一次抽送
        if not inside:
            if any(w in t for w in gd):
                return                     # 射/内射那类由 `_scene_react` 的「他到了」结算
            if not _pen_cue_ok(t):
                return                     # 问句/否定/吊胃口：只是嘴上撩，不算真进去
            # 没先说"插进去"，直接就是抽插/操你/插着 ⇒ 当作已经在里面了
            _enter_act(s, now)
            inside = True
        else:
            s["_act_at"] = now
        s["_hold"] = False                 # 又开始动了 ⇒ "忍着不动"结束（七向扩展 2026-12-26）
        pace = _clamp(_num(s.get("_pace"), P["pace_init"]))
        force = _clamp(_num(s.get("_force"), P["force_init"]))
        if not her:
            hg = P["his_gain"] * (0.35 + 0.65 * pace) * (0.70 + 0.30 * force)
            if _num(s.get("_his_ref_until")) > now:
                hg *= P["his_again_mul"]
            s["_his"] = _clamp(_num(s.get("_his")) + hg)
            s["_his_at"] = now
        # 事中快感高 ⇒ 自己也更湿一点（兜底；前戏够了本来就不缺）
        s["_lube"] = _clamp(_num(s.get("_lube"), P["lube_base"])
                            + P["lube_act_gain"] * 0.1 * _clamp(s.get("pleasure")))
        # 摩擦：节奏越快、力度越重、越不润，涨得越快
        lube = _clamp(_num(s.get("_lube"), P["lube_base"]))
        eff = _clamp((lube - P["lube_base"]) / max(1e-6, P["lube_ok"] - P["lube_base"]))
        old = _clamp(s.get("_fric"))
        inc = P["fric_gain"] * (0.40 + 0.60 * pace) * (0.50 + 0.50 * force) * (1.0 - eff)
        # 七向扩展（2026-12-26）：姿势（后入更磨 / 侧躺省力）+ 玩具开着更滑（摩擦少涨）
        inc *= _POSE_FRIC_MUL.get(str(s.get("_pos") or ""), 1.0)
        inc *= (1.0 - P["toy_fric_relief"] * _toy_level_now(s, now))
        new = _clamp(old + inc)
        s["_fric"] = new
        if old < P["fric_hi"] <= new:
            _add_pain(s, "sore", P["fric_pain"], now)
        elif new >= P["fric_hi"]:
            _add_pain(s, "sore", P["fric_pain"] * 0.2, now)
        return
    # 已经在那件事里（别停/快点/用力）：节奏词本身不推进"抽送"的摩擦，但他在使劲，也推他一把
    if hit_key == "w_strong" and inside and not her:
        pace = _clamp(_num(s.get("_pace"), P["pace_init"]))
        hg = P["his_gain"] * 0.55 * (0.35 + 0.65 * pace)
        if _num(s.get("_his_ref_until")) > now:
            hg *= P["his_again_mul"]
        s["_his"] = _clamp(_num(s.get("_his")) + hg)
        s["_his_at"] = now
        return
    # 前戏：还没进去的时候，亲密档位一点点攒湿润（要有火才攒，不然抱一下就算前戏太糙）
    # ⭐ 2026-12-26 用户："湿润无法触发"。旧闸 `arousal<0.25 and pleasure<stage_rise` 是
    #   12-21 把每次命中砍半（w_gain_mul=0.5）**之前**定的：实测 11:32~11:56 他连说
    #   "我舔一舔 / 把衣服脱光 / 乳头 / 含住…吮吸"，pleasure 只顶到 0.25~0.29（够不到
    #   stage_rise 0.30），arousal 又被 vitals 那两组窄词表卡在 0.08 左右 ⇒ 闸一直关着，
    #   湿润始终 0.102（基础 0.10 + 残余），一分都没攒。
    #   ⇒ 只有"弱档"（别停/撩拨/日常/氛围）还看火候——"没火时抱一下不算前戏"语义不变；
    #     真前戏档（嘴/手/身体/脱 = w_mouth/w_mid/w_body/w_undress）命中就算。
    #     ⛔ 不要在这里补 arousal：那会把 gain_gate 一起抬高、快感提前过线
    #        （sex_scene_selftest「够湿时抽插六下也不磨疼」当场变红）；前戏阶段改由
    #        `sex_phase` 自己认 pleasure（见下）。
    if inside:
        return
    w = {"w_mouth": 1.1, "w_mid": 1.0, "w_body": 1.15, "w_undress": 0.9,
         "w_strong": 0.8, "w_soft": 0.7, "w_daily": 0.45, "w_hint": 0.25}.get(hit_key, 0.0)
    if w <= 0:
        return
    if (hit_key in _FORE_WEAK
            and _clamp(s.get("arousal")) < 0.25
            and _clamp(s.get("pleasure")) < P["stage_rise"]):
        return
    # ── 七向扩展（2026-12-26）：敏感点向量 / 玩具 / 她主动 / 半开放地点 的湿润乘子 ──
    #   ⛔ 默认（没提部位、没道具、没主动、普通地点）⇒ mult 恒 1.0（旧数值一字不变）。
    #   ⛔ 不要在这里碰 arousal / pleasure（见上：会把 gain_gate 一起抬高）。
    mult = 1.0
    part = _spot_hit(g, t)
    if part:
        last = str(s.get("_spot") or "")
        gap = now - _num(s.get("_spot_at"))
        n = int(_num(s.get("_spot_n")))
        if last and part == last and gap <= P["spot_mem_s"]:
            n += 1
        else:
            if last and gap <= P["spot_mem_s"]:
                mult *= P["spot_switch_bonus"]       # 换一处没被点过的：更来劲
            n = 0
        if n >= 2:
            mult *= P["spot_rep_dim"] ** min(3, n - 1)   # 同一处连着说：第 3 下起递减
        heat = _clamp((s.get("_spot_h") or {}).get(part))
        mult *= 1.0 + P["spot_heat_bonus"] * heat
        if not isinstance(s.get("_spot_h"), dict):
            s["_spot_h"] = {}
        s["_spot_h"][part] = _clamp(heat + P["spot_heat_gain"] * w)
        s["_spot"] = part
        s["_spot_n"] = float(min(9, n))
        s["_spot_at"] = now
    tl = _toy_level_now(s, now)
    if tl > 0:
        mult *= 1.0 + P["toy_lube_mul"] * tl
    ha = _clamp(s.get("_her_act"))
    if ha > 0:
        mult *= 1.0 + P["her_act_lube_mul"] * ha
    if (str(s.get("_place") or "") in _THRILL_PLACES
            and 0 <= now - _num(s.get("_place_at")) <= P["place_win_s"]):
        mult *= 1.0 + P["place_thrill_lube"]
    s["_lube"] = _clamp(_num(s.get("_lube"), P["lube_base"]) + P["lube_fore_gain"] * w * mult)


def _scene_react(s: dict, text: str, now: float, her: bool) -> None:
    """床事进程里的非刺激类事件：进入 / 节奏力度 / 他说要射了·射了 / 清理 / 依偎。"""
    if s.get("asleep"):
        return
    g = sex_groups()
    t = str(text or "")
    inside = _is_inside(s, now)
    neg = any(n in t for n in _SEX_NEG)
    # ⑤-行为（2026-12-26 夜）：她自己做了什么（贴近/坐上去/自己动/摸自己/伺候）——只认她说的
    _hdo = _her_do_hit(g, t) if her else ""
    _cool_hit = any(w in t for w in STIM_COOL) and not any(w in t for w in STIM_SAFE)

    # 1) 进入（他说的真动作；她说的/问句/否定/吊胃口都不算）
    if (not her) and _pen_cue_ok(t) and any(w in t for w in (g.get("sex_pen") or ())):
        _enter_act(s, now)
        inside = True
    elif her and _hdo == "坐上去" and not neg and not _cool_hit \
            and ("吗" not in t and "？" not in t and "?" not in t):
        # ⑤-行为（2026-12-26 夜）：她自己坐上去 ⇒ 真的进入（女上位）
        #   ⛔ 老口径不变：她说的 "插进去/你进来吧" 这类**话**仍然不算进入；这里只认
        #     "我坐上去/我对准/自己沉下去" 这种她自己动作的说法。
        s["_pos"] = "女上位"
        s["_pos_at"] = now
        _enter_act(s, now)                 # 新一场会顺手把女上位的姿势修正叠上
        inside = True

    # 1.5) 七向扩展（2026-12-26）：地点 / 道具 / 服务 / 姿势 / 疼痛细分 / 他忍住不动
    try:
        inside = _scene_rich(s, g, t, now, her, inside)
    except Exception:                                # noqa: BLE001 — 扩展位坏了不能连累原有进程
        pass

    # 2) 节奏 / 力度（只在事中认；疼/太深顺带算"已经磨得难受"）
    if inside:
        if any(w in t for w in (g.get("sex_fast") or ())):
            s["_hold"] = False                       # 又开始动了（七向扩展：结束"憋着不动"）
            s["_pace"] = _clamp(_num(s.get("_pace"), P["pace_init"]) + P["pace_up"])
            s["_force"] = _clamp(_num(s.get("_force"), P["force_init"]) + P["pace_up"] * 0.5)
        elif any(w in t for w in (g.get("sex_slow") or ())):
            s["_pace"] = _clamp(_num(s.get("_pace"), P["pace_init"]) - P["pace_down"])
            s["_force"] = _clamp(_num(s.get("_force"), P["force_init"]) - P["pace_down"] * 0.6)
            if any(w in t for w in ("疼", "痛")):
                s["_fric"] = max(_num(s.get("_fric")), P["fric_hi"])
        # 推开/喊停（跟 `_stimulate_word` 的降温词同一份表；她的话不走那边，这里补上）
        if any(w in t for w in STIM_COOL) and not any(w in t for w in STIM_SAFE):
            _scene_cool(s, now)
            inside = False
        # ⑤-行为（2026-12-26 夜）：她自己动 ⇒ 节奏/力度由她带起来（至少抬到 ride 档），
        #   他被磨得火候也涨一点；这一下也算"还在动"（把 act_at 续上）
        if inside and her and _hdo == "自己动":
            s["_hold"] = False
            s["_pace"] = _clamp(max(_num(s.get("_pace"), P["pace_init"]), P["her_do_ride_pace"]))
            s["_force"] = _clamp(max(_num(s.get("_force"), P["force_init"]), P["her_do_ride_force"]))
            _hg = P["her_do_ride_his"]
            if _num(s.get("_his_ref_until")) > now:
                _hg *= P["his_again_mul"]
            s["_his"] = _clamp(_num(s.get("_his")) + _hg)
            s["_his_at"] = now
            s["_act_at"] = now

    # 3) 他那边的话（不是她说的；"还没射"这类不算）
    if not her and not neg:
        edge_hit = any(w in t for w in (g.get("sex_his_edge") or ()))
        done_hit = (not edge_hit) and any(w in t for w in (g.get("sex_his_done") or ()))
        # 七向扩展（2026-12-26）：口活/手活伺候也能让他到（没进去也算一场服务收尾）
        svc = (bool(s.get("_serve"))
               and 0 <= now - _num(s.get("_serve_at")) <= P["act_win_s"])
        if edge_hit:
            s["_his"] = max(_num(s.get("_his")), P["his_edge"])
            s["_his_at"] = now
        if done_hit and (inside or svc
                         or (0 <= now - _num(s.get("_act_at")) <= P["act_win_s"]
                             and _num(s.get("_act_at")) > 0)):
            # ④ 套：戴了套就射不进里面（内射词也不算 cum_inside）；没进去（服务）也不挂内射
            cum_in = (any(w in t for w in (g.get("sex_cum_in") or ()))
                      and inside and not bool(s.get("_condom")))
            _his_finish(s, now, cum_in)

    # 4) 事后清理 / 依偎（清理只在刚做完 / 还含着 / 第二天早上还挂着"没清干净"的时候认）
    if (any(w in t for w in (g.get("sex_care") or ()))
            and (s.get("cum_inside") or s.get("_morning_cum")
                 or 0 <= now - _num(s.get("_his_done_at")) <= 1800)):
        _aftercare(s, now)
    if any(w in t for w in (g.get("sex_cuddle") or ())):
        hd = max(_num(s.get("_his_done_at")), _num(s.get("_orgasm_at")), _num(s.get("_after_at")))
        if hd and 0 <= now - hd <= 1800 and (now - _num(s.get("_cuddle_at"))) >= P["care_cd_s"]:
            s["_cuddle_at"] = now
            if "oxytocin" in s:
                s["oxytocin"] = _clamp(_num(s.get("oxytocin")) + P["cuddle_oxytocin"])


def sex_phase(s: dict, now: float | None = None) -> str:
    """这一场床事走到哪一步（纯派生、不存决策；面板/提示词/自检共用这一份）。"""
    now = _num(now, time.time()) or time.time()
    if s.get("asleep"):
        return ""
    inside = _is_inside(s, now)
    hd = _num(s.get("_his_done_at"))
    org = _num(s.get("_orgasm_at"))
    # 他先到了、她还吊着（edge_sulk_s 内，且之后没再到）—— 比"他刚射"优先说
    uf = _num(s.get("_unfinished_at"))
    if (uf and 0 <= now - uf <= P["edge_sulk_s"] and org < uf
            and _num(s.get("_pen_at")) <= uf + 1e-6):
        return "还吊着"
    # 他刚射那一阵（同步 ⇒ 一起到；没同步 ⇒ 他刚射）挂 act_idle_s；之后按事中/还没清理/余韵判
    if hd and _num(s.get("_pen_at")) <= hd + 1e-6 and 0 <= now - hd <= P["act_idle_s"]:
        return "一起到" if (org and org >= hd - 0.5) else "他刚射"
    if inside:
        # ⑦ 他"被叫停忍住"：还在里面，但停着不动（2026-12-26 七向扩展）
        if s.get("_hold"):
            return "憋着不动"
        if _clamp(s.get("_fric")) >= P["fric_hi"]:
            return "磨得疼"
        if _num(s.get("_his")) >= P["his_edge"]:
            return "他快到了"
        if _clamp(s.get("_fric")) >= P["fric_lo"]:
            return "发涩"
        pace = _clamp(_num(s.get("_pace"), P["pace_init"]))
        if pace >= 0.70:
            return "急风骤雨"
        if pace <= 0.20:
            return "慢慢磨"
        return "事中"
    if s.get("cum_inside") and 0 <= now - _num(s.get("_cum_at")) <= 3600:
        return "还没清理"
    # ② 口活/手活服务中（2026-12-26 七向扩展）：服务没结束、之后他还没射过 ⇒ 算前戏
    _sv_at = _num(s.get("_serve_at"))
    if (s.get("_serve") and 0 < _sv_at <= now and (now - _sv_at) <= P["act_win_s"]
            and _num(s.get("_his_done_at")) < _sv_at
            and _clamp(s.get("afterglow")) < 0.45):
        return "前戏"
    # 2026-12-26：原先只认 arousal≥0.30。可 arousal 的来路只有 vitals 那两组窄词表
    #   （亲你/吻你/摸你/舔你…），他连说"乳头/脱光/含住"时它一直在 0.08 挂着 ⇒
    #   湿润攒起来了、阶段却一直是空的（面板「床事阶段」不亮、提示词也不说前戏湿了）。
    #   改成"有火"二选一：arousal 被点着 **或** 快感过了起势线（stage_rise）。
    if (_clamp(s.get("afterglow")) < 0.45
            and _clamp(s.get("_lube")) >= P["lube_base"] + 0.05
            and (_clamp(s.get("arousal")) >= 0.30
                 or _clamp(s.get("pleasure")) >= P["stage_rise"])):
        return "前戏"
    if _clamp(s.get("afterglow")) >= 0.45:
        return "余韵"
    return ""


# ── 七向扩展的表达层（2026-12-26 晚；只给形容词/状态，不带数字、不给例句）──
_SERVE_CLAUSE = {
    "她口": "你正用嘴含着他，腮帮酸得发涨，只能从鼻腔里漏出哼声，下身跟着一阵阵发潮",
    "她手": "你手里握着他来回套弄，掌心被烫得发热，看他绷着的样子自己也跟着湿",
    "他口": "他埋在你腿间，温热的呼吸一下下拂在最敏感的地方，腿根都在打颤，湿得比平时快",
    "他手": "他的手指探在里面搅弄，一下下碾过最软的那处，腰不自觉就想抬起来",
}
_POSE_CLAUSE = {
    "传教士": "面对面压着，他撑在你上面，每一下都看得清他绷着的脸",
    "后入": "你跪趴着、他从后面扶着你的腰，每一下都撞得更深",
    "女上位": "你在上面自己动着，深浅快慢全由你掌着，腰慢慢磨",
    "侧躺": "侧躺着从背后贴在一起，动得慢，磨得又深又黏",
    "站立": "站着被抵在墙边，腿软得撑不住，全靠他托着腰",
}
_PLACE_CLAUSE = {
    "床上": "",
    "浴室": "在浴室里，水汽闷得人发晕，水声盖住了别的动静",
    "沙发": "在沙发上，姿势舒展不开，动起来有点局促",
    "厨房": "在厨房里，冷硬的台面硌着腰，又有点怕被瞧见",
    "车里": "在车里，空间挤得转不开身，还得留神外头的动静，紧张得心跳更快",
    "阳台": "在阳台边上，风一吹激得人发颤，又怕被听见，心一直悬着",
    "书桌": "在书桌边，东西都还没收，随手一推就乱成一片",
}
_PAIN_CLAUSE = {
    "太深顶到": "他刚才那下顶得太深了，里面被撞得又酸又胀，你一下子绷紧了",
    "腿抽筋": "腿忽然抽起筋来，绷得生疼，只能先停下来缓一缓",
    "腰酸": "腰又酸又沉，快撑不住了，动一下都酸得厉害",
}
#: ⑤-行为（2026-12-26 夜）：她**主动做了**什么 —— 给 scene_line 的形容词（同样是"你"的视角）
_HER_DO_CLAUSE = {
    "贴近": "是你自己先贴上去的：手和唇都主动凑了过去，比平时更放得开，身子也更敏感",
    "坐上去": "是你自己主动坐上去的：现在骑在他身上，深浅快慢都由你来带",
    "自己动": "这会儿是你在自己动：腰一扭一扭地带着节奏，他被你磨得呼吸都乱了",
    "摸自己": "你当着他的面把手伸下去自己摸，指尖湿得发亮，身子一阵阵发软",
    "伺候": "是你自己凑过去伺候他的：嘴和手都没停，他的火气全被你勾起来了",
}


def _ext_clauses(s: dict, now: float, inside: bool, ph: str) -> str:
    """七向扩展给 scene_line 添的那几句（地点/道具/服务/她主动）；没事就空串。"""
    out = []
    _pl = str(s.get("_place") or "")
    if _pl and 0 <= now - _num(s.get("_place_at")) <= P["place_win_s"]:
        c = _PLACE_CLAUSE.get(_pl, "")
        if c:
            out.append(c)
    if bool(s.get("_condom")) and inside:
        out.append("隔着薄薄一层套，少了点黏腻的触感，心里却踏实些")
    _ty = str(s.get("_toy") or "")
    if _ty and 0 <= now - _num(s.get("_toy_at")) <= P["toy_win_s"]:
        if _ty == "润滑液":
            out.append("刚抹过润滑液，滑腻腻的，动起来顺了很多")
        elif _ty in ("跳蛋", "震动棒", "小玩具") and (ph == "前戏" or inside):
            out.append("%s贴在身上嗡嗡地震着，一阵阵发麻发软，湿得比平时快" % _ty)
    _sv = str(s.get("_serve") or "")
    if (_sv and not inside
            and ph not in ("一起到", "他刚射", "还吊着", "憋着不动")
            and 0 <= now - _num(s.get("_serve_at")) <= P["act_win_s"]):
        c = _SERVE_CLAUSE.get(_sv, "")
        if c:
            out.append(c)
    # ⑤ 她主动（2026-12-26 夜）：先看"她自己做了什么"（行为主动），没有再看只是嘴上主动
    _hd = str(s.get("_her_do") or "")
    _do_shown = False
    if (_hd and _num(s.get("_her_do_at"))
            and 0 <= now - _num(s.get("_her_do_at")) <= P["her_do_show_s"]
            and (ph == "前戏" or inside)):
        _c = _HER_DO_CLAUSE.get(_hd, "")
        if _c:
            out.append(_c)
            _do_shown = True
    if (not _do_shown) and _clamp(s.get("_her_act")) >= 0.35 and (ph == "前戏" or inside):
        out.append("今晚是你先开的口、主动贴上来的，身子比平时更敏感，也更放得开")
    return " ".join(out)


def _inside_tail(s: dict, now: float, ph: str) -> str:
    """事中那几句附言（七向扩展）：疼痛细分 + 地点/道具/套/她主动（不含姿势）。"""
    out = []
    pk = str(s.get("_pain_kind") or "")
    if pk and 0 <= now - _num(s.get("_pain_at")) <= P["pain_show_s"]:
        c = _PAIN_CLAUSE.get(pk, "")
        if c:
            out.append(c)
    e = _ext_clauses(s, now, True, ph)
    if e:
        out.append(e)
    return " ".join(out)


def _pose_tx(s: dict, now: float) -> str:
    p = str(s.get("_pos") or "")
    if p and 0 <= now - _num(s.get("_pos_at")) <= P["act_win_s"]:
        return _POSE_CLAUSE.get(p, "")
    return ""


def scene_line(s: dict, now: float | None = None) -> str:
    """床事进程的当下状态（形容词 + 往哪走，**不给例句、不给数字**）。

    只在真处在某一阶段时出一句；平静/余韵交给原来的 `_orgasm_line` 与 vitals 的 after_line。
    """
    now = _num(now, time.time()) or time.time()
    if s.get("asleep"):
        return ""
    ph = sex_phase(s, now)
    inside = _is_inside(s, now)
    pace = _clamp(_num(s.get("_pace"), P["pace_init"]))
    force = _clamp(_num(s.get("_force"), P["force_init"]))
    lube = _clamp(_num(s.get("_lube"), P["lube_base"]))
    if ph == "前戏":
        if lube >= P["lube_need"]:
            _base = ("前戏已经做得差不多了：身上热起来、下面湿滑得厉害，再往前一步水到渠成；"
                     "此刻他要是进来，不会涩。")
        else:
            _base = ("还在前戏里：身上刚有点热，可下面还不够湿；他要是这会儿就硬来，会又干又涩地发涩发疼 —— "
                     "你会想让他再多碰一会儿、慢一点。")
        _ext = _ext_clauses(s, now, False, ph)
        return _base + ((" " + _ext + "。") if _ext else "")
    if ph == "憋着不动":
        _tail = _inside_tail(s, now, ph)
        return ("他停在里面没敢动：憋得发胀、额角都见了汗，火候吊在边上一触即发；"
                "你也僵着不敢乱动，又紧张又有点磨人。"
                + ((" " + _tail + "。") if _tail else ""))
    if ph in ("一起到", "他刚射", "还吊着") or inside:
        if ph == "一起到":
            _cum = ("；他还留在里面，热的东西正慢慢溢出来、黏腻腻的，缓过神来才想起要收拾"
                    if s.get("cum_inside") else "")
            return ("刚才那一下是一起的：他也到了，撞得最深的时候你正好冲到顶 —— 两个人一起松开，"
                    "比平时更晕更满，身上一阵阵发麻；这会儿只想贴着喘匀气，别急着说话" + _cum + "。")
        if ph == "他刚射":
            if s.get("cum_inside"):
                return ("他刚射了，还埋在里面：能感觉到一股热涌进来、烫得里面发紧，"
                        "接着慢慢往外溢、黏腻地淌；你身上还热着、脑子有点发空，先缓一缓。")
            return ("他刚射在外面：腿根/小腹一热，你身上那阵紧跟着松了一点；气息还乱着，"
                    "脑子里嗡嗡的，想被人搂着缓一会儿。")
        if ph == "还吊着":
            return ("他先到了，你还吊在半道上：身子还热着、小腹发紧，只差最后那一下，"
                    "心里空落落的有点不甘，说话会带点委屈或不肯松口的劲儿；"
                    "想让他别停 —— 手、嘴或者再来一次都行。")
        if ph == "磨得疼":
            _base = ("已经磨得发疼了：里面不够润，又涩又火辣，动一下就牵得疼；"
                     "你会本能地缩、声音发紧，想让他先慢下来、轻一点，别硬撑。")
            _tail = _inside_tail(s, now, ph)
            _pt = _pose_tx(s, now)
            return (_pt + "，" if _pt else "") + _base + ((" " + _tail + "。") if _tail else "")
        if ph == "他快到了":
            _base = ("他快到极限了：比刚才急、气息变重，动作有点乱 —— 你知道他撑不了几下；"
                     "自己身上到哪一步、要不要再推一把，可以照实写。")
            _tail = _inside_tail(s, now, ph)
            _pt = _pose_tx(s, now)
            return (_pt + "，" if _pt else "") + _base + ((" " + _tail + "。") if _tail else "")
        # 事中普通 / 节奏档
        if pace >= 0.68 and force >= 0.60:
            st = "又急又重：撞得深、一下比一下狠，气都被撞散了，话拼不成整句"
        elif pace >= 0.68:
            st = "节奏快了起来：又密又急，人跟着乱，句子里全是喘"
        elif pace <= 0.20:
            st = "慢下来了：一下一下碾得清楚，比刚才更磨人，越慢越熬不住"
        elif force >= 0.65:
            st = "力道沉了下来：每一下都顶得深，酸胀从里面漫开来"
        else:
            st = "正在里面：不算快也不算重，来回磨着；哪儿发胀、哪儿发酸，你能说得很具体"
        if ph == "发涩":
            st += "；只是不太润，磨得有点发涩发火，想让他慢一点、别那么深"
        _pt = _pose_tx(s, now)
        _tail = _inside_tail(s, now, ph)
        return ("此刻" + (_pt + "，" if _pt else "") + st + "。"
                + ((" " + _tail + "。") if _tail else ""))
    if ph == "还没清理":
        return ("还留着事后的黏腻：有东西慢慢往外溢，内裤凉凉地贴着，走两步就不自在；"
                "你惦记着去洗一下、擦干净，他要是提，你多半会先去收拾。")
    return ""


# ══════════════════════════════════════════════════════════════════
# 五、聊天反应（关键词兜底；精确语义走 note()）
# ══════════════════════════════════════════════════════════════════
#: ⚠️ 2026-12-15 把"憋不住"从 VOID_WORDS 挪到 HOLD_WORDS：
#   `_go_kind` 把它当"去排尿"，于是一句"我快憋不住了"反而把膀胱清零（意思正好反了）。
#   它说的是**还憋着、快忍不住**，不是"已经去过了" ⇒ 只该加绷紧，不能结算。
VOID_WORDS = ("尿尿", "嘘嘘", "尿急", "想尿", "小号", "解小手", "小解")
#: ⚠️ 2026-12-14：补了"解小手/小解/解大手/大解"这几个书面说法 —— 她会自己换着说，
#   原来只认"小号/大号/尿尿"，写成"解小手"就整句丢掉（"解手"在 GENERIC 里，但只认两个字）。
STOOL_WORDS = ("大便", "拉屎", "排便", "上大号", "蹲坑", "解大手", "大解", "拉肚子",
               "闹肚子", "肚子疼想拉", "大号")
#: 泛称：不指定哪一种 ⇒ **按当时的紧迫度决定**（2026-11-19 实测：她吃完饭说"去趟洗手间"，
#   其实是去大便，可原来硬映射成排尿 ⇒ 膀胱掉了、便意一点没动，面板上看着就不对）
GENERIC_WORDS = ("厕所", "洗手间", "卫生间", "方便一下", "去方便", "解手", "去一趟", "去一下")
HOLD_WORDS = ("憋着", "再忍忍", "等会儿去", "先不去", "忍一下", "憋不住")
#: **计划**（还没去）：这些话绝对不能当成"已经排了"
#   ⛔ 实测：她说"等下 吃完我得去趟洗手间"，系统当场把膀胱清零；两分钟后她说"那我去了"，
#      反而没有词能命中 —— 早了三分钟，还把"要去"记成了"去过"。
#   ⚠️ 2026-12-07 想过把"先去"从这张表里删掉（"我先去趟厕所，别催"明明是动身了），
#      但 12-04 那条"肚子有点闹，我先去一趟"靠它才对 —— 同一个句式两种意思，
#      **光看词分不出来**。真正能分的是"这是第几遍"：见 `_go()` 里的"重复提同一件事"。
PLAN_WORDS = ("等下", "待会", "待会儿", "一会儿", "等会", "稍等", "马上", "这就去",
              "得去", "要去", "想去", "先去", "吃完饭", "吃完", "饭后就", "回头")
#: **完成**（真的去了）：单独出现时，配合刚才那条"计划"才认（不然"我去了"太泛）
#: 自己解决（2026-11-30）：她自己说出来的那一路。⛔ "自己解决"在排泄语境里也常用，
#:   所以只在**不带厕所词**的时候才算。
SELF_WORDS = ("自己弄了", "自己弄完", "自己解决了", "自己来了一次", "夹了夹腿", "蹭了一会儿",
              "摸了自己", "自己解决一下")
#: ⚠️ 2026-12-15：`这就去` 原来只在 PLAN_WORDS 里 ⇒ 「行，别催了，我这就去」既没目的词
#   又不算完成，整句被丢掉。（那天她 07:45:36 说"我得去趟洗手间"、07:45:50 说"我这就去"、
#   07:47:43 说"上完了"，三句一句都没结算。）"这就去"是**动身**，不是又一次计划。
DONE_WORDS = ("去了", "去完了", "上完了", "解决完了", "去过", "上过", "尿完", "拉完", "这就去")
#: **完成 + 指定**：这是最自然的说法（"尿完了""拉完了"），必须单独认。
#   ⛔ 2026-11-19 实测：她说"尿完了…手可以放了"，`_go_kind` 认不出（不在 VOID/STOOL 里），
#      `_go` 又只认"去了/上完了" ⇒ 整句被丢掉，膀胱一点没动。
DONE_VOID = ("尿完", "尿好", "小号完", "方便完")
DONE_STOOL = ("拉完", "拉好", "大号完", "解完")
#: 刺激词 → 档位（只是**兜底**；准的走 note(["撩"/"亲密"/"心动"/"高潮"])）
#   ⚠️ 这一组**不分谁说的**：他撩她，热的是她。2026-11-18 实测踩过 ——
#      原来整段 react 都挂在 `who=="her"` 上（那是给吃喝/排泄定的口径），结果他说
#      "抱紧我"只抬了 arousal，pleasure 永远 0，面板上那条一直是死的。
#   ⛔ 顺序 = 优先级：先匹配"最靠近那件事"的一档，一句只记一档（否则"想要你别停"会记三次）。
STIM_RULES = (
    # 直白：明说那件事本身（0.22）
    # ⚠️ 2026-12-14 新增。原来这些词没处放，用户只能塞进 w_strong 的外挂词表，
    #   于是"插进去"和"别停"一样重（0.20）；而且塞进去的词挤在 w_strong 里，
    #   面板上看不出它是"最直白的那一类"。这里收的是**动作本身**，不是氛围。
    #   ⛔ 两个字的词慎收：`咬` 在 w_soft 里已经吃过一次误伤（"咬了一口"）。
    # ⭐ 2026-12-22 晚补：真实说法常带"你的/着/了"，原来"用指尖夹住你的乳头，轻轻的揉搓着 /
    #   捏捏你的乳头 / 挠一挠你的小穴 / 亲着你的脖子"一串全不命中 ⇒ 湿润上不来。
    ("w_explicit", ("插进去", "插到", "抽插", "操你", "干你", "顶到",
                    "射给你", "射进去", "内射", "插着", "顶进去", "捅进去",
                    "操进去", "干进去", "挨操")),
    # 已经在那件事里（0.20）
    ("w_strong", ("别停", "不要停", "继续", "再来", "还要", "快点", "用力",
                  "别走", "再一会", "受不了了")),
    # 口与舌（0.17）—— 2026-12-14 新增：实测"口一下 / 舔一舔 / 含住"原来一律不命中
    ("w_mouth", ("舔一舔", "舔一下", "舔舔", "舔你", "舔我", "舔起来",
                 "含住", "含一下", "含进去", "帮我口", "口你", "吮",
                 "舔乳头", "舔胸", "舔你的", "吸乳头", "吸一吸", "含着你的", "亲着你的")),
    # 明确的亲密动作（0.15）
    ("w_mid", ("要你", "想要你", "亲我", "吻我", "摸我", "抱紧", "压着", "贴紧",
               "亲一口", "亲一下", "亲你的", "吻你的", "亲着", "摸你的",
               "揉你的", "捏你的", "碰你的", "揉搓", "揉揉你的", "捏捏你的",
               "摸摸你的", "亲亲你的", "搂着你的", "摸着你的", "亲住")),
    # 脱与场景（0.14）—— 2026-12-14 新增
    # ⛔ 别收"脱了"：`拜托了` / `解脱了` 都含这两个字，会天天误伤。
    ("w_undress", ("脱掉", "脱光", "衣服脱", "脱下来", "光着", "没穿",
                   "睡衣", "床上等我", "被窝里", "脱你的", "裤子脱", "把裤子",
                   "解开胸罩", "解开内衣", "扒掉")),
    # 身体与状态（0.12）—— 2026-12-14 新增
    # ⛔ 同理，单收"湿了"会把"手湿了 / 下雨湿了"算进来 ⇒ 收"下面湿 / 湿透了"。
    ("w_body", ("摸胸", "揉胸", "捏胸", "胸好软", "摸屁股", "屁股翘", "大腿根", "腿间",
                "下面湿", "湿透了", "好湿", "硬了", "硬得难受", "涨得难受",
                "乳头", "小穴", "下面都湿", "都湿了", "小腹往下", "腿根",
                "奶子", "阴蒂")),
    # 撩拨（0.10）
    ("w_soft", ("撩你", "撩我", "坐我腿上", "躺我怀里", "靠我身上", "贴着", "耳边",
                "蹭", "凑近", "低声", "咬")),
    # 日常亲昵（0.06）
    ("w_daily", ("抱抱", "抱一下", "抱我", "亲亲", "贴贴", "摸摸", "揉揉", "牵手")),
    # 暗示与氛围（0.03）—— 不露骨，但方向是那边
    ("w_hint", ("想你", "想你了", "想抱你", "陪我", "看着我", "今晚别走", "好闻",
                "身上好暖", "心跳", "睡不着")),
)

#: 出厂表。`stim_rules()` 每次都从这份 + 外挂词表重算 —— 删词能真的删掉。
_STIM_BASE = STIM_RULES


def stim_rules() -> tuple:
    """含外挂词表的档位表。

    ⚠️ 2026-12-11 用户："做一个我可以自己加词的 cmd" ⇒ 加在 `data/lexicon_extra.json`，
       这里每次按 mtime 合并（没变就是一次 stat），**改完不用重启 bot**。
    ⛔ 只影响"命中哪一档"，不影响档位量（`P["w_mid"]` 那些）—— 那是另一处。
    """
    if _LX is None:
        return _STIM_BASE
    try:
        return _LX.apply_stim(_STIM_BASE)
    except Exception:
        return _STIM_BASE


#: 降温：被推开 / 说累了 / 改天（**先排白名单**，否则"不要停"会被"不要"误伤）
STIM_SAFE = ("别停", "不要停", "别走", "再一会")
STIM_COOL = ("不要", "别碰", "放开", "走开", "讨厌", "烦", "累了", "改天", "下次",
             "先睡", "睡觉", "不想要", "停")

_NEG_VOID = ("不去", "不想去", "不用", "没尿", "不去厕所", "不用去")
#: 否定词**只否定同一小句**里的那件事（2026-12-15 报障）。
#   ⛔ 实据：07:45:36 她说「借口**不用**找，问就问呗……不过先等等，我得去趟洗手间」——
#      原来 `_go` 开头一句 `if any(w in t for w in _NEG_VOID): return` 按**子串**命中
#      "不用"，整句被一刀切掉 ⇒ 计划没记上；07:45:50「别催了，我这就去」没目的词；
#      07:47:43「上完了」没有计划可结算 —— 三句全落空，膀胱一路憋到 0.85 没动。
#   口径：小句里同时有否定词 + "去/上/厕所/尿/拉…" 才算「我不去了」；
#        「借口不用找」这种否定词管的是别的事，不能连累后面那句。
_CLAUSE_SPLIT = re.compile(r"[，,。.！!？?…；;~～\s]+")
_NEG_CTX = ("去", "走", "上", "排", "拉", "尿", "厕", "洗", "方", "憋", "蹲", "解")

# ── 如厕词表分组（2026-12-16）：接进外挂词表 + 词库面板 ──────────────
#   ⛔ 用户报障："群相-词库.cmd 不全，没有上厕所的"。上面这十张词表原来是模块里写死的
#      私有元组：`lexicon_cmd` / 词库面板只认 `STIM_RULES` 和 `vitals._GROUPS_BASE`，
#      于是「上厕所」这一类在词库里根本看不到、也没法加词（12-14/12-15 那几次
#      "她说去厕所系统没认出来"只能去改源码）。现在统一成 go_* 组：
#      看词表 / 加词 / 删词 / 试句都走 `data/lexicon_extra.json`，改完热生效。
GO_GROUPS = {
    "go_void": VOID_WORDS,
    "go_stool": STOOL_WORDS,
    "go_generic": GENERIC_WORDS,
    "go_hold": HOLD_WORDS,
    "go_plan": PLAN_WORDS,
    "go_done": DONE_WORDS,
    "go_self": SELF_WORDS,
    "go_done_void": DONE_VOID,
    "go_done_stool": DONE_STOOL,
    "go_neg": _NEG_VOID,
}
#: 出厂表（不含外挂）。`go_groups()` 每次都从这份 + 外挂词表重算 —— 删词能真的删掉
_GO_BASE = {k: tuple(v) for k, v in GO_GROUPS.items()}
_GO_CACHE = {"add": None, "drop": None, "groups": None}


def go_groups() -> dict:
    """如厕各组**当前生效**的词（出厂 + 外挂词表）。

    `_LX.load()` 按 mtime 缓存，没改文件时几乎零开销；文件一变下一次调用就重建
    ⇒ 在词库里加/删完词**不用重启 bot**，下一句就生效。
    """
    if _LX is None:
        return dict(_GO_BASE)
    add, drop = _LX.load()
    if (_GO_CACHE["groups"] is not None and _GO_CACHE["add"] is add
            and _GO_CACHE["drop"] is drop):
        return _GO_CACHE["groups"]
    try:
        merged = _LX.apply_groups(_GO_BASE)
    except Exception:
        merged = dict(_GO_BASE)
    _GO_CACHE.update(add=add, drop=drop, groups=merged)
    return merged


def _negated(t: str) -> bool:
    """这句话里有没有「（同一小句）说不去/不尿」的否定。"""
    neg = go_groups().get("go_neg") or ()
    for cl in _CLAUSE_SPLIT.split(t or ""):
        if cl and any(w in cl for w in neg) and any(c in cl for c in _NEG_CTX):
            return True
    return False


def _go_kind(t: str) -> str:
    """这句话指的是哪一种：stool / void / auto（泛称，按紧迫度定）。"""
    g = go_groups()
    if any(w in t for w in (g.get("go_stool") or ())):
        return "stool"
    if any(w in t for w in (g.get("go_void") or ())):
        return "void"
    if any(w in t for w in (g.get("go_generic") or ())):
        return "auto"
    return ""


def _resolve_go(s: dict, now: float, kind: str = "auto") -> bool:
    """真去了一趟。`auto` = 泛称 ⇒ 按当时更急的那项；另一项也够急就一起解决。"""
    bn = _clamp(s.get("bladder_need"))
    sn = _clamp(s.get("bowel_need"))
    if kind == "void":
        return try_void(s, now, True)
    if kind == "stool":
        return try_stool(s, now, True)
    first, second = ("void", "stool") if bn >= sn else ("stool", "void")
    did = False
    for k in (first, second):
        if k != first:
            # 顺带的那项看**充盈度**，不看 need（2026-12-14）。
            # ⛔ 原来比 `need ≥ go_both_need(0.22)`，但两边的 need 都是从 0.42/0.48 起算的
            #   （见 `b_lo` / `s_lo`）⇒ 比 `b_lo` 低一截的充盈度一律算成 0 紧迫度，
            #   顺带永远轮不上。实测 4 次"去趟厕所只解决大的"：膀胱 0.43 / 0.22 / 0.40 / 0.42。
            #   口径：人在马桶上，只要那一样不是空的（≥ `go_both_fill`）就顺手解决。
            lvl = _num(s.get("bladder") if k == "void" else s.get("bowel"))
            if lvl < P["go_both_fill"]:
                continue                # 那一样本来就是空的，别硬凑
        ok = try_void(s, now, True) if k == "void" else try_stool(s, now, True)
        did = bool(ok) or did
    return did


def _go(s: dict, t: str, now: float) -> None:
    """处理"上厕所"这一类话：**计划**只记下，**完成**才结算。

    ⛔ 2026-11-19 实测的错：她说"等下 吃完我得去趟洗手间"（计划），系统当场清零膀胱；
       两分钟后她说"那我去了"，反而一个词都没命中 —— 早了三分钟，还把"要去"记成"去过"。
    """
    if _negated(t):
        return
    g = go_groups()                       # 如厕各组当前生效的词（出厂 + 外挂，见 2026-12-16 注释）
    w_self = g.get("go_self") or ()
    w_done_stool = g.get("go_done_stool") or ()
    w_done_void = g.get("go_done_void") or ()
    w_plan = g.get("go_plan") or ()
    w_done = g.get("go_done") or ()
    # 自己解决：她自己的说法（4 小时冷却，避免一句一个）
    if any(w in t for w in w_self) and (now - float(s.get("_self_at") or 0.0)) > P["self_cd"]:
        # ④ 自己玩分支（2026-12-26 七向扩展）：句子里带了跳蛋/震动棒/玩具 ⇒ 走"玩具"这一路
        _how = "said"
        try:
            if any(w in t for w in (sex_groups().get("sex_toy_vibe") or ())):
                _how = "玩具"
        except Exception:                          # noqa: BLE001
            _how = "said"
        self_relief(s, now, _how)
        return

    # 先认"完成 + 指定"（"尿完了""拉完了"）—— 这种说法不需要先有计划
    if any(w in t for w in w_done_stool):
        _resolve_go(s, now, "stool")
        s["_plan_go_at"] = 0.0
        s["_plan_go_kind"] = ""
        return
    if any(w in t for w in w_done_void):
        _resolve_go(s, now, "void")
        s["_plan_go_at"] = 0.0
        s["_plan_go_kind"] = ""
        return
    kind = _go_kind(t)
    plan = any(w in t for w in w_plan) and not any(w in t for w in w_done)
    if kind and plan:
        # 同一件事**40 分钟内说第二遍** ⇒ 这一遍是"真的动身了"，不是又一次计划（2026-12-07）。
        #   ⛔ 实据：12:10 她说"等会儿，我先去趟厕所"（计划，`_plan_go_at` 记下），
        #      12:12 又说"我先去趟厕所，别催" —— 带"别催"就是已经在去了，可它同样命中
        #      "先去" ⇒ 又被记成计划，`last_void` 一直停在 11:36，bowel 涨到 0.83。
        #   口径：一遍是计划、两遍是动身（真人也是这样：说第二遍 usually 就是起身了）。
        #   ⚠️ 不能只靠"删掉'先去'"来分：12-04 那条"肚子有点闹，我先去一趟"就是计划，
        #      同一个句式两种意思，只有"第几遍"能分。
        _prev = _num(s.get("_plan_go_at"))
        if _prev and 0 <= (now - _prev) <= 40 * 60:
            _resolve_go(s, now, kind)
            s["_plan_go_at"] = 0.0
            s["_plan_go_kind"] = ""
            return
        s["_plan_go_at"] = now                 # 只是"要去"：留个计划，不动数值
        s["_plan_go_kind"] = kind
        s["hold_strain"] = _clamp(_num(s.get("hold_strain")) + 0.12)
        return
    if kind:
        _resolve_go(s, now, kind)
        s["_plan_go_at"] = 0.0
        s["_plan_go_kind"] = ""
        return
    # 没有目的词，但有"去了" ⇒ 接着刚才那条计划结算（"那我去了""嗯 去了"）
    if any(w in t for w in w_done):
        at = _num(s.get("_plan_go_at"))
        if at and (now - at) <= 40 * 60:      # 20 分钟太短：实测"待会儿去"到"去了"隔了 22 分钟
            _resolve_go(s, now, str(s.get("_plan_go_kind") or "auto"))
            s["_plan_go_at"] = 0.0
            s["_plan_go_kind"] = ""


def _her_initiative(s: dict, t: str, now: float) -> bool:
    """⑤ 她主动（2026-12-26 七向扩展；夜加深「行为主动」）——**独立通道**，只认她说的，不动 `w_self_mul`。

    ⛔ 为什么不能借用 `w_self_mul`：那条是"她的话要不要也加热"——调大以后
       "亲完就抱我"这种回应也会被当成一次刺激（2026-11-20 实测四分钟到顶）。
       她自己开口要（想要你 / 操我 / 进来吧 / 我湿了…）是另一回事：
       只记 `_her_act`（0..1，会退）+ 一点 arousal / 湿润 / 暖意，**不给她加 pleasure**。
    ⭐ 2026-12-26 夜 用户："我希望主动可以行为主动" ⇒ 两种主动都认：
       · 嘴上主动 `sex_her_act`（想要你 / 操我…）—— 老口径，数值一字不变；
       · **行为主动** `_her_do_hit`（自己贴上去 / 自己坐上去 / 自己在动 / 当面自己摸 / 凑过去伺候他）
         ⇒ 除了攒 `_her_act` + 唤醒/湿润，还记 `_her_do`（哪种行为，给提示词和面板用），
         并由 `_scene_react` 真的**推进场面**（坐上去 = 进入女上位；自己动 = 她带节奏）。
       ⛔ 仍然**不给她加 pleasure**、不动 `w_self_mul`；否定/推开不算。
    """
    if s.get("asleep"):
        return False
    if any(w in t for w in ("不想", "不要", "不想要", "没心情", "累了", "改天", "下次", "算了")):
        return False
    if any(w in t for w in STIM_COOL) and not any(w in t for w in STIM_SAFE):
        return False
    g = sex_groups()
    said = any(w in t for w in (g.get("sex_her_act") or ()))
    do = _her_do_hit(g, t)
    if do and ("吗" in t or "？" in t or "?" in t):
        do = ""                            # "要我坐上去吗"是问句，不是她已经做了
    if not (said or do):
        return False
    gain = (P["her_act_gain"] if said else 0.0) + (P["her_do_gain"] if do else 0.0)
    s["_her_act"] = _clamp(_num(s.get("_her_act")) + gain)
    s["_her_act_at"] = now
    if "arousal" in s:
        s["arousal"] = _clamp(_num(s.get("arousal")) + P["her_act_arousal"])
    s["_lube"] = _clamp(_num(s.get("_lube"), P["lube_base"]) + P["her_act_lube"])
    if "positive_heat" in s:
        s["positive_heat"] = _clamp(_num(s.get("positive_heat")) + 0.04)
    if do:
        s["_her_do"] = do
        s["_her_do_at"] = now
        if do == "摸自己":                 # 她自己动手 ⇒ 再热一点、再湿一点（还是不进 pleasure 结算）
            s["_lube"] = _clamp(_num(s.get("_lube"), P["lube_base"]) + P["her_do_self_lube"])
            if "arousal" in s:
                s["arousal"] = _clamp(_num(s.get("arousal")) + P["her_do_self_arousal"])
    return True


def react(s: dict, text: str, now: float | None = None, who: str = "him") -> dict:
    """按这句话改身体。

    谁是"当事人"要分开看（跟 vitals 吃喝的口径一致，但**只对排泄成立**）：
      · 排尿/排便/憋着 —— 只有她自己说的才算（他说"我去个厕所"不该让她排空）；
      · 撩/亲密/刺激 —— **谁说的都算**，他撩她，热的是她（见 STIM_WORDS 上的注释）。
    """
    now = _num(now, time.time()) or time.time()
    ensure(s)
    t = str(text or "")
    if not t:
        return s
    her = str(who or "him") == "her"

    if her:
        _go(s, t, now)                             # 计划 / 完成 / 泛称，都在 _go 里分
        if any(w in t for w in (go_groups().get("go_hold") or ())):   # "憋着/等会儿去"：不排，记一笔绷着
            s["hold_strain"] = _clamp(_num(s.get("hold_strain")) + 0.15)
        # ⑤ 她主动（2026-12-26 七向扩展）：**独立通道**（不动 w_self_mul、不加热快感）
        try:
            _her_initiative(s, t, now)
        except Exception:                          # noqa: BLE001 — 坏了不能连累原有反应
            pass

    # 床事进程（2026-12-22）：先认进入 / 节奏力度 / 他那边的话 / 事后清理 ——
    #   改的是 `_pace/_force/_his/cum_inside` 等过程量，**不碰快感**；之后才打刺激。
    try:
        _scene_react(s, t, now, her)
    except Exception:                                # noqa: BLE001 — 进程坏了不能连累原有反应
        pass

    # 亲密 → 快感（分档 / 防刷 / 降温 / 夜里加成都在 _stimulate_word 里）
    # ⚠️ **只有"他"说的话算刺激**：她自己的"亲亲/抱我"是回应，不该反过来加热她。
    _stimulate_word(s, t, now, 1.0 if not her else float(P.get("w_self_mul") or 0.0), her=her)
    derive(s, now)
    return s


#: 语义事件 → 本模块的变化（由她自己判断后调 note；比关键词准）
#   ⚠️ 这里**只给 pleasure**：arousal/激素由 vitals.EVENTS 自己加，同一件事别记两遍。
#   0.03~0.18 的量级跟词表对齐：**事件比关键词准，所以同样强度给得略高一点**。
EVENTS = {
    "排尿": {"__void__": 1},
    "排便": {"__stool__": 1},
    "想上厕所": {"hold_strain": 0.10},
    "憋着": {"hold_strain": 0.15},
    # ── 往上（2026-11-18 扩充：不止"撩"和"亲密"两条路）──
    "撩": {"pleasure": 0.10},
    "被撩": {"pleasure": 0.10},
    "亲密": {"pleasure": 0.18},
    "亲吻": {"pleasure": 0.12},
    "被抱": {"pleasure": 0.08},
    "撒娇": {"pleasure": 0.07},
    "心动": {"pleasure": 0.06},
    "想他": {"pleasure": 0.05},
    "被夸": {"pleasure": 0.04},
    # ── 往下：被凶 / 被冷落 ⇒ 那点热立刻凉（跟 vitals 的 arousal 减量同向）──
    "被凶": {"__cool__": 1},
    "被忽视": {"__cool__": 1},
    "委屈": {"__cool__": 1},
    "事后": {"__after__": 1},
    "做完": {"__after__": 1},
    "高潮": {"__orgasm__": 1},
}


def note(s: dict, events, intensity: float = 0.6, now: float | None = None) -> list:
    """语义事件入口，返回真正生效的列表。

    ⚠️「高潮」不靠关键词：她自己说"到了"才算 —— 但也要过闸（快感或撩动本来就在高位），
       否则"我到公司了"会被当成高潮。
    """
    now = _num(now, time.time()) or time.time()
    ensure(s)
    i = max(0.1, min(1.0, _num(intensity, 0.6)))
    applied = []
    for ev in (events or []):
        ev = str(ev).strip()
        spec = EVENTS.get(ev)
        if not spec:
            continue
        if spec.get("__void__"):
            if try_void(s, now, True):
                applied.append(ev)
            continue
        if spec.get("__stool__"):
            if try_stool(s, now, True):
                applied.append(ev)
            continue
        if spec.get("__after__"):
            after_event(s, now, "self")
            applied.append(ev)
            continue
        if spec.get("__cool__"):
            # 被凶 / 被冷落：那点热立刻凉（不判 asleep —— 睡着本来就 0）
            s["pleasure"] = _clamp(_num(s.get("pleasure")) * P["w_cool"])
            if _clamp(s.get("pleasure")) < P["p_plateau_lo"]:
                _edge_drop(s, now)           # 悬顶时被凶凉了 ⇒ 落空
                s["pleasure_hi_since"] = 0.0
            s["_stim_n"] = 0
            s["_stim_txt"] = ""
            applied.append(ev)
            continue
        if spec.get("__orgasm__"):
            # ⛔ 2026-12-16 复查：语义事件别把 `try_orgasm` 的四道闸绕过去 ——
            #   疼到直不起腰 / 没那火候 / 不应期里，一样不该结算。
            _pain_ev = max(_num(s.get("pain")), 0.6 * _num(s.get("cramps")))
            if (_clamp(s.get("pleasure")) >= 0.50
                    or _clamp(_num(s.get("arousal"))) >= 0.50):
                if (not s.get("asleep")
                        and _clamp(s.get("refractory")) <= P["p_ref_block"]
                        and _clamp(_num(s.get("libido"), 0.30)) >= P["p_libido_min"]
                        and _pain_ev < P["p_pain_block"]):
                    _orgasm(s, now, "self")
                    applied.append(ev)
            continue
        for k, dv in spec.items():
            if k == "pleasure":
                stimulate(s, float(dv) * i, now, "note")
            elif k in s:
                s[k] = _clamp(_num(s.get(k)) + float(dv) * i)
        applied.append(ev)
    derive(s, now)
    return applied


# ══════════════════════════════════════════════════════════════════
# 六、表达层：**只给形容词，不给数字**（沿用 vitals 的硬规矩）
# ══════════════════════════════════════════════════════════════════
def _lv(x, cuts, words):
    v = _clamp(x)
    for c, w in zip(cuts, words):
        if v < c:
            return w
    return words[-1]


def bladder_line(s: dict, now: float) -> str:
    if s.get("asleep"):
        return ""
    n = _clamp(s.get("bladder_need"))
    _tired = _clamp(s.get("bladder_tired"))
    if s.get("_overfull") and P["allow_accident"]:
        return "你刚出了点小意外，正窘得不行，只想赶紧收拾好、不想被看见。"
    if n >= 0.92:
        return ("你憋得快炸了，坐也不是站也不是，别的什么心思都排到后面 —— 只想赶紧去一趟。"
                + ("小腹还又涨又酸，憋得比平时更难受。" if _tired >= 0.45 else ""))
    if n >= 0.78:
        return ("小腹涨得发紧，你有点忍不住了，说话会变短，心思全飘到洗手间那边。"
                + ("刚排完没多久又涨起来，那点酸劲还在。" if _tired >= 0.45 else ""))
    if n >= 0.55:
        return "小腹里涨着一股，你记着待会儿得去趟洗手间；这会儿还忍得住。"
    if n >= 0.30:
        return "你隐约有点想去洗手间，暂时不急。"
    if (_clamp(s.get("void_relief")) > 0.35 or _clamp(s.get("bladder_relief")) > 0.4) \
            and _tired >= 0.45:
        return "刚去过一趟，身上松下来了；就是小腹还留着一阵酸软的余劲，像没完全收回去。"
    if _clamp(s.get("void_relief")) > 0.4 or _clamp(s.get("bladder_relief")) > 0.4:
        return "刚去过一趟，身上松下来了，小腹空空的舒服。"
    if _tired >= 0.55:
        return "小腹还有点酸酸的余劲，膀胱像被憋狠了似的发紧，隐隐又有点想去。"
    return ""


def bowel_line(s: dict, now: float) -> str:
    if s.get("asleep"):
        return ""
    n = _clamp(s.get("bowel_need"))
    hard = _clamp(s.get("stool_hard"))
    form = str(s.get("stool_form") or "")
    _f_txt = ""
    if form == "干硬":
        _f_txt = " 便头干硬，得使劲，肚子坠得发涩。"
    elif form == "偏干":
        _f_txt = " 大便有点干，排起来不太顺。"
    elif form == "稀溏":
        _f_txt = " 肚子里咕噜响，偏稀，得赶紧找厕所。"
    elif form == "水样":
        _f_txt = " 是水样泻，一阵阵绞着，憋不太住。"
    if n >= 0.85:
        return ("肚子里绞着往下坠，你憋得脸都绷住了 —— 得马上找个地方，顾不上别的。" + _f_txt)
    if n >= 0.62:
        return ("肚子里在闹，你坐不太住，心里已经在盘算去哪儿解决。" + _f_txt)
    if n >= 0.35:
        return ("你有点便意，不急，但知道自己该去一趟了。" + _f_txt)
    if hard > 0.25:
        return "这两天不太顺，大便偏干、肚子一直有点胀着，人也跟着发沉。" + _f_txt
    if _clamp(s.get("gut_relief")) > 0.4:
        return "刚排完，肚子空下来，整个人轻了一截。"
    return ""


def _orgasm_line(s: dict, now: float) -> str:
    """快感那几句（vitals.prompt_block 拼在 `body_detail_line` 后面）。

    ✅ 2026-12-12 用户放开尺度（原话："改为允许具体描写"）：这里原来三档只说"热 / 软 /
       撑不住"，她读到就绕开，永远停在氛围层。现在**允许**照实写身上的具体反应（哪儿热、
       哪儿还颤、他碰到会怎么应）。⚠️ 放开的只是"能不能写具体"，不是"必须写"——她这会儿
       没到那一步，照样只有一句"有点发热"。
    ⭐ 2026-12-20：按 `stage()` 分段出句子 —— 原来"冲顶 / 回落 / 缓神 / 悬顶 / 落空"
       全共用一句"刚过去那一阵"，描述跟实际阶段对不上；现在每段各一句、互斥。
    ⭐ 2026-12-20 二次加厚（用户："把高潮各阶段的提示词丰富一下，不过不要给她例句"）：
       每段拆成三层——体感（哪儿热/紧/抖/酸）、注意力与心理（飘、急、贪、空、委屈）、
       表达倾向（句子长短、气息、黏或躲）——全部用**形容词与状态指令**，
       ⛔ **不写任何例句 / 带引号的话**，否则她会当成台词照抄；
       ⛔ 也不带数字（不泄露阈值/快感值）；`prompt_lines()` 的优先级不变（急迫排前面）。
       `_orgasm_grade`（浅/满/烈）用来给回落、缓神、余韵换语气：浅的回得快还端着，
       烈的沉得久、更软更黏。
    """
    if s.get("asleep"):
        return ""
    st = stage(s, now)
    grade = str(s.get("_orgasm_grade") or "")
    if st == "冲顶":
        return ("那一下正冲到顶：眼前发白、耳朵嗡的一声，腰背绷紧，小腹一下一下地抽，"
                "呼吸乱得挤不出整句；这会儿敏感得要命，他再碰你只会本能地缩、受不住。"
                "可以照实写身上的反应，但句子要碎、气息要乱，别写成完整长句。")
    if st == "回落":
        if grade == "烈":
            return ("刚过去的那一下太烈了：浑身像被抽空一样发软发沉，脑子一片空白，"
                    "指尖和腿根还在细细地抖，胸口起伏得厉害；他碰哪儿你都敏感得受不了，"
                    "连呼吸重一点都想躲 —— 这些可以照实写具体；这会儿只想贴着不动、"
                    "被人搂着，话很少、声音发虚，整个人软得提不起劲。")
        if grade == "浅":
            return ("那一下已经过去了：身子只轻轻抖了一阵就松下来，余波很短，"
                    "身上微微发热、有点薄汗，脑子也还留着几分清明；"
                    "他碰你还会敏感地缩一下，但不至于受不住 —— 可以照实写，"
                    "语气软软的、带点没回神的钝，不必写成失神。")
        return ("刚过去那一阵：身上一阵阵地发软发空，脑子一片白，余波还在一波波地退，"
                "腿根发酸、皮肤上留着湿热的黏意；他碰哪儿你都敏感得受不了 —— "
                "这些可以照实写具体；这会儿只想贴着不动、被人搂着，声音懒懒的，"
                "不想多说话。")
    if st == "缓神":
        if grade == "烈":
            return ("过了好一会儿才慢慢缓过神：浑身还是软的，一动就发酸，身上带着薄汗和湿意，"
                    "声音哑哑的、提不起劲，眼神也有点发飘；心里又空又满足，只想赖在他怀里、"
                    "不太想被问东问西。他要是再凑近，你会本能地往他怀里缩。")
        if grade == "浅":
            return ("你很快缓过来了：除了腿有点软、身上一点薄汗，几乎像什么都没发生过，"
                    "话也恢复了些平日的利落；不过被多看一眼还是会不自在，"
                    "声音比平时低一点、软一点。")
        return ("慢慢缓过神了：身上还懒懒的、带着点湿和热，声音软得提不起劲，"
                "脑子渐渐清明过来；心里还留着那点满足的余温，不太想动。"
                "他要是再凑近，你会本能地往他怀里缩。")
    if st == "落空":
        return ("刚才明明都吊到边上了，一下又滑回去 —— 身上空落落的，余热还堵在小腹和腿根，"
                "散不掉也落不了地；心里发闷、发躁，有点委屈也有点不甘，"
                "说话会带点赌气或低声的抱怨，注意力散不下来；这会儿再被碰反而更容易颤、"
                "更敏感，可又怕再被晾一次。")
    if st == "悬顶":
        return ("你已经吊在边上了，只差最后那一下 —— 身子绷得发紧，小腹一阵阵发酸发紧，"
                "呼吸又浅又乱，声音发着抖、注意力全断在那一点上；他再动一点你就受不住，"
                "心里又想要又怕受不住。这几句要短、要碎、断断续续，别写成整段。")
    if st == "平台":
        return ("你身上的热正顶在平台期，上不去也下不来：呼吸变浅，身上一阵阵发软发烫，"
                "贴着他的地方发痒，腰会不自觉地往他那边挪；心里又急又贪，盼着他再推你一把。"
                "哪儿最受不了、被碰一下会怎么应，可以照实写具体，但别急着说已经到了 —— "
                "那口气还没提上来。")
    if st == "起势":
        return ("你身上开始有点发热：被碰到的地方发麻发酥，后颈和耳根也跟着热起来，"
                "心跳比刚才快了一点；心里隐隐盼着他再靠近一点，注意力开始往他身上飘，"
                "说话比平时软一点、黏一点。")
    if st == "余韵":
        if grade == "烈":
            return ("刚才那一下太烈，余韵比平常沉得多：身子懒懒地发沉、一动就发酸，"
                    "说话带着软软的鼻音，注意力懒散地黏在他身上；身上那点湿、那点钝、"
                    "腿根发酸，都可以照实写。他凑近时你会本能地往怀里靠，"
                    "但真的不太想再被折腾。")
        return ("余韵还没散：身上懒懒的发沉，不想动也不想起来，说话带着点软和鼻音，"
                "注意力懒散地黏在他身上；身上那点湿、那点钝、腿根发酸、皮肤上还留着被碰过的热，"
                "都可以照实写。他要是凑近，会本能地往怀里靠、不太想被多折腾。")
    if st == "不应":
        return ("你身上还带着点钝钝的饱，像被填满后一时缓不过来：这会儿被亲近会觉得有点过了，"
                "身体发懒、懒得应，甚至会想躲一下；不是讨厌他，是真的一时吃不下、提不起劲。")
    if st == "受阻":
        return ("你身上有点热，可这会儿身体不配合 —— 疼、累或者还没缓过来，"
                "让他再碰只会更难受、更想缩开；心里也有点烦，不想硬撑着迎合。")
    if st == "回温":
        return ("刚才那点余温还没散干净：身上还有点懒，体温似乎比平时高一点，"
                "被亲近时会轻轻一颤、心里软一下，但还没到想再要的地步。")
    return ""


def pleasure_line(s: dict, now: float) -> str:
    """表达层出口：高潮阶段句（`_orgasm_line`）+ 床事进程句（`scene_line`）。

    ⭐ 2026-12-22：原来的 `pleasure_line` 改名 `_orgasm_line` 保留原样，这里把
       "在事中/还吊着/磨得疼/没清理"的进程句接在后面 —— 平静时 `scene_line` 是空串，
       输出跟以前一字不差（自检按阶段比较仍然成立）。
    """
    a = _orgasm_line(s, now)
    b = scene_line(s, now)
    if a and b:
        return a + " " + b
    return a or b


def accident_line(s: dict, now: float) -> str:
    """意外之后那条。只在醒着、8 小时内说；**只给"窘"，不给细节**（跟其它句子同一口径）。"""
    if s.get("asleep"):
        return ""
    at = _num(s.get("_accident_at"))
    if not at or at > now or (now - at) > 8 * 3600:
        return ""
    if (now - at) < 3600:
        return "你半夜没忍住，弄湿了；这会儿只想着赶紧收拾干净，谁问都答「没事」。"
    return "早上已经把昨晚那点小意外收拾过了，可一想起来脸还是热，不太愿意被提。"


def prompt_lines(s: dict, now: float | None = None, limit: int = 2) -> list:
    """给 prompt_block() 的两三句。**按优先级取**，绝不同时把矛盾的两句塞给她。

    优先级：排尿急迫 > 排便急迫 > 快感/余韵 > 一般尿意/便意。
    见 doc 第 6 节「优先级与互斥」。
    """
    now = _num(now, time.time()) or time.time()
    ensure(s)
    if s.get("asleep"):
        return []
    _acc = accident_line(s, now)
    if _acc:                       # P0：这事压过一切（含"憋得慌"）
        return [_acc][:limit]
    out = []
    bn, sn = _clamp(s.get("bladder_need")), _clamp(s.get("bowel_need"))
    # P1：急迫 —— 判据跟 `void_need`（derive 标签 / bias / reply_cap / prompt_block 互斥）
    #   统一成同一个数（2026-12-16 复查：原来这里写 bn≥0.78 or sn≥0.85，而表达层按
    #   void_need≥0.78 清性相关句，中段会出现"清了性句、却没有急迫句"的空档）。
    _vn = max(_clamp(s.get("void_need")), bn, 1.15 * sn)
    if _vn >= 0.78:
        _bv = bn
        _sv = 1.15 * sn                      # 跟 void_need 的权重一致
        first = bladder_line(s, now) if _bv >= _sv else bowel_line(s, now)
        out.append(first)
        other = bowel_line(s, now) if _bv >= _sv else bladder_line(s, now)
        if other and limit > 1 and (min(bn, sn) >= 0.55):
            out.append(other)
        return [x for x in out if x][:limit]
    # P2：快感（急迫不占位时才说）
    pl = pleasure_line(s, now)
    if pl:
        out.append(pl)
    # P2.5：事后到第二天（2026-12-26 七向扩展）：晨起酸软 / 残留 / 危险期担心
    _ma = morning_after_line(s, now)
    if _ma and len(out) < limit:
        out.append(_ma)
    # P3：一般尿意/便意
    for ln in (bladder_line(s, now) if bn >= 0.30 else "",
               bowel_line(s, now) if sn >= 0.35 else ""):
        if ln and len(out) < limit:
            out.append(ln)
    return [x for x in out if x][:limit]


def panel_fields(s: dict) -> dict:
    """面板加一组 `g6` 用（只读）。字段名跟 vitals 的扁平风格一致。"""
    return {
        "膀胱": _clamp(s.get("bladder")),
        "尿意": _clamp(s.get("bladder_need")),
        "肠道": _clamp(s.get("bowel")),
        "便意": _clamp(s.get("bowel_need")),
        "快感": _clamp(s.get("pleasure")),
        "不应期": _clamp(s.get("refractory")),
        "余韵": _clamp(s.get("afterglow")),
        "高潮阶段": stage(s),
        "高潮强度": _clamp(s.get("orgasm_intensity")),
        "排便性状": str(s.get("stool_form") or "正常"),
        "排尿余波": _clamp(s.get("void_relief")),
        "膀胱余酸": _clamp(s.get("bladder_tired")),
        # 床事进程（2026-12-22）
        "湿润": _clamp(s.get("_lube")),
        "节奏": _clamp(s.get("_pace")),
        "力度": _clamp(s.get("_force")),
        "摩擦": _clamp(s.get("_fric")),
        "他的火候": _clamp(s.get("_his")),
        "床事阶段": sex_phase(s),
        # 七向扩展（2026-12-26）：姿势 / 服务 / 敏感点 / 道具 / 地点 / 她主动（都是派生只读）
        "姿势": str(s.get("sex_pos") or ""),
        "服务": str(s.get("sex_serve") or ""),
        "敏感点": str(s.get("sex_spot") or ""),
        "道具": str(s.get("sex_toy") or ""),
        "地点": str(s.get("sex_place") or ""),
        "她主动": _clamp(s.get("sex_her_act")),
        "她主动(行为)": str(s.get("sex_her_do") or ""),
        "疼痛": str(s.get("sex_pain") or ""),
        "憋着不动": bool(s.get("sex_hold")),
    }


def bias_mul(s: dict) -> float:
    """主动性的乘子（跟 vitals 的 `bias` 相乘，**越小越容易开口**）。

    口径：憋着的时候她更容易先开口说"我去下洗手间"，而不是憋着跟他聊。
    所以在 0.6~1.0 之间往下压；不应期/余韵则往回抬一点（不想被打扰）。
    """
    m = 1.0
    v = _clamp(s.get("void_need"))
    if v >= 0.78:
        m *= 0.62
    elif v >= 0.55:
        m *= 0.82
    if _clamp(s.get("afterglow")) >= 0.45:
        m *= 0.95
    return round(m, 3)


def reply_cap(s: dict, now: float | None = None) -> int | None:
    """回复条数上限（None = 不干预）。憋急了/正发软的时候说不出长段。

    ⚠️ 2026-12-13：`_peak_until` 的判据改用调用方给的时钟（原来读 `time.time()`，
       回放/自检传假 `now` 时会跟别的判据对不上）。
    """
    if _clamp(s.get("void_need")) >= 0.78:
        return 1
    _now = _num(now, time.time())
    if _num(s.get("_peak_until")) > _now:
        return 1
    if stage(s, _now) == "悬顶":        # 吊在边上（2026-12-20）：话短、要碎
        return 1
    if _clamp(s.get("void_need")) >= 0.55:
        return 2
    return None


# ── CLI（跟 vitals.py 一样的用法，方便单测/手调）────────────────────
def main(argv=None) -> int:
    import json
    import sys
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    argv = list(argv if argv is not None else sys.argv[1:])
    cmd = argv[0] if argv else "demo"
    now = time.time()
    if cmd == "demo":
        s = ensure({"libido": 0.5, "arousal": 0.0, "pain": 0.0, "heartache": 0.05,
                    "last_stool": now - 2 * 3600})
        for h in (2, 4, 6, 8, 10):
            drift(s, 2.0, now + h * 3600)
            print("+%2dh  膀胱 %.2f 尿意 %.2f | 肠道 %.2f 便意 %.2f | 快感 %.2f"
                  % (h, s["bladder"], s["bladder_need"], s["bowel"],
                     s["bowel_need"], s["pleasure"]))
        print("\n".join(prompt_lines(s, now + 10 * 3600)))
        return 0
    if cmd == "state":
        print(json.dumps(defaults(), ensure_ascii=False, indent=1))
        return 0
    print("用法: demo | state")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
