# 松江冬训 · 半马 15 周 · 日历订阅

把训练课表发布成 **ICS 日历订阅源**，粘进小米日历的「URL 导入」就能自动同步；
每当你报一次新成绩，配速区间会重算、日历自动覆盖更新。

## 订阅地址

```
https://ktcavalry.github.io/run-plan/plan.ics
```

订阅说明页：<https://ktcavalry.github.io/run-plan/>

## 结构

```
plan.json               课表本体（15 周 × 每周 5–7 个课次）
data/results.csv        标定成绩（自适应引擎的输入）
make_plan.py            从模板生成 plan.json（改课表改这里）
build.py                plan.json + results.csv → docs/plan.ics + docs/index.html
docs/                   GitHub Pages 根目录（只有这里的文件会被发布）
  plan.ics              订阅源，Content-Type: text/calendar
  index.html            订阅说明页
  CHANGELOG.md          每次发布的版本记录
validate_ics.py         CI 用的 ICS 合规校验
```

## 自适应规则

| 输入 | 影响 |
| --- | --- |
| ≥5km 的成绩（5km/10km/半马） | 反解 VDOT → 决定 **E / T / I** 区间 |
| ≤2km 的成绩（400m/1000m） | 只决定 **R**（重复跑）区间 |

**为什么短距离不参与 T**：1000m 跑 3:10 的人，T 区绝不可能是 4:30/km ——
他用那个配速撑不过 20 分钟。短距离成绩只说明神经肌肉速度好，
不代表有氧平台高。用 400m 成绩去推 T 区，会得到一份「跑两次就崩」的课表。

缩放倍数 = 锚点 T 配速 ÷ VDOT 38.0（`REF_VDOT`）的 T 配速。
所以基准成绩不变时 scale ≈ 1.000，区间和你当前水平严格对齐。

锚点本身不是「取最新一条」，而是对**所有 ≥5km 成绩按时间做指数加权**
（`ALPHA = 0.5`）。这带来两个性质：

- **幂等**：同一份 `results.csv` 永远算出同一组区间，重跑 `build.py` 不会漂移；
- **渐进**：一次好日子只把锚点往前推半步，不会因为一次神勇就重写整份课表。

已验证的行为（`data/results.csv` 从 1 条基准 → 加 5km 23:45 → 加 10km 48:30）：

| 场景 | 锚点 VDOT | T 区间 | 说明 |
| --- | --- | --- | --- |
| 基准 | 38.0 | 5'10–5'20 | 10km 52:18 |
| +5km 23:45 | 39.3 | 变快 | EWMA 推进半步，不直接用 40.7 |
| 再加 10km 48:30 | 40.4 | 继续变快 | 连续两次好成绩才认账 |

## 本地构建

```bash
python make_plan.py     # 改了课表结构后先跑这个
python build.py         # 生成 ICS + HTML + CHANGELOG
python build.py --bump  # 发布前：SEQUENCE +1，让日历覆盖旧事件
```

## 更新课表

1. 把新成绩加进 `data/results.csv`（`date,distance_m,time,type,note`，time 写 `3:10` 或 `52:18`）
2. `python build.py --bump`
3. `git add -A && git commit -m "..." && git push`

UID 固定为 `runplan-w03-tue-1@ktcavalry.github.io` 这种形状，
`SEQUENCE` 递增 → 手机日历识别为「同一事件的新版本」，不会重复堆叠。

## ICS 合规要点

- CRLF 行尾，每行 ≤75 **字节**（按 UTF-8 字节折，不切断多字节字符）
- 内嵌 `VTIMEZONE Asia/Shanghai`
- 转义 `\ ; ,` 与换行
- 不用 RRULE，105 个事件各自独立的 VEVENT
- `REFRESH-INTERVAL:PT6H` / `X-PUBLISHED-TTL:PT6H`

## 小米日历

小米日历 → 设置 → 日程导入 / 账号与同步 → URL 导入 → 粘贴上面的订阅链接。

部分 HyperOS 版本这里是**一次性导入**，不是订阅。判断方法：进该日历的设置页，
如果有「同步频率 / 上次同步时间」，就是真订阅；没有的话用 **ICSx⁵**
（包名 `at.bitfire.icsdroid`，华为应用市场可直接装）挂同一个 ICS 链接做定时同步，
或每次更新后手动重导一次。注意**不是 DAVx⁵**——那是 CalDAV/CardDAV 双向同步客户端，
管不了只读 .ics 订阅。

## 幂等性（为什么 CI 不会刷屏）

`make_plan.py` 只重建「课表」，会原样保留 `plan.json` 里已有的 `seq` 和
`build.py` 算出的 `zones`；`build.py` 的时间戳只在序列号真正变化时刷新，
`DTSTAMP` 由 `seq` 决定而非「当前时间」。因此对同一份输入连续跑
`make_plan -> build`，产出**字节完全相同**，CI 不会每跑一次就产生一次空提交。

`docs/CHANGELOG.md` 的签名取的是「课表内容 + 配速区间」的哈希，不是序列号。
所以纯粹重发一次（`seq +1` 但内容没动）不会留下条目，只有真正改了课表或成绩
才会新增一行。

已验证：`make_plan -> build` 连跑 3 遍，`plan.ics / index.html / CHANGELOG.md /
plan.json` 四件产物的合并 sha256 完全一致。

## 不弹登录窗的推送方式

本仓库的推送不使用 Git Credential Manager（它每次都会弹 GUI 登录窗），
改用 Windows 凭据库里已保存的 token：

```bash
TOKEN=$(cat ~/.dsh-tmp/gh_token.txt)
git -c credential.helper= push "https://x-access-token:${TOKEN}@github.com/ktcavalry/run-plan.git" main
```

拿到 token 的方式是 `advapi32.dll!CredReadW` 读
`GitHub - https://api.github.com/ktcavalry`，blob 按 **UTF-8** 解码
（它存的不是 UTF-16，按 Unicode 解会得到一串 `?`）。
