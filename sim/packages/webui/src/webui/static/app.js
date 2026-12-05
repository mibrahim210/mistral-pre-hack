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
  let adding = false;      // add-drone mode: the next map click places a drone
  let addBusy = false;
  let spawningSwarm = null; // swarm spawn mode: { origin: [x, y]|null, cursor: [x, y]|null, busy }
  let hideTruth = false;    // Operator View fog-of-war toggle
  let hoveredOption = null; // DecisionOption hovered for live trajectory preview
  let decErr = {};          // decision_id -> inline error text
  let lastEmSig = "";
  let lastDecSig = "";
  let pendingDraw = null;  // id of a drone just placed: draw its itinerary once it is in a snapshot
  let drawing = null;      // itinerary draw mode: { id, pts: [[x, y]...], cursor: [x, y]|null, busy }
  let incErr = {};         // incident_id -> inline error text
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
      "degrade-fill", "inactive", "route", "spoof", "spoof-fill", "ml", "ml-fill",
      "band", "forecast", "font"]) {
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
      drawing = null; incErr = {}; lastIncSig = "";
      adding = false; spawningSwarm = null; hoveredOption = null; decErr = {}; lastEmSig = ""; lastDecSig = "";
      pendingDraw = null;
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
    updateDecisions();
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
    const om = $("op-mode");
    if (om && snap && document.activeElement !== om && snap.mode) {
      om.value = snap.mode;
    }
  }

  // ---- fleet table -----------------------------------------------------
  const rows = {};
  const swarmRows = {};
  function updateFleet() {
    const body = $("fleet-body");
    if (!snap) return;
    if (!snap.drones.length) {
      for (const id of Object.keys(rows)) forgetDrone(id);
      for (const sid of Object.keys(swarmRows)) { swarmRows[sid].remove(); delete swarmRows[sid]; }
      body.innerHTML = '<tr><td colspan="10" class="muted">No drones yet. Click "Add drone" or "Spawn swarm", then click the map.</td></tr>';
      return;
    }
    if (body.querySelector("td[colspan]:not(.swarm-cell)")) body.innerHTML = "";
    const seen = new Set();
    const seenSwarms = new Set();
    const swarmCounts = {};
    for (const v of snap.drones) {
      const sid = v.state.swarm_id;
      if (sid) swarmCounts[sid] = (swarmCounts[sid] || 0) + 1;
    }
    const ordered = snap.drones.map((v, idx) => ({ v, idx })).sort((a, b) => {
      const sa = a.v.state.swarm_id || "\uffff", sb = b.v.state.swarm_id || "\uffff";
      return sa < sb ? -1 : sa > sb ? 1 : a.idx - b.idx;
    }).map((x) => x.v);
    const desiredNodes = [];
    for (const v of ordered) {
      const id = v.state.drone_id;
      const sid = v.state.swarm_id;
      if (sid && !seenSwarms.has(sid)) {
        seenSwarms.add(sid);
        let srow = swarmRows[sid];
        if (!srow) {
          srow = document.createElement("tr");
          srow.className = "swarm-row";
          srow.innerHTML = '<td colspan="10" class="swarm-cell"><div class="swarm-bar">' +
            '<span><strong class="sw-id"></strong> <span class="muted sw-cnt"></span></span>' +
            '<span class="swarm-bar-actions">' +
            '<button type="button" data-sa="HOLD">Hold all</button>' +
            '<button type="button" data-sa="RESUME">Resume all</button>' +
            '<button type="button" data-sa="ML_NAV">ML-Nav all</button>' +
            '<button type="button" data-sa="GNSS">GNSS all</button>' +
            '</span></div></td>';
          srow.addEventListener("click", (e) => {
            const b = e.target.closest("button");
            if (!b) return;
            const sa = b.dataset.sa;
            const payload = (sa === "ML_NAV" || sa === "GNSS")
              ? { action: "SET_NAV_MODE", nav_mode: sa }
              : { action: sa };
            postJson("/api/swarms/" + encodeURIComponent(sid) + "/command", payload);
          });
          swarmRows[sid] = srow;
          body.appendChild(srow);
        }
        srow.querySelector(".sw-id").textContent = "Swarm: " + sid;
        srow.querySelector(".sw-cnt").textContent = "(" + swarmCounts[sid] + " drones)";
        desiredNodes.push(srow);
      }
      seen.add(id);
      let tr = rows[id];
      if (!tr) {
        tr = document.createElement("tr");
        tr.innerHTML = '<td class="id"></td><td class="mode"></td><td><button type="button" class="nav-btn"></button></td>' +
          '<td><span class="pill fix"></span></td><td><span class="pill alert"></span></td>' +
          '<td class="num sats"></td><td class="num cn0"></td><td class="num err"></td>' +
          '<td class="num js"></td><td><div class="row-actions">' +
          '<button type="button" data-a="HOLD">Hold</button>' +
          '<button type="button" data-a="RESUME">Resume</button>' +
          '<button type="button" data-a="LAND">Land</button>' +
          '<button type="button" data-a="DRAW" title="Draw a new itinerary on the map">Draw</button>' +
          '<button type="button" data-a="REMOVE" title="Remove this drone">Remove</button></div></td>';
        tr.addEventListener("click", (e) => {
          const nb = e.target.closest("button.nav-btn");
          if (nb) {
            e.stopPropagation();
            const cur = nb.dataset.nav || "GNSS";
            const nxt = cur === "ML_NAV" ? "GNSS" : "ML_NAV";
            postJson("/api/drones/" + encodeURIComponent(id) + "/nav-mode", { nav_mode: nxt });
            return;
          }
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
      desiredNodes.push(tr);
      const t = v.telemetry, st = droneStatus(v), err = hideTruth ? null : posError(v), js = hideTruth ? null : maxJS(v);
      const navMode = v.state.nav_mode || (t && t.nav_mode) || "GNSS";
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
      const navBtn = tr.querySelector(".nav-btn");
      navBtn.dataset.nav = navMode;
      navBtn.textContent = navMode === "ML_NAV" ? "ML-NAV" : "GNSS";
      navBtn.className = "nav-btn " + (navMode === "ML_NAV" ? "ml" : "gnss");
      navBtn.title = navMode === "ML_NAV" ? "Switch back to GNSS" : "Switch to non-GPS ML control";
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
    for (const sid of Object.keys(swarmRows)) {
      if (!seenSwarms.has(sid)) { swarmRows[sid].remove(); delete swarmRows[sid]; }
    }
    for (let i = 0; i < desiredNodes.length; i++) {
      if (body.children[i] !== desiredNodes[i]) body.insertBefore(desiredNodes[i], body.children[i] || null);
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
    updateFleet(); updateAlertSel(); updateDecisions(); updateIncidents(); updateDrawBar(); draw(); drawChart();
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
      drawRfMap(X, Y, scale);
      if (!hideTruth) {
        const dim = snap.mode === "triangulate_map" ? 0.42 : 1.0;
        ctx.save(); ctx.globalAlpha = dim;
        for (const j of snap.jammers) drawJammerZone(j, X, Y, scale);
        for (const s of snap.spoofers || []) drawSpooferZone(s, X, Y, scale);
        ctx.restore();
      }
      for (const em of snap.emitter_estimates || []) drawEmitterEstimate(em, X, Y, scale);
      for (const inc of openIncidents()) drawAvoidZone(inc, X, Y, scale);
      for (const v of snap.drones) drawRoute(v, X, Y);
      if (hoveredOption) drawOptionPreview(hoveredOption, X, Y);
      if (spawningSwarm) drawSwarmDraft(X, Y);
      for (const v of snap.drones) drawDrone(v, X, Y, scale);
      for (const inc of openIncidents()) drawHoldMarker(inc, X, Y);
      if (!hideTruth) {
        const dim = snap.mode === "triangulate_map" ? 0.55 : 1.0;
        ctx.save(); ctx.globalAlpha = dim;
        for (const j of snap.jammers) drawJammerMarker(j, X, Y);
        for (const s of snap.spoofers || []) drawSpooferMarker(s, X, Y);
        ctx.restore();
      }
      const ems = snap.emitter_estimates || [];
      for (const em of ems) drawEmitterCrosshair(em, X, Y);
      const placedEmitterLabels = [];
      for (const em of ems) drawEmitterLabel(em, X, Y, placedEmitterLabels);
      if (drawing) drawDraft(X, Y);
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
      const rx = (hideTruth && v.telemetry) ? v.telemetry.x : v.state.x;
      const ry = (hideTruth && v.telemetry) ? v.telemetry.y : v.state.y;
      ctx.strokeStyle = css.accent; ctx.lineWidth = sel ? 2.5 : 1.5;
      ctx.beginPath(); ctx.moveTo(X(rx), Y(ry));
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

  function drawRfMap(X, Y, scale) {
    const cells = (snap && snap.rf_map) || [];
    if (!cells.length) return;
    const cs = (snap.rf_cell_size_m || 150) * scale;
    const half = cs / 2;
    ctx.save();
    for (const c of cells) {
      if (c.status === "clean") ctx.fillStyle = "rgba(21, 128, 61, 0.13)";
      else if (c.status === "degraded") {
        const a = Math.min(0.55, 0.18 + (c.mean_cn0_drop_db || 0) / 24);
        ctx.fillStyle = "rgba(217, 119, 6, " + a.toFixed(2) + ")";
      } else if (c.status === "denied") ctx.fillStyle = "rgba(220, 38, 38, 0.34)";
      else ctx.fillStyle = "rgba(124, 58, 237, 0.30)";
      ctx.fillRect(X(c.x) - half, Y(c.y) - half, cs, cs);
    }
    ctx.restore();
  }

  function roundRectPath(c, x, y, w, h, r) {
    const rad = Math.max(0, Math.min(r, w / 2, h / 2));
    c.beginPath();
    c.moveTo(x + rad, y);
    c.arcTo(x + w, y, x + w, y + h, rad);
    c.arcTo(x + w, y + h, x, y + h, rad);
    c.arcTo(x, y + h, x, y, rad);
    c.arcTo(x, y, x + w, y, rad);
    c.closePath();
  }

  function drawEmitterEstimate(em, X, Y, scale) {
    const cx = X(em.x), cy = Y(em.y);
    const col = em.status === "confirmed" ? css.ok : css.ml;
    ctx.save();
    // faint bearing lines from contributing drones' reported positions
    ctx.strokeStyle = col; ctx.lineWidth = 1; ctx.globalAlpha = 0.25; ctx.setLineDash([4, 4]);
    for (const did of em.contributing_drones || []) {
      const dv = droneById(did);
      if (!dv) continue;
      const p = dronePos(dv);
      ctx.beginPath(); ctx.moveTo(X(p[0]), Y(p[1])); ctx.lineTo(cx, cy); ctx.stroke();
    }
    ctx.globalAlpha = 1;
    // estimated degrade & deny rings
    ctx.strokeStyle = css.degrade; ctx.lineWidth = 1.25; ctx.setLineDash([6, 6]);
    ctx.beginPath(); ctx.arc(cx, cy, em.estimated_degrade_radius_m * scale, 0, 2 * Math.PI); ctx.stroke();
    ctx.strokeStyle = css.deny; ctx.lineWidth = 1.5; ctx.setLineDash([4, 4]);
    ctx.beginPath(); ctx.arc(cx, cy, em.estimated_deny_radius_m * scale, 0, 2 * Math.PI); ctx.stroke();
    // 95% uncertainty ellipse (canvas y is inverted -> negate angle)
    ctx.strokeStyle = col; ctx.fillStyle = css["ml-fill"]; ctx.lineWidth = 2; ctx.setLineDash([7, 4]);
    ctx.beginPath();
    ctx.ellipse(cx, cy, Math.max(4, em.ellipse_major_m * scale), Math.max(4, em.ellipse_minor_m * scale),
      -(em.ellipse_angle_rad || 0), 0, 2 * Math.PI);
    ctx.fill(); ctx.stroke();
    ctx.setLineDash([]);
    ctx.restore();
  }

  function drawEmitterCrosshair(em, X, Y) {
    const cx = X(em.x), cy = Y(em.y);
    const col = em.status === "confirmed" ? css.ok : css.ml;
    ctx.save();
    ctx.strokeStyle = col; ctx.lineWidth = 2.2;
    ctx.beginPath();
    ctx.moveTo(cx - 9, cy); ctx.lineTo(cx + 9, cy);
    ctx.moveTo(cx, cy - 9); ctx.lineTo(cx, cy + 9);
    ctx.stroke();
    ctx.beginPath(); ctx.arc(cx, cy, 4.5, 0, 2 * Math.PI); ctx.stroke();
    ctx.restore();
  }

  function boxesOverlap(a, b, gap) {
    return a.x < b.x + b.w + gap && a.x + a.w + gap > b.x &&
      a.y < b.y + b.h + gap && a.y + a.h + gap > b.y;
  }

  function drawEmitterLabel(em, X, Y, placed) {
    const cx = X(em.x), cy = Y(em.y);
    const col = em.status === "confirmed" ? css.ok : css.ml;
    ctx.save();
    // label with semi-transparent map-bg backdrop pill for legibility over routes/labels
    const confPct = Math.round((em.confidence || 0) * 100);
    const tag = em.emitter_id + (em.status === "confirmed"
      ? " CONFIRMED"
      : " (" + confPct + "% · ±" + Math.round(em.uncertainty_radius_m || 0) + "m)");
    ctx.font = "700 11px " + css.font;
    ctx.textAlign = "left";
    ctx.textBaseline = "middle";
    const padX = 6, pillH = 17, gap = 3;
    const pillW = ctx.measureText(tag).width + padX * 2;
    const clampBox = (x, y) => {
      let rx = x, ry = y;
      if (view) {
        rx = Math.max(view.ox + 4, Math.min(rx, view.ox + view.mw - pillW - 4));
        ry = Math.max(view.oy + 4, Math.min(ry, view.oy + view.mh - pillH - 4));
      }
      return { x: rx, y: ry, w: pillW, h: pillH };
    };
    const rightX = cx + 11, leftX = cx - 11 - pillW;
    const topY = cy - 14 - pillH / 2, botY = cy + 14 - pillH / 2;
    const preferLeft = view && rightX + pillW > view.ox + view.mw - 4;
    const preferBot = view && topY < view.oy + 4;
    const xOrder = preferLeft ? [leftX, rightX] : [rightX, leftX];
    const yOrder = preferBot ? [botY, topY] : [topY, botY];
    const cands = [];
    for (const y0 of yOrder) for (const x0 of xOrder) cands.push([x0, y0]);
    const stepY = pillH + gap + 1;
    for (let k = 1; k <= 4; k++) {
      for (const x0 of xOrder) {
        cands.push([x0, topY - k * stepY]);
        cands.push([x0, botY + k * stepY]);
      }
    }
    let chosen = clampBox(cands[0][0], cands[0][1]);
    for (const [x0, y0] of cands) {
      const box = clampBox(x0, y0);
      if (!placed.some((p) => boxesOverlap(box, p, gap))) {
        chosen = box;
        break;
      }
    }
    placed.push(chosen);
    const rx = chosen.x, ry = chosen.y, ly = ry + pillH / 2;
    // draw subtle leader tick if label had to move away from its crosshair to avoid overlap
    const nearX = Math.max(rx, Math.min(cx, rx + pillW));
    const nearY = Math.max(ry, Math.min(cy, ry + pillH));
    if (Math.hypot(nearX - cx, nearY - cy) > 16) {
      ctx.strokeStyle = col;
      ctx.globalAlpha = 0.45;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(cx, cy);
      ctx.lineTo(nearX, nearY);
      ctx.stroke();
    }
    roundRectPath(ctx, rx, ry, pillW, pillH, pillH / 2);
    ctx.fillStyle = css["map-bg"];
    ctx.globalAlpha = 0.86;
    ctx.fill();
    ctx.strokeStyle = col;
    ctx.globalAlpha = 0.45;
    ctx.lineWidth = 1;
    ctx.stroke();
    ctx.globalAlpha = 1;
    ctx.fillStyle = col;
    ctx.fillText(tag, rx + padX, ly + 0.5);
    ctx.restore();
  }

  function drawOptionPreview(opt, X, Y) {
    if (!opt) return;
    const per = opt.per_drone_waypoints || {};
    const ids = (opt.drone_ids && opt.drone_ids.length) ? opt.drone_ids : (snap ? snap.drones.map((d) => d.state.drone_id) : []);
    const col = opt.kind === "RETARGET_EMITTER" ? css.crit
      : opt.kind === "PROCEED_ML_NAV" ? css.ml
      : opt.kind === "FALLBACK" ? css.ok
      : css.accent;
    ctx.save();
    ctx.strokeStyle = col; ctx.fillStyle = col; ctx.lineWidth = 2.5; ctx.setLineDash([8, 5]);
    for (const did of ids) {
      const dv = droneById(did);
      if (!dv) continue;
      let wps = per[did] || opt.waypoints;
      if (!wps && opt.kind === "PROCEED_ML_NAV" && dv.waypoints && dv.waypoints.length) {
        const ti = dv.target_index != null ? dv.target_index : 0;
        wps = dv.waypoints.slice(ti);
      }
      if (!wps || !wps.length) continue;
      const p0 = dronePos(dv);
      ctx.beginPath(); ctx.moveTo(X(p0[0]), Y(p0[1]));
      for (const [wx, wy] of wps) ctx.lineTo(X(wx), Y(wy));
      ctx.stroke();
      const last = wps[wps.length - 1];
      ctx.beginPath(); ctx.arc(X(last[0]), Y(last[1]), 4.5, 0, 2 * Math.PI); ctx.fill();
    }
    ctx.setLineDash([]);
    ctx.restore();
  }

  function drawSwarmDraft(X, Y) {
    if (!spawningSwarm || !spawningSwarm.origin) return;
    const [ox, oy] = spawningSwarm.origin;
    ctx.save();
    ctx.fillStyle = css.accent; ctx.strokeStyle = css.accent; ctx.lineWidth = 2;
    ctx.beginPath(); ctx.arc(X(ox), Y(oy), 6, 0, 2 * Math.PI); ctx.fill();
    if (spawningSwarm.cursor) {
      const [cx, cy] = spawningSwarm.cursor;
      ctx.setLineDash([6, 4]);
      ctx.beginPath(); ctx.moveTo(X(ox), Y(oy)); ctx.lineTo(X(cx), Y(cy)); ctx.stroke();
      ctx.setLineDash([]);
    }
    ctx.restore();
  }

  function drawDrone(v, X, Y, scale) {
    const id = v.state.drone_id, sel = selected === id;
    const navMode = v.state.nav_mode || (v.telemetry && v.telemetry.nav_mode) || "GNSS";
    const col = navMode === "ML_NAV" ? css.ml : statusColor(droneStatus(v));
    const tr = trails[id] || [];
    if (tr.length > 1 && !hideTruth) {
      ctx.strokeStyle = col; ctx.lineWidth = 1.5;
      for (let i = 1; i < tr.length; i++) {
        ctx.globalAlpha = 0.15 + 0.6 * (i / tr.length);
        ctx.beginPath(); ctx.moveTo(X(tr[i - 1][0]), Y(tr[i - 1][1]));
        ctx.lineTo(X(tr[i][0]), Y(tr[i][1])); ctx.stroke();
      }
      ctx.globalAlpha = 1;
    }
    const t = v.telemetry;
    const drawX = (hideTruth && t) ? t.x : v.state.x;
    const drawY = (hideTruth && t) ? t.y : v.state.y;
    const px = X(drawX), py = Y(drawY);
    if (t && !hideTruth) {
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
    if (navMode === "ML_NAV") {
      ctx.strokeStyle = css.ml; ctx.fillStyle = css["ml-fill"]; ctx.lineWidth = 2;
      ctx.beginPath(); ctx.arc(px, py, 13, 0, 2 * Math.PI); ctx.fill(); ctx.stroke();
      if (t && t.ml_drift_est_m > 1.5 && scale) {
        ctx.strokeStyle = css.ml; ctx.lineWidth = 1; ctx.setLineDash([2, 3]);
        ctx.beginPath(); ctx.arc(px, py, Math.max(15, t.ml_drift_est_m * scale), 0, 2 * Math.PI); ctx.stroke();
        ctx.setLineDash([]);
      }
    }
    const pulse = 0.5 + 0.5 * Math.sin(performance.now() / 280);
    if (openIncFor(id) || (snap && snap.mode === "triangulate_map" && v.state.mode === "HOLD")) {
      ctx.strokeStyle = css.crit; ctx.lineWidth = 2.5; ctx.globalAlpha = 0.45 + 0.55 * pulse;
      ctx.setLineDash([5, 4]);
      ctx.beginPath(); ctx.arc(px, py, 22 + 3 * pulse, 0, 2 * Math.PI); ctx.stroke();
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
    ctx.textAlign = "left";
    ctx.fillText(id + (navMode === "ML_NAV" ? " [ML]" : ""), px + 12, py - 10);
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
  const isAwaiting = (v) => !!v && (v.waypoints || []).length === 1 && v.state.mode === "ARRIVED";
  const isGone = (v) => /LAND/i.test(v.state.mode || "");
  const dronePos = (v) => (v.telemetry ? [v.telemetry.x, v.telemetry.y] : [v.state.x, v.state.y]);
  const hasAvoid = (i) => i && i.avoid_x != null && i.avoid_y != null && i.avoid_radius_m != null;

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
    ctx.fillStyle = css.crit; ctx.font = "700 11px " + css.font; ctx.textAlign = "center";
    ctx.fillText("AVOID " + Math.round(inc.avoid_radius_m) + " m", cx, cy + 4);
    ctx.restore();
  }

  function drawHoldMarker(inc, X, Y) {
    if (inc.hold_x == null || inc.hold_y == null) return;
    const cx = X(inc.hold_x), cy = Y(inc.hold_y);
    ctx.strokeStyle = css.crit; ctx.fillStyle = css["map-bg"]; ctx.lineWidth = 2;
    ctx.beginPath(); ctx.rect(cx - 5, cy - 5, 10, 10); ctx.fill(); ctx.stroke();
    ctx.fillStyle = css.crit; ctx.font = "600 11px " + css.font; ctx.textAlign = "left";
    ctx.fillText("HOLD " + inc.drone_id, cx + 9, cy + 15);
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
  function startAdd() {
    if (drawing || spawningSwarm) return;
    adding = true; pendingDraw = null;
    setDrawError("");
    canvas.style.cursor = "crosshair";
    refreshSelection();
  }
  function stopAdd() {
    adding = false;
    if (!drawing && !spawningSwarm) canvas.style.cursor = "";
    refreshSelection();
  }
  function startSpawnSwarm() {
    if (drawing || adding) return;
    spawningSwarm = { origin: null, cursor: null, busy: false };
    setDrawError("");
    canvas.style.cursor = "crosshair";
    refreshSelection();
  }
  function stopSpawnSwarm() {
    spawningSwarm = null;
    if (!drawing && !adding) canvas.style.cursor = "";
    setDrawError("");
    refreshSelection();
  }
  async function clickSpawnSwarm(p) {
    if (!spawningSwarm || spawningSwarm.busy) return;
    if (!spawningSwarm.origin) {
      spawningSwarm.origin = [Math.round(p[0] * 10) / 10, Math.round(p[1] * 10) / 10];
      updateDrawBar(); draw();
      return;
    }
    spawningSwarm.busy = true; updateDrawBar();
    const res = await postJson("/api/swarms", {
      origin: spawningSwarm.origin,
      target: [Math.round(p[0] * 10) / 10, Math.round(p[1] * 10) / 10],
      count: Number($("swarm-count").value) || 6,
      formation: $("swarm-formation").value || "wedge",
      spacing_m: Number($("swarm-spacing").value) || 260,
    });
    if (res.ok) stopSpawnSwarm();
    else { spawningSwarm.busy = false; setDrawError(res.error); updateDrawBar(); }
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
  function startDraw(id) {
    const v = droneById(id);
    if (!v || isGone(v)) return;
    adding = false;
    spawningSwarm = null;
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
    if (spawningSwarm) {
      e.preventDefault();
      const p = mapPoint(e);
      if (p) clickSpawnSwarm(p);
      return;
    }
    if (adding) {
      e.preventDefault();
      const p = mapPoint(e);
      if (p) placeDrone(p);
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
    if (spawningSwarm) { spawningSwarm.cursor = mapPoint(e); draw(); return; }
    if (!drawing) return;
    drawing.cursor = mapPoint(e); draw();
  });
  canvas.addEventListener("mouseleave", () => {
    if (spawningSwarm) { spawningSwarm.cursor = null; draw(); }
    if (drawing) { drawing.cursor = null; draw(); }
  });
  document.addEventListener("keydown", (e) => {
    if (spawningSwarm && e.key === "Escape") { e.preventDefault(); stopSpawnSwarm(); return; }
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
  $("btn-add-drone").addEventListener("click", startAdd);
  $("btn-add-cancel").addEventListener("click", stopAdd);
  $("btn-add-swarm").addEventListener("click", startSpawnSwarm);
  $("btn-swarm-cancel").addEventListener("click", stopSpawnSwarm);

  function updateDrawBar() {
    const on = !!drawing, sw = !!spawningSwarm;
    $("btn-draw-undo").hidden = !on; $("btn-draw-send").hidden = !on; $("btn-draw-cancel").hidden = !on;
    const start = $("btn-draw-start");
    start.hidden = on || adding || sw;
    $("btn-add-drone").hidden = on || adding || sw;
    $("btn-add-swarm").hidden = on || adding || sw;
    $("btn-add-cancel").hidden = !adding;
    $("add-speed-wrap").hidden = !adding;
    $("swarm-opts").hidden = !sw;
    $("btn-swarm-cancel").hidden = !sw;
    const sv = selected && droneById(selected);
    start.disabled = !sv || isGone(sv);
    start.textContent = sv ? "Draw itinerary: " + selected : "Draw itinerary";
    const hint = $("draw-hint");
    $("draw-bar").classList.toggle("active", on || adding || sw);
    if (sw) {
      hint.classList.remove("warn");
      hint.textContent = spawningSwarm.origin
        ? "Spawning swarm: click the map for the swarm objective target. Esc cancels."
        : "Spawning swarm: click the map for the swarm start position. Esc cancels.";
      return;
    }
    if (adding) {
      hint.classList.remove("warn");
      hint.textContent = "Adding a drone: click the map where it starts, then click its itinerary. Esc cancels.";
      return;
    }
    if (!on) {
      hint.classList.remove("warn");
      hint.textContent = snap && !snap.drones.length ? 'No drones yet: click "Add drone" or "Spawn swarm".' : sv ? "Draw an itinerary for the selected drone." : "Select a drone, then draw an itinerary.";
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

  // -- swarm triangulation & tactical decisions panel
  const allDecisions = () => (snap && Array.isArray(snap.swarm_decisions) ? snap.swarm_decisions : []);
  const isDecOpen = (d) => d.status === "mapping" || d.status === "analyzing" || d.status === "awaiting_decision";
  const openDecisions = () => allDecisions().filter(isDecOpen);

  function updateDecisions() {
    const panel = $("decisions-panel");
    const emitters = (snap && snap.emitter_estimates) || [];
    const decs = allDecisions();
    const show = (snap && snap.mode === "triangulate_map") || emitters.length > 0 || decs.length > 0;
    panel.hidden = !show;
    if (!show) { hoveredOption = null; return; }

    // 1. Update emitter cards independently so 2s triangulation refreshes never tear down decision buttons/hover.
    const emSig = JSON.stringify(emitters.map((e) => [
      e.emitter_id, e.kind, e.status, Math.round(e.x), Math.round(e.y),
      Math.round((e.confidence || 0) * 100), Math.round(e.uncertainty_radius_m),
      Math.round(e.estimated_deny_radius_m), (e.contributing_drones || []).length,
      Math.round(e.azimuth_span_deg || 0), e.geometry_quality,
    ]));
    if (emSig !== lastEmSig) {
      lastEmSig = emSig;
      const emList = $("emitters-list");
      emList.textContent = "";
      if (!emitters.length) {
        emList.appendChild(el("p", "muted small", "Triangulation active — waiting for rim contact readings."));
      } else {
        for (const em of emitters) {
          const card = el("div", "em-card" + (em.status === "confirmed" ? " confirmed" : ""));
          const head = el("div", "em-head");
          const pct = Math.round((em.confidence || 0) * 100);
          head.append(
            el("strong", null, em.emitter_id + " (" + em.kind + ")"),
            el("span", "pill " + (em.status === "confirmed" ? "pill-ok" : "pill-ml"),
              em.status === "confirmed" ? "Confirmed" : pct + "% conf · " + em.geometry_quality),
          );
          const bar = el("div", "conf-bar");
          const fill = el("div", "conf-fill " + (pct >= 70 ? "high" : pct < 45 ? "low" : ""));
          fill.style.width = pct + "%";
          bar.appendChild(fill);
          const info = el("div", "muted small mono",
            "est (" + Math.round(em.x) + ", " + Math.round(em.y) + ") · ±" + Math.round(em.uncertainty_radius_m) +
            "m · deny ~" + Math.round(em.estimated_deny_radius_m) + "m · " +
            (em.contributing_drones || []).length + " drones · " + Math.round(em.azimuth_span_deg || 0) + "°");
          card.append(head, bar, info);
          emList.appendChild(card);
        }
      }
    }

    // 2. Update decision cards only when decision content/options actually change (ignore emitter updated_ts).
    const decSig = JSON.stringify([
      decs.map((d) => [
        d.decision_id, d.swarm_id, d.status, (d.affected_drones || []).length,
        d.summary, d.analysis, d.agent, d.recommended_option_id, d.chosen_option_id,
        d.options,
      ]),
      decErr,
    ]);
    if (decSig === lastDecSig) return;
    lastDecSig = decSig;

    const prevHoveredId = hoveredOption ? hoveredOption.option_id : null;
    hoveredOption = null;
    const openBox = $("decisions-open"), closedBox = $("decisions-closed");
    openBox.textContent = ""; closedBox.textContent = "";
    const opens = decs.filter(isDecOpen), done = decs.filter((d) => !isDecOpen(d)).slice(-5).reverse();
    if (prevHoveredId) {
      for (const dec of opens) {
        const match = (dec.options || []).find((o) => o.option_id === prevHoveredId);
        if (match) { hoveredOption = match; break; }
      }
    }
    const decCount = $("decisions-count");
    decCount.textContent = opens.length ? String(opens.length) : "";
    decCount.hidden = !opens.length;
    for (const dec of opens.slice().reverse()) openBox.appendChild(decisionCard(dec));
    const det = $("decisions-closed-wrap");
    det.hidden = !done.length;
    $("decisions-closed-sum").textContent = "Past decisions (" + done.length + ")";
    for (const dec of done) {
      const row = el("div", "inc-closed");
      row.append(
        el("strong", null, dec.swarm_id),
        el("span", "muted", " " + fmtTime(dec.opened_ts) + " "),
        el("span", "pill pill-muted", dec.status + (dec.chosen_option_id ? ": " + dec.chosen_option_id : "")),
      );
      if (dec.summary) row.append(el("span", "muted inc-closed-sum", " " + dec.summary));
      closedBox.appendChild(row);
    }
  }

  function decisionCard(dec) {
    const card = el("div", "dec-card");
    const head = el("div", "inc-head");
    const stPill = dec.status === "awaiting_decision" ? "pill-ok" : "pill-warn";
    const stText = dec.status === "mapping" ? "collecting readings"
      : dec.status === "analyzing" ? "Mistral analysing"
      : "awaiting approval";
    head.append(
      el("strong", null, dec.swarm_id),
      el("span", "muted mono", fmtTime(dec.opened_ts) + " · " + (dec.affected_drones || []).length + " halted"),
      el("span", "pill " + stPill, stText),
    );
    card.appendChild(head);
    if (dec.summary) card.appendChild(el("p", "inc-summary", dec.summary));
    if (dec.analysis) card.appendChild(el("p", "inc-expl", dec.analysis));
    if (dec.agent) card.appendChild(el("p", "muted small", "advisor: " + dec.agent));

    if ((dec.options || []).length) {
      const list = el("div", "opt-list");
      for (const opt of dec.options) {
        const isRec = opt.option_id === dec.recommended_option_id;
        const oc = el("div", "opt-card" + (isRec ? " rec" : ""));
        oc.addEventListener("mouseenter", () => { hoveredOption = opt; draw(); });
        oc.addEventListener("mouseleave", () => { if (hoveredOption === opt) { hoveredOption = null; draw(); } });
        const ohead = el("div", "opt-head");
        const meta = el("div", "opt-meta");
        meta.append(el("strong", null, opt.label));
        if (isRec) meta.append(el("span", "pill pill-ml", "Recommended"));
        const riskCls = opt.risk === "low" ? "pill-ok" : opt.risk === "high" ? "pill-critical" : "pill-warn";
        ohead.append(meta, el("span", "pill " + riskCls, opt.risk + " risk"));
        oc.appendChild(ohead);
        if (opt.rationale) oc.appendChild(el("p", "opt-rat", opt.rationale));
        const foot = el("div", "opt-foot");
        foot.appendChild(el("span", "muted small", opt.confidence_note || opt.kind));
        const btn = el("button", isRec ? "primary" : "", "Approve & Execute");
        btn.type = "button";
        btn.addEventListener("click", () => executeDecisionOption(dec, opt, btn));
        foot.appendChild(btn);
        oc.appendChild(foot);
        list.appendChild(oc);
      }
      card.appendChild(list);
    }

    const acts = el("div", "inc-actions");
    const mk = (label, cls, fn) => {
      const b = el("button", cls, label); b.type = "button";
      b.addEventListener("click", () => fn(b));
      return b;
    };
    acts.append(
      mk("Re-analyze with Updated Fix", "", (b) => reanalyzeDecision(dec, b)),
      mk("Dismiss & resume", "secondary", (b) => dismissDecision(dec, true, b)),
    );
    card.appendChild(acts);
    if (decErr[dec.decision_id]) card.appendChild(el("p", "inline-error", decErr[dec.decision_id]));
    return card;
  }

  async function executeDecisionOption(dec, opt, btn) {
    btn.disabled = true;
    const res = await postJson("/api/decisions/" + encodeURIComponent(dec.decision_id) + "/execute",
      { option_id: opt.option_id });
    btn.disabled = false;
    hoveredOption = null;
    if (res.ok) delete decErr[dec.decision_id]; else decErr[dec.decision_id] = res.error;
    lastDecSig = ""; updateDecisions(); draw();
  }
  async function reanalyzeDecision(dec, btn) {
    btn.disabled = true;
    const res = await postJson("/api/decisions/" + encodeURIComponent(dec.decision_id) + "/reanalyze", {});
    btn.disabled = false;
    if (res.ok) delete decErr[dec.decision_id]; else decErr[dec.decision_id] = res.error;
    lastDecSig = ""; updateDecisions();
  }
  async function dismissDecision(dec, resume, btn) {
    btn.disabled = true;
    const res = await postJson("/api/decisions/" + encodeURIComponent(dec.decision_id) + "/dismiss", { resume });
    btn.disabled = false;
    if (res.ok) delete decErr[dec.decision_id]; else decErr[dec.decision_id] = res.error;
    lastDecSig = ""; updateDecisions();
  }

  // -- incidents panel
  function updateIncidents() {
    const panel = $("incidents-panel");
    const all = allIncidents();
    panel.hidden = !all.length;
    const sig = JSON.stringify([all.map((i) => [i.incident_id, i.status, i.summary, i.explanation, i.request,
      i.agent, i.avoid_radius_m, (i.anomalies || []).length]), selected, incErr, drawing ? drawing.id : null]);
    if (sig === lastIncSig) return;
    lastIncSig = sig;
    const open = $("incidents-open"), closed = $("incidents-closed");
    open.textContent = ""; closed.textContent = "";
    const opens = all.filter(isOpen), done = all.filter((i) => !isOpen(i)).slice(-5).reverse();
    const incCount = $("incidents-count");
    incCount.textContent = opens.length ? String(opens.length) : "";
    incCount.hidden = !opens.length;
    if (!opens.length && all.length) open.appendChild(el("p", "muted small", "No open incidents."));
    for (const inc of opens.slice().reverse()) open.appendChild(incidentCard(inc));
    const det = $("incidents-closed-wrap");
    det.hidden = !done.length;
    $("incidents-closed-sum").textContent = "Closed incidents (" + done.length + ")";
    for (const inc of done) {
      const row = el("div", "inc-closed");
      row.append(el("strong", null, inc.drone_id), el("span", "muted", " " + fmtTime(inc.opened_ts) + " "),
        el("span", "pill pill-muted", inc.status));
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
    acts.append(
      mk("Draw new itinerary", "primary", () => startDraw(inc.drone_id)),
      mk("Dismiss & resume", "", (b) => dismiss(inc, true, b)),
      mk("Dismiss, stay held", "secondary", (b) => dismiss(inc, false, b)));
    card.appendChild(acts);
    if (incErr[inc.incident_id]) card.appendChild(el("p", "inline-error", incErr[inc.incident_id]));
    return card;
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
    const inc = openIncidents().length, dec = openDecisions().length;
    const aw = snap ? snap.drones.filter(isAwaiting).length : 0;
    b.hidden = !inc && !dec && !aw;
    if (b.hidden) return;
    const parts = [];
    if (dec) parts.push(dec + (dec === 1 ? " swarm tactical decision pending" : " swarm tactical decisions pending"));
    if (inc) parts.push(inc + (inc === 1 ? " open incident" : " open incidents"));
    if (aw) parts.push(aw + (aw === 1 ? " drone awaiting an itinerary" : " drones awaiting an itinerary"));
    b.textContent = parts.join(" · ");
  }

  // pulsing rings need redraws between snapshots
  setInterval(() => {
    if (snap && (drawing || spawningSwarm || openIncidents().length || openDecisions().length || snap.drones.some(isAwaiting))) draw();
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
  $("op-mode").addEventListener("change", (e) => postJson("/api/mode", { mode: e.target.value }));
  $("chk-hide-truth").addEventListener("change", (e) => { hideTruth = !!e.target.checked; updateFleet(); draw(); });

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
