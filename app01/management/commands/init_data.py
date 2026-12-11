# app01/management/commands/init_data.py
"""初始化演示数据：账号、车场、计费规则、车位、车辆、月卡、停车记录。

用法：
    python manage.py init_data            # 已有数据时跳过账号重复创建
    python manage.py init_data --reset    # 清空业务数据后重建（谨慎）

口令可以通过参数或环境变量覆盖（参考老师教程“口令不硬编码”的建议）：
    python manage.py init_data --admin-password 你的口令 --cashier-password 你的口令
    SPMS_ADMIN_PASSWORD / SPMS_CASHIER_PASSWORD 环境变量同样生效。
"""

import os
import random
from datetime import timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.utils import timezone

from app01 import models
from app01.utils.billing import calculate_fee


PLATES = [
    ("川A12345", "张伟", "13800001234", "small"),
    ("川A88888", "李娜", "13900002345", "small"),
    ("川AD12345", "王强", "13700003456", "new_energy"),
    ("川G56789", "刘洋", "13600004567", "small"),
    ("川A66666", "陈静", "13500005678", "large"),
    ("川B23456", "杨帆", "13400006789", "small"),
    ("川A1F234", "赵敏", "13300007890", "small"),
    ("川AD67890", "周杰", "13200008901", "new_energy"),
    ("川A34567", "吴磊", "13100009012", "small"),
    ("川A9K876", "徐婷", "13000000123", "small"),
    ("川C12345", "孙浩", "18800001111", "small"),
    ("川A55555", "马丽", "18900002222", "large"),
    ("川AD33333", "胡军", "18600003333", "new_energy"),
    ("川A77777", "郭静", "18700004444", "small"),
    ("川B98765", "何伟", "18500005555", "small"),
]


class Command(BaseCommand):
    help = "初始化智慧停车管理系统演示数据"

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="清空业务数据后重建")
        parser.add_argument(
            "--admin-password",
            default=os.environ.get("SPMS_ADMIN_PASSWORD", "admin123456"),
            help="管理员口令（默认 admin123456，可用 SPMS_ADMIN_PASSWORD 覆盖）",
        )
        parser.add_argument(
            "--cashier-password",
            default=os.environ.get("SPMS_CASHIER_PASSWORD", "cashier123"),
            help="收费员口令（默认 cashier123，可用 SPMS_CASHIER_PASSWORD 覆盖）",
        )

    def handle(self, *args, **options):
        admin_password = options["admin_password"]
        cashier_password = options["cashier_password"]
        if options["reset"]:
            self.stdout.write("清空业务数据…")
            models.ParkingRecord.objects.all().delete()
            models.Anomaly.objects.all().delete()
            models.ParkingSpace.objects.all().delete()
            models.MonthlyCard.objects.all().delete()
            models.Vehicle.objects.all().delete()
            models.OperationLog.objects.all().delete()
            models.Shift.objects.all().delete()

        # 账号
        admin, created = models.User.objects.get_or_create(
            username="admin",
            defaults={"role": "admin", "real_name": "系统管理员", "phone": "13800000000", "is_staff": True, "is_superuser": True},
        )
        if created:
            admin.set_password(admin_password)
            admin.save()

        cashier, created = models.User.objects.get_or_create(
            username="cashier",
            defaults={"role": "cashier", "real_name": "前台收费员", "phone": "13900000000"},
        )
        if created:
            cashier.set_password(cashier_password)
            cashier.save()

        # 车场
        lot, _ = models.ParkingLot.objects.get_or_create(
            name="校园中心停车场",
            defaults={"total_spaces": 60, "address": "成都高新区校园路 1 号", "is_active": True},
        )

        # 计费规则
        rule, _ = models.BillingRule.objects.get_or_create(
            name="默认计费规则",
            defaults={
                "free_minutes": 15,
                "unit_minutes": 15,
                "first_period_minutes": 60,
                "first_period_price": Decimal("5.00"),
                "extra_hour_price": Decimal("2.00"),
                "daily_cap": Decimal("30.00"),
                "is_active": True,
            },
        )

        # 车位：A/B 两区各 30 个，编号形如 A01、B12
        if not models.ParkingSpace.objects.exists():
            for zone in ("A", "B"):
                for i in range(1, 31):
                    models.ParkingSpace.objects.create(lot=lot, zone=zone, code=f"{zone}{i:02d}")

        # 车辆 + 月卡
        vehicles = []
        for plate, owner, phone, car_type in PLATES:
            vehicle, _ = models.Vehicle.objects.get_or_create(
                plate_no=plate,
                defaults={"owner": owner, "phone": phone, "car_type": car_type, "status": "active"},
            )
            vehicles.append(vehicle)

        today = timezone.localdate()
        card_targets = [vehicles[1], vehicles[3], vehicles[5]]
        for idx, vehicle in enumerate(card_targets):
            if models.MonthlyCard.objects.filter(vehicle=vehicle, status="active").exists():
                continue
            start = today - timedelta(days=20 + idx * 10)
            end = today + timedelta(days=[3, 12, 26][idx])
            models.MonthlyCard.objects.create(
                vehicle=vehicle,
                plate_no=vehicle.plate_no,
                start_date=start,
                end_date=end,
                amount=Decimal("300.00"),
                status="active",
                remark="初始化演示月卡",
                created_by=admin,
            )

        # 停车记录：过去 7 天随机生成，金额都由计费规则算出来
        if not models.ParkingRecord.objects.exists():
            random.seed(20261208)
            now = timezone.now()
            status_choices = ["paid", "paid", "paid", "free", "card"]
            for day_offset in range(7, 0, -1):
                count = random.randint(4, 8)
                for _ in range(count):
                    vehicle = random.choice(vehicles)
                    entry = now - timedelta(days=day_offset, hours=random.randint(1, 9), minutes=random.randint(0, 59))
                    duration_minutes = random.choice([8, 20, 45, 90, 150, 320, 600])
                    exit_time = entry + timedelta(minutes=duration_minutes)
                    if exit_time > now:
                        exit_time = now - timedelta(minutes=5)

                    card = vehicle.valid_card(exit_time.date())
                    if card and random.random() < 0.5:
                        amount = Decimal("0.00")
                        status = "card"
                        detail = f"月卡有效（{card.start_date} 至 {card.end_date}），免收停车费。"
                    else:
                        fee = calculate_fee(entry, exit_time, rule)
                        amount = fee["amount"]
                        detail = fee["detail"]
                        status = "free" if fee["free"] else "paid"

                    record = models.ParkingRecord.objects.create(
                        plate_no=vehicle.plate_no,
                        vehicle=vehicle,
                        monthly_card=card if status == "card" else None,
                        entry_time=entry,
                        exit_time=exit_time,
                        duration_minutes=int((exit_time - entry).total_seconds() // 60),
                        amount=amount,
                        billing_detail=detail,
                        status=status,
                        source="auto",
                        entry_confidence=round(random.uniform(0.82, 0.99), 3),
                        exit_confidence=round(random.uniform(0.80, 0.99), 3),
                        entry_operator=cashier if random.random() < 0.7 else admin,
                        operator=admin if random.random() < 0.4 else cashier,
                    )
                    record.save()

            # 3 辆仍在场的车（占车位，让看板/车位图有数据）
            for index, vehicle in enumerate(vehicles[:3]):
                entry = now - timedelta(minutes=[35, 140, 420][index])
                record = models.ParkingRecord.objects.create(
                    plate_no=vehicle.plate_no,
                    vehicle=vehicle,
                    entry_time=entry,
                    status="in",
                    source="auto",
                    entry_confidence=round(random.uniform(0.85, 0.98), 3),
                    entry_operator=cashier,
                )
                space = models.ParkingSpace.objects.filter(lot=lot, status="free").order_by("zone", "code").first()
                if space:
                    space.status = "occupied"
                    space.current_record = record
                    space.save(update_fields=["status", "current_record"])
                    record.space = space
                    record.save(update_fields=["space"])

        # 异常样本
        if not models.Anomaly.objects.exists():
            models.Anomaly.objects.create(
                plate_no="川A00001",
                anomaly_type="no_entry",
                description="出场识别到车牌，但系统没有对应的入场记录",
            )
            models.Anomaly.objects.create(
                plate_no="川A88888",
                anomaly_type="low_confidence",
                description="夜间逆光，识别置信度 0.61，已人工确认",
            )

        self.stdout.write(self.style.SUCCESS("演示数据初始化完成"))
        self.stdout.write(f"管理员 admin / {admin_password}")
        self.stdout.write(f"收费员 cashier / {cashier_password}")
