#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""班级日报数据合并工具（纯标准库，Python 3.9+）。

唯一真源是 data/briefs.json；本脚本只做三件事：
  1. 校验并合并某一天的 payload（同日覆盖，幂等）
  2. 缺 id 的条目按内容哈希派生（列表重排不丢勾选）
  3. 公开版名字脱敏 + 手机号告警

校验失败不写任何文件；写入用临时文件 + os.replace，避免半截文件。
"""

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DATA = os.path.join(ROOT, "data", "briefs.json")

STATUSES = ("full", "no_messages", "attachments_only")

# 公开版脱敏：词表放在仓库外的本地文件，避免真名随公开库泄露。
# 格式：每行 "真名<TAB>替换名"，空行与 # 开头忽略。
# 找不到词表时退化为「不替换」并在 stderr 告警——宁可少替换也要让人看见。
ANON_FILE = os.environ.get(
    "CLASS_BRIEF_ANON_FILE",
    os.path.join(os.path.expanduser("~"), ".config", "duomi-daily", "anon.tsv"),
)


def load_anon():
    pairs = []
    try:
        with open(ANON_FILE, "r", encoding="utf-8") as f:
            for line in f:
                line = line.rstrip("\n")
                if not line.strip() or line.lstrip().startswith("#"):
                    continue
                parts = line.split("\t")
                if len(parts) != 2 or not parts[0].strip():
                    continue
                pairs.append((parts[0].strip(), parts[1].strip()))
    except FileNotFoundError:
        sys.stderr.write(
            "[warn] 未找到脱敏词表 %s，本轮不做名字替换，请人工复核后再推送\n" % ANON_FILE
        )
    except OSError as e:
        sys.stderr.write("[warn] 读取脱敏词表失败：%s\n" % e)
    return tuple(pairs)

PHONE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def now_stamp():
    """Asia/Shanghai 的 YYYY-MM-DD HH:MM（固定 UTC+8，不依赖 tzdata）。"""
    t = time.gmtime(time.time() + 8 * 3600)
    return "%04d-%02d-%02d %02d:%02d" % (t.tm_year, t.tm_mon, t.tm_mday, t.tm_hour, t.tm_min)


def fail(msg):
    raise ValueError(msg)


def load_data(path):
    if not os.path.exists(path):
        return {"schema": 1, "generatedAt": now_stamp(), "timezone": "Asia/Shanghai", "dates": {}}
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        fail("%s 顶层不是对象" % path)
    data.setdefault("schema", 1)
    data.setdefault("timezone", "Asia/Shanghai")
    if not isinstance(data.get("dates"), dict):
        fail("%s 缺少 dates 对象" % path)
    return data


def write_atomic(path, data):
    d = os.path.dirname(path) or "."
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".briefs-", suffix=".json", dir=d)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _str(v, field):
    if v is None:
        return ""
    if not isinstance(v, str):
        fail("%s 必须是字符串，实际 %s" % (field, type(v).__name__))
    return v


def _list(v, field):
    if v is None:
        return []
    if not isinstance(v, list):
        fail("%s 必须是数组，实际 %s" % (field, type(v).__name__))
    return v


def _obj(v, field):
    if not isinstance(v, dict):
        fail("%s 的每一项必须是对象" % field)
    return v


def _item(raw, field):
    o = _obj(raw, field)
    text = _str(o.get("text"), field + ".text").strip()
    if not text:
        fail("%s 的 text 不能为空" % field)
    out = {"text": text}
    iid = o.get("id")
    if isinstance(iid, str) and iid.strip():
        out["id"] = iid.strip()
    else:
        out["id"] = hashlib.md5(text.encode("utf-8")).hexdigest()[:8]
    return out


def build_entry(date, payload):
    """校验 payload 并归一化成写入 briefs.json 的条目。"""
    if not isinstance(payload, dict):
        fail("payload 顶层必须是对象")

    pdate = payload.get("date")
    if pdate is not None:
        pdate = _str(pdate, "date")
        if pdate != date:
            fail("payload.date=%s 与 --date %s 不一致" % (pdate, date))

    status = payload.get("status")
    if status not in STATUSES:
        fail("status 必须是 %s 之一，实际 %r" % ("/".join(STATUSES), status))

    entry = {
        "status": status,
        "dataThrough": _str(payload.get("dataThrough"), "dataThrough"),
    }

    if status == "full":
        title = _str(payload.get("title"), "title")
        if title:
            entry["title"] = title

        tomorrow = [_item(x, "tomorrow[%d]" % i) for i, x in enumerate(_list(payload.get("tomorrow"), "tomorrow"))]
        entry["tomorrow"] = tomorrow

        todo = []
        for i, s in enumerate(_list(payload.get("todo"), "todo")):
            sub = _obj(s, "todo[%d]" % i)
            subject = _str(sub.get("subject"), "todo[%d].subject" % i).strip()
            if not subject:
                fail("todo[%d].subject 不能为空" % i)
            items = [_item(x, "todo[%d].items[%d]" % (i, j))
                     for j, x in enumerate(_list(sub.get("items"), "todo[%d].items" % i))]
            # color 不再写入：页面是单栏单色渲染，读不到这个字段（历史数据里的旧值无害，保留即可）
            todo.append({
                "subject": subject,
                "emoji": _str(sub.get("emoji"), "todo[%d].emoji" % i),
                "items": items,
            })
        entry["todo"] = todo

        notices = []
        for i, n in enumerate(_list(payload.get("notices"), "notices")):
            o = _obj(n, "notices[%d]" % i)
            text = _str(o.get("text"), "notices[%d].text" % i).strip()
            if not text:
                fail("notices[%d].text 不能为空" % i)
            notices.append({"text": text, "source": _str(o.get("source"), "notices[%d].source" % i)})
        entry["notices"] = notices

        focus = []
        for i, f0 in enumerate(_list(payload.get("focus"), "focus")):
            o = _obj(f0, "focus[%d]" % i)
            text = _str(o.get("text"), "focus[%d].text" % i).strip()
            if not text:
                fail("focus[%d].text 不能为空" % i)
            focus.append({"text": text, "source": _str(o.get("source"), "focus[%d].source" % i)})
        entry["focus"] = focus

        entry["filtered"] = _str(payload.get("filtered"), "filtered")
    else:
        # 无消息 / 仅附件日也要记 dataThrough，日历上才区分得开「没生成」和「当天没消息」
        note = _str(payload.get("note"), "note")
        if note:
            entry["note"] = note

    atts = []
    for i, a in enumerate(_list(payload.get("attachments"), "attachments")):
        o = _obj(a, "attachments[%d]" % i)
        name = _str(o.get("name"), "attachments[%d].name" % i).strip()
        if not name:
            fail("attachments[%d].name 不能为空" % i)
        atts.append({
            "name": name,
            "type": _str(o.get("type"), "attachments[%d].type" % i),
            "note": _str(o.get("note"), "attachments[%d].note" % i),
        })
    entry["attachments"] = atts

    if not entry["dataThrough"]:
        fail("dataThrough 不能为空（写本轮的快照时间或核实截止时间）")

    return entry


def anonize(obj, pairs):
    if isinstance(obj, str):
        s = obj
        for a, b in pairs:
            s = s.replace(a, b)
        return s
    if isinstance(obj, list):
        return [anonize(x, pairs) for x in obj]
    if isinstance(obj, dict):
        return {k: anonize(v, pairs) for k, v in obj.items()}
    return obj


def collect_strings(obj, out):
    if isinstance(obj, str):
        out.append(obj)
    elif isinstance(obj, list):
        for x in obj:
            collect_strings(x, out)
    elif isinstance(obj, dict):
        for v in obj.values():
            collect_strings(v, out)



# ---------------------------------------------------------------- 存储层
# 每天一个文件：data/briefs/YYYY-MM-DD.json
# 页面启动时用 manifest 列出可用日期，再按需取当天文件。

def briefs_dir(data_dir):
    """data_dir = 仓库根；返回 data/briefs 目录。"""
    return os.path.join(data_dir, "data", "briefs") if os.path.basename(data_dir.rstrip("/")) != "briefs" else data_dir


def day_path(data_dir, date):
    return os.path.join(briefs_dir(data_dir), date + ".json")


def write_manifest(data_dir):
    """重建 data/briefs/index.json：有哪些日期、各自状态。"""
    bdir = briefs_dir(data_dir)
    os.makedirs(bdir, exist_ok=True)
    days = []
    for fn in sorted(os.listdir(bdir)):
        if not fn.endswith(".json") or fn == "index.json":
            continue
        d = fn[:-5]
        if not DATE_RE.match(d):
            continue
        try:
            with open(os.path.join(bdir, fn), "r", encoding="utf-8") as f:
                entry = json.load(f)
        except (OSError, json.JSONDecodeError):
            continue
        days.append({"date": d, "status": entry.get("status", "")})
    manifest = {
        "schema": 2,
        "generatedAt": now_stamp(),
        "timezone": "Asia/Shanghai",
        "dates": days,
    }
    write_atomic(os.path.join(bdir, "index.json"), manifest)
    return manifest



def merge_entry(old, new):
    """增量合并当天的条目：以 text 为键取并集，同键以新值为准。

    - todo：按 subject 合并，同科目内 items 取并集
    - tomorrow/notices/focus：按 text 取并集
    - attachments：按 name 取并集
    - 标量（status/title/dataThrough/filtered/note）以新值为准
    """
    out = dict(old)
    for k, v in new.items():
        if k in ("status", "title", "dataThrough", "filtered", "note"):
            out[k] = v

    def by_text(items, key="text"):
        seen = {}
        order = []
        for it in items or []:
            t = it.get(key, "")
            if not t:
                continue
            if t not in seen:
                order.append(t)
            seen[t] = it
        return [seen[t] for t in order]

    for field in ("tomorrow", "notices", "focus"):
        if field in new:
            out[field] = by_text(list(old.get(field) or []) + list(new.get(field) or []))

    if "attachments" in new:
        out["attachments"] = by_text(list(old.get("attachments") or []) + list(new.get("attachments") or []), key="name")

    if "todo" in new:
        merged = []
        index = {}
        for sub in list(old.get("todo") or []) + list(new.get("todo") or []):
            name = sub.get("subject", "")
            if name not in index:
                index[name] = {"subject": name, "emoji": sub.get("emoji", ""), "items": []}
                merged.append(index[name])
            cur = index[name]
            if sub.get("emoji"):
                cur["emoji"] = sub["emoji"]
            cur["items"] = by_text(cur["items"] + list(sub.get("items") or []))
        out["todo"] = merged

    return out

def apply_payload(data_dir, date, payload, use_anon=True, merge=True):
    if not DATE_RE.match(date):
        fail("--date 必须是 YYYY-MM-DD，实际 %r" % date)
    entry = build_entry(date, payload)          # 先全部校验
    if use_anon:
        entry = anonize(entry, load_anon())

    if not use_anon:
        found = []
        collect_strings(entry, found)
        for s in found:
            if PHONE.search(s):
                sys.stderr.write("[warn] 命中 11 位手机号，请人工复核：%s\n" % s[:40])
                break

    p = day_path(data_dir, date)                 # 校验通过才落盘
    if merge and os.path.exists(p):
        try:
            with open(p, "r", encoding="utf-8") as f:
                old = json.load(f)
            entry = merge_entry(old, entry)
        except (OSError, json.JSONDecodeError):
            sys.stderr.write("[warn] 旧的日文件无法读取，按整份覆盖写入\n")
    write_atomic(p, entry)
    manifest = write_manifest(data_dir)
    return manifest, entry


# ---------------------------------------------------------------- selfcheck

def selfcheck():
    tmpdir = tempfile.mkdtemp(prefix="brief-selfcheck-")
    data_dir = tmpdir
    os.makedirs(os.path.join(data_dir, "briefs"), exist_ok=True)
    day = "2026-01-02"

    base = {
        "status": "full",
        "title": day + " 班级群 TODO 与关注",
        "dataThrough": "快照 10:00:00",
        "tomorrow": [{"text": "明天体测"}],
        "todo": [{"subject": "数学", "emoji": "🔢",
                  "items": [{"text": "数学游戏 20 分钟"}, {"text": "订正练习卷"}]}],
        "notices": [{"text": "护学岗 12-10 起", "source": "11-30"}],
        "focus": [{"text": "听写背诵 PDF", "source": "12-01"}],
        "attachments": [{"name": "a.pdf", "type": "PDF", "note": "本地"}],
        "filtered": "寒暄",
    }

    # 1. 写入生成独立日文件，缺 id 自动派生
    manifest, entry = apply_payload(data_dir, day, base)
    assert os.path.exists(day_path(data_dir, day)), "日文件未生成"
    assert [d["date"] for d in manifest["dates"]] == [day], "manifest 日期不对"
    ids = [i["id"] for i in entry["todo"][0]["items"]]
    assert all(len(i) == 8 for i in ids), "id 未按内容哈希派生：%r" % ids
    assert len(set(ids)) == len(ids), "派生 id 冲突"

    # 2. 同日多次运行：仍是同一天、只有一个条目，且内容增量累加
    again = dict(base)
    again["todo"] = [{"subject": "语文", "items": [{"text": "阅读半小时"}]}]
    manifest, entry = apply_payload(data_dir, day, again)
    assert len(manifest["dates"]) == 1, "同日重跑产生了重复日期"
    subjects = [s["subject"] for s in entry["todo"]]
    assert "数学" in subjects and "语文" in subjects, "同日重跑未合并科目：%r" % subjects

    # 3. 多天并存：各写各的文件
    apply_payload(data_dir, "2026-01-03", {"status": "no_messages", "dataThrough": "快照 09:00:00"})
    manifest = write_manifest(data_dir)
    assert [d["date"] for d in manifest["dates"]] == ["2026-01-02", "2026-01-03"], "多天未并存"
    assert os.path.exists(day_path(data_dir, "2026-01-02")), "旧的日文件被误删"

    # 4. 非法 payload：报错且不留下新文件
    before = sorted(os.listdir(os.path.join(data_dir, "briefs")))
    bad_cases = [
        {"status": "nope", "dataThrough": "x"},
        {"status": "full", "dataThrough": ""},
        {"status": "full", "dataThrough": "x", "todo": [{"subject": "", "items": []}]},
        {"status": "full", "dataThrough": "x", "date": "1999-01-01"},
    ]
    for bad in bad_cases:
        try:
            apply_payload(data_dir, day, bad)
        except ValueError:
            pass
        else:
            raise AssertionError("非法 payload 未被拒绝：%r" % (bad,))
    assert sorted(os.listdir(os.path.join(data_dir, "briefs"))) == before, "非法 payload 改动了文件"

    # 5. 脱敏生效（临时词表，断言里不出现真实姓名）
    global ANON_FILE
    anon_path = os.path.join(tmpdir, "anon.tsv")
    with open(anon_path, "w", encoding="utf-8") as f:
        f.write("# 自检用假词表\nTester\t小测\n")
    saved = ANON_FILE
    ANON_FILE = anon_path
    try:
        manifest, entry = apply_payload(data_dir, "2026-01-04", {
            "status": "full", "dataThrough": "快照 11:00:00",
            "todo": [{"subject": "数学", "items": [{"text": "检查 Tester 签名"}]}],
        })
    finally:
        ANON_FILE = saved
    assert entry["todo"][0]["items"][0]["text"] == "检查 小测 签名", "脱敏未生效"

    # 6. 增量合并：第二次只给一条，旧条目必须还在',
    apply_payload(data_dir, "2026-01-05", {
        "status": "full", "dataThrough": "快照 10:00:00",
        "todo": [{"subject": "数学", "items": [{"text": "第一条"}]}],
        "tomorrow": [{"text": "明日甲"}],
    })
    manifest, entry = apply_payload(data_dir, "2026-01-05", {
        "status": "full", "dataThrough": "快照 11:00:00",
        "todo": [{"subject": "数学", "items": [{"text": "第二条"}]},
                 {"subject": "语文", "items": [{"text": "语文项"}]}],
        "tomorrow": [{"text": "明日乙"}],
    })
    texts = [i["text"] for s in entry["todo"] for i in s["items"]]
    assert "第一条" in texts and "第二条" in texts, "增量合并丢了旧待办：%r" % texts
    assert any(s["subject"] == "语文" for s in entry["todo"]), "新增科目丢了"
    assert [t["text"] for t in entry["tomorrow"]] == ["明日甲", "明日乙"], "明日事项未取并集"
    assert entry["dataThrough"] == "快照 11:00:00", "dataThrough 应取最新"

    # 7. --replace 才整份替换'
    manifest, entry = apply_payload(data_dir, "2026-01-05", {
        "status": "full", "dataThrough": "快照 12:00:00",
        "todo": [{"subject": "数学", "items": [{"text": "只剩这条"}]}],
    }, merge=False)
    texts = [i["text"] for s in entry["todo"] for i in s["items"]]
    assert texts == ["只剩这条"], "replace 未整份替换：%r" % texts

    print("OK  7 项断言通过（日文件生成 / 同日覆盖 / 多天并存 / 非法不落盘 / 脱敏 / 增量合并 / 整份替换）")
    return 0


def main(argv):
    ap = argparse.ArgumentParser(description="把某一天的班级日报写成 data/briefs/<date>.json")
    ap.add_argument("--date", help="YYYY-MM-DD")
    ap.add_argument("--payload", help="payload JSON 文件路径")
    ap.add_argument("--data-dir", default=ROOT, help="仓库根目录（默认本仓库）")
    ap.add_argument("--no-anon", action="store_true", help="关闭名字脱敏（仅本地用）")
    ap.add_argument("--replace", action="store_true",
                    help="整份替换当天文件（默认是增量合并，保留已有条目）")
    ap.add_argument("--selfcheck", action="store_true", help="跑内置断言")
    args = ap.parse_args(argv)

    if args.selfcheck:
        return selfcheck()

    if not args.date or not args.payload:
        ap.error("需要同时提供 --date 和 --payload（或用 --selfcheck）")
    if not os.path.exists(args.payload):
        sys.stderr.write("[error] payload 不存在：%s\n" % args.payload)
        return 2

    try:
        with open(args.payload, "r", encoding="utf-8") as f:
            payload = json.load(f)
    except json.JSONDecodeError as e:
        sys.stderr.write("[error] payload 不是合法 JSON：%s\n" % e)
        return 2

    try:
        manifest, entry = apply_payload(args.data_dir, args.date, payload,
                                       use_anon=not args.no_anon,
                                       merge=not args.replace)
    except ValueError as e:
        sys.stderr.write("[error] %s\n（未写入任何文件）\n" % e)
        return 1

    n_todo = sum(len(s["items"]) for s in entry.get("todo", [])) + len(entry.get("tomorrow", []))
    print("OK  %s  status=%s  %s  待办=%d  通知=%d  关注=%d  附件=%d  累计=%d 天"
          % (args.date, entry["status"], "整份替换" if args.replace else "增量合并", n_todo, len(entry.get("notices", [])),
             len(entry.get("focus", [])), len(entry.get("attachments", [])),
             len(manifest["dates"])))
    print("    %s" % day_path(args.data_dir, args.date))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
