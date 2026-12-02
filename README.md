# 多米-日常作业 · 班级日报

两个微信群汇出的每日 TODO 简报，单页按日期回看。

线上地址：https://pengzishang.github.io/duomi-daily/

## 它是什么

一个静态页，不再「一天一个网页」：顶部日期条 + 近 7 天胶囊条，选哪天看哪天，默认今天（Asia/Shanghai）。
`/class-daily-brief` 每次运行只做一件事——把当天简报写进 `data/briefs.json` 并推送，页面自动累积成台账。

## 目录

| 路径 | 作用 |
|---|---|
| `index.html` | 单页骨架 |
| `assets/styles.css` | 样式（单栏收件箱风） |
| `assets/app.js` | 日期切换 / 三态渲染 / 勾选持久化 |
| `data/briefs/<date>.json` | 每天一个文件，数据真源 |
| `data/briefs/index.json` | 目录：有哪些日期、各自 status |
| `tools/update_data.py` | 写入某一天的数据，纯标准库 |
| `tools/fetch_messages.py` | 走后端 API 抓当天消息 |
| `robots.txt` | 禁止抓取 |

## 加一天数据

1. 写 payload（字段见下）到临时文件，例如 `/tmp/brief-2026-12-03.json`：

```json
{
  "date": "2026-12-03",
  "status": "full",
  "dataThrough": "快照 18:20:11 · 作业卡正文经小程序日志核实",
  "tomorrow": [{ "text": "明天体测，穿运动鞋" }],
  "todo": [
    { "subject": "数学", "emoji": "🔢", "color": "math",
      "items": [{ "text": "每天玩数学游戏 20 分钟并签名" }] }
  ],
  "notices": [{ "text": "护学岗 12-10 起轮班", "source": "11-30" }],
  "focus": [{ "text": "听写背诵 PDF 可复习", "source": "12-01" }],
  "attachments": [{ "name": "某通知.pdf", "type": "PDF", "note": "原件在本地，未入库" }],
  "filtered": "其他孩子点名、撤回消息、寒暄致谢"
}
```

2. 写入（**每天一个文件**，互不覆盖）：

```bash
python3 tools/update_data.py --date 2026-12-03 --payload /tmp/brief-2026-12-03.json
```

会生成 `data/briefs/2026-12-03.json` 并刷新 `data/briefs/index.json`。某天重跑只替换那一天的文件，其他天一个字都不动。

3. 提交推送：

```bash
git add data/briefs && git commit -m "brief: 2026-12-03" && git push
```

校验失败时**不写任何文件**，脚本以非零码退出并打印原因。

### status 三种取值

| status | 含义 | 页面表现 |
|---|---|---|
| `full` | 正常日报 | TODO / 通知 / 关注 / 附件 |
| `no_messages` | 已核实当天两群确实没消息 | 「当日无班级群消息」，日历上也留痕 |
| `attachments_only` | 只存了附件，没出正文 | 附件列表 + 「未生成简报」 |
| （缺省） | 从没跑过 | 「暂无数据」 |

`no_messages` 必须记录，否则日历上分不清「没生成」和「当天真没消息」。

## 字段约定

- **条目 id**：payload 里不用写，脚本按 `md5(text)[:8]` 派生——列表重排不丢勾选。
- **名字脱敏**：默认把真名换成小名（多米 / 班主任 / 数学老师 / 英语老师）。本仓库是公开仓库，Notes 和聊天里的全名版不要往这里放。仅本地看可用 `--no-anon`。
- **附件二进制不入库**：`.gitignore` 已挡 png/pdf/docx 等，`attachments` 只登记文件名与说明。
- **手机号**：`--no-anon` 模式下命中 11 位手机号会告警，需人工复核。

## 抓取消息（`tools/fetch_messages.py`）

不再直读 SQLite + 外部 zstd 环境：本机 `wechat-backend`（端口 10392）的 HTTP API 已返回解密后的正文。

```bash
python3 tools/fetch_messages.py --date 2026-12-02          # 人读
python3 tools/fetch_messages.py --date 2026-12-02 --json   # 机读
```

前置：后端在跑（`curl http://127.0.0.1:10392/api/health`），且已同步（`POST /api/chat/realtime/sync_all`）。

### 卡片类消息（作业/通知）

接口只给标题（如「布置了一份作业」），正文在 `pagepath` 里，需要三步：

1. `GET /api/chat/messages/raw?username=<群>&message_id=<messageId>` 取 `message_content`；
2. 去掉 `0x` 前缀按 hex 转字节，头 4 字节为 `28b52ffd` 时用 zstd 解压（用 `tools/venv`，见下）；
3. 从 XML 里取 `pagepath` 的 `homeworkid`，再到小程序日志 `miniprogramLog/logN` 找 `request res`。

**注意**：日志只有卡片被打开过才留响应。当天刚发的卡片往往还原不出正文——此时在 `todo` 里写「打开小程序查看」并注明老师、时间、标题，**绝不编造**。

### 本地 Python 环境

```bash
~/ .local/bin/uv venv --python 3.11 tools/venv
~/ .local/bin/uv pip install --python tools/venv/bin/python zstandard
```

`tools/venv/` 不入库，换机器按上面两行重建即可。

## 本地预览

```bash
python3 -m http.server 8767 --bind 127.0.0.1
# 打开 http://127.0.0.1:8767/index.html
```

页面用 `fetch` 读 `data/briefs.json`，直接双击 `index.html`（file://）会被浏览器同源策略挡住，必须走 http。

## 自检

```bash
python3 tools/update_data.py --selfcheck
```

覆盖五项断言：新增生效、同日覆盖不重复、非法 payload 不改文件、脱敏生效、无消息日可记录。

## 交互

- 默认今天（Asia/Shanghai，不跟浏览器时区）。
- 日期写进 URL `#date=YYYY-MM-DD`，可分享、前进后退可用。
- 未来日期禁用；某天没数据时给「查看昨天 / 回到今天」。
- 勾选只存本机 localStorage，不写回数据源。