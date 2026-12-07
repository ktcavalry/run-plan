# -*- coding: utf-8 -*-
"""CI 用的 ICS 合规校验：校验 docs/plan.ics 与 docs/races.ics。"""
import datetime
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

fails = []


def check(cond, msg):
    if cond:
        print('  OK   ' + msg)
    else:
        print('  FAIL ' + msg)
        fails.append(msg)


def unfold(raw_text):
    lines = raw_text.replace('\r\n', '\n').split('\n')
    out = []
    for ln in lines:
        if ln[:1] in (' ', '\t') and out:
            out[-1] += ln[1:]
        else:
            out.append(ln)
    return out


def validate_file(filename, min_events=1, check_plan_span=False):
    path = os.path.join(HERE, 'docs', filename)
    print(f'=== {filename} ===')
    if not os.path.exists(path):
        check(False, f'{filename} 文件存在')
        return

    raw = open(path, 'rb').read()
    text = raw.decode('utf-8')

    n_crlf = raw.count(b'\r\n')
    check(n_crlf == raw.count(b'\n'), '无裸 LF（CRLF = %d）' % n_crlf)
    over = [(i, len(l)) for i, l in enumerate(raw.split(b'\r\n')) if len(l) > 75]
    check(not over, '所有行 <=75 字节' + ('' if not over else f' 超长: {over[:3]}'))
    check('\ufffd' not in text, '无替换字符（多字节未被切断）')

    lines = [l for l in unfold(text) if l != '']
    check(lines[0] == 'BEGIN:VCALENDAR', '以 BEGIN:VCALENDAR 开头')
    check(lines[-1] == 'END:VCALENDAR', '以 END:VCALENDAR 结尾')
    check('VERSION:2.0' in lines, 'VERSION:2.0')
    check('BEGIN:VTIMEZONE' in lines and 'TZID:Asia/Shanghai' in lines,
          '内嵌 Asia/Shanghai VTIMEZONE')

    nv = lines.count('BEGIN:VEVENT')
    ne = lines.count('END:VEVENT')
    check(nv == ne and nv >= min_events, f'VEVENT 配对（{nv} / {ne}）')

    events = []
    cur = None
    for l in lines:
        if l == 'BEGIN:VEVENT':
            cur = {}
        elif l == 'END:VEVENT':
            if cur is not None:
                events.append(cur)
            cur = None
        elif cur is not None and ':' in l and not l.startswith(' '):
            k, v = l.split(':', 1)
            cur.setdefault(k, []).append(v)

    check(all('UID' in e for e in events), '每个事件都有 UID')
    uids = [e['UID'][0] for e in events]
    check(len(uids) == len(set(uids)), f'UID 全局唯一（{len(uids)} 个）')
    check(all('SEQUENCE' in e for e in events), '每个事件都有 SEQUENCE')
    check(all('LAST-MODIFIED' in e for e in events), '每个事件都有 LAST-MODIFIED')
    check(all(any(k.startswith('DTSTART') for k in e) for e in events), '每个事件都有 DTSTART')
    check(all(any(k.startswith('DTEND') for k in e) for e in events), '每个事件都有 DTEND')

    if check_plan_span:
        dts = []
        for e in events:
            for k, vs in e.items():
                if k.startswith('DTSTART') and vs[0][:8].isdigit():
                    dts.append(datetime.datetime.strptime(vs[0][:8], '%Y%m%d').date())
        span = (max(dts) - min(dts)).days
        check(100 <= span <= 115, f'跨度 {span} 天（应 ≈105 = 15 周）')


def main():
    validate_file('plan.ics', min_events=90, check_plan_span=True)
    validate_file('races.ics', min_events=1, check_plan_span=False)
    print()
    if fails:
        print('校验失败 %d 项' % len(fails))
        sys.exit(1)
    print('全部校验通过')


if __name__ == '__main__':
    main()
