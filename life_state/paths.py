# -*- coding: utf-8 -*-
"""数据目录解析 —— 全包唯一的数据落盘入口。

优先级：
  1. 环境变量 `LIFE_STATE_DATA`（绝对或相对路径都行，空串视作没设）
  2. 仓库根目录（`life_state/` 的上一级）下的 `data/`

所有数据文件（vitals.json / body.json / scars.json / lexicon_extra.json /
vitals_history/ / config.json ...）都必须走 `data_dir()` / `data_path()`，
不要在别的模块里再拼 `ROOT/data/...`。

测试或多实例部署时，只要在 import 之前设好环境变量即可隔离：
    LIFE_STATE_DATA=/tmp/my-state python -m life_state.vitals tick
"""
from __future__ import annotations

import os

_PKG_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(_PKG_DIR)


def data_dir() -> str:
    """返回当前生效的数据目录（不保证已存在）。"""
    d = (os.environ.get("LIFE_STATE_DATA") or "").strip()
    if d:
        return os.path.abspath(d)
    return os.path.join(REPO_ROOT, "data")


def data_path(*parts: str) -> str:
    """数据目录下某个文件/子目录的绝对路径。"""
    return os.path.join(data_dir(), *parts)


def ensure_data_dir() -> str:
    """确保数据目录存在并返回它。"""
    d = data_dir()
    try:
        os.makedirs(d, exist_ok=True)
    except Exception:
        pass
    return d