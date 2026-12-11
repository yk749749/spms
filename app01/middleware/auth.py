# app01/middleware/auth.py
"""登录拦截中间件。

白名单：登录页、验证码、静态文件、媒体文件、Django 后台（后台自己会拦）。
其余页面未登录一律 302 到 /login/?next=...；Ajax 请求则返回 status=false，
由前端提示“登录已失效”，避免把登录页 HTML 塞进弹窗里。
"""

from django.http import JsonResponse
from django.shortcuts import redirect

WHITE_LIST = ("/login/", "/captcha/", "/admin/")
WHITE_PREFIX = ("/static/", "/media/", "/favicon.ico")


class AuthMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path
        user = getattr(request, "user", None)
        is_public = path in WHITE_LIST or path.startswith(WHITE_PREFIX)

        if not is_public and (user is None or not user.is_authenticated):
            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                return JsonResponse(
                    {"status": False, "data": None, "error": "登录已失效，请重新登录", "errors": {}},
                    status=200,
                )
            return redirect(f"/login/?next={path}")

        return self.get_response(request)
