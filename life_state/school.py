# -*- coding: utf-8 -*-
"""可选作息钩子（默认关闭）。

原版群相里这是"上课/闹钟/迟到/病假"的日程模块；独立开源版不携带任何个人课表，
所以默认是一个**完全关闭的空实现**：所有查询都返回"没有课/没有闹钟"。

`vitals.py` 会在这些位置调用它（全部包在 try/except 里，异常不影响身体结算）：
    next_alarm(now)                 -> 下一个起床闹钟（带 .timestamp() 的对象/时间戳）或 None
    alarm_at(now)                   -> 今天的闹钟时刻（带 .timestamp()）或 None
    tardy(now)                      -> {"min": 迟到分钟数, "arrive": "HH:MM"} 或 None
    tardy_mark(now)                 -> 记一笔迟到（幂等，一天一条）
    maybe_auto_leave(now, fever, pain) -> 生病自动请假（幂等）
    enabled()                       -> 是否启用日程
    at(now)                         -> {"school_day": bool, ...}

接入方（例如 DSH 插件 / 自己的作息系统）想启用时，可以替换这些函数，或直接改本模块。
"""
from __future__ import annotations


def enabled() -> bool:
    return False


def at(now=None) -> dict:
    return {"school_day": False}


def next_alarm(now=None):
    return None


def alarm_at(now=None):
    return None


def tardy(now=None):
    return None


def tardy_mark(now=None) -> None:
    pass


def maybe_auto_leave(now=None, fever: float = 0.0, pain: float = 0.0) -> None:
    pass