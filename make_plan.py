# -*- coding: utf-8 -*-
"""一次性生成 plan.json —— 15 周合并版课表（⑬ 的 W2-W15 + ⑪ 的 W1 测试周）"""
import json, datetime, os

START = datetime.date(2026, 12, 7)   # 周一
RACE_DATE = '2027-03-21'
RACE_NAME = '上海半马（浦东金标）'
RACE_GOAL = '1:50:00（5\'12"/km）'

def _prev():
    """读回上一版 plan.json 的元信息 —— make_plan 只重建「课表」，
    绝不把 seq 往回拨、也不丢掉 build.py 算出来的 zones。
    否则 make_plan 与 build 会互相覆盖，CI 每跑一次就产生一次空提交。"""
    import json as _j
    _p = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'plan.json')
    try:
        with open(_p, encoding='utf-8') as _f:
            _o = _j.load(_f)
    except Exception:
        return 2, None
    return max(2, int(_o.get('seq') or 2)), _o.get('zones')


def d(w, off):
    return (START + datetime.timedelta(days=7 * (w - 1) + off)).isoformat()

def s(date, time, kind, title, dur, km, desc):
    return dict(date=date, time=time, kind=kind, title=title,
                durMin=dur, km=km, desc=desc)

# 每周：(周次, 主题, 周跑量, 周四km, 周五km, 周六km, 质量课dict, 备注)
TEMPLATE = [
 (2,  '基础 I · 首次 T 区', 28, 5, 5, 9,
  dict(title='🔥 4×1000m @5\'20"（T 阈值）', km=9, dur=60,
       desc=['配速 5\'20"–5\'15"（≈T 区，能说短句）',
             '组间慢跑 90 秒–2 分钟，不等心率完全落下',
             '含热身 20min + 收操 10min',
             '要点：习惯「四组一样快」，不是第一组最快']),
  '第一次把 1000m 跑成「可控的重复」，不是拼命'),
 (3,  '基础 II · T 区拉长', 30, 5, 5, 10,
  dict(title='🔥 3×1600m @5\'20"（T 阈值）', km=10, dur=68,
       desc=['配速 5\'20"–5\'15"，单段拉到 1600m',
             '组间慢跑 2\'30"',
             '含热身 20min + 收操 10min',
             '要点：第 3 组允许掉 3 秒，但不许掉 10 秒']),
  '段落变长，配速不变，这才是练阈值'),
 (4,  '减量周', 24, 4, 4, 9,
  dict(title='🔥 4×800m @5\'15"（T 阈值·减量）', km=7, dur=50,
       desc=['配速 5\'15"，量砍一半',
             '组间慢跑 90 秒',
             '含热身 20min + 收操 10min',
             '要点：减量周不许「顺手加点」']),
  '元旦周，睡够比多跑重要'),
 (5,  '基础 III · 连续阈值', 32, 6, 6, 10,
  dict(title='🔥 2×10min 连续 @5\'20"（T 阈值）', km=10, dur=62,
       desc=['配速 5\'20"，连续 10 分钟不停',
             '组间慢跑 3 分钟',
             '含热身 20min + 收操 10min',
             '要点：连续段是「维持」，不是「冲刺 10 分钟」']),
  '从「分段」过渡到「连续保持」，这是半马的关键能力'),
 (6,  '提高 I · 首开 VO2max', 34, 6, 6, 11,
  dict(title='🔥 6×1000m @4\'50"（I 间歇）', km=11, dur=68,
       desc=['配速 4\'55"–4\'45"（I 区，必须喘）',
             '组间慢跑 3 分钟（心率降到 130 左右再起）',
             '含热身 20min + 收操 10min',
             '要点：第 1 组必须感觉「太慢了」才对——I 区崩都是第一组冲快']),
  '首开 I 区：这区练的就是你缺氧的短板'),
 (7,  '阈值强化', 37, 7, 7, 13,
  dict(title='🔥 20min 连续 @5\'20"（T 阈值）', km=10, dur=62,
       desc=['配速 5\'20"，20 分钟一口气不歇',
             '含热身 20min + 收操 10min',
             '要点：前 5 分钟一定要「憋住」，后 5 分钟才加速']),
  '20 分钟不歇的阈值课，半马能力的直接预演'),
 (8,  '检验周 + 减量', 30, 5, 5, 11,
  dict(title='📏 5km 计时（目标 ≤25:00）', km=9, dur=65, kind='test',
       desc=['目标 25:00 以内 = 5\'00"/km',
             '配速分配：第 1 km 5\'05"、第 2 km 5\'00"、第 3–4 km 4\'58"、最后 1 km 尽力',
             '含热身 20min + 收操 10min',
             '不达标就把半马目标降到 1:55，别硬撑 1:50']),
  '★ 第一个检验点：达标 1:50 有戏，不达标改 1:55'),
 (9,  '春节周 · 保量不加量', 36, 6, 6, 14,
  dict(title='🔥 5×1000m @4\'50"（I 间歇·减 1 组）', km=10, dur=66,
       desc=['配速 4\'55"–4\'45"',
             '组间慢跑 3 分钟',
             '含热身 20min + 收操 10min',
             '要点：春节饭局多、睡不好，这周只保量不加量']),
  '过年别断训，也别补课，跑了就算赢'),
 (10, '提高 II', 40, 7, 7, 15,
  dict(title='🔥 6×1000m @4\'50"（I 间歇）', km=11, dur=70,
       desc=['配速 4\'55"–4\'45"',
             '组间慢跑 3 分钟',
             '含热身 20min + 收操 10min',
             '要点：和 W6 同样的课，看看是不是更轻松了']),
  '节后恢复加量，与 W6 同课对比进步'),
 (11, '专项 I · 长段落', 43, 8, 8, 15,
  dict(title='🔥 3×2000m @5\'20"（T 阈值）', km=12, dur=75,
       desc=['配速 5\'20"–5\'15"，单段 2000m',
             '组间慢跑 3 分钟',
             '含热身 20min + 收操 10min',
             '要点：2000m 段是半马最像的一段']),
  '最长的一段阈值，配速纪律比意志更重要'),
 (12, '峰值周 + 半马配速演练', 47, 9, 9, 20,
  dict(title='🔥 5×800m @4\'45"（I 间歇）', km=9, dur=62,
       desc=['配速 4\'50"–4\'45"',
             '组间慢跑 2\'30"',
             '含热身 20min + 收操 10min',
             '周六 20km 里含 2×4km @5\'12"（= 目标半马配速）']),
  '★ 峰值周。周六那 2×4km 才是本周真正的考试'),
 (13, '专项 II · 最后质量课', 38, 7, 7, 16,
  dict(title='🔥 4×600m @4\'45"（I 间歇）', km=8, dur=55,
       desc=['配速 4\'50"–4\'45"',
             '组间慢跑 2\'30"',
             '含热身 20min + 收操 10min',
             '要点：这是赛前最后一次真正的强度课']),
  '最后一次强度课，跑完就该收着了'),
 (14, '减量 I', 28, 5, 5, 11,
  dict(title='🔥 4×400m @3\'40"（R 重复）+ 4×100m 加速', km=7, dur=50,
       desc=['400m 配速 3\'40"（快，但每组之间走够 3 分钟）',
             '4×100m 加速跑：80% 用力，不测时间',
             '含热身 20min + 收操 10min',
             '要点：撤掉所有长间歇，只保留神经肌肉的「快感」']),
  '减量开始：量降 40%，配速不变'),
 (15, '减量 II + 赛周', 8, 4, 0, 0,
  dict(title='🔥 2×300m @3\'35"（R 重复·最后一次动腿）', km=4, dur=40,
       desc=['300m 两趟，每趟之间走 5 分钟',
             '这只是「提醒腿还记得怎么快」，不是训练',
             '含热身 15min + 收操 10min',
             '周四之后彻底不动腿']),
  '周二之后只做轻松慢跑和拉伸，周日比赛'),
]

weeks = []

# ---------- W1：测试周（来自 ⑪ 的赛前减量 + 1000m 测试）----------
weeks.append(dict(
    w=1, start=d(1, 0), end=d(1, 6), theme='测试周 / 减量', volumeKm=16,
    note='★ 12/11 的 1000m 测试是整份自适应引擎的第一个标定点，务必跑',
    sessions=[
        s(d(1,0), '16:30', 'strength', '💪 田径社力量（降到 60–70% 重量）', 50, 0,
          ['本周测试，重量降到平时 60–70%，不做力竭组',
           '练完 + 轻松 20min + 4×100m 加速跑',
           '提前跟社长说明周五有 1000m 测试']),
        s(d(1,1), '16:30', 'easy', '🏃 轻松跑 20min（纯恢复）', 28, 3,
          ['力量次日，只求放松',
           '配速 6\'20"–6\'50" 都行，心率 ≤140',
           '一句话：今天越慢越好']),
        s(d(1,2), '16:30', 'strength', '💪 田径社力量（轻量）+ 3×400m @76"', 55, 5,
          ['力量轻量，不力竭',
           '3×400m 配速 76 秒/圈，组间走 3 分钟',
           '目的只是「熟悉 76 秒的感觉」，不是练体能']),
        s(d(1,3), '16:30', 'rest', '😴 休息 / 20min 慢跑（二选一）', 0, 0,
          ['测试前 2 天，不练体能',
           '想动就 20min 慢跑，心率 ≤140',
           '今晚多睡 1 小时，比什么都管用']),
        s(d(1,4), '16:30', 'test', '📏 ★ 1000m 测试（目标 3\'10"）', 70, 8,
          ['目标 3\'10"，分圈 76" + 75" + 最后 200m 全交',
           '第一圈绝不超 76 秒，感觉「像散步」就对了',
           '热身：慢跑 15min + 动态拉伸 + 3–4×80m 加速',
           '成功标准：主目标 sub 3\'10"，可接受 3\'12"–3\'15"',
           '跑完立刻把成绩（含分圈、体感、有没有上酸）发我']),
        s(d(1,5), '09:00', 'easy', '🏃 恢复慢跑 30min', 32, 5,
          ['配速 6\'30"–7\'00"，随便慢',
           '跑完拉伸 10min',
           '把测试的腿「冲一冲」']),
        s(d(1,6), 'all-day', 'rest', '😴 完全休息', 0, 0,
          ['什么都不做，睡够',
           '这周的适应全部发生在今天']),
    ]))

# ---------- W2–W15：模板生成 ----------
for (n, theme, vol, thu, fri, sat, q, note) in TEMPLATE:
    wd = START + datetime.timedelta(days=7 * (n - 1))
    ss = []
    deload = theme.startswith('减量')
    ss.append(s(d(n,0), '16:30', 'strength',
                '💪 田径社力量' + ('（减量·不力竭）' if deload else ''), 50, 0,
                (['本周减量：重量降到平时 60–70%，不做力竭组']
                 if deload else
                 ['按田径社安排执行，重点放在爆发力与核心，不追求极限重量',
                  '练的是「发力经济性」和防伤，不是健美式大重量']) +
                ['力量后如果腿还有劲，可加 15–20min 轻松跑（心率 ≤140）']))
    ss.append(s(d(n,1), '16:30', q.get('kind', 'quality'), q['title'], q['dur'], q['km'], q['desc']))
    ss.append(s(d(n,2), '16:30', 'strength',
                '💪 田径社力量' + ('（减量·不力竭）' if deload else ''), 50, 0,
                (['减量周：轻量，不力竭'] if deload else
                 ['按田径社安排执行',
                  '明天是质量课，今晚别练到腿软']) +
                ['力量后可选 15–20min 轻松跑（心率 ≤140）']))
    ss.append(s(d(n,3), '16:30', 'easy', f'🏃 轻松跑 {thu}km', 0, thu,
                [f'{thu}km，配速 6\'05"–6\'40"，心率 ≤150',
                 '力量次日，纯恢复配速，跑快就白练',
                 '全程能说完整长句才算对']))
    if fri:
        ss.append(s(d(n,4), '16:30', 'easy', f'🏃 轻松跑 {fri}km', 0, fri,
                    [f'{fri}km，配速 6\'05"–6\'40"，心率 ≤150',
                     '明天长距离，今天不要加戏']))
    else:
        ss.append(s(d(n,4), 'all-day', 'rest', '😴 休息（赛周蓄力）', 0, 0,
                    ['赛周：保存糖原，不要动腿', '检查比赛装备、号码、交通']))
    if sat:
        desc = [f'{sat}km，配速 6\'05"–6\'30"，心率 140–155',
                '起步用最慢端，最后 1/3 可快 10–15 秒，但不得进 T 区',
                '带水；超过 90 分钟补一根胶']
        if n == 12:
            desc = ['20km，其中第 8–12km 与第 13–17km 各跑 4km @5\'12"（目标半马配速）',
                    '其余段落 6\'05"–6\'30"，心率 140–155',
                    '这是全周期最重要的一节课：半马配速能不能撑住 8km',
                    '带 2 根胶 + 水，练「边跑边补」']
        ss.append(s(d(n,5), '09:00', 'long', f'🛣️ 长距离 {sat}km', 0, sat, desc))
    else:
        ss.append(s(d(n,5), 'all-day', 'rest', '😴 休息（赛前一天）', 0, 0,
                    ['只做 15min 慢跑 + 拉伸，或者完全不动',
                     '碳水正常吃，别尝试新东西']))
    if n == 15:
        ss.append(s(d(n,6), '07:00', 'race',
                    f'🏁 {RACE_NAME} 目标 {RACE_GOAL}', 130, 21.1,
                    ['目标 1:50 = 5\'12"/km，配速纪律 > 意志',
                     '分段：5km 25\'50" / 10km 51\'45" / 15km 1:17\'30" / 终点 1:50',
                     '前 5km 必须慢 3–5 秒，被人超过不要追',
                     '补胶：8km、15km 各一根；每个水站都喝',
                     '鞋和衣服必须是穿过的旧装备，不试新']))
    else:
        ss.append(s(d(n,6), 'all-day', 'rest', '😴 完全休息', 0, 0,
                    ['什么都不做，睡够',
                     '可以 10min 泡沫轴 + 拉伸，别跑']))
    weeks.append(dict(w=n, start=d(n,0), end=d(n,6), theme=theme,
                      volumeKm=vol, note=note, sessions=ss))

_SEQ, _ZONES = _prev()

plan = dict(
    version='v1.1.0',
    seq=_SEQ,
    calendarName='松江冬训·半马15周',
    raceDate=RACE_DATE,
    raceName=RACE_NAME,
    raceGoal=RACE_GOAL,
    startDate=START.isoformat(),
    weeks=weeks,
)
if _ZONES:
    plan['zones'] = _ZONES

out = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'plan.json')
with open(out, 'w', encoding='utf-8', newline='\n') as f:
    json.dump(plan, f, ensure_ascii=False, indent=1)

# 自检：周跑量 = 质量课 + 周四 + 周五 + 周六
print('%-4s %-24s %6s %6s %s' % ('周', '主题', '声明', '算出', '校验'))
ok = True
for w in weeks:
    calc = 0.0
    for x in w['sessions']:
        if x['kind'] in ('quality', 'easy', 'long', 'test'):
            calc += x['km']
    # 赛周：volumeKm 只计训练量，比赛距离单独列出
    flag = 'OK' if abs(calc - w['volumeKm']) < 0.6 else 'MISMATCH'
    if flag != 'OK':
        ok = False
    print('%-4d %-24s %6.1f %6.1f %s' % (w['w'], w['theme'], w['volumeKm'], calc, flag))
print('\n事件数:', sum(len(w['sessions']) for w in weeks))
print('总校验:', 'PASS' if ok else 'FAIL')
