# app01/utils/excel.py
"""Excel 导入导出（openpyxl）。

- 月卡批量导入：读取首个工作表，按表头定位列，容忍空行；
- 停车记录导出：带表头样式、冻结首行、金额两位小数。
"""

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from io import BytesIO

from django.http import HttpResponse
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

CARD_HEADERS = ["车牌号", "生效日期", "到期日期", "金额", "备注"]


def _parse_date(value):
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip().replace("/", "-").replace(".", "-")
    for fmt in ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%Y%m%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"日期无法识别：{value}")


def read_card_rows(file_obj):
    """解析月卡导入文件。

    :return: [{"plate_no": str, "start_date": date, "end_date": date, "amount": Decimal, "remark": str}]
             无法识别的行会抛出 ValueError，由视图收集成错误清单。
    """
    workbook = load_workbook(file_obj, data_only=True)
    sheet = workbook.active
    rows = []
    for index, row in enumerate(sheet.iter_rows(min_row=2, values_only=True), start=2):
        if not row or all(cell is None or str(cell).strip() == "" for cell in row):
            continue
        values = list(row) + [None] * 5
        plate_no, start_raw, end_raw, amount_raw, remark = values[:5]
        if not plate_no:
            raise ValueError(f"第 {index} 行缺少车牌号")
        start_date = _parse_date(start_raw)
        end_date = _parse_date(end_raw)
        if not start_date or not end_date:
            raise ValueError(f"第 {index} 行日期为空")
        try:
            amount = Decimal(str(amount_raw or 0)).quantize(Decimal("0.01"))
        except (InvalidOperation, ValueError):
            raise ValueError(f"第 {index} 行金额格式不正确：{amount_raw}")
        rows.append(
            {
                "plate_no": str(plate_no).strip().replace(" ", "").upper(),
                "start_date": start_date,
                "end_date": end_date,
                "amount": amount,
                "remark": str(remark or "").strip()[:120],
                "row": index,
            }
        )
    return rows


def card_template_response():
    """生成月卡导入模板（含示例行与填写说明）。"""
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "月卡导入"
    header_fill = PatternFill("solid", fgColor="1F4E79")
    for col, title in enumerate(CARD_HEADERS, start=1):
        cell = sheet.cell(row=1, column=col, value=title)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center")
    sheet.append(["川A12345", "2026-01-01", "2026-12-31", 1200, "示例行，导入前请删除"])
    widths = [16, 14, 14, 10, 24]
    for idx, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(idx)].width = width
    sheet.freeze_panes = "A2"

    note = workbook.create_sheet("填写说明")
    for line in [
        "1. 第一行表头不要修改；从第二行开始填写。",
        "2. 日期支持 2026-01-01、2026/01/01、20260101 三种写法。",
        "3. 车牌号需符合中国车牌格式；车辆档案不存在时会自动建档（车主标记为“导入车辆”）。",
        "4. 同一车牌已存在有效期覆盖今天的月卡时，该行会被跳过并统计。",
    ]:
        note.append([line])
    note.column_dimensions["A"].width = 90

    stream = BytesIO()
    workbook.save(stream)
    response = HttpResponse(
        stream.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = 'attachment; filename="monthly_card_template.xlsx"'
    return response


def records_to_excel(records, filename="parking_records.xlsx"):
    """停车记录导出。"""
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "停车记录"

    headers = [
        "记录号", "车牌号", "车主", "入场时间", "出场时间", "时长", "应收金额(元)",
        "状态", "计费明细", "来源", "入场操作员", "出场操作员", "车位",
    ]
    header_fill = PatternFill("solid", fgColor="1F4E79")
    thin = Side(style="thin", color="D9D9D9")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    for col, title in enumerate(headers, start=1):
        cell = sheet.cell(row=1, column=col, value=title)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = border
    sheet.freeze_panes = "A2"

    for row_index, record in enumerate(records, start=2):
        values = [
            record.id,
            record.plate_no,
            record.vehicle.owner if record.vehicle else "",
            record.entry_time.strftime("%Y-%m-%d %H:%M") if record.entry_time else "",
            record.exit_time.strftime("%Y-%m-%d %H:%M") if record.exit_time else "",
            record.duration_text,
            float(record.amount or 0),
            record.get_status_display(),
            record.billing_detail,
            record.get_source_display(),
            record.entry_operator.display_name if record.entry_operator else "",
            record.operator.display_name if record.operator else "",
            str(record.space) if record.space else "",
        ]
        for col, value in enumerate(values, start=1):
            cell = sheet.cell(row=row_index, column=col, value=value)
            cell.border = border
            cell.alignment = Alignment(vertical="center", wrap_text=(col == 9))

    widths = [8, 14, 12, 18, 18, 14, 12, 10, 60, 12, 14, 14, 12]
    for idx, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(idx)].width = width

    stream = BytesIO()
    workbook.save(stream)
    response = HttpResponse(
        stream.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response
