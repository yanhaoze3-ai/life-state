# 提示词注入（Prompt Injection）

`life_state.prompt_inject` 把生理引擎算出来的"她此刻的身体 / 情绪"，按群相（QunXiang）
原 `prompt.py` 的口径与落点顺序，结算成可以直接拼进系统提示词（System Prompt）的文本块。

它只做三件事：**结算一轮（run_turn）→ 生成注入物 → 把注入物放进系统提示词（inject）**。
不改任何公式、阈值与文案；原文均照搬原 `prompt.py`。

---

## 1. 口径（为什么这么写）

1. **只给形容词，不给数字**：`vitals.prompt_block()` 产出的生命状态块不暴露激素/水位数值
   —— 给了数字模型容易在对话里解释激素、出戏（原 `prompt.py` 注释口径）。
2. **易变块放在历史之后、紧挨要回的消息**：身体状态每轮都在漂，不能放在稳定前缀里，
   否则会破坏前缀缓存（KV cache）；原 `prompt.py` 在 `【本次唤醒】` 之后拼接 `_vitals_text`。
3. **"她自己的话"与"他说的话"分开喂**：
   - 他说的文本走 `vitals.tick(text=..., who="him")`；
   - 她自己说过的话（吃了 / 喝了 / 哭了…）走 `vitals.react(..., who="her")` 回填，
     否则"我吃了"会被算到他头上或漏掉。
   - ⚠️ 原口径：**吃喝/疼痛等身体词只认 `who="her"`**。
     所以 `run_turn("我喝了水")`（默认 `who="him"`）**不会**降她的渴；
     要验证"她自己喝了水"用 `run_turn("我喝了水", who="her")` 或 `her_texts=["我喝了水"]`。
4. **读 → 漂移 → 反应 → 写 全程同一把进程锁**：`with vitals.locked():`，防止心跳在中间
   存了一份旧快照，把这轮发生的喝水/吃饭/被凶白算。
5. **`prompt_block()` 里有"别每轮都念"的限频记账**（`_say_at`），必须落盘，
   所以本轮末尾要 `vitals.save(vs)`（包括 `prompt_block` 之后那次保存）。
6. **异常不拖垮聊天**：回填她的话、写 `session`、拼 `wake/yesterday` 各自 try/except；
   `tick`/`prompt_block` 正常执行，失败时不要让整轮回复崩掉（调用方可再兜一层）。

---

## 2. 一轮时序（对齐原 `prompt.py` 锁内顺序）

```
now = 本轮时间（不传则 time.time()）
with vitals.locked():
    vs = vitals.tick(now=now, text=他本轮的话, who="him")   # 漂移 + 他对她的反应
    # ↓ 可选：把她自己的话回填进身体（who="her"）
    feed_self_vitals(vs, store=..., chat_key=..., now=now)   # 消息库历史回填（带水位）
    或 feed_self_vitals(vs, texts=["我吃过了"], now=now)      # 显式字符串列表（直接结算）
    for m in session.get("sent") or []:                     # 本轮她刚发出去的
        vitals.react(vs, m.text, now=now, who="her")
    reply_target = int(vs.get("reply_target") or 2)          # 缺省对齐原 prompt.py
    vs["reply_target"] = reply_target
    session["reply_target"] = reply_target                   # 若传了 session dict
    block = vitals.prompt_block(vs, now)                    # 只给形容词的生命状态块
    vitals.save(vs)                                         # 落盘（含 prompt_block 限频记账）
wake_text, yesterday_text = wake_block(vs, session, unread, now)  # 刚睡醒 + 昨日日结
post_text = post_text_for(vs)                               # post_want > 0.45 才给
```

对应原 `prompt.py` 位置（供核对）：

| 环节 | 原 prompt.py 位置 |
| --- | --- |
| `SELF_FEED_WINDOW_S = 12 * 3600` | L1467 |
| `feed_self_vitals` | L1470-1523 |
| tick → 回填 → prompt_block → save → `session["reply_target"]` → post 文案 | L1672-1723 |
| 【刚睡醒】+ 昨日日结（`wake_vitals_day` 同醒来周期一次） | L1768-1796 |
| 【想发点什么】原文 | L1719-1721 |
| 生命状态块落点 `parts.append(_vitals_text)` | L2037-2039 |
| 想发动态落点 `parts.append(_post_text)` | L2086-2087 |

---

## 3. 注入物（按落点顺序）

`build_sections(result)` 返回按原 `prompt.py` 落点排好的非空文本列表：

| 顺序 | 键 | 内容 | 何时出现 |
| --- | --- | --- | --- |
| 1 | `wake_text` | `【刚睡醒】你刚睡醒，脑子还有点沉；他刚才发了 N 条消息你才看到，可以先迷糊地回一句（很短、带困意），不用一口气全答。` | `not asleep` 且 `groggy_until > now` 且 `unread > 0` |
| 2 | `yesterday_text` | `vitals_yesterday.summary()` → `【昨天的身体】…` | 同上迷糊窗口内，且本次醒来周期（`session["wake_vitals_day"] != 今天`）还没给过；有数据才给；给了就写回 session 防重复 |
| 3 | `block` | `vitals.prompt_block(vs)` 产出的生命状态块（只含形容词，不含内部字段名/JSON） | 每轮非空就有 |
| 4 | `post_text` | `【想发点什么】你心里有点想发条朋友圈（说说自己这会儿的状态就行，一句话，别煽情）。想发就用 moments_publish；不想发就略过。` | `float(vs["post_want"]) > 0.45` |

`wake_block(vs, session=None, unread=0, now=None, include_yesterday=True)` 返回
`(wake_text, yesterday_text)` 二元组；`session` 传 `None` 时无状态（每次都按窗口判断）。
日期用 `now` 所在本地日期（真实时间下即当天）。`session["wake_vitals_day"]` 只在真的给了
yesterday 文本时写回；没有昨日数据时返回空串、不占位。

`post_text_for(vs)` 返回 `POST_TEXT` 原文或空串；阈值常量为 `POST_WANT_THRESHOLD = 0.45`。

---

## 4. API

```python
from life_state import prompt_inject as PI
```

| API | 说明 |
| --- | --- |
| `SELF_FEED_WINDOW_S` | `12 * 3600`（秒） |
| `POST_WANT_THRESHOLD` / `POST_TEXT` | `0.45` / 【想发点什么】原文常量 |
| `feed_self_vitals(vs, store=None, texts=None, chat_key="", now=None, limit=20) -> int` | 把她自己刚说过的话回填进身体，返回实际结算条数。见 §5 |
| `post_text_for(vs) -> str` | `post_want > 0.45` 返回 `POST_TEXT`，否则 `""` |
| `wake_block(vs, session=None, unread=0, now=None, include_yesterday=True) -> (str, str)` | 刚睡醒提示 + 昨日日结 |
| `run_turn(text="", who="him", now=None, her_texts=None, store=None, chat_key="", session=None, unread=0, include_wake=True, include_yesterday=True) -> dict` | 一轮完整结算；返回 dict：`state / block / post_text / wake_text / yesterday_text / reply_target / sections` |
| `build_sections(result) -> list[str]` | 按 `wake_text → yesterday_text → block → post_text` 顺序过滤空串 |
| `inject(system_prompt, block_or_sections, *, slot="{{VITALS}}", mode="auto") -> str` | 把块拼进系统提示词。见 §6 |

`run_turn` 返回值：

```python
{
  "state": {...},            # 结算后的 vitals 状态（已 save）
  "block": "【生命状态】...", # vitals.prompt_block() 文本，可能 ""
  "post_text": "" or POST_TEXT,
  "wake_text": "" or "【刚睡醒】...",
  "yesterday_text": "" or "【昨天的身体】...",
  "reply_target": 2,         # int，>=1；同步写进 session["reply_target"]
  "sections": [...],         # build_sections(上面的结果)
}
```

---

## 5. `feed_self_vitals` 详细口径

兼容三种输入（优先级：`texts` > `store`）：

1. `store`：具有 `.recent(chat_key, limit=limit)` 方法，返回消息 dict 列表
   `{"self": bool, "text": str, "ts": 毫秒}`（原 YunXiang 风格消息库）。
2. `texts`：字符串列表（她自己刚说过的话）——**直接按 `now` 结算**，每条
   `vitals.react(vs, txt, now=now, who="her")`，并推进 `_last_self_ts = max(旧, now*1000)`；
   不受"首次只对水位"限制（调用方已经明确把它当本轮刚说的话）。
3. `texts`：消息 dict 列表（带 `self/text/ts`）——按历史消息处理，规则同 `store`。

历史消息（`store` 或消息 dict 列表）保留原 `prompt.py` 两条铁律：

- **铁律①：水位 `_last_self_ts` 只随"结算过的"前进**。被时间窗挡掉
  （`now - ts/1000 > SELF_FEED_WINDOW_S`，即超过 12 小时）的消息不结算、也**不推水位**；
  否则那条账就永远丢了。
- **铁律②：第一次跑只对水位、不补历史**。`_last_self_ts` 为 0 时，只把它设为最近一条
  `self=True` 消息的 `ts`，返回 `0`，不 react（防止一装上就连吃五顿饭）。

其它细节：

- 跳过空文本与以 `[` 开头的消息（表情/系统占位）；
- 回填过程中不允许把 `_talk_at` / `last_msg` 往回拨（回填是补账，不能让她被判成"几小时没人理"）；
- 结算统一 `vitals.react(vs, txt, now=ts/1000.0, who="her")`；单条失败跳过继续；
- `texts` 显式字符串没有时间戳，按 `now` 结算且 `now` 不会落在 12 小时窗外。

---

## 6. `inject()` 规则

```python
inject(system_prompt: str, block_or_sections, *, slot="{{VITALS}}", mode="auto") -> str
```

- `block_or_sections` 可以是：
  - `str`：单个文本块；
  - `list/tuple[str]`：按顺序以空行（`\n\n`）拼接，丢空串；
  - `dict`：优先取 `result["sections"]`；否则按 `build_sections(result)` 顺序取
    `wake_text/yesterday_text/block/post_text`。
- **空块原样返回** `system_prompt`（不删占位符）。
- `mode="auto"`（默认）：
  - `system_prompt` 里有 `slot` ⇒ 用文本替换占位符（全部出现处）；
  - 没有 `slot` ⇒ 追加到末尾（与原内容空一行分隔）。
- `mode="replace"`：只在有 `slot` 时替换，没有就原样返回；
  `mode="append"`：总是追加。
- **幂等**：追加模式下若目标文本已经包含在 `system_prompt` 里，不再重复拼接；
  `system_prompt` 为空（或全空白）时直接把块当结果返回。

示例：

```python
sp = "你是她。下面是你此刻的身体感受：\n{{VITALS}}\n请自然回应，不要提数值。"
out = PI.inject(sp, res)                  # res 来自 PI.run_turn(...)
# 没有占位符也可以：
out2 = PI.inject("你是她。", res["block"])
# 只想追加特定段落：
out3 = PI.inject("你是她。", res["sections"], mode="append")
```

---

## 7. 用法示例

### 7.1 最简一轮

```python
import os
os.environ["LIFE_STATE_DATA"] = "./_dev_data"     # 首次运行前设置；隔离数据目录
from life_state import prompt_inject as PI

res = PI.run_turn("我喝了水", who="her")           # 原口径：她自己的话用 who="her"
print(res["block"])
print(res["reply_target"], res["post_text"])

system_prompt = PI.inject("你是她。\n{{VITALS}}\n请自然回应。", res)
```

### 7.2 接入聊天主循环（带消息库 / session）

```python
def build_system_prompt(chat_key, his_text, store, session, unread):
    res = PI.run_turn(
        his_text, who="him",
        store=store, chat_key=chat_key,     # 从消息库回填她自己的历史发言
        session=session,                    # 读 sent 列表 / 写 reply_target、wake_vitals_day
        unread=unread,                      # 刚睡醒时提示未读条数
    )
    return PI.inject(BASE_SYSTEM_PROMPT, res), res["reply_target"]
```

### 7.3 只想单独用某一段

```python
vs = vitals.tick(text="抱抱你", who="him")
block = vitals.prompt_block(vs)
prompt = PI.inject("前缀\n{{VITALS}}\n后缀", block)
```

### 7.4 本轮她刚发了几句话（不需要消息库）

```python
res = PI.run_turn("", now=time.time(), her_texts=["我吃过了", "我喝了水"])
```

---

## 8. 测试

`tests/test_prompt_inject.py`（标准库 `unittest`，临时 `LIFE_STATE_DATA`）：

```bash
python -m unittest discover -s tests -p "test_prompt_inject.py" -v
```

覆盖：

- `feed_self_vitals`：字符串列表直接结算（who="her" 生效、`_last_self_ts` 推进）；
  store 首次只对水位不补历史；水位之后新消息结算；超 12 小时太旧不结算且不推水位；
  `_talk_at` / `last_msg` 不回拨；消息 dict 列表路径；无输入返回 0。
- `run_turn`：她喝水（`who="her"`）后 `thirst` 下降、`block` 非空、`reply_target` 为 int、已落盘；
  默认 `who="him"` 的"我喝了水"不降她的渴（原口径）；`her_texts` 回填；
  store 回填 + `session["sent"]` 回填 + `session["reply_target"]` 写回；
  【刚睡醒】未读条数 / 昨日日结同醒来周期只给一次 / `include_yesterday=False` 抑制。
- `build_sections` 顺序与空串过滤。
- `wake_block`：需同时满足 `groggy_until > now`、未睡、`unread>0`；`wake_vitals_day` 只写一次；
  `session=None` 无状态可用。
- `post_text_for`：`post_want` 严格大于 0.45 才给，原文与常量一致。
- `inject`：替换 `{{VITALS}}` 占位符、无占位符追加、空块原样返回、list/dict 输入、
  幂等不重复、自定义 slot、`replace/append` 模式。
- 解耦检查：无 active 的 `agent` 导入、无个人硬编码路径、`__all__` 与常量正确。