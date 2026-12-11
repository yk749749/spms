# app01/utils/decorators.py
"""权限装饰器：管理员专用页面 / 接口。"""

import functools

from django.shortcuts import redirect

from app01.utils.ajax import fail


def admin_required(view_func):
    """管理员才能访问；收费员访问接口时返回业务错误，页面则跳回首页。"""

    @functools.wraps(view_func)
    def wrapper(request, *args, **kwargs):
        user = getattr(request, "user", None)
        if user is None or not user.is_authenticated:
            return redirect("/login/")
        if not user.is_admin_role:
            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                return fail("仅管理员可执行该操作")
            return redirect("/")
        return view_func(request, *args, **kwargs)

    return wrapper
