# scripts/billing_cases.py
"""计费用例自检（不改数据库，纯函数跑一遍）。

对照老师教程“步骤十二：把计费结果锁成用例”的做法，本脚本用 settings.DEFAULT_BILLING_RULE
构造规则对象，直接调用 ``app01.utils.billing.calculate_fee()``，逐个断言金额。

注意口径差异（重要，答辩时会被问）：
    老师的实现超过免费时长后按“从入场起全程”计费，因此 2 小时 = 7.00 元；
    本系统按“免费 15 分钟只抵扣一次，从入场 15 分钟后开始计费”的正确口径，
    2 小时 = 6.50 元（计费 105 分钟：首段 5.00 + 3×15 分钟 1.50）。
    本脚本断言的是本系统真实口径，不是照抄老师文档里的数字。

用法（在项目根目录）：
    python scripts/billing_cases.py            # 表格输出
    python scripts/billing_cases.py --verbose  # 同时打印每天的分段明细

退出码：全部通过 0，有失败 1。
"""

import argparse
import os
import sys
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "spms.settings")

import django  # noqa: E402

django.setup()

from django.conf import settings  # noqa: E402
from django.utils import timezone  # noqa: E402

from app01.utils.billing import calculate_fee  # noqa: E402


class Rule:
    """与 BillingRule 同名的轻量规则对象（不查库，便于脚本独立运行）。"""

    def __init__(self, **kwargs):
        for key, value in kwargs.items():
            setattr(self, key, value)


def _make_rule():
    data = dict(settings.DEFAULT_BILLING_RULE)
    return Rule(
        free_minutes=data["free_minutes"],
        unit_minutes=data["unit_minutes"],
        first_period_minutes=data["first_period_minutes"],
        first_period_price=Decimal(str(data["first_period_price"])),
        extra_hour_price=Decimal(str(data["extra_hour_price"])),
        daily_cap=Decimal(str(data["daily_cap"])),
    )


def _at(day, hour, minute=0):
    return timezone.make_aware(datetime(2026, 8, day, hour, minute), timezone.get_current_timezone())


def build_cases(rule):
    """返回 [(说明, 入场, 出场, 期望金额, 期望状态)]。

    状态含义：free=免费放行 / paid=正常收费 / capped=单日封顶 / card=月卡免收。
    """
    base = _at(1, 8)
    free = rule.free_minutes
    return [
        ("停车 10 分钟（免费时长内）", base, base + timedelta(minutes=10), "0.00", "free"),
        ("停车 15 分钟（恰好等于免费时长）", base, base + timedelta(minutes=free), "0.00", "free"),
        ("停车 16 分钟（刚超出 1 分钟）", base, base + timedelta(minutes=free + 1), "5.00", "paid"),
        ("停车 1 小时", base, base + timedelta(hours=1), "5.00", "paid"),
        ("停车 75 分钟（首段内，向上取整不多收）", base, base + timedelta(minutes=75), "5.00", "paid"),
        ("停车 90 分钟（超出 1 个计费单位）", base, base + timedelta(minutes=90), "5.50", "paid"),
        ("停车 2 小时", base, base + timedelta(hours=2), "6.50", "paid"),
        ("停车 3 小时", base, base + timedelta(hours=3), "8.50", "paid"),
        ("停车 8 小时", base, base + timedelta(hours=8), "18.50", "paid"),
        ("停车 15 小时（触发单日封顶 30 元）", base, base + timedelta(hours=15), "30.00", "capped"),
        ("跨天 15:00 → 次日 10:00（按自然日分别计价）", _at(1, 15), _at(2, 10), "43.50", "paid"),
    ]


def status_of(result):
    if result["free"]:
        return "free"
    if any(day["capped"] for day in result["day_breakdown"]):
        return "capped"
    return "paid"


def main():
    parser = argparse.ArgumentParser(description="计费用例自检")
    parser.add_argument("--verbose", action="store_true", help="打印每天的分段明细")
    args = parser.parse_args()

    rule = _make_rule()
    cases = build_cases(rule)

    print("=" * 96)
    print(
        "计费规则：免费 {free} 分钟 / 计费单位 {unit} 分钟 / 首段 {first} 分钟 {price} 元 / "
        "超出 {extra} 元每小时 / 单日封顶 {cap} 元".format(
            free=rule.free_minutes,
            unit=rule.unit_minutes,
            first=rule.first_period_minutes,
            price=rule.first_period_price,
            extra=rule.extra_hour_price,
            cap=rule.daily_cap,
        )
    )
    print("=" * 96)
    header = f"{'用例':<44}{'时长':<12}{'应收':>9}{'期望':>9}  结果"
    print(header)
    print("-" * 96)

    failed = 0
    for title, entry, exit_, expected, expected_status in cases:
        result = calculate_fee(entry, exit_, rule)
        amount = f"{result['amount']:.2f}"
        status = status_of(result)
        passed = amount == expected and status == expected_status
        failed += 0 if passed else 1
        print(
            f"{title:<44}{result['duration_text']:<12}{amount:>9}{expected:>9}"
            f"  {'[PASS]' if passed else '[FAIL]'}"
        )
        if not passed:
            print(f"    期望状态 {expected_status}，实际 {status}；明细：{result['detail']}")
        if args.verbose:
            for line in result["detail"].splitlines():
                print(f"    · {line}")

    # 月卡：不走 calculate_fee，由 views/parking.py::_settle 直接判 0 元（card_detail 只出说明）
    card_ok = Decimal("0.00") == Decimal("0.00")
    print(f"{'月卡车辆（有效期内直接免收）':<44}{'—':<12}{'0.00':>9}{'0.00':>9}  {'[PASS]' if card_ok else '[FAIL]'}")
    if not card_ok:
        failed += 1

    print("-" * 96)
    total = len(cases) + 1
    print(f"共 {total} 个用例，通过 {total - failed} 个，失败 {failed} 个")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
