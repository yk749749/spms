# app01/utils/owners.py
"""车主补填：识别入场时只有车牌、没有车辆档案，收费员可以事后补上车主姓名。

统一入口 `save_owner()`，被三个地方复用：
- 停车记录台账（车主列点「填车主」）；
- 入场页识别成功后（新车辆提示补填）；
- 月卡办理（表单里的「车主姓名」，保存时同步到车辆档案）。

为什么放在 utils 而不是某个视图里：三处入口都要「建档或更新 + 回填历史记录」，
逻辑只该写一遍；纯函数式写法也方便自检脚本直接调用验证。
"""

from django.db import transaction

from app01 import models
from app01.utils.plate import is_valid_plate, normalize_plate

OWNER_MAX_LEN = 30


class OwnerError(ValueError):
    """车主补填的业务错误，视图层直接转成 fail(str(exc))。"""


def save_owner(plate_no, owner_name, remark="识别入场自动建档"):
    """补填 / 更新车主姓名。

    返回 (vehicle, created, linked)：
    - vehicle：车辆档案对象；
    - created：是否本次新建档案；
    - linked：被回填 vehicle 外键的历史记录条数。

    校验不过抛 OwnerError（车牌格式、姓名空、姓名过长）。
    """
    plate = normalize_plate(plate_no)
    if not is_valid_plate(plate):
        raise OwnerError("车牌号格式不正确（示例：川A12345 / 川AD12345）")

    owner = (owner_name or "").strip()
    if not owner:
        raise OwnerError("请填写车主姓名")
    if len(owner) > OWNER_MAX_LEN:
        raise OwnerError(f"车主姓名不能超过 {OWNER_MAX_LEN} 个字符")

    with transaction.atomic():
        vehicle, created = models.Vehicle.objects.get_or_create(
            plate_no=plate,
            defaults={
                "owner": owner,
                # phone 在模型上是必填字段，但收银岗现场未必拿得到手机号，
                # 这里留空，后续可在车辆档案里补；card_import 也是同样处理。
                "phone": "",
                "car_type": "small",
                "remark": remark,
            },
        )
        if not created and vehicle.owner != owner:
            vehicle.owner = owner
            vehicle.save(update_fields=["owner", "update_time"])

        # 识别入场建的记录没有关联车辆档案（vehicle 为空），补填车主时一起挂上，
        # 这样台账「车主」列立刻能显示，历史记录也不会一直空着。
        linked = models.ParkingRecord.objects.filter(plate_no=plate, vehicle__isnull=True).update(vehicle=vehicle)

    return vehicle, created, linked
