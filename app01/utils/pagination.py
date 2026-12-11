# app01/utils/pagination.py
"""分页组件。

沿用 ems/hrms 的实现思路：深拷贝 request.GET 后改写 page 参数，
这样翻页时搜索、筛选条件不会丢（需求 §3/§7 明确要求翻页保留条件）。
模板使用 Bootstrap 5 的 pagination 结构。
"""

import copy

from django.utils.safestring import mark_safe


class Pagination:
    def __init__(self, request, queryset, page_size=10, page_param="page", plus=3):
        query_dict = copy.deepcopy(request.GET)
        query_dict._mutable = True
        self.query_dict = query_dict
        self.page_param = page_param

        page = request.GET.get(page_param, "1")
        self.page = int(page) if str(page).isdecimal() else 1
        if self.page < 1:
            self.page = 1

        self.page_size = page_size
        self.plus = plus
        self.total_count = queryset.count()

        total_page_count, div = divmod(self.total_count, page_size)
        if div:
            total_page_count += 1
        self.total_page_count = total_page_count

        if total_page_count and self.page > total_page_count:
            self.page = total_page_count

        self.start = (self.page - 1) * page_size
        self.end = self.page * page_size
        self.page_queryset = queryset[self.start:self.end]

    def _page_url(self, page_no):
        self.query_dict.setlist(self.page_param, [page_no])
        return "?" + self.query_dict.urlencode()

    def html(self, always_show=False):
        """返回 Bootstrap 5 分页 HTML（含总数与跳转）。"""
        if self.total_page_count == 0:
            return mark_safe('<div class="text-center text-muted py-3">暂无数据</div>')
        if self.total_page_count == 1 and not always_show:
            return mark_safe(
                f'<div class="text-center text-muted py-2">共 {self.total_count} 条</div>'
            )

        if self.total_page_count <= 2 * self.plus + 1:
            start_page, end_page = 1, self.total_page_count
        elif self.page <= self.plus:
            start_page, end_page = 1, 2 * self.plus + 1
        elif self.page + self.plus > self.total_page_count:
            start_page = self.total_page_count - 2 * self.plus
            end_page = self.total_page_count
        else:
            start_page, end_page = self.page - self.plus, self.page + self.plus

        parts = [
            '<nav aria-label="分页"><ul class="pagination pagination-sm justify-content-center mb-0">',
            f'<li class="page-item"><span class="page-link text-muted">共 {self.total_count} 条</span></li>',
            f'<li class="page-item{" disabled" if self.page <= 1 else ""}">'
            f'<a class="page-link" href="{self._page_url(1) if self.page > 1 else "javascript:void(0);"}">首页</a></li>',
            f'<li class="page-item{" disabled" if self.page <= 1 else ""}">'
            f'<a class="page-link" href="{self._page_url(self.page - 1) if self.page > 1 else "javascript:void(0);"}">上一页</a></li>',
        ]

        if start_page > 1:
            parts.append('<li class="page-item disabled"><span class="page-link">…</span></li>')
        for i in range(start_page, end_page + 1):
            active = " active" if i == self.page else ""
            parts.append(
                f'<li class="page-item{active}"><a class="page-link" href="{self._page_url(i)}">{i}</a></li>'
            )
        if end_page < self.total_page_count:
            parts.append('<li class="page-item disabled"><span class="page-link">…</span></li>')

        parts.append(
            f'<li class="page-item{" disabled" if self.page >= self.total_page_count else ""}">'
            f'<a class="page-link" href="{self._page_url(self.page + 1) if self.page < self.total_page_count else "javascript:void(0);"}">下一页</a></li>'
            f'<li class="page-item{" disabled" if self.page >= self.total_page_count else ""}">'
            f'<a class="page-link" href="{self._page_url(self.total_page_count) if self.page < self.total_page_count else "javascript:void(0);"}">尾页</a></li>'
        )
        parts.append("</ul></nav>")
        return mark_safe("".join(parts))
