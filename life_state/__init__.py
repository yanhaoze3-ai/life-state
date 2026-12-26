# -*- coding: utf-8 -*-
"""生命状态引擎（Life State Engine）· 独立开源版

从群相（QunXiang）项目中分离出来的三件套：

  · 生理系统   —— `life_state.vitals`（生命状态主引擎）及身体子系统
                  （排泄/快感、身体部位感受、体格档案、情绪层、事件疤、昨日日结、身体视图）
  · 词库命中   —— `life_state.lexicon_ext`（外挂词表）+ `life_state.lexicon_cmd`（词库管理 CLI）
  · 提示词注入 —— `life_state.prompt_inject`（把状态结算成只含形容词的提示词块并拼进系统提示词）

本文件只放包元信息，不主动 import 子模块（避免 `import life_state` 就触发整套状态初始化）。
需要什么就 `from life_state import vitals` / `from life_state import prompt_inject`。
"""
__version__ = "0.1.0"
__all__ = ["__version__"]