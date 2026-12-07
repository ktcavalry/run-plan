# -*- coding: utf-8 -*-
"""
fetch_races.py —— 抓取马拉松赛程与资讯，并与重点赛事合并写入 data/races.json
数据源：最酷 (zuicool.com) 路跑报名 + 赛事资讯；失败时回退保留现有 data/races.json。
"""
import datetime
import html as htmllib
import json
import os
import re
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_PATH = os.path.join(HERE, 'data', 'races.json')
TZ_CN = datetime.timezone(datetime.timedelta(hours=8))

UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'

# 重点关注的基准赛事（未在开放报名页出现时兜底保留）
PINNED_RACES = [
    {
        'id': 'pinned-sh-half-2027',
        'name': '2027 上海半程马拉松（目标主赛）',
        'date': '2027-03-21',
        'city': '上海 浦东新区',
        'region': '江浙沪',
        'tags': ['世界田联金标', '目标赛事'],
        'regStatus': '待官宣（预计1月报名）',
        'regOpen': None,
        'regEnd': None,
        'url': 'https://www.shang-ma.com/',
        'pinned': True,
    },
    {
        'id': 'pinned-jiading-half-2027',
        'name': '2027 上海嘉定半程马拉松暨蒸蒸日上迎新跑',
        'date': '2027-01-01',
        'city': '上海 嘉定区（上赛场）',
        'region': '江浙沪',
        'tags': ['半马', '迎新跑'],
        'regStatus': '报名已截止',
        'regOpen': None,
        'regEnd': '2026-12-06 23:59',
        'url': 'https://www.zuicool.com/events',
        'pinned': True,
    },
    {
        'id': 'pinned-chongqing-2027',
        'name': '2027 重庆马拉松',
        'date': '2027-01-10',
        'city': '重庆 南岸区',
        'region': '国内',
        'tags': ['金标', '全马'],
        'regStatus': '报名已截止',
        'regOpen': None,
        'regEnd': None,
        'url': 'https://www.cqmarathon.com/',
        'pinned': True,
    },
    {
        'id': 'pinned-wuhan-2027',
        'name': '2027 武汉马拉松',
        'date': '2027-03-21',
        'city': '湖北 武汉市',
        'region': '国内',
        'tags': ['世界田联金标', '预计档期'],
        'regStatus': '预热直通中 / 待正式报名',
        'regOpen': None,
        'regEnd': None,
        'url': 'https://www.wuhanmarathon.org/',
        'pinned': True,
    },
    {
        'id': 'pinned-yangzhou-half-2027',
        'name': '2027 扬州鉴真半程马拉松',
        'date': '2027-03-28',
        'city': '江苏 扬州市',
        'region': '江浙沪',
        'tags': ['世界田联路跑锦标赛', '金标半马'],
        'regStatus': '关注官方放号',
        'regOpen': None,
        'regEnd': None,
        'url': 'https://www.yzmls.com/',
        'pinned': True,
    },
    {
        'id': 'pinned-sh-full-2027',
        'name': '2027 上海马拉松',
        'date': '2027-12-05',
        'city': '上海 外滩',
        'region': '江浙沪',
        'tags': ['大满贯候选', '白金标'],
        'regStatus': '已官宣定档（预计4月底报名）',
        'regOpen': None,
        'regEnd': None,
        'url': 'https://www.shang-ma.com/',
        'pinned': True,
    },
]

EXCLUDE_KW = (
    '线上', '垂直', '登高', '亲子', '青少年', '儿童', '小勇士',
    '徒步', '轮滑', '骑跑', '爬坡', '越野', '跑山', '山径', '百公里',
    'WSE', '轨迹联赛', '六小时', '环湖',
)
JZH_KW = ('上海', '江苏', '浙江', '安徽', '南京', '无锡', '苏州', '杭州', '宁波', '嘉兴', '桐乡', '扬州', '湖州', '常州', '南通', '绍兴', '合肥')
MAJOR_TAGS = ('iaaf白金标赛事', 'iaaf金标赛事', 'iaaf精英标赛事', '中国田径协会', 'a类', '世界马拉松大满贯')
TAG_MAP = {
    'iaaf白金标赛事': '白金标',
    'iaaf金标赛事': '金标',
    'iaaf精英标赛事': '精英标',
    '世界马拉松大满贯': '大满贯',
    '中国田径协会': '田协认证',
    'a类': 'A类',
    'c类': 'C类',
}


def fetch_html(url):
    req = urllib.request.Request(url, headers={'User-Agent': UA})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return resp.read().decode('utf-8', 'ignore')


def clean_text(s):
    return re.sub(r'\s+', ' ', htmllib.unescape(re.sub(r'<[^>]+>', ' ', s))).strip()


def infer_year_dt(mmdd_hhmm, race_date_str, now):
    """把 '12-08 10:00' 补全为 'YYYY-MM-DD HH:MM'，结合比赛日期和当前时间推断年份。"""
    m = re.match(r'(\d{2})-(\d{2})\s+(\d{2}:\d{2})', mmdd_hhmm.strip())
    if not m:
        return None
    mm, dd, hhmm = int(m.group(1)), int(m.group(2)), m.group(3)
    race_y = int(race_date_str[:4])
    # 报名月份通常在赛前或当年；若报名月大于比赛月（如12月报3月赛），年份为 race_y - 1
    race_m = int(race_date_str[5:7])
    y = race_y - 1 if mm > race_m + 1 else race_y
    if abs(y - now.year) > 1:
        y = now.year
    return '%04d-%02d-%02d %s' % (y, mm, dd, hhmm)


def parse_zuicool_events(html, now):
    s = re.sub(r'<!--.*?-->', '', html, flags=re.S)
    blocks = s.split('<div class="event-body">')[1:]
    races = []
    today_str = now.date().isoformat()
    for b in blocks:
        name_m = re.search(r'class="event-a"[^>]*>(.*?)</a>', b, re.S)
        href_m = re.search(r'href="(https://zuicool\.com/event/(\d+))"', b)
        info_m = re.search(r'<div class="info">\s*<p>(.*?)</p>', b, re.S)
        if not (name_m and href_m and info_m):
            continue
        name = clean_text(name_m.group(1))
        url, eid = href_m.group(1), href_m.group(2)
        info = clean_text(info_m.group(1))
        raw_tags = re.findall(r'title="([^"]+)"', b)

        if any(k in name for k in EXCLUDE_KW):
            continue
        if not any(k in name for k in ('马拉松', '半程', '半马')):
            continue

        dm = re.search(r'(\d{4})\.(\d{2})\.(\d{2})', info)
        if not dm:
            continue
        date_str = '%s-%s-%s' % (dm.group(1), dm.group(2), dm.group(3))
        if date_str < today_str:
            continue

        city = info.split('·', 1)[1].strip() if '·' in info else ''
        # 只保留国内（省市开头）或国际大满贯白金标
        is_jzh = any(k in city or k in name for k in JZH_KW)
        is_major = any(t in raw_tags for t in MAJOR_TAGS)
        is_china = bool(re.match(r'^(北京|天津|上海|重庆|河北|山西|辽宁|吉林|黑龙江|江苏|浙江|安徽|福建|江西|山东|河南|湖北|湖南|广东|海南|四川|贵州|云南|陕西|甘肃|青海|内蒙古|广西|西藏|宁夏|新疆|中国香港|中国澳门|中国台北)', city))
        if not (is_jzh or (is_china and ('马拉松' in name or is_major)) or '世界马拉松大满贯' in raw_tags):
            continue

        meta_m = re.search(r'<div class="meta">(.*?)</div>\s*</div>', b, re.S)
        meta_txt = clean_text(meta_m.group(1)) if meta_m else ''

        reg_open = None
        reg_end = None
        reg_status = '报名中'
        m_open = re.search(r'报名开始：(\d{2}-\d{2}\s+\d{2}:\d{2})', meta_txt)
        m_end = re.search(r'报名截止：(\d{2}-\d{2}\s+\d{2}:\d{2})', meta_txt)
        if m_open:
            reg_open = infer_year_dt(m_open.group(1), date_str, now)
            reg_status = '即将报名（%s）' % m_open.group(1)
        elif m_end:
            reg_end = infer_year_dt(m_end.group(1), date_str, now)
            if reg_end and reg_end[:10] < today_str:
                reg_status = '报名已截止'
            else:
                reg_status = '报名中（截止 %s）' % m_end.group(1)
        elif '即将报名' in meta_txt:
            reg_status = '即将报名'

        tags = []
        for t in raw_tags:
            if t in TAG_MAP and TAG_MAP[t] not in tags:
                tags.append(TAG_MAP[t])
        region = '江浙沪' if is_jzh else ('国内' if is_china else '海外大满贯')

        races.append({
            'id': 'zc-' + eid,
            'name': name,
            'date': date_str,
            'city': city,
            'region': region,
            'tags': tags,
            'regStatus': reg_status,
            'regOpen': reg_open,
            'regEnd': reg_end,
            'url': url,
            'pinned': False,
        })
    return races


def parse_zuicool_news(html):
    items = []
    seen = set()
    for href, raw_txt in re.findall(r'<a[^>]+href="(/news/archives/\d+)"[^>]*>(.*?)</a>', html, re.S):
        txt = clean_text(raw_txt)
        if not txt or href in seen:
            continue
        dm = re.search(r'(202\d-\d{2}-\d{2})$', txt)
        pub_date = dm.group(1) if dm else ''
        title = txt[:-len(pub_date)].strip() if pub_date else txt
        if any(k in title for k in ('线上', '徒步', '青少年', '越野', '跑山', '山径', '三项', '骑跑')):
            continue
        if not any(k in title for k in ('马拉松', '半马', '上马', '锡马', '厦马', '汉马', '长跑', '路跑', '定档')):
            continue
        seen.add(href)
        items.append({
            'date': pub_date,
            'title': title,
            'url': 'https://www.zuicool.com' + href,
        })
        if len(items) >= 8:
            break
    return items


def merge_races(live_races, pinned_races, today_str):
    by_key = {}
    for r in pinned_races:
        if r['date'] >= today_str:
            key = (r['date'], re.sub(r'（.*?）', '', r['name'])[:6])
            by_key[key] = dict(r)
    for r in live_races:
        key = (r['date'], re.sub(r'（.*?）', '', r['name'])[:6])
        if key in by_key and by_key[key].get('pinned'):
            # 用实时抓取状态补充 pinned 项，但保留目标赛事标记
            old = by_key[key]
            if r.get('regOpen'):
                old['regOpen'] = r['regOpen']
            if r.get('regEnd'):
                old['regEnd'] = r['regEnd']
            if r.get('regStatus') and '即将' in r['regStatus']:
                old['regStatus'] = r['regStatus']
        else:
            by_key[key] = r
    out = list(by_key.values())
    out.sort(key=lambda x: (x['date'], 0 if x['region'] == '江浙沪' else 1, x['name']))
    return out


def main():
    now = datetime.datetime.now(TZ_CN)
    today_str = now.date().isoformat()

    old_data = {}
    if os.path.exists(OUT_PATH):
        try:
            with open(OUT_PATH, encoding='utf-8') as f:
                old_data = json.load(f)
        except Exception:
            old_data = {}

    live_races = []
    news = []
    fetch_ok = False
    try:
        events_html = fetch_html('https://www.zuicool.com/events/newreg?type=run')
        live_races = parse_zuicool_events(events_html, now)
        news_html = fetch_html('https://www.zuicool.com/news')
        news = parse_zuicool_news(news_html)
        fetch_ok = True
    except Exception as e:
        print('WARN fetch failed, keeping fallback:', e)

    if not fetch_ok and old_data:
        races = [r for r in old_data.get('races', []) if r.get('date', '') >= today_str]
        news = old_data.get('news', [])
    else:
        races = merge_races(live_races, PINNED_RACES, today_str)
        if not news:
            news = old_data.get('news', [])

    # 幂等：只有 races 或 news 内容真的变了才更新 fetchedAt
    old_core = json.dumps({'races': old_data.get('races', []), 'news': old_data.get('news', [])},
                          ensure_ascii=False, sort_keys=True)
    new_core = json.dumps({'races': races, 'news': news}, ensure_ascii=False, sort_keys=True)

    fetched_at = old_data.get('fetchedAt') or now.strftime('%Y-%m-%d %H:%M')
    if old_core != new_core:
        fetched_at = now.strftime('%Y-%m-%d %H:%M')

    payload = {
        'fetchedAt': fetched_at,
        'races': races,
        'news': news,
    }
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with open(OUT_PATH, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)

    print('RACES :', len(races), '| NEWS:', len(news), '| updated:', fetched_at)


if __name__ == '__main__':
    main()
