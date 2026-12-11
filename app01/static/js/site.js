/* app01/static/js/site.js
 * 公共工具：CSRF、Ajax 封装、消息提示、通用弹窗、确认框。
 * 约定：后端统一返回 {status, data, error, errors}，这里统一处理。
 */

(function (window) {
    'use strict';

    function getCookie(name) {
        const value = `; ${document.cookie}`;
        const parts = value.split(`; ${name}=`);
        if (parts.length === 2) return decodeURIComponent(parts.pop().split(';').shift());
        return '';
    }

    function csrfToken() {
        const meta = document.querySelector('meta[name="csrf-token"]');
        return (meta && meta.content) || getCookie('csrftoken');
    }

    function toast(message, type) {
        let stack = document.getElementById('toastStack');
        if (!stack) {
            stack = document.createElement('div');
            stack.id = 'toastStack';
            stack.className = 'toast-stack';
            document.body.appendChild(stack);
        }
        const item = document.createElement('div');
        item.className = 'toast-item' + (type ? ' ' + type : '');
        item.textContent = message;
        stack.appendChild(item);
        setTimeout(function () {
            item.style.opacity = '0';
            item.style.transition = 'opacity .25s';
            setTimeout(() => item.remove(), 260);
        }, 3200);
    }

    async function request(url, options) {
        options = options || {};
        const headers = Object.assign({
            'X-Requested-With': 'XMLHttpRequest',
            'X-CSRFToken': csrfToken(),
        }, options.headers || {});

        let body = options.body;
        if (body && !(body instanceof FormData) && typeof body === 'object') {
            headers['Content-Type'] = 'application/json';
            body = JSON.stringify(body);
        }

        const response = await fetch(url, {
            method: options.method || 'GET',
            headers: headers,
            body: body,
            credentials: 'same-origin',
        });

        if (response.status === 0 || !response.ok) {
            return { status: false, error: `请求失败（HTTP ${response.status}）`, errors: {} };
        }
        try {
            return await response.json();
        } catch (e) {
            return { status: false, error: '返回内容不是合法 JSON', errors: {} };
        }
    }

    function showErrors(form, errors) {
        if (!form || !errors) return;
        form.querySelectorAll('.is-invalid').forEach(el => el.classList.remove('is-invalid'));
        form.querySelectorAll('.field-error').forEach(el => el.remove());

        Object.keys(errors).forEach(function (field) {
            const messages = errors[field] || [];
            let input = form.querySelector(`[name="${field}"]`);
            if (!input) {
                // 非字段错误（__all__）显示在表单顶部
                const box = form.querySelector('.form-alert') || form;
                const div = document.createElement('div');
                div.className = 'alert alert-danger py-2 field-error';
                div.textContent = messages.join('；');
                box.insertBefore(div, box.firstChild);
                return;
            }
            input.classList.add('is-invalid');
            const hint = document.createElement('div');
            hint.className = 'invalid-hint field-error';
            hint.textContent = messages.join('；');
            input.parentNode.appendChild(hint);
        });
    }

    function openFormModal(options) {
        const modalEl = document.getElementById('formModal');
        if (!modalEl) return;
        const modal = bootstrap.Modal.getOrCreateInstance(modalEl);
        const body = document.getElementById('formModalBody');
        const submitBtn = document.getElementById('formModalSubmit');

        document.getElementById('formModalTitle').textContent = options.title || '表单';
        body.innerHTML = options.html || '<div class="text-center text-muted py-4">加载中…</div>';
        submitBtn.style.display = options.hideSubmit ? 'none' : '';
        modal.show();
        if (options.afterRender) options.afterRender(body);

        // innerHTML 插入的 <script> 不会自动执行，这里手动重放一遍，
        // 保证弹窗表单里的“车牌实时校验”等页面级脚本生效。
        body.querySelectorAll('script').forEach(function (oldScript) {
            const script = document.createElement('script');
            Array.from(oldScript.attributes).forEach(attr => script.setAttribute(attr.name, attr.value));
            script.textContent = oldScript.textContent;
            oldScript.parentNode.replaceChild(script, oldScript);
        });
    }

    function closeFormModal() {
        const modalEl = document.getElementById('formModal');
        const modal = bootstrap.Modal.getInstance(modalEl);
        if (modal) modal.hide();
    }

    function confirmAction(message, onConfirm) {
        const modalEl = document.getElementById('confirmModal');
        if (!modalEl) {
            if (window.confirm(message)) onConfirm();
            return;
        }
        document.getElementById('confirmModalBody').textContent = message;
        const modal = bootstrap.Modal.getOrCreateInstance(modalEl);
        const okBtn = document.getElementById('confirmModalOk');
        const handler = function () {
            okBtn.removeEventListener('click', handler);
            modal.hide();
            onConfirm();
        };
        okBtn.addEventListener('click', handler);
        modal.show();
    }

    // 顶栏时钟
    function tickClock() {
        const el = document.getElementById('topClock');
        if (!el) return;
        const now = new Date();
        const pad = n => String(n).padStart(2, '0');
        el.textContent = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())} ${pad(now.getHours())}:${pad(now.getMinutes())}:${pad(now.getSeconds())}`;
    }
    tickClock();
    setInterval(tickClock, 1000);

    window.SPMS = {
        csrfToken: csrfToken,
        request: request,
        toast: toast,
        showErrors: showErrors,
        openFormModal: openFormModal,
        closeFormModal: closeFormModal,
        confirm: confirmAction,
    };
})(window);
