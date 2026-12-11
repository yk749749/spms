# app01/middleware/ajax.py
"""Ajax 异常兜底中间件。

Django 默认在视图抛异常时返回 500 HTML；需求 §五.4 明确禁止前端拿到 500。
这里只拦截“接口请求”（Ajax 头 / Accept: application/json / /api 前缀），
转成统一 JSON；普通页面请求仍然交给 Django 的 500 页面处理。
"""

import logging

from django.http import JsonResponse

logger = logging.getLogger("spms")


class AjaxExceptionMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_exception(self, request, exception):
        is_api = (
            request.headers.get("X-Requested-With") == "XMLHttpRequest"
            or "application/json" in (request.headers.get("Accept") or "")
            or "/api/" in request.path
        )
        if not is_api:
            return None
        logger.exception("接口异常 %s %s", request.method, request.path)
        return JsonResponse(
            {
                "status": False,
                "data": None,
                "error": "系统处理异常，请稍后重试",
                "errors": {},
            },
            status=200,
        )
