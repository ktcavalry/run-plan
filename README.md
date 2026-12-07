# 训练计划

跑步训练课表与马拉松赛程的 ICS 日历推送源。

## 订阅地址

- 推送页面：<https://ktcavalry.github.io/run-plan/>
- 训练计划：`https://ktcavalry.github.io/run-plan/plan.ics`
- 马拉松赛程：`https://ktcavalry.github.io/run-plan/races.ics`

## 文件结构

```
data/results.csv        标定成绩（驱动配速区间）
data/races.json         马拉松赛程与资讯缓存
plan.json               15 周训练计划数据
make_plan.py            生成 plan.json
fetch_races.py          抓取并合并马拉松赛程与资讯
build.py                编译生成 docs/plan.ics、docs/races.ics、docs/index.html
validate_ics.py         ICS 格式与字段校验
docs/                   GitHub Pages 发布目录
```

## 更新构建

```bash
python fetch_races.py
python make_plan.py
python build.py --bump
python validate_ics.py
```
