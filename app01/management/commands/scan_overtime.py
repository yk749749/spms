# app01/management/commands/scan_overtime.py
"""超时未出场巡检。

需求 §9 的五类异常里，「超时未出场」不是业务操作触发的，需要按时间阈值扫描：
在场时间超过 settings.OVERTIME_HOURS（默认 24 小时）仍未出场的记录，
生成一条 overtime 异常；同一记录已有未处理异常时不重复生成（幂等）。

用法：
    python manage.py scan_overtime              # 用配置里的阈值
    python manage.py scan_overtime --hours 12   # 临时指定阈值
建议用 Windows 任务计划 / cron 每小时跑一次。
"""

from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone

from app01 import models


class Command(BaseCommand):
    help = "巡检超时未出场的在场车辆并生成异常记录"

    def add_arguments(self, parser):
        parser.add_argument("--hours", type=int, default=None, help="超时阈值（小时），默认取 settings.OVERTIME_HOURS")

    def handle(self, *args, **options):
        hours = options.get("hours") or int(settings.OVERTIME_HOURS)
        now = timezone.now()
        deadline = now - timedelta(hours=hours)

        records = (
            models.ParkingRecord.objects.filter(status="in", entry_time__lt=deadline)
            .select_related("vehicle")
            .order_by("entry_time")
        )

        created = 0
        for record in records:
            already = models.Anomaly.objects.filter(
                record=record, anomaly_type="overtime", status="unhandled"
            ).exists()
            if already:
                continue

            stayed = int((now - record.entry_time).total_seconds() // 3600)
            models.Anomaly.objects.create(
                record=record,
                plate_no=record.plate_no,
                anomaly_type="overtime",
                description=f"入场 {timezone.localtime(record.entry_time):%Y-%m-%d %H:%M}，已停留 {stayed} 小时未出场",
            )
            created += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"巡检完成：超时阈值 {hours} 小时，命中 {records.count()} 辆，新增异常 {created} 条"
            )
        )
