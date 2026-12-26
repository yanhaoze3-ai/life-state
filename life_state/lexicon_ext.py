# -*- coding: utf-8 -*-
"""外挂词表：不改源码就能给判定词表加词 / 删词。

═══ 为什么外挂，而不是直接改 `vitals.py` 里那几个大元组 ═══
  · 那些元组是手写的，一个引号少一半，整个程序起不来（而且是启动时静默失败）；
  · "加个词"是最常做的调整，每次都要动核心文件、每次都要备份；
  · 删掉 `data/lexicon_extra.json` 就回到出厂状态，回退成本是零 ——
    这跟"开关是文件"的口径一致（`data/self/INJECT`）。

═══ 数据长什么样 ═══
    {
      "schema": 1,
      "add":  {"w_mid": ["..."], "drink": ["..."]},   # 加到某个组/档位后面
      "drop": {"w_mid": ["咬"]}                       # 从某个组/档位里剔掉
    }
  · `add` 的键可以是**已存在**的组（w_mid / drink / praise…；2026-12-16 起还有如厕的 go_void / go_stool / go_generic …），也可以是**新组名**；
  · `drop` 只从"原始表 + add"里剔，不动源码；
  · 同一个词在 add 里重复写不会重复计（apply 时去重）。

═══ ⛔ 边界 ═══
  · 这里只影响**"命中不命中"**。反应多大在 `EVENTS`（`vitals.py`）和 `P`（`excretion_pleasure.py`），
    改这个 json 改不动那些 —— 想调强度别在这找。
  · 加进来的新词**不继承** `_EXCLUDE_NEAR` 那套误伤保护（例外表是按原词写的）。
    两个字以内的新词，自己想想会不会误伤（"咬"曾把"咬了一口"算成撩）。
  · mtime 缓存：文件一变，下一次判定就重建索引 —— **不用重启服务**。
"""
from __future__ import annotations

import json
import os
import time

from .paths import data_path

PATH = data_path("lexicon_extra.json")
SCHEMA = 1

#: 单条词最长多少字（超了基本是误粘了一整句）
MAX_WORD_LEN = 12
#: 一次加多少条就算"批量"（提示一下，防止误粘）
BULK_HINT = 20

_CACHE = {"mtime": None, "add": {}, "drop": {}, "at": 0.0}


def _empty() -> dict:
    return {"schema": SCHEMA, "add": {}, "drop": {}}


def ensure() -> dict:
    """文件不存在就写一份空的（幂等，不覆盖已有内容）。"""
    if not os.path.exists(PATH):
        save({}, {})
    return load()


def load(force: bool = False) -> tuple:
    """返回 (add, drop)。按 mtime 缓存 —— 热路径每句都会调，不能每次读盘。"""
    try:
        st = os.stat(PATH)
        key = (st.st_mtime, st.st_size)
    except Exception:
        key = None
    if not force and key is not None and _CACHE["mtime"] == key:
        return _CACHE["add"], _CACHE["drop"]
    add, drop = {}, {}
    if key is not None:
        try:
            with open(PATH, encoding="utf-8") as fh:
                d = json.load(fh)
            if isinstance(d, dict):
                for k in ("add", "drop"):
                    v = d.get(k)
                    if isinstance(v, dict):
                        for g, ws in v.items():
                            if not isinstance(ws, (list, tuple)):
                                continue
                            clean = [str(w).strip() for w in ws if str(w).strip()]
                            if clean:
                                (add if k == "add" else drop)[str(g)] = clean
        except Exception:
            add, drop = {}, {}          # 坏 JSON 等于没有外挂词表（别让程序起不来）
    _CACHE.update(mtime=key, add=add, drop=drop, at=time.time())
    return _CACHE["add"], _CACHE["drop"]


def save(add: dict, drop: dict) -> None:
    d = {"schema": SCHEMA,
         "add": {k: list(dict.fromkeys(v)) for k, v in (add or {}).items() if v},
         "drop": {k: list(dict.fromkeys(v)) for k, v in (drop or {}).items() if v}}
    try:
        os.makedirs(os.path.dirname(PATH), exist_ok=True)
        tmp = PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(d, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, PATH)
    except Exception:
        pass
    load(force=True)


# ── 合并 ───────────────────────────────────────────────────────────
def apply_groups(base: dict) -> dict:
    """把 add/drop 并到"组名 → 词序列"上。返回**新** dict（不改 base）。"""
    add, drop = load()
    out = {}
    for g, ws in base.items():
        drop_set = set(drop.get(g) or ())
        keeps = [w for w in ws if w not in drop_set]
        have = set(keeps)
        extra = [w for w in (add.get(g) or ()) if w not in have]
        out[g] = tuple(keeps + extra)
    for g, ws in add.items():                    # 全新组：base 里没有的
        if g not in out:
            out[g] = tuple(ws)
    return out


def apply_stim(base) -> tuple:
    """把 add/drop 并到 `STIM_RULES`（((档位, (词…)), …)）。返回**新**元组。"""
    add, drop = load()
    out = []
    seen = set()
    for key, ws in base:
        drop_set = set(drop.get(key) or ())
        keeps = [w for w in ws if w not in drop_set]
        have = set(keeps)
        extra = [w for w in (add.get(key) or ()) if w not in have]
        out.append((key, tuple(keeps + extra)))
        seen.add(key)
    for key, ws in add.items():                  # 新档位（一般用不到，留着以防）
        if key not in seen:
            out.append((key, tuple(ws)))
    return tuple(out)


def summary() -> dict:
    """给词库命令行 / 自检看的一眼账。"""
    add, drop = load()
    return {
        "path": PATH,
        "exists": os.path.exists(PATH),
        "add_groups": len(add),
        "add_words": sum(len(v) for v in add.values()),
        "drop_words": sum(len(v) for v in drop.values()),
        "add": add,
        "drop": drop,
    }