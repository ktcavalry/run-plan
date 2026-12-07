# -*- coding: utf-8 -*-
"""CI 用的 ICS 合规校验：解析 docs/plan.ics 并断言硬约束。"""
import io, os, sys, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(HERE, 'docs', 'plan.ics')

fails = []
def check(cond, msg):
    if cond:
        print('  OK   ' + msg)
    else:
        print('  FAIL ' + msg)
        fails.append(msg)


def unfold(raw_text):
    """展开折行：CRLF + 空格/制表 = 续行"""
    lines = raw_text.replace('\r\n', '\n').split('\n')
    out = []
    for ln in lines:
        if ln[:1] in (' ', '\t') and out:
            out[-1] += ln[1:]
        else:
            out.append(ln)
    return out


def main():
    raw = open(PATH, 'rb').read()
    text = raw.decode('utf-8')     # 必须能整体解码，否则多字节被切

    print('== 字节层 ==')
    check(raw.count(b'\r\n') == raw.count(b'\n'),
          '无裸 LF（CRLF = %d）' % raw.count(b'\r\n'))
    over = [(i, len(l)) for i, l in enumerate(raw.split(b'\r\n')) if len(l) > 75]
    check(not over, '所有行 <=75 字节' + ('' if not over else ' 超长: %s' % over[:3]))
    check(len(text) > 10000, '文件非空（%d 字节 / %d 字符）' % (len(raw), len(text)))

    lines = [l for l in unfold(text) if l != '']

    print('== 结构层 ==')
    check(lines[0] == 'BEGIN:VCALENDAR', '以 BEGIN:VCALENDAR 开头')
    check(lines[-1] == 'END:VCALENDAR', '以 END:VCALENDAR 结尾')
    check('VERSION:2.0' in lines, 'VERSION:2.0')
    check(any(l.startswith('PRODID:') for l in lines), 'PRODID 存在')
    check('BEGIN:VTIMEZONE' in lines and 'TZID:Asia/Shanghai' in lines,
          '内嵌 Asia/Shanghai VTIMEZONE')

    nv = lines.count('BEGIN:VEVENT')
    ne = lines.count('END:VEVENT')
    check(nv == ne and nv > 90, 'VEVENT 配对（%d / %d）' % (nv, ne))

    print('== 事件层 ==')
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
    check(len(uids) == len(set(uids)), 'UID 全局唯一（%d 个）' % len(uids))
    check(all('SEQUENCE' in e for e in events), '每个事件都有 SEQUENCE')
    check(all('LAST-MODIFIED' in e for e in events),
          '每个事件都有 LAST-MODIFIED（订阅端据此判断事件是否变化）')
    check(all(any(k.startswith('DTSTART') for k in e) for e in events),
          '每个事件都有 DTSTART')
    check(all(any(k.startswith('DTEND') for k in e) for e in events),
          '每个事件都有 DTEND')

    print('== 日期合理性 ==')
    dts = []
    for e in events:
        for k, vs in e.items():
            if k.startswith('DTSTART') and vs[0][:8].isdigit():
                dts.append(datetime.datetime.strptime(vs[0][:8], '%Y%m%d').date())
    check(dts, '能解析出 %d 个开始日期' % len(dts))
    check(min(dts) >= datetime.date(2026, 12, 1), '最早事件 >= 2026-12（%s）' % min(dts))
    check(max(dts) <= datetime.date(2027, 4, 1), '最晚事件 <= 2027-04（%s）' % max(dts))
    span = (max(dts) - min(dts)).days
    check(100 <= span <= 115, '跨度 %d 天（应 ≈105 = 15 周）' % span)

    # 每周都该有事件
    weeks = {}
    for d in dts:
        weeks.setdefault(d.isocalendar()[1], 0)
        weeks[d.isocalendar()[1]] += 1
    check(len(weeks) >= 15, '覆盖 >=15 个 ISO 周（实际 %d）' % len(weeks))

    print('== 编码层 ==')
    check('\\n' in text, 'DESCRIPTION 用 \\n 转义换行')
    check(text.count('\n') == text.count('\r\n') or raw.count(b'\n') == raw.count(b'\r\n'),
          '行尾统一')
    # 折叠不得切断多字节字符：整体解码已通过，双重确认无 U+FFFD
    check('\ufffd' not in text, '无替换字符（多字节未被切断）')

    print()
    if fails:
        print('校验失败 %d 项' % len(fails))
        for f in fails:
            print(' - ' + f)
        sys.exit(1)
    print('全部校验通过：%d 个事件 / %d 字节' % (len(events), len(raw)))


if __name__ == '__main__':
    main()
