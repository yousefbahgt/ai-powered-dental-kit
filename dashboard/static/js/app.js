// Dental Kit Smart Control Center: browser side.
// Polls the local Flask API and renders the live state, events, history and camera.

const $ = (id) => document.getElementById(id);
let chart;

// ---------- helpers ---------------------------------------------------------
function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, (c) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[c]));
}

function toast(msg) {
  const t = $('toast');
  t.textContent = msg;
  t.classList.add('show');
  setTimeout(() => t.classList.remove('show'), 2600);
}

function stateText(v, tank = false) {
  if (v === null || v === undefined) return 'UNKNOWN';
  if (typeof v === 'boolean') return tank ? (v ? 'FULL' : 'NOT FULL') : (v ? 'ON' : 'OFF');
  return String(v).toUpperCase();
}

function setTag(id, v, tank = false) {
  const e = $(id);
  if (!e) return;
  e.textContent = stateText(v, tank);
  e.className = 'tag ' + (v === true ? 'good' : v === false ? 'bad' : '');
}

async function api(url, opts = {}) {
  const r = await fetch(url, { headers: { 'Content-Type': 'application/json' }, ...opts });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.error || 'Request failed');
  return d;
}

// ---------- live status -----------------------------------------------------
function updateStatus(s) {
  const online = s.connected;
  $('controllerState').textContent = online ? 'CONNECTED' : 'OFFLINE';
  $('controllerState').style.color = online ? 'var(--green)' : 'var(--red)';
  $('connectionPill').className = 'connection-pill ' + (online ? '' : 'offline');
  $('connectionPill').innerHTML = '<i></i><span>' + (online ? 'USB Connected' : 'Disconnected') + '</span>';
  $('lastSeen').textContent = s.last_seen ? 'Last telemetry: ' + s.last_seen : 'No telemetry received';
  $('serialHint').textContent = s.port
    ? 'Connected on ' + s.port + (s.telemetry_fresh ? '' : ' (waiting for telemetry)')
    : 'Select the Arduino COM port and connect at 9600 baud.';

  for (const [key, small, large, tag, fill] of [
    ['water_tank', 'waterTank', 'waterTankLarge', 'waterTankTag', 'waterFill'],
    ['waste_tank', 'wasteTank', 'wasteTankLarge', 'wasteTankTag', 'wasteFill'],
  ]) {
    $(small).textContent = stateText(s[key], true);
    $(large).textContent = stateText(s[key], true);
    setTag(tag, s[key], true);
    $(fill).style.height = s[key] === true ? '90%' : s[key] === false ? '8%' : '0%';
  }

  const outputs = ['water_pump', 'air_pump', 'suction', 'curing_led'];
  $('activeOutputs').textContent = outputs.filter((k) => s[k] === true).length;
  setTag('waterPumpState', s.water_pump);
  setTag('airPumpState', s.air_pump);
  setTag('suctionState', s.suction);
  setTag('ledState', s.curing_led);

  $('comboState').textContent =
    s.water_pump === true && s.air_pump === true ? 'ON'
      : s.water_pump === false && s.air_pump === false ? 'OFF' : 'MIXED';

  const pwm = s.drill_pwm;
  $('drillState').textContent = pwm == null ? 'UNKNOWN' : (Number(pwm) > 0 ? 'RUNNING' : 'STOPPED');
  if (document.activeElement !== $('drillSlider')) {
    $('pwmValue').textContent = pwm ?? '--';
    if (pwm != null) $('drillSlider').value = pwm;
  }
  $('pedalState').textContent = 'Foot pedal: ' + stateText(s.foot_pedal);
}

async function poll() {
  try { updateStatus(await api('/api/status')); } catch (e) { /* server restarting */ }
}

// ---------- serial ----------------------------------------------------------
async function loadPorts() {
  try {
    const ports = await api('/api/ports');
    $('portSelect').innerHTML = '<option value="">Select COM port</option>' + ports.map((p) =>
      `<option value="${escapeHtml(p.device)}">${escapeHtml(p.device)} - ${escapeHtml(p.description || 'Serial device')}</option>`).join('');
  } catch (e) { toast(e.message); }
}

async function connect() {
  try {
    const port = $('portSelect').value;
    if (!port) throw new Error('Select the Arduino COM port');
    await api('/api/connect', { method: 'POST', body: JSON.stringify({ port }) });
    toast('Arduino connected');
    poll();
  } catch (e) { toast(e.message); }
}

async function sendCommand(command) {
  try {
    await api('/api/command', { method: 'POST', body: JSON.stringify({ command }) });
    toast('Command sent: ' + command);
  } catch (e) { toast(e.message); }
}

function setDrill() { sendCommand('D:' + Number($('drillSlider').value)); }

// ---------- events and history ---------------------------------------------
async function loadEvents() {
  try {
    const rows = await api('/api/events');
    $('eventsBody').innerHTML = rows.length
      ? rows.map((x) => `<tr><td>${escapeHtml(x.timestamp)}</td><td>${escapeHtml(x.level)}</td>` +
          `<td>${escapeHtml(x.title)}</td><td>${escapeHtml(x.details)}</td></tr>`).join('')
      : '<tr><td colspan="4">No events yet</td></tr>';
  } catch (e) { /* ignore */ }
}

async function loadHistory() {
  try {
    const rows = await api('/api/history');
    $('historyBody').innerHTML = rows.length
      ? rows.slice(-12).reverse().map((x) => `<tr><td>${escapeHtml(x.timestamp)}</td>` +
          `<td>${stateText(x.water_tank, true)}</td><td>${stateText(x.waste_tank, true)}</td>` +
          `<td>${stateText(x.water_pump)}</td><td>${stateText(x.suction)}</td>` +
          `<td>${escapeHtml(x.drill_pwm ?? '--')}</td></tr>`).join('')
      : '<tr><td colspan="6">Waiting for telemetry</td></tr>';
    drawChart(rows);
  } catch (e) { /* ignore */ }
}

function drawChart(rows) {
  if (!window.Chart) return; // Chart.js comes from a CDN; the table still works offline
  const labels = rows.map((x) => x.timestamp.slice(11));
  const values = rows.map((x) => Number(x.drill_pwm) || 0);
  if (chart) {
    chart.data.labels = labels;
    chart.data.datasets[0].data = values;
    chart.update('none');
    return;
  }
  chart = new Chart($('historyChart'), {
    type: 'line',
    data: { labels, datasets: [{ label: 'Drill PWM', data: values, borderColor: '#45c5d9', backgroundColor: '#45c5d922', fill: true, tension: 0.3 }] },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { labels: { color: '#a9bdd2' } } },
      scales: {
        x: { ticks: { color: '#8298b1', maxTicksLimit: 8 }, grid: { color: '#23344b' } },
        y: { min: 0, max: 255, ticks: { color: '#8298b1' }, grid: { color: '#23344b' } },
      },
    },
  });
}

// ---------- camera ----------------------------------------------------------
async function detectCameras() {
  try {
    toast('Scanning cameras...');
    const d = await api('/api/camera/detect');
    if (!d.cameras.length) {
      $('cameraSelect').innerHTML = '<option value="0">No camera found</option>';
      toast('No camera found. Check the USB cable.');
      return;
    }
    // With two or more cameras, index 0 is usually the built-in webcam.
    const preferred = d.cameras.length > 1 ? d.cameras[d.cameras.length - 1] : d.cameras[0];
    $('cameraSelect').innerHTML = d.cameras.map((i) =>
      `<option value="${i}" ${i === preferred ? 'selected' : ''}>Camera ${i}${i === preferred ? ' - preferred USB candidate' : ''}</option>`).join('');
    toast(`Found ${d.cameras.length} camera(s)`);
  } catch (e) { toast(e.message); }
}

async function cameraAction(action) {
  try {
    const body = action === 'open' ? JSON.stringify({ index: Number($('cameraSelect').value) }) : undefined;
    await api('/api/camera/' + action, { method: 'POST', body });
    const open = action === 'open';
    $('cameraFeed').hidden = !open;
    $('cameraPlaceholder').hidden = open;
    if (open) cameraLoop(); else $('cameraFeed').src = '';
    toast(open ? 'Camera opened' : 'Camera closed');
  } catch (e) { toast(e.message); }
}

function cameraLoop() {
  if ($('cameraFeed').hidden) return;
  $('cameraFeed').src = '/api/camera/frame?t=' + Date.now();
  setTimeout(cameraLoop, 250);
}

// ---------- start -----------------------------------------------------------
$('drillSlider').addEventListener('input', (e) => { $('pwmValue').textContent = e.target.value; });
$('connectBtn').addEventListener('click', connect);
$('refreshPorts').addEventListener('click', loadPorts);
$('detectCameras').addEventListener('click', detectCameras);

setInterval(() => { $('clock').textContent = new Date().toLocaleTimeString(); }, 1000);
setInterval(poll, 1000);
setInterval(loadEvents, 5000);
setInterval(loadHistory, 5000);

loadPorts();
poll();
loadEvents();
loadHistory();
