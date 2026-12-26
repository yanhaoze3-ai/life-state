# -*- coding: utf-8 -*-
"""轻量配置 —— 只保留生理系统用到的几个开关。

配置来源：`<data_dir>/config.json`（可选；不存在就用默认值）。
支持深合并：只写你想覆盖的键即可。示例见 `data/config.example.json`。

用法（与原 `agent/config.py` 同签名，方便调用方不改）：
    from .config import get_config
    cfg = get_config() or {}
    vitals_cfg = cfg.get("vitals") or {}
"""
from __future__ import annotations

import json
import os

from .paths import data_path

_DEFAULTS = {
    "vitals": {
        # 总开关：False 时调用方（提示词注入层）可跳过整块生命状态
        "enabled": True,
        # 生物钟偏好（HH:MM）：只影响"什么时候开始犯困"与无闹钟时的醒点锚
        "sleep_start": "23:10",
        "sleep_end": "07:20",
        # LLM 情绪归因兜底（默认关；开启需自行注册 llm.chat_completion 后端）
        "llm_appraisal_enabled": False,
        "llm_appraisal_model": "",
    }
}

_CACHE = {"key": None, "cfg": None}


def _merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def get_config() -> dict:
    """读取配置（按 mtime 缓存，热更新）。永远返回 dict，不抛异常。"""
    fp = data_path("config.json")
    try:
        st = os.stat(fp)
        key = (st.st_mtime, st.st_size)
    except Exception:
        key = None
    if _CACHE["cfg"] is not None and _CACHE["key"] == key:
        return _CACHE["cfg"]
    over = {}
    if key is not None:
        try:
            with open(fp, encoding="utf-8") as fh:
                d = json.load(fh)
            if isinstance(d, dict):
                over = d
        except Exception:
            over = {}
    cfg = _merge(_DEFAULTS, over)
    _CACHE.update(key=key, cfg=cfg)
    return cfg


def vitals_config() -> dict:
    """`get_config()["vitals"]` 的快捷方式。"""
    return (get_config() or {}).get("vitals") or {}