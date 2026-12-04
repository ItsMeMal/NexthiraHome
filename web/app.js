const $ = (s, root = document) => root.querySelector(s);
const $$ = (s, root = document) => Array.from(root.querySelectorAll(s));
const state = { filePath: "/", page: "overview", services: [], processes: [], storage: [], terminal: null, term: null, fitAddon: null, terminalObserver: null, cpu: [], memory: [], updateTimer: null };

function esc(v) { return String(v == null ? "" : v).replace(/[&<>"']/g, c => ({ "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;" }[c])); }
function bytes(v) {
  let n = Number(v || 0);
  if (n < 1024) return n + " B";
  const units = ["KB", "MB", "GB", "TB"]; let i = -1;
  do { n /= 1024; i++; } while (n >= 1024 && i < units.length - 1);
  return n.toFixed(n >= 10 ? 1 : 2) + " " + units[i];
}
function duration(v) {
  let n = Math.max(0, Math.floor(v || 0)), d = Math.floor(n / 86400); n %= 86400;
  const h = Math.floor(n / 3600); n %= 3600;
  const m = Math.floor(n / 60);
  return [d ? d + "d" : "", h ? h + "h" : "", m + "m"].filter(Boolean).join(" ");
}
function toast(message, error) {
  const el = document.createElement("div");
  el.className = "toast" + (error ? " error" : "");
  el.textContent = message;
  $("#toast-region").append(el);
  setTimeout(() => el.remove(), 4200);
}
async function api(path, options) {
  options = options || {};
  const headers = Object.assign({}, options.headers || {});
  if (options.method && options.method !== "GET") headers["X-Requested-With"] = "NexthiraHome";
  if (options.body && typeof options.body !== "string") {
    headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(options.body);
  }
  const response = await fetch(path, Object.assign({ credentials: "same-origin" }, options, { headers }));
  let data = {};
  try { data = await response.json(); } catch (_) {}
  if (response.status === 401 && path !== "/api/login") { showLogin(); throw new Error("Session expired. Sign in again."); }
  if (!response.ok) throw new Error(data.detail || ("Request failed (" + response.status + ")"));
  return data;
}
function showLogin() {
  $("#app-view").classList.add("hidden");
  $("#login-view").classList.remove("hidden");
  if (state.terminal) { state.terminal.close(); state.terminal = null; }
  $("#login-password").focus();
}
function showApp() {
  $("#login-view").classList.add("hidden");
  $("#app-view").classList.remove("hidden");
  refreshAll();
}
function setBar(id, v) { const el = $(id); if (el) el.style.width = Math.max(0, Math.min(100, Number(v || 0))) + "%"; }
function drawSpark(id, values) {
  if (values.length < 2) return;
  const max = Math.max(100, ...values), min = Math.min(0, ...values);
  const points = values.map((v, i) => (i ? "L" : "M") + (i * 180 / (values.length - 1)).toFixed(1) + " " + (28 - ((v - min) / (max - min || 1)) * 22).toFixed(1));
  $(id).setAttribute("d", points.join(" "));
}
function renderOverview(d) {
  $("#sidebar-host").textContent = d.hostname;
  $("#host-name").textContent = d.hostname;
  $("#terminal-host").textContent = d.hostname;
  $("#host-platform").textContent = d.platform + " · " + d.architecture;
  $("#cpu-value").textContent = Math.round(d.cpu.percent);
  $("#cpu-cores").textContent = d.cpu.cores + " logical cores";
  setBar("#cpu-bar", d.cpu.percent);
  $("#memory-value").textContent = Math.round(d.memory.percent);
  $("#memory-detail").textContent = bytes(d.memory.used) + " / " + bytes(d.memory.total);
  setBar("#memory-bar", d.memory.percent);
  $("#temperature-value").textContent = d.temperature == null ? "—" : Number(d.temperature).toFixed(1);
  $("#temperature-state").textContent = d.temperature == null ? "Sensor unavailable" : d.temperature < 65 ? "Thermal state · normal" : d.temperature < 80 ? "Thermal state · warm" : "Thermal state · high";
  $("#temperature-indicator").style.background = d.temperature == null ? "#708090" : d.temperature < 65 ? "var(--cyan)" : d.temperature < 80 ? "var(--amber)" : "var(--red)";
  $("#disk-value").textContent = Math.round(d.root_disk.percent);
  $("#disk-detail").textContent = bytes(d.root_disk.free) + " available";
  setBar("#disk-bar", d.root_disk.percent);
  $("#uptime-value").textContent = duration(d.uptime_seconds);
  $("#core-count").textContent = d.cpu.cores;
  $("#architecture-value").textContent = d.architecture;
  $("#last-updated").textContent = "Updated " + new Date().toLocaleTimeString();
  $("#sidebar-led").classList.remove("offline");
  state.cpu.push(d.cpu.percent); state.cpu = state.cpu.slice(-18);
  state.memory.push(d.memory.percent); state.memory = state.memory.slice(-18);
  drawSpark("#cpu-spark", state.cpu); drawSpark("#memory-spark", state.memory);
}
function renderNetwork(d) {
  const entries = (d.interfaces || []).filter(x => x.name !== "lo");
  $("#network-list").innerHTML = entries.map(x => '<div class="network-row"><span class="interface-icon">' + esc(x.name.slice(0,2).toUpperCase()) + '</span><div class="interface-meta"><strong>' + esc(x.name) + '</strong><small>' + esc(x.ipv4.join(" · ") || "No IPv4 address") + '</small></div><span class="interface-state ' + (x.up ? "" : "down") + '">' + (x.up ? "UP" : "DOWN") + '</span></div>').join("") || '<div class="loading-row">No network interfaces found.</div>';
  $("#rx-total").textContent = bytes(entries.reduce((a, x) => a + x.rx_bytes, 0));
  $("#tx-total").textContent = bytes(entries.reduce((a, x) => a + x.tx_bytes, 0));
}
function leafPartitions(devices) { return devices.filter(d => d.type === "part" || d.type === "lvm"); }
function renderOverviewStorage(devices) {
  const entries = leafPartitions(devices).filter(d => d.mountpoints.some(Boolean));
  $("#overview-storage").innerHTML = entries.slice(0, 4).map(d => {
    const mount = d.mountpoints.find(Boolean), usage = d.usage;
    return '<div class="disk-row"><div class="disk-row-top"><span class="disk-name"><i class="disk-dot"></i>' + esc(d.label || d.name) + '</span><small>' + bytes(d.size) + '</small></div><div class="disk-bar"><i style="width:' + (usage ? usage.percent : 0) + '%"></i></div><div class="disk-sub">' + esc(mount) + ' · ' + (usage ? bytes(usage.free) + " free" : esc(d.filesystem || "unavailable")) + '</div></div>';
  }).join("") || '<div class="loading-row">No mounted filesystems detected.</div>';
}
function renderStorage(devices) {
  state.storage = devices;
  const disks = devices.filter(d => d.type === "disk"), parts = leafPartitions(devices);
  $("#storage-summary").innerHTML = '<div class="page-stat"><small>PHYSICAL DEVICES</small><strong>' + disks.length + '</strong></div><div class="page-stat"><small>PARTITIONS</small><strong>' + parts.length + '</strong></div><div class="page-stat"><small>MOUNTED FILESYSTEMS</small><strong>' + parts.filter(d => d.mountpoints.some(Boolean)).length + '</strong></div>';
  $("#storage-device-list").innerHTML = devices.map(d => {
    const mount = d.mountpoints.find(Boolean), u = d.usage;
    const badges = (d.label ? '<span class="device-badge">LABEL · ' + esc(d.label) + '</span>' : "") +
      (d.uuid ? '<span class="device-badge">UUID · ' + esc(d.uuid.slice(0,14)) + '…</span>' : "") +
      '<span class="device-badge">' + esc(String(d.type).toUpperCase()) + '</span>' +
      (mount ? '<span class="device-badge">MOUNT · ' + esc(mount) + '</span>' : '<span class="device-badge">NOT MOUNTED</span>');
    let action = "";
    if (d.type !== "disk" && d.uuid) {
      if (mount && mount.indexOf("/mnt/nexthira/") === 0) action = '<button class="button button-quiet button-small" data-unmount="' + esc(mount) + '">Unmount</button>';
      else if (!mount) action = '<button class="button button-quiet button-small" data-mount="' + esc(d.uuid) + '">Mount to /mnt/nexthira</button>';
    }
    return '<article class="device-card"><div class="device-card-top"><div class="device-glyph"><svg class="icon"><use href="#i-harddrive"/></svg></div><div class="device-title"><strong>' + esc(d.path) + '</strong><small>' + esc([d.model,d.transport,d.filesystem].filter(Boolean).join(" · ") || d.type) + '</small></div><div class="device-size">' + bytes(d.size) + '</div></div><div class="device-badges">' + badges + '</div>' +
      (u ? '<div class="disk-bar" style="margin:12px 0 0 48px"><i style="width:' + u.percent + '%"></i></div><div class="disk-sub" style="margin-left:48px">' + bytes(u.used) + ' used · ' + bytes(u.free) + ' free · ' + u.percent + '%</div>' : "") +
      (action ? '<div class="device-actions">' + action + '</div>' : "") + '</article>';
  }).join("") || '<div class="loading-row">No block devices detected.</div>';
  $$("[data-mount]", $("#storage-device-list")).forEach(b => b.addEventListener("click", async () => {
    try { await api("/api/storage/mount", { method:"POST", body:{uuid:b.dataset.mount} }); toast("Filesystem mounted."); await loadStorage(); }
    catch(e) { toast(e.message, true); }
  }));
  $$("[data-unmount]", $("#storage-device-list")).forEach(b => b.addEventListener("click", async () => {
    if (!confirm("Unmount " + b.dataset.unmount + "?")) return;
    try { await api("/api/storage/unmount", { method:"POST", body:{mountpoint:b.dataset.unmount} }); toast("Filesystem unmounted."); await loadStorage(); }
    catch(e) { toast(e.message, true); }
  }));
}
function renderServices(services) {
  state.services = services;
  $("#service-count").textContent = services.length + " SERVICES";
  const active = services.filter(s => s.active === "active").slice(0,5);
  $("#overview-services").innerHTML = active.map(s => '<div class="service-short-row"><i class="service-status"></i><strong>' + esc(s.name) + '</strong><small>' + esc(s.sub) + '</small></div>').join("") || '<div class="loading-row">No active services reported.</div>';
  renderServiceList();
}
function renderServiceList() {
  const query = ($("#service-search").value || "").toLowerCase();
  const rows = state.services.filter(s => (s.name + " " + s.description + " " + s.active).toLowerCase().includes(query));
  $("#service-list").innerHTML = rows.map(s => {
    const active = s.active === "active", failed = s.active === "failed";
    return '<div class="service-row"><i class="service-dot ' + (failed ? "failed" : active ? "" : "off") + '"></i><div class="service-main"><strong>' + esc(s.name) + '</strong><small>' + esc(s.description) + '</small></div><span class="service-state ' + (active ? "" : "off") + '">' + esc(s.active.toUpperCase()) + '</span><div class="service-actions"><button data-service-action="restart" data-unit="' + esc(s.name) + '">Restart</button><button data-service-action="' + (active ? "stop" : "start") + '" data-unit="' + esc(s.name) + '">' + (active ? "Stop" : "Start") + '</button></div></div>';
  }).join("") || '<div class="loading-row">No matching services.</div>';
  $$("[data-service-action]", $("#service-list")).forEach(b => b.addEventListener("click", async () => {
    const action = b.dataset.serviceAction, unit = b.dataset.unit;
    if (action === "stop" && !confirm("Stop " + unit + "?")) return;
    b.disabled = true;
    try { await api("/api/services/" + encodeURIComponent(unit) + "/" + action, {method:"POST",body:{}}); toast(unit + ": " + action + " requested."); await loadServices(); }
    catch(e) { toast(e.message, true); } finally { b.disabled = false; }
  }));
}
function renderProcesses(processes, target) {
  state.processes = processes;
  const query = target === "#overview-processes" ? "" : ($("#process-search").value || "").toLowerCase();
  const rows = processes.filter(p => (p.name + " " + p.user + " " + p.pid).toLowerCase().includes(query)).slice(0, target === "#overview-processes" ? 6 : 30);
  $(target).innerHTML = rows.map(p => '<tr><td>' + esc(p.name || "—") + '</td><td><span class="mono">' + p.pid + '</span></td><td>' + esc(p.user) + '</td><td>' + bytes(p.memory) + '</td><td><span class="state-pill ' + (p.status === "running" ? "" : "inactive") + '">' + esc(p.status) + '</span></td></tr>').join("") || '<tr><td colspan="5" class="loading-row">No processes found.</td></tr>';
}
function renderUsers(users) {
  $("#user-list").innerHTML = users.map(u => {
    const admin = u.uid === 0 || u.groups.includes("sudo");
    const controls = u.uid !== 0 && u.username !== "mallssz" ?
      '<button data-user-action="lock" data-user="' + esc(u.username) + '">Lock</button><button data-user-action="unlock" data-user="' + esc(u.username) + '">Unlock</button><button class="delete" data-user-action="delete" data-user="' + esc(u.username) + '">Delete</button>' :
      '<span class="panel-mark">PROTECTED</span>';
    return '<div class="user-row"><div class="user-avatar">' + esc(u.username.slice(0,1).toUpperCase()) + '</div><div class="user-main"><strong>' + esc(u.username) + '</strong><small>UID ' + u.uid + ' · ' + esc(u.home) + ' · ' + esc(u.shell.split("/").pop()) + '</small></div><div class="user-tags">' + (admin ? '<span class="user-tag admin">ADMIN</span>' : '<span class="user-tag">USER</span>') + '<span class="user-tag">' + esc(u.groups.slice(0,2).join(", ") || "LOCAL") + '</span></div><div class="user-actions">' + controls + '</div></div>';
  }).join("") || '<div class="loading-row">No local accounts found.</div>';
  $$("[data-user-action]", $("#user-list")).forEach(b => b.addEventListener("click", async () => {
    const action = b.dataset.userAction, user = b.dataset.user;
    if (action === "delete" && !confirm("Delete " + user + " and remove its home directory?")) return;
    try { await api("/api/users/" + encodeURIComponent(user) + "/" + action, {method:"POST",body:{}}); toast("Account " + user + ": " + action + "."); await loadUsers(); }
    catch(e) { toast(e.message, true); }
  }));
}
function terminalStatus(connected) {
  $("#terminal-status").innerHTML = "<i></i> " + (connected ? "CONNECTED" : "DISCONNECTED");
  $("#terminal-status").classList.toggle("connected", connected);
}
function terminalSend(data) {
  if (state.terminal && state.terminal.readyState === WebSocket.OPEN) {
    state.terminal.send(JSON.stringify({type:"input",data:data}));
  }
}
function fitTerminal() {
  if (!state.term || !state.fitAddon) return;
  try { state.fitAddon.fit(); } catch (_) {}
}
function initTerminal() {
  if (state.term) { requestAnimationFrame(fitTerminal); return true; }
  const output = $("#terminal-output");
  if (!window.Terminal || !window.FitAddon || !window.FitAddon.FitAddon) {
    output.textContent = "Terminal renderer failed to load. Check access to the xterm.js CDN, then reload this page.";
    terminalStatus(false);
    return false;
  }
  const terminal = new window.Terminal({
    cursorBlink: true,
    convertEol: false,
    scrollback: 5000,
    fontSize: 12,
    lineHeight: 1.35,
    fontFamily: '"Cascadia Code", "JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, monospace',
    theme: {
      background: "#080d1e", foreground: "#d7def7",
      cursor: "#b9a8ff", cursorAccent: "#080d1e",
      selectionBackground: "#8976e888",
      black: "#11162b", red: "#df8095", green: "#83e3bd", yellow: "#e9c47d",
      blue: "#91b2ff", magenta: "#b9a8ff", cyan: "#83e7f3", white: "#dce4ff",
      brightBlack: "#7783a9", brightRed: "#ff9aaa", brightGreen: "#a5f1d2", brightYellow: "#f4d99e",
      brightBlue: "#b0c6ff", brightMagenta: "#d0c3ff", brightCyan: "#b3f5fa", brightWhite: "#f5f4ff"
    }
  });
  const fitAddon = new window.FitAddon.FitAddon();
  terminal.loadAddon(fitAddon);
  terminal.open(output);
  state.term = terminal;
  state.fitAddon = fitAddon;
  terminal.onData(terminalSend);
  terminal.onResize(({cols, rows}) => {
    if (state.terminal && state.terminal.readyState === WebSocket.OPEN) {
      state.terminal.send(JSON.stringify({type:"resize",cols:cols,rows:rows}));
    }
  });
  if (window.ResizeObserver) {
    state.terminalObserver = new ResizeObserver(() => requestAnimationFrame(fitTerminal));
    state.terminalObserver.observe(output);
  } else {
    window.addEventListener("resize", fitTerminal);
  }
  requestAnimationFrame(() => { fitTerminal(); terminal.focus(); });
  return true;
}
function connectTerminal() {
  if (state.terminal && (state.terminal.readyState === WebSocket.OPEN || state.terminal.readyState === WebSocket.CONNECTING)) return;
  if (!initTerminal()) return;
  const protocol = location.protocol === "https:" ? "wss:" : "ws:";
  const ws = new WebSocket(protocol + "//" + location.host + "/api/terminal");
  state.terminal = ws;
  ws.onopen = () => {
    terminalStatus(true);
    fitTerminal();
    if (state.term) {
      ws.send(JSON.stringify({type:"resize",cols:state.term.cols,rows:state.term.rows}));
      state.term.focus();
    }
  };
  ws.onmessage = e => { if (state.term) state.term.write(e.data); };
  ws.onclose = () => terminalStatus(false);
  ws.onerror = () => terminalStatus(false);
}

async function loadFiles(path) {
  const list = $("#file-list");
  list.innerHTML = '<div class="loading-row">Loading directory…</div>';
  try {
    const d = await api("/api/files?path=" + encodeURIComponent(path || state.filePath || "/"));
    state.filePath = d.path;
    if (state.page === "files") history.replaceState(null, "", "#/files?path=" + encodeURIComponent(d.path));
    $("#file-path-input").value = d.path;

    let current = "";
    const crumbs = ['<button type="button" data-file-path="/">ROOT</button>'];
    d.path.split("/").filter(Boolean).forEach(part => {
      current += "/" + part;
      crumbs.push('<span>/</span><button type="button" data-file-path="' + esc(current) + '">' + esc(part) + '</button>');
    });
    $("#file-breadcrumb").innerHTML = crumbs.join("");
    $$("[data-file-path]", $("#file-breadcrumb")).forEach(button => {
      button.addEventListener("click", () => loadFiles(button.dataset.filePath).catch(error => toast(error.message, true)));
    });

    const rows = [];
    if (d.parent !== null) {
      rows.push('<div class="file-row"><div class="file-name"><b>↰</b><button type="button" data-file-open="' + esc(d.parent) + '">..</button></div><span>—</span><span>—</span><span></span></div>');
    }
    for (const file of d.entries || []) {
      const directory = file.type === "directory";
      rows.push('<div class="file-row"><div class="file-name"><b class="' + (directory ? "folder" : "") + '">' +
        (directory ? "▰" : file.type === "symlink" ? "↗" : "▤") + '</b>' +
        (directory ? '<button type="button" data-file-open="' + esc(file.path) + '">' + esc(file.name) + '</button>' : '<span>' + esc(file.name) + '</span>') +
        '</div><span>' + (directory ? "—" : bytes(file.size)) + '</span><span>' +
        new Date(file.modified * 1000).toLocaleString() + '</span><span class="file-actions">' +
        '<button type="button" data-fact="download" data-name="' + esc(file.name) + '" ' + (directory ? "disabled" : "") + '>↓</button>' +
        '<button type="button" data-fact="rename" data-name="' + esc(file.name) + '">Rename</button>' +
        '<button type="button" class="file-delete" data-fact="delete" data-name="' + esc(file.name) + '">Delete</button></span></div>');
    }
    list.innerHTML = rows.join("") || '<div class="file-empty">This directory is empty.</div>';
    $$("[data-file-open]", list).forEach(button => {
      button.addEventListener("click", () => loadFiles(button.dataset.fileOpen).catch(error => toast(error.message, true)));
    });
    $$("[data-fact]", list).forEach(button => {
      button.addEventListener("click", () => fileAction(button.dataset.fact, button.dataset.name));
    });
  } catch (error) {
    list.innerHTML = '<div class="file-empty file-error">' + esc(error.message || "Unable to load this directory.") + '</div>';
    throw error;
  }
}
async function fileAction(action,name){
 const path=state.filePath+(state.filePath==="/"?"":"/")+name;
 if(action==="download"){const r=await fetch("/api/files/download?path="+encodeURIComponent(path),{credentials:"same-origin"});if(!r.ok){toast("Download failed.",true);return;}const blob=await r.blob(),a=document.createElement("a");a.href=URL.createObjectURL(blob);a.download=name;a.click();URL.revokeObjectURL(a.href);return;}
 if(action==="delete"){if(!confirm('Delete "'+name+'"? Folders must be empty.'))return;try{await api("/api/files/delete",{method:"POST",body:{directory:state.filePath,name}});toast("Deleted.");await loadFiles(state.filePath);}catch(e){toast(e.message,true);}return;}
 const next=prompt("New name:",name);if(!next||next===name)return;try{await api("/api/files/rename",{method:"POST",body:{directory:state.filePath,name,new_name:next}});toast("Renamed.");await loadFiles(state.filePath);}catch(e){toast(e.message,true);}
}
async function uploadFiles(list){for(const f of Array.from(list||[])){const u="/api/files/upload?directory="+encodeURIComponent(state.filePath)+"&filename="+encodeURIComponent(f.name);const r=await fetch(u,{method:"POST",credentials:"same-origin",headers:{"X-Requested-With":"NexthiraHome","Content-Type":"application/octet-stream"},body:f});let d={};try{d=await r.json();}catch(_){}if(!r.ok)throw new Error(d.detail||"Upload failed.");}toast("Upload complete.");await loadFiles(state.filePath);}

async function loadStorage() {
  const d = await api("/api/storage"); renderStorage(d.devices || []); renderOverviewStorage(d.devices || []);
}
async function loadServices() { const d = await api("/api/services"); renderServices(d.services || []); }
async function loadProcesses() { const d = await api("/api/processes"); renderProcesses(d.processes || [], "#process-list"); }
async function loadLogs() {
  const d = await api("/api/logs?lines=" + $("#log-lines").value);
  $("#log-output").textContent = d.lines.join("\n") || "No journal entries returned.";
}
async function loadUsers() { const d = await api("/api/users"); renderUsers(d.users || []); }
async function loadSystem() {
  const d = await api("/api/system/info");
  const pretty = (d.os_release.match(/PRETTY_NAME="([^"]+)"/) || [,"Unknown OS"])[1];
  const rows = [["HOSTNAME",d.hostname],["OPERATING SYSTEM",pretty],["KERNEL",d.kernel],["ARCHITECTURE",d.architecture],["PYTHON",d.python],["PACKAGE MANAGER",d.package_manager]];
  $("#system-details").innerHTML = rows.map(r => '<div class="setting-row"><span>' + r[0] + '</span><strong>' + esc(r[1]) + '</strong></div>').join("");
  $("#kernel-value").textContent = d.kernel; $("#footer-kernel").textContent = d.kernel; $("#terminal-host").textContent = d.hostname; $("#host-platform").textContent = pretty;
}
async function refreshAll() {
  try {
    const results = await Promise.all([api("/api/overview"),api("/api/storage"),api("/api/network"),api("/api/services"),api("/api/processes")]);
    renderOverview(results[0]); renderStorage(results[1].devices || []); renderOverviewStorage(results[1].devices || []);
    renderNetwork(results[2]); renderServices(results[3].services || []); renderProcesses(results[4].processes || [], "#overview-processes");
  } catch(e) { $("#sidebar-led").classList.add("offline"); toast(e.message, true); }
}
const ROUTABLE_PAGES = new Set(["overview","storage","files","services","processes","logs","terminal","users","settings"]);
function readRoute() {
  const raw = location.hash.replace(/^#\/?/, "");
  const [pagePart, queryPart] = raw.split("?");
  const page = ROUTABLE_PAGES.has(pagePart) ? pagePart : "overview";
  const params = new URLSearchParams(queryPart || "");
  return { page, filePath: page === "files" ? (params.get("path") || "/") : null };
}
async function navigate(page, options) {
  options = options || {};
  if (!ROUTABLE_PAGES.has(page) || !$("#page-" + page)) page = "overview";
  if (options.updateUrl !== false) {
    const route = page === "files"
      ? "#/files?path=" + encodeURIComponent(state.filePath || "/")
      : "#/" + page;
    if (location.hash !== route) history.pushState(null, "", route);
  }
  state.page = page;
  $$(".nav-item").forEach(b => b.classList.toggle("active", b.dataset.page === page));
  $$(".page-view").forEach(v => v.classList.toggle("active", v.id === "page-" + page));
  const names = {overview:"Overview",storage:"Storage",files:"File manager",services:"Services",processes:"Processes",logs:"System logs",terminal:"Terminal",users:"Users",settings:"System"};
  $("#breadcrumb-current").textContent = names[page] || page;
  $("#sidebar").classList.remove("open");
  try {
    if (page === "storage") await loadStorage();
    if (page === "files") await loadFiles(options.filePath || state.filePath || "/");
    if (page === "services") await loadServices();
    if (page === "processes") await loadProcesses();
    if (page === "logs") await loadLogs();
    if (page === "users") await loadUsers();
    if (page === "settings") { await loadSystem(); await pollUpdate(); }
    if (page === "terminal") connectTerminal();
  } catch(e) { toast(e.message, true); }
}
async function power(action) {
  const verb = action === "reboot" ? "restart" : "shut down";
  if (!confirm("Are you sure you want to " + verb + " the server?")) return;
  try { await api("/api/system/power/" + action, {method:"POST",body:{}}); toast("Server " + verb + " requested.", true); }
  catch(e) { toast(e.message, true); }
}
async function pollUpdate() {
  try {
    const d = await api("/api/system/update");
    $("#update-output").textContent = (d.output || []).join("\n") || "No update task has been started.";
    $("#run-update").disabled = d.running;
    $("#run-update").textContent = d.running ? "Updating packages…" : "Check & install updates";
    if (d.running && state.page === "settings") { clearTimeout(state.updateTimer); state.updateTimer = setTimeout(pollUpdate, 2500); }
  } catch(e) { $("#update-output").textContent = e.message; }
}
async function startUpdate() {
  if (!confirm("Run apt-get update and upgrade all installed packages? This can take a while.")) return;
  $("#run-update").disabled = true;
  try { await api("/api/system/update", {method:"POST",body:{}}); toast("Package update started."); await pollUpdate(); }
  catch(e) { toast(e.message, true); $("#run-update").disabled = false; }
}

$("#login-form").addEventListener("submit", async e => {
  e.preventDefault(); $("#login-error").textContent = ""; $(".login-submit").disabled = true;
  try { await api("/api/login", {method:"POST",body:{password:$("#login-password").value}}); $("#login-password").value = ""; showApp(); const route = readRoute(); await navigate(route.page, {updateUrl:false, filePath:route.filePath}); }
  catch(err) { $("#login-error").textContent = err.message; }
  finally { $(".login-submit").disabled = false; }
});
$("#toggle-password").addEventListener("click", () => {
  const input = $("#login-password"); input.type = input.type === "password" ? "text" : "password";
  $("#toggle-password").textContent = input.type === "password" ? "SHOW" : "HIDE";
});
$("#logout-button").addEventListener("click", async () => { try { await api("/api/logout",{method:"POST",body:{}}); } catch(_) {} showLogin(); });
$$(".nav-item").forEach(b => b.addEventListener("click", () => navigate(b.dataset.page)));
window.addEventListener("hashchange", () => { const route = readRoute(); navigate(route.page, {updateUrl:false, filePath:route.filePath}); });
window.addEventListener("popstate", () => { const route = readRoute(); navigate(route.page, {updateUrl:false, filePath:route.filePath}); });
$$("[data-go]").forEach(b => b.addEventListener("click", () => navigate(b.dataset.go)));
$("#refresh-button").addEventListener("click", () => state.page === "overview" ? refreshAll() : navigate(state.page));
$("#mobile-menu").addEventListener("click", () => $("#sidebar").classList.add("open"));
$("#sidebar-close").addEventListener("click", () => $("#sidebar").classList.remove("open"));
$("#power-trigger").addEventListener("click", () => $("#power-menu").classList.toggle("hidden"));
document.addEventListener("click", e => {
  if (!e.target.closest(".power-wrap")) $("#power-menu").classList.add("hidden");
  const btn = e.target.closest("[data-power]"); if (btn) power(btn.dataset.power);
});
$("#services-refresh").addEventListener("click", loadServices);
$("#service-search").addEventListener("input", renderServiceList);
$("#storage-refresh").addEventListener("click", loadStorage);
$("#process-refresh").addEventListener("click", loadProcesses);
$("#process-search").addEventListener("input", () => renderProcesses(state.processes, "#process-list"));
$("#logs-refresh").addEventListener("click", loadLogs);
$("#log-lines").addEventListener("change", loadLogs);
$("#users-refresh").addEventListener("click", loadUsers);
$("#run-update").addEventListener("click", startUpdate);
$("#password-form").addEventListener("submit", async e => {
  e.preventDefault();
  const current = $("#current-dashboard-password").value;
  const next = $("#new-dashboard-password").value;
  try {
    await api("/api/security/password", {method:"POST",body:{current_password:current,new_password:next}});
    $("#password-form").reset();
    toast("Dashboard password updated.");
  } catch(err) { toast(err.message, true); }
});

$("#terminal-reconnect").addEventListener("click", connectTerminal);
$("#terminal-clear").addEventListener("click", () => { if (state.term) state.term.clear(); });
$("#add-user-open").addEventListener("click", () => $("#user-modal").classList.remove("hidden"));
$("#user-modal-close").addEventListener("click", () => $("#user-modal").classList.add("hidden"));
$("#user-cancel").addEventListener("click", () => $("#user-modal").classList.add("hidden"));
$("#user-form").addEventListener("submit", async e => {
  e.preventDefault();
  try {
    await api("/api/users",{method:"POST",body:{username:$("#new-username").value.trim(),password:$("#new-password").value,admin:$("#new-admin").checked}});
    $("#user-form").reset(); $("#user-modal").classList.add("hidden"); toast("User account created."); await loadUsers();
  } catch(err) { toast(err.message,true); }
});
setInterval(() => { $("#clock").textContent = new Date().toLocaleTimeString([], {hour12:false}); }, 1000);
setInterval(() => { if (state.page === "overview" && !$("#app-view").classList.contains("hidden")) refreshAll(); }, 5000);
(async function init() { try { await api("/api/session"); showApp(); const route = readRoute(); await navigate(route.page, {updateUrl:false, filePath:route.filePath}); } catch(_) { showLogin(); } })();

$("#file-refresh").addEventListener("click",()=>loadFiles(state.filePath).catch(e=>toast(e.message,true)));
$("#file-go").addEventListener("click",()=>loadFiles($("#file-path-input").value).catch(e=>toast(e.message,true)));
$("#file-path-input").addEventListener("keydown",e=>{if(e.key==="Enter")$("#file-go").click();});
$("#file-new-folder").addEventListener("click",async()=>{const name=prompt("Folder name:");if(!name)return;try{await api("/api/files/mkdir",{method:"POST",body:{directory:state.filePath,name}});toast("Folder created.");await loadFiles(state.filePath);}catch(e){toast(e.message,true);}});
$("#file-upload").addEventListener("click",()=>$("#file-upload-input").click());
$("#file-upload-input").addEventListener("change",async e=>{try{await uploadFiles(e.target.files);}catch(err){toast(err.message,true);}finally{e.target.value="";}});
