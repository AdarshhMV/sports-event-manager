document.addEventListener('DOMContentLoaded', function () {
    const video = document.getElementById('scanner-video');
    const codeInput = document.getElementById('ticket_code');
    const startButton = document.getElementById('start-camera');
    const stopButton = document.getElementById('stop-camera');
    const status = document.getElementById('scanner-status');
    const form = codeInput.form;
    let stream = null;
    let detector = null;
    let scanning = false;

    function stopCamera() {
        scanning = false;
        if (stream) {
            stream.getTracks().forEach(function (track) {
                track.stop();
            });
            stream = null;
        }
        video.srcObject = null;
        video.hidden = true;
        startButton.disabled = false;
        stopButton.disabled = true;
    }

    async function scanFrame() {
        if (!scanning) {
            return;
        }
        if (video.readyState >= HTMLMediaElement.HAVE_CURRENT_DATA) {
            try {
                const codes = await detector.detect(video);
                if (codes.length && codes[0].rawValue) {
                    codeInput.value = codes[0].rawValue.trim().toUpperCase();
                    status.textContent = 'Ticket detected. Verifying…';
                    stopCamera();
                    form.requestSubmit();
                    return;
                }
            } catch (error) {
                status.textContent = 'Unable to read this QR code. Enter the code manually.';
                stopCamera();
                return;
            }
        }
        window.requestAnimationFrame(scanFrame);
    }

    startButton.addEventListener('click', async function () {
        if (!('BarcodeDetector' in window)) {
            status.textContent = 'QR camera scanning is not supported by this browser. Enter the code manually.';
            return;
        }
        if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
            status.textContent = 'Camera access is unavailable. Use HTTPS or enter the code manually.';
            return;
        }

        try {
            detector = new window.BarcodeDetector({ formats: ['qr_code'] });
            stream = await navigator.mediaDevices.getUserMedia({
                video: { facingMode: { ideal: 'environment' } },
                audio: false
            });
            video.srcObject = stream;
            video.hidden = false;
            await video.play();
            scanning = true;
            startButton.disabled = true;
            stopButton.disabled = false;
            status.textContent = 'Camera active. Point it at the ticket QR code.';
            window.requestAnimationFrame(scanFrame);
        } catch (error) {
            stopCamera();
            status.textContent = 'Camera could not be opened. Check browser permission or enter the code manually.';
        }
    });

    stopButton.addEventListener('click', stopCamera);
    window.addEventListener('pagehide', stopCamera);
});
