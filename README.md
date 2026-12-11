# SPMS 智慧停车管理系统

> Django 5 + MySQL 8 + Bootstrap 5 + 原生 JS（Ajax）+ ECharts 5 + HyperLPR3 的车牌识别停车管理系统。
> 单应用 + 视图包 + 工具包分层，前端资源与识别权重全部本地化，**断网可运行**。

![数据看板](docs/data-dashboard.png)

识别效果（`scripts/check_plate.py --save` 生成，框与置信度直接画在抓拍图上；**车牌已做马赛克处理**）：

![识别标注](docs/plate_marked.jpg)

---

## 目录

- [一、项目简介](#一项目简介)
- [二、功能清单](#二功能清单)
- [三、技术栈](#三技术栈)
- [四、目录结构](#四目录结构)
- [五、快速开始](#五快速开始)
- [六、数据模型](#六数据模型)
- [七、核心实现](#七核心实现)
  - [7.1 一次请求的链路与通用机制](#71-一次请求的链路与通用机制)
  - [7.2 车牌识别](#72-车牌识别)
  - [7.3 计费算法](#73-计费算法)
  - [7.4 看板与时间口径](#74-看板与时间口径)
  - [7.5 车主补填](#75-车主补填)
  - [7.6 Excel 导入导出](#76-excel-导入导出)
  - [7.7 前端交互](#77-前端交互)
  - [7.8 权限与留痕](#78-权限与留痕)
- [八、接口与路由](#八接口与路由)
- [九、设计取舍（与教程版参考实现）](#九设计取舍与教程版参考实现)
- [十、测试与验证](#十测试与验证)
- [十一、部署提示](#十一部署提示)
- [十二、常见问题](#十二常见问题)
- [十三、已知限制](#十三已知限制)
- [十四、第三方组件与许可](#十四第三方组件与许可)

---

## 一、项目简介

按《智慧停车管理系统需求说明》实现的一套完整系统，覆盖「车辆档案 → 月卡 → 入场识别 → 出场计费 → 台账 → 看板 → 异常」全流程，并把 7 项选做扩展（车位可视化、交接班、续费提醒、批量作废、图表联动、操作日志、车牌实时校验）全部落地。

工程结构沿用本机 `ems` / `hrms` 的组织方式：单应用 `app01` + `views/` 视图包（10 个业务模块）+ `utils/` 工具包 + 按模块划分的模板目录 + 登录中间件 + 弹窗式 Ajax 交互。

设计上的三条主线：

1. **业务逻辑下沉**：计费、识别、车主补填、Excel 都是纯函数/独立模块，视图只做「取参 → 校验 → 调业务 → 组织响应」；
2. **接口统一**：所有 Ajax 返回 `{"status": bool, "data": ..., "error": ""}`，业务异常一律 200 + JSON，前端只需一套处理逻辑；
3. **列表页三件套**：`list.html`（壳）+ `_rows.html`（表格片段）+ `_form.html`（弹窗），保存后只刷新片段，筛选条件不丢。

---

## 二、功能清单

| # | 功能 | 要点 |
| --- | --- | --- |
| 1 | 登录 | 图形验证码（可刷新、一次性）、密码 PBKDF2 哈希、Session、注销、白名单拦截 |
| 2 | 母版与导航 | 模板继承、顶部导航下拉、按角色显示菜单 |
| 3 | 车辆档案 | 弹窗共用表单、Ajax 提交、删除二次确认、车牌正则校验、搜索 + 分页保留条件 |
| 4 | 月卡管理 | 关联车辆、日期控件、到期早于生效的字段级校验、Excel 批量导入、有效期自动判定 |
| 5 | 车辆入场 | 摄像头抓拍上传、车牌识别、60 秒幂等、重复入场异常、车位满拒绝并记异常 |
| 6 | 车辆出场 | 自动配对入场记录、按规则计费、双图与置信度留档、无入场记录补录后结算 |
| 7 | 停车记录台账 | 车牌/状态/日期筛选、中文状态、按筛选导出 Excel、批量作废、车主补填 |
| 8 | 数据看板 | 6 个指标卡 + 近 7 日收入折线 + 车型环形图 + 24 小时进场柱状，点某天联动当日流水 |
| 9 | 异常台账 | 5 类异常（重复入场/无入场记录/车位已满/低置信/超时未出场）、处理人与时间 |
| 10 | 选做扩展 | 车位可视化、交接班结算、续费提醒、批量作废、图表联动、操作日志、车牌实时校验 |
| 11 | 车主补填 | 识别入场只有车牌时，台账「填车主」、入场页「保存车主」、月卡表单「车主姓名」三处可补，自动建档并回填历史记录 |

---

## 三、技术栈

| 分类 | 技术与版本 |
| --- | --- |
| 语言 / 解释器 | Python 3.12（`requirements.txt` 未锁定解释器版本，3.10+ 均可） |
| Web 框架 | Django `>=4.2,<5.1`（实测 5.0.14；代码未使用 5.x 独占 API，4.2 亦兼容） |
| 数据库 | MySQL 8.0（utf8mb4）；也可用 `SPMS_DB_ENGINE=sqlite` 切 SQLite |
| 数据库驱动 | mysqlclient（`spms/__init__.py` 在缺少 mysqlclient 时自动退回 PyMySQL） |
| 前端 | Bootstrap 5.3.3、jQuery 3.6.0、ECharts 5.5.1（均为本地文件，不走 CDN） |
| 车牌识别 | hyperlpr3 0.1.3 + onnxruntime，CPU 推理，权重在 `models/hyperlpr3/20230229/onnx/` |
| 图像处理 | Pillow（验证码）、opencv-python（抓拍解码与缩放） |
| Excel | openpyxl（记录导出、月卡导入与模板） |

---

## 四、目录结构

```
spms/
├── manage.py
├── requirements.txt
├── .gitignore / .gitattributes
├── spms/                          # 配置包
│   ├── __init__.py                # mysqlclient 优先 / PyMySQL 兜底
│   ├── settings.py                # 数据库、时区、业务参数、日志、安全头
│   ├── local_settings.example.py  # 本机私有配置模板（真实 local_settings.py 不入库）
│   ├── urls.py                    # 全局路由表
│   └── wsgi.py / asgi.py
├── app01/                         # 业务应用
│   ├── models.py                  # 10 张表
│   ├── forms.py                   # 8 个 ModelForm / Form（含字段级校验）
│   ├── tests.py                   # 15 个单元测试
│   ├── middleware/
│   │   ├── auth.py                # 登录拦截（白名单 + Ajax 返回 status=false）
│   │   └── ajax.py                # 异常兜底：业务异常一律 200 JSON
│   ├── utils/                     # 工具层（可独立单测）
│   │   ├── plate.py               # 识别封装、车牌正则与归一化、置信度分级
│   │   ├── billing.py             # 计费纯函数
│   │   ├── owners.py              # 车主补填（建档 / 更新 / 回填历史）
│   │   ├── excel.py               # 导入解析 / 导出 / 导入模板
│   │   ├── ajax.py                # ok / fail / form_errors
│   │   ├── captcha.py             # Pillow 图形验证码
│   │   ├── files.py               # 抓拍图落盘与 URL
│   │   ├── oplog.py               # 操作日志（含 IP）
│   │   ├── pagination.py          # 分页（保留筛选条件 + 省略号页码）
│   │   ├── decorators.py          # admin_required
│   │   └── context_processors.py  # 站点名 / 当前用户 / 待处理异常数
│   ├── views/                     # 视图包（urls.py 只从这里导入）
│   │   ├── account.py             # 登录 / 注销 / 验证码
│   │   ├── home.py                # 工作台
│   │   ├── vehicle.py             # 车辆档案
│   │   ├── card.py                # 月卡（含续费、Excel 导入）
│   │   ├── parking.py             # 入场、出场、识别接口、补录结算
│   │   ├── record.py              # 台账、详情、车主补填、导出、批量作废
│   │   ├── anomaly.py             # 异常台账
│   │   ├── stats.py               # 看板聚合、图表联动
│   │   ├── lot.py                 # 车场、车位可视化
│   │   └── system.py              # 计费规则、用户、日志、交接班
│   ├── templatetags/spms_tags.py  # 状态徽标 / 金额 / 百分比过滤器
│   ├── management/commands/
│   │   ├── init_data.py           # 演示数据（--reset；口令可参数或环境变量覆盖）
│   │   └── scan_overtime.py       # 超时未出场巡检
│   ├── migrations/                # 0001 初版 + 0002 车位唯一约束
│   ├── static/                    # site.css、site.js、parking.js、三方库本地副本
│   └── templates/                 # layout、login、index + 8 个业务子目录
├── scripts/
│   ├── smoke_check.py             # 端到端自检（42 项）
│   ├── check_plate.py             # 单图识别自检（车牌/置信度/等级/框/耗时）
│   └── billing_cases.py           # 计费用例自检（12 个用例锁金额）
├── models/
│   ├── hyperlpr3/20230229/onnx/   # 4 个 ONNX 权重
│   ├── _home/.hyperlpr3/20230229/ # 占位目录，阻止导入时联网下载
│   └── sample.jpg                 # 本地样例图（含真实车牌，未入库；自备抓拍图亦可）
├── docs/                          # 截图（data-dashboard.png / plate_marked.jpg）
├── media/                         # 抓拍图、车辆照片（运行时生成，不入库）
└── logs/                          # spms.log / error.log（运行时生成，不入库）
```

---

## 五、快速开始

### 5.1 安装依赖

```bash
python -m pip install -r requirements.txt
```

### 5.2 配置数据库

默认连 `127.0.0.1:3306` / 库 `spms` / 用户 `root`，口令从两处取（都不写死在仓库里）：

1. 环境变量 `SPMS_DB_PASSWORD`（优先级最高）；
2. 本机文件 `spms/local_settings.py`（不入库，模板见 `local_settings.example.py`）。

```bash
cp spms/local_settings.example.py spms/local_settings.py
# 编辑 local_settings.py，把 DB_PASSWORD 改成你的 MySQL 口令
```

连接参数全部可用环境变量覆盖：`SPMS_DB_HOST` / `SPMS_DB_PORT` / `SPMS_DB_NAME` / `SPMS_DB_USER` / `SPMS_DB_PASSWORD`。

建库（utf8mb4）：

```sql
CREATE DATABASE spms DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;
```

不想装 MySQL 时可直接用 SQLite（功能一致，仅并发能力弱）：

```bash
export SPMS_DB_ENGINE=sqlite     # Windows PowerShell: $env:SPMS_DB_ENGINE='sqlite'
```

### 5.3 初始化数据

```bash
python manage.py migrate
python manage.py init_data          # 首次
python manage.py init_data --reset  # 清空业务数据后重建演示数据
```

`init_data` 会创建：车场「校园中心停车场」（60 车位 A01–B30）、默认计费规则、15 辆车、3 张有效期不同的月卡、近 7 天停车流水、3 辆在场车辆、2 条待处理异常。

口令可通过参数或环境变量覆盖（默认值仅为本地演示）：

```bash
python manage.py init_data --admin-password 你的口令 --cashier-password 你的口令
# 或 SPMS_ADMIN_PASSWORD / SPMS_CASHIER_PASSWORD
```

### 5.4 启动

```bash
python manage.py runserver 127.0.0.1:8000
```

浏览器打开 **http://127.0.0.1:8000/**。注意：摄像头需要安全上下文，必须用 `127.0.0.1` 或 `localhost` 访问，用局域网 IP 打开会拿不到 `getUserMedia`。

### 5.5 演示账号

| 账号 | 密码 | 角色 |
| --- | --- | --- |
| `admin` | `admin123456` | 管理员（车场 / 计费 / 车辆 / 月卡 / 记录 / 异常 / 用户 / 日志 / 导出） |
| `cashier` | `cashier123` | 收费员（进出场、抓拍识别、人工确认、补录、查记录） |

> 这两个口令是**本地演示用**默认值，部署到任何对外环境前必须修改（见第十一节）。

---

## 六、数据模型

| 模型 | 关键字段 | 说明 |
| --- | --- | --- |
| `User` | `role`(admin/cashier)、`real_name`、`phone` | 继承 `AbstractUser`，密码走 Django 哈希 |
| `ParkingLot` | 名称、地址、总车位 | 车场基础信息 |
| `ParkingSpace` | `lot`、`zone`、`code`、`status`、`vehicle` | `unique_together(lot, zone, code)`，支撑车位图 |
| `Vehicle` | `plate_no`(唯一)、车型、车主、手机、状态、照片 | 车牌正则校验（含新能源 6 位） |
| `MonthlyCard` | `vehicle`、生效/到期、金额、状态 | 到期早于生效 → 字段级校验错误 |
| `BillingRule` | 免费时长、计费单位、首段时长/价、每小时价、日封顶 | 数据库可改，页面 `system/rule/` 维护 |
| `ParkingRecord` | 车牌、进出时间、时长、金额、状态、双图、双置信度、操作员、来源 | 台账与计费明细的来源 |
| `Anomaly` | 类型、车牌、描述、处理状态/人/时间 | 5 类异常 |
| `OperationLog` | 用户、动作、对象、IP、时间 | 关键操作留痕 |
| `Shift` | 收费员、开始/结束、现金汇总 | 交接班结算 |

异常类型：`duplicate_entry`（重复入场）、`no_entry`（无入场记录）、`lot_full`（车位已满）、`low_confidence`（低置信识别）、`overtime`（超时未出场）。

---

## 七、核心实现

### 7.1 一次请求的链路与通用机制

以「新增车辆」为例（其它模块同构）：

```
浏览器点击保存
  → site.js 取出表单数据 + CSRF，fetch POST /vehicle/save/
  → AuthMiddleware（未登录？返回 status=false，前端跳登录）
  → vehicle_save(request)                        视图：取参、校验
      → VehicleForm(request.POST)                表单：字段级校验 + 车牌正则
      → 校验失败 → form_errors(form) → {"status": false, "errors": {...}}
      → 校验通过 → form.save() + log_action()    落库 + 操作日志
  → ok(data) → {"status": true, "data": {...}}
  → 前端 toast 成功 + 重新拉 /vehicle/fragment/ 替换 tbody（页面不刷新）
```

十个通用机制（理解所有功能的前提）：

| # | 机制 | 位置 | 作用 |
| --- | --- | --- | --- |
| 1 | 统一响应协议 | `utils/ajax.py` | `ok/fail/form_errors`，前端一套逻辑处理全部接口 |
| 2 | `@ajax_view` | `utils/ajax.py` | 只允许 Ajax 访问、自动包 `try/except`、统一 JSON |
| 3 | 异常兜底中间件 | `middleware/ajax.py` | 未捕获异常转 200 JSON，写 `logs/error.log`，不把 500 页面丢给用户 |
| 4 | 登录中间件 | `middleware/auth.py` | 白名单放行，其余未登录一律拦截 |
| 5 | `admin_required` | `utils/decorators.py` | 角色越权访问管理页时拦回工作台 |
| 6 | 列表页三件套 | `templates/*/{list,_rows,_form}.html` | 壳 + 片段 + 弹窗，局部刷新 |
| 7 | 分页保留条件 | `utils/pagination.py` | 深拷贝 `GET` 改写 `page`，翻页不丢搜索/筛选 |
| 8 | 操作日志 | `utils/oplog.py` | 关键动作留痕（含 IP），日志页可查 |
| 9 | 母版与全局上下文 | `layout.html` + `context_processors.py` | 站点名、当前用户、待处理异常数全局可用 |
| 10 | 静态资源本地化 | `static/` | Bootstrap/jQuery/ECharts 本地副本，离线可用 |

### 7.2 车牌识别

`app01/utils/plate.py`，单入口 `recognize(image_bytes)`。

**离线三件事**

1. 权重放在 `models/hyperlpr3/20230229/onnx/`（4 个 onnx：检测 320/640、识别、分类）；
2. hyperlpr3 在 `import` 阶段会按 `HOMEPATH/.hyperlpr3` 找模型，缺了就联网下载 —— 项目在 import 前把 `HOMEPATH` 指到 `models/_home` 并预建占位子目录，让它跳过下载；
3. 真正推理用 `LicensePlateCatcher(folder=PLATE_MODEL_DIR, detect_level=DETECT_LEVEL_LOW)`，显式指向本地权重。

**识别流程**

1. `cv2.imdecode` 解码字节流，失败直接返回可读提示；
2. 长边超过 `PLATE_MAX_IMAGE_SIDE`（1920）等比缩小，控制 CPU 耗时（样例图 70–140ms）；
3. 跑一次推理，得到 `[车牌, 置信度, 类型, [x1,y1,x2,y2]]` 列表；
4. **缩图一个都没检出时，自动用原图重试一次**（实测 1280 缩图会漏远处小车牌）；
5. 候选先按最小框宽过滤（`PLATE_MIN_BOX_WIDTH=80`，过窄多为误检；若全被过滤则保留最大一块）；
6. 按 `(置信度, 框面积)` 降序取最优，输出 `box` 像素坐标 + `box_pct` 百分比坐标（前端据此在预览图上画框）。

**阈值与人工兜底**

| 参数 | 默认 | 作用 |
| --- | --- | --- |
| `PLATE_CONFIDENCE_THRESHOLD` | 0.70 | 低于此值不建单，返回 `need_confirm` 让收费员确认 |
| `PLATE_HIGH_CONFIDENCE` | 0.90 | 置信等级 `high` 的分界（仅用于界面提示） |
| `PLATE_LOW_CONFIDENCE` | 0.60 | 置信等级 `low` 的分界（仅用于界面提示） |
| `PLATE_IDEMPOTENT_SECONDS` | 60 | 同车牌重复请求的幂等窗口 |

- 等级 `level=high/medium/low` 随识别结果与进出场接口返回，**不参与放行判断**，放行只看 0.70；
- 人工确认后记录 `source=manual`，同时写一条 `low_confidence` 异常，保证可追溯；
- 识别结果还要过 `is_valid_plate()` 正则（含新能源 6 位、挂/学/警/港澳后缀），防止模型吐出位数不对的车牌直接入库。

### 7.3 计费算法

`app01/utils/billing.py`，唯一入口 `calculate_fee(entry_time, exit_time, rule)`，**纯函数**，不碰 ORM，可脱离数据库单测。

默认规则（数据库 `BillingRule` 可改，视图不写死任何数字）：

| 参数 | 默认 | 含义 |
| --- | --- | --- |
| `free_minutes` | 15 | 免费时长，**只抵扣一次**，从入场时刻起算 |
| `unit_minutes` | 15 | 计费单位，不足一个单位向上取整 |
| `first_period_minutes` | 60 | 首段时长 |
| `first_period_price` | 5.00 | 首段价格 |
| `extra_hour_price` | 2.00 | 超出首段后每小时价格 |
| `daily_cap` | 30.00 | 单日封顶 |

计算步骤：

1. 时长向上取整到分钟；`≤ 免费时长` 直接返回 0；
2. `计费起点 = 入场时间 + 免费时长`（免费只抵扣一次，不重复享受）；
3. 从计费起点到出场时间**按本地自然日切片**，每天单独计价、单独封顶；
4. 每段：`units = ceil(分钟 / 计费单位)`，`计费分钟 = units × 计费单位`；
5. `≤ 首段时长` 收首段价；超出部分 `多出的单位 × 单位/60 × 每小时价`；
6. 小计超过单日封顶按封顶计，逐日累加。

实测金额（`scripts/billing_cases.py` 12 个用例固化）：

| 停车时长 | 应收 | 说明 |
| --- | --- | --- |
| 10 / 15 分钟 | 0.00 | 免费时长内 |
| 16 分钟 | 5.00 | 刚超出，按首段收 |
| 1 小时 | 5.00 | 首段 |
| 75 分钟 | 5.00 | 仍在首段内，向上取整不多收 |
| 90 分钟 | 5.50 | 超出 1 个计费单位 |
| 2 小时 | 6.50 | 计费 105 分钟 |
| 3 小时 | 8.50 | |
| 8 小时 | 18.50 | |
| 15 小时 | 30.00 | 触顶（`capped=true`） |
| 跨天 15:00 → 次日 10:00 | 43.50 | 20.50 + 23.00，两段各自计价 |
| 月卡有效期内 | 0.00 | 仍记录时长与明细 |

> 为什么「2 小时 = 6.50」：免费 15 分钟只抵扣一次，计费 105 分钟 → 7 个单位 → 首段 5.00 + 3 个单位 × 0.25 小时 × 2.00 = 1.50。若把免费时长理解为「超过后按全程补收」，2 小时会变成 7.00，属于对同一段时间重复计费。

`calculate_fee` 返回 `amount / duration_minutes / duration_text / detail / lines / free / day_breakdown`，页面、导出、日志共用同一份结果；`estimate_fee` 用于出场前预演。

### 7.4 看板与时间口径

- 「今日」= `Asia/Shanghai` 的本地零点到次日零点，用 `entry_time >= start, < end` 区间查询，**不用 `__date`**；
- 24 小时进场分布：取当天记录后在 Python 侧用 `timezone.localtime(t).hour` 归集；
- 原因：MySQL 若未加载时区表，`CONVERT_TZ` 返回 `NULL`，`__date` / `ExtractHour` 会**静默返回空结果**（本机就是这种情况，曾导致看板全 0）；改成区间查询 + Python 归集后与数据库时区配置解耦；
- 台账的日期筛选、导出沿用同一套区间口径，保证「页面看到的」和「导出的」一致。

### 7.5 车主补填

识别入场时系统只知道车牌，不一定有车主姓名。三种入口都走 `utils/owners.py::save_owner()`：

| 入口 | 位置 | 行为 |
| --- | --- | --- |
| 台账「填车主」 | `/record/owner/` → `views/record.py::record_owner` | 有档案则更新车主，无档案则按车牌建档，并回填该车牌的历史记录 |
| 入场页「保存车主」 | 入场成功响应带 `need_owner`，前端弹输入框 | 入场即建档，避免事后再补 |
| 月卡表单「车主姓名」 | `MonthlyCardForm` 的非模型字段 `owner` | 办卡时必须知道车主是谁，保存时同步写进车辆档案 |

统一规则：车牌做归一化后校验，非法直接拒绝；空值不覆盖已有姓名；所有补填写操作日志。

### 7.6 Excel 导入导出

- **记录导出**：按当前筛选条件导出（最多 5000 行、13 列），用 `openpyxl` 写内存流直接下载，同时写一条操作日志；
- **月卡导入**：模板三列（车牌 / 起止日期 / 金额），逐行校验，重复有效卡自动跳过并在结果里统计「成功 / 跳过 / 失败」；
- **模板下载**：`/card/template/` 生成带表头与示例行的 xlsx。

### 7.7 前端交互

- `static/js/site.js` 提供 `SPMS.request / toast / showErrors / openFormModal / confirmDialog`，CSRF 从 cookie 读取后放 `X-CSRFToken`；
- 列表页保存后只重新拉 `_rows` 片段替换 `tbody`，不整页刷新；
- 摄像头页：`getUserMedia` 取流 → canvas 抓帧 → `fetch` 上传 → 回显图片、车牌框、置信度；支持切换摄像头、重拍、手动录入。

### 7.8 权限与留痕

- 自定义用户模型 + 登录中间件白名单（`/login/`、`/captcha/`、`/admin/`、静态与媒体）；
- `admin_required` 限制管理页，收费员越权会被拦回工作台；
- 密码 PBKDF2 哈希；Session Cookie `HttpOnly` + `SameSite=Lax`；全站 CSRF；
- 日志双通道：`logs/spms.log`（INFO，业务流程）、`logs/error.log`（ERROR，异常堆栈），5MB × 5 轮转；
- 操作留痕覆盖：车辆增删改、月卡保存/续费/导入、进出场、异常处理、规则修改、用户管理、交接班、车主补填。

---

## 八、接口与路由

**统一响应**

```json
{"status": true,  "data": {...}, "error": ""}
{"status": false, "data": null,  "error": "提示"}
{"status": false, "errors": {"plate_no": ["车牌号格式不正确"]}}
```

表单校验失败也是 HTTP 200，前端按 `errors` 把消息贴到对应字段下方。

| 页面 | 路径 | Ajax 接口 |
| --- | --- | --- |
| 登录 / 验证码 / 注销 | `/login/`、`/captcha/`、`/logout/` | — |
| 工作台 | `/` | — |
| 车辆档案 | `/vehicle/list/` | `/vehicle/save/`、`/vehicle/delete/`、`/vehicle/fragment/`、`/vehicle/form/` |
| 月卡 | `/card/list/` | `/card/save/`、`/card/renew/`、`/card/import/`、`/card/template/`、`/card/fragment/` |
| 入场 | `/parking/entry/` | `/parking/entry/recognize/` |
| 出场 | `/parking/exit/` | `/parking/exit/recognize/`、`/parking/exit/manual/` |
| 记录台账 | `/record/list/` | `/record/export/`、`/record/void/`、`/record/detail/`、`/record/owner/`、`/record/fragment/` |
| 异常 | `/anomaly/list/` | `/anomaly/handle/`、`/anomaly/fragment/` |
| 看板 | `/stats/` | `/stats/data/`、`/stats/day/` |
| 车场 / 车位 | `/lot/list/`、`/lot/spaces/` | `/lot/save/`、`/lot/space/save/`、`/lot/space/delete/` |
| 计费规则 / 用户 / 日志 / 交接班 | `/system/rule/`、`/system/user/list/`、`/system/log/list/`、`/system/shift/` | 对应 `save/`、`handle/`、`settle/`、`fragment/` |

---

## 九、设计取舍（与教程版参考实现）

课程附带的教程版实现是「按步骤跑通最短闭环」，本仓库是「覆盖需求条款的完整版」。两者逻辑同源、结构不同，主要差异与理由如下（字段级映射见项目交付文档，不在此展开）：

| 差异点 | 教程版 | 本仓库 | 理由 |
| --- | --- | --- | --- |
| 应用组织 | 单应用、视图平铺 | 单应用 + `views/` 十个业务模块 + `utils/` 工具层 | 10 个业务域平铺会有上千行视图文件，无法维护 |
| 字段命名 | `owner_name` / `vehicle_type` / `fee` / `fee_detail` | `owner` / `car_type` / `amount` / `billing_detail` | 命名习惯差异；改名的代价是迁移 + 模板 + 导出 + 自检全量返工，收益为零 |
| 时区 | `USE_TZ=False`，用 `__date` / `ExtractHour` | `USE_TZ=True` + 本地零点区间 + Python 归集 | 前者在 MySQL 未装时区表时统计会静默变空（本项目实际踩过），且跨时区不可还原 |
| 免费时长 | 超出后按全程计费，2 小时 = 7.00 | 免费时长只抵扣一次，2 小时 = 6.50 | 后者不重复计费，见 7.3 的算式 |
| 进出场入口 | 单个 `judge()` 自动判进/出 | 入场页 / 出场页两个接口 | 需求要求两个独立页面，职责更清晰，幂等键也能分开（`entry:` / `exit:`） |
| 模型加载 | 默认 `LicensePlateCatcher()` | 本地权重 + `HOMEPATH` 占位目录 | 前者缺模型时会联网下载，断网即失败 |
| 导出 | 固定前 1000 条、8 列 | 按当前筛选、最多 5000 行、13 列 + 写日志 | 导出应尊重筛选条件；导出属敏感操作需留痕 |
| 操作日志 | 纯外键指向用户 | 外键 + 用户名快照冗余 | 用户被删除后日志不能跟着丢 |
| 分页 | `page_range()` 省略号 | 同样的省略号窗口 + 保留筛选条件 | 已对齐 |
| 模型压缩包 | — | 不入库（`.gitignore` 排除 `*.zip`） | 仓库只保留 4 个 onnx 权重，约 17MB |

---

## 十、测试与验证

```bash
# 单元测试（SQLite，无需数据库服务）
SPMS_DB_ENGINE=sqlite python manage.py test app01      # PowerShell: $env:SPMS_DB_ENGINE='sqlite'

# 端到端自检：页面 + 片段 + 看板 + 车辆增删改 + 识别进出场 + 补录 + 车主补填 + 导出
python scripts/smoke_check.py

# 单图识别自检（打印车牌 / 置信度 / 等级 / 框 / 耗时；--save 可画框另存）
python scripts/check_plate.py
python scripts/check_plate.py D:\photos\car.jpg --save docs/car_marked.jpg

# 计费用例自检（12 个用例逐个断言金额）
python scripts/billing_cases.py
```

实测结果：

| 项目 | 结果 |
| --- | --- |
| `manage.py check` | 0 issues |
| 单元测试 | **15 / 15 通过**（计费 6 + 车牌校验 4 + 模型 2 + 车主补填 3） |
| 端到端自检 | **42 / 42 通过** |
| 单图识别 | `models/sample.jpg` → `苏E***72`（本地样例图，未入库），置信度 `0.7312`（medium），70–140ms |
| 计费用例 | **12 / 12 通过** |
| 数据库实测 | MySQL 8.0 完成 `migrate` + `init_data`，页面与接口全部 200 |

> 样例图 `models/sample.jpg` 因含真实车牌**未纳入仓库**。clone 后如果没有放入样例图，`smoke_check.py` 会自动跳过识别相关的 3 项（其余项照常执行并计入结果），`check_plate.py` 会提示图片不存在；放入任意一张自己的抓拍图即可恢复完整自检。

论文/答辩可用的演示顺序（约 5 分钟）：看板看 7 日折线与 24 小时分布 → 点某天联动当日流水 → 车辆新增（先故意填错车牌看字段级报错）→ 月卡下载模板并导入 → 入场页摄像头抓拍识别 → 低置信时人工确认 → 出场结算并念计费明细 → 台账按日期筛选后导出 → 异常台账处理一条 → 交接班结算。

---

## 十一、部署提示

仓库里的默认值是**开发配置**，上线前至少做这几件事：

1. `SPMS_DEBUG=0`（默认 `1`，生产必须关闭）；
2. 换 `SPMS_SECRET_KEY`（不要用仓库里的开发默认值）；
3. `SPMS_ALLOWED_HOSTS` 填实际域名，不要留 `127.0.0.1`；
4. 修改 `admin` / `cashier` 的演示口令（`init_data` 的默认口令仅用于本地演示）；
5. 数据库口令只放环境变量或 `spms/local_settings.py`，不要提交；
6. `python manage.py collectstatic` 后由 Nginx 托管静态与 `media/`，应用交给 WSGI 服务器（gunicorn / waitress）运行；
7. 多进程部署时把 60 秒幂等缓存从 `LocMemCache` 换成 Redis，否则每个进程各算一套。

---

## 十二、常见问题

| 现象 | 原因与处理 |
| --- | --- |
| 启动报 `Access denied for user 'root'` | 口令没配：设置 `SPMS_DB_PASSWORD`，或填 `spms/local_settings.py`；也可临时 `SPMS_DB_ENGINE=sqlite` |
| 页面提示 `Invalid HTTP_HOST header` | 用 `127.0.0.1` / `localhost` 访问；其它地址要加进 `SPMS_ALLOWED_HOSTS` |
| 摄像头打不开 / 无画面 | 必须 `http://127.0.0.1:8000`（或 https）；检查系统相机权限、是否被其它程序占用 |
| 提示「识别模型不可用」 | 确认 `models/hyperlpr3/20230229/onnx/` 下 4 个 `.onnx` 存在；检查 `SPMS_PLATE_MODEL_DIR` |
| 识别提示「未检测到车牌」 | 光线/角度问题，可重拍或人工录入；把一张抓拍图放到 `models/sample.jpg` 可做回归验证 |
| 看板数字全是 0 | MySQL 未装时区表时 `__date` 会静默返回空；本项目已改为本地零点区间，若自行改回 `__date` 会复现 |
| 静态资源 404 | 开发环境由 `runserver` 托管；生产需 `collectstatic` 并配 Nginx |
| `logs/error.log` 有 Ajax 异常 | 业务异常已被兜底为 JSON，按日志里的视图名与堆栈定位 |

---

## 十三、已知限制

- 入场/结算目前是「查 → 建/改」顺序写法，未包 `transaction.atomic()` + `select_for_update()`；单收费岗足够，高并发应加事务或给 `ParkingRecord(plate_no, status='in')` 加唯一约束。
- 幂等窗口用 `LocMemCache`，多进程/多机失效，生产需换 Redis。
- 识别为单帧 CPU 推理，不做视频流跟踪，也不训练模型；强逆光、遮挡、非标准车牌靠人工确认兜底。
- 超时未出场依赖外部调度触发 `scan_overtime`，没有内置定时器。
- 导出上限 5000 行，更大数据量应改分批写或异步任务。
- 未做移动端专门适配，以 PC 收费岗为主。
- 计费未支持节假日 / 夜间差异化费率，规则表已预留扩展位。

---

## 十四、第三方组件与许可

| 组件 | 用途 | 说明 |
| --- | --- | --- |
| HyperLPR3（含 20230229 ONNX 权重） | 车牌检测与识别 | 权重来自 HyperLPR3 开源项目发布包，按其仓库许可使用；仓库内仅保留 4 个 onnx 文件 |
| Bootstrap 5.3.3 | UI 框架 | MIT |
| jQuery 3.6.0 | Ajax / DOM | MIT |
| ECharts 5.5.1 | 看板图表 | Apache-2.0 |

本仓库代码为课程作业实现，如用于其它用途请自行确认上述第三方许可与商标要求。
