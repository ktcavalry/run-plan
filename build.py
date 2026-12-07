# -*- coding: utf-8 -*-
"""
build.py —— 把 plan.json（+ 可选的 data/results.csv）编译成：
    docs/plan.ics       小米日历可订阅的 ICS
    docs/index.html     订阅页 + 课表总览
    docs/CHANGELOG.md   版本变更记录

运行：
    python build.py
    python build.py --bump      每次发布前把 SEQUENCE +1，日历才会覆盖旧事件而非新增

自适应逻辑：
    data/results.csv 里每行是一次「标定测试」（1000m / 1500m / 5km / 10km 等）。
    取最新一条 → 反解 VDOT → 重算 T / I / R 配速 → 覆盖 plan.json 里的 zones。
    若没有任何测试数据，就用 plan.json 里的默认 zones。
"""
import json, os, sys, csv, datetime, argparse

HERE = os.path.dirname(os.path.abspath(__file__))
NL = '\n'
NLNL = '\n\n'
DOCS = os.path.join(HERE, 'docs')
TZID = 'Asia/Shanghai'
UID_DOMAIN = 'ktcavalry.github.io'
PAGES_URL = 'https://ktcavalry.github.io/run-plan'
ICS_URL = PAGES_URL + '/plan.ics'

KIND_ICON = {
    'quality': '🔥', 'easy': '🏃', 'long': '🛣️', 'strength': '💪',
    'test': '📏', 'race': '🏁', 'rest': '😴',
}

# ---------------------------------------------------------------- Daniels 公式
def vo2_of(v_m_per_min):
    """跑步速度 m/min -> 摄氧量 ml/kg/min（Daniels & Gilbert）"""
    return -4.60 + 0.182258 * v_m_per_min + 0.000104 * v_m_per_min * v_m_per_min


def pct_vo2max(t_min):
    """t 分钟全力跑所能维持的 %VO2max"""
    import math
    return (0.8 + 0.1894393 * math.exp(-0.012778 * t_min)
            + 0.2989558 * math.exp(-0.1932605 * t_min))


def vdot_from(dist_m, seconds):
    """由一次全力成绩反解 VDOT"""
    t_min = seconds / 60.0
    v = dist_m / t_min
    return vo2_of(v) / pct_vo2max(t_min)


def pace_at_pct(vdot, pct, label):
    """反解：以 pct% VDOT 能维持的配速（秒/km）"""
    # 二分法解 vo2 = pct * vdot
    target = pct * vdot
    lo, hi = 100.0, 600.0      # m/min
    for _ in range(80):
        mid = (lo + hi) / 2
        if vo2_of(mid) < target:
            lo = mid
        else:
            hi = mid
    v = (lo + hi) / 2
    return 1000.0 / v * 60.0    # 秒/km


def fmt_pace(sec):
    sec = int(round(sec))
    return "%d'%02d\"" % (sec // 60, sec % 60)


# 基准区间（由用户真实数据标定：10km 52:18 / 1500m 5:11 / 400m 1:04）
BASE = {
    'E': [360, 400],   # 6'00" - 6'40"
    'T': [310, 320],   # 5'10" - 5'20"
    'I': [285, 295],   # 4'45" - 4'55"
    'R': [215, 220],   # 3'35" - 3'40"
}
# 标定基准：下列 BASE 区间就是按 REF_VDOT 这个耐力水平手调出来的。
# 缩放倍数 = 新锚点 T 配速 / REF_VDOT 的 T 配速，所以「今天」scale 恒等于 1.000，
# 区间与你当前真实水平严格一致；只有当你报了新成绩，区间才会动。
REF_VDOT = 38.0
REF_T = None   # 延迟计算


def t_pace_from_vdot(vdot):
    """Daniels T 配速：85.5% VDOT（83–88 的中点），返回秒/km"""
    return pace_at_pct(vdot, 0.855, 'T')


def scaled_zones(scale):
    """按耐力锚点整体缩放：E/T/I 同倍率，R 用幂 0.5（速度能力退化慢）"""
    scale = max(0.85, min(1.25, scale))
    r_scale = scale ** 0.5
    z = {}
    for k, mult in (('E', scale), ('T', scale), ('I', scale), ('R', r_scale)):
        lo, hi = BASE[k]
        z[k] = [fmt_pace(lo * mult), fmt_pace(hi * mult)]
    return z


def build_zones(results):
    """自适应区间引擎。
    关键原则：T / I / E 只能由**耐力型**成绩（>=5km）驱动，绝不能用 1000m/1500m
    的短距离成绩去推 T —— 否则会得出'他 1000m 跑了 3:10 所以 T 是 4:30'这种
    他根本撑不住 20 分钟的配速（这正是此前两套日历系数打架的根源）。
    短距离（<=2km）只用来锚 R（重复跑），因为 R 本来就是神经肌肉速度。
    """
    global REF_T
    if REF_T is None:
        REF_T = t_pace_from_vdot(REF_VDOT)
    if not results:
        return dict(DEFAULT_ZONES), '默认区间（尚无测试数据）'

    # --- 耐力锚点：按时间顺序对全部 >=5km 成绩做指数加权，得到「当前真实耐力水平」 ---
    # 用 EWMA 而不是「取最新一条」，有两个目的：
    #   1) 幂等 —— 同样的 results.csv 永远算出同样的区间，重跑 build 不会漂移；
    #   2) 渐进 —— 一次好日子（或坏日子）只把锚点推动 ALPHA，不会重写整份课表。
    endur = sorted([r for r in results if r['distance_m'] >= 5000],
                   key=lambda r: r['date'])
    if endur:
        ALPHA = 0.5
        ev = vdot_from(endur[0]['distance_m'], endur[0]['seconds'])
        series = [(endur[0]['date'], ev)]
        for r in endur[1:]:
            raw = vdot_from(r['distance_m'], r['seconds'])
            ev = ev * (1 - ALPHA) + raw * ALPHA
            series.append((r['date'], ev))
        anchor = endur[-1]
        t_mid = t_pace_from_vdot(ev)
        scale = t_mid / REF_T
        z = scaled_zones(scale)
        z['vdot'] = round(ev, 1)
        src = '耐力锚点 VDOT %.1f（%d 次 >=5km 成绩 EWMA，最新 %s %s m / %s，缩放 %.3f）' % (
            ev, len(endur), anchor['date'], int(anchor['distance_m']),
            fmt_pace(anchor['seconds']), scale)
    else:
        z = dict(DEFAULT_ZONES)
        src = '默认区间（还没有 >=5km 的测试成绩）'

    # --- 速度锚点：只影响 R ---
    short = [r for r in results if r['distance_m'] <= 2000]
    if short:
        best = min(short, key=lambda r: r['seconds'] / r['distance_m'])
        speed_pace = best['seconds'] / (best['distance_m'] / 1000.0)
        # 重复跑 R ≈ 短距全力配速 × 1.35–1.38（400m 64s = 2'40"/km → R 3'36"–3'41"）
        r_fast = speed_pace * 1.345
        r_slow = speed_pace * 1.380
        r_fast = max(205, min(235, r_fast))
        r_slow = max(210, min(240, r_slow))
        z['R'] = [fmt_pace(r_slow), fmt_pace(r_fast)]
        src += ' ＋ 速度锚点 %s %s m / %s' % (best['date'], int(best['distance_m']),
                                              fmt_pace(best['seconds']))
    return z, src


def load_latest_result():
    """读 data/results.csv，返回最新一条标定测试 dict 或 None"""
    path = os.path.join(HERE, 'data', 'results.csv')
    if not os.path.exists(path):
        return None
    rows = []
    with open(path, encoding='utf-8-sig', newline='') as f:
        for r in csv.DictReader(f):
            d = (r.get('date') or '').strip()
            dist = (r.get('distance_m') or '').strip()
            t = (r.get('time') or '').strip()
            if not (d and dist and t):
                continue
            sec = parse_time(t)
            if sec <= 0:
                continue
            try:
                rows.append(dict(date=d, distance_m=float(dist), seconds=sec,
                                 note=(r.get('note') or '').strip()))
            except ValueError:
                continue
    if not rows:
        return None
    rows.sort(key=lambda x: x['date'])
    for r in rows:
        r['vdot'] = vdot_from(r['distance_m'], r['seconds'])
    return rows


def parse_time(s):
    """'3:10' / '3:10.5' / '18:45' / '1:50:00' -> 秒"""
    s = s.strip().replace('"', '').replace("'", ':')
    parts = s.split(':')
    try:
        nums = [float(p) for p in parts]
    except ValueError:
        return 0.0
    if len(nums) == 2:
        return nums[0] * 60 + nums[1]
    if len(nums) == 3:
        return nums[0] * 3600 + nums[1] * 60 + nums[2]
    return 0.0


# ---------------------------------------------------------------- ICS 生成
def ics_escape(text):
    text = (text or '').replace('\\', '\\\\')
    text = text.replace(';', '\\;').replace(',', '\\,')
    text = text.replace('\r\n', '\n').replace('\r', '\n').replace('\n', '\\n')
    return text


def fold_line(line):
    """按 RFC5545 折行：每行不超过 75 个 UTF-8 字节，续行以空格开头。
    必须在「字节」层折，且不能把多字节字符切开。"""
    out = []
    cur = b''
    limit = 75
    for ch in line:
        b = ch.encode('utf-8')
        if len(cur) + len(b) > limit:
            out.append(cur)
            cur = b' ' + b          # 续行首字节是空格，占 1 字节
            limit = 75
        else:
            cur += b
    out.append(cur)
    return b'\r\n'.join(out)


def dtstamp(seq):
    """确定性 DTSTAMP：基准 2026-12-07T00:00:00Z + seq 分钟。"""
    base = datetime.datetime(2026, 12, 7, 0, 0, 0)
    return (base + datetime.timedelta(minutes=int(seq))).strftime('%Y%m%dT%H%M%S')


def make_vevents(plan, seq, zones):
    lines = []
    for w in plan['weeks']:
        wn = w['w']
        for i, x in enumerate(w['sessions']):
            kind = x['kind']
            icon = KIND_ICON.get(kind, '🏃')
            title = x['title']
            if not title.startswith(icon):
                title = icon + ' ' + title
            title = '【W%d】%s' % (wn, title)

            dur = int(x.get('durMin') or 0)
            if dur <= 0:
                dur = 45
            desc_lines = list(x.get('desc') or [])
            if x.get('km'):
                desc_lines.append('距离：%s km' % x['km'])
            desc_lines.append('配速区间：E %s–%s / T %s–%s / I %s–%s / R %s–%s'
                              % (zones['E'][0], zones['E'][1], zones['T'][0],
                                 zones['T'][1], zones['I'][0], zones['I'][1],
                                 zones['R'][0], zones['R'][1]))
            desc_lines.append('— 松江冬训 · 半马15周（VDOT %.1f）' % zones['vdot'])

            d = datetime.date.fromisoformat(x['date'])
            time_str = x.get('time') or 'all-day'
            allday = (time_str == 'all-day')

            uid = 'runplan-w%02d-%s-%d@%s' % (
                wn, ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'][d.weekday()],
                i, UID_DOMAIN)

            ev = []
            ev.append('BEGIN:VEVENT')
            ev.append('UID:' + uid)
            ev.append('SEQUENCE:%d' % seq)
            # DTSTAMP 由 seq 决定，而不是「当前时间」——这样同一 seq 重跑 build
            # 产出完全相同的字节，CI 不会因为时间戳变化而反复产生空提交。
            ev.append('DTSTAMP:%sZ' % dtstamp(seq))
            # LAST-MODIFIED 与 DTSTAMP 同源：ICSx⁵ 等订阅端靠它判断某 UID 是否
            # 变过，只更新变化的事件。同源可保证字节稳定（幂等）。
            ev.append('LAST-MODIFIED:%sZ' % dtstamp(seq))
            if allday:
                nxt = d + datetime.timedelta(days=1)
                ev.append('DTSTART;VALUE=DATE:' + d.strftime('%Y%m%d'))
                ev.append('DTEND;VALUE=DATE:' + nxt.strftime('%Y%m%d'))
            else:
                hh, mm = [int(t) for t in time_str.split(':')]
                st = datetime.datetime(d.year, d.month, d.day, hh, mm)
                en = st + datetime.timedelta(minutes=dur)
                ev.append('DTSTART;TZID=%s:%s' % (TZID, st.strftime('%Y%m%dT%H%M%S')))
                ev.append('DTEND;TZID=%s:%s' % (TZID, en.strftime('%Y%m%dT%H%M%S')))
            ev.append('SUMMARY:' + ics_escape(title))
            ev.append('DESCRIPTION:' + ics_escape('\n'.join(desc_lines)))
            if kind == 'race':
                ev.append('LOCATION:' + ics_escape(plan['raceName']))
                ev.append('CATEGORIES:比赛')
            elif kind == 'test':
                ev.append('CATEGORIES:测试')
            elif kind == 'quality':
                ev.append('CATEGORIES:质量课')
            elif kind == 'strength':
                ev.append('CATEGORIES:力量')
            # 提醒
            if not allday and kind in ('quality', 'test', 'race', 'strength', 'long'):
                lead = 90 if kind in ('test', 'race') else 45
                ev.append('BEGIN:VALARM')
                ev.append('TRIGGER:-PT%dM' % lead)
                ev.append('ACTION:DISPLAY')
                ev.append('DESCRIPTION:' + ics_escape(title))
                ev.append('END:VALARM')
            ev.append('TRANSP:TRANSPARENT')
            ev.append('END:VEVENT')
            lines.extend(ev)
    return lines


VTIMEZONE = [
    'BEGIN:VTIMEZONE',
    'TZID:Asia/Shanghai',
    'X-LIC-LOCATION:Asia/Shanghai',
    'BEGIN:STANDARD',
    'TZOFFSETFROM:+0800',
    'TZOFFSETTO:+0800',
    'TZNAME:CST',
    'DTSTART:19700101T000000',
    'END:STANDARD',
    'END:VTIMEZONE',
]


def write_ics(plan, seq, zones):
    head = [
        'BEGIN:VCALENDAR',
        'VERSION:2.0',
        'PRODID:-//ktcavalry//run-plan//CN',
        'CALSCALE:GREGORIAN',
        'METHOD:PUBLISH',
        'X-WR-CALNAME:' + ics_escape(plan['calendarName']),
        'X-WR-TIMEZONE:' + TZID,
        'X-WR-CALDESC:' + ics_escape('冬训 15 周 · 目标 %s %s · 更新于 %s'
                                     % (plan['raceDate'], plan['raceGoal'],
                                        datetime.date.today().isoformat())),
        'REFRESH-INTERVAL;VALUE=DURATION:PT6H',
        'X-PUBLISHED-TTL:PT6H',
    ]
    body = head + VTIMEZONE + make_vevents(plan, seq, zones) + ['END:VCALENDAR']

    raw = b''
    for ln in body:
        raw += fold_line(ln) + b'\r\n'

    os.makedirs(DOCS, exist_ok=True)
    path = os.path.join(DOCS, 'plan.ics')
    with open(path, 'wb') as f:
        f.write(raw)
    return path, raw


# ---------------------------------------------------------------- HTML 生成
HTML_HEAD = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>松江冬训 · 半马15周 · 日历订阅</title>
<style>
:root{--bg:#0e1116;--card:#161b22;--line:#232b36;--fg:#e6edf3;--dim:#8b949e;
--accent:#ff6b35;--ok:#3fb950;--warn:#d29922;--q:#f85149;--e:#3fb950;--l:#58a6ff;--s:#a371f7;--t:#d29922}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);
font:15px/1.65 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}
.wrap{max-width:920px;margin:0 auto;padding:28px 18px 80px}
h1{font-size:26px;margin:0 0 6px;letter-spacing:-.3px}
h2{font-size:18px;margin:36px 0 12px;padding-bottom:8px;border-bottom:1px solid var(--line)}
.sub{color:var(--dim);font-size:14px;margin-bottom:24px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px 20px;margin:14px 0}
.url{display:block;font-family:ui-monospace,Consolas,monospace;font-size:13px;
background:#0b0f14;border:1px dashed #30363d;border-radius:8px;padding:12px;color:#79c0ff;
word-break:break-all;user-select:all}
.btn{display:inline-block;background:var(--accent);color:#fff;text-decoration:none;
padding:10px 18px;border-radius:8px;font-weight:600;font-size:14px;margin:10px 8px 0 0;border:0;cursor:pointer}
.btn.ghost{background:transparent;border:1px solid var(--line);color:var(--fg)}
.steps{counter-reset:s;list-style:none;padding:0;margin:0}
.steps li{counter-increment:s;padding:10px 0 10px 38px;position:relative;border-bottom:1px dashed var(--line)}
.steps li:last-child{border-bottom:0}
.steps li:before{content:counter(s);position:absolute;left:0;top:10px;width:24px;height:24px;
border-radius:50%;background:var(--accent);color:#fff;font-size:12px;font-weight:700;
display:flex;align-items:center;justify-content:center}
table{width:100%;border-collapse:collapse;font-size:14px}
th,td{padding:8px 10px;text-align:left;border-bottom:1px solid var(--line);vertical-align:top}
th{color:var(--dim);font-weight:600;font-size:12px;text-transform:uppercase;letter-spacing:.5px}
tr.race td{background:rgba(255,107,53,.08)}
tr.now td{background:rgba(63,185,80,.10)}
.tag{display:inline-block;font-size:11px;padding:1px 7px;border-radius:99px;
border:1px solid var(--line);color:var(--dim);margin-left:6px}
.q{color:var(--q)}.e{color:var(--e)}.l{color:var(--l)}.s{color:var(--s)}.t{color:var(--t)}
.pace{font-family:ui-monospace,Consolas,monospace;font-size:13px}
.zone{display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:10px;margin-top:8px}
.zone div{background:#0b0f14;border:1px solid var(--line);border-radius:8px;padding:10px}
.zone b{display:block;font-size:11px;color:var(--dim);letter-spacing:.5px}
.zone span{font-family:ui-monospace,Consolas,monospace;font-size:14px}
.foot{color:var(--dim);font-size:12px;margin-top:40px;text-align:center;line-height:1.9}
kbd{background:#0b0f14;border:1px solid #30363d;border-bottom-width:2px;border-radius:4px;
padding:1px 5px;font-size:12px;font-family:ui-monospace,Consolas,monospace}
</style>
</head>
<body><div class="wrap">
"""


def write_html(plan, zones, seq, results, updated, zones_source):
    total_km = sum(w['volumeKm'] for w in plan['weeks'])
    today = datetime.date.today()

    # 当前周
    cur_w = None
    for w in plan['weeks']:
        if w['start'] <= today.isoformat() <= w['end']:
            cur_w = w['w']
            break

    rows = []
    for w in plan['weeks']:
        q = [x for x in w['sessions'] if x['kind'] in ('quality', 'test')]
        lng = [x for x in w['sessions'] if x['kind'] == 'long']
        race = [x for x in w['sessions'] if x['kind'] == 'race']
        klass = ''
        if race:
            klass = ' class="race"'
        elif cur_w == w['w']:
            klass = ' class="now"'
        qtxt = q[0]['title'].replace('🔥 ', '').replace('📏 ', '') if q else '—'
        ltxt = '%s km' % lng[0]['km'] if lng else ('比赛 21.1 km' if race else '—')
        rows.append('<tr%s><td>W%d</td><td>%s ~ %s</td><td>%s</td>'
                    '<td class="q">%s</td><td class="l">%s</td><td class="pace">%s km</td></tr>'
                    % (klass, w['w'], w['start'][5:], w['end'][5:], w['theme'],
                       qtxt, ltxt, w['volumeKm']))

    # 日历按钮：webcal 与 https
    webcal = ICS_URL.replace('https://', 'webcal://')
    gcal = ('https://calendar.google.com/calendar/r?cid='
            + ICS_URL.replace('https://', 'https%3A%2F%2F'))

    latest_html = ''
    if results:
        rows_r = ''
        for r in sorted(results, key=lambda x: x['date'], reverse=True)[:8]:
            rows_r += ('<tr><td>%s</td><td>%s m</td><td class="pace">%s</td>'
                       '<td class="pace">%.1f</td><td>%s</td></tr>'
                       % (r['date'], int(r['distance_m']), fmt_pace(r['seconds']),
                          r['vdot'], r.get('note') or '—'))
        latest_html = ('<div class="card"><b>标定成绩（自适应输入）</b>'
            '<table style="margin-top:10px"><thead><tr><th>日期</th><th>距离</th>'
            '<th>成绩</th><th>VDOT</th><th>备注</th></tr></thead><tbody>'
            + rows_r + '</tbody></table>'
            '<div class="sub" style="margin-top:10px">区间来源：%s。'
            '耐力型成绩（≥5km）决定 E/T/I，短距离成绩只决定 R。'
            '每次你报新成绩，我更新 <code>data/results.csv</code> 并重算，'
            '日历下次同步即生效。</div></div>' % zones_source)
    else:
        latest_html = ('<div class="card"><b>尚无标定成绩</b><br>'
            '<span class="sub">把 1000m / 5km 成绩发我，我就写进 '
            '<code>data/results.csv</code>，配速区间会跟着变（当前用默认基准区间）。</span></div>')

    html = HTML_HEAD
    html += '<h1>松江冬训 · 半马 15 周</h1>'
    html += ('<div class="sub">%s → %s ｜ 目标 <b>%s</b> ｜ 训练总量约 <b>%d km</b> '
             '｜ VDOT %.1f ｜ 版本 seq.%d ｜ 更新 %s</div>'
             % (plan['startDate'], plan['raceDate'], plan['raceGoal'],
                total_km, zones['vdot'], seq, updated))

    html += '<h2>① 订阅链接（复制这一条）</h2>'
    html += '<div class="card">'
    html += '<span class="url" id="ics">%s</span>' % ICS_URL
    html += '<a class="btn" href="%s">一键添加到系统日历</a>' % webcal
    html += '<a class="btn ghost" href="plan.ics">下载 .ics 文件</a>'
    html += '<a class="btn ghost" href="%s" target="_blank">加入 Google 日历</a>' % gcal
    html += ('<div class="sub" style="margin-top:14px">服务器返回 <code>text/calendar</code>，'
             '这是小米日历能识别订阅的关键。若小米的「URL 导入」只做一次性导入，'
             '就装第③节的 <b>ICSx⁵</b> 挂同一链接，它会定时同步。</div>')
    html += '</div>'

    html += '<h2>② 小米日历怎么加</h2>'
    html += '<div class="card"><ol class="steps">'
    html += '<li>复制上面的订阅链接</li>'
    html += '<li>打开小米日历 → 右下角 <kbd>我的</kbd> 或 <kbd>≡</kbd></li>'
    html += '<li>进入 <kbd>设置</kbd> → <kbd>日程导入</kbd>／<kbd>账号与同步</kbd> → <kbd>URL 导入</kbd></li>'
    html += '<li>粘贴链接 → 确认。之后课表会以独立日历出现</li>'
    html += '<li>检查该日历设置里是否有 <b>同步频率 / 上次同步时间</b>。'
    html += '有 = 真订阅（会跟着更新）；没有 = 一次性导入，需用 ICSx⁵ 或手动重导</li>'
    html += '</ol></div>'

    html += '<h2>②b 订阅 App：ICSx⁵（不是 DAVx⁵）</h2>'
    html += '<div class="card">'
    html += ('<p style="margin-top:0"><b>DAVx⁵ 装错了</b>——它是 CalDAV/CardDAV 双向同步客户端，'
             '用来连 Nextcloud/邮箱那种服务器；我们只有一个只读的 .ics 链接，'
             '对应的是同门兄弟 <b>ICSx⁵</b>（同一个作者 bitfire）。</p>')
    html += '<ol class="steps">'
    html += '<li>装：华为应用市场搜 <kbd>ICSx⁵</kbd>（无需 Google 账号）；'
    html += '或 Google Play / F-Droid（包名 <code>at.bitfire.icsdroid</code>）</li>'
    html += '<li>打开 ICSx⁵ → 右下角 <kbd>+</kbd> → 选 <kbd>URL</kbd></li>'
    html += ('<li>粘贴 <code>%s</code>（要 https，不要 webcal）→ 下一步。'
             '不用填用户名密码</li>' % ICS_URL)
    html += '<li>起个名字（如「冬训课表」）、选个颜色 → 完成</li>'
    html += ('<li><b>小米必做</b>：设置 → 应用管理 → ICSx⁵ → 省电策略选「无限制」、'
             '允许「自启动」。小米会掐后台同步，官方 FAQ 专门列了这条</li>')
    html += '<li>同步间隔设在 ICSx⁵ 主界面（全局设置，最小 1 小时即可）</li>'
    html += '</ol>'
    html += ('<div class="sub" style="margin-top:12px">课表会以只读日历出现在小米日历里，'
             '和我这边的链接保持同步；想手动更新就在 ICSx⁵ 列表下拉一下。</div>')
    html += '</div>'

    html += '<h2>③ 配速区间（当前）</h2>'
    html += '<div class="card"><div class="zone">'
    for key, label in [('E', '轻松 E · 占75%'), ('T', '阈值 T'), ('I', '间歇 I'), ('R', '重复 R')]:
        html += ('<div><b>%s</b><span>%s – %s</span></div>'
                 % (label, zones[key][0], zones[key][1]))
    html += '</div><div class="sub" style="margin-top:12px">'
    html += 'E 区心率 ≤150 是硬约束：跑快了这周就白练。T 区是半马的核心，I 区补你的缺氧短板。</div>'
    html += '</div>'
    html += latest_html

    html += '<h2>④ 15 周总览</h2>'
    html += '<table><thead><tr><th>周</th><th>日期</th><th>主题</th>'
    html += '<th>质量课</th><th>长距离</th><th>跑量</th></tr></thead><tbody>'
    html += ''.join(rows)
    html += '</tbody></table>'
    html += ('<div class="sub" style="margin-top:10px">绿色行 = 当前周 · 橙色行 = 比赛周。'
             '周跑量只算跑步课，力量课不计入。</div>')

    html += '<h2>⑤ 它会怎么跟着你变</h2>'
    html += '<div class="card">'
    html += ('<p style="margin-top:0">你报成绩 → 我写进 <code>data/results.csv</code> → '
             '重算 VDOT → 重生成 ICS → 日历同步后自动覆盖。</p>')
    html += ('<p>事件 UID 是固定的（<code>runplan-w03-tue-1@ktcavalry.github.io</code>），'
             '所以日历里是<b>更新</b>而不是<b>重复添加</b>。</p>')
    html += ('<p style="margin-bottom:0">每跑完一次标定测试（1000m / 5km / 10km），'
             '把「距离 + 成绩 + 体感（累不累 / 有没有上酸）」发我就行。'
             '不达标时我会先下调目标配速，而不是让你硬撑原计划。</p>')
    html += '</div>'

    html += ('<div class="foot">%s<br>'
             '生成于 %s · 版本 seq.%d<br>'
             '数据源：plan.json v%s</div>'
             % (ICS_URL, updated, seq, plan['version']))

    html += '</div></body></html>\n'

    os.makedirs(DOCS, exist_ok=True)
    path = os.path.join(DOCS, 'index.html')
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(html)
    return path


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--bump', action='store_true', help='SEQUENCE +1（发布前用）')
    ap.add_argument('--set-seq', type=int, default=None, help='直接指定 SEQUENCE')
    args = ap.parse_args()

    with open(os.path.join(HERE, 'plan.json'), encoding='utf-8') as f:
        plan = json.load(f)

    old_seq = int(plan.get('seq') or 1)
    prev_updated = plan.get('updated')
    seq = old_seq
    if args.set_seq is not None:
        seq = args.set_seq
    elif args.bump:
        seq += 1
    plan['seq'] = seq

    # 自适应：有测试成绩就用测试重算
    results = load_latest_result()
    zones, zones_source = build_zones(results)
    plan['zones'] = zones

    with open(os.path.join(HERE, 'plan.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(plan, f, ensure_ascii=False, indent=1)

    ics_path, raw = write_ics(plan, seq, zones)
    # 时间戳只在「序列号真的变了」时刷新 —— CI 每个 push 都跑 build，
    # 若每次都写 now()，index.html 就会每天变化，产生无穷空提交。
    # 统一用北京时间：CI 跑在 UTC 机器上，datetime.now() 会差 8 小时。
    if seq != old_seq or not prev_updated:
        _tz = datetime.timezone(datetime.timedelta(hours=8))
        updated = datetime.datetime.now(_tz).strftime('%Y-%m-%d %H:%M')
        plan['updated'] = updated
    else:
        updated = prev_updated
    html_path = write_html(plan, zones, seq, results, updated, zones_source)

    # CHANGELOG：只在「序列号变化」或「区间变化」时追加，避免 CI 重跑产生重复条目
    ch_path = os.path.join(DOCS, 'CHANGELOG.md')
    old = ''
    if os.path.exists(ch_path):
        old = open(ch_path, encoding='utf-8').read()
    # 签名只看「内容」不看「序号」：纯粹重发一次（seq+1 但课表没动）不该在
    # 变更记录里留痕，否则每次修 bug 都会多一条对人类无意义的条目。
    import hashlib as _h
    _payload = _h.sha256(
        (json.dumps(plan['weeks'], ensure_ascii=False, sort_keys=True)
         + json.dumps(zones, ensure_ascii=False, sort_keys=True)).encode('utf-8')
    ).hexdigest()[:12]
    sig = _payload
    marker = '<!-- sig:%s -->' % sig
    if marker in old:
        print('CHANGE: 无实质变化，不追加')
    else:
        entry = (
            '## seq.%d — %s' + NLNL +
            marker + NLNL +
            '- 区间来源：%s' + NL +
            '- E %s–%s ｜ T %s–%s ｜ I %s–%s ｜ R %s–%s' + NL +
            '- 事件数：%d ｜ ICS 字节：%d' + NLNL
        ) % (seq, updated, zones_source,
             zones['E'][0], zones['E'][1], zones['T'][0], zones['T'][1],
             zones['I'][0], zones['I'][1], zones['R'][0], zones['R'][1],
             sum(len(w['sessions']) for w in plan['weeks']), len(raw))
        body = old
        if body.startswith('# '):
            parts = body.split(NL, 2)
            body = parts[2] if len(parts) > 2 else ''
        with open(ch_path, 'w', encoding='utf-8', newline=NL) as f:
            f.write('# 课表变更记录' + NLNL + entry + body)
        print('CHANGE:', ch_path)

    # 校验
    n_lf = raw.count(b'\n')
    n_crlf = raw.count(b'\r\n')
    too_long = [i for i, ln in enumerate(raw.split(b'\r\n'))
                if len(ln) > 75]
    print('ICS   :', ics_path, '|', len(raw), 'bytes,', n_crlf, 'CRLF,',
          'bare LF =', n_lf - n_crlf)
    print('折行  :', 'OK' if not too_long else 'FAIL 超长行 %s' % too_long[:5])
    print('事件  :', raw.count(b'BEGIN:VEVENT'), 'VEVENT /', raw.count(b'BEGIN:VALARM'), 'VALARM')
    print('序列  :', seq)
    print('区间  :', zones_source)
    print('       E %s-%s | T %s-%s | I %s-%s | R %s-%s'
          % (zones['E'][0], zones['E'][1], zones['T'][0], zones['T'][1],
             zones['I'][0], zones['I'][1], zones['R'][0], zones['R'][1]))
    print('HTML  :', html_path)


if __name__ == '__main__':
    main()
