# 用 AI 移植 life-state 成 DSH 插件 / 其它平台

这份指南的目标：**把这个仓库交给任意 AI（Claude / GPT / DeepSeek / Gemini 等），
让它按步骤把 `life-state` 移植成一个 DSH 插件（JS/TS、浏览器或 Node、JSON 持久化），
或其它语言/平台版本**，并且结果可验收、可复现、文案不走样。

仓库已经把"状态默认值、状态 schema、词表、事件表、数值参数、情绪表"全部导出成 JSON
（`docs/spec/`，由 `tools/export_spec.py` 生成）。**移植的核心不是重写模型，而是逐项搬数据、
逐项对齐行为。** 不要凭感觉简化公式或删字段 —— 先搬齐，再谈精简。

---

## 0. 先了解会拿到什么（`docs/spec/`）

在仓库根运行 `python tools/export_spec.py` 会生成（已随仓库附带一份）：

| 文件 | 内容 | 移植用途 |
| --- | --- | --- |
| `docs/spec/manifest.json` | 产物清单与统计（字段数/词表数/事件数/版本/跳过项） | 迁移进度核对、防止漏表 |
| `docs/spec/defaults.json` | `{"vitals": {...}, "excretion_pleasure": {...}}` 完整默认状态（vitals 274 键 + 排泄/快感 130 键） | 生成插件的 `createDefaultState()` 与持久化初始值 |
| `docs/spec/state.schema.json` | JSON Schema（每个字段的类型 + `default`） | 生成 TS 类型、校验旧存档/迁移 |
| `docs/spec/lexicon_groups.json` | `groups_base`（29 组 338 词）、`stim_rules`（9 档 135 词，有序）、`stim_cool`、`stim_safe`、`go_groups`（10 组 79 词）、`sex_groups`（44 组 400 词）、`pain_words` | 词库命中表直接转成 JSON/TS 常量 |
| `docs/spec/events.json` | `vitals_events`（23）、`excretion_events`（19）、`pain_parts`（6）、`pain_label`、`pain_quality`、`pain_ease`、`pain_neg`、`ease_label`、`ease_max` | `react()` 里的增量表与疼痛参数 |
| `docs/spec/emotion.json` | `emotions`（32 种）、`blend_family`、`levels`（5 档）、`effects` | 情绪层计算与行为倾向 |
| `docs/spec/params.json` | `excretion_pleasure.P`（203 项）、各模块阈值/时间常量、`prompt_inject` 常量（`SELF_FEED_WINDOW_S`、`POST_WANT_THRESHOLD`、`POST_TEXT`） | 所有散落的魔数集中对照 |
| 源码（必须读） | `life_state/vitals.py`、`excretion_pleasure.py`、`body_sense.py`、`emotion.py`、`scar.py`、`body.py`、`vitals_yesterday.py`、`life_bridge.py`、`lexicon_ext.py`、`lexicon_cmd.py`、`prompt_inject.py`、`paths.py`、`config.py`、`school.py`、`llm.py` | 行为细节（漂移/派生/文案）唯一权威 |

> `export_spec.py` 只导出能安全序列化的常量；少量函数/分词逻辑不在 JSON 里，以源码为准。
> 重新生成：`python tools/export_spec.py`（在仓库根，确保 `life_state` 可导入）。

---

## 1. 可直接粘贴给 AI 的移植提示词模板

### 1.1 中文模板（推荐直接复制整段 + 仓库/文档）

````markdown
你是一位资深 TypeScript 插件工程师。请把仓库 `life-state`（Python 生命状态引擎）
移植成 DSH 插件（TypeScript/JavaScript，可在 Node 或浏览器运行，使用 JSON 持久化）。

【目标形态】
- 一个独立的 DSH 插件包：包含状态存储（默认状态 + 读/写）、每轮结算函数 `tick/runTurn`、
  词库命中、提示词块生成 `promptBlock`、系统提示词注入 `inject`，以及最小插件入口/UI 钩子。
- 纯 JS/TS，不依赖 Python；所有状态落盘为一个 JSON（对应 `vitals.json`），
  旁路档案（`body.json` / `scars.json` / `lexicon_extra.json`）可选持久化，失败不拖垮主状态。
- 面向成人虚拟角色陪伴场景；保留 18+ 内容与原文案，不要擅自删除或改写中文文案。

【必读顺序】
1. `docs/ARCHITECTURE.md`（分层、模块依赖、数据流、钩子）
2. `docs/PHYSIOLOGY_MODEL.md`（字段总览、drift/react/derive、常量与半衰期）
3. `docs/spec/manifest.json` + `docs/spec/state.schema.json` + `docs/spec/defaults.json`
4. `docs/spec/lexicon_groups.json` + `docs/spec/events.json` + `docs/spec/emotion.json` + `docs/spec/params.json`
5. `docs/LEXICON.md`（三张表、外挂词表 schema、命中判定流程）
6. `docs/PROMPT_INJECTION.md`（注入口径、一轮时序、注入物、`run_turn`/`inject`）
7. 源码：`life_state/vitals.py` → `excretion_pleasure.py` → `body_sense.py` → `emotion.py`
   → `scar.py` → `body.py` → `vitals_yesterday.py` → `life_bridge.py`
   → `lexicon_ext.py` → `lexicon_cmd.py` → `prompt_inject.py` → `paths.py/config.py/school.py/llm.py`

【硬性要求】
- 时间统一用 JS 毫秒时间戳；凡涉及 `ts`（毫秒）与状态里的 Unix 秒字段，严格按映射表换算。
- 随机数一律通过可注入的 RNG（默认 `Math.random`，测试可 `seed` 固定），
  禁止在会进入验收断言的路径里直接用不可种子化的 `Math.random`。
- `prompt_block` / `promptBlock` 返回的中文串必须逐字保留（含标点、emoji、`**` 强调），
  只给形容词、不给激素/水位数值；不要把内部字段名或 JSON 塞进提示词。
- 状态字段名、词表键名、事件名、`P` 参数名与 `docs/spec/*.json` 保持逐键一致（snake_case）；
  TS 类型可由 schema 生成，但运行期要保留未知字段（向前兼容）。
- 词库匹配用"子串包含 + 字长分桶优先 + 否定/近邻/小句排除"，不要改成英文式分词。
- 外挂词表 `lexicon_extra.json` 支持 `{"schema":1,"add":{组:[词]},"drop":{组:[词]}}`，
  文件变更后无需重启即热生效（按 mtime/size 或每次读入比较）。
- 文件锁：浏览器单线程可忽略；Node 多请求场景用单写队列或原子写（tmp + rename）。
- 不要访问网络、不要调用 LLM；只产出状态和提示词块，模型调用由宿主负责。
- 不引入个人数据；不修改原始中文文案的语义。

【分阶段交付（每阶段先自测再做下一阶段）】
Phase 1：数据模型 + 默认状态 + 存储（`defaults.json`/`state.schema.json`）
Phase 2：`drift` 时间漂移 + `derive` 派生（含 emotion/body_sense/自主神经/reply_target）
Phase 3：词库匹配（三张表 + 外挂词表）+ `react` 事件
Phase 4：`promptBlock`（中文文案逐字保留）+ `say_ok` 限频 + `wake/yesterday/post`
Phase 5：`prompt_inject`（`runTurn`/`inject`/`buildSections`）+ 插件 UI/钩子/持久化

【验收清单（全部满足才算完成）】
- [ ] 用 `defaults.json` 初始化状态后 `tick(now)` 输出字段与 `state.schema.json` 一致
- [ ] `react("我喝了水", who="her")` 后 thirst 下降、last_drink 更新；`who="him"` 不降
- [ ] `react("抱抱你", who="him")` 后 oxytocin/arousal 上升
- [ ] 性刺激词命中 `STIM_RULES` 对应档位后 arousal/libido/pleasure 变化；一句只记最高档
- [ ] 如厕词命中 `go_*` 后膀胱/肠道或计划状态变化；否定/计划词不被当成已完成
- [ ] 疼痛词（她）命中 `pain_stomach` 等后 pain>0 且 pain_src 有对应部位
- [ ] `lexicon_extra.json` 增加 `"drink": ["<新词>"]` 后热生效：react 命中、thirst 下降；drop 后不再命中
- [ ] `promptBlock` 非空、纯中文形容词、不含内部字段名/JSON/激素数值表
- [ ] `inject` 有 `{{VITALS}}` 时替换、无占位符时追加（空行分隔）、空块原样返回、重复注入幂等
- [ ] 模拟 +2h/+8h/跨夜 tick 不抛异常，数值保持在合理范围（0~1 / 体温 36~39℃）
- [ ] `runTurn` 在"读→漂移→反应→写"间保持串行/锁语义；`session.reply_target` 与 `wake_vitals_day` 写回
- [ ] 附上你的移植说明：模块映射、已知差异（哪些公式被简化/未实现）、测试运行方式与结果

先输出你的实施计划与文件清单，再开始写代码。
````

### 1.2 English template (paste-ready)

````markdown
You are a senior TypeScript plugin engineer. Port the `life-state` repository (a Python
virtual-character physiology engine) into a DSH plugin written in TypeScript/JavaScript
that runs on Node or in the browser and persists state as JSON.

Goals
- Deliver a self-contained DSH plugin: default state + storage, per-turn settlement
  (`tick` / `runTurn`), lexicon matching, `promptBlock`, `inject`, plus a minimal plugin
  entry / UI hook.
- Pure JS/TS, no Python runtime dependency. Main state is one JSON file (`vitals.json`);
  side files (`body.json`, `scars.json`, `lexicon_extra.json`) are optional and must never
  break the main settlement on failure.
- Adult virtual-companion use case (18+). Preserve all existing Chinese prompt copy
  verbatim — do not paraphrase, translate, or drop lines.

Required reading order
1. `docs/ARCHITECTURE.md` — layers, module dependencies, data flow, hooks
2. `docs/PHYSIOLOGY_MODEL.md` — state fields, drift/react/derive, constants & half-lives
3. `docs/spec/manifest.json`, `docs/spec/state.schema.json`, `docs/spec/defaults.json`
4. `docs/spec/lexicon_groups.json`, `events.json`, `emotion.json`, `params.json`
5. `docs/LEXICON.md` — three word tables, external lexicon schema, matching pipeline
6. `docs/PROMPT_INJECTION.md` — injection contract, turn sequence, injected sections
7. Source: `life_state/vitals.py` → `excretion_pleasure.py` → `body_sense.py` → `emotion.py`
   → `scar.py` → `body.py` → `vitals_yesterday.py` → `life_bridge.py`
   → `lexicon_ext.py` → `lexicon_cmd.py` → `prompt_inject.py` → `paths.py/config.py/school.py/llm.py`

Hard requirements
- Use JS millisecond timestamps; carefully convert fields that are Unix **seconds** in the
  Python state (`last_update`, `last_msg`, cooldowns, `groggy_until`, ...). Message `ts` in
  stores is milliseconds. Keep the mapping table from the porting doc.
- All randomness goes through an injectable RNG (default `Math.random`, seedable in tests).
  Never let unseedable `Math.random` decide acceptance-critical outcomes (`reply_target`,
  sickness rolls, etc.).
- `promptBlock` output must be a verbatim copy of the Python Chinese strings (punctuation,
  emoji, `**` emphasis included). It must contain adjectives only — no hormone numbers,
  no raw field names, no JSON dumps.
- Keep state keys, word-table keys, event names and `P` parameter names identical to
  `docs/spec/*.json` (snake_case). Generate TS types from the JSON schema, but retain
  unknown fields at runtime for forward compatibility.
- Lexicon matching is substring containment with longest-word buckets, negation checks,
  near-word exclusion and clause exclusion — do NOT replace it with English-style
  tokenization or a generic NLP library.
- External lexicon `lexicon_extra.json` schema: `{"schema":1,"add":{group:[words]},"drop":{group:[words]}}`.
  Changes take effect on the next turn without restart (watch mtime/size or reload).
- Concurrency: browser = single-threaded (fine); Node = single write queue or atomic writes
  (tmp file + rename). No network calls, no LLM calls; the host owns model invocation.
- No personal data; do not change the semantics of Chinese copy.

Phases (self-test each before moving on)
Phase 1: data model + default state + storage (`defaults.json` / `state.schema.json`)
Phase 2: `drift` + `derive` (emotion, body_sense, autonomic, reply_target)
Phase 3: lexicon matching (three tables + external lexicon) + `react` events
Phase 4: `promptBlock` (verbatim Chinese copy) + `say_ok` rate limits + wake/yesterday/post
Phase 5: `prompt_inject` (`runTurn` / `inject` / `buildSections`) + plugin UI/hooks/persistence

Acceptance checklist (all must pass)
- [ ] State created from `defaults.json` + `tick(now)` matches `state.schema.json`
- [ ] `react("我喝了水", who="her")` lowers thirst and sets `last_drink`; `who="him"` does not
- [ ] `react("抱抱你", who="him")` raises oxytocin/arousal
- [ ] Stimulus words hit the right `STIM_RULES` tier (only the highest tier per sentence)
- [ ] Toilet words update bladder/bowel or plan state; negation/plan words are not treated as done
- [ ] Pain words (her) set `pain > 0` and record `pain_src.stomach` (etc.)
- [ ] Adding `{"add":{"drink":["<new word>"]}}` to `lexicon_extra.json` takes effect hot;
      `drop` stops matching
- [ ] `promptBlock` non-empty, adjective-only Chinese, no field names / JSON / numeric hormone table
- [ ] `inject`: replaces `{{VITALS}}`; appends when no slot (blank line separated); empty block
      returns input unchanged; repeated injection is idempotent
- [ ] `tick` at +2h / +8h / across midnight never throws; values remain in sane ranges (0..1,
      core temp 36..39°C)
- [ ] `runTurn` keeps read→drift→react→write serialized; writes back `session.reply_target`
      and `session.wake_vitals_day`
- [ ] Provide porting notes: module mapping, known differences/simplifications, test commands & results

Output your implementation plan and file list first, then write code.
````

---

## 2. 移植映射表

### 2.1 Python 模块 → 插件建议文件

| Python（本仓库） | 行数规模 | DSH/JS 插件建议文件 | 说明 |
| --- | --- | --- | --- |
| `life_state/paths.py` | ~40 | `src/storage/paths.ts` | 插件里换成插件 storage 适配器（`getDataDir()` / 浏览器 `localStorage` 适配） |
| `life_state/config.py` | ~70 | `src/config.ts` | `getConfig()` 读同一份 JSON（或插件设置项），深合并默认值 |
| `life_state/vitals.py` | ~4700 | `src/engine/vitals.ts` + `constants.ts` + `texts/zh.ts` | 主引擎；把长中文文案集中放 `texts/zh.ts` 以便逐字保留，把常量/词表从 `docs/spec/*.json` 注入 |
| `life_state/excretion_pleasure.py` | ~3470 | `src/engine/excretionPleasure.ts` + `params.ts` | 排泄/快感/床事进程；`P` 参数表来自 `params.json`，组表来自 `lexicon_groups.json` |
| `life_state/body_sense.py` | ~1790 | `src/engine/bodySense.ts` | 20 个部位感受；保留 `PART_CN` / `PHASE_CN` / `PARTS` 行为 |
| `life_state/emotion.py` | ~630 | `src/engine/emotion.ts` | 32 种情绪 + 强度档 + `EFFECTS`；数据来自 `emotion.json` |
| `life_state/scar.py` | ~260 | `src/engine/scar.ts` | 事件疤；文件写入失败要静默降级（原子写） |
| `life_state/body.py` | ~590 | `src/engine/body.ts` | 体格档案 `body.json`；聊天文本识别带单位数据 |
| `life_state/vitals_yesterday.py` | ~120 | `src/engine/yesterday.ts` | 读 `vitals_history/YYYY-MM-DD.jsonl`；JSONL 按行解析 |
| `life_state/life_bridge.py` | ~160 | `src/engine/lifeBridge.ts` | `bodyView(now)` 短句视图（60s 缓存） |
| `life_state/lexicon_ext.py` | ~160 | `src/lexicon/lexiconExt.ts` | 外挂词表读写 + `applyGroups` / `applyStim`；mtime 缓存可用 `fs.statSync` 或每次 `JSON.parse` 比对 |
| `life_state/lexicon_cmd.py` | ~820 | `src/lexicon/cli.ts`（可选） / 插件设置面板 | CLI 可移植成命令或直接做成设置 UI（ls/add/del/try/stat） |
| `life_state/prompt_inject.py` | ~330 | `src/prompt/promptInject.ts` | `feedSelfVitals` / `runTurn` / `wakeBlock` / `postTextFor` / `buildSections` / `inject` |
| `life_state/school.py` | ~45 | `src/hooks/school.ts` | 默认关闭的空实现；插件可接自己的日程 |
| `life_state/llm.py` | ~40 | `src/hooks/llm.ts` | 默认无后端；插件可注入宿主 LLM 回调 |
| `tests/test_engine.py` 等 | — | `tests/*.test.ts` | 按验收用例表转写；固定 RNG + 固定 `now` |

> `docs/spec/*.json` 可以直接作为插件的静态数据 import（打包进 bundle），
> 也可以在构建期生成 TS 常量；不要手抄词表/默认值，以免漏项。

### 2.2 数据文件 → 插件 storage

| Python 数据（数据目录下） | 插件里建议 | 备注 |
| --- | --- | --- |
| `vitals.json`（主状态对象） | `storage.state`（JSON 文件 / IndexedDB key） | 读-改-写整份或增量字段均可；默认不存在时用 `defaults.json` 合并 |
| `vitals.json.lock` / `msvcrt` / `fcntl` 文件锁 | Node：单写队列 / 原子写（tmp+rename）；浏览器：单线程无所谓；多标签页可用 `navigator.locks` (Web Locks) 或忽略 | Python 的 `msvcrt.locking` / `fcntl.flock` **不要**直接照搬；JS 没有阻塞文件锁 |
| `body.json` | `storage.side.body` | 失败不得影响主状态；`SCHEMA=1`、`MAX_RECORDS=1500` |
| `scars.json` | `storage.side.scars` | `MAX_SCARS=24`、`MERGE_WINDOW_S=21600` |
| `lexicon_extra.json` | `storage.lexiconExtra`（或插件设置项） | schema `{schema:1, add:{}, drop:{}}`；改后下一轮热生效 |
| `config.json` | 插件配置（设置页/JSON） | `vitals.enabled/sleep_start/sleep_end/llm_appraisal_enabled/llm_appraisal_model` |
| `vitals_history/YYYY-MM-DD.jsonl` | `storage.history`（按日 key 或 jsonl 文本） | 每行 `{"v": {...}}`；只读聚合给 `yesterday.summary()` |
| `messages/*.json` | 可选：插件聊天记录适配 | 仅 `lexicon stat` 统计用；没有就跳过 |

### 2.3 时间、随机、编码、文案映射

| Python | JS/TS 注意点 |
| --- | --- |
| `time.time()`（**秒**，float） | JS `Date.now()` 返回**毫秒**。Python→JS 的 `ts` 消息字段是毫秒（`ts/1000.0` 转秒）；状态里的 `last_update`、`last_msg`、`last_drink`、`groggy_until`、`_ev_at`、`_say_at`、`_last_self_ts` 等是**秒**（其中 `_last_self_ts` 是毫秒！见源码）。移植时统一在边界做 `toMs(x)` / `toSec(x)`，不要混用。 |
| `time.localtime(now).tm_hour`（本地时间） | JS `new Date(nowMs).getHours()`（本地时区）；所有昼夜/饭点逻辑都按**本地时间** |
| `datetime.date.today()` | `new Date(nowMs).toLocaleDateString('en-CA')` 或自己格式化 `YYYY-MM-DD`（注意本地时区而非 UTC） |
| `dataclasses` 无；纯 `dict` | JS 用普通对象/`Record<string, any>`；未知字段保留 |
| `random.random()/randint()/choice()` | 用可注入的 RNG（如 `mulberry32(seed)`）；默认 `Math.random`；测试固定 seed。`reply_target`、生病抽样、随机事件都走它，保证测试可复现 |
| `math.exp/log` 等 | JS `Math.*` 同名；注意 `**` 幂运算一致 |
| `json.dumps(..., ensure_ascii=False)` | `JSON.stringify` 天然非 ASCII 转义；文件统一写 UTF-8（Node `fs.writeFileSync(path, text, 'utf8')`） |
| 大小写/正则 | 中文标点全角/半角在 `_norm` 里已处理；JS 正则支持 `\u4e00-\u9fff`，注意 `\s` 在 JS 里包含全角空格 `\u3000`（与 Python 行为略有差异，按源码 `_norm` 显式处理更稳） |
| 文件锁 `msvcrt`/`fcntl` | 不要试图在 JS 里模拟阻塞锁；Node 用串行 Promise 队列/单 writer，浏览器直接同步执行；Web 可用 `navigator.locks` |
| `prompt_block` 返回中文串 | **逐字保留**（含全角标点、`**`、`「」`、emoji）；只改变存放位置，不改字词；不要用模板字符串重新排版换行（`\n` 位置也是文案） |
| `list/tuple` | JS 数组；`STIM_RULES` 的顺序即优先级，不能排序或对象化丢序；用 `Array<[string, string[]]>` |
| `str.startswith("[")` 等 | 同义 `s.startsWith('[')`；过滤表情/系统占位消息规则一致 |

---

## 3. 分阶段任务清单

> 每阶段结束先跑对应验收用例；不要在 Phase 3 就试图一次写完所有系统。

### Phase 1 — 数据模型 + 默认状态 + 存储

- 把 `docs/spec/defaults.json` 内联为 `createDefaultState()`；
  `state.schema.json` 生成 `LifeState` TS 类型（保留 `[k: string]: any`）。
- 状态 storage：`loadState()`（不存在返回默认并写盘）/ `saveState()`（原子写 + 串行队列）。
- 配置：`getConfig()` 深合并 `data/config.example.json` 默认值。
- 自测：初始状态键数 274+、类型与 schema 一致；再次 load 与 save 往返相等。

### Phase 2 — `drift` / `derive`

- 先搬 `vitals.drift(s, hours, now)` 的各大类（激素指数逼近/衰减、渴饿困、睡眠状态机、
  周期、疼痛/缓解账本、排泄/快感 drift、事件余温、生病概率）。
- 再搬 `derive(s, now)`：自主神经、`emotion.compute`、`body_sense.derive`、排泄/快感派生、
  `reply_target`（用可注入 RNG）、症状层。
- 移植 `emotion.ts`（`EMOTIONS/BLEND_FAMILY/LEVELS/EFFECTS` 来自 `emotion.json`）与
  `body_sense.ts`（20 部位函数 + 中文文案）。
- 自测：`tick` +2h/+8h/跨夜不抛异常；`thirst/hunger/energy` 单调趋势合理；
  `emotion`、`body_sense` 为非空对象；数值范围检查。

### Phase 3 — 词库匹配 + `react`

- 建 `lexicon.ts`：`normalize`、`Lexicon`（字长分桶 + 组映射）、`Scan.has(group)`
  （否定窗口 `_NEG_WINDOW=4`、`_EXCLUDE_NEAR` ±2、`_EXCLUDE_WIDE` ±5、小句排除、缓存）。
- 载入 `lexicon_groups.json` 的 `groups_base / stim_rules / stim_cool / stim_safe / go_groups / sex_groups / pain_words`。
- 建 `lexiconExt.ts`：`load/save/applyGroups/applyStim`（同 schema、坏 JSON 当空、add/drop 合并、热更新）。
- 移植 `vitals.react(s, text, now, who)` 与 `excretion_pleasure` 的 `stimulate/go/sex/scene` 分支
  （事件增量来自 `events.json`；`P` 来自 `params.json`；注意 `who` 语义：
  **她自己的话 `who="her"`**；他说话唤醒/撩拨/安抚；吃喝/疼痛/如厕/自述只认她自己）。
- 自测：验收用例表中 2~7 全部通过；`stim_rules` 一句只取最高档；否定/计划词不误触发。

### Phase 4 — `promptBlock` + 限频 + 附加块

- 逐段搬 `vitals.prompt_block`（`PAD` 三轴、情绪层级、心境、状态描述、神经递质档位描述、
  身体/心里/身体反应/内在句、表现建议、防重复/出戏提醒）——**中文逐字保留**。
- 搬 `say_ok` 限频（`_say_at` 落盘）与 `extra_body_lines` / `inner_lines`；
  搬 `life_bridge.bodyView`、`scar.block`、`vitals_yesterday.summary`。
- 搬 `prompt_inject` 的 `wakeBlock`（【刚睡醒】原文 + 昨日日结一次/醒来周期）、`postTextFor`（>0.45）。
- 自测：`promptBlock` 非空、无 `{`/`}`、不含 `thirst/cortisol/...` 等内部键名；
  同一状态连续调用受 `say_ok` 限频；`wake_block` 仅在 `not asleep && groggy_until>now && unread>0` 时给提示。

### Phase 5 — 注入 + 插件 UI/钩子

- 搬 `prompt_inject`：`feedSelfVitals`（`store`/`texts`/消息列表三种输入，保留两条铁律：
  水位只随结算推进、首次只对水位不补历史、超 12h 不结算也不推水位、不回拨 `_talk_at/last_msg`）；
  `runTurn`（锁内：tick → 回填 → session.sent → reply_target → promptBlock → save）；
  `buildSections`（`wake → yesterday → block → post`）；`inject`（`{{VITALS}}` 替换 / 无占位追加 / 空块原样 / 幂等）。
- 插件入口：每轮聊天前调用 `runTurn(hisText, who='him', store, session, unread)`，
  把 `inject(baseSystemPrompt, res)` 返回的提示词交给宿主 LLM；
  用 `res.replyTarget` 限制回复条数；持久化 `session.wake_vitals_day` / `reply_target`。
- 可选：设置页开 `vitals.enabled`、`sleep_start/sleep_end`、外挂词表管理、状态只读预览（给用户看形容词而非数值）。
- 自测：完整走一遍 `examples/inject_demo.py` 的等价流程；验收清单全部打勾。

---

## 4. 验收用例表

> 以下用例均可直接对应 `tests/test_engine.py`、`tests/test_lexicon.py`、`tests/test_prompt_inject.py`。
> 在 JS 测试中固定 `now`（本地时区明确的 unix 秒）与 RNG seed。

| # | 用例 | 输入 / 步骤 | 期望结果（Python 行为参照） |
| --- | --- | --- | --- |
| 1 | fresh tick | 空数据目录；`tick(now=t0)` | 生成状态文件；含全部默认字段；`last_update == t0`；`thirst==0.25`、`hunger==0.35`；不抛异常 |
| 2 | 喝水命中 `drink` | `s=_defaults(); react(s,"我喝了水",t0,who="her")` | `thirst` 下降（0.25→0）；`last_drink == t0`；`urine_boost > 0`。对照：`who="him"` 时 `thirst` 不变 |
| 3 | 亲密词命中 `w_*` | `react(s,"抱抱你",t0,who="him")`；`react(s,"亲亲你",t0,who="him")` | 前者 `oxytocin↑`（0.45→0.57）、`cortisol↓`、`arousal↑`；后者 `arousal↑` |
| 4 | 性刺激档位 | `react(s,"咱们做点什么吧",t0,who="him")` | 命中 `STIM_RULES` 某档（`try` 输出显示档位），`pleasure`/`arousal` 变化；一句只记最高档 |
| 5 | 如厕 `go_*` | `react(s,"我想上厕所",t0,who="her")` 或 `"憋着"` / `"尿完了"` | 命中 `go_generic`/`go_hold`/`go_done_void` 等对应分支；膀胱/计划/完成状态有变化；否定词 `"不去"` 不算 |
| 6 | 疼痛命中 | `react(s,"我肚子疼",t0,who="her")` | `pain_src` 含 `stomach` 且 `v>0`，`pain > 0`；`PAIN_NEG`（"不疼"）不触发 |
| 7 | 外挂词热生效 | 写入 `lexicon_extra.json {"schema":1,"add":{"drink":["咕咚咕咚"]},"drop":{}}`（或 CLI `add -y`）→ 不重启，`react(s,"咕咚咕咚",t0,who="her")`；再 `del`/`drop` 后同一句 | 加词后命中：`thirst` 下降、`last_drink == t0`；删词后不再命中。注意测试词别与出厂词重叠（如 `吨吨` 已在 `drink`） |
| 8 | `promptBlock` 质量 | `tick` 后 `promptBlock(s, now)` | 非空中文串（>20 字）；不含 `{`/`}`；不含 `thirst/hunger/cortisol/serotonin/bladder/body_sense/last_update/reply_target` 等内部键名；无 JSON 数值表 |
| 9 | 注入占位符 | `inject("你是X。\n{{VITALS}}\n结束", block)` | `{{VITALS}}` 被替换为 block，前后文保留 |
| 10 | 注入无占位符 / 空块 / 幂等 | `inject("你是X。", block)`；`inject(sp,"")`；再对结果调用一次 `inject(out, block)` | 无占位符追加到末尾（空行分隔）；空块原样返回；重复注入不重复拼接 |
| 11 | 状态与 schema 对齐 | `tick` 后读取状态 JSON，对照 `docs/spec/state.schema.json` | 所有 schema 字段存在；字段类型一致（bool/int/number/string/array/object）；默认值来自 `defaults.json` |
| 12 | 时间推进 | `tick(t0)` → `tick(t0+2h)` → `tick(t0+8h)` → `tick(t0+22h 跨夜)` | 不抛异常；`last_update` 正确推进；`thirst/hunger` 上升、`energy` 下降；`emotion`/`body_sense` 存在且 `emotion.primary` 非空 |
| 13 | 她的话回填 | `runTurn("", now=t0, her_texts=["我吃过了"])` | `last_meal == t0`；`ghrelin` 下降；`_last_self_ts == t0*1000`（毫秒）；`who="her"` 生效 |
| 14 | store 水位铁律 | 假 store 首次 `feed_self_vitals`；再加新消息调用；构造 >12h 旧消息 | 首次只设水位、返回 0 不结算；新消息结算并推水位；超 12h 不结算**且不推水位**；`_talk_at/last_msg` 不被回拨 |
| 15 | 刚睡醒 / 昨日日结 | 状态 `asleep=false, groggy_until=now+600, unread=3`，有昨天 history；`runTurn` 两次带同一 `session={}` | 第一次含 `【刚睡醒】…3 条…` 与 `【昨天的身体】…`，写 `session.wake_vitals_day`；第二次仍有刚睡醒但**不再重复**昨日日结 |
| 16 | 想发动态 | `post_text_for({"post_want":0.3/0.45/0.6})` | 0.3/0.45 返回空串；0.6 返回 `POST_TEXT` 原文（含 `【想发点什么】…moments_publish…不想发就略过。`） |

> 移植验收最低要求：上表至少 1–10 全部通过，且 11–16 中至少覆盖 4 条与你实际插件相关的路径。

---

## 5. 常见坑（务必检查）

1. **字符编码**：所有文件 UTF-8 无 BOM；Node 写文件要 `encoding:'utf8'`；
   浏览器 `File`/`Blob` 读入要 `TextDecoder('utf-8')`；不要把中文转 `\uXXXX` 后再比较（`JSON.stringify` 默认不转义没问题）。
2. **中文正则与全角标点**：`_norm` 的去零宽、全角 ASCII→半角、全角空格→空格逻辑要照搬；
   分句用的中文标点（`，。！？；…`）不能漏；JS `\s` 会吃掉全角空格，别依赖 `\s` 做分句。
3. **长词优先 / 字长分桶**：`_Lexicon` 按词长分桶、长词优先匹配（例如"喝了酒"不能被"喝了"命中
   喝水类规则；`_EXCLUDE_NEAR` 里"喝了"排除"酒/醉/药"）。不要先匹配短词。
4. **否定词窗口**：`_NEG_WINDOW=4` 个字；`不/没/未/甭/勿` 在前 4 字内算否定，但 `不过/不但/不错…` 等
   `_BU_JOIN` 里的"不"不算；"别"有 `_BIE_NOT_NEG` 豁免。别简单用 `text.includes('不')`。
5. **`_EXCLUDE_NEAR` / `_EXCLUDE_WIDE` / `_EXCLUDE_CLAUSE`**：原词有近邻/小句误伤保护
   （如"喝了一口酒"不算喝水、"吃药"不算吃饭）；外挂新词**不继承**这些保护，测试时别用容易撞的词。
6. **一句只记最高档**：`STIM_RULES` 顺序即优先级，命中第一档就停；不要遍历累加所有档位。
7. **幂等与时间戳落盘**：`_ev_at`、`_say_at`、`_last_self_ts`、`wake_vitals_day`、`_morning_day` 等
   必须随状态持久化；否则重复触发限频/一次性事件（提示句每轮都说、昨日日结每次都给、她的话重复喂）。
8. **`who` 语义**：`who="her"` 才是"她自己说的话"（吃喝/疼痛/如厕/换卫生巾等只认她）；
   他说的"我喝了水"（`who="him"`）**不该**降她的渴。移植时别把参数方向写反。
9. **随机数可测试**：`reply_target`、生病概率、随机事件等用可注入 RNG；测试固定 seed + 固定 `now`；
   不要把 `Math.random()` 直接散落在断言路径里。
10. **时间单位混用**：`ts`（消息时间）是毫秒、状态时间戳是秒、`_last_self_ts` 是毫秒；
    跨时区/跨午夜用本地时间（`getHours()`）而不是 UTC。
11. **不要把数字塞进提示词**：`promptBlock` 只给形容词档位；不要图省事输出 `thirst=0.65` 或 JSON；
    也不要改中文文案（标点/`\n`/`**` 都算文案）。
12. **文件锁**：原 Python 用 `msvcrt`/`fcntl` 进程锁；JS 里不要照搬阻塞锁。
    Node 用串行队列 + 原子写（先写 `.tmp` 再 `rename`）；浏览器同步执行即可；
    多标签页需要互斥时用 Web Locks。
13. **失败隔离**：`scar`/`body` 写盘失败、`school/llm` 钩子异常、外挂词表 JSON 损坏，
    都不能让 `tick`/`runTurn`/主回复挂掉（原实现全有 try/except 降级）。
14. **别擅自简化**：睡眠状态机、经期相位、疼痛半衰期账本、床事进程等虽然长，
    是行为一致性的核心；先逐段搬，再考虑优化/前置条件裁剪，并在移植说明里列出差异。

---

## 6. 移植完成后的自检命令（等价 Python 侧）

Python 原版基线（在仓库根执行，确保你的 JS 版本行为可对照）：

```bash
python -m unittest discover -s tests -v          # 引擎 + 词库 + 注入全套测试
python examples/basic_demo.py                     # fresh→react→+2h/+8h→prompt_block
python examples/inject_demo.py                    # run_turn + inject
python tools/export_spec.py                       # 重新生成 docs/spec/*.json（核对 manifest 统计）
python -m life_state.lexicon_cmd try "咱们做点什么吧"
```

JS/TS 插件侧至少准备：

```bash
npm test                         # 覆盖 §4 验收用例表（固定 now + seed）
npm run demo                     # 等价 basic_demo / inject_demo
# 检查 promptBlock 文案：与 Python 同状态、同 now 下逐字对比（可把 Python 输出存成 fixture）
```

如果你在移植中发现了原文档没写清的行为，请回到 `life_state/*.py` 源码核对并以源码为准，
同时在插件的移植说明里记录下来。