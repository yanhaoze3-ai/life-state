# -*- coding: utf-8 -*-
"""判定词库管理台：看 / 加 / 删 / 试，不用改源码。

数据落在 `data/lexicon_extra.json`（`life_state/lexicon_ext.py` 负责读它）：
    {"add": {"w_mid": ["…"]}, "drop": {"w_mid": ["咬"]}}
删掉这个文件就回到出厂词表，源码一个字节都不动。

覆盖三张表：
  · 快感刺激档位     `excretion_pleasure.STIM_RULES`  → w_explicit … w_hint（9 档）
  · 如厕             `excretion_pleasure.GO_GROUPS`   → go_void / go_stool / go_generic …
  · 其它判定组       `vitals._GROUPS_BASE`            → drink / meal / praise … pain_*

两条口径（很重要，别误解这个工具能干什么）：
  · 它只管**"这句话命不命中"**；命中之后反应多大在 `EVENTS` 和 `P` 表里，这里改不动；
  · 加进来的词**不继承** `_EXCLUDE_NEAR` 的误伤保护（那套例外是按原词写的）。
    两个字以内的词，自己想想会不会误伤 —— 例："咬"会把"咬了一口"算成撩。

用法：
    python -m life_state.lexicon_cmd                          → 菜单（交互终端）
    python -m life_state.lexicon_cmd ls                       → 看全部词表
    python -m life_state.lexicon_cmd add w_mid 词1 词2        → **先出清单，确认了才写**
    python -m life_state.lexicon_cmd add -y w_mid 词1 词2     → 直接写（脚本化用）
    python -m life_state.lexicon_cmd del w_mid 咬
    python -m life_state.lexicon_cmd try 咱们做点什么吧
    python -m life_state.lexicon_cmd stat 7                   → 近 7 天聊天命中率

加词前的清单（2026-12-11 用户："加词前先列出要加的词给我看"）会给出：
    #   词        近7天命中   原文（最多两条）
    1   搂着      3           搂着你的腰 ／ 搂着我睡
一张表就能看出这个词会不会在真实聊天里到处触发；两字以内、命中过多的会单独标 ⚠️。
**默认不写盘**：非交互环境（被别的程序调用）只预览；要写必须 y 或 -y。
"""
from __future__ import annotations

import glob
import json
import os
import sys
import time

from .paths import data_path

from . import excretion_pleasure as X      # noqa: E402
from . import lexicon_ext as LX            # noqa: E402
from . import vitals as V                  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stdin.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

#: 组名 → 人话。缺的用组名兜底（`pain_*` 那几组自带中文标签）
CN = {
    # ── 刺激档位（excretion_pleasure.STIM_RULES，顺序 = 由强到弱）──
    "w_explicit": "直白（插进去/抽插/射给你）",
    "w_strong": "已经在那件事里（别停/继续/快点）",
    "w_mouth": "口与舌（舔/含住/帮我口）",
    "w_mid": "明确的亲密动作（亲我/抱紧）",
    "w_undress": "脱与场景（脱掉/光着/床上等我）",
    "w_body": "身体与状态（揉胸/大腿根/湿透了）",
    "w_soft": "撩拨（耳边/贴着/坐我腿上）",
    "w_daily": "日常亲昵（抱抱/亲亲/贴贴）",
    "w_hint": "暗示与氛围（想你/陪我/看着我）",
    # ── 如厕（2026-12-16）：词住在 excretion_pleasure.GO_GROUPS 里 ──
    "go_void": "如厕·排尿（尿尿/小号/解小手）",
    "go_stool": "如厕·排便（大便/拉屎/大号）",
    "go_generic": "如厕·泛称（厕所/洗手间/去一趟）",
    "go_hold": "如厕·憋着（憋着/再忍忍/憋不住）",
    "go_plan": "如厕·计划（等下/待会儿/得去）",
    "go_done": "如厕·完成（去了/上完了/这就去）",
    "go_self": "如厕·自己解决（自己弄了…）",
    "go_done_void": "如厕·完成+排尿（尿完/尿好）",
    "go_done_stool": "如厕·完成+排便（拉完/拉好）",
    "go_neg": "如厕·否定（不去/不想去/没尿）",
    # ── 床事进程（2026-12-22）：词住在 excretion_pleasure.SEX_GROUPS 里 ──
    "sex_pen": "床事·进入（插进去/顶进来/整根）",
    "sex_fast": "床事·快/重/深（快点/用力/深一点）",
    "sex_slow": "床事·慢/轻/疼（慢点/轻点/太深了/疼）",
    "sex_his_edge": "床事·他快了（要射了/忍不住了）",
    "sex_his_done": "床事·他到了（射了/射给你/射在）",
    "sex_cum_in": "床事·内射（射进去/内射/射满）",
    "sex_care": "床事·事后清理（去洗/擦一下/清理）",
    "sex_cuddle": "床事·事后依偎（抱着/搂着/倒杯水）",
    # ── 床事七向扩展（2026-12-26）──
    "sex_pose_missionary": "床事·姿势·传教士（面对面/压在身下）",
    "sex_pose_doggy": "床事·姿势·后入（后入/从后面/趴着）",
    "sex_pose_ride": "床事·姿势·女上位（骑上来/坐上来）",
    "sex_pose_side": "床事·姿势·侧躺",
    "sex_pose_stand": "床事·姿势·站立（靠墙/扶着墙）",
    "sex_serve_her_mouth": "床事·她给他口（帮我口/含住我）",
    "sex_serve_her_hand": "床事·她用手（用手帮我/套弄）",
    "sex_serve_him_mouth": "床事·他给她口（我给你舔/舔你下面）",
    "sex_serve_him_hand": "床事·他用手（用手摸你/指交）",
    "sex_spot_nipple": "床事·敏感点·乳头（乳头/奶子）",
    "sex_spot_clit": "床事·敏感点·阴蒂",
    "sex_spot_pussy": "床事·敏感点·小穴",
    "sex_spot_neck": "床事·敏感点·耳颈（耳垂/脖子）",
    "sex_spot_waist": "床事·敏感点·腰（腰侧/小腹）",
    "sex_spot_thigh": "床事·敏感点·大腿（大腿根/腿根）",
    "sex_toy_vibe": "床事·道具·跳蛋/震动棒",
    "sex_toy_lube": "床事·道具·润滑液",
    "sex_toy_condom": "床事·道具·套（戴套/安全套）",
    "sex_her_act": "床事·她主动（想要你/操我/进来吧）",
    "sex_her_touch": "床事·她主动·贴近（我亲你/我摸你/贴上来）",
    "sex_her_mount": "床事·她主动·坐上去（我坐上去/我对准）",
    "sex_her_ride": "床事·她主动·自己动（我自己动/我扭腰）",
    "sex_her_self": "床事·她主动·摸自己（我自己摸/手伸下去）",
    "sex_her_serve_mouth": "床事·她主动·用嘴伺候（我帮你口/我含住）",
    "sex_her_serve_hand": "床事·她主动·用手伺候（我用手帮你/我握着）",
    "sex_place_bed": "床事·地点·床上（床上/被窝）",
    "sex_place_bath": "床事·地点·浴室（浴室/淋浴）",
    "sex_place_sofa": "床事·地点·沙发/客厅",
    "sex_place_kitchen": "床事·地点·厨房",
    "sex_place_car": "床事·地点·车里",
    "sex_place_out": "床事·地点·阳台/窗边（半开放）",
    "sex_place_desk": "床事·地点·书桌",
    "sex_pain_deep": "床事·疼·太深顶到",
    "sex_pain_cramp": "床事·疼·腿抽筋",
    "sex_pain_lowback": "床事·疼·腰酸",
    "sex_hold": "床事·他忍住不动（忍着/我不动/停住）",
    # ── vitals 的判定组 ──
    "drink": "喝水",
    "meal": "吃饭",
    "praise": "被夸",
    "scold": "被凶",
    "hug": "被抱",
    "intimate": "他给亲密",
    "intimate_her": "她给的亲密",
    "feed": "喂她",
    "sorry": "道歉",
    "threat": "威胁（关掉你）",
    "death": "死亡话题",
    "danger": "人身危险",
    "weapon": "武器",
    "violence": "暴力动作",
    "body": "身体部位",
    "kin": "家人",
    "goodnight": "晚安/去睡",
    "sleep_req": "让她睡",
    "hit_her": "挨打",
    "med": "吃药",
    "heat": "热敷",
    "rub": "揉/按",
    "pain_headache": "头疼",
    "pain_stomach": "胃疼/肚子疼",
    "pain_throat": "嗓子疼",
    "pain_sore": "酸疼",
    "pain_injury": "磕碰扭伤",
    "pain_hit": "挨打后的疼",
}

STIM_KEYS = [k for k, _ in X._STIM_BASE]


def _cn(g: str) -> str:
    return CN.get(g, g)


def _line(ch="-", n=46):
    print(ch * n)


def base_words(group: str) -> list:
    """出厂词表里这一组有哪些词（拼错组名时用来提示）。"""
    if group in STIM_KEYS:
        for k, ws in X._STIM_BASE:
            if k == group:
                return list(ws)
    if group in X._GO_BASE:                     # 如厕各组（2026-12-16）
        return list(X._GO_BASE[group])
    if group in X._SEX_BASE:                    # 床事进程各组（2026-12-22）
        return list(X._SEX_BASE[group])
    return list(V._GROUPS_BASE.get(group) or ())


def all_groups() -> list:
    """菜单里能选的组：刺激档位、如厕各组、vitals 各组，外加用户自己新建的组。"""
    out = list(STIM_KEYS)
    for g in X._GO_BASE:                        # 如厕紧跟档位：面板一打开就能看到（2026-12-16）
        if g not in out:
            out.append(g)
    for g in X._SEX_BASE:                       # 床事进程各组（2026-12-22）
        if g not in out:
            out.append(g)
    for g in V._GROUPS_BASE:
        if g not in out:
            out.append(g)
    try:
        add, _drop = LX.load(force=True)
        for g in add:                     # 自己新建的组（base 里没有）
            if g not in out:
                out.append(g)
    except Exception:
        pass
    return out


def _check_group(group: str) -> bool:
    if group in all_groups():
        return True
    print("没有这个组：%r" % group)
    near = [g for g in all_groups() if group in g or g in group]
    if near:
        print("  你是不是想写：" + "、".join(near[:5]))
    else:
        print("  可选组用 `ls` 看；空组名会新建一个（一般不用）")
    return False


def _pick_group(title: str = "改哪一类词？") -> str:
    """用**编号**选组。返回组名；直接回车 = 取消（返回空串）。

    ⚠️ 2026-12-11 用户拿着截图说"我看不懂"：原来是把 20 多个英文组名
       （w_strong、pain_stomach…）一行行挤出来让人自己敲。现在只列快感档位，
       其余输入 `all` 再看 —— 屏幕上永远不超过十几行。
    ⚠️ 2026-12-14：档位从 5 个涨到 9 个（新增直白/口舌/脱与场景/身体与状态），
       这里原来写死"1-5 是五个档位"、只列 `groups[:5]`，加档后会把新档位藏掉
       ⇒ 改成按 `STIM_KEYS` 实际个数列。
    """
    groups = all_groups()
    n = len(STIM_KEYS)
    print()
    print(title)
    print("下面 1-%d 是快感的 %d 个档位（越往下越轻）:" % (n, n))
    for i, g in enumerate(groups[:n], 1):
        print("  %d  %s" % (i, _cn(g)))
    print("  其它判定词（如厕 / 喝水 / 被夸 / 疼痛 …）输入 all 查看")
    while True:
        try:
            s = input("编号 > ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return ""
        if not s:
            return ""
        if s.lower() in ("all", "全部", "g", "*"):
            print()
            for i, g in enumerate(groups, 1):
                print("  %2d  %s" % (i, _cn(g)))
            print()
            continue
        if s.isdigit():
            n = int(s)
            if 1 <= n <= len(groups):
                return groups[n - 1]
            print("  只有 1-%d 号，输入 all 看看" % len(groups))
            continue
        if s in groups:
            return s
        print("  没有这个编号。想改别的类，输入 all 看全部")


# ── 动作 ───────────────────────────────────────────────────────────
def cmd_ls(group: str = "") -> None:
    add, drop = LX.load(force=True)
    groups = [group] if group else all_groups()
    for g in groups:
        if group and not _check_group(g):
            return
        words = base_words(g)
        extra = add.get(g) or []
        droped = drop.get(g) or []
        tag = ""
        if extra:
            tag += " [+外挂 %d]" % len(extra)
        if droped:
            tag += " [-剔除 %d]" % len(droped)
        _line()
        print("%-14s %s%s" % (g, _cn(g), tag))
        if words:
            print("  出厂：" + "、".join(words))
        if extra:
            print("  外挂：" + "、".join(extra))
        if droped:
            print("  剔除：" + "、".join(droped))


# ── 加词前的预检（2026-12-11 用户："加词前先列出要加的词给我看"）──────────
#   光列出来还不够：真正决定"该不该加"的是**这个词在真实聊天里会命中多少条**。
#   所以预览表里带一列"近 N 天命中"，并抽两条原文——加之前就能看出会不会满群乱触发。

_CORPUS = {"days": 0, "texts": []}


def _read_corpus(days: int = 7) -> list:
    """近 N 天**他**发的消息（不含她自己说的）。一次读盘，按天数缓存。"""
    key = max(1, int(days))
    if _CORPUS["days"] == key and _CORPUS["texts"]:
        return _CORPUS["texts"]
    since = time.time() - key * 86400
    texts = []
    mdir = data_path("messages")
    if not os.path.isdir(mdir):
        _CORPUS.update(days=key, texts=[])
        return []
    for p in glob.glob(os.path.join(mdir, "*.json")):
        try:
            with open(p, encoding="utf-8") as fh:
                d = json.load(fh)
        except Exception:
            continue
        for m in (d.get("messages") or []):
            if m.get("self"):
                continue
            if (m.get("ts") or 0) / 1000.0 < since:
                continue
            t = str(m.get("text") or "").strip()
            if t:
                texts.append(t)
    _CORPUS.update(days=key, texts=texts)
    return texts


def plan_add(group: str, words: list, days: int = 7) -> dict:
    """把"要加的这批词"分类：新增 / 重复 / 恢复 / 超长，并算出影响面。**不写盘**。"""
    add, drop = LX.load(force=True)
    base = set(base_words(group))
    cur = set(add.get(group) or ())
    dropped = set(drop.get(group) or ())
    new, dup, long_, restored, rep = [], [], [], [], []
    seen = set()
    for w in words:
        w = str(w).strip()
        if not w:
            continue
        if w in seen:
            rep.append(w)
            continue
        seen.add(w)
        if len(w) > LX.MAX_WORD_LEN:
            long_.append(w)
        elif w in dropped:
            restored.append(w)
        elif w in base or w in cur:
            dup.append(w)
        else:
            new.append(w)
    corpus = _read_corpus(days) if new else []
    rows = []
    for w in new:
        hits = [t for t in corpus if w in t]
        rows.append((w, hits[:3], len(hits)))
    return {"new": new, "dup": dup, "long": long_, "restored": restored,
            "rep": rep, "rows": rows, "days": days}


def show_plan(group: str, p: dict) -> None:
    """把预检结果摆出来。这是加词前唯一的'刹车'，所以宁可啰嗦一点。

    ⚠️ 2026-12-11 重排：原来是一张三列对齐的表，但中文/英文宽度不一样，
       在 cmd 窗口里必然歪（用户截图："我看不懂"）。改成一词一段，只靠缩进分层。
    """
    print()
    _line("=")
    print("准备加进：%s（%s）" % (_cn(group), group))
    _line("=")
    if p["rows"]:
        for i, (w, ex, n) in enumerate(p["rows"], 1):
            print("  %d) %s" % (i, w))
            if n == 0:
                print("     近 %d 天聊天里：一次都没出现" % p["days"])
            else:
                print("     近 %d 天聊天里：出现过 %d 条" % (p["days"], n))
                for x in ex:
                    print("       「%s」" % x.replace("\n", " ")[:24])
    for label, ws in (("本来就有（不会重复加）", p["dup"]),
                      ("这行写了两次", p["rep"]),
                      ("太长，不收（超过 %d 字）" % LX.MAX_WORD_LEN, p["long"]),
                      ("之前被你删过，这次放回来", p["restored"])):
        if ws:
            print("  · %s：%s" % (label, "、".join(ws)))

    warn = []
    short = [w for w in p["new"] if len(w) <= 2]
    if short:
        warn.append("%s 只有一两个字，容易被别的说法带进来（例：搂着被子）" % "、".join(short))
    wide = [(w, n) for w, _ex, n in p["rows"] if n >= 20]
    if wide:
        warn.append("%s 命中偏多，可能范围太宽"
                    % "、".join("%s（%d 条）" % (w, n) for w, n in wide))
    if warn:
        print()
        print("要注意：")
        for x in warn:
            print("  · " + x)
    _line()
    total = len(p["new"]) + len(p["restored"])
    if total:
        print("合计：新增 %d 条%s" % (len(p["new"]),
                                 ("，放回 %d 条" % len(p["restored"])) if p["restored"] else ""))
    else:
        print("没有可写的（全被跳过或拒收了）")


def _apply_plan(group: str, p: dict) -> tuple:
    """按预检结果真正落盘。返回 (added, restored)。"""
    add, drop = LX.load(force=True)
    cur = add.setdefault(group, [])
    for w in p["restored"]:
        if w in (drop.get(group) or []):
            drop[group].remove(w)
            if not drop[group]:
                drop.pop(group, None)
    for w in p["new"]:
        cur.append(w)
    if not add.get(group):
        add.pop(group, None)
    LX.save(add, drop)
    V.refresh_lexicon(force=True)
    return p["new"], p["restored"]


def cmd_add(group: str, words: list, yes: bool = False) -> int:
    """加词。默认**先预览、等确认**；`yes=True` 才直接写（脚本化用）。"""
    if not _check_group(group):
        return 1
    words = [w.strip() for w in words if w and w.strip()]
    if not words:
        print("没给词。用法：add 组名 词1 词2（或 add -y 组名 词…）")
        return 1
    p = plan_add(group, words)
    show_plan(group, p)
    if not (p["new"] or p["restored"]):
        return 1

    if not yes:
        if not sys.stdin.isatty():
            # 非交互（被别的程序调）：只预览，不落盘 —— 免得"跑个脚本结果把词写进去了"
            print()
            print("（非交互环境，只预览不写入；确认无误后加 -y 再跑一次）")
            return 0
        try:
            ans = input("确认写入？[y=写 / 其他=取消] > ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            # ⚠️ 重定向 / 被别的程序调时 isatty() 未必准（Git Bash 下 `</dev/null`
            #    也报 True），所以真正的保险是这里：**没读到确认就不写**。
            print()
            print("（没收到确认，未写入）")
            return 0
        if ans not in ("y", "yes", "是", "好", "写"):
            print("已取消，什么都没写。")
            return 0

    added, restored = _apply_plan(group, p)
    if added:
        print("✅ 已加进 %s（%s）：%s" % (group, _cn(group), "、".join(added)))
        print("   立刻生效（不用重启服务）。验证一句：try 你说的话")
        if len(added) >= LX.BULK_HINT:
            print("   ⚠️ 一次加了 %d 条，确认不是误粘了一整段" % len(added))
    if restored:
        print("✅ 已把 %s 从剔除名单放回 %s（恢复出厂词，立刻生效）"
              % ("、".join(restored), group))
    return 0


def cmd_del(group: str, words: list) -> int:
    if not _check_group(group):
        return 1
    words = [w.strip() for w in words if w and w.strip()]
    if not words:
        print("没给词。用法：del 组名 词")
        return 1
    add, drop = LX.load(force=True)
    gone, notfound = [], []
    for w in words:
        if w in (add.get(group) or []):
            add[group].remove(w)
            if not add[group]:
                add.pop(group, None)
            gone.append(w)
        elif w in base_words(group):
            drop.setdefault(group, [])
            if w not in drop[group]:
                drop[group].append(w)
            gone.append(w)
        else:
            notfound.append(w)
    LX.save(add, drop)
    V.refresh_lexicon(force=True)
    if gone:
        print("✅ 已从 %s 剔掉：%s（立刻生效）" % (group, "、".join(gone)))
    if notfound:
        print("⚠️ 这个词在这一组里本来就没有：%s（用 `ls %s` 看现有词）"
              % ("、".join(notfound), group))
    return 0 if gone else 1


# ── 如厕（2026-12-16）：词住在 excretion_pleasure.GO_GROUPS 里，不在 stim / vitals 两张表 ──
GO_KEYS = list(X._GO_BASE.keys())


def go_hits(text: str) -> list:
    """一句话命中了哪些如厕词（按 `GO_KEYS` 顺序，一个组一条）。"""
    t = str(text or "")
    g = X.go_groups()
    out = []
    for k in GO_KEYS:
        got = [w for w in (g.get(k) or ()) if w and w in t]
        if got:
            out.append({"key": k, "short": _cn(k).split("（")[0], "hits": got})
    return out


def try_go(text: str) -> dict:
    """试一句「上厕所」类的话：命中哪些如厕词 + 真跑一遍会怎样。

    ⛔ 在 `X.defaults()` 的**拷贝**上跑 `X.react(who="her")`，不碰真实状态；
       预置成「膀胱 0.70 / 肠道 0.65、两样都过了冷却」—— 不然冷却/量不足会把一次
       正常的"去了"误报成"没反应"。
    """
    raw = str(text or "")
    hits = go_hits(raw)
    out = {"hits": hits, "effect": "none", "label": ""}
    if not hits:
        return out
    if X._negated(raw):
        out.update(effect="negated", label="被否定了（这句不算去，膀胱/肠道不动）")
        return out
    try:
        now = time.time()
        s = X.defaults()
        X.ensure(s)
        s["asleep"] = False
        s["bladder"] = 0.70
        s["bowel"] = 0.65
        s["_void_at"] = s["last_void"] = now - 4 * 3600.0
        s["_stool_at"] = s["last_stool"] = now - 8 * 3600.0
        hold0 = float(s.get("hold_strain") or 0.0)
        X.react(s, raw, now, who="her")
        did_void = abs(float(s.get("last_void") or 0.0) - now) < 1e-6
        did_stool = abs(float(s.get("last_stool") or 0.0) - now) < 1e-6
        if abs(float(s.get("_self_at") or 0.0) - now) < 1e-6:
            out.update(effect="self", label="按「自己解决」结算")
        elif abs(float(s.get("_plan_go_at") or 0.0) - now) < 1e-6:
            out.update(effect="plan",
                       label="只记成计划（这一句还没结算，下一句说去了才排）")
        elif did_void and did_stool:
            out.update(effect="both", label="排尿 + 排便都结算了")
        elif did_void:
            out.update(effect="void", label="结算了排尿（膀胱清掉大部分）")
        elif did_stool:
            out.update(effect="stool", label="结算了排便（肠道清掉大部分）")
        elif float(s.get("hold_strain") or 0.0) > hold0 + 1e-6:
            out.update(effect="hold", label="只记了「憋着」（绷紧 +0.15，没排）")
        else:
            out.update(effect="none", label="词命中了，但没触发动作（被否定/条件挡了）")
    except Exception as e:  # noqa: BLE001
        out.update(effect="error", label="模拟失败：%s: %s" % (type(e).__name__, e))
    return out


def sex_hits(text: str) -> list:
    """一句话命中了哪些床事进程词（2026-12-22，按 `_SEX_BASE` 顺序，一组一条）。"""
    t = str(text or "")
    g = X.sex_groups()
    out = []
    for k in X._SEX_BASE:
        got = [w for w in (g.get(k) or ()) if w and w in t]
        if got:
            out.append({"key": k, "short": _cn(k).split("（")[0], "hits": got})
    return out


def try_sex(text: str) -> dict:
    """试一句床事类的话：命中哪些组 + 会不会踩到否定（只是看词，不模拟整场）。"""
    raw = str(text or "")
    hits = sex_hits(raw)
    out = {"hits": hits, "negated": bool(hits) and any(n in raw for n in X._SEX_NEG)}
    return out


def cmd_try(text: str) -> None:
    raw = str(text or "").strip()
    if not raw:
        print("给一句话：try 咱们做点什么吧")
        return
    t = V._norm(raw)
    _line("═")
    print("试：" + raw)
    _line()

    # ① 刺激档位（决定快感进多少）
    hit = None
    for key, ws in X.stim_rules():
        got = [w for w in ws if w in t]
        if got:
            hit = (key, got)
            break
    if hit:
        key, got = hit
        amt = float(X.P.get(key) or 0.0)
        try:
            v = V.load()
            gate = X.gain_gate(dict(v, asleep=False))     # 按她现在的身体，但假装醒着
            mul = X._stim_mul(time.time())
            real = amt * mul * gate
            note = "醒着时的进账 ≈ %.3f（档位 %.2f × 时段 %.2f × 闸门 %.2f）" % (
                real, amt, mul, gate)
            if v.get("asleep"):
                note += "　⚠️ 她现在睡着，真实进账是 0"
        except Exception:
            note = "档位量 %.2f（闸门没算出来）" % amt
        print("【刺激档位】%s（%s）" % (key, _cn(key)))
        print("   命中：" + "、".join(got))
        print("   " + note)
    else:
        cool = [w for w in X.STIM_COOL if w in t]
        if cool:
            print("【刺激档位】降温（命中 %s，快感 ×%.2f）"
                  % ("、".join(cool), X.P["w_cool"]))
        else:
            print("【刺激档位】没命中（这句话不会加/减快感）")

    # ② vitals 各判定组
    sc = V._Scan(t)
    live, eaten = [], []
    for g, ws in V._GROUPS.items():
        got = [w for w in ws if w in t]
        if not got:
            continue
        (live if sc.has(g) else eaten).append((g, got))
    _line()
    if live:
        print("【判定成立】")
        for g, got in live:
            print("   %-14s %s ← %s" % (g, _cn(g), "、".join(got)))
    if eaten:
        print("【被否定 / 例外吃掉】（词在句子里，但不算）")
        for g, got in eaten:
            print("   %-14s %s ← %s" % (g, _cn(g), "、".join(got)))
        print("   这一档是被 `_EXCLUDE_NEAR` / `_EXCLUDE_CLAUSE` 或前面的"
              "「不/没/别」挡掉的")
    if not live and not eaten:
        print("【判定成立】无（这句话没命中任何判定词）")

    # ③ 如厕（2026-12-16）：上面两张表都没有它 —— 词在 excretion_pleasure 里
    go = try_go(raw)
    if go["hits"]:
        _line()
        print("【如厕】" + go["label"])
        for it in go["hits"]:
            print("   %-14s %s ← %s" % (it["key"], _cn(it["key"]), "、".join(it["hits"])))

    # ④ 床事进程（2026-12-22）：词在 excretion_pleasure.SEX_GROUPS 里
    sex = try_sex(raw)
    if sex["hits"]:
        _line()
        print("【床事进程】" + ("被否定（这句不算）" if sex["negated"] else "命中（只表示认出这一步，结算看当时状态）"))
        for it in sex["hits"]:
            print("   %-14s %s ← %s" % (it["key"], _cn(it["key"]), "、".join(it["hits"])))


def cmd_stat(days: int = 7) -> None:
    """近 N 天他的消息里，刺激词表命中了多少（看覆盖够不够）。"""
    mdir = data_path("messages")
    if not os.path.isdir(mdir):
        print("没找到 data/messages/*.json（%s 不存在）" % mdir)
        return
    files = glob.glob(os.path.join(mdir, "*.json"))
    if not files:
        print("没找到 data/messages/*.json（%s 下没有 *.json）" % mdir)
        return
    since = time.time() - max(1, days) * 86400
    total, hit, by = 0, 0, {}
    for p in files:
        try:
            with open(p, encoding="utf-8") as fh:
                d = json.load(fh)
        except Exception:
            continue
        for m in (d.get("messages") or []):
            if m.get("self"):                       # 只看"他"说的
                continue
            ts = (m.get("ts") or 0) / 1000.0
            if ts < since:
                continue
            txt = str(m.get("text") or "")
            if not txt.strip():
                continue
            total += 1
            for key, ws in X.stim_rules():
                if any(w in txt for w in ws):
                    hit += 1
                    by[key] = by.get(key, 0) + 1
                    break
    if not total:
        print("近 %d 天没有他的消息（或 messages 目录是空的）" % days)
        return
    _line("═")
    print("近 %d 天：他的消息 %d 条，刺激词表命中 %d 条（%.1f%%）"
          % (days, total, hit, 100.0 * hit / total))
    if by:
        print("   明细：" + "　".join("%s %d" % (k, v) for k, v in
                                     sorted(by.items(), key=lambda x: -x[1])))
    print("   命中率低不等于词表有问题：大部分消息本来就是闲聊。")
    print("   想看漏了什么，用 `try 那句话` 逐句试。")


# ── 菜单 ───────────────────────────────────────────────────────────
MENU = """
==============================================
  判定词库
==============================================
  1  看词表
  2  加词
  3  删词
  4  试一句话
  5  看命中率
  6  词表存在哪
  0  退出
=============================================="""


def menu() -> int:
    if not sys.stdin.isatty():
        # 非交互环境（管道 / 被别的程序调用）不能卡在 input() 上
        print(MENU)
        print("（非交互环境：请直接使用子命令 ls / add / del / try / stat）")
        return 0
    LX.ensure()
    print(MENU)
    while True:
        try:
            c = input("\n输入数字，回车 > ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not c:
            continue
        if c in ("0", "q", "quit", "exit", "退出"):
            return 0
        if c == "1":
            g = _pick_group("看哪一类词？（直接回车 = 全部）")
            cmd_ls(g)
        elif c == "2":
            g = _pick_group("加进哪一类词？")
            if not g:
                continue
            try:
                ws = input("要加的词（空格隔开，可一次多个）> ").split()
            except (EOFError, KeyboardInterrupt):
                print()
                return 0
            if ws:
                cmd_add(g, ws)
            else:
                print("没输入词，什么都没做")
        elif c == "3":
            g = _pick_group("从哪一类里删？")
            if not g:
                continue
            cmd_ls(g)
            try:
                ws = input("要删的词（空格隔开）> ").split()
            except (EOFError, KeyboardInterrupt):
                print()
                return 0
            if ws:
                cmd_del(g, ws)
        elif c == "4":
            try:
                s = input("打一句你可能会说的话 > ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                return 0
            if s:
                cmd_try(s)
        elif c == "5":
            try:
                d = input("看近几天的聊天？（回车 = 7 天）> ").strip() or "7"
            except (EOFError, KeyboardInterrupt):
                print()
                return 0
            try:
                cmd_stat(int(d))
            except ValueError:
                print("给个数字，比如 7")
        elif c == "6":
            s = LX.summary()
            print()
            _line()
            print("文件：%s" % s["path"])
            print("现在用的是：" + ("外挂词表 + 出厂词表" if s["exists"] else "纯出厂词表"))
            print("外挂加了 %d 类 / %d 个词；剔掉了 %d 个词"
                  % (s["add_groups"], s["add_words"], s["drop_words"]))
            if s["add"]:
                for k, v in s["add"].items():
                    print("  加 · %s：%s" % (_cn(k), "、".join(v)))
            if s["drop"]:
                for k, v in s["drop"].items():
                    print("  剔 · %s：%s" % (_cn(k), "、".join(v)))
            print("（删掉这个文件就回到出厂词表）")
        else:
            print("没有这个选项，输入 0-6")


def main() -> int:
    a = sys.argv[1:]
    if not a:
        return menu()
    op = a[0].lower()
    if op in ("ls", "list", "看"):
        cmd_ls(a[1] if len(a) > 1 else "")
        return 0
    if op in ("add", "加"):
        rest = a[1:]
        yes = False
        if rest and rest[0] in ("-y", "--yes", "!", "-Y"):
            yes, rest = True, rest[1:]
        if len(rest) < 2:
            print("用法：add [-y] 组名 词1 [词2 …]")
            print("      不加 -y ⇒ 先出清单、等你确认才写；-y 直接写")
            return 1
        return cmd_add(rest[0], rest[1:], yes=yes)
    if op in ("del", "rm", "删"):
        if len(a) < 3:
            print("用法：del 组名 词1 [词2 …]")
            return 1
        return cmd_del(a[1], a[2:])
    if op in ("try", "test", "试"):
        cmd_try(" ".join(a[1:]))
        return 0
    if op in ("stat", "率"):
        try:
            cmd_stat(int(a[1]) if len(a) > 1 else 7)
        except ValueError:
            cmd_stat(7)
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
