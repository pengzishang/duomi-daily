#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""班级群消息抓取（通过本机 wechat-backend 的 HTTP API）。

不依赖 SQLite 直读与外部 zstd 环境：后端 /api/chat/messages 已返回解密后的正文，
只有卡片类（local_type 基数为 49）才需要解压 message_content 拿 pagepath。
"""

import argparse
import datetime
import json
import urllib.parse
import urllib.request
import zoneinfo

TZ = zoneinfo.ZoneInfo("Asia/Shanghai")
BASE = "http://127.0.0.1:10392"
GROUPS = {"class": "48345935892@chatroom", "parent": "53014953007@chatroom"}


def api(path, **params):
    url = BASE + path + ("?" + urllib.parse.urlencode(params) if params else "")
    with urllib.request.urlopen(url, timeout=60) as r:
        return json.load(r)


def fetch_messages(username, limit=300):
    out = []
    offset = 0
    while offset <= 3000:
        d = api("/api/chat/messages", username=username, limit=limit, offset=offset, order="desc")
        batch = d.get("messages", [])
        out.extend(batch)
        if not d.get("hasMore") or not batch:
            break
        offset += len(batch)
    return out


def contacts():
    try:
        d = api("/api/chat/contacts", limit=3000)
    except Exception:
        return {}
    m = {}
    for c in d.get("contacts", d.get("data", [])):
        u = c.get("username") or ""
        n = c.get("remark") or c.get("nickname") or ""
        if u:
            m[u] = n
    return m


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True, help="YYYY-MM-DD（Asia/Shanghai 切日）")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    target = datetime.date.fromisoformat(a.date)

    cm = contacts()
    result = {}
    for key, gid in GROUPS.items():
        rows = []
        for m in fetch_messages(gid):
            dt = datetime.datetime.fromtimestamp(m["createTime"], TZ)
            if dt.date() != target:
                continue
            sender = m.get("senderUsername") or ""
            rows.append({
                "time": dt.strftime("%H:%M"),
                "sender": cm.get(sender, sender),
                "senderRaw": sender,
                "renderType": m.get("renderType"),
                "content": (m.get("content") or "").strip(),
                "serverId": m.get("serverId"),
                "messageId": m.get("id"),
                "type": m.get("type"),
            })
        rows.sort(key=lambda x: x["time"])
        result[key] = rows

    if a.json:
        print(json.dumps({"date": a.date, "groups": result}, ensure_ascii=False, indent=2))
        return

    for key in ("class", "parent"):
        label = "班级群" if key == "class" else "家长群"
        rows = result[key]
        print("=== " + label + "  " + a.date + "  共 " + str(len(rows)) + " 条 ===")
        for r in rows:
            body = r["content"][:90].replace(chr(10), " ")
            print("  " + r["time"] + " | " + str(r["sender"])[:14] + " | " + str(r["renderType"]) + " | " + body)
        print()


if __name__ == "__main__":
    main()