# app01/views/stats.py
"""数据统计看板（需求 §8）。

- 指标卡：今日入场 / 出场 / 在场车辆 / 占用率 / 今日收入 / 待处理异常；
- 图表：近 7 日收入趋势（折线）、车型分布（饼图）、24 小时进场分布（柱状）；
- 全部数据来自数据库真实聚合（ORM annotate / aggregate），不写死、不造假；
- 图表联动：点击某日收入，前端调用 /stats/day/ 拉当日流水。
"""

import logging
from datetime import datetime, timedelta

from django.db.models import Count, Sum
from django.shortcuts import render
from django.utils import timezone

from app01 import models
from app01.utils.ajax import ajax_view, fail, ok

logger = logging.getLogger("spms")


def _today_range():
    today = timezone.localdate()
    start = timezone.make_aware(datetime.combine(today, datetime.min.time()))
    end = start + timedelta(days=1)
    return today, start, end


def stats_page(request):
    lot = models.ParkingLot.current()
    return render(
        request,
        "stats/index.html",
        {
            "lot": lot,
            "total_spaces": lot.total_spaces if lot else 100,
            "rule": models.BillingRule.current(),
        },
    )


@ajax_view
def stats_data(request):
    today, start, end = _today_range()
    total_spaces = (models.ParkingLot.current().total_spaces if models.ParkingLot.current() else 100)

    entries_today = models.ParkingRecord.objects.filter(entry_time__gte=start, entry_time__lt=end).count()
    exits_today = models.ParkingRecord.objects.filter(
        exit_time__gte=start, exit_time__lt=end
    ).exclude(status="void").count()
    in_field = models.ParkingRecord.objects.filter(status="in").count()
    occupancy = round(in_field / total_spaces * 100, 1) if total_spaces else 0

    income_today = (
        models.ParkingRecord.objects.filter(
            exit_time__gte=start, exit_time__lt=end, status="paid"
        ).aggregate(total=Sum("amount"))["total"]
        or 0
    )
    pending_anomalies = models.Anomaly.objects.filter(status="unhandled").count()

    # 近 7 日收入趋势
    trend = []
    for offset in range(6, -1, -1):
        day = today - timedelta(days=offset)
        day_start = timezone.make_aware(datetime.combine(day, datetime.min.time()))
        day_end = day_start + timedelta(days=1)
        total = (
            models.ParkingRecord.objects.filter(
                exit_time__gte=day_start, exit_time__lt=day_end, status="paid"
            ).aggregate(total=Sum("amount"))["total"]
            or 0
        )
        trend.append({"date": day.strftime("%m-%d"), "full_date": day.strftime("%Y-%m-%d"), "amount": float(total)})

    # 车型分布（按车辆档案统计，避免无档案记录丢失）
    type_labels = dict(models.Vehicle.CAR_TYPES)
    car_types = [
        {"name": type_labels.get(row["car_type"], row["car_type"]), "value": row["count"]}
        for row in models.Vehicle.objects.values("car_type").annotate(count=Count("id"))
    ]
    if not car_types:
        car_types = [{"name": "暂无车辆", "value": 0}]

    # 24 小时进场分布（今日）
    # 注意：MySQL 未加载时区表时 ExtractHour 会返回 NULL，这里按本地时区在 Python 侧归集，
    # 不依赖数据库的 CONVERT_TZ，跨库（MySQL/SQLite）结果一致。
    hour_map = {}
    for entry_time in models.ParkingRecord.objects.filter(
        entry_time__gte=start, entry_time__lt=end
    ).values_list("entry_time", flat=True):
        hour = timezone.localtime(entry_time).hour
        hour_map[hour] = hour_map.get(hour, 0) + 1
    hours = [{"hour": f"{h:02d}:00", "count": hour_map.get(h, 0)} for h in range(24)]

    return ok(
        {
            "cards": {
                "entries_today": entries_today,
                "exits_today": exits_today,
                "in_field": in_field,
                "total_spaces": total_spaces,
                "occupancy": occupancy,
                "income_today": float(income_today),
                "pending_anomalies": pending_anomalies,
            },
            "trend": trend,
            "car_types": car_types,
            "hours": hours,
            "updated_at": timezone.localtime().strftime("%H:%M:%S"),
        }
    )


@ajax_view
def stats_day(request):
    """图表联动：某一天的收费流水。"""
    day_str = request.GET.get("date", "")
    try:
        day = datetime.strptime(day_str.replace("/", "-"), "%Y-%m-%d").date()
    except ValueError:
        return fail("日期格式不正确")

    day_start = timezone.make_aware(datetime.combine(day, datetime.min.time()))
    day_end = day_start + timedelta(days=1)
    records = models.ParkingRecord.objects.filter(
        exit_time__gte=day_start, exit_time__lt=day_end
    ).exclude(status="void").select_related("vehicle").order_by("-exit_time")

    rows = [
        {
            "id": r.id,
            "plate_no": r.plate_no,
            "entry_time": timezone.localtime(r.entry_time).strftime("%H:%M"),
            "exit_time": timezone.localtime(r.exit_time).strftime("%H:%M") if r.exit_time else "",
            "duration_text": r.duration_text,
            "amount": float(r.amount or 0),
            "status_text": r.get_status_display(),
        }
        for r in records[:200]
    ]
    total = sum(row["amount"] for row in rows)
    return ok({"date": day.strftime("%Y-%m-%d"), "rows": rows, "total": round(total, 2), "count": len(rows)})
