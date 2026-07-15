// =============================================================
// app.js — FedZTA 2D Animated Network Dashboard
// =============================================================

const API_BASE        = 'http://localhost:8000';
const NUM_AGENTS      = 20;
const DEMO_MODE       = false;  // LIVE MODE — talking to FastAPI server on localhost:8000

// State
let isAttackMode      = false;
let threatsBlocked    = 0;
let packetsScanned    = 0;
let animFrame;

// ── Canvas Setup ───────────────────────────────────────────────
const netCanvas  = document.getElementById('networkCanvas');
const netCtx     = netCanvas.getContext('2d');
const bgCanvas   = document.getElementById('bgCanvas');
const bgCtx      = bgCanvas.getContext('2d');

function resizeCanvases() {
  netCanvas.width  = netCanvas.offsetWidth;
  netCanvas.height = netCanvas.offsetHeight;
  bgCanvas.width   = window.innerWidth;
  bgCanvas.height  = window.innerHeight;
}
window.addEventListener('resize', () => { resizeCanvases(); buildAgents(); });
resizeCanvases();

// ── Agent & Server Structures ──────────────────────────────────
let serverPos;
let agents = [];
let particles = [];
let bgStars = [];

function buildAgents() {
  const W = netCanvas.width, H = netCanvas.height;
  serverPos = { x: W / 2, y: H / 2 };
  agents = [];

  const groups = [
    { count: 8,  radius: Math.min(W, H) * 0.32, color: '#00f2fe', label: 'Group A (Fast)' },
    { count: 7,  radius: Math.min(W, H) * 0.21, color: '#a78bfa', label: 'Group B (Medium)' },
    { count: 5,  radius: Math.min(W, H) * 0.42, color: '#34d399', label: 'Group C (Slow)' },
  ];

  let id = 0;
  groups.forEach((g, gi) => {
    for (let i = 0; i < g.count; i++) {
      const angle = (i / g.count) * Math.PI * 2 + gi * 0.3;
      agents.push({
        id, gi,
        x: serverPos.x + Math.cos(angle) * g.radius,
        y: serverPos.y + Math.sin(angle) * g.radius,
        color: g.color,
        radius: 7,
        angle,
        orbitRadius: g.radius,
        orbitSpeed: (0.0002 + Math.random() * 0.0001) * (gi === 1 ? -1 : 1),
        orbitOffset: angle,
        pulsePhase: Math.random() * Math.PI * 2,
        lastSent: 0,
        sendInterval: 1500 + gi * 800 + Math.random() * 1000,
        active: true,
      });
      id++;
    }
  });

  // Background star field
  bgStars = Array.from({ length: 120 }, () => ({
    x: Math.random() * bgCanvas.width,
    y: Math.random() * bgCanvas.height,
    r: Math.random() * 1.2,
    a: Math.random(),
    speed: 0.001 + Math.random() * 0.002,
  }));
}

// ── Particle System ────────────────────────────────────────────
function spawnParticle(agent) {
  const isAttack = isAttackMode && Math.random() < 0.3;
  particles.push({
    x: agent.x, y: agent.y,
    tx: serverPos.x, ty: serverPos.y,
    progress: 0,
    speed: 0.006 + Math.random() * 0.004,
    color: isAttack ? '#ff0844' : agent.color,
    size: isAttack ? 4 : 3,
    trail: [],
    isAttack,
  });
}

function updateParticles() {
  const dead = [];
  particles.forEach((p, i) => {
    p.trail.push({ x: p.x, y: p.y });
    if (p.trail.length > 14) p.trail.shift();

    p.progress = Math.min(1, p.progress + p.speed);
    p.x = lerp(p.trail[0]?.x ?? p.x, p.tx, p.progress);
    p.y = lerp(p.trail[0]?.y ?? p.y, p.ty, p.progress);

    if (p.progress >= 1) {
      dead.push(i);
      packetsScanned++;
      document.getElementById('statScanned').textContent = packetsScanned.toLocaleString();
      if (isAttackMode) {
        netCtx.beginPath();
        netCtx.arc(p.tx, p.ty, 20, 0, Math.PI * 2);
        netCtx.fillStyle = 'rgba(255,8,68,0.25)';
        netCtx.fill();
      }
    }
  });
  dead.reverse().forEach(i => particles.splice(i, 1));
}

function drawParticles() {
  particles.forEach(p => {
    // Trail
    for (let t = 0; t < p.trail.length; t++) {
      const alpha = (t / p.trail.length) * 0.4;
      netCtx.beginPath();
      netCtx.arc(p.trail[t].x, p.trail[t].y, p.size * 0.5, 0, Math.PI * 2);
      netCtx.fillStyle = p.color + Math.floor(alpha * 255).toString(16).padStart(2,'0');
      netCtx.fill();
    }
    // Head
    netCtx.beginPath();
    netCtx.arc(p.x, p.y, p.size, 0, Math.PI * 2);
    netCtx.fillStyle = p.color;
    netCtx.shadowColor = p.color;
    netCtx.shadowBlur = 12;
    netCtx.fill();
    netCtx.shadowBlur = 0;
  });
}

// ── Draw Background Stars ──────────────────────────────────────
function drawBackground(t) {
  bgCtx.clearRect(0, 0, bgCanvas.width, bgCanvas.height);
  bgStars.forEach(s => {
    s.a = 0.3 + 0.4 * Math.sin(t * s.speed * 1000);
    bgCtx.beginPath();
    bgCtx.arc(s.x, s.y, s.r, 0, Math.PI * 2);
    bgCtx.fillStyle = `rgba(100,160,255,${s.a})`;
    bgCtx.fill();
  });
}

// ── Draw Network ───────────────────────────────────────────────
function drawNetwork(t) {
  const W = netCanvas.width, H = netCanvas.height;
  netCtx.clearRect(0, 0, W, H);

  // Orbit rings
  const rings = [
    { r: Math.min(W, H) * 0.32, color: '#00f2fe' },
    { r: Math.min(W, H) * 0.21, color: '#a78bfa' },
    { r: Math.min(W, H) * 0.42, color: '#34d399' },
  ];
  rings.forEach(ring => {
    netCtx.beginPath();
    netCtx.arc(serverPos.x, serverPos.y, ring.r, 0, Math.PI * 2);
    netCtx.strokeStyle = ring.color + '18';
    netCtx.lineWidth = 1;
    netCtx.stroke();
  });

  // Connection lines
  agents.forEach(agent => {
    netCtx.beginPath();
    netCtx.moveTo(agent.x, agent.y);
    netCtx.lineTo(serverPos.x, serverPos.y);
    netCtx.strokeStyle = isAttackMode ? 'rgba(255,8,68,0.08)' : agent.color + '14';
    netCtx.lineWidth = 1;
    netCtx.stroke();
  });

  // Update & draw agents
  agents.forEach(agent => {
    // Orbit
    agent.orbitOffset += agent.orbitSpeed;
    agent.x = serverPos.x + Math.cos(agent.orbitOffset) * agent.orbitRadius;
    agent.y = serverPos.y + Math.sin(agent.orbitOffset) * agent.orbitRadius;

    // Spawn particles periodically
    if (t - agent.lastSent > agent.sendInterval) {
      spawnParticle(agent);
      agent.lastSent = t;
    }

    const pulse = 0.7 + 0.3 * Math.sin(t * 0.003 + agent.pulsePhase);

    // Glow
    const grad = netCtx.createRadialGradient(agent.x, agent.y, 0, agent.x, agent.y, 18);
    grad.addColorStop(0, agent.color + '44');
    grad.addColorStop(1, 'transparent');
    netCtx.beginPath();
    netCtx.arc(agent.x, agent.y, 18 * pulse, 0, Math.PI * 2);
    netCtx.fillStyle = grad; netCtx.fill();

    // Agent dot
    netCtx.beginPath();
    netCtx.arc(agent.x, agent.y, agent.radius, 0, Math.PI * 2);
    netCtx.fillStyle = isAttackMode ? '#ff0844' : agent.color;
    netCtx.shadowColor = isAttackMode ? '#ff0844' : agent.color;
    netCtx.shadowBlur = 12 * pulse;
    netCtx.fill();

    // Agent ID label
    netCtx.shadowBlur = 0;
    netCtx.fillStyle = isAttackMode ? '#fca5a5' : '#e2e8f0';
    netCtx.font = '8px JetBrains Mono';
    netCtx.textAlign = 'center';
    netCtx.fillText(`A${agent.id}`, agent.x, agent.y + 19);
  });

  // Central Parameter Server
  const sPulse = 0.8 + 0.2 * Math.sin(t * 0.002);
  const sColor = isAttackMode ? '#ff0844' : '#00f2fe';

  const sGrad = netCtx.createRadialGradient(serverPos.x, serverPos.y, 0, serverPos.x, serverPos.y, 40 * sPulse);
  sGrad.addColorStop(0, sColor + '55');
  sGrad.addColorStop(1, 'transparent');
  netCtx.beginPath();
  netCtx.arc(serverPos.x, serverPos.y, 40 * sPulse, 0, Math.PI * 2);
  netCtx.fillStyle = sGrad; netCtx.fill();

  // Server hexagon
  drawHex(netCtx, serverPos.x, serverPos.y, 22, sColor);

  netCtx.fillStyle = sColor;
  netCtx.font = 'bold 9px JetBrains Mono';
  netCtx.textAlign = 'center';
  netCtx.fillText('PS', serverPos.x, serverPos.y + 2);
  netCtx.font = '8px Inter';
  netCtx.fillStyle = '#64748b';
  netCtx.fillText('Param Server', serverPos.x, serverPos.y + 35);

  // Attack cross overlay on server
  if (isAttackMode) {
    netCtx.strokeStyle = '#ff0844';
    netCtx.lineWidth = 2.5;
    netCtx.beginPath();
    netCtx.moveTo(serverPos.x - 14, serverPos.y - 14);
    netCtx.lineTo(serverPos.x + 14, serverPos.y + 14);
    netCtx.moveTo(serverPos.x + 14, serverPos.y - 14);
    netCtx.lineTo(serverPos.x - 14, serverPos.y + 14);
    netCtx.stroke();
  }
}

function drawHex(ctx, x, y, r, color) {
  ctx.beginPath();
  for (let i = 0; i < 6; i++) {
    const a = (Math.PI / 3) * i - Math.PI / 6;
    i === 0 ? ctx.moveTo(x + r * Math.cos(a), y + r * Math.sin(a))
             : ctx.lineTo(x + r * Math.cos(a), y + r * Math.sin(a));
  }
  ctx.closePath();
  ctx.strokeStyle = color;
  ctx.lineWidth = 2;
  ctx.shadowColor = color;
  ctx.shadowBlur = 16;
  ctx.stroke();
  ctx.shadowBlur = 0;
  ctx.fillStyle = color + '22';
  ctx.fill();
}

// ── Main Loop ──────────────────────────────────────────────────
let lastLog = 0;
function loop(t) {
  animFrame = requestAnimationFrame(loop);
  drawBackground(t);
  drawNetwork(t);
  updateParticles();
  drawParticles();

  // Auto log entries
  if (t - lastLog > 1200) {
    const agents_sample = ['Agent 4','Agent 11','Agent 2','Agent 17','Agent 8'];
    const events = ['→ WADI scan complete','→ FL round weight sent','→ Trust score verified','→ Heartbeat OK'];
    const a = agents_sample[Math.floor(Math.random() * agents_sample.length)];
    const e = events[Math.floor(Math.random() * events.length)];
    pushLog(`[${timestamp()}] ${a} ${e}`, isAttackMode ? 'warn' : 'ok');
    lastLog = t;
  }
}

// ── Logger ─────────────────────────────────────────────────────
function pushLog(msg, type = 'ok') {
  const el = document.getElementById('logScroll');
  const div = document.createElement('div');
  div.className = `log-entry log-${type}`;
  div.textContent = msg;
  el.appendChild(div);
  el.scrollTop = el.scrollHeight;
  if (el.children.length > 80) el.removeChild(el.firstChild);
}

function timestamp() {
  return new Date().toISOString().slice(11, 19);
}

// ── Slider Labels ──────────────────────────────────────────────
document.getElementById('sl-pressure').addEventListener('input', e => {
  const v = parseInt(e.target.value);
  document.getElementById('val-pressure').textContent = `${v} PSI`;
  e.target.className = (v > 150 || v < 10) ? 'danger' : '';
});
document.getElementById('sl-flow').addEventListener('input', e => {
  const v = parseInt(e.target.value);
  document.getElementById('val-flow').textContent = `${v} L/s`;
  e.target.className = (v < 5 || v > 150) ? 'danger' : '';
});
document.getElementById('sl-network').addEventListener('input', e => {
  const v = parseInt(e.target.value);
  document.getElementById('val-network').textContent = `${v} Mbps`;
  e.target.className = (v < 10 || v > 800) ? 'danger' : '';
});
document.getElementById('sl-valve').addEventListener('input', e => {
  document.getElementById('val-valve').textContent = parseFloat(e.target.value) > 0.5 ? 'OPEN' : 'CLOSED';
});

// ── API Call ───────────────────────────────────────────────────
async function sendToModel() {
  const btn = document.getElementById('sendBtn');
  btn.disabled = true;
  btn.innerHTML = '<span class="send-icon">⏳</span> ANALYZING...';

  const payload = {
    water_pressure: parseFloat(document.getElementById('sl-pressure').value),
    flow_rate:      parseFloat(document.getElementById('sl-flow').value),
    network_traffic:parseFloat(document.getElementById('sl-network').value),
    valve_status:   parseFloat(document.getElementById('sl-valve').value),
  };

  pushLog(`[${timestamp()}] → Sending sensor data to FedZTA model...`, 'warn');

  let result;
  if (DEMO_MODE) {
    // Demo mode simulates the API for local preview
    await new Promise(r => setTimeout(r, 1200));
    const isAnomaly = payload.water_pressure > 150 || payload.flow_rate < 5
                   || payload.network_traffic < 20 || payload.network_traffic > 800;
    result = isAnomaly
      ? { status: 'ATTACK', confidence: 0.97, report: 'THREAT CLASSIFICATION: PLC Override / Pressure Manipulation\n\nSEVERITY: CRITICAL\n\nAFFECTED SUBSYSTEMS: Water distribution valve cluster, pressure regulation unit.\n\nRECOMMENDED ACTIONS:\n• Immediately isolate the affected agent subnet.\n• Manually override and bleed valve pressure to safe range.\n• Initiate ICS failsafe protocol and notify operations team.' }
      : { status: 'NORMAL', confidence: 0.96, report: '' };
  } else {
    try {
      const res = await fetch(`${API_BASE}/predict`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      result = await res.json();
    } catch (err) {
      pushLog(`[${timestamp()}] ❌ API unreachable. Is the Python server running?`, 'attack');
      btn.disabled = false;
      btn.innerHTML = '<span class="send-icon">⚡</span> SEND TO FedZTA MODEL';
      return;
    }
  }

  if (result.status === 'ATTACK') {
    triggerAttack(result);
  } else {
    pushLog(`[${timestamp()}] ✅ FedZTA: NORMAL — confidence ${(result.confidence * 100).toFixed(1)}%`, 'ok');
  }

  btn.disabled = false;
  btn.innerHTML = '<span class="send-icon">⚡</span> SEND TO FedZTA MODEL';
}

// ── Attack Trigger + Auto-Remediation ────────────────────────
function triggerAttack(result) {
  isAttackMode = true;
  threatsBlocked++;
  document.getElementById('statBlocked').textContent = threatsBlocked;

  // UI switch to red alert
  document.body.classList.add('attack-mode');
  document.getElementById('attackOverlay').classList.add('visible');
  document.getElementById('statusBadge').classList.add('attack');
  document.getElementById('statusText').textContent = '⚠ INTRUSION DETECTED';
  document.getElementById('statusDot').style.background = '#ff0844';
  document.getElementById('statusDot').style.boxShadow = '0 0 10px #ff0844, 0 0 20px #ff0844';

  // Show AI threat report
  if (result.report) {
    document.getElementById('reportBox').style.display = 'block';
    document.getElementById('reportContent').textContent = result.report;
  }

  pushLog(`[${timestamp()}] 🚨 ATTACK DETECTED | conf=${(result.confidence * 100).toFixed(1)}% | Email alert sent`, 'attack');
  pushLog(`[${timestamp()}] FedZTA quarantine initiated — isolating affected agents`, 'attack');

  // Shake
  setTimeout(() => document.body.classList.remove('attack-mode'), 1000);

  // ── AUTO-REMEDIATION (after 3s delay for dramatic effect) ───
  if (result.remediation) {
    const rem = result.remediation;
    const safeTargets = {
      pressure:  rem.safe_water_pressure   ?? 50,
      flow:      rem.safe_flow_rate        ?? 50,
      network:   rem.safe_network_traffic  ?? 250,
      valve:     rem.safe_valve_status     ?? 0.5,
    };

    setTimeout(() => {
      pushLog(`[${timestamp()}] 🤖 AI REMEDIATION INITIATED — ${rem.remediation_action ?? 'auto-fix'}`, 'warn');
      pushLog(`[${timestamp()}] ⚙  Target: ${rem.target_component ?? 'ICS Subsystem'}`, 'warn');
      animateSliderRemediation(safeTargets);
    }, 3000);
  }
}

// ── Animate Sliders to Safe Values (Auto-Remediation) ─────────
function animateSliderRemediation(targets) {
  const duration = 3000;  // 3 seconds of smooth animation
  const startTime = performance.now();

  const startVals = {
    pressure: parseFloat(document.getElementById('sl-pressure').value),
    flow:     parseFloat(document.getElementById('sl-flow').value),
    network:  parseFloat(document.getElementById('sl-network').value),
    valve:    parseFloat(document.getElementById('sl-valve').value),
  };

  function step(now) {
    const t = Math.min((now - startTime) / duration, 1);
    const ease = t < 0.5 ? 2 * t * t : -1 + (4 - 2 * t) * t;  // ease in-out

    const pVal = lerp(startVals.pressure, targets.pressure, ease);
    const fVal = lerp(startVals.flow,     targets.flow,     ease);
    const nVal = lerp(startVals.network,  targets.network,  ease);
    const vVal = lerp(startVals.valve,    targets.valve,    ease);

    document.getElementById('sl-pressure').value = pVal;
    document.getElementById('sl-flow').value     = fVal;
    document.getElementById('sl-network').value  = nVal;
    document.getElementById('sl-valve').value    = vVal;

    document.getElementById('val-pressure').textContent = `${Math.round(pVal)} PSI`;
    document.getElementById('val-flow').textContent     = `${Math.round(fVal)} L/s`;
    document.getElementById('val-network').textContent  = `${Math.round(nVal)} Mbps`;
    document.getElementById('val-valve').textContent    = vVal > 0.5 ? 'OPEN' : 'CLOSED';

    if (t < 1) {
      requestAnimationFrame(step);
    } else {
      // Animation complete — flip to STABILIZED state
      stabilizeSystem();
    }
  }
  requestAnimationFrame(step);
}

// ── System Stabilized (post-remediation) ──────────────────────
function stabilizeSystem() {
  isAttackMode = false;
  document.getElementById('attackOverlay').classList.remove('visible');
  document.getElementById('statusBadge').classList.remove('attack');
  document.getElementById('statusText').textContent = '✓ SYSTEM STABILIZED';
  document.getElementById('statusDot').style.background = '#00f2fe';
  document.getElementById('statusDot').style.boxShadow = '0 0 10px #00f2fe, 0 0 20px #00f2fe';

  // Keep report but update heading
  const content = document.getElementById('reportContent');
  if (content) {
    content.textContent = '✅ AUTO-REMEDIATION COMPLETE\n\n' + content.textContent;
  }

  ['sl-pressure','sl-flow','sl-network','sl-valve'].forEach(id => {
    document.getElementById(id).className = '';
  });

  pushLog(`[${timestamp()}] ✅ AUTO-REMEDIATION COMPLETE — System stabilized`, 'ok');
  pushLog(`[${timestamp()}] ↺ ICS sensors returned to safe operating range`, 'ok');
  pushLog(`[${timestamp()}] 🔒 FedZTA Zero Trust re-established — all agents nominal`, 'ok');

  // Notify backend that system is remediated
  fetch(`${API_BASE}/remediate`, { method: 'POST' }).catch(() => {});
}

// ── Manual Reset ───────────────────────────────────────────────
function resetSystem() {
  isAttackMode = false;
  document.getElementById('attackOverlay').classList.remove('visible');
  document.getElementById('statusBadge').classList.remove('attack');
  document.getElementById('statusText').textContent = 'SYSTEM NOMINAL';
  document.getElementById('statusDot').style.background = '#00f2fe';
  document.getElementById('statusDot').style.boxShadow = '0 0 10px #00f2fe, 0 0 20px #00f2fe';
  document.getElementById('reportBox').style.display = 'none';
  document.getElementById('reportContent').textContent = '';

  document.getElementById('sl-pressure').value = 50;
  document.getElementById('sl-flow').value     = 55;
  document.getElementById('sl-network').value  = 250;
  document.getElementById('sl-valve').value    = 1;
  document.getElementById('val-pressure').textContent = '50 PSI';
  document.getElementById('val-flow').textContent     = '55 L/s';
  document.getElementById('val-network').textContent  = '250 Mbps';
  document.getElementById('val-valve').textContent    = 'OPEN';
  ['sl-pressure','sl-flow','sl-network','sl-valve'].forEach(id => {
    document.getElementById(id).className = '';
  });

  pushLog(`[${timestamp()}] ↺ System manually reset. Normal operations resumed.`, 'ok');
}

// ── Helpers ────────────────────────────────────────────────────
function lerp(a, b, t) { return a + (b - a) * t; }

// ── Init ───────────────────────────────────────────────────────
buildAgents();
pushLog(`[${timestamp()}] FedZTA Zero Trust Dashboard initialized`, 'ok');
pushLog(`[${timestamp()}] Loaded 20 ICS industrial agents`, 'ok');
pushLog(`[${timestamp()}] CNN-MLP Trust Evaluation Model active`, 'ok');
pushLog(`[${timestamp()}] WADI ICS network monitoring started`, 'ok');
requestAnimationFrame(loop);
