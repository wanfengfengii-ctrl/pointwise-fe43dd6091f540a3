# 槐桥社区无障碍字幕排练服务

编排员从上游字幕清单提交提示号、文字和媒体拍，值班员凭校样开场。执行员推进排练时钟，校对员读实际屏面，散场员把实际亮灭和变速记录固定为下一班可以按号复领的册。

## 运行

使用 Python 3.11 和标准库。平台物化后运行完整回归和样例演示。

```sh
python3 -B check_project.py
python3 -B demo.py
```

演示在临时目录初始化两库，读取 `samples/adjacent.json`，经两个本地 HTTP 服务完成校样、开场、变速、走拍和领册。通过业务断言后输出 `POINTWISE_SCENARIO`。

手动运行时，在项目目录创建 `state`，再分别启动两个进程。

```sh
mkdir -p state
python3 -B -m transport.http_service --db state/playback.sqlite3 --port 8766
python3 -B -m desk.http_service --db state/desk.sqlite3 --port 8765 --screen http://127.0.0.1:8766
```

两个地址均为环回地址。重开时使用同一对数据库路径。初始化只补齐表结构，样例需通过接口提交。

## JSON HTTP

POST 使用 UTF-8 JSON 对象。标识符以非空字符串提交，路径中的每个标识符按 UTF-8 进行 URL 百分号编码。

| 服务 / 方法 / 路径 | 输入及结果 |
| --- | --- |
| 控台 `POST /proof` | `{"cues":[{"cue_id":"A","text":"字幕","start":2,"end":6}]}`。返回 201、`revision_id`、冻结的 `cues` 和排序后的 `boundaries`。 |
| 控台 `GET /proof/{revision_id}` | 读取同一份冻结校样。 |
| 控台 `POST /open` | `{"session_id":"evening","revision_id":1,"rate":1}`。返回场次、稿版、初始速率和 `screen`。同参重开已有场次时返回该场的当前屏面。 |
| 执行端 `POST /advance` | `{"session_id":"evening","walk":"3/2"}`。返回 `walk`、`media`、`rate` 和当次新增的 `events`。 |
| 控台 `POST /rate` | `{"session_id":"evening","request_id":"r1","rate":2}`。确证后返回 200，含 `status: settled` 和 `receipt`。待核返回 202，含 `status: pending`，回执为空。 |
| 控台 `GET /rate/{session_id}/{request_id}` | 返回待核状态或已结清的原执，查询本身只读控台状态。待核申请可用原号同参续办。 |
| 控台 `POST /read-speed` | `{"session_id":"show","request_id":"guard-1","start_sequence":1,"min_duration":3,"latest_walk":4}`。办成 200 `accepted`，回执含 `mode`、`cut_walk`、`end_walk`；失答 202 `pending`；首次裁决拒绝 409 `rejected` 并带 `error.code`。 |
| 控台 `GET /read-speed/{session_id}/{request_id}` | 只读控台已知的保读请单结果，未知申请返回 404。 |
| 执行端 `GET /view/{session_id}` | 返回当前 `walk`、`media`、`rate`、`active`、完整 `events` 与 `cuts`。 |
| 控台 `POST /close` | `{"session_id":"evening"}`。返回 `book_id`、`session_id` 和 `revision_id`。重投可领原号。 |
| 控台 `GET /book/{book_id}` | 返回固定出处、实际 `events` 与 `cuts`。 |

校样边界含 `cue_id`、`kind` 和整数 `beat`。实际事件还包含 `sequence`、`text` 和实际 `walk`。变速原执含 `request_id`、`walk`、`media`、`rate`。执行端 `/internal` 是控台使用的装谱、变速和封册快照接口。

错误响应含 `error.code`。非法谱为 400 `invalid_score`，非法走拍读数或速率为 400 `invalid_value`，未知稿版、场次、申请或册为 404。倒退、场次或原号异参、尚未走完均为 409。开场或封册取不到执行端确证时返回 503，变速申请失答时保留待核。

保读提速只受理一倍速开场、尚无实际切速且全谱无重叠实显区间的场次，每场至多办成一单；指定实亮在首次裁决时须仍在显。两种方式都可行时，固定优先选择延后切速（`deferred`），即时切速（`immediate`）仅在延后无法读足时采用。待核或已承诺的保读单在场期间，普通变速返回 409 `read_speed_committed`，被拒绝的请单不形成约束；承诺未全部兑现时封册返回 409。延后切速的承诺持久化在执行端，控台失联或两端重开后推进仍按约在承诺走拍实切。

## 走拍口径

同版提示号唯一，媒体拍起止是整数，起点非负且终点大于起点。空谱可开场、推进和封册。两个正速率 1、2 表示每单位走拍时间前进的媒体拍数。锚点 `(t0,p0)` 之后，媒体位置为 `p0 + r × (t − t0)`。待执行边界 `b` 在 `t0 + (b − p0) / r` 兑现。走拍时间计算保持精确，非整数以约分分数字符串输出。有限 JSON 十进制读数按原值读取。

同拍先灭后亮，同类型按提示号排序。一次推进跨过多条边界时，各条保留自己的实际时间。同读数重投无新增，倒退保持原状态。变速接续执行端受理时的媒体位置，实际亮灭保持原样。原请求即使失答，重投也会领回原有结果或在尚未生效时续办。封册使用执行端的同一读快照，固定后按原号回读。
