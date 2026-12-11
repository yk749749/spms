# app01/utils/ajax.py
"""Ajax 响应与视图装饰器（需求 §五.1/2/4）。

统一返回结构：
    {"status": true,  "data": {...}, "error": null, "errors": {}}
    {"status": false, "data": null,  "error": "提示", "errors": {"字段": ["消息"]}}
所有业务错误一律 HTTP 200 + status=false，前端永远不会看到 500 页面。
"""

import functools
import logging
import traceback

from django.http import JsonResponse

logger = logging.getLogger("spms")


def ok(data=None, **extra):
    payload = {"status": True, "data": data, "error": None, "errors": {}}
    payload.update(extra)
    return JsonResponse(payload, json_dumps_params={"ensure_ascii": False}, status=200)


def fail(error="操作失败", errors=None, data=None, **extra):
    payload = {"status": False, "data": data, "error": error, "errors": errors or {}}
    payload.update(extra)
    return JsonResponse(payload, json_dumps_params={"ensure_ascii": False}, status=200)


def form_errors(form):
    """把 ModelForm.errors 转成 {字段: [消息]}，前端逐字段回显。"""
    return {field: [str(msg) for msg in messages] for field, messages in form.errors.items()}


def ajax_view(view_func):
    """包装 Ajax 视图：捕获异常并按统一格式返回，避免 500。

    - 只在「Ajax / 接口」场景使用；
    - 异常写入 error.log，前端只拿到一句通用提示，不暴露堆栈。
    """

    @functools.wraps(view_func)
    def wrapper(request, *args, **kwargs):
        try:
            return view_func(request, *args, **kwargs)
        except Exception as exc:  # noqa: BLE001 - 兜底，必须转成业务错误
            logger.error("Ajax 视图异常 %s: %s\n%s", view_func.__name__, exc, traceback.format_exc())
            return fail("系统处理异常，请稍后重试或联系管理员")

    return wrapper


def is_ajax(request):
    """判断是否 Ajax 请求（兼容 jQuery / fetch 两种调用方式）。"""
    return (
        request.headers.get("X-Requested-With") == "XMLHttpRequest"
        or "application/json" in (request.headers.get("Accept") or "")
    )
