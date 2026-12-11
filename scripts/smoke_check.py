# scripts/smoke_check.py
"""端到端自检：页面可渲染 + 核心接口返回统一 JSON。

用法（在项目根目录）：
    python scripts/smoke_check.py

说明：
- 使用 Django 测试客户端，不依赖浏览器；
- 会写入少量演示数据（车牌 川A00009 的进出场记录），可随后在后台删除。
"""

import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "spms.settings")

import django  # noqa: E402

django.setup()

from django.conf import settings  # noqa: E402
from django.test import Client  # noqa: E402
from django.utils import timezone  # noqa: E402

settings.ALLOWED_HOSTS.append("testserver")  # Django 测试客户端默认 Host 头

from app01 import models  # noqa: E402

PASS, FAIL = "[PASS]", "[FAIL]"
results = []


def check(name, condition, detail=""):
    results.append((name, bool(condition), detail))
    print(f"{PASS if condition else FAIL} {name} {detail}")


def main():
    client = Client()
    admin = models.User.objects.filter(username="admin").first()
    if not admin:
        print("缺少 admin 账号，请先执行 python manage.py init_data")
        return 1
    client.force_login(admin)

    pages = [
        "/",
        "/vehicle/list/",
        "/card/list/",
        "/parking/entry/",
        "/parking/exit/",
        "/record/list/",
        "/anomaly/list/",
        "/stats/",
        "/lot/list/",
        "/lot/spaces/",
        "/system/rule/",
        "/system/user/list/",
        "/system/log/list/",
        "/system/shift/",
    ]
    for url in pages:
        response = client.get(url)
        check(f"GET {url}", response.status_code == 200, f"HTTP {response.status_code}")
        if response.status_code == 500:
            print(response.content[:800])

    # 列表片段
    for url in ["/vehicle/fragment/", "/card/fragment/", "/record/fragment/", "/anomaly/fragment/",
                "/system/user/fragment/", "/system/log/fragment/"]:
        response = client.get(url, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        payload = response.json()
        check(f"片段 {url}", payload.get("status") is True, payload.get("error") or "")

    # 看板数据
    payload = client.get("/stats/data/", HTTP_X_REQUESTED_WITH="XMLHttpRequest").json()
    check("看板聚合数据", payload.get("status") and "cards" in payload.get("data", {}), payload.get("error") or "")
    stats = payload.get("data", {})
    cards = stats.get("cards", {})
    check("看板 7 日趋势", len(stats.get("trend", [])) == 7)
    check("看板 24 小时分布", len(stats.get("hours", [])) == 24)
    check(
        "24 小时分布与今日入场一致",
        sum(h.get("count", 0) for h in stats.get("hours", [])) == cards.get("entries_today"),
        f"{sum(h.get('count', 0) for h in stats.get('hours', []))} vs {cards.get('entries_today')}",
    )
    check("看板车型分布非空", bool(stats.get("car_types")))
    day = client.get("/stats/day/?date=" + models.ParkingRecord.objects.first().entry_time.strftime("%Y-%m-%d")
                     if models.ParkingRecord.objects.exists() else "/stats/day/?date=2026-12-01",
                     HTTP_X_REQUESTED_WITH="XMLHttpRequest").json()
    check("图表联动接口", day.get("status") is True, day.get("error") or "")

    # 记录台账按日期筛选（MySQL 时区表缺失时曾经返回空）
    today_str = timezone.localdate().strftime("%Y-%m-%d")
    filtered = client.get(
        f"/record/fragment/?start={today_str}&end={today_str}",
        HTTP_X_REQUESTED_WITH="XMLHttpRequest",
    ).json()
    check("记录按日期筛选", filtered.get("status") is True and filtered["data"]["total"] == cards.get("entries_today"),
          f"筛选 {filtered.get('data', {}).get('total')} / 今日入场 {cards.get('entries_today')}")

    # 车辆新增（先清理同名测试车）
    models.MonthlyCard.objects.filter(vehicle__plate_no="川A00009").delete()
    models.Vehicle.objects.filter(plate_no="川A00009").delete()
    response = client.post(
        "/vehicle/save/",
        data={"plate_no": "川A00009", "owner": "自检用户", "phone": "13800009999",
              "car_type": "small", "status": "active"},
        HTTP_X_REQUESTED_WITH="XMLHttpRequest",
    ).json()
    check("车辆新增 Ajax", response.get("status") is True, response.get("error") or "")
    check("车辆写入数据库", models.Vehicle.objects.filter(plate_no="川A00009").exists())

    # 车牌校验失败应返回字段级错误
    bad = client.post(
        "/vehicle/save/",
        data={"plate_no": "A12345", "owner": "错误车牌", "phone": "13800009998",
              "car_type": "small", "status": "active"},
        HTTP_X_REQUESTED_WITH="XMLHttpRequest",
    ).json()
    check("字段级校验错误", bad.get("status") is False and "plate_no" in (bad.get("errors") or {}), str(bad.get("errors")))

    # 识别进出场（有样例图时）
    sample = BASE_DIR / "models" / "sample.jpg"

    # 人工确认入场：不跑模型，直接建单并标记 source=manual、记一条低置信异常
    models.ParkingRecord.objects.filter(plate_no="川A00010").delete()
    models.Anomaly.objects.filter(plate_no="川A00010").delete()
    manual_entry = client.post(
        "/parking/entry/recognize/",
        data={"plate": "川A00010", "confirmed": "1"},
        HTTP_X_REQUESTED_WITH="XMLHttpRequest",
    ).json()
    manual_data = manual_entry.get("data") or {}
    check("人工确认入场", manual_entry.get("status") is True and manual_data.get("source") == "manual",
          f"{manual_entry.get('error') or manual_data.get('message', '')}")
    check("人工入场记异常", models.Anomaly.objects.filter(plate_no="川A00010", anomaly_type="low_confidence").exists())
    manual_exit = client.post(
        "/parking/exit/recognize/",
        data={"plate": "川A00010", "confirmed": "1"},
        HTTP_X_REQUESTED_WITH="XMLHttpRequest",
    ).json()
    check("人工确认出场", manual_exit.get("status") is True
          and not models.ParkingRecord.objects.filter(plate_no="川A00010", status="in").exists())
    models.ParkingRecord.objects.filter(plate_no="川A00010").delete()
    models.Anomaly.objects.filter(plate_no="川A00010").delete()

    if sample.exists():
        # 清理上次自检可能残留的在场记录（样例图识别结果固定为 苏ED5172）
        models.ParkingRecord.objects.filter(plate_no="苏ED5172", status="in").update(
            status="void", exit_time=timezone.now()
        )
        models.ParkingRecord.objects.filter(plate_no="苏ED5172").delete()
        models.Anomaly.objects.filter(plate_no="苏ED5172").delete()
        with sample.open("rb") as fh:
            entry = client.post(
                "/parking/entry/recognize/",
                data={"image": fh},
                HTTP_X_REQUESTED_WITH="XMLHttpRequest",
            ).json()
        data = entry.get("data") or {}
        plate = data.get("plate") or "川A00009"
        check("入场识别接口", entry.get("status") is True, entry.get("error") or data.get("message", ""))
        if data.get("need_confirm"):
            confirm = client.post(
                "/parking/entry/recognize/",
                data={"plate": plate, "confirmed": "1", "image_path": data.get("image_path", "")},
                HTTP_X_REQUESTED_WITH="XMLHttpRequest",
            ).json()
            confirm_data = confirm.get("data") or {}
            check("低置信转人工入场", confirm.get("status") is True
                  and not confirm_data.get("need_confirm") and confirm_data.get("source") == "manual",
                  confirm.get("error") or str(confirm_data)[:60])

        exit_resp = client.post(
            "/parking/exit/recognize/",
            data={"plate": plate, "confirmed": "1", "image_path": data.get("image_path", "")},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        ).json()
        check("出场结算接口", exit_resp.get("status") is True,
              (exit_resp.get("data") or {}).get("billing_detail", exit_resp.get("error") or "")[:60])

        manual = client.post(
            "/parking/exit/manual/",
            data={"plate_no": "川A00009", "entry_time": "2026-12-08T06:00", "remark": "自检补录"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        ).json()
        check("无入场记录补录结算", manual.get("status") is True, manual.get("error") or "")
    else:
        print("跳过识别测试：缺少 models/sample.jpg")

    # 补填车主：识别入场只有车牌时，能把姓名补进档案并回填历史记录
    test_plate = "川A00011"
    models.ParkingRecord.objects.filter(plate_no=test_plate).delete()
    models.Vehicle.objects.filter(plate_no=test_plate).delete()
    models.ParkingRecord.objects.create(plate_no=test_plate, entry_time=timezone.now(), status="in")
    owner_resp = client.post(
        "/record/owner/",
        data={"plate_no": test_plate, "owner": "赵敏"},
        HTTP_X_REQUESTED_WITH="XMLHttpRequest",
    ).json()
    owner_data = owner_resp.get("data") or {}
    check("补填车主接口", owner_resp.get("status") is True and owner_data.get("owner") == "赵敏",
          owner_resp.get("error") or str(owner_data)[:60])
    record = models.ParkingRecord.objects.filter(plate_no=test_plate).first()
    check("补填车主自动建档并回填记录",
          bool(record and record.vehicle_id and record.vehicle.owner == "赵敏"),
          f"vehicle={getattr(record, 'vehicle_id', None)}")
    rows_html = client.get("/record/fragment/").content.decode("utf-8")
    check("台账车主列显示姓名", "赵敏" in rows_html)
    form_html = client.get("/card/form/").json().get("data", {}).get("html", "")
    check("月卡表单含车主姓名输入", 'name="owner"' in form_html)
    models.ParkingRecord.objects.filter(plate_no=test_plate).delete()
    models.Vehicle.objects.filter(plate_no=test_plate).delete()
    models.OperationLog.objects.filter(target=test_plate).delete()

    # Excel 导出
    response = client.get("/record/export/")
    check("记录导出 Excel", response.status_code == 200 and "spreadsheet" in response["Content-Type"],
          response["Content-Type"])
    response = client.get("/card/template/")
    check("月卡导入模板", response.status_code == 200 and "spreadsheet" in response["Content-Type"],
          response["Content-Type"])

    failed = [row for row in results if not row[1]]
    print("\n===== 自检结果 =====")
    print(f"通过 {len(results) - len(failed)} / {len(results)}")
    if failed:
        print("未通过：")
        for name, _, detail in failed:
            print(" -", name, detail)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
