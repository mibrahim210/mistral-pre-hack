"use strict";
(() => {
  const $ = (id) => document.getElementById(id);
  const canvas = $("map");
  const ctx = canvas.getContext("2d");
  const TRAIL_LEN = 40;
  const LOW_CN0 = 33.5, LOW_SATS = 8; // 33.5 = clean mean minus the 6 dB that draws the degraded ring

  let snap = null;         // latest WorldSnapshot
  let status = { playing: false, speed: 5, finished: false, name: "" };
  let selected = null;
  let view = null;         // last map transform: { ox, oy, mw, mh, scale, wm, hm }
  let adding = false;      // false | "drone" | "jammer" | "spoofer": the next map click places one
  let addCursor = null;    // map point under the cursor while placing a jammer or spoofer
  let addBusy = false;
  let pendingDraw = null;  // id of a drone just placed: draw its itinerary once it is in a snapshot
  let drawing = null;      // itinerary draw mode: { id, pts: [[x, y]...], cursor: [x, y]|null, busy }
  let incErr = {};         // incident_id -> inline error text
  let accepting = {};      // incident_id -> true while its accept request is in flight
  let lastIncSig = "";
  let connected = false;
  const trails = {};       // drone_id -> [[x, y], ...]
  let lastTs = -1;
  const chartCv = $("chart"), cctx = chartCv.getContext("2d");
  const HISTORY_S = 190;   // seconds of observations kept per drone and signal
  const WINDOW_S = 180;    // seconds shown on the chart
  const observed = {};     // drone -> signal -> [[ts, value|null], ...]
  const segments = {};     // drone -> signal -> [ForecastBand, ...] by issued_ts
  const spans = {};        // drone -> signal -> [{from, to, kind, open}]
  const OBS_SIGNALS = ["avg_cn0", "min_cn0", "cn0_std", "sat_count"];
  const SIGNAL_LABELS = { avg_cn0: "Signal strength (dB-Hz)", cn0_std: "Spread between satellites (dB)",
    sat_count: "Satellites", min_cn0: "Weakest satellite (dB-Hz)" };
  const signalLabel = (s) => SIGNAL_LABELS[s] || s;
  let chartSignal = null;
  const KIND_LABEL = { jamming_suspected: "Jamming suspected", spoofing_suspected: "Spoofing suspected",
    signal_loss: "Signal lost", anomaly: "Anomaly" };
  const KIND_RANK = { spoofing_suspected: 4, signal_loss: 3, jamming_suspected: 2, anomaly: 1 };
  const kindLabel = (k) => KIND_LABEL[k] || "Anomaly";
  const kindColor = (k) => (k === "spoofing_suspected" ? css.spoof : k === "anomaly" ? css.warn : css.crit);
  const kindPill = (k) => (k === "spoofing_suspected" ? "pill-spoof" : k === "anomaly" ? "pill-warn" : "pill-critical");
  function topAnomaly(v) {
    let best = null;
    for (const a of v.anomalies || []) if (!best || (KIND_RANK[a.kind] || 0) > (KIND_RANK[best.kind] || 0)) best = a;
    return best;
  }
  let css = {};

  function readColors() {
    const s = getComputedStyle(document.documentElement);
    for (const k of ["bg", "panel", "text", "muted", "border", "accent", "grid", "grid-strong",
      "map-bg", "map-edge", "ok", "warn", "crit", "deny", "deny-fill", "degrade",
      "degrade-fill", "inactive", "route", "spoof", "spoof-fill", "safe", "safe-fill", "proposal", "band", "forecast", "font"]) {
      css[k] = s.getPropertyValue("--" + k).trim();
    }
  }
  readColors();
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => { readColors(); draw(); drawChart(); });

  // ---- data handling -------------------------------------------------
  function droneStatus(v) {
    const t = v.telemetry;
    if (!t || !t.fix_valid) return "crit";
    if ((t.avg_cn0 != null && t.avg_cn0 < LOW_CN0) || t.sat_count < LOW_SATS) return "warn";
    return "ok";
  }
  const statusColor = (s) => ({ ok: css.ok, warn: css.warn, crit: css.crit })[s];
  const statusLabel = { ok: "Fix OK", warn: "Degraded", crit: "No fix" };

  function posError(v) {
    const t = v.telemetry;
    return t ? Math.hypot(t.x - v.state.x, t.y - v.state.y) : null;
  }
  function maxJS(v) {
    const b = v.interference && v.interference.bands;
    return b && b.length ? Math.max(...b.map((x) => x.j_s_db)) : null;
  }

  function ingest(data, st) {
    if (data.ts < lastTs) { // reset
      for (const o of [trails, observed, segments, spans]) for (const k in o) delete o[k];
      lastAlertSig = "";
      drawing = null; incErr = {}; accepting = {}; lastIncSig = "";
      adding = false; pendingDraw = null;
    }
    lastTs = data.ts;
    snap = data;
    if (st) status = st;
    for (const v of data.drones) {
      const tr = trails[v.state.drone_id] || (trails[v.state.drone_id] = []);
      const last = tr[tr.length - 1];
      if (!last || last[0] !== v.state.x || last[1] !== v.state.y) tr.push([v.state.x, v.state.y]);
      if (tr.length > TRAIL_LEN) tr.shift();
    }
    accumulate(data);
    if (pendingDraw && droneById(pendingDraw)) { const id = pendingDraw; pendingDraw = null; startDraw(id); }
    updateHeader();
    updateFleet();
    updateAlerts();
    updateIncidents();
    updateBanner();
    updateDrawBar();
    draw();
    drawChart();
  }

  // keep what the chart needs from each snapshot
  function accumulate(data) {
    const ts = data.ts;
    for (const v of data.drones) {
      const id = v.state.drone_id;
      const ob = observed[id] || (observed[id] = {});
      const t = v.telemetry;
      for (const s of OBS_SIGNALS) {
        const arr = ob[s] || (ob[s] = []);
        if (arr.length && arr[arr.length - 1][0] >= ts) continue; // paused or repeated tick
        const val = t && typeof t[s] === "number" ? t[s] : null;
        arr.push([ts, val]);
        while (arr.length && arr[0][0] < ts - HISTORY_S) arr.shift();
      }
      const sg = segments[id] || (segments[id] = {});
      for (const f of v.forecasts || []) {
        const list = sg[f.signal] || (sg[f.signal] = []);
        if (!list.length || list[list.length - 1].issued_ts < f.issued_ts) list.push(f);
        while (list.length > 1 && list[1].start_ts < ts - HISTORY_S) list.shift();
      }
      const sp = spans[id] || (spans[id] = {});
      const live = new Set();
      for (const a of v.anomalies || []) {
        live.add(a.signal);
        const list = sp[a.signal] || (sp[a.signal] = []);
        const last = list[list.length - 1];
        if (last && last.open && last.kind === a.kind) last.to = ts;
        else {
          if (last) last.open = false;
          list.push({ from: ts, to: ts, kind: a.kind, open: true });
        }
      }
      for (const s in sp) {
        if (live.has(s)) continue;
        const last = sp[s][sp[s].length - 1];
        if (last) last.open = false;
        while (sp[s].length && sp[s][0].to < ts - HISTORY_S) sp[s].shift();
      }
    }
  }

  // ---- header ----------------------------------------------------------
  function fmtTime(s) {
    const t = Math.max(0, Math.floor(s));
    return String(Math.floor(t / 60)).padStart(2, "0") + ":" + String(t % 60).padStart(2, "0");
  }
  function updateHeader() {
    $("scenario").textContent = status.name || "Scenario";
    $("clock").textContent = snap ? fmtTime(snap.ts) : "00:00";
    const c = $("conn");
    c.textContent = connected ? (status.finished ? "finished" : "connected") : "disconnected";
    const st = $("store");
    const label = { clickhouse: "ClickHouse", memory: "In memory" }[snap && snap.store];
    st.hidden = !label;
    if (label) st.textContent = "Stored: " + label;
    c.className = "pill " + (connected ? (status.finished ? "pill-warn" : "pill-ok") : "pill-critical");
    $("btn-play").textContent = status.playing ? "Pause" : "Play";
    const sp = $("speed");
    if (document.activeElement !== sp) {
      for (const o of sp.options) if (Number(o.value) === status.speed) sp.value = o.value;
    }
  }

  // ---- fleet table -----------------------------------------------------
  const rows = {};
  function updateFleet() {
    const body = $("fleet-body");
    if (!snap) return;
    if (!snap.drones.length) {
      for (const id of Object.keys(rows)) forgetDrone(id);
      body.innerHTML = '<tr><td colspan="9" class="muted">No drones yet. Click "Add drone", then click the map.</td></tr>';
      return;
    }
    if (body.querySelector("td[colspan]")) body.innerHTML = "";
    const seen = new Set();
    for (const v of snap.drones) {
      const id = v.state.drone_id;
      seen.add(id);
      let tr = rows[id];
      if (!tr) {
        tr = document.createElement("tr");
        tr.innerHTML = '<td class="id"></td><td class="mode"></td><td><span class="pill fix"></span></td><td><span class="pill alert"></span></td>' +
          '<td class="num sats"></td><td class="num cn0"></td><td class="num err"></td>' +
          '<td class="num js"></td><td><div class="row-actions">' +
          '<button type="button" data-a="HOLD">Hold</button>' +
          '<button type="button" data-a="RESUME">Resume</button>' +
          '<button type="button" data-a="LAND">Land</button>' +
          '<button type="button" data-a="DRAW" title="Draw a new itinerary on the map">Draw</button>' +
          '<button type="button" data-a="REMOVE" title="Remove this drone">Remove</button></div></td>';
        tr.addEventListener("click", (e) => {
          const b = e.target.closest("button");
          if (b && b.dataset.a === "DRAW") { startDraw(id); return; }
          if (b && b.dataset.a === "REMOVE") { removeDrone(id); return; }
          if (b) {
            fetch("/api/drones/" + encodeURIComponent(id) + "/command", {
              method: "POST", headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ action: b.dataset.a }),
            });
            return;
          }
          selected = selected === id ? null : id;
          refreshSelection();
        });
        rows[id] = tr;
        body.appendChild(tr);
      }
      const t = v.telemetry, st = droneStatus(v), err = posError(v), js = maxJS(v);
      tr.classList.toggle("sel", selected === id);
      tr.querySelector(".id").textContent = id;
      const modeTd = tr.querySelector(".mode");
      modeTd.textContent = v.state.mode;
      if (isAwaiting(v)) {
        const p = document.createElement("span");
        p.className = "pill pill-warn needs"; p.textContent = "Needs itinerary";
        modeTd.append(" ", p);
      } else if (openIncFor(id)) {
        const p = document.createElement("span");
        p.className = "pill pill-critical needs"; p.textContent = "Incident";
        modeTd.append(" ", p);
      }
      const pill = tr.querySelector(".fix");
      pill.textContent = statusLabel[st];
      pill.className = "pill fix " + { ok: "pill-ok", warn: "pill-warn", crit: "pill-critical" }[st];
      const top = topAnomaly(v), ap = tr.querySelector(".alert");
      ap.textContent = top ? kindLabel(top.kind) : "OK";
      ap.className = "pill alert " + (top ? kindPill(top.kind) : "pill-ok");
      ap.title = top ? (v.anomalies.map((a) => a.message).filter(Boolean).join("\n") || kindLabel(top.kind)) : "No anomaly raised";
      tr.querySelector(".sats").textContent = t ? t.sat_count : "-";
      tr.querySelector(".cn0").textContent = t && t.avg_cn0 != null ? t.avg_cn0.toFixed(1) : "-";
      tr.querySelector(".err").textContent = err != null ? err.toFixed(1) : "-";
      tr.querySelector(".js").textContent = js != null ? js.toFixed(1) : "-";
    }
    for (const id of Object.keys(rows)) {
      if (!seen.has(id)) forgetDrone(id);
    }
  }
  function forgetDrone(id) {
    if (rows[id]) { rows[id].remove(); delete rows[id]; }
    for (const o of [trails, observed, segments, spans]) delete o[id];
    if (selected === id) selected = null;
    if (drawing && drawing.id === id) { drawing = null; canvas.style.cursor = ""; }
  }
  async function removeDrone(id) {
    try {
      const r = await fetch("/api/drones/" + encodeURIComponent(id), { method: "DELETE" });
      if (!r.ok) setDrawError("Could not remove " + id + " (HTTP " + r.status + ")");
    } catch (e) { setDrawError("Network error: " + e.message); }
  }

  function refreshSelection() {
    updateFleet(); updateAlertSel(); updateIncidents(); updateDrawBar(); draw(); drawChart();
  }

  // ---- alert log -----------------------------------------------------------
  let lastAlertSig = "";
  function updateAlerts() {
    const list = $("alert-log");
    const alerts = (snap && snap.alerts) || [];
    const last = alerts[alerts.length - 1];
    const sig = alerts.length + "|" + (last ? last.ts + last.drone_id + last.kind + last.signal : "");
    if (sig === lastAlertSig) return;
    lastAlertSig = sig;
    list.textContent = "";
    if (!alerts.length) {
      const li = document.createElement("li");
      li.className = "empty muted"; li.textContent = "No alerts";
      list.appendChild(li);
      return;
    }
    for (let i = alerts.length - 1; i >= 0; i--) {
      const a = alerts[i];
      const li = document.createElement("li");
      li.dataset.drone = a.drone_id;
      const time = document.createElement("span"); time.className = "mono"; time.textContent = fmtTime(a.ts);
      const id = document.createElement("strong"); id.textContent = a.drone_id;
      const pill = document.createElement("span"); pill.className = "pill " + kindPill(a.kind);
      pill.textContent = kindLabel(a.kind);
      const msg = document.createElement("span"); msg.className = "msg"; msg.textContent = a.message || a.signal;
      li.append(time, id, pill, msg);
      li.title = a.message || "";
      li.addEventListener("click", () => { selected = a.drone_id; refreshSelection(); });
      list.appendChild(li);
    }
    updateAlertSel();
  }
  function updateAlertSel() {
    for (const li of $("alert-log").children) li.classList.toggle("sel", !!li.dataset.drone && li.dataset.drone === selected);
  }

  // ---- map ---------------------------------------------------------------
  function niceStep(span) {
    const raw = span / 8, p = Math.pow(10, Math.floor(Math.log10(raw))), n = raw / p;
    return (n < 1.5 ? 1 : n < 3.5 ? 2 : n < 7.5 ? 5 : 10) * p;
  }

  function resize() {
    const dpr = window.devicePixelRatio || 1;
    const r = canvas.getBoundingClientRect();
    canvas.width = Math.max(1, Math.round(r.width * dpr));
    canvas.height = Math.max(1, Math.round(r.height * dpr));
    draw();
  }

  function draw() {
    const dpr = window.devicePixelRatio || 1;
    const W = canvas.width / dpr, H = canvas.height / dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);
    const wm = snap ? snap.width_m : 6000, hm = snap ? snap.height_m : 4000;
    const pad = 14, bottom = 28;
    const scale = Math.max(0.0001, Math.min((W - 2 * pad) / wm, (H - pad - bottom) / hm));
    const mw = wm * scale, mh = hm * scale;
    const ox = (W - mw) / 2, oy = pad + (H - pad - bottom - mh) / 2;
    const X = (x) => ox + x * scale, Y = (y) => oy + mh - y * scale;
    view = { ox, oy, mw, mh, scale, wm, hm };

    ctx.fillStyle = css["map-bg"];
    ctx.fillRect(ox, oy, mw, mh);

    // grid
    const step = niceStep(Math.max(wm, hm));
    ctx.lineWidth = 1;
    ctx.strokeStyle = css.grid;
    ctx.beginPath();
    for (let x = 0; x <= wm; x += step) { ctx.moveTo(X(x), oy); ctx.lineTo(X(x), oy + mh); }
    for (let y = 0; y <= hm; y += step) { ctx.moveTo(ox, Y(y)); ctx.lineTo(ox + mw, Y(y)); }
    ctx.stroke();

    // clip to map
    ctx.save();
    ctx.beginPath(); ctx.rect(ox, oy, mw, mh); ctx.clip();

    if (snap) {
      for (const z of safeZones()) drawSafeZone(z, X, Y, scale);
      for (const j of snap.jammers) drawJammerZone(j, X, Y, scale);
      for (const s of snap.spoofers || []) drawSpooferZone(s, X, Y, scale);
      for (const inc of openIncidents()) drawAvoidZone(inc, X, Y, scale);
      for (const v of snap.drones) drawRoute(v, X, Y);
      for (const inc of openIncidents()) drawProposal(inc, X, Y);
      for (const v of snap.drones) drawDrone(v, X, Y);
      for (const inc of openIncidents()) drawHoldMarker(inc, X, Y);
      if (drawing) drawDraft(X, Y);
      if (adding === "spoofer" && addCursor) {
        const g = { x: addCursor[0], y: addCursor[1], radius_m: zoneRadius(), active: true };
        ctx.globalAlpha = 0.6; drawSpooferZone(g, X, Y, scale); ctx.globalAlpha = 1;
      }
      if (adding === "jammer" && addCursor) { // deny zone only: the server derives the degraded ring
        ctx.globalAlpha = 0.6; ctx.lineWidth = 2; ctx.fillStyle = css["deny-fill"]; ctx.strokeStyle = css.deny;
        ctx.beginPath(); ctx.arc(X(addCursor[0]), Y(addCursor[1]), zoneRadius() * scale, 0, 2 * Math.PI);
        ctx.fill(); ctx.stroke(); ctx.globalAlpha = 1;
      }
      for (const j of snap.jammers) drawJammerMarker(j, X, Y);
      for (const s of snap.spoofers || []) drawSpooferMarker(s, X, Y);
    } else {
      ctx.fillStyle = css.muted; ctx.font = "13px " + css.font; ctx.textAlign = "center";
      ctx.fillText("Waiting for data", ox + mw / 2, oy + mh / 2);
    }
    ctx.restore();

    ctx.strokeStyle = css["map-edge"]; ctx.lineWidth = 1;
    ctx.strokeRect(ox + .5, oy + .5, mw, mh);

    // scale bar
    const barM = niceStep(wm / 3);
    const bx = ox, by = oy + mh + 16;
    ctx.strokeStyle = css.text; ctx.fillStyle = css.text; ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(bx, by - 4); ctx.lineTo(bx, by); ctx.lineTo(bx + barM * scale, by);
    ctx.lineTo(bx + barM * scale, by - 4); ctx.stroke();
    ctx.font = "11px " + css.font; ctx.textAlign = "left"; ctx.textBaseline = "middle";
    ctx.fillText(barM >= 1000 ? barM / 1000 + " km" : barM + " m", bx + barM * scale + 8, by - 2);
    ctx.textAlign = "right";
    ctx.fillStyle = css.muted;
    ctx.fillText(wm + " x " + hm + " m", ox + mw, by - 2);
    ctx.textBaseline = "alphabetic";
  }

  function drawJammerZone(j, X, Y, scale) {
    const cx = X(j.x), cy = Y(j.y);
    ctx.lineWidth = 1.5;
    if (j.active) {
      ctx.setLineDash([6, 5]);
      ctx.fillStyle = css["degrade-fill"]; ctx.strokeStyle = css.degrade;
      ctx.beginPath(); ctx.arc(cx, cy, j.degrade_radius_m * scale, 0, 2 * Math.PI);
      ctx.fill(); ctx.stroke();
      ctx.setLineDash([]);
      ctx.fillStyle = css["deny-fill"]; ctx.strokeStyle = css.deny; ctx.lineWidth = 2;
      ctx.beginPath(); ctx.arc(cx, cy, j.deny_radius_m * scale, 0, 2 * Math.PI);
      ctx.fill(); ctx.stroke();
    } else {
      ctx.setLineDash([2, 4]); ctx.strokeStyle = css.inactive;
      ctx.beginPath(); ctx.arc(cx, cy, j.degrade_radius_m * scale, 0, 2 * Math.PI); ctx.stroke();
      ctx.setLineDash([]);
      ctx.beginPath(); ctx.arc(cx, cy, j.deny_radius_m * scale, 0, 2 * Math.PI); ctx.stroke();
    }
    ctx.setLineDash([]);
  }

  function drawJammerMarker(j, X, Y) {
    const cx = X(j.x), cy = Y(j.y), c = j.active ? css.deny : css.inactive;
    ctx.strokeStyle = c; ctx.fillStyle = c; ctx.lineWidth = 2;
    ctx.beginPath(); ctx.moveTo(cx - 6, cy - 6); ctx.lineTo(cx + 6, cy + 6);
    ctx.moveTo(cx + 6, cy - 6); ctx.lineTo(cx - 6, cy + 6); ctx.stroke();
    ctx.font = "600 11px " + css.font; ctx.textAlign = "left";
    ctx.fillText(j.jammer_id + (j.active ? "" : " (off)"), cx + 9, cy - 8);
  }

  function drawSpooferZone(s, X, Y, scale) {
    ctx.beginPath(); ctx.arc(X(s.x), Y(s.y), s.radius_m * scale, 0, 2 * Math.PI);
    ctx.lineWidth = 2;
    if (s.active) { ctx.fillStyle = css["spoof-fill"]; ctx.strokeStyle = css.spoof; ctx.fill(); }
    else { ctx.setLineDash([2, 4]); ctx.strokeStyle = css.inactive; }
    ctx.stroke(); ctx.setLineDash([]);
  }

  function drawSpooferMarker(s, X, Y) {
    const cx = X(s.x), cy = Y(s.y), c = s.active ? css.spoof : css.inactive;
    ctx.strokeStyle = c; ctx.fillStyle = c; ctx.lineWidth = 2;
    ctx.beginPath(); ctx.moveTo(cx, cy - 7); ctx.lineTo(cx + 7, cy); ctx.lineTo(cx, cy + 7);
    ctx.lineTo(cx - 7, cy); ctx.closePath(); ctx.stroke();
    ctx.font = "600 11px " + css.font; ctx.textAlign = "left";
    ctx.fillText(s.spoofer_id + (s.active ? "" : " (off)"), cx + 10, cy + 20);
  }

  function drawRoute(v, X, Y) {
    const wps = v.waypoints || [];
    const id = v.state.drone_id, sel = selected === id;
    if (isAwaiting(v)) {
      const [x, y] = wps[0];
      ctx.strokeStyle = css.warn; ctx.lineWidth = 2; ctx.setLineDash([3, 3]);
      ctx.beginPath(); ctx.arc(X(x), Y(y), 7, 0, 2 * Math.PI); ctx.stroke(); ctx.setLineDash([]);
      return;
    }
    if (wps.length < 1) return;
    const ti = v.target_index;
    ctx.lineWidth = sel ? 2 : 1;
    // legs already flown (ending before the target) are faint and dashed
    ctx.strokeStyle = css.route; ctx.setLineDash(ti != null ? [4, 4] : []);
    ctx.beginPath();
    wps.forEach(([x, y], i) => {
      if (ti != null && i > Math.max(0, ti - 1)) return;
      i ? ctx.lineTo(X(x), Y(y)) : ctx.moveTo(X(x), Y(y));
    });
    ctx.stroke(); ctx.setLineDash([]);
    // remaining legs: drone -> target, then the rest
    if (ti != null && ti < wps.length) {
      ctx.strokeStyle = css.accent; ctx.lineWidth = sel ? 2.5 : 1.5;
      ctx.beginPath(); ctx.moveTo(X(v.state.x), Y(v.state.y));
      for (let i = ti; i < wps.length; i++) ctx.lineTo(X(wps[i][0]), Y(wps[i][1]));
      ctx.stroke();
    } else if (ti == null && wps.length > 1) {
      ctx.strokeStyle = css.route; ctx.lineWidth = sel ? 2 : 1;
      ctx.beginPath(); wps.forEach(([x, y], i) => (i ? ctx.lineTo(X(x), Y(y)) : ctx.moveTo(X(x), Y(y)))); ctx.stroke();
    }
    ctx.fillStyle = css.accent;
    wps.forEach(([x, y], i) => {
      ctx.globalAlpha = ti != null && i < ti ? 0.35 : 0.9;
      ctx.beginPath(); ctx.arc(X(x), Y(y), i === ti ? 4 : 2.5, 0, 2 * Math.PI); ctx.fill();
    });
    ctx.globalAlpha = 1;
  }

  function drawDrone(v, X, Y) {
    const id = v.state.drone_id, sel = selected === id;
    const col = statusColor(droneStatus(v));
    const tr = trails[id] || [];
    if (tr.length > 1) {
      ctx.strokeStyle = col; ctx.lineWidth = 1.5;
      for (let i = 1; i < tr.length; i++) {
        ctx.globalAlpha = 0.15 + 0.6 * (i / tr.length);
        ctx.beginPath(); ctx.moveTo(X(tr[i - 1][0]), Y(tr[i - 1][1]));
        ctx.lineTo(X(tr[i][0]), Y(tr[i][1])); ctx.stroke();
      }
      ctx.globalAlpha = 1;
    }
    const px = X(v.state.x), py = Y(v.state.y);
    const t = v.telemetry;
    if (t) {
      const ex = X(t.x), ey = Y(t.y);
      const err = Math.hypot(t.x - v.state.x, t.y - v.state.y);
      if (err > 5) {
        ctx.strokeStyle = col; ctx.lineWidth = 1; ctx.setLineDash([3, 3]);
        ctx.beginPath(); ctx.moveTo(px, py); ctx.lineTo(ex, ey); ctx.stroke();
        ctx.setLineDash([]);
      }
      ctx.strokeStyle = col; ctx.lineWidth = 2;
      ctx.beginPath(); ctx.arc(ex, ey, 6, 0, 2 * Math.PI); ctx.stroke();
    }
    const pulse = 0.5 + 0.5 * Math.sin(performance.now() / 280);
    if (openIncFor(id)) { // held drone: pulsing dashed outer ring
      ctx.strokeStyle = css.crit; ctx.lineWidth = 2.5; ctx.globalAlpha = 0.45 + 0.55 * pulse;
      ctx.setLineDash([5, 4]);
      ctx.beginPath(); ctx.arc(px, py, 27 + 3 * pulse, 0, 2 * Math.PI); ctx.stroke();
      ctx.setLineDash([]); ctx.globalAlpha = 1;
    }
    if (isAwaiting(v)) {
      ctx.strokeStyle = css.warn; ctx.lineWidth = 2.5; ctx.globalAlpha = 0.45 + 0.55 * pulse;
      ctx.beginPath(); ctx.arc(px, py, 25 + 3 * pulse, 0, 2 * Math.PI); ctx.stroke(); ctx.globalAlpha = 1;
      ctx.fillStyle = css.warn; ctx.font = "700 11px " + css.font; ctx.textAlign = "left";
      ctx.fillText("needs itinerary", px + 12, py + 22);
    }
    const top = topAnomaly(v);
    if (top) {
      ctx.strokeStyle = kindColor(top.kind); ctx.lineWidth = 3;
      ctx.beginPath(); ctx.arc(px, py, 21, 0, 2 * Math.PI); ctx.stroke();
    }
    if (sel) {
      ctx.strokeStyle = css.accent; ctx.lineWidth = 2;
      ctx.beginPath(); ctx.arc(px, py, 15, 0, 2 * Math.PI); ctx.stroke();
    }
    // solid triangle oriented by heading (world angle; canvas y is flipped)
    const a = -v.state.heading_rad;
    ctx.save(); ctx.translate(px, py); ctx.rotate(a);
    ctx.fillStyle = col; ctx.strokeStyle = css["map-bg"]; ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(9, 0); ctx.lineTo(-6, 5.5); ctx.lineTo(-3, 0); ctx.lineTo(-6, -5.5);
    ctx.closePath(); ctx.fill(); ctx.stroke();
    ctx.restore();
    ctx.fillStyle = css.text; ctx.font = (sel ? "700 " : "600 ") + "11px " + css.font;
    // on the left near the map's right edge, where the label would be clipped
    const right = view && px + 12 + ctx.measureText(id).width > view.ox + view.mw - 2;
    ctx.textAlign = right ? "right" : "left";
    ctx.fillText(id, right ? px - 12 : px + 12, py - 10);
    ctx.textAlign = "left";
  }


  // ---- forecast versus observed chart -------------------------------------
  function chartDrone() {
    if (!snap || !snap.drones.length) return null;
    return snap.drones.find((v) => v.state.drone_id === selected) || snap.drones[0];
  }

  function syncSignalSelect(v) {
    const sel = $("chart-signal");
    const sigs = v ? (v.forecasts || []).map((f) => f.signal) : [];
    const have = Array.from(sel.options).map((o) => o.value);
    if (sigs.join() !== have.join()) {
      sel.textContent = "";
      for (const s of sigs) {
        const o = document.createElement("option"); o.value = s; o.textContent = signalLabel(s);
        sel.appendChild(o);
      }
    }
    if (!sigs.includes(chartSignal)) chartSignal = sigs.includes("avg_cn0") ? "avg_cn0" : sigs[0] || null;
    if (chartSignal) sel.value = chartSignal;
    sel.disabled = !sigs.length;
  }

  function resizeChart() {
    const dpr = window.devicePixelRatio || 1;
    const r = chartCv.getBoundingClientRect();
    chartCv.width = Math.max(1, Math.round(r.width * dpr));
    chartCv.height = Math.max(1, Math.round(r.height * dpr));
    drawChart();
  }

  function drawChart() {
    const v = chartDrone();
    syncSignalSelect(v);
    $("chart-title").textContent = v ? "Forecast versus observed: " + v.state.drone_id : "Forecast versus observed";
    const dpr = window.devicePixelRatio || 1;
    const W = chartCv.width / dpr, H = chartCv.height / dpr;
    const c = cctx;
    c.setTransform(dpr, 0, 0, dpr, 0, 0);
    c.clearRect(0, 0, W, H);
    const msg = (t) => {
      c.fillStyle = css.muted; c.font = "13px " + css.font; c.textAlign = "center"; c.textBaseline = "middle";
      c.fillText(t, W / 2, H / 2); c.textBaseline = "alphabetic";
    };
    if (!v || !chartSignal) return msg("Waiting for a forecast");
    const id = v.state.drone_id, ts = snap.ts;
    const segs = ((segments[id] || {})[chartSignal] || []);
    if (!segs.length) return msg("Waiting for a forecast");
    const obs = ((observed[id] || {})[chartSignal] || []);
    const fEnd = Math.max(...segs.map((f) => f.start_ts + (f.median.length - 1) * f.step_s));
    let x1 = Math.max(ts, fEnd), x0 = Math.max(0, x1 - WINDOW_S);
    if (x1 - x0 < 60) x1 = x0 + 60;

    // pieces of the forecast: each one holds until the next is issued
    const pieces = [];
    segs.forEach((f, i) => {
      const next = segs[i + 1];
      for (let k = 0; k < f.median.length; k++) {
        const t = f.start_ts + k * f.step_s;
        if (next && t >= next.start_ts) break;
        pieces.push({ t, m: f.median[k], lo: f.lo[k], hi: f.hi[k] });
      }
    });
    let ymin = Infinity, ymax = -Infinity;
    for (const p of pieces) if (p.t >= x0 && p.t <= x1) { ymin = Math.min(ymin, p.lo); ymax = Math.max(ymax, p.hi); }
    for (const [t, val] of obs) if (val != null && t >= x0 && t <= x1) { ymin = Math.min(ymin, val); ymax = Math.max(ymax, val); }
    if (!isFinite(ymin)) return msg("Waiting for a forecast");
    const padY = Math.max((ymax - ymin) * 0.1, 0.5);
    ymin -= padY; ymax += padY;
    const ystep = niceStep((ymax - ymin) * 1.6);
    ymin = Math.floor(ymin / ystep) * ystep; ymax = Math.ceil(ymax / ystep) * ystep;

    const L = 46, R = 24, T = 22, B = 26;
    const pw = W - L - R, ph = H - T - B;
    if (pw < 40 || ph < 30) return;
    const X = (t) => L + ((t - x0) / (x1 - x0)) * pw;
    const Y = (y) => T + ph - ((y - ymin) / (ymax - ymin)) * ph;

    // grid and axes
    c.font = "11px " + css.font; c.lineWidth = 1;
    c.fillStyle = css.muted; c.textAlign = "right"; c.textBaseline = "middle";
    const dec = ystep < 1 ? 1 : 0;
    for (let y = ymin; y <= ymax + 1e-9; y += ystep) {
      c.strokeStyle = css.grid; c.beginPath(); c.moveTo(L, Math.round(Y(y)) + .5); c.lineTo(L + pw, Math.round(Y(y)) + .5); c.stroke();
      c.fillText(y.toFixed(dec), L - 6, Y(y));
    }
    c.textAlign = "center"; c.textBaseline = "top";
    const xstep = x1 - x0 > 120 ? 30 : 15;
    for (let t = Math.ceil(x0 / xstep) * xstep; t <= x1 + 1e-9; t += xstep) {
      c.strokeStyle = css.grid; c.beginPath(); c.moveTo(Math.round(X(t)) + .5, T); c.lineTo(Math.round(X(t)) + .5, T + ph); c.stroke();
      c.fillText(fmtTime(t), X(t), T + ph + 6);
    }
    c.strokeStyle = css["map-edge"]; c.strokeRect(L + .5, T + .5, pw, ph);
    c.textBaseline = "alphabetic";

    c.save(); c.beginPath(); c.rect(L, T, pw, ph); c.clip();

    // anomaly spans on this signal
    for (const s of ((spans[id] || {})[chartSignal] || [])) {
      const xa = X(s.from), xb = Math.max(X(s.to), xa + 3);
      c.fillStyle = kindColor(s.kind); c.globalAlpha = 0.16; c.fillRect(xa, T, xb - xa, ph); c.globalAlpha = 1;
      c.fillRect(xa, T, 2, ph);
      c.font = "600 11px " + css.font; c.textAlign = "left"; c.fillText(kindLabel(s.kind), xa + 5, T + 13);
    }

    // forecast band and median
    const vis = pieces.filter((p) => p.t >= x0 - 5 && p.t <= x1 + 5);
    if (vis.length > 1) {
      c.fillStyle = css.band; c.beginPath();
      vis.forEach((p, i) => (i ? c.lineTo(X(p.t), Y(p.hi)) : c.moveTo(X(p.t), Y(p.hi))));
      for (let i = vis.length - 1; i >= 0; i--) c.lineTo(X(vis[i].t), Y(vis[i].lo));
      c.closePath(); c.fill();
      c.strokeStyle = css.forecast; c.lineWidth = 1;
      c.beginPath(); vis.forEach((p, i) => (i ? c.lineTo(X(p.t), Y(p.m)) : c.moveTo(X(p.t), Y(p.m)))); c.stroke();
    }

    // observed, broken where the value is missing
    c.strokeStyle = css.text; c.lineWidth = 1.75; c.lineJoin = "round";
    let open = false;
    c.beginPath();
    for (const [t, val] of obs) {
      if (val == null) { open = false; continue; }
      if (open) c.lineTo(X(t), Y(val)); else { c.moveTo(X(t), Y(val)); open = true; }
    }
    c.stroke();
    // lone points (between gaps) would be invisible as a line
    c.fillStyle = css.text;
    obs.forEach(([t, val], i) => {
      if (val == null) return;
      const a = obs[i - 1], b = obs[i + 1];
      if ((!a || a[1] == null) && (!b || b[1] == null)) { c.beginPath(); c.arc(X(t), Y(val), 2, 0, 2 * Math.PI); c.fill(); }
    });
    // current anomaly on this signal: a marker on the observed value
    for (const a of v.anomalies || []) {
      if (a.signal !== chartSignal || a.observed == null) continue;
      c.fillStyle = kindColor(a.kind); c.strokeStyle = css["map-bg"]; c.lineWidth = 1.5;
      c.beginPath(); c.arc(X(a.ts), Y(a.observed), 5, 0, 2 * Math.PI); c.fill(); c.stroke();
    }
    // now
    if (ts >= x0 && ts <= x1) {
      c.strokeStyle = css.muted; c.lineWidth = 1; c.setLineDash([3, 3]);
      c.beginPath(); c.moveTo(Math.round(X(ts)) + .5, T); c.lineTo(Math.round(X(ts)) + .5, T + ph); c.stroke(); c.setLineDash([]);
    }
    c.restore();
    c.fillStyle = css.muted; c.font = "11px " + css.font; c.textAlign = "left";
    c.fillText(signalLabel(chartSignal), 4, 12);
    c.textAlign = "right"; c.fillText("simulated time (mm:ss)", W - R, 12);
  }

  // ---- incidents and itinerary drawing -----------------------------------------
  const el = (tag, cls, text) => {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  };
  const allIncidents = () => (snap && Array.isArray(snap.incidents) ? snap.incidents : []);
  const isOpen = (i) => i.status === "analyzing" || i.status === "awaiting_route";
  const openIncidents = () => allIncidents().filter(isOpen);
  const openIncFor = (id) => openIncidents().find((i) => i.drone_id === id) || null;
  const droneById = (id) => (snap ? snap.drones.find((v) => v.state.drone_id === id) : null) || null;
  // a placed drone waiting for its first itinerary; not one that arrived at the end of a
  // one-point route an incident gave it (a return to a safe zone, or the operator's own)
  const isAwaiting = (v) => !!v && (v.waypoints || []).length === 1 && v.state.mode === "ARRIVED" &&
    !allIncidents().some((i) => i.drone_id === v.state.drone_id && Array.isArray(i.new_route) &&
      JSON.stringify(i.new_route) === JSON.stringify(v.waypoints));
  const isGone = (v) => /LAND/i.test(v.state.mode || "");
  const dronePos = (v) => (v.telemetry ? [v.telemetry.x, v.telemetry.y] : [v.state.x, v.state.y]);
  const hasAvoid = (i) => i && i.avoid_x != null && i.avoid_y != null && i.avoid_radius_m != null;
  const safeZones = () => (snap && Array.isArray(snap.safe_zones) ? snap.safe_zones : []);
  const proposedRoute = (i) => (i && Array.isArray(i.proposed_route) ? i.proposed_route : []);
  const THREAT_LABEL = { jamming: "Jamming", spoofing: "Spoofing", interference: "Interference" };
  const threatPill = (t) => (t === "spoofing" ? "pill-spoof" : t === "interference" ? "pill-warn" : "pill-critical");
  // the agent's proposal can be applied as it is: a route action that comes with a trajectory
  const canAccept = (i) => i.status === "awaiting_route" && proposedRoute(i).length > 0 &&
    (i.action === "reroute" || i.action === "return_to_safe_zone");
  function proposalText(i) {
    const n = proposedRoute(i).length;
    if (i.action === "reroute") return "Proposed: new trajectory" + (n ? " (" + n + (n === 1 ? " waypoint)" : " waypoints)") : "");
    if (i.action === "return_to_safe_zone") return "Proposed: return to safe zone" + (i.safe_zone_id ? " " + i.safe_zone_id : "");
    if (i.action === "hold") return "Recommended: hold position";
    return "";
  }
  function appliedText(i) {
    if (i.applied_action === "reroute") return "agent's trajectory applied";
    if (i.applied_action === "return_to_safe_zone") return "returned to safe zone" + (i.safe_zone_id ? " " + i.safe_zone_id : "");
    if (i.applied_action) return "agent's proposal applied";
    return i.status === "resolved" ? "operator's own route" : "";
  }

  function segHitsCircle(a, b, cx, cy, r) {
    const dx = b[0] - a[0], dy = b[1] - a[1], l2 = dx * dx + dy * dy;
    let t = l2 ? ((cx - a[0]) * dx + (cy - a[1]) * dy) / l2 : 0;
    t = Math.max(0, Math.min(1, t));
    return Math.hypot(a[0] + t * dx - cx, a[1] + t * dy - cy) <= r;
  }
  function segHitsAvoid(a, b, inc) {
    return hasAvoid(inc) && segHitsCircle(a, b, inc.avoid_x, inc.avoid_y, inc.avoid_radius_m);
  }
  // placed segments (drone -> p1 -> p2 ...) that cross the avoid zone, by index
  function draftHits() {
    const v = drawing && droneById(drawing.id), inc = drawing && openIncFor(drawing.id);
    const hits = [];
    if (!v || !hasAvoid(inc)) return hits;
    const pts = [dronePos(v), ...drawing.pts];
    for (let i = 1; i < pts.length; i++) hits.push(segHitsAvoid(pts[i - 1], pts[i], inc));
    return hits;
  }

  function drawAvoidZone(inc, X, Y, scale) {
    if (!hasAvoid(inc)) return;
    const cx = X(inc.avoid_x), cy = Y(inc.avoid_y);
    ctx.save();
    ctx.setLineDash([8, 5]); ctx.lineWidth = 2; ctx.strokeStyle = css.crit;
    ctx.fillStyle = css["deny-fill"]; ctx.globalAlpha = 0.5;
    ctx.beginPath(); ctx.arc(cx, cy, inc.avoid_radius_m * scale, 0, 2 * Math.PI); ctx.fill();
    ctx.globalAlpha = 1; ctx.stroke(); ctx.setLineDash([]);
    // at the top of the circle, not the centre: the centre is often the hold point and the drone
    const r = inc.avoid_radius_m * scale;
    ctx.font = "700 11px " + css.font; ctx.textAlign = "center";
    haloText("AVOID " + Math.round(inc.avoid_radius_m) + " m", cx, r > 40 ? cy - r + 15 : cy - r - 5, css.crit);
    ctx.restore();
  }

  // map text with a halo in the map colour, so it stays readable over lines and zone edges
  function haloText(text, x, y, color) {
    ctx.save();
    ctx.lineJoin = "round"; ctx.lineWidth = 3; ctx.strokeStyle = css["map-bg"];
    ctx.strokeText(text, x, y); ctx.fillStyle = color; ctx.fillText(text, x, y);
    ctx.restore();
  }

  function drawSafeZone(z, X, Y, scale) {
    const cx = X(z.x), cy = Y(z.y), r = z.radius_m * scale;
    ctx.lineWidth = 1.5; ctx.fillStyle = css["safe-fill"]; ctx.strokeStyle = css.safe;
    ctx.beginPath(); ctx.arc(cx, cy, r, 0, 2 * Math.PI); ctx.fill(); ctx.stroke();
    // below the circle: a route ending in the zone puts its arrow head on the centre
    ctx.font = "600 11px " + css.font; ctx.textAlign = "center";
    haloText(z.zone_id, cx, cy + r + 12, css.safe);
    ctx.textAlign = "left";
  }

  // the agent's proposed trajectory: hold position -> waypoints, not flown yet
  function drawProposal(inc, X, Y) {
    const wps = proposedRoute(inc);
    if (!wps.length) return;
    const v = droneById(inc.drone_id);
    const start = inc.hold_x != null && inc.hold_y != null ? [inc.hold_x, inc.hold_y] : v ? [v.state.x, v.state.y] : null;
    if (!start) return;
    const pts = [start, ...wps].map(([x, y]) => [X(x), Y(y)]);
    ctx.save();
    ctx.strokeStyle = css.proposal; ctx.fillStyle = css.proposal; ctx.lineJoin = "round";
    ctx.lineWidth = selected === inc.drone_id ? 3 : 2; ctx.setLineDash([9, 6]);
    ctx.beginPath(); pts.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y))); ctx.stroke();
    ctx.setLineDash([]);
    for (let i = 1; i < pts.length - 1; i++) {
      ctx.beginPath(); ctx.arc(pts[i][0], pts[i][1], 3.5, 0, 2 * Math.PI); ctx.fill();
    }
    // arrow head on the last leg
    const [ex, ey] = pts[pts.length - 1], [px, py] = pts[pts.length - 2];
    ctx.translate(ex, ey); ctx.rotate(Math.atan2(ey - py, ex - px));
    ctx.strokeStyle = css["map-bg"]; ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(2, 0); ctx.lineTo(-11, 6); ctx.lineTo(-11, -6); ctx.closePath(); ctx.fill(); ctx.stroke();
    ctx.restore();
    // beside the middle of the last leg, pushed off the line along its normal (upper side)
    const len = Math.hypot(ex - px, ey - py) || 1;
    let nx = -(ey - py) / len, ny = (ex - px) / len;
    if (ny > 0) { nx = -nx; ny = -ny; }
    ctx.font = "600 11px " + css.font; ctx.textBaseline = "middle";
    ctx.textAlign = Math.abs(nx) < 0.3 ? "center" : nx > 0 ? "left" : "right";
    haloText("proposed " + inc.drone_id, (ex + px) / 2 + nx * 10, (ey + py) / 2 + ny * 10, css.proposal);
    ctx.textBaseline = "alphabetic"; ctx.textAlign = "left";
  }

  function drawHoldMarker(inc, X, Y) {
    if (inc.hold_x == null || inc.hold_y == null) return;
    const cx = X(inc.hold_x), cy = Y(inc.hold_y);
    ctx.strokeStyle = css.crit; ctx.fillStyle = css["map-bg"]; ctx.lineWidth = 2;
    ctx.beginPath(); ctx.rect(cx - 5, cy - 5, 10, 10); ctx.fill(); ctx.stroke();
    ctx.font = "600 11px " + css.font; ctx.textAlign = "left";
    haloText("HOLD " + inc.drone_id, cx + 9, cy + 15, css.crit);
  }

  function drawDraft(X, Y) {
    const v = droneById(drawing.id);
    if (!v) return;
    const inc = openIncFor(drawing.id), hits = draftHits();
    const pts = [dronePos(v), ...drawing.pts];
    ctx.lineWidth = 2.5;
    for (let i = 1; i < pts.length; i++) {
      ctx.strokeStyle = hits[i - 1] ? css.crit : css.accent;
      ctx.beginPath(); ctx.moveTo(X(pts[i - 1][0]), Y(pts[i - 1][1]));
      ctx.lineTo(X(pts[i][0]), Y(pts[i][1])); ctx.stroke();
    }
    if (drawing.cursor) { // preview leg to the cursor
      const a = pts[pts.length - 1], b = drawing.cursor;
      ctx.strokeStyle = segHitsAvoid(a, b, inc) ? css.crit : css.accent;
      ctx.lineWidth = 1.5; ctx.setLineDash([6, 5]); ctx.globalAlpha = 0.8;
      ctx.beginPath(); ctx.moveTo(X(a[0]), Y(a[1])); ctx.lineTo(X(b[0]), Y(b[1])); ctx.stroke();
      ctx.setLineDash([]); ctx.globalAlpha = 1;
    }
    ctx.font = "700 11px " + css.font; ctx.textAlign = "center"; ctx.textBaseline = "middle";
    drawing.pts.forEach(([x, y], i) => {
      ctx.fillStyle = hits[i] ? css.crit : css.accent; ctx.strokeStyle = css["map-bg"]; ctx.lineWidth = 2;
      ctx.beginPath(); ctx.arc(X(x), Y(y), 10, 0, 2 * Math.PI); ctx.fill(); ctx.stroke();
      ctx.fillStyle = "#fff"; ctx.fillText(String(i + 1), X(x), Y(y) + .5);
    });
    ctx.textBaseline = "alphabetic";
  }

  // -- draw mode state
  function startAdd(kind) {
    if (drawing) return;
    adding = kind; addCursor = null; pendingDraw = null;
    setDrawError("");
    canvas.style.cursor = "crosshair";
    refreshSelection();
  }
  function stopAdd() {
    adding = false; addCursor = null;
    if (!drawing) canvas.style.cursor = "";
    refreshSelection();
  }
  async function placeDrone(p) {
    if (addBusy) return;
    addBusy = true;
    const speed = Number($("add-speed").value) || 15;
    const res = await postJson("/api/drones",
      { x: Math.round(p[0] * 10) / 10, y: Math.round(p[1] * 10) / 10, speed_mps: speed });
    addBusy = false;
    if (!res.ok) { setDrawError(res.error); return; }
    adding = false;
    const id = res.data && res.data.drone_id;
    // go straight on to its itinerary; the snapshot carrying the drone may not be here yet
    if (id && droneById(id)) startDraw(id); else { pendingDraw = id; refreshSelection(); }
  }
  const zoneRadius = () => Math.min(5000, Math.max(50, Number($("add-radius").value) || 600));
  const freeId = (prefix, ids) => {
    const used = new Set(ids);
    let n = 1;
    while (used.has(prefix + n)) n++;
    return prefix + n;
  };
  async function placeJammer(p) {
    if (addBusy) return;
    addBusy = true;
    // exponent 4, as in the scenario files: the degraded ring stays close to the deny zone
    const res = await postJson("/api/jammers", {
      id: freeId("jam-", ((snap && snap.jammers) || []).map((j) => j.jammer_id)),
      x: Math.round(p[0] * 10) / 10, y: Math.round(p[1] * 10) / 10,
      deny_radius_m: zoneRadius(), path_loss_exponent: 4, start_s: snap ? snap.ts : 0 });
    addBusy = false;
    if (!res.ok) { setDrawError(res.error); return; }
    stopAdd();
  }
  async function placeSpoofer(p) {
    if (addBusy) return;
    addBusy = true;
    const pull = Number($("add-pull").value);
    const res = await postJson("/api/spoofers", {
      id: freeId("spoof-", ((snap && snap.spoofers) || []).map((s) => s.spoofer_id)), x: Math.round(p[0] * 10) / 10, y: Math.round(p[1] * 10) / 10,
      radius_m: zoneRadius(), offset_x_m: 0, offset_y_m: Number.isFinite(pull) ? pull : 300,
      start_s: snap ? snap.ts : 0 });
    addBusy = false;
    if (!res.ok) { setDrawError(res.error); return; }
    stopAdd();
  }
  function startDraw(id) {
    const v = droneById(id);
    if (!v || isGone(v)) return;
    adding = false;
    selected = id;
    drawing = { id, pts: [], cursor: null, busy: false };
    setDrawError("");
    canvas.style.cursor = "crosshair";
    refreshSelection();
  }
  function stopDraw() {
    drawing = null;
    canvas.style.cursor = "";
    setDrawError("");
    refreshSelection();
  }
  function setDrawError(msg) {
    const e = $("draw-error");
    e.textContent = msg || ""; e.hidden = !msg;
  }
  function undoPoint() {
    if (!drawing || drawing.busy) return;
    drawing.pts.pop(); setDrawError(""); updateDrawBar(); draw();
  }
  function errText(data, status) {
    const d = data && data.detail;
    if (typeof d === "string") return d;
    if (Array.isArray(d)) return d.map((x) => x.msg || JSON.stringify(x)).join("; ");
    return "Request failed (" + status + ")";
  }
  async function postJson(url, body) {
    try {
      const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body) });
      let data = null;
      try { data = await r.json(); } catch (_) { /* no body */ }
      return { ok: r.ok, data, error: r.ok ? "" : errText(data, r.status) };
    } catch (e) {
      return { ok: false, error: "Network error: " + e.message };
    }
  }
  async function sendRoute() {
    if (!drawing || drawing.busy || !drawing.pts.length) return;
    const d = drawing;
    d.busy = true; updateDrawBar();
    const res = await postJson("/api/drones/" + encodeURIComponent(d.id) + "/route",
      { waypoints: d.pts.map(([x, y]) => [Math.round(x * 10) / 10, Math.round(y * 10) / 10]) });
    d.busy = false;
    if (drawing !== d) return;
    if (res.ok) stopDraw();
    else { setDrawError(res.error); updateDrawBar(); }
  }

  function mapPoint(e) {
    if (!view) return null;
    const r = canvas.getBoundingClientRect();
    const x = (e.clientX - r.left - view.ox) / view.scale;
    const y = (view.oy + view.mh - (e.clientY - r.top)) / view.scale;
    if (x < 0 || y < 0 || x > view.wm || y > view.hm) return null;
    return [x, y];
  }
  // Draw mode owns every map click. (The map currently has no other click behaviour; any future
  // one must be gated on `!drawing` here.)
  canvas.addEventListener("click", (e) => {
    if (adding) {
      e.preventDefault();
      const p = mapPoint(e);
      if (p) (adding === "spoofer" ? placeSpoofer : adding === "jammer" ? placeJammer : placeDrone)(p);
      return;
    }
    if (!drawing) return;
    e.preventDefault();
    if (drawing.busy || e.detail > 1) return; // the 2nd click of a double-click adds nothing
    const p = mapPoint(e);
    if (!p) return;
    drawing.pts.push(p); setDrawError(""); updateDrawBar(); draw();
  });
  canvas.addEventListener("dblclick", (e) => { if (drawing) { e.preventDefault(); sendRoute(); } });
  canvas.addEventListener("mousemove", (e) => {
    if (adding === "spoofer" || adding === "jammer") { addCursor = mapPoint(e); draw(); return; }
    if (!drawing) return;
    drawing.cursor = mapPoint(e); draw();
  });
  canvas.addEventListener("mouseleave", () => {
    if (addCursor) { addCursor = null; draw(); }
    if (drawing) { drawing.cursor = null; draw(); }
  });
  document.addEventListener("keydown", (e) => {
    if (adding && e.key === "Escape") { e.preventDefault(); stopAdd(); return; }
    if (!drawing) return;
    const t = e.target, tag = t && t.tagName;
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || (t && t.isContentEditable)) return;
    if (e.key === "Escape") { e.preventDefault(); stopDraw(); }
    else if (e.key === "Backspace") { e.preventDefault(); undoPoint(); }
    else if (e.key === "Enter" && tag !== "BUTTON") { e.preventDefault(); sendRoute(); }
  });
  $("btn-draw-start").addEventListener("click", () => { if (selected) startDraw(selected); });
  $("btn-draw-undo").addEventListener("click", undoPoint);
  $("btn-draw-send").addEventListener("click", sendRoute);
  $("btn-draw-cancel").addEventListener("click", stopDraw);
  $("btn-add-drone").addEventListener("click", () => startAdd("drone"));
  $("btn-add-spoofer").addEventListener("click", () => startAdd("spoofer"));
  $("btn-add-jammer").addEventListener("click", () => startAdd("jammer"));
  $("add-radius").addEventListener("input", draw);
  $("btn-add-cancel").addEventListener("click", stopAdd);

  function updateDrawBar() {
    const on = !!drawing;
    $("btn-draw-undo").hidden = !on; $("btn-draw-send").hidden = !on; $("btn-draw-cancel").hidden = !on;
    const start = $("btn-draw-start");
    start.hidden = on || !!adding;
    $("btn-add-drone").hidden = on || !!adding;
    $("btn-add-spoofer").hidden = on || !!adding;
    $("btn-add-jammer").hidden = on || !!adding;
    $("btn-add-cancel").hidden = !adding;
    $("add-speed-wrap").hidden = adding !== "drone";
    $("add-radius-wrap").hidden = adding !== "spoofer" && adding !== "jammer";
    $("add-radius-label").textContent = adding === "jammer" ? "Deny radius" : "Radius";
    $("add-pull-wrap").hidden = adding !== "spoofer";
    const sv = selected && droneById(selected);
    start.disabled = !sv || isGone(sv);
    start.textContent = sv ? "Draw itinerary: " + selected : "Draw itinerary";
    const hint = $("draw-hint");
    $("draw-bar").classList.toggle("active", on || !!adding);
    if (adding === "jammer") {
      hint.classList.remove("warn");
      hint.textContent = "Adding a jammer: set the radius inside which the signal is lost, then click the map. Esc cancels.";
      return;
    }
    if (adding === "spoofer") {
      hint.classList.remove("warn");
      hint.textContent = "Adding a spoofer: set its radius and how far north it pulls the reported position (negative: south), then click the map. Esc cancels.";
      return;
    }
    if (adding) {
      hint.classList.remove("warn");
      hint.textContent = "Adding a drone: click the map where it starts, then click its itinerary. Esc cancels.";
      return;
    }
    if (!on) {
      hint.classList.remove("warn");
      hint.textContent = snap && !snap.drones.length ? 'No drones yet: click "Add drone", then click the map.' : sv ? "Draw an itinerary for the selected drone." : "Select a drone, then draw an itinerary.";
      return;
    }
    const n = drawing.pts.length, bad = draftHits().filter(Boolean).length;
    $("btn-draw-send").disabled = !n || drawing.busy;
    $("btn-draw-undo").disabled = !n || drawing.busy;
    hint.textContent = "Drawing itinerary for " + drawing.id + ": " + n + (n === 1 ? " point" : " points") +
      (drawing.busy ? ". Sending..." : ". Click to add, Backspace undo, Enter or double-click send, Esc cancel.") +
      (bad ? " Warning: " + bad + (bad === 1 ? " segment crosses" : " segments cross") + " the avoid zone (red)." : "");
    hint.classList.toggle("warn", bad > 0);
  }

  // -- incidents panel
  function updateIncidents() {
    const panel = $("incidents-panel");
    const all = allIncidents();
    panel.hidden = !all.length;
    const sig = JSON.stringify([all.map((i) => [i.incident_id, i.status, i.summary, i.explanation, i.request,
      i.agent, i.avoid_radius_m, (i.anomalies || []).length, i.threat, i.action, i.proposed_route,
      i.safe_zone_id, i.applied_action]), selected, incErr, accepting, drawing ? drawing.id : null]);
    if (sig === lastIncSig) return;
    lastIncSig = sig;
    const open = $("incidents-open"), closed = $("incidents-closed");
    open.textContent = ""; closed.textContent = "";
    const opens = all.filter(isOpen), done = all.filter((i) => !isOpen(i)).slice(-5).reverse();
    $("incidents-count").textContent = opens.length ? String(opens.length) : "";
    $("incidents-count").hidden = !opens.length;
    if (!opens.length && all.length) open.appendChild(el("p", "muted small", "No open incidents."));
    for (const inc of opens.slice().reverse()) open.appendChild(incidentCard(inc));
    const det = $("incidents-closed-wrap");
    det.hidden = !done.length;
    $("incidents-closed-sum").textContent = "Closed incidents (" + done.length + ")";
    for (const inc of done) {
      const row = el("div", "inc-closed");
      row.append(el("strong", null, inc.drone_id), el("span", "muted", " " + fmtTime(inc.opened_ts) + " "),
        el("span", "pill pill-muted", inc.status));
      const how = appliedText(inc);
      if (how) row.append(" ", el("span", "pill " + (inc.applied_action ? "pill-proposal" : "pill-muted"), how));
      if (inc.summary) row.append(el("span", "muted inc-closed-sum", " " + inc.summary));
      row.addEventListener("click", () => { selected = inc.drone_id; refreshSelection(); });
      closed.appendChild(row);
    }
  }

  function incidentCard(inc) {
    const card = el("div", "inc-card" + (selected === inc.drone_id ? " sel" : ""));
    card.addEventListener("click", () => { selected = inc.drone_id; refreshSelection(); });
    const head = el("div", "inc-head");
    head.append(el("strong", null, inc.drone_id), el("span", "muted mono", "opened " + fmtTime(inc.opened_ts)),
      el("span", "pill " + (inc.status === "analyzing" ? "pill-warn" : "pill-critical"),
        inc.status === "analyzing" ? "analysing" : "awaiting route"));
    card.appendChild(head);
    if (inc.status === "analyzing") {
      card.appendChild(el("p", "inc-analysing", "Agent analysing… the drone is on hold."));
    } else {
      if (inc.summary) card.appendChild(el("p", "inc-summary", inc.summary));
      if (inc.explanation) card.appendChild(el("p", "inc-expl", inc.explanation));
      if (inc.request) card.appendChild(el("p", "inc-request", inc.request));
      const rec = proposalText(inc);
      if (inc.threat || rec) {
        const p = el("p", "inc-proposal");
        if (inc.threat) p.append(el("span", "muted", "Caught in "), el("span", "pill " + threatPill(inc.threat), THREAT_LABEL[inc.threat] || inc.threat));
        if (rec) p.append(el("strong", null, rec));
        card.appendChild(p);
      }
      if (inc.agent) card.appendChild(el("p", "muted small", "by " + inc.agent));
    }
    const an = inc.anomalies || [];
    if (an.length) {
      const ul = el("ul", "inc-anoms");
      for (const a of an) {
        const li = el("li");
        li.append(el("span", "pill " + kindPill(a.kind), kindLabel(a.kind)), el("span", "muted", " " + (a.message || a.signal || "")));
        ul.appendChild(li);
      }
      card.appendChild(ul);
    }
    const acts = el("div", "inc-actions");
    const mk = (label, cls, fn) => {
      const b = el("button", cls, label); b.type = "button";
      b.addEventListener("click", (e) => { e.stopPropagation(); fn(b); });
      return b;
    };
    const accept = canAccept(inc);
    if (accept) {
      const b = mk(inc.action === "reroute" ? "Apply new trajectory" : "Return to " + (inc.safe_zone_id || "safe zone"),
        "primary", () => acceptProposal(inc));
      b.disabled = !!accepting[inc.incident_id];
      if (b.disabled) b.textContent = "Applying…";
      acts.append(b);
    }
    acts.append(
      mk("Draw new itinerary", accept ? "" : "primary", () => startDraw(inc.drone_id)),
      mk("Dismiss & resume", "", (b) => dismiss(inc, true, b)),
      mk("Dismiss, stay held", "secondary", (b) => dismiss(inc, false, b)));
    card.appendChild(acts);
    if (incErr[inc.incident_id]) card.appendChild(el("p", "inline-error", incErr[inc.incident_id]));
    return card;
  }

  async function acceptProposal(inc) {
    const id = inc.incident_id;
    if (accepting[id]) return;
    accepting[id] = true; updateIncidents();
    const res = await postJson("/api/incidents/" + encodeURIComponent(id) + "/accept");
    delete accepting[id];
    if (res.ok) delete incErr[id]; else incErr[id] = res.error;
    lastIncSig = ""; updateIncidents();
  }

  async function dismiss(inc, resume, btn) {
    btn.disabled = true;
    const res = await postJson("/api/incidents/" + encodeURIComponent(inc.incident_id) + "/dismiss", { resume });
    btn.disabled = false;
    if (res.ok) delete incErr[inc.incident_id]; else incErr[inc.incident_id] = res.error;
    lastIncSig = ""; updateIncidents();
  }

  function updateBanner() {
    const b = $("banner");
    const inc = openIncidents().length, aw = snap ? snap.drones.filter(isAwaiting).length : 0;
    b.hidden = !inc && !aw;
    if (b.hidden) return;
    const parts = [];
    if (inc) parts.push(inc + (inc === 1 ? " open incident" : " open incidents"));
    if (aw) parts.push(aw + (aw === 1 ? " drone awaiting an itinerary" : " drones awaiting an itinerary"));
    b.textContent = parts.join(" · ");
  }

  // pulsing rings need redraws between snapshots
  setInterval(() => {
    if (snap && (drawing || openIncidents().length || snap.drones.some(isAwaiting))) draw();
  }, 120);

  // ---- controls ---------------------------------------------------------
  function post(body) {
    return fetch("/api/control", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    }).then((r) => r.json()).then((s) => { status = s; updateHeader(); }).catch(() => {});
  }
  $("btn-play").addEventListener("click", () => post({ action: status.playing ? "pause" : "play" }));
  $("btn-step").addEventListener("click", () => post({ action: "step" }));
  $("btn-reset").addEventListener("click", () => post({ action: "reset" }));
  $("speed").addEventListener("change", (e) => post({ speed: Number(e.target.value) }));

  // ---- websocket ----------------------------------------------------------
  function connect() {
    const ws = new WebSocket((location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/ws");
    ws.onopen = () => { connected = true; updateHeader(); };
    ws.onmessage = (ev) => {
      const m = JSON.parse(ev.data);
      if (m.type === "snapshot") ingest(m.data, m.status);
    };
    ws.onclose = () => { connected = false; updateHeader(); setTimeout(connect, 1500); };
    ws.onerror = () => ws.close();
  }

  $("chart-signal").addEventListener("change", (e) => { chartSignal = e.target.value; drawChart(); });
  window.addEventListener("resize", () => { resize(); resizeChart(); });
  new ResizeObserver(resize).observe(canvas);
  new ResizeObserver(resizeChart).observe(chartCv);
  resize();
  resizeChart();
  updateHeader();
  updateDrawBar();
  connect();
})();
