/* app01/static/js/parking.js
 * 摄像头抓拍公共逻辑：开启 / 停止 / 抓拍 / 车牌框定位。
 * 依赖浏览器 getUserMedia，必须在 127.0.0.1 或 https 下访问。
 */

(function (window) {
    'use strict';

    let stream = null;

    async function start(video) {
        if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
            throw new Error('当前浏览器不支持摄像头，请改用 Chrome / Edge，并通过 127.0.0.1 访问');
        }
        stop(video);
        stream = await navigator.mediaDevices.getUserMedia({
            audio: false,
            video: { width: { ideal: 1280 }, height: { ideal: 720 }, facingMode: 'environment' },
        });
        video.srcObject = stream;
        await video.play();
        return stream;
    }

    function stop(video) {
        if (stream) {
            stream.getTracks().forEach(track => track.stop());
            stream = null;
        }
        if (video) {
            video.pause();
            video.srcObject = null;
        }
    }

    function capture(video, canvas) {
        if (!video || !video.videoWidth) {
            return Promise.reject(new Error('摄像头尚未就绪'));
        }
        canvas.width = video.videoWidth;
        canvas.height = video.videoHeight;
        const ctx = canvas.getContext('2d');
        ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
        return new Promise(function (resolve) {
            canvas.toBlob(blob => resolve(blob), 'image/jpeg', 0.92);
        });
    }

    function showFrame(frameEl, boxPct) {
        if (!frameEl) return;
        if (!boxPct || boxPct.length !== 4) {
            frameEl.style.display = 'none';
            return;
        }
        frameEl.style.display = 'block';
        frameEl.style.left = boxPct[0] + '%';
        frameEl.style.top = boxPct[1] + '%';
        frameEl.style.width = boxPct[2] + '%';
        frameEl.style.height = boxPct[3] + '%';
    }

    function hideFrame(frameEl) {
        if (frameEl) frameEl.style.display = 'none';
    }

    window.ParkingCamera = { start: start, stop: stop, capture: capture, showFrame: showFrame, hideFrame: hideFrame };
})(window);
