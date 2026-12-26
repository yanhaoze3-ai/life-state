# -*- coding: utf-8 -*-
"""导出机器可读规范（docs/spec/*.json）—— 给"用 AI 移植成其它语言/插件"用。

用法（仓库根目录，已包含完整 life_state 包）：
    python tools/export_spec.py
    python tools/export_spec.py --out docs/spec

开发/分室试跑时可以把包含完整 life_state 包的目录放到 LIFE_STATE_SRC：
    LIFE_STATE_SRC=./_check python tools/export_spec.py --out docs/spec

纯标准库；只 import 已交付的 life_state 模块，不写任何状态数据（只读常量与 `_defaults()`）。
输出（全部 UTF-8、无 BOM、2 空格缩进、中文不转义）：
    state.schema.json     —— 状态对象的 JSON Schema（字段/类型/默认值，来自 vitals._defaults() 与 excretion_pleasure.defaults()）
    defaults.json         —— vitals 与 excretion_pleasure 的完整默认状态
    lexicon_groups.json   —— 词表：_GROUPS_BASE / STIM_RULES / GO_GROUPS / SEX_GROUPS / STIM_COOL / STIM_SAFE / PAIN_WORDS
    events.json           —— 事件反应表：vitals.EVENTS / excretion_pleasure.EVENTS / 疼痛参数
    emotion.json          —— 情绪层：EMOTIONS / BLEND_FAMILY / LEVELS / EFFECTS
    params.json           —— 数值参数：excretion_pleasure.P + 各模块重要常量/阈值
    manifest.json         —— 本目录产物清单与统计（供移植时核对）
"""
from __future__ import annotations

import argparse
import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)


def _setup_path():
    src = (os.environ.get("LIFE_STATE_SRC") or "").strip()
    if src:
        sys.path.insert(0, os.path.abspath(src))
    else:
        sys.path.insert(0, _ROOT)


def _jsonable(obj, _depth=0):
    """把元组/集合等转成可 JSON 序列化的结构；不能序列化的返回 (False, None)。"""
    if _depth > 12:
        return False, None
    if obj is None or isinstance(obj, (bool, int, float, str)):
        if isinstance(obj, float):
            if obj != obj or obj in (float("inf"), float("-inf")):
                return False, None
        return True, obj
    if isinstance(obj, (list, tuple)):
        out = []
        for x in obj:
            ok, v = _jsonable(x, _depth + 1)
            if not ok:
                return False, None
            out.append(v)
        return True, out
    if isinstance(obj, (set, frozenset)):
        try:
            items = sorted(obj, key=lambda x: str(x))
        except Exception:
            items = list(obj)
        return _jsonable(items, _depth + 1)
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if not isinstance(k, str):
                k = str(k)
            ok, vv = _jsonable(v, _depth + 1)
            if not ok:
                return False, None
            out[k] = vv
        return True, out
    return False, None


def _write(out_dir, name, data):
    fp = os.path.join(out_dir, name)
    tmp = fp + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2, allow_nan=False)
        fh.write("\n")
    os.replace(tmp, fp)
    return fp


def _jtype(v):
    if isinstance(v, bool):
        return "boolean"
    if isinstance(v, int):
        return "integer"
    if isinstance(v, float):
        return "number"
    if isinstance(v, str):
        return "string"
    if isinstance(v, list):
        return "array"
    if isinstance(v, dict):
        return "object"
    return "null"


def _collect_constants(allowlist, skipped):
    """从 allowlist {模块显示名: (模块对象, [常量名...])} 收集可序列化常量。"""
    out = {}
    for mname, (mod, names) in allowlist.items():
        if mod is None:
            continue
        got = {}
        for n in names:
            if not hasattr(mod, n):
                continue
            ok, val = _jsonable(getattr(mod, n))
            if ok:
                got[n] = val
            else:
                skipped.append("%s.%s（不可序列化）" % (mname, n))
        if got:
            out[mname] = got
    return out


def export(out_dir=None):
    _setup_path()
    out_dir = out_dir or os.path.join(_ROOT, "docs", "spec")
    os.makedirs(out_dir, exist_ok=True)
    skipped = []
    manifest = {"generator": "tools/export_spec.py", "files": {}}

    import life_state
    from life_state import vitals as V
    from life_state import excretion_pleasure as X
    from life_state import emotion as E
    from life_state import body_sense as BS
    from life_state import body as B
    from life_state import scar as S
    from life_state import vitals_yesterday as VY
    from life_state import life_bridge as LB
    from life_state import lexicon_ext as LX
    from life_state import config as CFG

    mods_opt = {}
    for mname in ("prompt_inject", "paths"):
        try:
            mods_opt[mname] = __import__("life_state." + mname, fromlist=[mname])
        except Exception as e:  # noqa: BLE001
            skipped.append("life_state.%s（导入失败：%s）" % (mname, e))
            mods_opt[mname] = None
    PI = mods_opt.get("prompt_inject")
    PATHS = mods_opt.get("paths")

    # ── 1) defaults.json ────────────────────────────────────────────
    v_def_raw = V._defaults()
    ok_v, v_def = _jsonable(v_def_raw)
    if not ok_v:
        raise RuntimeError("vitals._defaults() 含不可序列化值")
    try:
        x_def_raw = X.defaults()
    except Exception:
        x_def_raw = {}
    ok_x, x_def = _jsonable(x_def_raw)
    if not ok_x:
        x_def = {}
        skipped.append("excretion_pleasure.defaults()（不可序列化）")
    defaults = {
        "_note": "vitals 的完整默认状态；excretion_pleasure.defaults() 是排泄/快感子系统的默认字段（会并入同一状态对象）",
        "vitals": v_def,
        "excretion_pleasure": x_def,
    }
    _write(out_dir, "defaults.json", defaults)
    manifest["files"]["defaults.json"] = {
        "vitals_keys": len(v_def), "excretion_pleasure_keys": len(x_def),
        "roles": "默认状态（新状态的初始值）",
    }

    # ── 2) state.schema.json ───────────────────────────────────────
    merged_def = {}
    merged_def.update(v_def)
    merged_def.update(x_def)
    props = {}
    for k in sorted(merged_def.keys()):
        v = merged_def[k]
        p = {"type": _jtype(v), "default": v}
        if k == "emotion_level":
            p["description"] = "当前情绪主标签（中文形容词）"
        elif k == "pain_src":
            p["description"] = "疼痛账本：{部位: {v: 强度, at: 时间戳}}"
        elif k == "body_sense":
            p["description"] = "身体部位感受派生块（由 body_sense.derive 写入）"
        elif k == "emotion":
            p["description"] = "情绪层派生块（由 emotion.compute 写入）"
        props[k] = p
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "life-state/state.schema.json",
        "title": "life_state state (vitals.json)",
        "description": "生命状态对象（vitals.json）的字段、类型与初始默认值；额外键允许存在。",
        "type": "object",
        "properties": props,
        "additionalProperties": True,
        "x-source": "life_state.vitals._defaults() + life_state.excretion_pleasure.defaults()",
        "x-note": "数值型字段多在 0..1（core_temp 摄氏度、heart_rate bpm、时间戳为 Unix 秒）；派生字段 heart_load/breath_load/emotion/body_sense/reply_target 运行时写入。",
    }
    _write(out_dir, "state.schema.json", schema)
    manifest["files"]["state.schema.json"] = {
        "properties": len(props),
        "roles": "状态字段类型与默认值（移植时据此生成默认状态/校验）",
    }

    # ── 3) lexicon_groups.json ─────────────────────────────────────
    def _map_lists(d):
        ok, val = _jsonable({k: list(v) for k, v in (d or {}).items()})
        return val if ok else {}

    stim_rules = []
    for k, ws in getattr(X, "STIM_RULES", ()):
        ok, val = _jsonable([k, list(ws)])
        if ok:
            stim_rules.append(val)
        else:
            skipped.append("STIM_RULES.%s" % k)
    pain_words = []
    for item in getattr(V, "PAIN_WORDS", ()):
        ok, val = _jsonable(item)
        if ok:
            pain_words.append(val)
    lex = {
        "groups_base": _map_lists(getattr(V, "_GROUPS_BASE", {})),
        "stim_rules": stim_rules,                       # [[档位名, [词...]], ...] 顺序 = 优先级
        "stim_cool": _jsonable(list(getattr(X, "STIM_COOL", ())))[1] or [],
        "stim_safe": _jsonable(list(getattr(X, "STIM_SAFE", ())))[1] or [],
        "go_groups": _map_lists(getattr(X, "GO_GROUPS", {})),
        "sex_groups": _map_lists(getattr(X, "SEX_GROUPS", {})),
        "pain_words": pain_words,                       # [[部位, [词...], 权重], ...]
    }
    _write(out_dir, "lexicon_groups.json", lex)
    manifest["files"]["lexicon_groups.json"] = {
        "groups_base": len(lex["groups_base"]),
        "groups_base_words": sum(len(v) for v in lex["groups_base"].values()),
        "stim_rules": len(lex["stim_rules"]),
        "stim_rules_words": sum(len(v[1]) for v in lex["stim_rules"]),
        "go_groups": len(lex["go_groups"]),
        "go_groups_words": sum(len(v) for v in lex["go_groups"].values()),
        "sex_groups": len(lex["sex_groups"]),
        "sex_groups_words": sum(len(v) for v in lex["sex_groups"].values()),
        "roles": "出厂词表（外挂词表 lexicon_extra.json 通过 add/drop 合并）",
    }

    # ── 4) events.json ─────────────────────────────────────────────
    events = {}
    for name, val in (
        ("vitals_events", getattr(V, "EVENTS", {})),
        ("excretion_events", getattr(X, "EVENTS", {})),
        ("pain_parts", getattr(V, "PAIN_PARTS", {})),
        ("pain_label", getattr(V, "PAIN_LABEL", {})),
        ("pain_quality", getattr(V, "PAIN_QUALITY", {})),
        ("pain_ease", getattr(V, "PAIN_EASE", {})),
        ("pain_neg", getattr(V, "PAIN_NEG", ())),
        ("ease_label", getattr(V, "EASE_LABEL", {})),
        ("ease_max", getattr(V, "EASE_MAX", None)),
    ):
        ok, v = _jsonable(val)
        if ok:
            events[name] = v
        else:
            skipped.append("events.%s" % name)
    _write(out_dir, "events.json", events)
    manifest["files"]["events.json"] = {
        "vitals_events": len(events.get("vitals_events") or {}),
        "excretion_events": len(events.get("excretion_events") or {}),
        "pain_parts": len(events.get("pain_parts") or {}),
        "roles": "事件 → 字段增量表、疼痛参数",
    }

    # ── 5) emotion.json ────────────────────────────────────────────
    emo = {}
    ok, v = _jsonable(list(getattr(E, "EMOTIONS", ())))
    if ok:
        emo["emotions"] = v
    for name, val in (
        ("blend_family", getattr(E, "BLEND_FAMILY", {})),
        ("levels", getattr(E, "LEVELS", ())),
        ("effects", getattr(E, "EFFECTS", {})),
    ):
        ok, v = _jsonable(val)
        if ok:
            emo[name] = v
        else:
            skipped.append("emotion.%s" % name)
    _write(out_dir, "emotion.json", emo)
    manifest["files"]["emotion.json"] = {
        "emotions": len(emo.get("emotions") or []),
        "levels": len(emo.get("levels") or []),
        "roles": "情绪名/家族/强度档/各情绪对行为倾向的效果",
    }

    # ── 6) params.json ─────────────────────────────────────────────
    consts = _collect_constants({
        "vitals": (V, [
            "MAX_HOURS", "SLEEP_DEBT_PER_UNIT", "SLEEP_CYCLE_MIN", "SLEEP_STAGE_BOUNDS",
            "AUTO_DRINK_AT", "AUTO_EAT_AT", "AROUSAL_TAU_H", "AROUSAL_GAIN",
            "CAFFEINE_TAU_H", "CAFE_SLEEPY_DAMP", "SATIATION_TAU_H",
            "POST_MEAL_CAP", "POST_MEAL_FREE_H", "POST_MEAL_HOLD_H",
            "SICK_P", "SICK_P_MAX", "SICK_DEBT_GATE", "EASE_MAX",
            "LOCK_WAIT_S", "NIGHT_ANCHOR_MAX_H", "NIGHT_TOPUP_MAX_H",
            "PAD_NOTICE_AT", "PAD_SOAK_RATE", "CRY_AFTER_S", "CRY_DELUGE_S",
            "CRY_HOLD_S", "CRY_SOB_S", "CRY_SOOTHE_CD", "CRY_SOOTHE_S",
            "CRY_TIRED_S", "MOAN_ASK_S", "SEX_COOLDOWN_S", "_NEG_WINDOW",
        ]),
        "excretion_pleasure": (X, ["P"]),
        "emotion": (E, ["LEVELS"]),
        "body_sense": (BS, ["ITEM_MIN", "PART_CN", "PHASE_CN", "PHASES", "STATE_KEYS"]),
        "body": (B, ["RANGE", "HEIGHT_RANGE", "DEDUP_WINDOW", "MAX_RECORDS", "NUM_KEYS", "SCHEMA"]),
        "scar": (S, ["CUE_WORDS", "BENIGN_WORDS", "MAX_SCARS", "MERGE_WINDOW_S", "_SEV_HARD", "_SEV_MID"]),
        "vitals_yesterday": (VY, ["MAX_CHARS"]),
        "life_bridge": (LB, ["LIMITS"]),
        "lexicon_ext": (LX, ["SCHEMA", "MAX_WORD_LEN", "BULK_HINT"]),
        "config": (CFG, ["_DEFAULTS"]),
    }, skipped)
    if PI is not None:
        ok, val = _jsonable({
            "SELF_FEED_WINDOW_S": getattr(PI, "SELF_FEED_WINDOW_S", None),
            "POST_WANT_THRESHOLD": getattr(PI, "POST_WANT_THRESHOLD", None),
            "POST_TEXT": getattr(PI, "POST_TEXT", None),
        })
        if ok:
            consts["prompt_inject"] = val
    params = {
        "_note": "数值参数/阈值/枚举；键名与源码常量一致，移植时逐项对照。",
        "by_module": consts,
    }
    _write(out_dir, "params.json", params)
    manifest["files"]["params.json"] = {
        "modules": sorted(consts.keys()),
        "P_keys": len((consts.get("excretion_pleasure") or {}).get("P") or {}),
        "roles": "排泄/快感 P 参数表与各模块重要常量",
    }

    # ── 7) manifest.json ───────────────────────────────────────────
    manifest["life_state_version"] = getattr(life_state, "__version__", "")
    manifest["skipped"] = skipped
    _write(out_dir, "manifest.json", manifest)
    return out_dir, manifest


def main(argv=None):
    ap = argparse.ArgumentParser(description="导出 life_state 机器可读规范到 docs/spec/*.json")
    ap.add_argument("--out", default=None, help="输出目录（默认 <repo>/docs/spec）")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    out_dir, manifest = export(args.out)
    if not args.quiet:
        print("已导出到：%s" % out_dir)
        for name, info in manifest["files"].items():
            print("  - %-22s %s" % (name, json.dumps(info, ensure_ascii=False)))
        if manifest.get("skipped"):
            print("已跳过（不可序列化/缺模块）：")
            for s in manifest["skipped"]:
                print("  · %s" % s)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())