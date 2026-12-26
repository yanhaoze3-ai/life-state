# life-state · 生命状态引擎

> **一句话定位**：从群相（QunXiang）项目中独立拆分出来的「虚拟角色生命状态」三件套 ——
> **生理系统 + 词库命中 + 提示词注入**，纯标准库、零第三方依赖、跨平台、可单独运行。

它让一个聊天角色拥有会随时间漂移的身体与情绪：渴、饿、累、困、疼、经期、激素、情绪、
排泄与快感……这些数值每轮结算后变成**只含形容词**的提示词块，悄悄影响模型"此刻的语气与状态"，
而不是把一串数字丢给模型。

> ⚠️ 本仓库只包含生命状态引擎本身，**不包含**聊天 UI、微信接入、LLM 调用、课表/日程、记忆库等
> 原项目其它模块；也不含任何个人数据。详见文末「限制与边界」。

---

## 目录

- [快速开始](#快速开始)
- [最小接入示例](#最小接入示例)
- [模块一览（三件套）](#模块一览三件套)
- [配置](#配置)
- [数据文件](#数据文件)
- [词库管理 CLI](#词库管理-cli)
- [文档与规范](#文档与规范)
- [用 AI 移植成 DSH 插件 / 其它平台](#用-ai-移植成-dsh-插件--其它平台)
- [与原项目群相的关系](#与原项目群相的关系)
- [限制与边界](#限制与边界)

---

## 快速开始

要求：**Python 3.9+**，纯标准库，无需 `pip install`。

```bash
# 1) 首次结算（在仓库根目录执行；数据默认写到 ./data/）
python -m life_state.vitals tick

# 2) 看提示词块（只含形容词，可直接塞进系统提示词）
python -m life_state.vitals prompt

# 3) 词库管理
python -m life_state.lexicon_cmd ls
python -m life_state.lexicon_cmd try "咱们做点什么吧"

# 4) 跑示例（自动使用临时数据目录并在退出时清理，可重复运行）
python examples/basic_demo.py
python examples/inject_demo.py
```

更多命令：

```bash
python -m life_state.vitals state            # 看完整状态 JSON
python -m life_state.vitals react "抱抱你"    # 他的一句话 → 她的反应
python -m life_state.vitals react "我喝了水"   # 原口径：吃喝/疼痛只认 who="her"
python -m life_state.body_sense              # 看此刻身体各部位感受
python -m life_state.body                     # 看体格档案
python -m life_state.excretion_pleasure demo # 排泄/快感子系统演示
python -m life_state.vitals_yesterday        # 看昨日日结
python -m life_state.lexicon_cmd add -y drink 咕咚咕咚
python -m life_state.lexicon_cmd del drink 咕咚咕咚
python -m life_state.lexicon_cmd stat 7
```

隔离数据目录（测试 / 多实例）：在 **import 之前** 设置环境变量 `LIFE_STATE_DATA`：

```bash
LIFE_STATE_DATA=./_tmp_data python -m life_state.vitals tick
```

```powershell
# Windows PowerShell
$env:LIFE_STATE_DATA="$PWD\_tmp_data"; python -m life_state.vitals tick
```

跑测试：

```bash
python -m unittest discover -s tests -v
```

重新生成机器可读规范（`docs/spec/*.json`）：

```bash
python tools/export_spec.py
```

---

## 最小接入示例

```python
import os
os.environ.setdefault("LIFE_STATE_DATA", "./data")   # 必须在 import 之前设

from life_state import prompt_inject as PI

# ① 结算一轮：他在聊天里说了一句话（his_text）
res = PI.run_turn("抱抱你", who="him", session={})

# ② 把她此刻的生命状态拼进系统提示词（替换 {{VITALS}} 占位符；没有占位符则追加）
system_prompt = PI.inject(
    "你是小助手「阿绫」，用自然、简短的中文陪用户聊天。\n{{VITALS}}\n请结合状态自然回应，不要提数值。",
    res,
)

# ③ 拿 system_prompt 去调你自己的 LLM；本轮最多回几句看 res["reply_target"]
print(res["reply_target"], res["block"])
```

要点：

- **她自己的话**（吃了 / 喝了 / 哭了…）要按 `who="her"` 喂：`PI.run_turn("我喝了水", who="her")`，
  或通过 `her_texts=[...]` / `store` / `session["sent"]` 回填（详见 `docs/PROMPT_INJECTION.md`）。
- `prompt_block()` 里的"别每轮都念"限频记账要求落盘；`run_turn` 已经在锁内替你 `save`。
- 不想用 `prompt_inject` 也可以只用底层 `vitals`：

```python
from life_state import vitals
state = vitals.tick(text="抱抱你", who="him")
block = vitals.prompt_block(state)          # 只含形容词的文本块
```

---

## 模块一览（三件套）

| 文件（`life_state/`） | 作用 |
| --- | --- |
| **生理系统** | |
| `vitals.py` | 生命状态主引擎：默认状态、时间漂移 `drift`、聊天反应 `react`、派生 `derive`、`prompt_block`、`tick/load/save/locked` 等（约 4700 行） |
| `excretion_pleasure.py` | 排泄（膀胱/肠道/如厕）与快感/高潮子系统，含 `STIM_RULES / GO_GROUPS / SEX_GROUPS / P` |
| `body_sense.py` | 身体部位感受：按周期相位与当前状态生成 20 个部位的"此刻感觉"描述 |
| `emotion.py` | 情绪层：把激素/状态组合成情绪主标签、强度档与行为倾向效果 |
| `body.py` | 体格档案：体重/围度/身高（`body.json`），从聊天里识别带单位的数据 |
| `scar.py` | 事件疤：重大负面事件（受伤/威胁…）留下的短期余波与关心提醒（`scars.json`） |
| `vitals_yesterday.py` | 昨日日结：读取 `vitals_history/` 生成「【昨天的身体】」摘要 |
| `life_bridge.py` | 身体 → 症状视图（疼痛/经期/生病/缓解等短句，供其它层引用） |
| **词库命中** | |
| `lexicon_ext.py` | 外挂词表读写与合并：`data/lexicon_extra.json` 的 `add/drop`，mtime 热更新 |
| `lexicon_cmd.py` | 词库管理命令行：`ls / add / del / try / stat` + 交互菜单 |
| **提示词注入** | |
| `prompt_inject.py` | `SELF_FEED_WINDOW_S`、`feed_self_vitals`、`run_turn`、`wake_block`、`post_text_for`、`build_sections`、`inject` |
| **共享基础设施（骨架）** | |
| `paths.py` | 数据目录唯一入口：`data_dir()` / `data_path()` / `ensure_data_dir()`，读 `LIFE_STATE_DATA` |
| `config.py` | 轻量配置：`get_config()` / `vitals_config()`（读 `data/config.json`，按 mtime 热更新） |
| `school.py` | 可选的作息钩子（默认完全关闭的空实现，不携带任何个人课表） |
| `llm.py` | 可选的 LLM 归因钩子（默认未配置；需自行 `llm.set_backend(fn)`） |

配套文档/工具：

| 路径 | 内容 |
| --- | --- |
| `docs/ARCHITECTURE.md` | 分层图、模块依赖、数据流、钩子、如何新增事件/词组 |
| `docs/PHYSIOLOGY_MODEL.md` | 状态字段总览、drift/react/derive 流程、常量与半衰期、三条原则 |
| `docs/LEXICON.md` | 三张词表、外挂词表 schema、CLI、边界、命中判定流程 |
| `docs/PROMPT_INJECTION.md` | 注入口径、一轮时序、注入物、`run_turn` / `inject` 用法 |
| `docs/PORTING_WITH_AI.md` | **让 AI 帮你把它移植成 DSH 插件 / 其它语言** 的完整指南与提示词模板 |
| `docs/spec/*.json` | 由 `tools/export_spec.py` 导出的机器可读规范（默认状态、状态 schema、词表、事件表、参数） |
| `tools/export_spec.py` | 生成 `docs/spec/*.json` 的纯标准库脚本 |
| `examples/basic_demo.py` | 演示：fresh tick → react → 时间推进 → 打印 `prompt_block` |
| `examples/inject_demo.py` | 演示：`prompt_inject.run_turn` + `inject` 拼进示例系统提示词 |
| `tests/` | `test_engine.py`（引擎）、`test_lexicon.py`（词库）、`test_prompt_inject.py`（注入） |

---

## 配置

配置文件：`<数据目录>/config.json`（可选；不存在则用默认值；支持深合并，只写想覆盖的键）。
示例见 `data/config.example.json`：

```json
{
  "vitals": {
    "enabled": true,
    "sleep_start": "23:10",
    "sleep_end": "07:20",
    "llm_appraisal_enabled": false,
    "llm_appraisal_model": ""
  }
}
```

| 键 | 默认 | 说明 |
| --- | --- | --- |
| `vitals.enabled` | `true` | 总开关；`false` 时调用方（提示词注入层）可跳过整块生命状态 |
| `vitals.sleep_start` / `sleep_end` | `"23:10"` / `"07:20"` | 生物钟偏好（HH:MM）：影响什么时候开始犯困与无闹钟时的醒点锚 |
| `vitals.llm_appraisal_enabled` | `false` | LLM 情绪归因兜底开关（默认关；开启需先在启动时 `llm.set_backend(fn)` 注册后端） |
| `vitals.llm_appraisal_model` | `""` | 兜底归因使用的模型名（由你的后端自行解释） |

> 注意：`prompt_inject.run_turn` 本身**不**读取 `vitals.enabled`（它是纯结算层）；
> 如果你的应用想尊重该开关，在调用 `run_turn` / `inject` 前自行判断 `get_config()["vitals"]["enabled"]`。
> 词库管理 `lexicon_extra.json` 的热更新见 `docs/LEXICON.md`。

---

## 数据文件

全部路径由 `life_state.paths.data_path()` 解析：默认是仓库根 `data/`，可用环境变量 `LIFE_STATE_DATA` 覆盖。
**数据文件是运行期产物，默认不进 Git**（`.gitignore` 已排除，只保留 `config.example.json` 与空的 `lexicon_extra.json`）。

| 文件（`data/` 下） | 说明 |
| --- | --- |
| `vitals.json` | 当前生命状态（一个完整的 JSON 对象；字段见 `docs/spec/state.schema.json`） |
| `vitals.json.lock` | 进程锁文件（`vitals.locked()` 用；跨进程互斥） |
| `vitals_save_fail.txt` | 保存失败时的告警标记（异常排查用） |
| `body.json` | 体格档案（体重/围度/身高/罩杯等记录） |
| `scars.json` | 事件疤记录（重大负面事件及余波） |
| `lexicon_extra.json` | 外挂词表：`{"schema":1,"add":{组:[词]},"drop":{组:[词]}}`（示例为空表，可直接用） |
| `config.json` | 可选配置（参考 `config.example.json`） |
| `vitals_history/YYYY-MM-DD.jsonl` | 每日身体历史采样（`vitals_yesterday.summary()` 读它生成昨日日结；不提供则昨日日结为空） |
| `messages/*.json` | **可选**：原项目聊天消息库格式。`lexicon_cmd stat` 用它统计词表命中率；没有该目录时优雅降级 |

---

## 词库管理 CLI

```bash
python -m life_state.lexicon_cmd ls [组名]            # 列出出厂词 / 外挂词 / 剔除词
python -m life_state.lexicon_cmd add w_mid 词1 词2    # 预检 → 交互确认后写入
python -m life_state.lexicon_cmd add -y w_mid 词1     # 直接写（脚本化）
python -m life_state.lexicon_cmd del w_mid 咬          # 删词（或恢复被 drop 的出厂词）
python -m life_state.lexicon_cmd try "一句话"          # 试句：看命中了哪些表/档位
python -m life_state.lexicon_cmd stat 7               # 统计近 7 天聊天命中率（可选语料）
```

不带参数在交互终端进菜单；非交互环境不会卡住。改完即热生效，不用重启进程。
详见 `docs/LEXICON.md`。

---

## 文档与规范

- 架构 / 依赖 / 扩展步骤：`docs/ARCHITECTURE.md`
- 生理模型 / 字段 / 流程 / 常量：`docs/PHYSIOLOGY_MODEL.md`
- 词库表 / 外挂 schema / CLI / 判定流程：`docs/LEXICON.md`
- 提示词注入口径 / 时序 / API：`docs/PROMPT_INJECTION.md`
- **AI 移植指南（核心）**：`docs/PORTING_WITH_AI.md`
- 机器可读规范：`docs/spec/`（`state.schema.json`、`defaults.json`、`lexicon_groups.json`、`events.json`、`emotion.json`、`params.json`、`manifest.json`）

---

## 用 AI 移植成 DSH 插件 / 其它平台

本仓库特意把"状态数据 + 词表 + 事件表 + 数值参数"全部导出成了 JSON（`docs/spec/`），
**你可以把整个仓库直接交给任意 AI（Claude / GPT / DeepSeek / Gemini 等），让它按指南移植成
DSH 插件（JS/TS、浏览器/Node、JSON 持久化）或其它平台版本。**

直接打开 → [`docs/PORTING_WITH_AI.md`](docs/PORTING_WITH_AI.md)：

- 可直接粘贴给 AI 的中英文移植提示词模板（含必读文件顺序与验收清单）
- Python 模块 → 插件模块映射表（时间单位、随机数可种子化、文件锁处理、中文文案逐字保留）
- 分阶段任务清单（Phase 1 数据模型 → Phase 5 注入 + UI/钩子）
- 验收用例表（≥8 条）与常见坑

---

## 与原项目群相的关系

- 本仓库代码从 **群相（QunXiang / Persona Morph）**（MIT License）中**只读复制并最小解耦**而来：
  保留原公式、阈值、词表与中文文案；只把路径改为 `life_state.paths.data_path()`、
  把模块间 `agent` 导入改为包内相对导入、把与宿主强耦合的钩子（配置/作息/LLM）换成骨架 shim。
- 原项目与本仓库作者相同，均以 **MIT License** 发布；致谢群相项目。
- **独立拆分**：不包含原项目的个人数据、课表/日程、微信接入、消息库实现、LLM 调用与 UI 面板；
  已做隐私脱敏（无姓名/昵称/wxid/学校/住址/真实聊天原文/真实状态数据）。
- 原项目其它模块（人设、记忆、群聊调度、语音、朋友圈等）不在本仓库。

### 来源与许可说明

- 本仓库（life-state）的生理系统、词库命中、提示词注入模块从「群相（QunXiang）」
  项目中拆分并解耦独立而来。群相项目以 MIT License 发布，版权归
  「群相灵（Persona Morph）项目贡献者」所有；本仓库对拆分部分沿用同一 MIT 许可，
  并保留原版权声明（见 [`LICENSE`](LICENSE)）。
- 群相项目曾参考 qq-agent（MIT，作者 Kondius）、qq-bridge（Derpyu520）、
  DeepSeek-Balance-Whale-Widget 等开源项目的思路；本仓库不包含这些项目的代码。

---

## 限制与边界

- **虚拟角色生理模拟，非医学用途**：所有数值与状态文案只用于角色扮演/写作/陪伴类产品，
  不构成任何医疗诊断、用药或健康建议。
- **含成人向模块（18+）**：`excretion_pleasure.py` 含排泄与性快感相关内容，
  `vitals.py` 含经期/亲密行为等成人向文案；请确保使用场景合法合规并面向成年人。
- **不含 UI / 微信 / LLM 调用**：本仓库不发送任何消息、不访问网络、不调用模型 API；
  如何把提示词块交给 LLM、如何存储会话由宿主应用自行决定。
- **词库命中是子串匹配**：不是分词模型，外挂新词不继承原词的误伤保护，添加短词请先 `lexicon_cmd try`。
- **时间相关字段为 Unix 秒**：移植到 JS 时需注意毫秒换算（见 `docs/PORTING_WITH_AI.md`）。
- **随机性**：`vitals.py` / `excretion_pleasure.py` 使用标准库 `random`（如 `reply_target`、生病概率等）；
  做可复现测试时先 `random.seed(...)`。
- **内容文案为简体中文**：`prompt_block` 返回的中文串是模型行为的一部分，移植时请逐字保留。