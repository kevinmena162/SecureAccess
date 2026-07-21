/* SecureAccess — app.js */

// ── Flash messages auto-dismiss ──
document.addEventListener('DOMContentLoaded', () => {
  const alerts = document.querySelectorAll('.alert-secure[data-auto-dismiss]');
  alerts.forEach(a => setTimeout(() => a.style.display = 'none', 4000));
});

// ── QR Scanner con jsQR ──
let scannerActive = false;
let videoStream = null;
let scanCanvas, scanCtx, scanVideo;

function startScanner() {
  scanVideo = document.getElementById('scanner-video');
  scanCanvas = document.getElementById('scanner-canvas');
  if (!scanVideo || !scanCanvas) return;
  scanCtx = scanCanvas.getContext('2d');

  // Validar si la librería de escaneo jsQR está cargada
  if (typeof jsQR === 'undefined') {
    showScanResult(false, 'Error: No se pudo cargar la librería de escaneo jsQR. Revisa tu conexión a internet.');
    return;
  }

  // Validar restricciones de seguridad del navegador (HTTPS / Localhost)
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    showScanResult(false, 'Error de Seguridad: El navegador bloquea la cámara en sitios no seguros (HTTP). Accede desde "http://localhost:5000" o configura un certificado HTTPS.');
    return;
  }

  // Intentar abrir cámara trasera (environment). Si falla, usar cualquier cámara disponible (como la de laptop)
  navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' } })
    .catch(() => {
      // Fallback para laptops, desktops o si no hay cámara trasera dedicada
      return navigator.mediaDevices.getUserMedia({ video: true });
    })
    .then(stream => {
      videoStream = stream;
      scanVideo.srcObject = stream;
      scanVideo.setAttribute('playsinline', 'true');
      scanVideo.setAttribute('autoplay', 'true');
      scanVideo.setAttribute('muted', 'true');
      scanVideo.play();
      scannerActive = true;
      requestAnimationFrame(scanFrame);
      document.getElementById('btn-start-scan').style.display = 'none';
      document.getElementById('btn-stop-scan').style.display = 'inline-flex';
    })
    .catch(err => {
      showScanResult(false, 'No se pudo acceder a la cámara: ' + err.message);
    });
}

function stopScanner() {
  scannerActive = false;
  if (videoStream) {
    videoStream.getTracks().forEach(t => t.stop());
    videoStream = null;
  }
  if (scanVideo) scanVideo.srcObject = null;
  document.getElementById('btn-start-scan').style.display = 'inline-flex';
  document.getElementById('btn-stop-scan').style.display = 'none';
}

function scanFrame() {
  if (!scannerActive) return;
  if (scanVideo && scanVideo.readyState === scanVideo.HAVE_ENOUGH_DATA) {
    scanCanvas.width  = scanVideo.videoWidth;
    scanCanvas.height = scanVideo.videoHeight;
    scanCtx.drawImage(scanVideo, 0, 0);
    const imageData = scanCtx.getImageData(0, 0, scanCanvas.width, scanCanvas.height);
    const code = jsQR(imageData.data, imageData.width, imageData.height, {
      inversionAttempts: 'dontInvert'
    });
    if (code) {
      stopScanner();
      registerAttendance(code.data);
      return;
    }
  }
  requestAnimationFrame(scanFrame);
}

function registerAttendance(token) {
  const location = document.getElementById('scan-location')?.value || 'Principal';
  const resultDiv = document.getElementById('scan-result');
  resultDiv.style.display = 'block';
  resultDiv.className = 'card-secure';
  resultDiv.innerHTML = '<p style="color:var(--text-muted)">⏳ Procesando...</p>';

  fetch('/qr/register-attendance', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-CSRFToken': document.querySelector('meta[name="csrf-token"]')?.content || ''
    },
    body: JSON.stringify({ token, location })
  })
  .then(r => r.json())
  .then(data => {
    showScanResult(data.success, data.message, data);
    if (data.success) {
      setTimeout(startScanner, 3000);
    }
  })
  .catch(() => showScanResult(false, 'Error de conexión con el servidor.'));
}

function showScanResult(success, message, data = {}) {
  const div = document.getElementById('scan-result');
  if (!div) return;
  div.style.display = 'block';
  div.className = success ? 'scan-result result-success' : 'scan-result result-error';
  let html = `<div style="font-size:1.5rem;margin-bottom:.5rem">${success ? '✅' : '❌'}</div>
              <div style="font-weight:600">${message}</div>`;
  if (success && data.user_name) {
    html += `<div style="margin-top:.5rem;font-size:.85rem;color:var(--text-muted)">
               👤 ${data.user_name} · 🎓 ${data.student_id}<br>
               🕐 ${data.timestamp}
             </div>`;
  }
  div.innerHTML = html;
}

// ── Confirm delete ──
document.addEventListener('click', e => {
  const btn = e.target.closest('[data-confirm]');
  if (btn) {
    const msg = btn.dataset.confirm || '¿Estás seguro?';
    if (!confirm(msg)) e.preventDefault();
  }
});

// ── Expose functions ──
window.startScanner = startScanner;
window.stopScanner  = stopScanner;
