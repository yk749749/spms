# app01/views/home.py
"""首页工作台：今日概览 + 快捷入口 + 最近在场车辆。"""

from datetime import datetime, timedelta

from django.db.models import Sum
from django.shortcuts import render
from django.utils import timezone

from app01 import models


def index(request):
    today = timezone.localdate()
    day_start = timezone.make_aware(datetime.combine(today, datetime.min.time()))
    day_end = day_start + timedelta(days=1)

    lot = models.ParkingLot.current()
    total_spaces = lot.total_spaces if lot else 100
    in_field = models.ParkingRecord.objects.filter(status="in").count()
    income_today = models.ParkingRecord.objects.filter(
        exit_time__gte=day_start, exit_time__lt=day_end, status="paid"
    ).aggregate(total=Sum("amount"))["total"] or 0

    metrics = {
        "entries_today": models.ParkingRecord.objects.filter(entry_time__gte=day_start, entry_time__lt=day_end).count(),
        "exits_today": models.ParkingRecord.objects.filter(exit_time__gte=day_start, exit_time__lt=day_end)
        .exclude(status="void").count(),
        "in_field": in_field,
        "total_spaces": total_spaces,
        "occupancy": round(in_field / total_spaces * 100, 1) if total_spaces else 0,
        "income_today": float(income_today),
        "pending_anomalies": models.Anomaly.objects.filter(status="unhandled").count(),
    }

    expiring = models.MonthlyCard.objects.select_related("vehicle").filter(
        status="active",
        end_date__gte=today,
        end_date__lte=today + timedelta(days=7),
    ).order_by("end_date")[:5]

    return render(
        request,
        "index.html",
        {
            "metrics": metrics,
            "rule": models.BillingRule.current(),
            "recent": models.ParkingRecord.objects.filter(status="in").select_related("vehicle").order_by("-entry_time")[:6],
            "expiring": expiring,
            "recent_records": models.ParkingRecord.objects.select_related("vehicle").order_by("-create_time")[:8],
            "lot": lot,
        },
    )
