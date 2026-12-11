# app01/tests.py
"""单元测试：计费规则纯函数 + 车牌格式校验。

运行：python manage.py test app01
"""

from datetime import datetime, timedelta
from decimal import Decimal

from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from app01 import models
from app01.utils.billing import calculate_fee
from app01.utils.plate import is_valid_plate, normalize_plate


class BillingRuleStub:
    free_minutes = 15
    unit_minutes = 15
    first_period_minutes = 60
    first_period_price = Decimal("5")
    extra_hour_price = Decimal("2")
    daily_cap = Decimal("30")


class BillingTests(SimpleTestCase):
    def _dt(self, year, month, day, hour, minute=0):
        return timezone.make_aware(datetime(year, month, day, hour, minute))

    def test_free_within_15_minutes(self):
        fee = calculate_fee(self._dt(2026, 12, 8, 9, 0), self._dt(2026, 12, 8, 9, 12), BillingRuleStub)
        self.assertEqual(fee["amount"], Decimal("0.00"))
        self.assertTrue(fee["free"])

    def test_first_hour_five_yuan(self):
        fee = calculate_fee(self._dt(2026, 12, 8, 9, 0), self._dt(2026, 12, 8, 10, 0), BillingRuleStub)
        self.assertEqual(fee["amount"], Decimal("5.00"))

    def test_round_up_15_minutes(self):
        # 75 分钟：免费 15 分钟后计费 60 分钟 → 首段 5 元
        fee = calculate_fee(self._dt(2026, 12, 8, 9, 0), self._dt(2026, 12, 8, 10, 15), BillingRuleStub)
        self.assertEqual(fee["amount"], Decimal("5.00"))

    def test_extra_hours(self):
        # 3 小时：免费 15 分钟后计费 2 小时 45 分 → 165 分钟按 15 分取整 = 165，首段 60 + 105 分钟
        fee = calculate_fee(self._dt(2026, 12, 8, 9, 0), self._dt(2026, 12, 8, 12, 0), BillingRuleStub)
        # 首小时 5 + 后续 105 分钟（7 个单位 × 0.5 = 3.5）→ 8.5
        self.assertEqual(fee["amount"], Decimal("8.50"))

    def test_daily_cap(self):
        # 15 小时：免费 15 分钟后 14h45m，按规则超过 30 元后被单日封顶
        fee = calculate_fee(self._dt(2026, 12, 8, 8, 0), self._dt(2026, 12, 8, 23, 0), BillingRuleStub)
        self.assertEqual(fee["amount"], Decimal("30.00"))
        self.assertTrue(fee["day_breakdown"][0]["capped"])

    def test_cross_day_separately(self):
        # 跨一天：第一天 15:00-次日 10:00，两个自然日分别计算并各自封顶
        fee = calculate_fee(self._dt(2026, 12, 7, 15, 0), self._dt(2026, 12, 8, 10, 0), BillingRuleStub)
        self.assertGreaterEqual(len(fee["day_breakdown"]), 2)
        self.assertLessEqual(fee["amount"], Decimal("60.00"))
        self.assertGreater(fee["amount"], Decimal("30.00"))


class PlateValidationTests(SimpleTestCase):
    def test_normal_plate(self):
        self.assertTrue(is_valid_plate("川A12345"))

    def test_new_energy_plate(self):
        self.assertTrue(is_valid_plate("川AD12345"))

    def test_invalid_plate(self):
        self.assertFalse(is_valid_plate("A12345"))
        self.assertFalse(is_valid_plate("川123456"))

    def test_normalize(self):
        self.assertEqual(normalize_plate(" 川a·12345 "), "川A12345")


class ModelSmokeTests(TestCase):
    def test_rule_current_defaults(self):
        rule = models.BillingRule.current()
        self.assertEqual(rule.free_minutes, 15)
        self.assertEqual(rule.daily_cap, Decimal("30"))

    def test_card_validity(self):
        vehicle = models.Vehicle.objects.create(plate_no="川A12345", owner="测试", phone="13800001234")
        today = timezone.localdate()
        card = models.MonthlyCard.objects.create(
            vehicle=vehicle,
            plate_no=vehicle.plate_no,
            start_date=today,
            end_date=today + timedelta(days=30),
            amount=Decimal("300"),
        )
        self.assertTrue(card.is_valid)
        self.assertIsNotNone(vehicle.valid_card())


class OwnerFillTests(TestCase):
    """补填车主：识别入场只有车牌时，能把姓名补进档案并回填历史记录。"""

    def setUp(self):
        self.user = models.User.objects.create_user(username="cashier1", password="cashier123", role="cashier")
        self.client.force_login(self.user)

    def test_fill_owner_creates_vehicle_and_links_records(self):
        record = models.ParkingRecord.objects.create(
            plate_no="川A66666", entry_time=timezone.now(), status="in"
        )
        self.assertIsNone(record.vehicle)

        resp = self.client.post("/record/owner/", {"plate_no": "川A66666", "owner": "王强"})
        data = resp.json()
        self.assertTrue(data["status"])
        self.assertEqual(data["data"]["owner"], "王强")

        record.refresh_from_db()
        self.assertIsNotNone(record.vehicle)
        self.assertEqual(record.vehicle.owner, "王强")
        self.assertTrue(models.Vehicle.objects.filter(plate_no="川A66666", owner="王强").exists())

    def test_fill_owner_updates_existing_vehicle(self):
        vehicle = models.Vehicle.objects.create(plate_no="川A77777", owner="", phone="")
        models.ParkingRecord.objects.create(plate_no="川A77777", vehicle=vehicle,
                                            entry_time=timezone.now(), status="in")
        resp = self.client.post("/record/owner/", {"plate_no": "川A77777", "owner": "李娜"})
        self.assertTrue(resp.json()["status"])
        vehicle.refresh_from_db()
        self.assertEqual(vehicle.owner, "李娜")

    def test_fill_owner_rejects_bad_input(self):
        bad_plate = self.client.post("/record/owner/", {"plate_no": "川A123", "owner": "张三"}).json()
        self.assertFalse(bad_plate["status"])
        self.assertIn("车牌", bad_plate["error"])

        empty_owner = self.client.post("/record/owner/", {"plate_no": "川A12345", "owner": "  "}).json()
        self.assertFalse(empty_owner["status"])
        self.assertIn("owner", empty_owner["errors"])

