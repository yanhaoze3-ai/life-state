# 生理模型（PHYSIOLOGY MODEL）

本文说明 `life_state` 里「她」的身体与情绪是怎么被建模的：状态里有哪些字段、每一轮怎么结算、
哪些量在漂移/半衰期、以及三条贯穿全项目的原则。

> 精确的字段名、类型与默认值以 `docs/spec/state.schema.json` / `docs/spec/defaults.json` 为准；
> 词表与事件表以 `docs/spec/lexicon_groups.json` / `docs/spec/events.json` 为准。
> 本文是阅读地图与口径说明，不替代源码。

---

## 1. 状态字段总览

状态是**一个 JSON 对象**（`data/vitals.json`），由 `vitals._defaults()` 给出全部初值
（vitals 自身 274 个键；`excretion_pleasure.defaults()` 的 130 个键与之合并），运行期通过
`load/save/tick/react/derive` 更新。按主题分组如下（`→` 后为默认值示例）：

### 1.1 神经递质 / 激素 / 压力轴

| 字段 | 默认 | 含义 |
| --- | --- | --- |
| `dopamine` | 0.5 | 多巴胺（想要、兴奋、被夸的劲） |
| `oxytocin` | 0.45 | 催产素（亲近、黏人、被抱） |
| `cortisol` | 0.2 | 皮质醇（压力、小脾气；有作息基线 `_cort_base`） |
| `serotonin` | 0.65 | 血清素（情绪稳定） |
| `noradrenaline` | 0.45 | 去甲肾上腺素（精力、警觉） |
| `crh` / `acth` / `adrenaline` | 0.15 / 0.15 / 0.05 | 应激轴上中下游（HPA 轴风格） |
| `acetylcholine` / `endorphin` | 0.45 / 0.45 | 副交感相关 / 内啡肽（镇痛与松快） |
| `vasopressin` | 0.3 | 血管升压素（与依恋/想他相关） |
| `melatonin` | 0.0 | 褪黑素（睡眠相位驱动） |

### 1.2 代谢 / 补水 / 体温

| 字段 | 默认 | 含义 |
| --- | --- | --- |
| `ghrelin` / `leptin` | 0.3 / 0.55 | 饥饿素 / 瘦素 |
| `glucose` / `insulin` / `glucagon` | 0.65 / 0.12 / 0.1 | 血糖与胰岛素/胰高血糖素 |
| `hunger` | 0.35 | 饿感（0~1，与 ghrelin 等联动） |
| `thirst` / `osmolality` | 0.25 / 0.35 | 渴感 / 渗透压 |
| `blood_volume` / `angiotensin` / `fluid_queue` | 0.85 / 0.1 / 0.0 | 血容量 / 血管紧张素 / 补水延迟队列 |
| `adenosine` | 0.2 | 腺苷（困意累积；咖啡因拮抗） |
| `core_temp` / `fever` / `cytokines` | 36.6 / 0.0 / 0.0 | 核心体温（℃）/ 发烧 / 炎症因子 |
| `caffeine` | 0.0 | 咖啡因（半衰期 4.5h） |
| `sneeze` / `congestion` / `cough` | 0.0 | 感冒症状（鼻痒/鼻塞/咳嗽） |
| `illness_stage` / `illness_phase` | `""` | 病程阶段与相位 |

### 1.3 疼痛 / 缓解账本

| 字段 | 默认 | 含义 |
| --- | --- | --- |
| `pain` | 0.0 | 当前疼痛强度（各类疼痛加权后取最大/合并） |
| `pain_src` | `{}` | **分类账**：`{部位: {"v": 强度, "at": 时间戳}}`，各类独立半衰期 |
| `ease_src` / `pain_ease` | `{}` / 0.0 | 缓解干预账本（吃药/热敷/揉/冷敷/睡觉）与合成缓解量 |
| `pain_kind` / `pain_quality` / `pain_help` | `""` | 当前主疼痛部位 / 形容 / 怎么办（供提示词） |
| `cramps` / `pms` / `flow` / `pad_full` | 0.0 | 经期绞痛 / 经前综合征 / 经量 / 卫生巾满度 |

疼痛部位（`PAIN_PARTS`，值为 `(半衰期小时, 进 pain 权重)`）：
`headache (2.0, 0.6)`、`stomach (2.5, 0.6)`、`throat (3.0, 0.45)`、`sore (3.5, 0.45)`、
`injury (8.0, 1.0)`、`hit (2.5, 0.9)`；中文名见 `PAIN_LABEL`。
缓解干预（`PAIN_EASE`）：`med`（吃药，2h 半衰期）、`heat`、`rub`、`cold`、`sleep`（6h 半衰期）等。

### 1.4 情绪 / 心境

| 字段 | 默认 | 含义 |
| --- | --- | --- |
| `valence` / `energy` | 0.55 / 0.6 | 效价（愉悦）/ 能量（唤醒） |
| `anger` / `resentment` / `soothe` | 0.0 | 愤怒 / 怨气 / 被安抚度 |
| `fear` / `worry` / `dread` / `mortality` | 0.0 | 恐惧 / 担心 / 底色的不安（慢变量）/ 死亡话题冲击 |
| `negative_heat` / `positive_heat` | 0.0 | 近期负性/正性事件的余温（事件累积） |
| `clinginess` / `irritability` / `loneliness` | 0.5 / 0.3 / 0.3 | 黏人 / 易怒 / 孤独 |
| `dominance` / `happiness` / `sadness` | 0.5 / 0.55 / 0.2 | 掌控感 / 快乐 / 悲伤 |
| `emotion_level` | `"安心"` | 当前情绪主标签（中文形容词） |
| `emotion` | `{}` | **派生块**：`emotion.compute(s)` 的完整结果（primary/level/effects 等） |
| `proactive_bias` / `post_want` | 1.0 / 0.3 | 主动倾向 / 想发动态的冲动（>0.45 触发提示） |
| `heartache` | 0.05 | 心疼 |
| `rumination` / `suppress_state` / `_suppress` | 0.0 / `""` / 0.0 | 反刍 / 压抑状态 |

情绪层（`emotion.py`）内置 32 种情绪（`EMOTIONS`，如 生气/委屈/冷战/赌气/孤独/想要/思念…），
每种有家族（`BLEND_FAMILY` 可混合命名）、5 档强度（`LEVELS`：轻微→明显→强烈→极强），
以及行为倾向 `EFFECTS`（`proactive / reply / post / libido / hint` 等）。
具体情绪文案与映射以 `emotion.py` / `docs/spec/emotion.json` 为准。

### 1.5 月经周期

| 字段 | 默认 | 含义 |
| --- | --- | --- |
| `cycle_dom` / `cycle_day` / `cycle_len` | 5 / 0 / 28 | 上次月经首日（月内第几天）/ 当前周期日 / 周期长度 |
| `cycle_phase` | `""` | 周期相位（`menstrual / follicular / ovulation / luteal / premenstrual`） |
| `estrogen` / `progesterone` | 0.35 / 0.2 | 雌激素 / 孕激素 |
| `_pad_at` / `_pad_change_at` | 0.0 | 卫生巾相关时间戳；`PAD_SOAK_RATE = 0.17` |
| `craving_salt` / `craving_sweet` | 0.0 | 经期/经前渴咸、渴甜 |

### 1.6 睡眠 / 作息

| 字段 | 默认 | 含义 |
| --- | --- | --- |
| `asleep` / `sleep_kind` / `wake_after` | False / `""` / 0 | 是否睡着 / 睡眠类型 / 预定醒点时间戳 |
| `sleepiness` / `drowsy` / `sleep_want` | 0.3 / 0.0 / 0.0 | 困意 / 迷糊 / 想睡 |
| `grogginess` / `groggy_until` | 0.0 / 0 | 醒后迷糊度与窗口截止时间（`wake_block` 据此给【刚睡醒】） |
| `sleep_started` / `sleep_need` / `sleep_debt` | 0 / 8.0 / 0.0 | 入睡时间戳 / 需要睡的小时 / 睡眠债 |
| `sleep_stage` / `sleep_cycle` / `sleep_depth` / `sleep_quality` | `""` / 0 / 0 / 0 | 睡眠阶段（入睡/浅睡/深睡/REM）等 |
| `in_bed` / `_bed_since` / `_got_up_at` / `_lie_in_min` | False / 0 / 0 / 0 | 上床/起床/赖床 |
| `_cry_at` / `cry_stage` / `_cry_*` | 0 / `""` | 哭泣状态机（忍住/决堤/抽泣等阶段与安抚冷却） |
| `_moan_ask_at` | 0.0 | 被要求"叫出来"的时间戳 |

### 1.7 性欲 / 亲密 / 床事进程

| 字段 | 默认 | 含义 |
| --- | --- | --- |
| `libido` / `arousal` | 0.3 / 0.0 | 性欲 / 瞬时唤醒（arousal 半衰期 42 分钟） |
| `satiation` / `_sat_at` | 0.0 / 0.0 | 不应期/饱足（半衰期 2.5h） |
| `refractory` / `afterglow` / `orgasm_*` | 0 / 0 / 0 等 | 不应期 / 余韵 / 高潮次数与强度等 |
| `sex_phase` / `sex_lube` / `sex_pace` / `sex_force` / `sex_fric` / `sex_his` / `sex_round` | `""` 等 | 床事进程派生字段（润滑/节奏/力度/摩擦/他的火候/回合） |
| `sex_pos` / `sex_serve` / `sex_spot` / `sex_toy` / `sex_place` / `sex_her_act` / `sex_her_do` / `sex_pain` / `sex_hold` / `sex_condom` | `""`/False 等 | 姿势/服务/敏感点/玩具/地点/她的主动/疼痛/憋住/安全套 |
| `_pace` / `_force` / `_fric` / `_lube` / `_his` / `_round` / `_pos` … | 数值/`""` | 床事内部状态与时间戳 |

> 性/排泄子系统的完整参数在 `excretion_pleasure.P`（203 项）与 `docs/spec/params.json`；
> 组表在 `docs/spec/lexicon_groups.json`（`stim_rules / go_groups / sex_groups`）。

### 1.8 排泄 / 快感 / 自主神经 / 派生

| 字段 | 默认 | 含义 |
| --- | --- | --- |
| `bladder` / `bowel` | 0.25 / 0.3 | 膀胱/肠道充盈度（0~1） |
| `urine_boost` / `gut_boost` | 0.0 | 喝水/进食后的短期产尿/产便增益 |
| `bladder_need` / `bowel_need` / `void_need` | 0.0 | 尿意/便意/如厕需求（派生） |
| `stool_hard` / `stool_gap_h` / `hold_strain` / `stool_form` | 0.0 等 | 便秘/憋便相关 |
| `pleasure` / `pleasure_hi_since` | 0.0 | 快感值与高位起始时间（平台期判定） |
| `orgasm_stage` / `_lube` / `_pace` / `_force` / `_fric` | `"平静"` 等 | 快感阶段（平静/起势/平台/悬顶/临界/冲顶/回落/缓神）与进程量 |
| `heart_rate` / `breath_rate` | 70.0 / 15.5 | 心率（bpm）/ 呼吸频率（次/分） |
| `heart_load` / `breath_load` | 0.22 / 0.31 | 心脏/呼吸负荷（0~1） |
| `chills` / `flush` / `sweat` / `shiver` / `dizzy` | 0.0 | 发冷/潮红/出汗/发抖/头晕（症状层派生） |
| `digest_stage` / `post_meal_drowsy` | `""` / 0.0 | 消化阶段 / 餐后困 |
| `body_sense` | `{}` | **派生块**：`body_sense.derive(s, now)` 生成的 20 个部位感受与整体描述 |
| `reply_target` | 派生（缺省 2） | 本轮建议最多回几条（1~4；`derive` 随机生成并受状态约束） |

### 1.9 时间戳与内部状态（`_` 前缀）

- 事件时间：`last_meal` / `last_drink` / `last_msg` / `last_update` / `last_void` / `last_stool` / `last_soothe` …
- 冷却与限频：`_ev_at`（各事件上次触发）、`_say_at`（提示句限频）、`_cry_soothe`、`_pad_change_at` …
- 账本：`pain_src` / `ease_src` / `_sleep_keep` / `_night_keep` / `_stim_n` / `_his` …
- 日去重标记：`_morning_day` / `_night_solo_day` / `_nocturia_day` / `_accident_day` / `_bed_flush_day` …
- 外部回填水位：`_last_self_ts`（`prompt_inject.feed_self_vitals` 用，毫秒 Unix 时间戳）

> 274 个字段全部列表见 `docs/spec/defaults.json` / `state.schema.json`；派生字段（`emotion`、
> `body_sense`、`heart_load`、`breath_load`、`reply_target`、`bladder_need` 等）由 `derive()` 写入。

---

## 2. 核心流程

每一轮的结算顺序固定为：**load → drift → react → derive → save**（`vitals.tick`），
提示词注入层（`prompt_inject.run_turn`）再包上锁、回填她自己的话、`prompt_block` 与最终 `save`。

### 2.1 `drift(s, hours, now)` —— 时间漂移

- 按经过的小时数（最大 `MAX_HOURS = 24`）推进所有连续量：
  - 激素/代谢物按 **指数逼近** 或 **指数衰减**（`0.5 ** (hours / tau)`）向基线/目标收敛；
  - 渴/饿/困/睡眠债等按速率累加或向目标靠近（含咖啡因拮抗腺苷、餐后困、昼夜节律基线）；
  - 睡眠状态机：入睡/浅睡/深睡/REM 循环（`SLEEP_CYCLE_MIN = 90` 分钟）、夜醒、梦、晨起迷糊窗口；
  - 经期周期推进、疼痛各类账本按各自半衰期衰减、缓解账本按各自半衰期衰减；
  - 排泄（膀胱/肠道充盈、尿意/便意、如厕计划结算）、快感（平台期/余韵/不应期/湿润/床事进程）；
  - 哭泣状态机、生病/免疫（36h 半衰期，免疫低到阈值时随机生病 `SICK_P`，`SICK_P_MAX` 封顶）；
  - 事件余温（`positive_heat` / `negative_heat` 等）衰减。
- 超过 24 小时的大间隔只按 24h 结算（`MAX_HOURS`）。
- `tick()` 对 `last_update` 落在未来（时钟回拨 >60s）做了保护：重设基线、不补漂移。

### 2.2 `react(s, text, now, who="him")` —— 词库命中与事件

1. 创建 `_Scan(text)`（触发 `refresh_lexicon()` 检测外挂词表 mtime 变化）。
2. `_Scan.has(group)` 依次做：归一化 → 字长分桶候选 → 位置定位 → `neg_ok` 否定判断 →
   `_EXCLUDE_NEAR` / `_EXCLUDE_WIDE` 近邻排除 → `_EXCLUDE_CLAUSE` 小句排除 → 缓存结果。
   （详见 `docs/LEXICON.md`）
3. 按组触发对应分支（**只认 `who` 对应的人**，例如吃喝/疼痛只认 `who="her"`）：
   - **被夸/被凶/被哄/被抱/心疼/担心/道歉/威胁/死亡/危险/武器/暴力/挨打/喂/吃药/热敷/揉/冷敷/晚安** 等：
     走 `EVENTS[事件名]` 的字段增量（例如 被夸 → `dopamine +0.1, serotonin +0.04, positive_heat +0.2`；
     被凶 → `anger +0.25, cortisol +0.12, ...`），部分带冷却/强度缩放（`_ev_at`）。
   - **喝水**（她）：`thirst` 下降、`last_drink` 记录、`fluid_queue`/`urine_boost`、`X.on_drink`；
   - **吃饭**（她）：`ghrelin`/`hunger`/`glucose` 等变化、`last_meal`；
   - **疼痛**（她）：`PAIN_WORDS` 部位词 → `add_pain(kind, amount, now)` 写 `pain_src` 账本；
     `PAIN_NEG`（安慰/否定如"不疼""别疼了"）跳过；缓解词走 `add_ease`；
   - **亲密/撩拨**（他）：性刺激词走 `excretion_pleasure._stimulate_word`（按 `STIM_RULES` 档位进账，
     一句只取最高档），凉词（`STIM_COOL` 且未命中 `STIM_SAFE`）降温；同时推进床事进程 `_scene_*`；
   - **如厕**（她/他）：`excretion_pleasure._go` 解析 `go_*` 组 → 计划/憋着/完成/排尿排便；
   - **哭泣/咖啡/经期护理/生病** 等自述：改对应字段并刷新派生量。
4. 反应结束调用 `derive(s, now)` 刷新所有派生字段；`tick` 结束时 `save(s)` 原子落盘。

事件表与疼痛参数见 `docs/spec/events.json`；词表见 `docs/spec/lexicon_groups.json`。

### 2.3 `derive(s, now)` —— 派生

- **自主神经**：`heart_rate` / `breath_rate` / `heart_load` / `breath_load`（受 arousal、pain、fever、
  caffeine、恐惧、运动/床事进程等影响）；
- **情绪层**：调用 `emotion.compute(s)` 写入 `s["emotion"]`（primary、强度档、behavior effects），
  并更新 `emotion_level`、`proactive_bias`、`post_want` 等；
- **身体部位感受**：调用 `body_sense.derive(s, now)` 写入 `s["body_sense"]`（20 个部位 + 整体），
  依据周期相位、经期、疼痛、发烧、睡眠、焦虑等生成此刻感觉；
- **排泄/快感派生**：`bladder_need` / `bowel_need` / `void_need`、`orgasm_stage`、`cramps`、`flow` 等；
- **回复倾向**：`reply_target`（1~4，由状态、情绪与 `random` 共同决定；原实现即带随机）；
- **症状层**：`chills` / `flush` / `sweat` / `shiver` / `dizzy` 等（按体温、发烧、疼痛、经期等组合）。

### 2.4 `prompt_block(s, now)` —— 只给形容词的表达层

- 产出一个中文多行文本块（约 20 段可能项，按当前状态取舍）：
  `PAD` 三轴与标签、情绪层级、心境、此刻的状态描述、各神经递质/激素的**档位形容词**
  （正常/偏高/偏低…而非数值）、身体感受句、心里感受句、身体反应句（`extra_body_lines`）、
  内在句（`inner_lines`）、`reply_target` 表现建议、防重复/防出戏提醒等。
- 重要句子受 `say_ok(s, key, now, cd_s)` 限频（记账写入 `s["_say_at"]`）→ **调用方必须在锁内、
  且在本轮 `save(s)` 之前调用**，否则限频不生效。
- 文本块会尽量**避免重复**上一轮刚说过的句子（通过 `_say_at` 冷却）。

### 2.5 一轮完整时序（推荐入口 `prompt_inject.run_turn`）

```
now
with vitals.locked():
    vs = vitals.tick(now=now, text=他本轮的话, who="him")   # load → drift → react → derive → save
    feed_self_vitals(vs, store/texts, now=now)             # 回填她自己刚说过的话（who="her"）
    session["sent"] 逐条 vitals.react(..., who="her")       # 本轮她刚发出去的
    vs["reply_target"] = int(vs.get("reply_target") or 2)
    block = vitals.prompt_block(vs, now)                   # 语义块（含 say_ok 记账）
    vitals.save(vs)                                         # 落盘（含 _say_at）
wake_text, yesterday_text = wake_block(vs, session, unread, now)  # 刚睡醒 + 昨日日结（同周期一次）
post_text = post_text_for(vs)                              # post_want > 0.45
sections = build_sections(...)                             # wake → yesterday → block → post
inject(system_prompt, sections)                            # 替换 {{VITALS}} 或追加
```

---

## 3. 时间常量与半衰期（挑重要的）

| 常量/参数 | 值 | 说明 |
| --- | --- | --- |
| `MAX_HOURS` | 24.0 | 单次 `drift` 最多按 24 小时结算 |
| `LOCK_WAIT_S` | 3.0 | 进程锁等待秒数 |
| `AROUSAL_TAU_H` | 0.70 | 瞬时唤醒半衰期（42 分钟；睡着时退得更快） |
| `AROUSAL_GAIN` | 0.1 | arousal 换算进性欲的权重 |
| `SATIATION_TAU_H` | 2.5 | 不应期/饱足半衰期（2.5h） |
| `CAFFEINE_TAU_H` | 4.5 | 咖啡因半衰期（h） |
| `CAFE_SLEEPY_DAMP` | 0.3 | 咖啡因对睡意的压制系数 |
| `SLEEP_CYCLE_MIN` | 90.0 | 睡眠周期（分钟） |
| `SLEEP_DEBT_PER_UNIT` | 3.0 | 睡眠债换算（小时/单位） |
| `SLEEP_STAGE_BOUNDS` | `((6,'入睡'),(14,'浅睡'),(45,'深睡'),(60,'浅睡'),(90,'REM'))` | 入睡后经过分钟 → 阶段与深度 |
| `PAIN_PARTS` | 见 §1.3 | 六类疼痛各自的半衰期（2~8h）与进 pain 权重 |
| `PAIN_EASE` | 见 §1.3 / events.json | 吃药 2h、热敷/揉/冷敷、睡眠 6h 等半衰期与起效延迟 |
| `EASE_MAX` | 0.85 | 缓解量封顶 |
| `CRY_AFTER_S` / `CRY_HOLD_S` / `CRY_SOB_S` / `CRY_DELUGE_S` / `CRY_TIRED_S` | 7200 / 600 / 480 / 120 / 1800 | 哭泣阶段的时间阈值（秒） |
| `CRY_SOOTHE_S` / `CRY_SOOTHE_CD` | 240 / 45 | 安抚窗口与冷却（秒） |
| `MOAN_ASK_S` | 600 | 被要求"叫出来"的窗口（秒） |
| `POST_MEAL_HOLD_H` / `POST_MEAL_FREE_H` / `POST_MEAL_CAP` | 0.67 / 1.5 / 0.12 | 餐后饱腹与餐后困相关 |
| `PAD_SOAK_RATE` / `PAD_NOTICE_AT` | 0.17 / 0.6 | 卫生巾浸润速率 / 提醒阈值 |
| `SICK_P` / `SICK_P_MAX` / `SICK_DEBT_GATE` | 0.004 / 0.12 / 0.55 | 生病基础概率 / 上限 / 睡眠债门槛 |
| `SEX_COOLDOWN_S` | 1200 | 床事后冷却（秒） |
| `NIGHT_ANCHOR_MAX_H` / `NIGHT_TOPUP_MAX_H` | 14.0 / 1.5 | 夜间睡眠锚点最长补足（h） |
| 免疫衰减半衰期 | 36h（源码注释） | 病后免疫回落到"不烧"约 43h |
| 皮质醇昼夜基线 | `0.06 + 0.52*exp(-((HH-7.5)/3.2)^2) + 0.05*night` | 早 7:30 前后的晨峰 |
| `body_sense.ITEM_MIN` | 0.12 | 身体部位感受最小显示阈值 |
| `body.DEDUP_WINDOW` / `MAX_RECORDS` | 120s / 1500 | 体格记录去重窗口 / 最大条数 |
| `scar.MAX_SCARS` / `MERGE_WINDOW_S` | 24 / 21600 | 事件疤最多条数 / 合并窗口（6h） |
| `SELF_FEED_WINDOW_S` | 12*3600 | `prompt_inject` 回填她自己的话的时间窗（12h） |
| `POST_WANT_THRESHOLD` | 0.45 | 想发朋友圈提示阈值 |
| `lexicon_ext.MAX_WORD_LEN` / `BULK_HINT` | 12 / 20 | 外挂词最长长度 / 批量确认提示 |

> 完整数值参数（`P` 203 项、各模块常量、词表与事件表）见 `docs/spec/params.json`、`docs/spec/events.json`、
> `docs/spec/lexicon_groups.json`。改参数前请先读源码注释（很多常量背后有具体口径说明）。

---

## 4. 三条原则

1. **只给形容词，不给数字**
   `prompt_block()` 给模型的是"多巴胺：偏高（…）""你有点想被他抱着"这类描述，而不是 0.63/0.45；
   给了数字模型容易在聊天里解释激素、出戏，人设会崩。数值只存在于 `vitals.json` 与内部计算里。
2. **一次性事件幂等**
   同一个事件/阶段只结算一次：靠时间戳与标记防重复 ——
   `_ev_at` 冷却、`_morning_day` / `_night_solo_day` / `_accident_day` 等日标记、
   `wake_vitals_day`（同一次醒来周期只给一次昨日日结）、
   `_last_self_ts`（只结算水位之后的新消息，且首次只对水位不补历史）、
   `say_ok` 的 `_say_at`（提示句限频）—— 都要求落盘，否则重启/下一轮会重复触发。
3. **单一事实源**
   所有身体/情绪状态只在 `vitals.json` 一个对象里；子模块（`excretion_pleasure`、`emotion`、
   `body_sense`、`scar`、`body`）共享同一个 dict、通过 `derive/ensure` 挂接或写派生字段，
   不各自维护一份重复状态。`body.json` / `scars.json` / `lexicon_extra.json` 是**旁路档案**，
   与主状态分开存、失败互不拖累。数据路径统一走 `paths.data_path()`，不硬编码。

---

## 5. 关键文件与帮助

- 状态字段/默认值：`docs/spec/state.schema.json`、`docs/spec/defaults.json`
- 响应规则：`docs/spec/events.json`、`docs/spec/emotion.json`、`docs/spec/params.json`
- 词表与命中：`docs/LEXICON.md`、`docs/spec/lexicon_groups.json`
- 注入层：`docs/PROMPT_INJECTION.md`
- 架构/依赖：`docs/ARCHITECTURE.md`
- 复现实验：`python examples/basic_demo.py`、`python -m unittest discover -s tests -v`