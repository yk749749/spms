# app01/views/account.py
"""登录 / 注销 / 图片验证码（需求 §1）。"""

import logging
import re

from django.contrib.auth import authenticate, login as auth_login, logout as auth_logout
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme

from app01.forms import LoginForm
from app01.utils.captcha import captcha_response

logger = logging.getLogger("spms")


def _safe_next(request, default="/"):
    nxt = request.GET.get("next") or request.POST.get("next") or ""
    if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return nxt
    return default


def login(request):
    if request.user.is_authenticated:
        return redirect("/")

    if request.method == "GET":
        return render(request, "login.html", {"form": LoginForm()})

    form = LoginForm(data=request.POST)
    if not form.is_valid():
        return render(request, "login.html", {"form": form}, status=200)

    session_code = request.session.get("image_code", "")
    input_code = form.cleaned_data["code"]
    if not session_code or input_code.upper() != session_code.upper():
        form.add_error("code", "验证码错误")
        return render(request, "login.html", {"form": form}, status=200)

    user = authenticate(request, username=form.cleaned_data["username"], password=form.cleaned_data["password"])
    if user is None:
        logger.warning("登录失败 username=%s ip=%s", form.cleaned_data["username"], request.META.get("REMOTE_ADDR"))
        form.add_error(None, "用户名或密码错误")
        return render(request, "login.html", {"form": form}, status=200)

    if not user.is_active:
        form.add_error(None, "该账号已被禁用，请联系管理员")
        return render(request, "login.html", {"form": form}, status=200)

    request.session.pop("image_code", None)
    auth_login(request, user)
    logger.info("登录成功 username=%s role=%s", user.username, user.role)
    return redirect(_safe_next(request))


def image_code(request):
    """验证码图片，点击即刷新（前端加时间戳参数）。"""
    return captcha_response(request)


def logout(request):
    if request.user.is_authenticated:
        logger.info("注销 username=%s", request.user.username)
    auth_logout(request)
    request.session.clear()
    return redirect(reverse("login"))
