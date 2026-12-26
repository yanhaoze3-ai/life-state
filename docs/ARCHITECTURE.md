# 架构（ARCHITECTURE）

## 1. 分层图

```
                用户 / 角色的一句话（他自己 or 她自己）
                                │
                                ▼
        ┌──────────────────────────────────────────────┐
        │  词库命中（lexicon）                          │
        │  · vitals._Lexicon / _Scan                   │
        │     归一化 → 字长分桶 → 否定/例外/近邻排除     │
        │     组：_GROUPS_BASE（drink/meal/praise/pain…）│
        │  · excretion_pleasure.stim_rules()/go_groups() │
        │     / sex_groups()（刺激档位/如厕/床事进程）    │
        │  · 外挂词表 lexicon_ext.apply_groups/apply_stim│
        └───────────────────┬──────────────────────────┘
                            │ 命中的组 / 档位
                            ▼
        ┌──────────────────────────────────────────────┐
        │  反应与结算（react / tick）                    │
        │  vitals.react(s, text, now, who)             │
        │    → EVENTS 表增量、疼痛账本、哭泣/咖啡/经期…   │
        │    → excretion_pleasure.react/note/_go/_stim  │
        │    → scar.note / body.scan_text / LLM 兜底     │
        └───────────────────┬──────────────────────────┘
                            │ 原始状态 s（dict）
                            ▼
        ┌──────────────────────────────────────────────┐
        │  数值漂移与派生（drift / derive）              │
        │  drift(s, hours, now)：按半衰期/速率推进        │
        │  derive(s, now)：                             │
        │    · 派生字段：reply_target、heart_load、      │
        │      breath_load、emotion_level、post_want…   │
        │    · emotion.compute(s) → s["emotion"]        │
        │    · body_sense.derive(s, now)                │
        │      → s["body_sense"]（20 个部位此刻感受）    │
        │    · autonomic（心率/呼吸）写回 s              │
        └───────────────────┬──────────────────────────┘
                            │ 状态落盘 data/vitals.json
                            ▼
        ┌──────────────────────────────────────────────┐
        │  表达层（prompt_block / 其他视图）             │
        │  vitals.prompt_block(s) —— 只给形容词         │
        │    （激素档位/情绪/身体句/心里句/表现提示；     │
        │      限频 say_ok，记账写 _say_at）             │
        │  life_bridge.body_view() —— 症状短句视图       │
        │  body_sense.say() / scar.block() 等           │
        └───────────────────┬──────────────────────────┘
                            │ 文本块
                            ▼
        ┌──────────────────────────────────────────────┐
        │  提示词注入（prompt_inject）                   │
        │  run_turn(text, who, …) —— 锁内一轮完整结算     │
        │  inject(system_prompt, block, slot="{{VITALS}}")│
        │  wake_block / post_text_for / build_sections   │
        └───────────────────┬──────────────────────────┘
                            │ 系统提示词（System Prompt）
                            ▼
                   宿主自己的 LLM（不在本仓库）
```

关键原则：**状态只存在一个地方**（`data/vitals.json`），所有子模块共享同一个状态 dict；
`prompt_block` 只读状态、产出"形容词文本"，不把内部字段名或数值表暴露给模型。

---

## 2. 模块与依赖关系

### 2.1 模块职责

| 模块 | 职责 | 主要入口 |
| --- | --- | --- |
| `paths.py` | 数据目录解析（`LIFE_STATE_DATA` / 默认 `./data`） | `data_dir() / data_path() / ensure_data_dir()` |
| `config.py` | 配置读取（`data/config.json`，深合并，mtime 缓存） | `get_config() / vitals_config()` |
| `school.py` | 作息钩子（默认关闭的空实现，不携带课表） | `next_alarm / alarm_at / tardy / at / enabled` 等 |
| `llm.py` | LLM 归因钩子（默认无后端） | `set_backend(fn) / chat_completion(...)` |
| `vitals.py` | 主状态机：默认值、锁、读写、漂移、词库、反应、派生、提示词块、CLI | `tick / drift / react / derive / prompt_block / load / save / locked` |
| `excretion_pleasure.py` | 排泄/快感子系统：默认字段、P 参数表、如厕与床事进程、`note` | `defaults / ensure / react / note / derive / drift / stim_rules / go_groups / sex_groups / P` |
| `emotion.py` | 情绪计算：32 种情绪 × 家族 × 强度档 × 行为倾向 effects | `compute(s) / EMOTIONS / EFFECTS / LEVELS` |
| `body_sense.py` | 身体部位感受（20 个部位，周期相位驱动）；独立 CLI | `derive(s, now) / say(...) / PART_CN / PHASES` |
| `body.py` | 体格档案（`body.json`）：体重/围度记录、聊天识别、漂移修正 | `add_record / scan_text / derived / load_state` |
| `scar.py` | 事件疤（`scars.json`）：重大负面事件余波与关心提醒 | `note / touch / block / stats` |
| `vitals_yesterday.py` | 昨日日结：聚合 `vitals_history/*.jsonl` 成一句摘要 | `summary()` |
| `life_bridge.py` | 身体视图：疼痛/经期/生病/缓解等短句（带缓存） | `body_view(now)` |
| `lexicon_ext.py` | 外挂词表：`lexicon_extra.json` 读写/合并，mtime 缓存 | `load / save / ensure / apply_groups / apply_stim / summary` |
| `lexicon_cmd.py` | 词库 CLI + 交互菜单 + 预检 + 命中率统计 | `main() / cmd_ls / cmd_add / cmd_del / cmd_try / cmd_stat` |
| `prompt_inject.py` | 注入层：一轮结算、回填她的话、刚睡醒/昨日日结、想发动态、占位符注入 | `feed_self_vitals / run_turn / wake_block / post_text_for / build_sections / inject` |

### 2.2 依赖方向

```
paths ◄── config, lexicon_ext, lexicon_cmd, body, scar, vitals_yesterday, life_bridge, vitals
config ◄── vitals(lazy), life_bridge(lazy), prompt_inject 不直接读 config
school ◄── vitals(lazy)
llm    ◄── vitals(lazy)
lexicon_ext ◄── vitals(模块加载时+懒), excretion_pleasure(模块加载时), lexicon_cmd(模块加载时)
emotion      ◄── vitals(懒)
body_sense   ◄── vitals(模块加载时), excretion_pleasure(函数内懒)
body         ◄── vitals(函数内懒)
scar         ◄── vitals(函数内懒)
life_bridge  ◄── vitals(函数内懒)
vitals_yesterday ◄── prompt_inject(模块加载时)
vitals ◄── prompt_inject(模块加载时), lexicon_cmd(模块加载时)
excretion_pleasure ◄── vitals(模块加载时), body_sense(函数内懒), lexicon_cmd(模块加载时)
```

**循环导入怎么规避**（沿用原项目写法）：

- `vitals ↔ excretion_pleasure`：`vitals` 顶部用 `try: from . import excretion_pleasure as X except Exception: X = None`；
  `excretion_pleasure` 对 `vitals` 的依赖（`MAX_HOURS`、`add_pain`）全部放在**函数内部**懒导入。
- `vitals ↔ body_sense`：`vitals` 顶部 `try: from . import body_sense as BS`，`body_sense` 反过来只在
  `__main__` / 函数内 `from . import vitals as V`。
- `vitals ↔ emotion / body / scar / school / llm / config`：全部在函数内 `from . import ...`，失败时
  `except Exception: pass` 降级（子模块出问题不拖垮主结算）。
- `excretion_pleasure → lexicon_ext` 与 `vitals → lexicon_ext`：可选增强模块，导入失败置 `None`，只用出厂词表。

因此 `import life_state.vitals` 一定能成功，且**不依赖任何名为 `agent` 的外部包**。

---

## 3. 数据流与文件

```
 聊天文本（他/她的话）
      │
      ├─► vitals.tick(now, text, who)
      │       ├─ load()                 data/vitals.json
      │       ├─ drift(old, hours, now) 时间漂移
      │       ├─ react(text, who)       词库命中 → EVENTS/疼痛/排泄快感/情绪…
      │       │     └─ body.scan_text() data/body.json（带单位的体格数据）
      │       ├─ derive(now)            emotion / body_sense / 自主神经 / reply_target
      │       └─ save()                 data/vitals.json（原子写 + 锁）
      │
      ├─► prompt_inject.feed_self_vitals()
      │       └─ react(txt, who="her")  回填她自己的发言（带水位 _last_self_ts）
      │
      ├─► vitals.prompt_block(s, now)   只含形容词的文本块（say_ok 限频记账 → _say_at）
      │
      ├─► prompt_inject.wake_block()    刚睡醒 + vitals_yesterday.summary()
      │                                   └─ 读 data/vitals_history/*.jsonl
      ├─► prompt_inject.post_text_for() post_want > 0.45
      └─► prompt_inject.inject()        替换 {{VITALS}} / 追加到系统提示词
```

| 文件（数据目录由 `paths.data_dir()` 决定） | 读写方 | 说明 |
| --- | --- | --- |
| `vitals.json` | `vitals.load/save` | 主状态，一个 JSON 对象（274 个左右字段，见 `docs/spec/state.schema.json`） |
| `vitals.json.lock` | `vitals.locked()` | 跨进程文件锁（`msvcrt` / `fcntl` 可用时；否则线程锁 + 轮询） |
| `vitals_save_fail.txt` | `vitals.save()` 失败时 | 保存失败留痕（限频） |
| `body.json` | `body` | 体格档案（体重/围度/身高/杯型等，`SCHEMA=1`） |
| `scars.json` | `scar` | 事件疤列表（最多 `MAX_SCARS=24` 条） |
| `lexicon_extra.json` | `lexicon_ext` / `lexicon_cmd` | 外挂词表（`schema=1`，`add/drop`） |
| `config.json` | `config.get_config()` | 可选配置（默认见 `config.example.json`） |
| `vitals_history/YYYY-MM-DD.jsonl` | `vitals_yesterday.summary()` 只读 | 昨日日结数据源；没有则返回空串 |
| `messages/*.json` | `lexicon_cmd stat` 只读（可选） | 原项目消息库格式；缺失时优雅降级 |

**锁与落盘**：`vitals.tick`、`run_turn` 全程在 `with vitals.locked():` 内，避免心跳/并发请求
在"读→漂移→反应→写"中间插入旧快照；`save()` 写临时文件再 `os.replace` 原子替换。
`prompt_block` 的限频记账（`_say_at`）也必须在锁内调用并随本轮 `save()` 落盘。

---

## 4. 钩子（可替换点）

| 钩子 | 文件 | 默认行为 | 如何接入 |
| --- | --- | --- | --- |
| 数据目录 | `paths.py` | 环境变量 `LIFE_STATE_DATA`，否则仓库根 `data/` | import 前设环境变量；或包内重绑各模块路径常量 |
| 配置 | `config.py` | 读 `data/config.json`，缺省内置默认；mtime 热更新 | 写 `config.json` 覆盖 `vitals.*` |
| 作息/日程 | `school.py` | 全部返回"没有课/没有闹钟"的空实现 | 替换函数或改本模块（`vitals` 的调用全在 try/except 内） |
| LLM 归因兜底 | `llm.py` | 无后端返回 `None` | 启动时 `life_state.llm.set_backend(fn)`；配置里开 `llm_appraisal_enabled` |
| 外挂词表 | `lexicon_ext.py` | 空的 `data/lexicon_extra.json` | 用 `lexicon_cmd` 增删词，mtime 热生效 |
| 原子写（仅 `scar.py`） | `scar._save` | 独立包没有原项目的 `atomic_io` 时，退化为同目录 `tmp + os.replace` 原子写 | 若同包提供 `atomic_io.atomic_write_bytes` 则原样使用 |
| 提示词模板 | 宿主自己 | `prompt_inject.inject` 默认占位符 `{{VITALS}}` | 用 `slot="..."` 自定义占位符，或直接拼 `res["sections"]` |

---

## 5. 如何扩展

### 5.1 新增一个判定词组（只改词表，不动逻辑）

1. **不改源码**：在 `data/lexicon_extra.json` 里加：
   ```json
   {"schema": 1, "add": {"drink": ["咕咚咕咚"]}, "drop": {}}
   ```
   或用 CLI：`python -m life_state.lexicon_cmd add -y drink 咕咚咕咚`
   → 下一句话即生效（`vitals._Scan()` 初始化时 `refresh_lexicon()` 按 mtime 重建索引）。
   注意：`drop` 只影响合并结果，`_GROUPS_BASE` 出厂快照不变；删掉文件即回退。
2. **加新组名**（外挂里直接写新键，如 `"my_group": ["词..."]`）：
   - 词会进入 `V._GROUPS` 与 `_Lexicon`，`_Scan.has("my_group")` 可用；但 `react()` 里不会自动对
     `my_group` 做任何事——要产生生理反应，需要在 `vitals.react()` 里新增 `if sc.has("my_group"):`
     分支（或改用 `vitals.note(["事件名"])` 从语义层触发已有 `EVENTS`）。
3. **新增事件（不加新分支）**：`vitals.react()` 里已有多种组映射到 `EVENTS` 事件名；给
   `EVENTS` 加/改事件键并让分支触发 `_apply_event`（原逻辑是 `EVENTS[事件]` 的字段增量）。
   如果只想从外部触发已有事件，用 `vitals.note(["被夸"], intensity=0.6)`（会先补漂移再 `derive`）。

### 5.2 新增一个生理维度/字段

1. 在 `vitals._defaults()`（或 `excretion_pleasure.defaults()`）里加默认值；
2. 在 `drift()` 里写它的时间演化（按半衰期/速率）；
3. 在 `derive()`（或子模块 `derive`）里写派生值与 `prompt_block()` 的形容词描述；
4. 需要词触发时：在 `_GROUPS` 词表 + `react()` 分支里接上；
5. 跑 `python tools/export_spec.py` 更新 `docs/spec/`（`state.schema.json`、`defaults.json` 自动带上新字段）；
6. 在 `tests/test_engine.py` 加断言（如新字段默认值、漂移/命中后变化）。

### 5.3 新增一种情绪 / 身体感受

- 情绪：`emotion.EMOTIONS`（名称、家族、是否负面、说明）+ `EFFECTS`（对 `proactive/reply/post/libido` 与 `hint`）
  + `LEVELS` 强度档；`emotion.compute(s)` 按激素/状态匹配并输出 `{"primary", "level", "effects", ...}`。
- 身体部位：`body_sense.PARTS` 加一项 `(key, 中文名, 值函数, 说法函数, …)` 并登记到
  `STATE_KEYS`/`PART_CN`；`body_sense.derive(s, now)` 会按当前相位与状态生成对应句子。

### 5.4 新增一个提示词注入点

- 若只是换模板：用 `prompt_inject.inject(system_prompt, res, slot="{{VITALS}}")`；
- 若是新的状态文本段：在 `prompt_inject.build_sections()` 的 `order` 里按落点顺序加入新键，
  并在 `run_turn()` 返回值里补上对应字段（原四段：`wake_text → yesterday_text → block → post_text`）。

---

## 6. 子模块说明（速查）

| 文件 | 一句话 |
| --- | --- |
| `vitals.py` | 274 个状态字段的"总账本"：漂移、反应、派生、提示词块；其它模块都挂在它周围 |
| `excretion_pleasure.py` | 膀胱/肠道/如厕计划与快感/高潮/床事进程；参数表 `P`（203 项）集中所有强度系数 |
| `emotion.py` | 32 种情绪 + 5 档强度 + 各情绪的行为倾向 `effects`（`proactive/reply/post/libido/hint`） |
| `body_sense.py` | 20 个身体部位（胸/小腹/腰/皮肤/喉咙/心口…）按周期相位与当前状态的感受文本 |
| `body.py` | 体重/围度档案：`body.json` 记录 + 从聊天中识别带单位的数据（`scan_text`） |
| `scar.py` | 事件疤：受伤/威胁等重大事件的余波强度、关心话术阶段（`block`）、以及"别每轮都问" |
| `vitals_yesterday.py` | 从 `vitals_history/昨天.jsonl` 聚合睡眠/情绪/体温等到一句「【昨天的身体】」 |
| `life_bridge.py` | 把疼痛/经期/生病/缓解状态转成短句视图（`body_view`，缓存 60 秒） |
| `lexicon_ext.py` / `lexicon_cmd.py` | 外挂词表与命令行；详见 `docs/LEXICON.md` |
| `prompt_inject.py` | 一轮结算与系统提示词注入；详见 `docs/PROMPT_INJECTION.md` |
| `paths.py` / `config.py` / `school.py` / `llm.py` | 共享骨架：数据目录 / 配置 / 作息空钩子 / LLM 空钩子 |