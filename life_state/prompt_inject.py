# -*- coding: utf-8 -*-
"""提示词注入层（Life State → System Prompt）。

把 `life_state.vitals` 算出来的身体状态，按群相（QunXiang）原 prompt.py 的口径
结算成"只含形容词的提示词块"，并提供一轮完整结算 `run_turn()` 与拼装工具 `inject()`。

三块注入物（顺序 = 原 prompt.py 的落点顺序）：
  1. `wake_text`      —— 【刚睡醒】迷糊补一句（未读消息数 > 0 且仍在醒后迷糊窗口）
  2. `yesterday_text` —— 【昨天的身体】昨日日结（同一个醒来周期只给一次）
  3. `block`          —— `vitals.prompt_block()` 产出的生命状态块（只给形容词）
  4. `post_text`      —— 【想发点什么】`post_want > 0.45` 时的发动态冲动提示

一轮完整时序（对齐原 prompt.py 的锁内顺序）：

    with vitals.locked():
        vs = vitals.tick(text=text, who=who)      # 读 → 漂移 → 反应
        feed_self_vitals(...)                     # 她自己的话回填（可选）
        session["sent"] 逐条 react(who="her")      # 本轮她刚发的（可选）
        vs["reply_target"] = int(...)             # 本轮最多回几条
        block = vitals.prompt_block(vs)           # 只给形容词的提示词块
        vitals.save(vs)                           # 落盘（含 prompt_block 的限频记账）

用法：
    from life_state import prompt_inject as PI
    res = PI.run_turn("我喝了水", who="him")
    sys_prompt = PI.inject("你是小助手。\\n{{VITALS}}\\n请自然回应。", res)
"""
from __future__ import annotations

import datetime as _dt
import time

from . import vitals
from . import vitals_yesterday

__all__ = [
    "SELF_FEED_WINDOW_S",
    "POST_WANT_THRESHOLD",
    "POST_TEXT",
    "feed_self_vitals",
    "post_text_for",
    "wake_block",
    "run_turn",
    "build_sections",
    "inject",
]

#: 她自己的话回填进身体的时间窗（秒）。与原 prompt.py 一致：12 小时（跨一夜足够）。
#: 身体记账不该因为"两小时后才有人说话"就作废；太旧的只跳过、不推水位。
SELF_FEED_WINDOW_S = 12 * 3600

#: `post_want` 超过这个值就给一句【想发点什么】（原 prompt.py 阈值）。
POST_WANT_THRESHOLD = 0.45

#: 原 prompt.py 的原文，一字未改。
POST_TEXT = ("【想发点什么】你心里有点想发条朋友圈（说说自己这会儿的状态就行，一句话，别煽情）。"
             "想发就用 moments_publish；不想发就略过。")


def _now(now=None) -> float:
    try:
        return float(now if now is not None else time.time())
    except Exception:
        return float(time.time())


def _msg_text(m) -> str:
    if isinstance(m, dict):
        return str(m.get("text") or "").strip()
    return str(m or "").strip()


def _is_self(m) -> bool:
    if isinstance(m, dict):
        return bool(m.get("self"))
    return True


def _msg_ts(m, now: float) -> int:
    if isinstance(m, dict):
        try:
            ts = int(m.get("ts") or 0)
        except Exception:
            ts = 0
        if ts:
            return ts
    return int(now * 1000)


def feed_self_vitals(vs: dict, store=None, texts=None, chat_key: str = "",
                     now: float = None, limit: int = 20) -> int:
    """把她**自己刚说过的话**回填进身体（吃了 / 喝了 / 哭了…）。返回真正结算的条数。

    兼容三种输入（优先级：`texts` > `store`）：
      · `store`：有 `.recent(chat_key, limit=limit)` 方法、返回 `{"self":bool,"text":str,"ts":ms}`
        列表（YunXiang 风格消息库）；
      · `texts`：字符串列表（她自己刚说过的话；直接按 `now` 结算，不受首次水位限制）；
      · `texts`：消息 dict 列表（带 `self` / `text` / `ts`，按历史回填处理）。

    两条铁律（沿用原 prompt.py）：
      ① **水位 `_last_self_ts` 只随"结算过的"前进** —— 被时间窗挡掉的绝不推进，
         否则那条账就永远丢了；
      ② **第一次跑只对水位、不补历史**（针对带时间戳的历史消息）—— 否则一装上就把
         最近 20 条全喂进去，当场"连吃五顿饭"。
    另外：太旧（`now - ts/1000 > SELF_FEED_WINDOW_S`）不结算也不推水位；
    回填不许把 `_talk_at` / `last_msg` 往回拨（那是"刚才有人说话"的事实）。
    结算统一用 `vitals.react(vs, txt, now=ts/1000, who="her")`。
    """
    now = _now(now)
    # ── 1) 收集候选消息 ─────────────────────────────────────────────
    explicit_texts = False
    messages = []
    if texts is not None:
        if isinstance(texts, str):
            texts = [texts]
        tlist = list(texts or [])
        if tlist and isinstance(tlist[0], dict):
            messages = tlist                      # recent 风格消息列表
        else:
            explicit_texts = True
            messages = [{"self": True, "text": str(t or "").strip(),
                         "ts": int(now * 1000)} for t in tlist]
    elif store is not None:
        try:
            recent = store.recent(chat_key, limit=limit)
        except TypeError:
            try:
                recent = store.recent(chat_key, limit)
            except Exception:
                return 0
        except Exception:
            return 0
        messages = list(recent or [])
    else:
        return 0
    if not messages:
        return 0

    # ── 2) 显式字符串列表：直接结算（她就是"刚说的"，没有历史水位问题）──
    if explicit_texts:
        applied = 0
        _talk_keep = float(vs.get("_talk_at") or 0)
        _msg_keep = float(vs.get("last_msg") or 0)
        for m in messages:
            txt = _msg_text(m)
            if not txt or txt.startswith("["):
                continue
            try:
                vitals.react(vs, txt, now=now, who="her")
                applied += 1
            except Exception:
                continue
        if _talk_keep and float(vs.get("_talk_at") or 0) < _talk_keep:
            vs["_talk_at"] = _talk_keep
        if _msg_keep and float(vs.get("last_msg") or 0) < _msg_keep:
            vs["last_msg"] = _msg_keep
        try:
            ts_ms = int(now * 1000)
            if ts_ms > int(vs.get("_last_self_ts") or 0):
                vs["_last_self_ts"] = ts_ms
        except Exception:
            pass
        return applied

    # ── 3) 历史消息（store.recent / recent 消息列表）：保留原两条铁律 ──
    mark = float(vs.get("_last_self_ts") or 0)
    if not mark:
        # 首次：只把水位对到最新一条自己说的话，不回溯结算
        seed = max((_msg_ts(m, now) for m in messages if _is_self(m)), default=0)
        if seed:
            vs["_last_self_ts"] = seed
        return 0
    applied, newest = 0, mark
    _talk_keep = float(vs.get("_talk_at") or 0)
    _msg_keep = float(vs.get("last_msg") or 0)
    for m in messages:
        if not _is_self(m):
            continue
        ts = _msg_ts(m, now)
        if ts <= mark:
            continue
        txt = _msg_text(m)
        if not txt or txt.startswith("["):
            continue
        if (now - ts / 1000.0) > SELF_FEED_WINDOW_S:
            continue                       # 太旧：不结算，也**不推水位**（见铁律①）
        try:
            vitals.react(vs, txt, now=ts / 1000.0, who="her")
            applied += 1
            newest = max(newest, ts)
        except Exception:
            continue
    # 回填是"补账"，不许把"刚才有人说话"这件事往回拨（否则她会被判成几小时没人理）
    if _talk_keep and float(vs.get("_talk_at") or 0) < _talk_keep:
        vs["_talk_at"] = _talk_keep
    if _msg_keep and float(vs.get("last_msg") or 0) < _msg_keep:
        vs["last_msg"] = _msg_keep
    if newest > mark:
        vs["_last_self_ts"] = newest
    return applied


def post_text_for(vs: dict) -> str:
    """`post_want > 0.45` 时返回原 prompt.py 的【想发点什么】提示，否则空串。"""
    try:
        if float((vs or {}).get("post_want") or 0) > POST_WANT_THRESHOLD:
            return POST_TEXT
    except Exception:
        pass
    return ""


def wake_block(vs: dict, session=None, unread: int = 0, now: float = None,
               include_yesterday: bool = True):
    """刚睡醒提示 + 昨日日结。返回 `(wake_text, yesterday_text)` 二元组。

    判定对齐原 prompt.py：
      · `wake_text`：`not asleep` 且 `groggy_until > now`（仍在醒后迷糊窗口）且 `unread > 0`
        → 原文照搬的【刚睡醒】提示（含未读 `%d` 条数）；否则空串。
      · `yesterday_text`：同样在醒后迷糊窗口内，且（`session` 为 None 或
        `session["wake_vitals_day"] != 今天`）→ `vitals_yesterday.summary()`；
        若本次真的给了 yesterday 文本会写回 `session["wake_vitals_day"] = 今天`
        （同一个醒来周期只给一次）；没有昨日数据时返回空串、不占位。
      · `session=None` 时无状态：每次都按窗口判断，并可给 yesterday。
    """
    now = _now(now)
    wake_text = ""
    yesterday_text = ""
    try:
        wake = float((vs or {}).get("groggy_until") or 0)
        if (not (vs or {}).get("asleep")) and wake and now < wake:
            try:
                n = int(unread or 0)
            except Exception:
                n = 0
            if n:
                wake_text = ("【刚睡醒】你刚睡醒，脑子还有点沉；他刚才发了 %d 条消息你才看到，"
                             "可以先迷糊地回一句（很短、带困意），不用一口气全答。" % n)
            if include_yesterday:
                try:
                    today = _dt.date.fromtimestamp(now).isoformat()
                    if not isinstance(session, dict) or session.get("wake_vitals_day") != today:
                        ytxt = vitals_yesterday.summary()
                        if ytxt:
                            yesterday_text = ytxt
                        if isinstance(session, dict):
                            session["wake_vitals_day"] = today
                except Exception:
                    pass
    except Exception:
        pass
    return wake_text, yesterday_text


def run_turn(text: str = "", who: str = "him", now: float = None,
             her_texts=None, store=None, chat_key: str = "", session: dict = None,
             unread: int = 0, include_wake: bool = True,
             include_yesterday: bool = True) -> dict:
    """一轮完整结算：tick → 回填她自己的话 → 派生 → prompt_block → save。

    返回 dict：
      state        —— 结算后的 vitals 状态 dict
      block        —— `vitals.prompt_block(vs)` 文本（可能为空串）
      post_text    —— `post_want > 0.45` 时的【想发点什么】原文，否则空串
      wake_text    —— 【刚睡醒】提示或空串
      yesterday_text —— 【昨天的身体】日结或空串
      reply_target —— int（本轮最多回几条，最少 1；缺省按原 prompt.py 取 2）
      sections     —— 非空文本按原 prompt.py 落点顺序排好：
                      [wake_text, yesterday_text, block, post_text]
    同时会写回 `session["reply_target"]` / `session["wake_vitals_day"]`（若传了 dict）。
    """
    _t = _now(now)
    with vitals.locked():
        vs = vitals.tick(now=_t, text=text, who=who)
        # 她自己的话也要算进身体（"饱了 吃撑了"是她吃了；跟他说的"我吃了"不是一回事）
        try:
            if her_texts is not None:
                feed_self_vitals(vs, texts=her_texts, now=_t)
            elif store is not None:
                feed_self_vitals(vs, store=store, chat_key=chat_key, now=_t)
            for _sm in (session or {}).get("sent") or []:
                _t2 = _msg_text(_sm)
                if _t2:
                    vitals.react(vs, _t2, now=_t, who="her")
        except Exception:
            pass
        # 本轮"最多发几条"由身体状态决定；缺省对齐原 prompt.py 的 `or 2`
        try:
            rt = int(vs.get("reply_target") or 2)
        except Exception:
            rt = 2
        if rt < 1:
            rt = 1
        vs["reply_target"] = rt
        try:
            if isinstance(session, dict):
                session["reply_target"] = rt
        except Exception:
            pass
        block = vitals.prompt_block(vs, _t)
        try:
            vitals.save(vs)
        except Exception:
            pass
        # 刚睡醒 / 昨日日结（同一醒来周期只给一次）
        wake_text, yesterday_text = ("", "")
        if include_wake or include_yesterday:
            try:
                wake_text, yesterday_text = wake_block(
                    vs, session=session, unread=unread, now=_t,
                    include_yesterday=include_yesterday)
            except Exception:
                wake_text, yesterday_text = "", ""
        if not include_wake:
            wake_text = ""
        if not include_yesterday:
            yesterday_text = ""
        post_text = post_text_for(vs)
        out = {
            "state": vs,
            "block": block or "",
            "post_text": post_text,
            "wake_text": wake_text or "",
            "yesterday_text": yesterday_text or "",
            "reply_target": rt,
        }
        out["sections"] = build_sections(out)
        return out


def build_sections(result: dict) -> list:
    """把一轮结果里的四段文本按原 prompt.py 落点顺序排好并过滤空串。

    顺序：wake_text（刚睡醒）→ yesterday_text（昨日日结）→ block（生命状态块）→ post_text（想发点什么）。
    兼容 result 为 dict，或直接传入四段文本的容器（只读 `wake_text/block/...` 键）。
    """
    if not isinstance(result, dict):
        return []
    order = ("wake_text", "yesterday_text", "block", "post_text")
    out = []
    for k in order:
        v = result.get(k)
        if isinstance(v, str) and v.strip():
            out.append(v)
    return out


def inject(system_prompt: str, block_or_sections, *, slot: str = "{{VITALS}}",
           mode: str = "auto") -> str:
    """把生命状态块拼进系统提示词。

    · `block_or_sections`：str（单个文本块）或 list/tuple（逐段拼接）或 dict（取 `sections`，
      没有则按 build_sections 顺序拼 wake/yesterday/block/post）。
    · 空块 ⇒ 原样返回 `system_prompt`（不动占位符）。
    · `mode="auto"`（默认）：`system_prompt` 里有 `slot` ⇒ 用文本替换占位符；
      没有 `slot` ⇒ 追加到末尾（前面空一行分隔）。
    · `mode="replace"`：只在有 slot 时替换；`mode="append"`：总是追加。
    · 幂等：目标文本已经出现在 `system_prompt` 里时不再重复拼接（有 slot 时照常替换）。
    """
    try:
        sp = str(system_prompt or "")
    except Exception:
        sp = ""
    # 归一化要注入的文本
    text = ""
    if isinstance(block_or_sections, str):
        text = block_or_sections
    elif isinstance(block_or_sections, dict):
        secs = block_or_sections.get("sections")
        if isinstance(secs, (list, tuple)):
            text = "\n\n".join([s for s in (str(x) for x in secs) if s.strip()])
        else:
            text = "\n\n".join(build_sections(block_or_sections))
    elif isinstance(block_or_sections, (list, tuple)):
        text = "\n\n".join([s for s in (str(x) for x in block_or_sections) if s.strip()])
    else:
        text = ""
    if not text.strip():
        return sp
    has_slot = bool(slot) and (slot in sp)
    md = (mode or "auto").lower()
    if has_slot and md in ("auto", "replace", "slot", "replace_slot"):
        return sp.replace(slot, text)
    if md in ("replace", "slot", "replace_slot"):
        return sp                        # 指定只替换但没有占位符 ⇒ 不动
    # 追加模式（auto 且无占位符 / append）
    if text.strip() in sp:
        return sp                        # 幂等：已经拼过就不再重复
    if not sp.strip():
        return text
    return sp.rstrip() + "\n\n" + text