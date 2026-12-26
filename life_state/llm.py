# -*- coding: utf-8 -*-
"""可选 LLM 钩子（默认未配置）。

`vitals.py` 只在配置 `vitals.llm_appraisal_enabled=true` 且词库没命中时，
才会尝试"问一次小模型这句话是什么态度"（兜底归因）。默认关闭 ⇒ 本模块不会被调用。

要启用，请在程序启动时注册后端：

    from life_state import llm

    def my_backend(messages, _models=None):
        # messages: [{"role": "user", "content": "..."}]
        # 返回 OpenAI 风格：{"message": {"content": "{\\"kind\\": \\"...\\", \\"weight\\": 0.6}"}}
        ...

    llm.set_backend(my_backend)
"""
from __future__ import annotations

_BACKEND = None


def set_backend(fn) -> None:
    """注册 LLM 后端；传 None 取消。fn(messages, _models=None) -> dict | None"""
    global _BACKEND
    _BACKEND = fn


def get_backend():
    return _BACKEND


def chat_completion(messages, _models=None, **kwargs):
    """兼容原 `agent.llm.chat_completion` 的最小签名。没注册后端时返回 None。"""
    fn = _BACKEND
    if fn is None:
        return None
    try:
        return fn(messages, _models=_models, **kwargs)
    except Exception:
        return None