# -*- coding: utf-8 -*-
"""
build.py —— 把 plan.json + data/results.csv + data/races.json 编译成：
    docs/plan.ics       训练计划 ICS 订阅源
    docs/races.ics      马拉松赛程与报名提醒 ICS 订阅源
    docs/index.html     极简训练计划与赛事推送页
"""
import argparse
import csv
import datetime
import html as htmllib
import json
import math
import os

HERE = os.path.dirname(os.path.abspath(__file__))
DOCS = os.path.join(HERE, 'docs')
TZID = 'Asia/Shanghai'
UID_DOMAIN = 'ktcavalry.github.io'
PAGES_URL = 'https://ktcavalry.github.io/run-plan'
ICS_URL = PAGES_URL + '/plan.ics'
RACES_ICS_URL = PAGES_URL + '/races.ics'

# ---------------------------------------------------------------- Daniels 公式
def vo2_of(v_m_per_min):
    return -4.60 + 0.182258 * v_m_per_min + 0.000104 * v_m_per_min * v_m_per_min


def pct_vo2max(t_min):
    return (0.8 + 0.1894393 * math.exp(-0.012778 * t_min)
            + 0.2989558 * math.exp(-0.1932605 * t_min))


def vdot_from(dist_m, seconds):
    t_min = seconds / 60.0
    v = dist_m / t_min
    return vo2_of(v) / pct_vo2max(t_min)


def pace_at_pct(vdot, pct):
    target = pct * vdot
    lo, hi = 100.0, 600.0
    for _ in range(80):
        mid = (lo + hi) / 2
        if vo2_of(mid) < target:
            lo = mid
        else:
            hi = mid
    v = (lo + hi) / 2
    return 1000.0 / v * 60.0


def fmt_pace(sec):
    sec = int(round(sec))
    return "%d'%02d\"" % (sec // 60, sec % 60)


BASE = {
    'E': [360, 400],   # 6'00" - 6'40"
    'T': [310, 320],   # 5'10" - 5'20"
    'I': [285, 295],   # 4'45" - 4'55"
    'R': [215, 220],   # 3'35" - 3'40"
}
DEFAULT_ZONES = {
    'E': ["6'00\"", "6'40\""],
    'T': ["5'10\"", "5'20\""],
    'I': ["4'45\"", "4'55\""],
    'R': ["3'35\"", "3'40\""],
    'vdot': 38.0,
}
REF_VDOT = 38.0
REF_T = None


def t_pace_from_vdot(vdot):
    return pace_at_pct(vdot, 0.855)


def scaled_zones(scale):
    scale = max(0.85, min(1.25, scale))
    r_scale = scale ** 0.5
    z = {}
    for k, mult in (('E', scale), ('T', scale), ('I', scale), ('R', r_scale)):
        lo, hi = BASE[k]
        z[k] = [fmt_pace(lo * mult), fmt_pace(hi * mult)]
    return z


def build_zones(results):
    global REF_T
    if REF_T is None:
        REF_T = t_pace_from_vdot(REF_VDOT)
    if not results:
        return dict(DEFAULT_ZONES), '默认区间'

    endur = sorted([r for r in results if r['distance_m'] >= 5000], key=lambda r: r['date'])
    if endur:
        alpha = 0.5
        ev = vdot_from(endur[0]['distance_m'], endur[0]['seconds'])
        for r in endur[1:]:
            raw = vdot_from(r['distance_m'], r['seconds'])
            ev = ev * (1 - alpha) + raw * alpha
        anchor = endur[-1]
        t_mid = t_pace_from_vdot(ev)
        scale = t_mid / REF_T
        z = scaled_zones(scale)
        z['vdot'] = round(ev, 1)
        src = '耐力 %s %dm %s (VDOT %.1f)' % (
            anchor['date'], int(anchor['distance_m']), fmt_pace(anchor['seconds']), ev)
    else:
        z = dict(DEFAULT_ZONES)
        src = '默认区间'

    short = [r for r in results if r['distance_m'] <= 2000]
    if short:
        best = min(short, key=lambda r: r['seconds'] / r['distance_m'])
        speed_pace = best['seconds'] / (best['distance_m'] / 1000.0)
        r_fast = max(205, min(235, speed_pace * 1.345))
        r_slow = max(210, min(240, speed_pace * 1.380))
        z['R'] = [fmt_pace(r_slow), fmt_pace(r_fast)]
        src += ' · 速度 %dm %s' % (int(best['distance_m']), fmt_pace(best['seconds']))
    return z, src


def parse_time(s):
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


def load_latest_result():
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


def load_races():
    path = os.path.join(HERE, 'data', 'races.json')
    if not os.path.exists(path):
        return {'fetchedAt': '', 'races': [], 'news': []}
    with open(path, encoding='utf-8') as f:
        return json.load(f)


# ---------------------------------------------------------------- ICS 通用工具
def ics_escape(text):
    text = (text or '').replace('\\', '\\\\')
    text = text.replace(';', '\\;').replace(',', '\\,')
    text = text.replace('\r\n', '\n').replace('\r', '\n').replace('\n', '\\n')
    return text


def fold_line(line):
    out = []
    cur = b''
    for ch in line:
        b = ch.encode('utf-8')
        if len(cur) + len(b) > 75:
            out.append(cur)
            cur = b' ' + b
        else:
            cur += b
    out.append(cur)
    return b'\r\n'.join(out)


def dtstamp(seq):
    base = datetime.datetime(2026, 12, 7, 0, 0, 0)
    return (base + datetime.timedelta(minutes=int(seq))).strftime('%Y%m%dT%H%M%S')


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


def render_ics(head, events_lines, out_name):
    body = head + VTIMEZONE + events_lines + ['END:VCALENDAR']
    raw = b''.join(fold_line(ln) + b'\r\n' for ln in body)
    os.makedirs(DOCS, exist_ok=True)
    path = os.path.join(DOCS, out_name)
    with open(path, 'wb') as f:
        f.write(raw)
    return path, raw


# ---------------------------------------------------------------- 训练计划 ICS
def make_plan_vevents(plan, seq, zones):
    lines = []
    stamp = dtstamp(seq)
    for w in plan['weeks']:
        wn = w['w']
        for i, x in enumerate(w['sessions']):
            kind = x['kind']
            title = '【W%d】%s' % (wn, x['title'])
            dur = int(x.get('durMin') or 0) or 45

            desc_lines = list(x.get('desc') or [])
            if x.get('km'):
                desc_lines.append('距离：%s km' % x['km'])
            desc_lines.append('区间：E %s–%s / T %s–%s / I %s–%s / R %s–%s'
                              % (zones['E'][0], zones['E'][1], zones['T'][0],
                                 zones['T'][1], zones['I'][0], zones['I'][1],
                                 zones['R'][0], zones['R'][1]))
            desc_lines.append('— 训练计划（VDOT %.1f）' % zones['vdot'])

            d = datetime.date.fromisoformat(x['date'])
            time_str = x.get('time') or 'all-day'
            allday = (time_str == 'all-day')
            uid = 'runplan-w%02d-%s-%d@%s' % (
                wn, ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'][d.weekday()],
                i, UID_DOMAIN)

            ev = [
                'BEGIN:VEVENT',
                'UID:' + uid,
                'SEQUENCE:%d' % seq,
                'DTSTAMP:%sZ' % stamp,
                'LAST-MODIFIED:%sZ' % stamp,
            ]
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

            if not allday and kind in ('quality', 'test', 'race', 'strength', 'long'):
                lead = 90 if kind in ('test', 'race') else 45
                ev.extend([
                    'BEGIN:VALARM',
                    'TRIGGER:-PT%dM' % lead,
                    'ACTION:DISPLAY',
                    'DESCRIPTION:' + ics_escape(title),
                    'END:VALARM',
                ])
            ev.extend(['TRANSP:TRANSPARENT', 'END:VEVENT'])
            lines.extend(ev)
    return lines


def write_plan_ics(plan, seq, zones, updated):
    head = [
        'BEGIN:VCALENDAR',
        'VERSION:2.0',
        'PRODID:-//ktcavalry//run-plan//CN',
        'CALSCALE:GREGORIAN',
        'METHOD:PUBLISH',
        'X-WR-CALNAME:' + ics_escape(plan['calendarName']),
        'X-WR-TIMEZONE:' + TZID,
        'X-WR-CALDESC:' + ics_escape('训练计划 · 目标 %s %s · 更新于 %s'
                                     % (plan['raceDate'], plan['raceGoal'], updated[:10])),
        'REFRESH-INTERVAL;VALUE=DURATION:PT6H',
        'X-PUBLISHED-TTL:PT6H',
    ]
    return render_ics(head, make_plan_vevents(plan, seq, zones), 'plan.ics')


# ---------------------------------------------------------------- 马拉松赛程与资讯 ICS
def make_race_vevents(races_data, seq):
    lines = []
    stamp = dtstamp(seq)
    races = races_data.get('races', [])
    news = races_data.get('news', [])

    for r in races:
        d = datetime.date.fromisoformat(r['date'])
        nxt = d + datetime.timedelta(days=1)
        tags_str = ' / '.join(r.get('tags') or []) or '路跑'
        desc = [
            '地点：%s（%s）' % (r.get('city', ''), r.get('region', '')),
            '级别：%s' % tags_str,
            '报名：%s' % r.get('regStatus', ''),
        ]
        if r.get('url'):
            desc.append('详情：%s' % r['url'])

        ev = [
            'BEGIN:VEVENT',
            'UID:race-%s@%s' % (r['id'], UID_DOMAIN),
            'SEQUENCE:%d' % seq,
            'DTSTAMP:%sZ' % stamp,
            'LAST-MODIFIED:%sZ' % stamp,
            'DTSTART;VALUE=DATE:' + d.strftime('%Y%m%d'),
            'DTEND;VALUE=DATE:' + nxt.strftime('%Y%m%d'),
            'SUMMARY:' + ics_escape('【赛事】' + r['name']),
            'DESCRIPTION:' + ics_escape('\n'.join(desc)),
            'LOCATION:' + ics_escape(r.get('city', '')),
            'CATEGORIES:马拉松赛程',
        ]
        if r.get('url'):
            ev.append('URL:' + r['url'])
        if r.get('pinned') or r.get('region') == '江浙沪':
            ev.extend([
                'BEGIN:VALARM',
                'TRIGGER:-P1D',
                'ACTION:DISPLAY',
                'DESCRIPTION:' + ics_escape('明日赛事：' + r['name']),
                'END:VALARM',
            ])
        ev.extend(['TRANSP:TRANSPARENT', 'END:VEVENT'])
        lines.extend(ev)

        # 若有明确的即将开启报名时间，追加一条报名提醒日程
        reg_open = r.get('regOpen')
        if reg_open:
            try:
                st = datetime.datetime.strptime(reg_open, '%Y-%m-%d %H:%M')
                en = st + datetime.timedelta(minutes=30)
                reg_title = '【报名开启】' + r['name']
                reg_desc = '比赛日期：%s\n地点：%s\n链接：%s' % (
                    r['date'], r.get('city', ''), r.get('url', ''))
                lines.extend([
                    'BEGIN:VEVENT',
                    'UID:regopen-%s@%s' % (r['id'], UID_DOMAIN),
                    'SEQUENCE:%d' % seq,
                    'DTSTAMP:%sZ' % stamp,
                    'LAST-MODIFIED:%sZ' % stamp,
                    'DTSTART;TZID=%s:%s' % (TZID, st.strftime('%Y%m%dT%H%M%S')),
                    'DTEND;TZID=%s:%s' % (TZID, en.strftime('%Y%m%dT%H%M%S')),
                    'SUMMARY:' + ics_escape(reg_title),
                    'DESCRIPTION:' + ics_escape(reg_desc),
                    'CATEGORIES:马拉松报名',
                    'BEGIN:VALARM',
                    'TRIGGER:-PT30M',
                    'ACTION:DISPLAY',
                    'DESCRIPTION:' + ics_escape(reg_title),
                    'END:VALARM',
                    'TRANSP:TRANSPARENT',
                    'END:VEVENT',
                ])
            except ValueError:
                pass

    # 最新马拉松资讯汇总事件（挂在最新一条资讯的日期上，确保日历侧也能推送资讯）
    if news:
        latest_date = news[0].get('date') or datetime.date.today().isoformat()
        try:
            nd = datetime.date.fromisoformat(latest_date)
        except ValueError:
            nd = datetime.date.today()
        nxt = nd + datetime.timedelta(days=1)
        news_lines = ['%s · %s\n%s' % (n.get('date', ''), n['title'], n['url']) for n in news[:6]]
        lines.extend([
            'BEGIN:VEVENT',
            'UID:marathon-news-latest@%s' % UID_DOMAIN,
            'SEQUENCE:%d' % seq,
            'DTSTAMP:%sZ' % stamp,
            'LAST-MODIFIED:%sZ' % stamp,
            'DTSTART;VALUE=DATE:' + nd.strftime('%Y%m%d'),
            'DTEND;VALUE=DATE:' + nxt.strftime('%Y%m%d'),
            'SUMMARY:' + ics_escape('【资讯】马拉松最新动态（%d 条）' % len(news[:6])),
            'DESCRIPTION:' + ics_escape('\n\n'.join(news_lines)),
            'CATEGORIES:马拉松资讯',
            'TRANSP:TRANSPARENT',
            'END:VEVENT',
        ])

    return lines


def write_races_ics(races_data, seq):
    fetched = races_data.get('fetchedAt') or ''
    head = [
        'BEGIN:VCALENDAR',
        'VERSION:2.0',
        'PRODID:-//ktcavalry//run-plan-races//CN',
        'CALSCALE:GREGORIAN',
        'METHOD:PUBLISH',
        'X-WR-CALNAME:马拉松赛程',
        'X-WR-TIMEZONE:' + TZID,
        'X-WR-CALDESC:' + ics_escape('马拉松比赛资讯与赛程推送 · 更新于 ' + fetched),
        'REFRESH-INTERVAL;VALUE=DURATION:PT12H',
        'X-PUBLISHED-TTL:PT12H',
    ]
    return render_ics(head, make_race_vevents(races_data, seq), 'races.ics')


# ---------------------------------------------------------------- HTML 生成（Editorial Telemetry）
HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>训练计划</title>
<style>
:root{
  --bg:#0b0d10;
  --surface:#12161c;
  --surface-2:#171c24;
  --line:#222832;
  --line-strong:#313a48;
  --fg:#f1efea;
  --muted:#8b94a3;
  --dim:#5e6775;
  --accent:#ff5421;
  --accent-soft:rgba(255,84,33,.12);
  --ok:#2bd47d;
  --ok-soft:rgba(43,212,125,.10);
  --warn:#e5a93b;
  --warn-soft:rgba(229,169,59,.12);
  --mono:ui-monospace,"SFMono-Regular","JetBrains Mono",Consolas,monospace;
  --sans:"Inter",-apple-system,BlinkMacSystemFont,"PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif;
}
*{box-sizing:border-box}
html,body{margin:0;padding:0;background:var(--bg);color:var(--fg);font:14px/1.6 var(--sans);-webkit-font-smoothing:antialiased}
body{
  background-image:
    radial-gradient(ellipse 90% 42% at 50% -8%, rgba(255,84,33,.09), transparent 68%),
    linear-gradient(to bottom, rgba(255,255,255,.015) 1px, transparent 1px);
  background-size:100% 100%, 100% 48px;
}
a{color:inherit;text-decoration:none}
.wrap{max-width:1040px;margin:0 auto;padding:36px 20px 64px}

@keyframes rise{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}
.anim{animation:rise .45s cubic-bezier(.22,1,.36,1) both}
.d1{animation-delay:.05s}.d2{animation-delay:.10s}.d3{animation-delay:.15s}.d4{animation-delay:.20s}
@media(prefers-reduced-motion:reduce){.anim{animation:none}}

/* Masthead */
.mast{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:flex-end;gap:18px;padding-bottom:22px;border-bottom:1px solid var(--line)}
.eyebrow{font-family:var(--mono);font-size:11px;letter-spacing:.12em;text-transform:uppercase;color:var(--accent);margin-bottom:6px}
h1{margin:0;font-size:clamp(28px,4vw,38px);font-weight:700;letter-spacing:-.03em;line-height:1.1}
.kpis{display:flex;flex-wrap:wrap;gap:22px;font-variant-numeric:tabular-nums}
.kpi{border-left:1px solid var(--line);padding-left:14px}
.kpi b{display:block;font-family:var(--mono);font-size:10px;letter-spacing:.08em;text-transform:uppercase;color:var(--dim);font-weight:500}
.kpi span{font-family:var(--mono);font-size:15px;font-weight:600;color:var(--fg)}

/* Feed Strip */
.feeds{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:12px;margin-top:20px}
.feed{background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:14px 16px;display:flex;flex-direction:column;gap:10px}
.feed-top{display:flex;justify-content:space-between;align-items:center;gap:8px}
.feed-title{font-weight:600;font-size:14px;display:flex;align-items:center;gap:8px}
.dot{width:7px;height:7px;border-radius:50%;background:var(--accent);display:inline-block}
.dot.green{background:var(--ok)}
.feed-url{font-family:var(--mono);font-size:12px;color:var(--muted);background:var(--bg);border:1px solid var(--line);border-radius:6px;padding:7px 10px;word-break:break-all;user-select:all}
.feed-actions{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.btn{font-family:var(--sans);font-size:12px;font-weight:600;padding:6px 12px;border-radius:6px;border:1px solid var(--line-strong);background:var(--surface-2);color:var(--fg);cursor:pointer;transition:border-color .15s,background .15s}
.btn:hover{border-color:var(--fg)}
.btn.primary{background:var(--accent);border-color:var(--accent);color:#fff}
.btn.primary:hover{filter:brightness(1.08)}
.hint{font-size:12px;color:var(--dim);margin-top:8px}

/* Section Headers */
.sec-head{display:flex;justify-content:space-between;align-items:baseline;gap:12px;margin:34px 0 12px;padding-bottom:8px;border-bottom:1px solid var(--line)}
.sec-head h2{margin:0;font-size:15px;font-weight:600;letter-spacing:.02em;text-transform:uppercase;color:var(--fg)}
.sec-sub{font-family:var(--mono);font-size:12px;color:var(--dim);font-variant-numeric:tabular-nums}

/* Zones */
.zones{display:grid;grid-template-columns:repeat(4,1fr);gap:10px}
@media(max-width:700px){.zones{grid-template-columns:repeat(2,1fr)}}
.zone{background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:13px 14px}
.zone-k{font-family:var(--mono);font-size:11px;color:var(--muted);letter-spacing:.05em}
.zone-v{font-family:var(--mono);font-size:18px;font-weight:700;margin:4px 0 2px;font-variant-numeric:tabular-nums}
.zone-h{font-size:12px;color:var(--dim)}

/* Races + News Asymmetric Grid */
.race-grid{display:grid;grid-template-columns:1.45fr .95fr;gap:16px;align-items:start}
@media(max-width:860px){.race-grid{grid-template-columns:1fr}}
.panel{background:var(--surface);border:1px solid var(--line);border-radius:10px;overflow:hidden}
.panel-bar{display:flex;justify-content:space-between;align-items:center;padding:11px 14px;border-bottom:1px solid var(--line);background:var(--surface-2)}
.panel-title{font-size:13px;font-weight:600}
.tabs{display:flex;gap:4px}
.tab{font-size:12px;padding:3px 9px;border-radius:5px;border:1px solid transparent;background:transparent;color:var(--muted);cursor:pointer}
.tab.active{background:var(--bg);border-color:var(--line-strong);color:var(--fg);font-weight:600}

.race-list{list-style:none;margin:0;padding:0;max-height:420px;overflow-y:auto}
.race-item{display:grid;grid-template-columns:86px 1fr auto;gap:10px;align-items:center;padding:11px 14px;border-bottom:1px solid var(--line)}
.race-item:last-child{border-bottom:0}
.race-item:hover{background:rgba(255,255,255,.02)}
.race-date{font-family:var(--mono);font-size:12px;color:var(--muted);font-variant-numeric:tabular-nums}
.race-name{font-weight:600;font-size:13.5px;display:block;line-height:1.35}
.race-name:hover{color:var(--accent)}
.race-meta{font-size:12px;color:var(--dim);margin-top:2px;display:flex;flex-wrap:wrap;gap:6px;align-items:center}
.tag{font-family:var(--mono);font-size:10.5px;padding:1px 6px;border-radius:4px;border:1px solid var(--line-strong);color:var(--muted)}
.tag.target{border-color:var(--accent);color:var(--accent);background:var(--accent-soft)}
.badge{font-family:var(--mono);font-size:11px;padding:3px 8px;border-radius:99px;white-space:nowrap;border:1px solid var(--line);color:var(--muted)}
.badge.open{color:var(--ok);border-color:rgba(43,212,125,.35);background:var(--ok-soft)}
.badge.soon{color:var(--warn);border-color:rgba(229,169,59,.4);background:var(--warn-soft)}
.badge.closed{color:var(--dim)}

.news-list{list-style:none;margin:0;padding:0}
.news-item{padding:11px 14px;border-bottom:1px solid var(--line)}
.news-item:last-child{border-bottom:0}
.news-item:hover{background:rgba(255,255,255,.02)}
.news-d{font-family:var(--mono);font-size:11px;color:var(--dim);display:block;margin-bottom:2px}
.news-t{font-size:13px;line-height:1.45;display:block;color:var(--fg)}
.news-t:hover{color:var(--accent)}

/* Plan Table */
.tbl-wrap{background:var(--surface);border:1px solid var(--line);border-radius:10px;overflow-x:auto}
table{width:100%;border-collapse:collapse;font-size:13px;font-variant-numeric:tabular-nums}
th,td{padding:9px 12px;text-align:left;border-bottom:1px solid var(--line);vertical-align:middle}
tr:last-child td{border-bottom:0}
th{font-family:var(--mono);font-size:11px;font-weight:500;color:var(--dim);text-transform:uppercase;letter-spacing:.06em;background:var(--surface-2)}
tr.now td{background:var(--ok-soft)}
tr.now td:first-child{box-shadow:inset 3px 0 0 var(--ok)}
tr.race td{background:var(--accent-soft)}
tr.race td:first-child{box-shadow:inset 3px 0 0 var(--accent)}
.mono{font-family:var(--mono)}
.q{color:#ff7b72}
.l{color:#79c0ff}

.foot{margin-top:36px;padding-top:16px;border-top:1px solid var(--line);font-family:var(--mono);font-size:11.5px;color:var(--dim);display:flex;flex-wrap:wrap;justify-content:space-between;gap:8px}
@media(max-width:600px){
  .race-item{grid-template-columns:1fr;gap:4px}
  .badge{justify-self:start}
}
</style>
</head>
<body>
<div class="wrap">
__BODY__
</div>
<script>
function copyUrl(id, btn){
  var el = document.getElementById(id);
  if(!el) return;
  var txt = el.textContent.trim();
  if(navigator.clipboard && navigator.clipboard.writeText){
    navigator.clipboard.writeText(txt).then(function(){
      var old = btn.textContent;
      btn.textContent = '已复制';
      setTimeout(function(){ btn.textContent = old; }, 1400);
    });
  }
}
function filterRaces(mode, btn){
  var tabs = document.querySelectorAll('.tab');
  for(var i=0;i<tabs.length;i++) tabs[i].classList.remove('active');
  btn.classList.add('active');
  var items = document.querySelectorAll('.race-item');
  for(var j=0;j<items.length;j++){
    var it = items[j];
    var reg = it.getAttribute('data-region');
    var st = it.getAttribute('data-open');
    var show = (mode==='all') || (mode==='jzh' && reg==='江浙沪') || (mode==='open' && st==='1');
    it.style.display = show ? '' : 'none';
  }
}
</script>
</body>
</html>
"""


def esc(s):
    return htmllib.escape(str(s or ''), quote=True)


def write_html(plan, zones, seq, results, updated, zones_source, races_data):
    total_km = sum(w['volumeKm'] for w in plan['weeks'])
    today = datetime.date.today().isoformat()

    cur_w = None
    for w in plan['weeks']:
        if w['start'] <= today <= w['end']:
            cur_w = w['w']
            break

    plan_rows = []
    for w in plan['weeks']:
        q = [x for x in w['sessions'] if x['kind'] in ('quality', 'test')]
        lng = [x for x in w['sessions'] if x['kind'] == 'long']
        race = [x for x in w['sessions'] if x['kind'] == 'race']
        klass = ''
        if race:
            klass = ' class="race"'
        elif cur_w == w['w']:
            klass = ' class="now"'
        qtxt = q[0]['title'] if q else '—'
        ltxt = '%s km' % lng[0]['km'] if lng else ('比赛 21.1 km' if race else '—')
        plan_rows.append(
            '<tr%s><td class="mono">W%02d</td><td class="mono">%s ~ %s</td><td>%s</td>'
            '<td class="q">%s</td><td class="l mono">%s</td><td class="mono">%s km</td></tr>'
            % (klass, w['w'], esc(w['start'][5:]), esc(w['end'][5:]), esc(w['theme']),
               esc(qtxt), esc(ltxt), esc(w['volumeKm']))
        )

    plan_webcal = ICS_URL.replace('https://', 'webcal://')
    races_webcal = RACES_ICS_URL.replace('https://', 'webcal://')

    # 赛事列表 HTML
    race_items = []
    for r in races_data.get('races', []):
        st = r.get('regStatus', '')
        is_open = '1' if ('报名中' in st or '即将报名' in st) else '0'
        b_cls = 'badge'
        if '报名中' in st:
            b_cls += ' open'
        elif '即将' in st:
            b_cls += ' soon'
        elif '截止' in st:
            b_cls += ' closed'

        tags_html = ''.join(
            '<span class="tag%s">%s</span>' % (' target' if '目标' in t else '', esc(t))
            for t in (r.get('tags') or [])[:3]
        )
        city_short = (r.get('city') or '').split(' ')
        city_short = ' '.join(city_short[:2])
        url = r.get('url') or '#'
        race_items.append(
            '<li class="race-item" data-region="%s" data-open="%s">'
            '<span class="race-date">%s</span>'
            '<div><a class="race-name" href="%s" target="_blank" rel="noopener">%s</a>'
            '<div class="race-meta"><span>%s</span>%s</div></div>'
            '<span class="%s">%s</span>'
            '</li>'
            % (esc(r.get('region', '')), is_open, esc(r.get('date', '')),
               esc(url), esc(r.get('name', '')), esc(city_short),
               tags_html, b_cls, esc(st))
        )

    news_items = []
    for n in races_data.get('news', []):
        news_items.append(
            '<li class="news-item">'
            '<span class="news-d">%s</span>'
            '<a class="news-t" href="%s" target="_blank" rel="noopener">%s</a>'
            '</li>'
            % (esc(n.get('date', '')), esc(n.get('url', '#')), esc(n.get('title', '')))
        )

    zones_meta = [
        ('E', '轻松跑 E · 75%', 'HR ≤150'),
        ('T', '阈值跑 T', 'HR 168–178'),
        ('I', '间歇跑 I', 'HR 180–190'),
        ('R', '重复跑 R', '神经肌肉速度'),
    ]
    zones_html = ''.join(
        '<div class="zone"><div class="zone-k">%s</div>'
        '<div class="zone-v">%s – %s</div>'
        '<div class="zone-h">%s</div></div>'
        % (lbl, esc(zones[k][0]), esc(zones[k][1]), hint)
        for k, lbl, hint in zones_meta
    )

    body = []
    # Masthead
    body.append(
        '<header class="mast anim">'
        '<div><div class="eyebrow">TRAINING &amp; RACE TELEMETRY</div>'
        '<h1>训练计划</h1></div>'
        '<div class="kpis">'
        '<div class="kpi"><b>周期</b><span>%s → %s</span></div>'
        '<div class="kpi"><b>目标</b><span>%s</span></div>'
        '<div class="kpi"><b>总跑量</b><span>%d km</span></div>'
        '<div class="kpi"><b>VDOT</b><span>%.1f</span></div>'
        '</div></header>'
        % (esc(plan['startDate']), esc(plan['raceDate']), esc(plan['raceGoal']),
           total_km, zones['vdot'])
    )

    # Dual ICS Push Strip
    body.append(
        '<section class="anim d1">'
        '<div class="feeds">'
        '<div class="feed">'
        '<div class="feed-top"><span class="feed-title"><span class="dot green"></span>训练计划日历推送</span><span class="sec-sub">%d 课次</span></div>'
        '<div class="feed-url" id="url-plan">%s</div>'
        '<div class="feed-actions">'
        '<button class="btn primary" onclick="copyUrl(\'url-plan\',this)">复制链接</button>'
        '<a class="btn" href="%s">系统订阅</a>'
        '<a class="btn" href="plan.ics">下载 .ics</a>'
        '</div></div>'
        '<div class="feed">'
        '<div class="feed-top"><span class="feed-title"><span class="dot"></span>马拉松赛程与资讯推送</span><span class="sec-sub">%d 场赛事</span></div>'
        '<div class="feed-url" id="url-races">%s</div>'
        '<div class="feed-actions">'
        '<button class="btn primary" onclick="copyUrl(\'url-races\',this)">复制链接</button>'
        '<a class="btn" href="%s">系统订阅</a>'
        '<a class="btn" href="races.ics">下载 .ics</a>'
        '</div></div>'
        '</div>'
        '<div class="hint">支持小米日历 URL 导入与 ICSx⁵ 定时同步（日历会自动覆盖更新）。</div>'
        '</section>'
        % (sum(len(w['sessions']) for w in plan['weeks']), esc(ICS_URL), esc(plan_webcal),
           len(races_data.get('races', [])), esc(RACES_ICS_URL), esc(races_webcal))
    )

    # Pace Zones
    body.append(
        '<section class="anim d2">'
        '<div class="sec-head"><h2>配速区间</h2><span class="sec-sub">%s</span></div>'
        '<div class="zones">%s</div>'
        '</section>'
        % (esc(zones_source), zones_html)
    )

    # Marathon Races & News
    body.append(
        '<section class="anim d3">'
        '<div class="sec-head"><h2>马拉松比赛资讯与赛程</h2><span class="sec-sub">更新 %s</span></div>'
        '<div class="race-grid">'
        '<div class="panel">'
        '<div class="panel-bar"><span class="panel-title">近期赛程与报名</span>'
        '<div class="tabs">'
        '<button class="tab active" onclick="filterRaces(\'all\',this)">全部</button>'
        '<button class="tab" onclick="filterRaces(\'jzh\',this)">江浙沪</button>'
        '<button class="tab" onclick="filterRaces(\'open\',this)">可报名</button>'
        '</div></div>'
        '<ul class="race-list">%s</ul>'
        '</div>'
        '<div class="panel">'
        '<div class="panel-bar"><span class="panel-title">赛事资讯速递</span></div>'
        '<ul class="news-list">%s</ul>'
        '</div>'
        '</div></section>'
        % (esc(races_data.get('fetchedAt') or updated),
           ''.join(race_items) or '<li class="race-item"><span>暂无赛程数据</span></li>',
           ''.join(news_items) or '<li class="news-item"><span>暂无最新资讯</span></li>')
    )

    # 15-week Schedule Table
    body.append(
        '<section class="anim d4">'
        '<div class="sec-head"><h2>周计划总览</h2><span class="sec-sub">绿标 当前周 · 橙标 比赛周</span></div>'
        '<div class="tbl-wrap"><table><thead><tr>'
        '<th>周</th><th>日期</th><th>阶段</th><th>质量课</th><th>长距离</th><th>跑量</th>'
        '</tr></thead><tbody>%s</tbody></table></div>'
        '</section>'
        % ''.join(plan_rows)
    )

    body.append(
        '<footer class="foot">'
        '<span>训练计划 · seq.%d</span>'
        '<span>最近构建 %s</span>'
        '</footer>'
        % (seq, esc(updated))
    )

    html = HTML_TEMPLATE.replace('__BODY__', '\n'.join(body))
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

    results = load_latest_result()
    zones, zones_source = build_zones(results)
    plan['zones'] = zones
    races_data = load_races()

    if seq != old_seq or not prev_updated:
        _tz = datetime.timezone(datetime.timedelta(hours=8))
        updated = datetime.datetime.now(_tz).strftime('%Y-%m-%d %H:%M')
    else:
        updated = prev_updated
    plan['updated'] = updated

    with open(os.path.join(HERE, 'plan.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(plan, f, ensure_ascii=False, indent=1)

    plan_ics_path, plan_raw = write_plan_ics(plan, seq, zones, updated)
    races_ics_path, races_raw = write_races_ics(races_data, seq)
    html_path = write_html(plan, zones, seq, results, updated, zones_source, races_data)

    # 清理不再保留的 CHANGELOG.md
    ch_path = os.path.join(DOCS, 'CHANGELOG.md')
    if os.path.exists(ch_path):
        os.remove(ch_path)

    print('PLAN  :', plan_ics_path, '|', len(plan_raw), 'bytes |',
          plan_raw.count(b'BEGIN:VEVENT'), 'VEVENT')
    print('RACES :', races_ics_path, '|', len(races_raw), 'bytes |',
          races_raw.count(b'BEGIN:VEVENT'), 'VEVENT')
    print('HTML  :', html_path)
    print('SEQ   :', seq, '|', zones_source)


if __name__ == '__main__':
    main()
