# docs/spec —— 机器可读规范

本目录由 `tools/export_spec.py` 生成（纯标准库，只读 `life_state` 的默认值与常量，不写任何状态数据）：

```bash
# 在仓库根目录（含 life_state/ 包）运行
python tools/export_spec.py

# 分室/开发试跑：把包含完整 life_state 包的目录放到 LIFE_STATE_SRC
LIFE_STATE_SRC=./_check python tools/export_spec.py --out docs/spec
```

> 注：本目录文件已随仓库附带；如果改动了 `vitals.py` / `excretion_pleasure.py` 等源码的默认值、
> 词表或阈值，重新运行上面的命令即可刷新。**以源码为准**，JSON 是给AI 移植/校验用的快照。

## 产物清单

| 文件 | 内容 | 来源 |
| --- | --- | --- |
| `manifest.json` | 生成器信息、文件清单与统计（字段数/词表数/事件数/版本/跳过项） | 脚本汇总 |
| `state.schema.json` | JSON Schema（Draft 2020-12）：状态对象每个字段的类型与 `default` | `vitals._defaults()` + `excretion_pleasure.defaults()` |
| `defaults.json` | 完整默认状态：`{"vitals": {...}, "excretion_pleasure": {...}}` | 同上（excretion 130 键并入同一状态） |
| `lexicon_groups.json` | 出厂词表：`groups_base`（29 组 338 词）、`stim_rules`（9 档 135 词，有序=优先级）、`stim_cool`、`stim_safe`、`go_groups`（10 组 79 词）、`sex_groups`（44 组 400 词）、`pain_words` | `vitals._GROUPS_BASE`、`excretion_pleasure.STIM_RULES/GO_GROUPS/SEX_GROUPS` 等 |
| `events.json` | `vitals_events`（23 事件增量表）、`excretion_events`（19）、`pain_parts`（6 类疼痛半衰期/权重）、`pain_label`、`pain_quality`、`pain_ease`、`pain_neg`、`ease_label`、`ease_max` | `vitals.EVENTS/PAIN_*`、`excretion_pleasure.EVENTS` |
| `emotion.json` | `emotions`（32 种：名称/家族/是否负面/说明）、`blend_family`、`levels`（5 档）、`effects`（各情绪行为倾向） | `emotion.EMOTIONS/BLEND_FAMILY/LEVELS/EFFECTS` |
| `params.json` | `by_module`：`excretion_pleasure.P`（203 项）+ 各模块阈值/时间常量 + `prompt_inject` 常量（`SELF_FEED_WINDOW_S`、`POST_WANT_THRESHOLD`、`POST_TEXT`） | 各模块常量白名单（不可序列化项会列在 `manifest.json` 的 `skipped`） |

## 统计（生成时，见 `manifest.json`）

- `state.schema.json`：274 个属性（vitals 274 键；`excretion_pleasure.defaults()` 的 130 键与其合并后仍为 274）
- `defaults.json`：`vitals` 274 键，`excretion_pleasure` 130 键
- `lexicon_groups.json`：`groups_base` 29 组 / 338 词，`stim_rules` 9 档 / 135 词，
  `go_groups` 10 组 / 79 词，`sex_groups` 44 组 / 400 词
- `events.json`：`vitals_events` 23，`excretion_events` 19，`pain_parts` 6
- `emotion.json`：`emotions` 32，`levels` 5
- `params.json`：`P` 203 项；模块：body / body_sense / config / emotion / excretion_pleasure /
  lexicon_ext / life_bridge / prompt_inject / scar / vitals / vitals_yesterday

## 使用建议

- **移植 / 生成类型**：`state.schema.json` → TS 接口或校验器；`defaults.json` → 初始状态。
- **移植词库**：`lexicon_groups.json` 直接作为静态数据；`stim_rules` 必须保序。
- **对照参数**：`params.json` 的 `by_module` 键名与源码常量名一致，逐项搬运。
- **核对进度**：`manifest.json` 的统计数字用于检查有没有漏表/漏字段。
- 无法从 JSON 还原的**行为逻辑与中文文案**在 `life_state/*.py` 源码里，翻译/移植请以源码为准
  （文案逐字保留，见 `docs/PORTING_WITH_AI.md`）。