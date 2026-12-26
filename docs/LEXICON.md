# 词库命中（Lexicon）

`life_state` 的"词库"负责回答一个问题：**这句话里有没有命中某个判定组？**
它只管"命中 / 不命中"（以及命中了哪个组 / 哪一档），**不管命中之后反应多大**——
数值强度写在 `vitals.EVENTS` 和 `excretion_pleasure.P` 里，加词改不了它们。

词库分三张核心表（外加一张床事进程表），全部支持通过 `data/lexicon_extra.json` 热增删词。

对应源码：

| 模块 | 职责 |
| --- | --- |
| `life_state/lexicon_ext.py` | 读写 `data/lexicon_extra.json`；`load / save / apply_groups / apply_stim / summary` |
| `life_state/lexicon_cmd.py` | 命令行管理台：`ls / add / del / try / stat` + 交互菜单 |
| `life_state/vitals.py` | `_GROUPS_BASE`（其它判定组）+ `_Scan` / `_Lexicon` 命中判定 |
| `life_state/excretion_pleasure.py` | `STIM_RULES`（快感刺激档位）、`GO_GROUPS`（如厕）、`SEX_GROUPS`（床事进程） |

> 表中数量为当前出厂源码的统计值，以 `len(...)` 实际为准（改源码后请重新统计）。

---

## 1. 三张表

### 1.1 `excretion_pleasure.STIM_RULES` —— 快感刺激档位（9 档 / 135 词）

**有序**元组 `((档位名, (词…)), …)`，顺序 = 优先级（由强到弱）。一句话只记**命中的第一档**。

| 档位 | 中文含义 | 示例词 | 词数 |
| --- | --- | --- | --- |
| `w_explicit` | 直白（那件事本身） | 插进去、抽插、内射 | 15 |
| `w_strong` | 已经在那件事里 | 别停、继续、用力 | 10 |
| `w_mouth` | 口与舌 | 舔一舔、含住、帮我口 | 19 |
| `w_mid` | 明确的亲密动作 | 想要你、亲我、吻我、抱紧 | 25 |
| `w_undress` | 脱与场景 | 脱掉、光着、床上等我 | 15 |
| `w_body` | 身体与状态 | 摸胸、大腿根、湿透了 | 22 |
| `w_soft` | 撩拨 | 撩你、坐我腿上、贴着 | 11 |
| `w_daily` | 日常亲昵 | 抱抱、亲亲、贴贴 | 8 |
| `w_hint` | 暗示与氛围 | 想你、陪我、看着我 | 10 |

- 另有降温表 `STIM_COOL`（不要 / 别碰 / 累了 / 改天 …），以及白名单 `STIM_SAFE`（别停 / 不要停 / 别走 / 再一会）防止降温词误伤——**这两张不在外挂词表里**。
- 每档的实际进账量在 `excretion_pleasure.P[档位名]`；改词不改量。

### 1.2 `excretion_pleasure.GO_GROUPS` —— 如厕（10 组 / 79 词）

普通字典 `组名 → 词元组`。

| 组名 | 中文含义 | 示例词 | 词数 |
| --- | --- | --- | --- |
| `go_void` | 如厕·排尿 | 尿尿、尿急、小号、解小手 | 7 |
| `go_stool` | 如厕·排便 | 大便、拉屎、上大号、蹲坑 | 11 |
| `go_generic` | 如厕·泛称 | 厕所、洗手间、去方便、解手 | 8 |
| `go_hold` | 如厕·憋着 | 憋着、再忍忍、憋不住 | 6 |
| `go_plan` | 如厕·计划 | 等下、待会儿、一会儿 | 16 |
| `go_done` | 如厕·完成 | 去了、去完了、上完了 | 9 |
| `go_self` | 如厕·自己解决 | 自己弄了、自己解决了、夹了夹腿 | 8 |
| `go_done_void` | 完成 + 排尿 | 尿完、尿好、小号完 | 4 |
| `go_done_stool` | 完成 + 排便 | 拉完、拉好、大号完 | 4 |
| `go_neg` | 如厕·否定 | 不去、不想去、没尿、不用去 | 6 |

### 1.3 `vitals._GROUPS_BASE` —— 其它判定组（29 组 / 338 词）

普通字典 `组名 → 词元组`；由 `vitals._GROUPS` 生成 `_GROUPS_BASE` 作为出厂快照（外挂词表每次从它重算）。

| 组名 | 中文含义 | 示例词 | 词数 |
| --- | --- | --- | --- |
| `drink` | 喝水 | 喝水、喝了水、吨吨、解渴 | 28 |
| `meal` | 吃饭 | 吃饭、吃了、吃完了、吃撑 | 44 |
| `praise` | 被夸 | 可爱、好看、厉害、爱你 | 9 |
| `scold` | 被凶 | 烦、闭嘴、滚、讨厌 | 9 |
| `hug` | 被抱 | 抱抱、抱一下、亲亲、贴贴 | 7 |
| `intimate` | 他给亲密 | 亲我、吻我、亲嘴、抱紧 | 18 |
| `intimate_her` | 她给的亲密 | 亲你、吻你、摸你 | 5 |
| `sorry` | 道歉 | 对不起、抱歉、我错了 | 6 |
| `threat` | 威胁 | 关掉你、不要你了、删了你 | 7 |
| `death` | 死亡话题 | 死了、想死、自杀 | 13 |
| `danger` | 人身危险 | 打劫、抢劫、绑架 | 11 |
| `weapon` | 武器 | 刀、枪、匕首、绳子 | 7 |
| `violence` | 暴力动作 | 架住、抵着、砍、捅 | 20 |
| `body` | 身体部位 | 脖子、喉咙、头发、脸 | 7 |
| `kin` | 家人 | 你爸、你妈、爸爸、妈妈 | 7 |
| `goodnight` | 晚安/去睡 | 晚安、睡了、睡觉、躺下 | 20 |
| `sleep_req` | 让她睡 | 睡吧、睡一会儿、一起睡 | 11 |
| `hit_her` | 挨打 | 打你、揍你、扇你、踢你 | 12 |
| `feed` | 喂她 | 喂你、喂我、塞你嘴里 | 7 |
| `med` | 吃药 | 吃药、吃了药、止痛药、布洛芬 | 15 |
| `heat` | 热敷 | 热敷、敷一下、暖宝宝、热水袋 | 13 |
| `rub` | 揉/按 | 揉揉、揉一下、按按 | 10 |
| `cold` | 冷敷 | 冷敷、冰敷、冰袋 | 10 |
| `pain_headache` | 头疼 | 头疼、头痛、偏头痛 | 3 |
| `pain_stomach` | 胃疼/肚子疼 | 胃疼、胃痛、肚子疼 | 5 |
| `pain_throat` | 嗓子疼 | 嗓子疼、喉咙痛、嗓子哑 | 4 |
| `pain_sore` | 酸疼 | 腰酸、腿酸、浑身疼 | 7 |
| `pain_injury` | 磕碰扭伤 | 撞到、磕到、扭到、崴了 | 8 |
| `pain_hit` | 挨打后的疼 | 打我、揍我、扇我、拧我 | 15 |

> `pain_*` 组在 `vitals.py` 里由 `PAIN_WORDS` 循环挂进 `_GROUPS`，所以组名以 `pain_` 开头、顺序即优先级。

### 1.4 附：`excretion_pleasure.SEX_GROUPS` —— 床事进程（44 组 / 400 词）

`_SEX_BASE` 是出厂快照，`sex_groups()` 同样用 `lexicon_ext.apply_groups` 合并外挂词表（热生效）。
组名形如 `sex_pen`、`sex_pose_doggy`、`sex_spot_clit`、`sex_place_bed`、`sex_her_act` 等，
`lexicon_cmd ls` 也会把它们列出来（中文名见 `lexicon_cmd.CN`）。本表主要在床事场景推进中使用，
`lexicon_cmd add/del` 对它的用法与其它组完全一致。

---

## 2. 外挂词表 `data/lexicon_extra.json`

路径来自 `life_state.paths.data_path("lexicon_extra.json")`（可用环境变量 `LIFE_STATE_DATA` 改变数据目录，
`paths.data_dir()` 在 import 时读取，换目录请在新进程/重绑常量后使用）。

### 2.1 Schema

```json
{
  "schema": 1,
  "add":  {"drink": ["咕咚咕咚"], "w_mid": ["蹭蹭"]},
  "drop": {"w_mid": ["咬"], "drink": ["喝水"]}
}
```

- `schema`：固定 `1`（`lexicon_ext.SCHEMA`）。
- `add`：键是已有的组名/档位名（`vitals._GROUPS_BASE`、`STIM_RULES` 档位、`GO_GROUPS` 组、`SEX_GROUPS` 组），
  也可以是**新组名**（`apply_groups` 会把它作为新组加入；`apply_stim` 也会把未见过的键作为新档位追加到末尾）。值是要加的词列表。
- `drop`：从"出厂表 + add"里剔除的词列表；只影响匹配，不改源码。
- 同一个词在列表中重复写不会重复计入（`save` 用 `dict.fromkeys` 去重，`apply_*` 也会跳过已有词）。
- 坏 JSON / 缺字段 → `load()` 当作空外挂词表（返回 `({}, {})`），不影响启动。
- 删掉这个文件 → 回到纯出厂词表。

### 2.2 读写与热更新

- `lexicon_ext.load(force=False)` 按 `(mtime, size)` 缓存，文件不变时几乎零开销；文件一变，下一次调用就重读。
- `lexicon_ext.save(add, drop)` 先写 `lexicon_extra.json.tmp` 再 `os.replace`（原子替换），随后强制刷新缓存。
- `vitals._Scan()` 每次初始化都会调一次 `vitals.refresh_lexicon()`：把 `_GROUPS_BASE` 与外挂词表合并成
  `_GROUPS` 并重建 `_Lexicon` 索引（**变了才重建**，返回是否变化）。
- `excretion_pleasure.stim_rules() / go_groups() / sex_groups()` 每次调用都向 `lexicon_ext.load()` 取当前
  `add/drop`（对象身份不变则复用缓存结果），文件一变下一次调用就合并新词。
- `lexicon_cmd add/del` 写完文件后显式调用 `V.refresh_lexicon(force=True)`。
- 结论：**加/删词后不用重启服务/进程，下一句话即按新词表判定。**

### 2.3 `lexicon_ext` 函数一览

| 函数 | 说明 |
| --- | --- |
| `ensure() -> dict` | 文件不存在就写一份空表（幂等，不覆盖已有内容），返回 `load()` |
| `load(force=False) -> (add, drop)` | 读外挂词表（mtime 缓存）；坏文件按空处理 |
| `save(add, drop) -> None` | 归一化、去重、原子落盘、刷新缓存 |
| `apply_groups(base: dict) -> dict` | 把 add/drop 并到 `组名→词序列` 上，返回**新** dict（不改 base） |
| `apply_stim(base) -> tuple` | 把 add/drop 并到 `((档位,(词…)),…)`，保持原顺序，返回**新** tuple |
| `summary() -> dict` | `path / exists / add_groups / add_words / drop_words / add / drop` |

常量：`PATH`（数据文件路径）、`SCHEMA = 1`、`MAX_WORD_LEN = 12`、`BULK_HINT = 20`。

---

## 3. CLI：`python -m life_state.lexicon_cmd ...`

数据目录同样由 `LIFE_STATE_DATA` 决定；默认是仓库根 `data/`。

| 子命令 | 说明 |
| --- | --- |
| `ls [组名]` | 列出所有组（或指定一组）的出厂词、外挂词、剔除词；带中文名与数量标签 |
| `add [-y] 组名 词1 [词2 …]` | 加词。默认先打印预检清单（新增/重复/超长/恢复；若 `data/messages/*.json` 存在则附"近 7 天命中"），交互终端下等 `y` 确认才写；加 `-y`（或 `--yes` / `!`）直接写 |
| `del 组名 词1 [词2 …]` | 删词：若词在 `add` 里就从 `add` 移走；若是出厂词则记进 `drop`；写完立即 `refresh_lexicon(force=True)` |
| `try 一句话` | 试句：分别打印【刺激档位】【判定成立 / 被否定或例外吃掉】【如厕】【床事进程】的命中结果 |
| `stat [天数]` | 统计 `data/messages/*.json` 里近 N 天（默认 7）"他"的消息中刺激词表的命中条数与各档分布；目录/文件不存在时只提示不报错 |
| 无参数 | 交互终端进菜单（1 看词表 / 2 加词 / 3 删词 / 4 试句 / 5 命中率 / 6 词表位置 / 0 退出）；非交互环境（`stdin` 非 tty 或 EOF）直接打印菜单/提示后退出，不会卡住或崩溃 |

使用示例：

```bash
# 在仓库根目录，数据目录用环境变量隔离
LIFE_STATE_DATA=./_tmp_data python -m life_state.lexicon_cmd ls
LIFE_STATE_DATA=./_tmp_data python -m life_state.lexicon_cmd ls drink
LIFE_STATE_DATA=./_tmp_data python -m life_state.lexicon_cmd add -y drink 咕咚咕咚
LIFE_STATE_DATA=./_tmp_data python -m life_state.lexicon_cmd try 咕咚咕咚
LIFE_STATE_DATA=./_tmp_data python -m life_state.lexicon_cmd del drink 咕咚咕咚
LIFE_STATE_DATA=./_tmp_data python -m life_state.lexicon_cmd stat 7
```

Windows PowerShell 写法：`$env:LIFE_STATE_DATA="$PWD\_tmp_data"; python -m life_state.lexicon_cmd ls`。

加词预检的几条规则（`lexicon_cmd.plan_add`）：

- 长度超过 `MAX_WORD_LEN`（12 字）的不收（标为"太长"）；
- 已在出厂词/当前外挂词里的不重复加（"本来就有"）；
- 之前被 `drop` 的词再加 = 从 `drop` 放回（"恢复"）；
- 两字以内的新词会提示容易误伤；近 7 天语料命中 ≥ 20 条会提示范围偏宽；
- 一次新增 ≥ `BULK_HINT`（20）条会提示确认不是误粘。
- `add` 不带 `-y` 且非交互（管道/被程序调用）时**只预览不落盘**；读不到确认也不写。

---

## 4. 边界（很重要）

1. **只管命不命中，不管反应强度**：命中了哪个组决定走哪条分支，增量/阈值在
   `vitals.EVENTS`、`excretion_pleasure.P`、`vitals.react()` 里，改 `lexicon_extra.json` 改不动。
2. **新词不继承 `_EXCLUDE_NEAR` 误伤保护**：`vitals._EXCLUDE_NEAR` / `_EXCLUDE_WIDE` /
   `_EXCLUDE_CLAUSE` 是按原词逐词写的例外表；外挂加进来的新词没有对应条目。
   两个字的词尤其要小心（如"咬"曾把"咬了一口"算成撩拨）。
3. **匹配是"子串包含"而非分词**：`if w in text`。新词若是另一个词的子串（或反之）会一起命中。
   例如把 `吨吨` 已在 `drink` 里时，再加 `吨吨吨` 并不会带来新行为——原词已能命中。
4. **`drop` 只影响外挂合并结果**：`_GROUPS_BASE` / `STIM_RULES` / `_GO_BASE` / `_SEX_BASE` 这些出厂快照不会变；
   删掉 `lexicon_extra.json` 即完全回到出厂词表。
5. **顺序有意义**：`STIM_RULES` 是优先级列表（一句只取最高档）；`vitals._GROUPS_BASE` 的 `pain_*`
   顺序即"一句只记最明确的一种"的优先级；`apply_stim` 不会打乱已有档位顺序，新档位只能追加到末尾。
6. **只看当前生效的数据目录**：路径在 `import life_state.*` 时由 `LIFE_STATE_DATA` 决定；
   一个进程里换数据目录需要重新绑定模块常量或起新进程。

---

## 5. 命中判定大致流程（按源码）

### 5.1 `vitals` 判定组（`_Scan` / `_Lexicon`）

1. **归一化** `vitals._norm(text)`：`strip`、去零宽字符（`\u200b`/`\ufeff`）、全角 ASCII（`！`~`～`）转半角、
   全角空格 `\u3000` → 普通空格。**不动中文标点**（分句要用）。
2. **索引**：`_Lexicon(groups)` 把所有词按**字长分桶**（`by_len`），并记录每个词属于哪些组（`groups_of`），
   字长列表按降序（`lens`）。
3. **判定某个组是否成立** `_Scan.has(group, clause=None)`：
   - ① C 级快筛：先 `[w for w in words if w in t]`，整组都没出现直接判否；
   - ② 对候选词逐个 `t.find(w)` 定位（不会预扫描全句）；
   - ③ 位置 `pos` 处要求同时满足：
     - `neg_ok(group, pos)`：同一小句内、命中词前面 `_NEG_WINDOW` 个字符里没有被"不/没/别…"否定
       （"不过/不但/不错…"这类 `_BU_JOIN` 里的"不"不算否定；"别"有特殊的 `_BIE_NOT_NEG` 豁免；
       `hit_her` 组在"就/才/再/要是/如果/敢"等条件句里对"不"有豁免）；
     - 不在 `_EXCLUDE_NEAR[w]` 的 ±2 字符窗口内；
     - 不在 `_EXCLUDE_WIDE[w]` 的 ±5 字符窗口内；
     - 若该组/调用方有 `_EXCLUDE_CLAUSE[group]`（或传入的 `clause`），命中位置所在小句（以 `_CLAUSE_SEP` 分界）
       里不能包含这些排除词；
   - ④ 结果按 `(group, clause)` 缓存到该 `_Scan` 实例的 `_res`。
4. `vitals.react()` 顶部创建一次 `_Scan(t)`（初始化时会触发 `refresh_lexicon()` 检测外挂词表变化），
   之后各分支用 `sc.has("drink")` / `sc.has("meal")` / `sc.has("hug")` / `sc.has("pain_x", clause=PAIN_NEG)` 等取判定结果。

### 5.2 `excretion_pleasure` 刺激档位

1. `_stimulate_word(s, text, now, mul, her)` 依次遍历 `stim_rules()`（= `apply_stim(STIM_RULES)`，保持顺序）；
2. 第一个满足 `any(w in t for w in words)` 的档位胜出 → 进账 `P[档位]` × `w_gain_mul` × 时段乘子
   `_stim_mul(now)` × 重复惩罚 `_stim_repeat` × `mul`（`mul` 可能因"是否她说的/睡着/闸门"被压成 0，`mul<=0` 直接不结算）；
3. 一句只记一档；若没命中任何档位，才检查 `STIM_COOL`（且未命中 `STIM_SAFE`）→ 走降温；
4. 刺激档位匹配用的是原始 `text` 的 `in` 判定，**没有** `vitals._Scan` 那套否定/近邻例外；
   否定与"问句/吊胃口"另由 `_her_initiative`、`_PEN_NO` 等各自分支处理（见 `excretion_pleasure.py`）。

### 5.3 `excretion_pleasure` 如厕与床事

- 如厕：`_go(s, t, now)` 先用 `_negated(t)` 按 `_CLAUSE_SPLIT` 切小句判断"同一小句里既有 `go_neg` 词又有
  `_NEG_CTX` 里的字（去/走/上/排/拉/尿/厕/洗/方/憋/蹲/解）"，命中则整句不算；
  接着按 `go_self` → `go_done_stool` / `go_done_void` → 目的词 `go_stool` / `go_void` / `go_generic` + 计划词 `go_plan`
  （不含 `go_done`）→ 只有 `go_done`（接着 40 分钟内的计划结算）的顺序判定；
  词表来自 `go_groups()`（= `apply_groups(_GO_BASE)`）。
- 床事进程：`sex_groups()`（= `apply_groups(_SEX_BASE)`）按组 `any(w in t ...)` 判定；
  `lexicon_cmd try` 会同时给出是否踩到 `_SEX_NEG` 的提示。

---

## 6. 测试

`tests/test_lexicon.py`（标准库 `unittest`，使用临时 `LIFE_STATE_DATA`，不碰真实数据）：

```bash
python -m unittest discover -s tests -p "test_lexicon.py" -v
```

覆盖：`load/save/apply_groups/apply_stim` 增删合并与新组/坏 JSON 回退；mtime 热更新；
CLI `ls / add -y / add（非交互仅预览）/ del / try / stat / 菜单非交互`；无 `messages` 目录时优雅降级；
`vitals.react` 加词后能命中、删词后不再命中；源码无 active 的 `agent` 导入与个人路径。