const timerEl = document.getElementById('timer');
const btn = document.getElementById('finish-btn');
const start = Date.now();

function getCookie(name) {
  const value = `; ${document.cookie}`;
  const parts = value.split(`; ${name}=`);
  if (parts.length === 2) return parts.pop().split(';').shift();
  return '';
}

function fmt(sec) {
  const num = Number(sec);
  if (!Number.isFinite(num) || num < 0) return '00:00';
  const totalSec = Math.floor(num);
  const m = String(Math.floor(totalSec / 60)).padStart(2, '0');
  const s = String(totalSec % 60).padStart(2, '0');
  return `${m}:${s}`;
}

function updateTimer() {
  if (!timerEl) return;
  timerEl.textContent = fmt((Date.now() - start) / 1000);
}

updateTimer();
const interval = setInterval(updateTimer, 500);

if (btn) {
  btn.addEventListener('click', async () => {
    clearInterval(interval);
    btn.disabled = true;

    const fallbackSec = (Date.now() - start) / 1000;
    let finalSec = fallbackSec;

    try {
      const csrftoken = getCookie('csrftoken');
      const resp = await fetch(btn.dataset.finishUrl, {
        method: 'POST',
        headers: {
          'X-Requested-With': 'XMLHttpRequest',
          ...(csrftoken ? { 'X-CSRFToken': csrftoken } : {}),
        },
      });
      if (resp.ok) {
        const data = await resp.json();
        const serverSec = Number(data.seconds);
        if (Number.isFinite(serverSec) && serverSec >= 0) {
          finalSec = serverSec;
        }
      }
    } catch (e) {
      finalSec = fallbackSec;
    }

    const finalTimeEl = document.getElementById('final-time');
    if (finalTimeEl) {
      finalTimeEl.textContent = fmt(finalSec);
    }

    document.getElementById('text-block')?.classList.add('d-none');
    document.getElementById('done-block')?.classList.remove('d-none');
    btn.classList.add('d-none');
  });
}