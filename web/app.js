const $ = (s, root = document) => root.querySelector(s);
const $$ = (s, root = document) => Array.from(root.querySelectorAll(s));
const state = { filePath: "/", page: "overview", services: [], processes: [], storage: [], terminal: null, term: null, fitAddon: null, terminalObserver: null, cpu: [], memory: [], updateTimer: null, databaseSnapshot: null, databaseInstallTimer: null, appStoreData: null, appInstallTarget: null, appStorePollTimer: null, chartMode: "all", appCategory: "Semua", overviewAppsLoaded: false };

function esc(v) { return String(v == null ? "" : v).replace(/[&<>"']/g, c => ({ "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;" }[c])); }

const APP_VISUALS={"uptime-kuma":{bg:"linear-gradient(135deg,#22C55E,#0D9488)",icon:"i-pulse"},"jellyfin":{bg:"linear-gradient(135deg,#3B82F6,#06B6D4)",icon:"i-play"},"pihole":{bg:"linear-gradient(135deg,#F43F5E,#E11D48)",icon:"i-shield"},"filebrowser":{bg:"linear-gradient(135deg,#F59E0B,#EA5800)",icon:"i-folder"},"vaultwarden":{bg:"linear-gradient(135deg,#0EA5E9,#2563EB)",icon:"i-lock"},"portainer":{bg:"linear-gradient(135deg,#14B8A6,#0284C7)",icon:"i-box"}};
function appSquircle(id,icon,size){const v=APP_VISUALS[id],s=size||"";return v?'<span class="app-squircle '+s+'" style="background:'+v.bg+';"><svg class="icon !w-5 !h-5"><use href="#'+v.icon+'"/></svg></span>':'<span class="app-squircle '+s+'" style="background:linear-gradient(135deg,var(--accent),var(--accent-2));">'+(icon?'<span class="text-[20px]">'+esc(icon)+'</span>':'<svg class="icon !w-5 !h-5"><use href="#i-grid"/></svg>')+'</span>';}
function serviceVisual(unit){const n=String(unit||"").toLowerCase();if(n.includes("cloudflared"))return{icon:"i-cloud",bg:"rgba(245,158,11,.16)",fg:"#F59E0B"};if(n.includes("docker"))return{icon:"i-box",bg:"rgba(14,165,233,.16)",fg:"#0EA5E9"};if(n.includes("maria")||n.includes("mysql")||n.includes("postgres"))return{icon:"i-database",bg:"rgba(16,185,129,.16)",fg:"#10B981"};if(n.includes("nginx")||n.includes("caddy"))return{icon:"i-wifi",bg:"rgba(20,184,166,.16)",fg:"#14B8A6"};if(n.includes("ssh"))return{icon:"i-terminal",bg:"rgba(148,163,184,.18)",fg:"var(--text)"};if(n.includes("tailscale"))return{icon:"i-shield",bg:"rgba(59,130,246,.16)",fg:"#3B82F6"};if(n.includes("fail2ban"))return{icon:"i-lock",bg:"rgba(244,63,94,.16)",fg:"#F43F5E"};return{icon:"i-layers",bg:"var(--accent-soft)",fg:"var(--accent-text)"};}
const AVATAR_GRADS=["linear-gradient(135deg,#3B82F6,#06B6D4)","linear-gradient(135deg,#10B981,#14B8A6)","linear-gradient(135deg,#F59E0B,#F97316)","linear-gradient(135deg,#F43F5E,#FB7185)","linear-gradient(135deg,#0EA5E9,#2563EB)"];
function bindServiceButtons(selector){$(selector+" [data-service-action]").forEach(b=>b.onclick=async()=>{const action=b.dataset.serviceAction,unit=b.dataset.unit;if(action==="stop"&&!confirm("Matikan "+unit.replace(/\\.service$/,"")+"?"))return;b.disabled=true;try{await api("/api/services/"+encodeURIComponent(unit)+"/"+action,{method:"POST",body:{}});toast(unit.replace(/\\.service$/,"")+" berhasil di-"+(action==="start"?"nyalakan":action==="stop"?"matikan":"restart")+".");await loadServices();}catch(e){toast(e.message,true);}finally{b.disabled=false;}});}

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
  const raw = await response.text();
  let data = {};
  try { data = raw ? JSON.parse(raw) : {}; } catch (_) {}
  if (response.status === 401 && path !== "/api/login") { showLogin(); throw new Error("Session expired. Sign in again."); }
  if (!response.ok) {
    const detail = data.detail || data.message || raw.trim();
    throw new Error(detail ? String(detail).slice(0, 1200) : ("Request failed (" + response.status + ")"));
  }
  return data;
}
function showLogin(){
 document.body.classList.remove("nexthira-session-active");$("#app-view").classList.add("hidden");$("#login-view").classList.remove("hidden");state.overviewAppsLoaded=false;state.appStoreData=null;
 if(state.terminal){state.terminal.close();state.terminal=null;}$("#login-password").focus();
}
function showApp(){
 document.body.classList.add("nexthira-session-active");$("#login-view").classList.add("hidden");$("#app-view").classList.remove("hidden");refreshAll();loadOverviewApps().catch(()=>{});
}
function setBar(id, v) { const el = $(id); if (el) el.style.width = Math.max(0, Math.min(100, Number(v || 0))) + "%"; }
const UI_PREFS_KEY = "nexthira_home_ui_prefs_v1";
function readUIPrefs() { try { return JSON.parse(localStorage.getItem(UI_PREFS_KEY) || "{}"); } catch (_) { return {}; } }
function saveUIPrefs(patch) { try { localStorage.setItem(UI_PREFS_KEY, JSON.stringify(Object.assign({}, readUIPrefs(), patch))); } catch (_) {} }
window.applyTheme = function(theme) {
  const value = theme === "light" ? "light" : "dark";
  document.documentElement.setAttribute("data-theme", value);
  const meta = $("#meta-theme-color");
  if (meta) meta.setAttribute("content", value === "dark" ? "#0A0E14" : "#F2F5FA");
  const sun = $("#theme-icon-sun"), moon = $("#theme-icon-moon");
  if (sun) sun.style.display = value === "dark" ? "block" : "none";
  if (moon) moon.style.display = value === "dark" ? "none" : "block";
  $("#pref-theme-dark")?.classList.toggle("btn-primary", value === "dark");
  $("#pref-theme-light")?.classList.toggle("btn-primary", value === "light");
  saveUIPrefs({theme:value});
};
window.applyAccent = function(accent) {
  const allowed = ["blue","emerald","teal","amber","coral"];
  const value = allowed.includes(accent) ? accent : "blue";
  document.documentElement.setAttribute("data-accent", value);
  $$("#accent-grid [data-acc]").forEach(button => button.classList.toggle("btn-primary", button.dataset.acc === value));
  saveUIPrefs({accent:value});
};

function initShell() {
  const prefs = readUIPrefs();
  window.applyTheme(prefs.theme || document.documentElement.getAttribute("data-theme") || "dark");
  window.applyAccent(prefs.accent || document.documentElement.getAttribute("data-accent") || "blue");

  const moreTrigger = $("#more-trigger"), moreMenu = $("#more-menu");
  moreTrigger?.addEventListener("click", event => { event.stopPropagation(); moreMenu?.classList.toggle("hidden"); });
  document.addEventListener("click", event => {
    if (!event.target.closest("#more-trigger") && !event.target.closest("#more-menu")) moreMenu?.classList.add("hidden");
  });

  const sheet = $("#mob-sheet-backdrop");
  const closeSheet = () => { if (sheet) { sheet.classList.add("hidden"); sheet.classList.remove("flex"); } };
  $("#mob-more-btn")?.addEventListener("click", () => { if (sheet) { sheet.classList.remove("hidden"); sheet.classList.add("flex"); } });
  $("#mob-sheet-close")?.addEventListener("click", closeSheet);
  sheet?.addEventListener("click", event => { if (event.target === sheet) closeSheet(); });
  $("#theme-toggle-btn")?.addEventListener("click", () => window.applyTheme(document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark"));

  const commandModal = $("#cmd-modal"), commandInput = $("#cmd-input"), commandList = $("#cmd-list");
  const commandPages = [
    ["overview","Beranda"],["apps","Aplikasi"],["files","File"],["storage","Disk"],["services","Servis"],
    ["terminal","Terminal"],["network","Jaringan"],["monitoring","Riwayat & Alert"],["processes","Proses"],
    ["logs","Log Sistem"],["databases","Database"],["backups","Backup"],["users","Pengguna"],["settings","Pengaturan"]
  ];
  const closeCommand = () => { commandModal?.classList.add("hidden"); commandModal?.classList.remove("flex"); };
  const renderCommands = () => {
    if (!commandList) return;
    const query = (commandInput?.value || "").trim().toLowerCase();
    const results = commandPages.filter(([key,label]) => (key + " " + label).toLowerCase().includes(query));
    commandList.innerHTML = results.map(([key,label]) =>
      '<button type="button" data-command-page="' + key + '" class="w-full flex items-center justify-between gap-3 px-3.5 py-3 rounded-2xl text-left text-[13px] font-semibold hover:bg-[var(--surface-2)]">' +
      label + '<span class="text-[11px]" style="color:var(--text-3)">Buka ↗</span></button>'
    ).join("") || '<p class="p-4 text-[13px]" style="color:var(--text-3)">Tidak ada halaman yang cocok.</p>';
  };
  $("#cmd-trigger")?.addEventListener("click", () => {
    commandModal?.classList.remove("hidden"); commandModal?.classList.add("flex");
    if (commandInput) { commandInput.value = ""; renderCommands(); commandInput.focus(); }
  });
  $("#cmd-close")?.addEventListener("click", closeCommand);
  commandInput?.addEventListener("input", renderCommands);
  commandList?.addEventListener("click", event => {
    const button = event.target.closest("[data-command-page]");
    if (!button) return;
    closeCommand(); navigate(button.dataset.commandPage);
  });
  commandModal?.addEventListener("click", event => { if (event.target === commandModal) closeCommand(); });
  document.addEventListener("keydown", event => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
      event.preventDefault(); commandModal?.classList.remove("hidden"); commandModal?.classList.add("flex");
      renderCommands(); commandInput?.focus();
    }
    if (event.key === "Escape") { closeCommand(); moreMenu?.classList.add("hidden"); closeSheet(); }
  });

  $("#copy-ip-btn")?.addEventListener("click", async () => {
    const value = $("#host-ip")?.textContent?.trim();
    if (!value || value === "IP tidak tersedia") return toast("Alamat IP belum tersedia.", true);
    try { await navigator.clipboard.writeText(value); toast("Alamat IP disalin."); }
    catch (_) { toast("Browser tidak mengizinkan penyalinan otomatis.", true); }
  });
  $("#logs-download")?.addEventListener("click", () => {
    const value = $("#log-output")?.textContent || "";
    const url = URL.createObjectURL(new Blob([value], {type:"text/plain"}));
    const anchor = document.createElement("a"); anchor.href = url;
    anchor.download = "nexthira-system.log"; anchor.click(); URL.revokeObjectURL(url);
  });
  $$("#ov-chart-mode [data-cmode]").forEach(button => button.addEventListener("click", () => {
    state.chartMode = button.dataset.cmode || "all";
    $$("#ov-chart-mode [data-cmode]").forEach(item => {
      const active = item === button;
      item.style.background = active ? "var(--accent-soft)" : "transparent";
      item.style.color = active ? "var(--accent-text)" : "var(--text-2)";
    });
    drawOverviewChart();
  }));
  window.addEventListener("resize", drawOverviewChart);
}

function setRing(selector, value) {
  const element = $(selector);
  if (!element) return;
  const circumference = 2 * Math.PI * 33;
  const percent = Math.max(0, Math.min(100, Number(value || 0)));
  element.style.strokeDasharray = String(circumference);
  element.style.strokeDashoffset = String(circumference * (1 - percent / 100));
}
function drawOverviewChart() {
  const canvas = $("#ov-chart-canvas");
  if (!canvas) return;
  const bounds = canvas.getBoundingClientRect();
  const width = Math.max(280, Math.floor(bounds.width || 600));
  const height = Math.max(120, Math.floor(bounds.height || 190));
  const ratio = Math.min(window.devicePixelRatio || 1, 2);
  canvas.width = Math.floor(width * ratio); canvas.height = Math.floor(height * ratio);
  const context = canvas.getContext("2d");
  if (!context) return;
  context.setTransform(ratio, 0, 0, ratio, 0, 0);
  context.clearRect(0, 0, width, height);
  const style = getComputedStyle(document.documentElement);
  context.strokeStyle = style.getPropertyValue("--line").trim() || "rgba(148,163,184,.2)";
  context.lineWidth = 1; context.setLineDash([4,6]);
  for (let i = 1; i < 4; i++) {
    const y = height * i / 4;
    context.beginPath(); context.moveTo(0,y); context.lineTo(width,y); context.stroke();
  }
  context.setLineDash([]);
  const draw = (values, color) => {
    if (!values || values.length < 2) return;
    const series = values.slice(-18), step = width / (series.length - 1);
    context.beginPath();
    series.forEach((value,index) => {
      const x = index * step;
      const y = height - 8 - (Math.max(0,Math.min(100,Number(value)||0))/100)*(height-16);
      if (index === 0) context.moveTo(x,y); else context.lineTo(x,y);
    });
    context.strokeStyle = color; context.lineWidth = 2.4;
    context.lineCap = "round"; context.lineJoin = "round"; context.stroke();
  };
  const accent = style.getPropertyValue("--accent").trim() || "#3B82F6";
  if (state.chartMode !== "mem") draw(state.cpu, accent);
  if (state.chartMode !== "cpu") draw(state.memory, "#0EA5E9");
}
function drawSpark(id, values) {
  if (values.length < 2 || !$(id)) return;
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
  setRing("#ring-cpu", d.cpu.percent);
  setRing("#ring-mem", d.memory.percent);
  setRing("#ring-disk", d.root_disk.percent);
  setRing("#ring-temp", d.temperature == null ? 0 : Math.min(100, Math.max(0, d.temperature)));
  $("#uptime-value").textContent = duration(d.uptime_seconds);
  $("#core-count").textContent = d.cpu.cores;
  $("#architecture-value").textContent = d.architecture;
  $("#last-updated").textContent = "Updated " + new Date().toLocaleTimeString();
  $("#sidebar-led").classList.remove("offline");
  state.cpu.push(d.cpu.percent); state.cpu = state.cpu.slice(-18);
  state.memory.push(d.memory.percent); state.memory = state.memory.slice(-18);
  drawSpark("#cpu-spark", state.cpu); drawSpark("#memory-spark", state.memory); drawOverviewChart();
}
function renderNetwork(d){
 const entries=(d.interfaces||[]).filter(x=>x.name!=="lo");
 $("#network-list").innerHTML=entries.map(x=>{const tunnel=String(x.name).includes("tailscale");return '<div class="flex items-center justify-between gap-2.5 p-3 rounded-2xl transition-colors hover:bg-[var(--surface-hover)]" style="background:var(--surface-2);"><div class="flex items-center gap-3 min-w-0"><span class="w-9 h-9 rounded-[13px] flex items-center justify-center shrink-0" style="background:'+(tunnel?"var(--accent-soft)":"var(--ok-soft)")+';color:'+(tunnel?"var(--accent-text)":"var(--ok)")+';"><svg class="icon !w-4 !h-4"><use href="#'+(tunnel?"i-shield":"i-wifi")+'"/></svg></span><div class="min-w-0"><div class="font-semibold text-[13.5px]">'+esc(x.name)+'</div><div class="font-mono text-[11.5px] truncate" style="color:var(--text-3);">'+esc((x.ipv4||[]).join(" • ")||"Belum ada IP")+'</div></div></div><span class="pill '+(x.up?"pill-ok":"pill-bad")+'">'+(x.up?"Terhubung":"Putus")+'</span></div>';}).join("")||'<div class="text-[13px] py-3" style="color:var(--text-3);">Tidak ada antarmuka aktif.</div>';
 $("#rx-total").textContent=bytes(entries.reduce((a,x)=>a+x.rx_bytes,0));$("#tx-total").textContent=bytes(entries.reduce((a,x)=>a+x.tx_bytes,0));const ip=$("#host-ip");if(ip)ip.textContent=entries.flatMap(x=>x.ipv4||[]).find(x=>!String(x).startsWith("127."))||"IP tidak tersedia";
}
function leafPartitions(devices) { return devices.filter(d => d.type === "part" || d.type === "lvm"); }
function renderOverviewStorage(devices){
 const rows=(devices||[]).filter(x=>(x.type==="part"||x.type==="lvm")&&(x.mountpoints||[]).some(Boolean));
 $("#overview-storage").innerHTML=rows.slice(0,3).map(x=>{const p=x.usage?Number(x.usage.percent):0,g=p>=85?"linear-gradient(90deg,#EF4444,#F97316)":p>=70?"linear-gradient(90deg,#F59E0B,#FBBF24)":"linear-gradient(90deg,var(--accent),var(--accent-2))";return '<div class="p-3 rounded-2xl space-y-2" style="background:var(--surface-2);"><div class="flex items-center justify-between text-[13px]"><span class="font-semibold">'+esc(x.label||x.name)+' <span class="font-mono text-[11px] font-normal" style="color:var(--text-3);">'+esc((x.mountpoints||[]).find(Boolean)||"")+'</span></span><span class="pill !py-0.5 !px-2 !text-[11px] tabular" style="background:'+(p>=85?"var(--bad-soft)":"var(--accent-soft)")+';color:'+(p>=85?"var(--bad)":"var(--accent-text)")+';">'+p+'%</span></div><div class="meter !bg-black/15"><i style="width:'+p+'%;background:'+g+';"></i></div><div class="flex justify-between text-[11.5px]" style="color:var(--text-3);"><span>'+(x.usage?bytes(x.usage.used)+" terpakai":bytes(x.size))+'</span><span class="font-medium" style="color:var(--text-2);">'+(x.usage?bytes(x.usage.free)+" lega":"")+'</span></div></div>';}).join("")||'<div class="text-[13px]" style="color:var(--text-3);">Belum ada disk yang ter-mount.</div>';
}
function renderStorage(devices){
 state.storage=devices||[];const disks=state.storage.filter(x=>x.type==="disk"),parts=state.storage.filter(x=>x.type==="part"||x.type==="lvm"),mounted=parts.filter(x=>(x.mountpoints||[]).some(Boolean));
 $("#storage-summary").innerHTML=[["Disk fisik",disks.length,"var(--accent-text)"],["Partisi",parts.length,"var(--sky)"],["Terpasang",mounted.length,"var(--ok)"]].map(x=>'<div class="card card-hover p-4 sm:p-5 text-center"><div class="text-[12px] font-medium" style="color:var(--text-3);">'+x[0]+'</div><div class="text-[28px] font-extrabold mt-0.5 tabular" style="color:'+x[2]+';">'+x[1]+'</div></div>').join("");
 $("#storage-device-list").innerHTML=state.storage.map(x=>{const mount=(x.mountpoints||[]).find(Boolean),u=x.usage,disk=x.type==="disk";let a="";if(disk)a='<button class="btn btn-sm" data-smart="'+esc(x.path)+'">Cek SMART</button>';else if(x.uuid&&!mount)a='<button class="btn btn-sm" data-mount-uuid="'+esc(x.uuid)+'">Mount</button>';else if(x.uuid&&mount&&mount.startsWith("/mnt/"))a='<button class="btn btn-sm btn-danger" data-unmount-uuid="'+esc(x.uuid)+'" data-unmount="'+esc(mount)+'">Unmount</button>';return '<div class="p-4 rounded-[20px] border space-y-3 transition-colors hover:bg-[var(--surface-hover)]" style="border-color:var(--line);background:var(--surface-2);"><div class="flex flex-wrap items-center justify-between gap-3"><div class="flex items-center gap-3"><span class="w-10 h-10 rounded-[14px] flex items-center justify-center shrink-0" style="background:'+(disk?"var(--accent-soft)":"var(--sky-soft)")+';color:'+(disk?"var(--accent-text)":"var(--sky)")+';"><svg class="icon !w-5 !h-5"><use href="#i-harddrive"/></svg></span><div><div class="font-bold text-[14.5px]">'+esc(x.label||x.model||x.name)+' <span class="font-mono text-[12px] font-normal" style="color:var(--text-3);">'+esc(x.path)+'</span></div><div class="text-[12px]" style="color:var(--text-3);">'+esc([x.transport&&String(x.transport).toUpperCase(),x.filesystem].filter(Boolean).join(" • ")||(disk?"Disk fisik":x.type))+'</div></div></div><div class="flex items-center gap-2">'+(mount?'<span class="pill pill-accent">'+esc(mount)+'</span>':'<span class="pill pill-muted">Belum mount</span>')+'<strong class="text-[13.5px] tabular">'+bytes(x.size)+'</strong></div></div>'+(u?'<div class="meter"><i style="width:'+u.percent+'%;background:linear-gradient(90deg,var(--accent),var(--accent-2));"></i></div><div class="text-[12px]" style="color:var(--text-3);">'+bytes(u.used)+' terpakai • <strong style="color:var(--text-2);">'+bytes(u.free)+' kosong</strong> ('+u.percent+'%)</div>':"")+(a?'<div class="flex justify-end gap-2">'+a+'</div>':"")+'</div>';}).join("")||'<div class="p-10 text-center text-[13.5px]" style="color:var(--text-3);">Tidak ada perangkat penyimpanan.</div>';
 $("#storage-device-list [data-mount-uuid]").forEach(b=>b.addEventListener("click",async()=>{const uuid=b.dataset.mountUuid,mountpoint=prompt("Mountpoint di bawah /mnt:","/mnt/nexthira/"+uuid.slice(0,8));if(!mountpoint)return;const persistent=confirm("Mount otomatis setiap restart? Ini menambahkan entri UUID ke /etc/fstab.");try{await api("/api/storage/mount-config",{method:"POST",body:{action:"mount",uuid,mountpoint,persistent}});toast("Disk berhasil di-mount.");await loadStorage();}catch(e){toast(e.message,true);}}));
 $("#storage-device-list [data-unmount-uuid]").forEach(b=>b.addEventListener("click",async()=>{if(!confirm("Unmount "+b.dataset.unmount+" dan hapus entri fstab Nexthira bila ada?"))return;try{await api("/api/storage/mount-config",{method:"POST",body:{action:"unmount",uuid:b.dataset.unmountUuid,mountpoint:b.dataset.unmount,remove_persistent:true}});toast("Filesystem berhasil di-unmount.");await loadStorage();}catch(e){toast(e.message,true);}}));
 $("#storage-device-list [data-smart]").forEach(b=>b.addEventListener("click",()=>loadStorageSmart(b.dataset.smart).catch(e=>toast(e.message,true))));
}
function renderServices(services){
 state.services=services||[];$("#service-count").textContent=state.services.length+" servis";
 $("#overview-services").innerHTML=state.services.slice(0,5).map(s=>{const active=s.active==="active",v=serviceVisual(s.name);return '<div class="px-5 py-3.5 flex items-center justify-between gap-3 hover:bg-[var(--surface-2)] transition-colors"><div class="flex items-center gap-3 min-w-0"><span class="w-9 h-9 rounded-[13px] flex items-center justify-center shrink-0" style="background:'+v.bg+';color:'+v.fg+';"><svg class="icon !w-4 !h-4"><use href="#'+v.icon+'"/></svg></span><div class="min-w-0"><div class="font-semibold text-[13.5px] truncate">'+esc(s.name.replace(/\\.service$/,""))+'</div><div class="text-[11.5px] truncate" style="color:var(--text-3);">'+esc(s.description)+'</div></div></div><div class="flex items-center gap-2.5 shrink-0"><button class="btn btn-sm !p-2" data-service-action="restart" data-unit="'+esc(s.name)+'" title="Restart"><svg class="icon !w-3.5 !h-3.5"><use href="#i-refresh"/></svg></button><button class="toggle-btn '+(active?"on":"")+'" data-service-action="'+(active?"stop":"start")+'" data-unit="'+esc(s.name)+'" aria-label="'+(active?"Matikan ":"Nyalakan ")+esc(s.name)+'"></button></div></div>';}).join("")||'<div class="p-5 text-[13px]" style="color:var(--text-3);">Belum ada servis yang terdeteksi.</div>';
 bindServiceButtons("#overview-services");renderServiceList();
}
function renderServiceList(){
 const q=($("#service-search").value||"").toLowerCase(),rows=state.services.filter(s=>(s.name+" "+s.description+" "+s.active).toLowerCase().includes(q));
 $("#service-list").innerHTML=rows.map(s=>{const active=s.active==="active",v=serviceVisual(s.name);return '<div class="px-5 py-4 flex flex-wrap items-center justify-between gap-3 hover:bg-[var(--surface-2)] transition-colors"><div class="flex items-center gap-3.5 min-w-0 flex-1"><span class="w-10 h-10 rounded-[14px] flex items-center justify-center shrink-0" style="background:'+v.bg+';color:'+v.fg+';"><svg class="icon !w-4 !h-4"><use href="#'+v.icon+'"/></svg></span><div class="min-w-0"><div class="flex items-center gap-2"><strong class="text-[14.5px]">'+esc(s.name.replace(/\\.service$/,""))+'</strong><span class="pill '+(active?"pill-ok":"pill-muted")+'">'+(active?"Jalan":"Mati")+'</span></div><div class="text-[12.5px] mt-0.5 truncate" style="color:var(--text-3);">'+esc(s.description)+'</div></div></div><div class="flex items-center gap-2"><button class="btn btn-sm" data-service-action="restart" data-unit="'+esc(s.name)+'">Restart</button><button class="toggle-btn '+(active?"on":"")+'" data-service-action="'+(active?"stop":"start")+'" data-unit="'+esc(s.name)+'" aria-label="'+(active?"Matikan ":"Nyalakan ")+esc(s.name)+'"></button></div></div>';}).join("")||'<div class="p-10 text-center text-[13.5px]" style="color:var(--text-3);">Nggak ada servis yang cocok.</div>';
 bindServiceButtons("#service-list");
}
function renderProcesses(processes, target) {
  state.processes = processes;
  const query = target === "#overview-processes" ? "" : ($("#process-search").value || "").toLowerCase();
  const rows = processes.filter(p => (p.name + " " + p.user + " " + p.pid).toLowerCase().includes(query)).slice(0, target === "#overview-processes" ? 6 : 30);
  $(target).innerHTML = rows.map(p => '<tr><td>' + esc(p.name || "—") + '</td><td><span class="mono">' + p.pid + '</span></td><td>' + esc(p.user) + '</td><td>' + bytes(p.memory) + '</td><td><span class="state-pill ' + (p.status === "running" ? "" : "inactive") + '">' + esc(p.status) + '</span></td></tr>').join("") || '<tr><td colspan="5" class="loading-row">No processes found.</td></tr>';
}
function renderUsers(users){
 $("#user-list").innerHTML=(users||[]).map((u,i)=>{const admin=u.uid===0||(u.groups||[]).includes("sudo"),protectedUser=u.uid===0||u.username==="mallssz",actions=protectedUser?'<span class="pill pill-muted">Dilindungi</span>':'<div class="flex flex-wrap gap-1.5"><button class="btn btn-sm" data-user-action="lock" data-user="'+esc(u.username)+'">Kunci</button><button class="btn btn-sm" data-user-action="unlock" data-user="'+esc(u.username)+'">Buka</button><button class="btn btn-sm btn-danger" data-user-action="delete" data-user="'+esc(u.username)+'">Hapus</button></div>';return '<div class="px-5 py-4 flex flex-wrap justify-between items-center gap-3 text-[13.5px] hover:bg-[var(--surface-2)] transition-colors"><div class="flex items-center gap-3.5 min-w-0"><span class="w-10 h-10 rounded-full flex items-center justify-center text-white font-bold text-[13px] shrink-0" style="background:'+AVATAR_GRADS[i%AVATAR_GRADS.length]+';box-shadow:inset 0 1px 0 rgba(255,255,255,.35);">'+esc((u.username||"?").slice(0,2).toUpperCase())+'</span><div class="min-w-0"><div class="flex flex-wrap items-center gap-2"><strong>'+esc(u.username)+'</strong><span class="pill '+(admin?"pill-accent":"pill-muted")+'">'+(admin?"Admin":"Biasa")+'</span></div><div class="text-[12px] truncate" style="color:var(--text-3);">UID '+u.uid+' • '+esc(u.home)+' • '+esc(String(u.shell||"").split("/").pop())+'</div></div></div>'+actions+'</div>';}).join("")||'<div class="p-10 text-center text-[13.5px]" style="color:var(--text-3);">Belum ada akun lokal.</div>';
 $("#user-list [data-user-action]").forEach(b=>b.addEventListener("click",async()=>{const action=b.dataset.userAction,user=b.dataset.user;if(action==="delete"&&!confirm("Hapus akun "+user+" beserta direktori home-nya?"))return;try{await api("/api/users/"+encodeURIComponent(user)+"/"+action,{method:"POST",body:{}});toast("Akun "+user+": "+action+".");await loadUsers();}catch(e){toast(e.message,true);}}));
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
    fontSize: 14,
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

async function loadFiles(path){
 const list=$("#file-list");list.innerHTML='<div class="p-8 text-center text-[13px]" style="color:var(--text-3);">Memuat folder…</div>';
 try{const d=await api("/api/files?path="+encodeURIComponent(path||state.filePath||"/"));state.filePath=d.path;if(state.page==="files")history.replaceState(null,"","#/files?path="+encodeURIComponent(d.path));$("#file-path-input").value=d.path;
 let cur="",crumbs=['<button type="button" data-file-path="/" class="font-bold px-2 py-0.5 rounded-full hover:bg-[var(--surface-hover)]" style="color:var(--accent-text);">Beranda file</button>'];d.path.split("/").filter(Boolean).forEach(p=>{cur+="/"+p;crumbs.push('<span style="color:var(--text-3);">/</span><button type="button" data-file-path="'+esc(cur)+'" class="font-medium px-2 py-0.5 rounded-full hover:bg-[var(--surface-hover)]">'+esc(p)+'</button>');});$("#file-breadcrumb").innerHTML=crumbs.join("");$("#file-breadcrumb [data-file-path]").forEach(b=>b.addEventListener("click",()=>loadFiles(b.dataset.filePath).catch(e=>toast(e.message,true))));
 const rows=[];if(d.parent!==null)rows.push('<div class="px-5 py-3"><button data-file-open="'+esc(d.parent)+'" class="text-[13px] font-semibold hover:underline" style="color:var(--text-2);">← Kembali ke folder atas</button></div>');
 (d.entries||[]).forEach(f=>{const dir=f.type==="directory",meta=dir?"Folder":bytes(f.size);rows.push('<div class="px-5 py-3.5 flex flex-wrap items-center justify-between gap-3 hover:bg-[var(--surface-2)] transition-colors"><div class="flex items-center gap-3.5 min-w-0 flex-1 text-[13.5px]"><span class="w-9 h-9 rounded-[12px] flex items-center justify-center shrink-0" style="background:'+(dir?"var(--accent-soft)":"var(--surface-2)")+';color:'+(dir?"var(--accent-text)":"var(--text-3)")+';"><svg class="icon !w-4 !h-4"><use href="#'+(dir?"i-folder":"i-file")+'"/></svg></span>'+(dir?'<button data-file-open="'+esc(f.path)+'" class="hover:underline font-semibold truncate">'+esc(f.name)+'</button>':'<span class="truncate font-medium">'+esc(f.name)+'</span>')+'</div><div class="flex flex-wrap items-center gap-2 text-[12px]"><span class="hidden sm:inline mr-1" style="color:var(--text-3);">'+meta+'</span><button class="btn btn-sm !px-2.5" data-fact="download" data-name="'+esc(f.name)+'"'+(dir?" disabled":"")+'>Unduh</button><button class="btn btn-sm" data-fact="rename" data-name="'+esc(f.name)+'">Ubah nama</button><button class="btn btn-sm btn-danger" data-fact="delete" data-name="'+esc(f.name)+'">Hapus</button></div></div>');});
 list.innerHTML=rows.join("")||'<div class="p-12 text-center text-[13.5px]" style="color:var(--text-3);">Folder ini masih kosong.</div>';$("#file-list [data-file-open]").forEach(b=>b.addEventListener("click",()=>loadFiles(b.dataset.fileOpen).catch(e=>toast(e.message,true))));$("#file-list [data-fact]").forEach(b=>b.addEventListener("click",()=>fileAction(b.dataset.fact,b.dataset.name)));
 }catch(e){list.innerHTML='<div class="p-10 text-center text-[13px]" style="color:var(--bad);">'+esc(e.message||"Folder tidak dapat dibuka.")+'</div>';throw e;}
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

function databaseEngineLabel(engine) {
  return engine === "mariadb" ? "MariaDB / MySQL" : "PostgreSQL";
}
function fillDatabaseSelect(selector, rows, emptyLabel) {
  const el = $(selector);
  if (!el) return;
  const previous = el.value;
  el.innerHTML = rows.length
    ? rows.map(row => '<option value="' + esc(row.value) + '">' + esc(row.label) + '</option>').join("")
    : '<option value="">' + esc(emptyLabel || "No available options") + '</option>';
  el.disabled = !rows.length;
  if (rows.some(row => row.value === previous)) el.value = previous;
  else if (rows.length) el.value = rows[0].value;
}
function syncDatabaseSelectors() {
  const data = state.databaseSnapshot;
  if (!data) return;
  const installedEngineOptions = (data.engines || []).filter(engine => engine.installed).map(engine => ({value:engine.id,label:engine.label}));
  const readyEngineOptions = (data.engines || []).filter(engine => engine.ready).map(engine => ({value:engine.id,label:engine.label}));
  ["#db-engine-select","#db-user-engine","#db-backup-engine"].forEach(selector => fillDatabaseSelect(selector, readyEngineOptions, "Start and verify a database engine first"));
  fillDatabaseSelect("#db-remote-engine", installedEngineOptions, "Install a database engine first");
  const selectedUserEngine = $("#db-user-engine").value;
  const selectedBackupEngine = $("#db-backup-engine").value;
  const selectedCreateEngine = $("#db-engine-select").value;
  const selectedUserDbs = (data.databases || []).filter(row => row.engine === selectedUserEngine).map(row => ({value:row.name,label:row.name}));
  const selectedBackupDbs = (data.databases || []).filter(row => row.engine === selectedBackupEngine).map(row => ({value:row.name,label:row.name}));
  fillDatabaseSelect("#db-user-database", selectedUserDbs, "Create a database first");
  fillDatabaseSelect("#db-backup-database", selectedBackupDbs, "No databases available");
  $("#db-new-name").disabled = !selectedCreateEngine;
  $("#db-create-form").querySelector('button[type="submit"]').disabled = !selectedCreateEngine;
  $("#db-user-form").querySelector('button[type="submit"]').disabled = !selectedUserEngine || !selectedUserDbs.length;
  $("#db-backup-form").querySelector('button[type="submit"]').disabled = !selectedBackupEngine || !selectedBackupDbs.length;
  $("#db-user-host-row").classList.toggle("hidden", selectedUserEngine !== "mariadb");
  const remoteEngine = $("#db-remote-engine").value;
  const remote = data.remote && data.remote[remoteEngine] ? data.remote[remoteEngine] : {};
  const remoteEngineInfo = (data.engines || []).find(engine => engine.id === remoteEngine);
  $("#db-remote-enabled").checked = Boolean(remote.enabled);
  $("#db-remote-port").value = remote.port || (remoteEngineInfo && remoteEngineInfo.port) || (remoteEngine === "mariadb" ? 3306 : 5432);
  $("#db-remote-cidr-row").classList.toggle("hidden", remoteEngine !== "postgresql");
  $("#db-remote-cidr").value = remote.cidr || "";
  $("#db-remote-detail").textContent = remote.error || remote.note || "Remote access is disabled by default.";
}
function renderDatabaseEngines(engines, install) {
  const rows = engines || [];
  $("#database-engine-grid").innerHTML = rows.map(engine => {
    const status = !engine.installed ? "NOT INSTALLED" : engine.ready ? "READY" : engine.active ? "AUTH / CLIENT ERROR" : "STOPPED";
    const statusClass = engine.ready ? "good" : engine.installed ? "warning" : "muted";
    let actions = "";
    if (!engine.installed) {
      actions = '<button class="button button-primary button-small" data-db-install="' + esc(engine.id) + '">' + (engine.id === "mariadb" ? "Install MariaDB" : "Install PostgreSQL") + '</button>';
    } else if (engine.active) {
      actions = '<button class="button button-quiet button-small" data-db-service="restart" data-db-engine="' + esc(engine.id) + '">Restart</button><button class="button button-danger button-small" data-db-service="stop" data-db-engine="' + esc(engine.id) + '">Stop</button>';
    } else {
      actions = '<button class="button button-primary button-small" data-db-service="start" data-db-engine="' + esc(engine.id) + '">Start service</button>';
    }
    const version = engine.version ? '<div class="database-engine-version">' + esc(engine.version) + '</div>' : "";
    const detail = engine.error ? '<div class="database-engine-error">' + esc(engine.error) + '</div>' : '<div class="database-engine-meta">Service: ' + esc(engine.service) + ' · TCP ' + engine.port + '</div>';
    return '<article class="database-engine-card"><div class="database-engine-top"><div><div class="panel-kicker">ENGINE / ' + (engine.id === "mariadb" ? "01" : "02") + '</div><h2>' + esc(engine.label) + '</h2></div><span class="database-status ' + statusClass + '">' + status + '</span></div>' + version + detail + '<div class="database-engine-actions">' + actions + '</div></article>';
  }).join("");
  const output = (install && install.output || []).join("\n");
  $("#db-install-output").textContent = output;
  $("#db-install-output").classList.toggle("hidden", !output);
}
function renderDatabaseList(rows) {
  const items = rows || [];
  $("#db-database-count").textContent = items.length + " DATABASES";
  $("#db-database-list").innerHTML = items.map(row =>
    '<div class="database-row"><div class="database-row-icon"><svg class="icon"><use href="#i-database"/></svg></div><div class="database-row-main"><strong>' + esc(row.name) + '</strong><small>' + esc(databaseEngineLabel(row.engine)) + '</small></div><div class="database-row-actions"><button class="button button-quiet button-small" data-db-backup-one="' + esc(row.name) + '" data-db-engine="' + esc(row.engine) + '">Backup</button><button class="button button-danger button-small" data-db-drop="' + esc(row.name) + '" data-db-engine="' + esc(row.engine) + '">Delete</button></div></div>'
  ).join("") || '<div class="database-empty">No user databases found. Install an engine, start it, then create your first database.</div>';
}
function renderDatabaseUsers(rows) {
  const items = rows || [];
  $("#db-user-count").textContent = items.length + " USERS";
  $("#db-user-list").innerHTML = items.map(row =>
    '<div class="database-row database-user-row"><div class="database-row-icon"><svg class="icon"><use href="#i-users"/></svg></div><div class="database-row-main"><strong>' + esc(row.username) + '</strong><small>' + esc(databaseEngineLabel(row.engine)) + ' · host ' + esc(row.host) + '</small></div><div class="database-row-actions"><button class="button button-quiet button-small" data-db-user-grant="' + esc(row.username) + '" data-db-engine="' + esc(row.engine) + '" data-db-host="' + esc(row.host) + '">Privileges</button><button class="button button-quiet button-small" data-db-user-reset="' + esc(row.username) + '" data-db-engine="' + esc(row.engine) + '" data-db-host="' + esc(row.host) + '">Password</button><button class="button button-danger button-small" data-db-user-delete="' + esc(row.username) + '" data-db-engine="' + esc(row.engine) + '" data-db-host="' + esc(row.host) + '">Delete</button></div></div>'
  ).join("") || '<div class="database-empty">No application database users found.</div>';
}
function renderDatabaseBackups(rows) {
  const items = rows || [];
  $("#db-backup-list").innerHTML = items.map(row =>
    '<div class="database-row"><div class="database-row-icon"><svg class="icon"><use href="#i-file"/></svg></div><div class="database-row-main"><strong>' + esc(row.database) + '</strong><small>' + esc(databaseEngineLabel(row.engine)) + ' · ' + esc(row.created) + ' UTC · ' + bytes(row.size) + '</small></div><div class="database-row-actions"><button class="button button-quiet button-small" data-db-download="' + esc(row.filename) + '">Download</button><button class="button button-quiet button-small" data-db-restore="' + esc(row.filename) + '" data-db-engine="' + esc(row.engine) + '" data-db-name="' + esc(row.database) + '">Restore</button></div></div>'
  ).join("") || '<div class="database-empty">No backups yet. Create one from the database catalog above.</div>';
}
function renderDatabases(data) {
  state.databaseSnapshot = data;
  renderDatabaseEngines(data.engines || [], data.install || {});
  renderDatabaseList(data.databases || []);
  renderDatabaseUsers(data.users || []);
  renderDatabaseBackups(data.backups || []);
  syncDatabaseSelectors();
}
async function loadDatabases() {
  const d = await api("/api/databases");
  renderDatabases(d);
  if (state.databaseInstallTimer) clearTimeout(state.databaseInstallTimer);
  if (d.install && d.install.running && state.page === "databases") {
    state.databaseInstallTimer = setTimeout(() => loadDatabases().catch(error => toast(error.message, true)), 2500);
  }
}
async function createDatabaseBackup(engine, database) {
  try {
    await api("/api/databases/backup", {method:"POST",body:{engine:engine,database:database}});
    toast("Backup created for " + database + ".");
    await loadDatabases();
  } catch(error) { toast(error.message, true); }
}
async function downloadDatabaseBackup(filename) {
  try {
    const response = await fetch("/api/databases/backup/" + encodeURIComponent(filename), {credentials:"same-origin"});
    let data = {};
    if (!response.ok) { try { data = await response.json(); } catch(_) {} throw new Error(data.detail || "Backup download failed."); }
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url; anchor.download = filename; anchor.click();
    URL.revokeObjectURL(url);
  } catch(error) { toast(error.message, true); }
}
async function databaseRowAction(button) {
  const engine = button.dataset.dbEngine;
  if (button.hasAttribute("data-db-backup-one")) {
    await createDatabaseBackup(engine, button.dataset.dbBackupOne);
    return;
  }
  if (button.hasAttribute("data-db-drop")) {
    const name = button.dataset.dbDrop;
    const confirmation = prompt('Type "' + name + '" to permanently delete this database:');
    if (confirmation === null) return;
    if (confirmation !== name) { toast("Database name did not match.", true); return; }
    try {
      await api("/api/databases/database/drop", {method:"POST",body:{engine:engine,name:name,confirmation:confirmation}});
      toast("Database deleted."); await loadDatabases();
    } catch(error) { toast(error.message, true); }
  }
}

async function loadStorageSmart(device){
 const d=await api("/api/storage/smart?device="+encodeURIComponent(device)),status=d.passed===true?"Sehat":d.passed===false?"Cek lagi":"Tidak diketahui",rows=[["Suhu drive",d.temperature_c==null?"—":d.temperature_c+" °C"],["Jam menyala",d.power_on_hours==null?"—":d.power_on_hours+" jam"],["Pemakaian",d.percentage_used==null?"—":d.percentage_used+"%"],["Bad sector",d.reallocated_sectors==null?0:d.reallocated_sectors]];
 $("#storage-smart-results").innerHTML='<div class="space-y-3.5 pop-in"><div class="flex justify-between items-start gap-2 pb-3 border-b" style="border-color:var(--line-soft);"><div><strong class="block text-[15px]">'+esc(d.model)+'</strong><span class="font-mono text-[11.5px]" style="color:var(--text-3);">'+esc(d.device)+'</span></div><span class="pill '+(d.passed===true?"pill-ok":"pill-warn")+'">'+status+'</span></div><div class="space-y-2.5 text-[13px]">'+rows.map(r=>'<div class="flex justify-between"><span style="color:var(--text-3);">'+r[0]+'</span><strong>'+esc(r[1])+'</strong></div>').join("")+'</div>'+(d.message?'<p class="text-[12px]" style="color:var(--text-3);">'+esc(d.message)+'</p>':"")+'</div>';
}

let lastNetworkSample = null;
async function loadNetworkDiagnostics(){
 const [route,net]=await Promise.all([api("/api/network/diagnostics"),api("/api/network")]),rows=[];(route.default_routes||[]).forEach(x=>rows.push(["Gateway",[x.dst||"default",x.gateway?"via "+x.gateway:"",x.dev?"dev "+x.dev:""].filter(Boolean).join(" · ")]));(route.dns_servers||[]).forEach((x,i)=>rows.push(["DNS "+(i+1),x]));
 $("#network-route-details").innerHTML=rows.map(r=>'<div class="px-5 py-3.5 flex justify-between gap-3"><span style="color:var(--text-3);">'+esc(r[0])+'</span><strong class="font-mono text-[12.5px] text-right">'+esc(r[1])+'</strong></div>').join("")||'<div class="px-5 py-4 text-[13px]" style="color:var(--text-3);">Belum ada gateway atau DNS.</div>';
 const now=Date.now(),previous=lastNetworkSample||null,current={};$("#network-interface-details").innerHTML=(net.interfaces||[]).filter(x=>x.name!=="lo").map(x=>{const old=previous&&previous.values[x.name],sec=previous?Math.max(.5,(now-previous.at)/1000):0,rx=old?Math.max(0,x.rx_bytes-old.rx)/sec:0,tx=old?Math.max(0,x.tx_bytes-old.tx)/sec:0;current[x.name]={rx:x.rx_bytes,tx:x.tx_bytes};return '<div class="px-5 py-3.5 flex flex-wrap justify-between items-center gap-2"><div class="min-w-0"><strong>'+esc(x.name)+'</strong> <span class="font-mono text-[12px]" style="color:var(--text-3);">'+esc((x.ipv4||[]).join(", ")||"Belum ada IP")+'</span><div class="text-[11px]" style="color:var(--text-3);">'+(x.up?"Terhubung":"Putus")+'</div></div><div class="text-[12px] tabular font-medium text-right" style="color:var(--text-2);">↓ '+bytes(x.rx_bytes)+' • ↑ '+bytes(x.tx_bytes)+(old?'<div class="text-[10.5px]" style="color:var(--text-3);">↓ '+bytes(rx)+'/s • ↑ '+bytes(tx)+'/s</div>':"")+'</div></div>';}).join("")||'<div class="px-5 py-4 text-[13px]" style="color:var(--text-3);">Tidak ada antarmuka jaringan.</div>';lastNetworkSample={at:now,values:current};
}
async function runNetworkTest(kind) {
  const isPing = kind === "ping";
  const input = $(isPing ? "#network-ping-host" : "#network-dns-host");
  const output = $(isPing ? "#network-ping-result" : "#network-dns-result");
  const button = $(isPing ? '#network-ping-form button[type="submit"]' : '#network-dns-form button[type="submit"]');
  button.disabled = true;
  output.textContent = "Running diagnostic…";
  try {
    const result = await api("/api/network/diagnostics/" + kind, {method:"POST",body:{host:input.value.trim()}});
    if (isPing) {
      const latency = result.latency_ms ? "min/avg/max " + result.latency_ms.min + " / " + result.latency_ms.avg + " / " + result.latency_ms.max + " ms" : "No latency samples";
      output.textContent = (result.reachable ? "REACHABLE" : "UNREACHABLE") + " · packet loss " + (result.packet_loss_percent == null ? "—" : result.packet_loss_percent + "%") + " · " + latency + "\n\n" + result.output;
    } else {
      output.textContent = result.resolved ? "RESOLVED\n" + result.addresses.join("\n") : "DNS LOOKUP FAILED\n" + (result.error || "No addresses returned.");
    }
  } catch(error) { output.textContent = error.message; }
  finally { button.disabled = false; }
}

function syncBackupScheduleDbOptions() {
  const snapshot = state.backupDatabaseSnapshot || {databases:[]};
  const engine = $("#backup-schedule-engine").value;
  const rows = (snapshot.databases || []).filter(item => item.engine === engine);
  const select = $("#backup-schedule-database");
  const previous = select.value;
  select.innerHTML = rows.map(item => '<option value="' + esc(item.name) + '">' + esc(item.name) + '</option>').join("") || '<option value="">No databases available</option>';
  if (rows.some(item => item.name === previous)) select.value = previous;
  select.disabled = !rows.length;
}
function syncBackupScheduleType() {
  const type = $("#backup-schedule-type").value;
  const fileMode = type === "files";
  $("#backup-schedule-file-field").classList.toggle("hidden", !fileMode);
  $("#backup-schedule-database-fields").classList.toggle("hidden", fileMode);
  $("#backup-schedule-source").required = fileMode;
  $("#backup-schedule-engine").required = !fileMode;
  $("#backup-schedule-database").required = !fileMode;
  const valid = fileMode || Boolean($("#backup-schedule-engine").value && $("#backup-schedule-database").value);
  $("#backup-schedule-form").querySelector('button[type="submit"]').disabled = !valid;
}
async function loadSystemBackups() {
  const data = await api("/api/backups/system");
  let dbData = {engines:[],databases:[]};
  try { dbData = await api("/api/databases"); } catch(_) {}
  state.backupDatabaseSnapshot = dbData;
  const engineSelect = $("#backup-schedule-engine");
  const previousEngine = engineSelect.value;
  const readyEngines = (dbData.engines || []).filter(item => item.ready);
  engineSelect.innerHTML = readyEngines.map(item => '<option value="' + esc(item.id) + '">' + esc(item.label) + '</option>').join("") || '<option value="">No ready database engine</option>';
  if (readyEngines.some(item => item.id === previousEngine)) engineSelect.value = previousEngine;
  syncBackupScheduleDbOptions();
  syncBackupScheduleType();
  const backups = data.backups || [];
  $("#system-backup-list").innerHTML = backups.map(item =>
    '<div class="database-row"><div class="database-row-icon">▣</div><div class="database-row-main"><strong>' + esc(item.filename) + '</strong><small>' + esc(item.created) + ' · ' + bytes(item.size) + '</small></div><div class="database-row-actions"><button class="button button-quiet button-small" data-system-backup-download="' + esc(item.filename) + '">Download</button></div></div>'
  ).join("") || '<div class="database-empty">No system file backups created yet.</div>';
  $("#system-restore-file").innerHTML = backups.map(item => '<option value="' + esc(item.filename) + '">' + esc(item.filename) + '</option>').join("") || '<option value="">No backup archives available</option>';
  $("#system-restore-file").disabled = !backups.length;
  $("#system-restore-form").querySelector('button[type="submit"]').disabled = !backups.length;
  const schedules = data.schedules || [];
  $("#backup-schedule-list").innerHTML = schedules.map(item => {
    const target = item.type === "database" ? "Database · " + item.engine + " / " + item.database : "Files · " + item.source;
    return '<div class="database-row"><div class="database-row-main"><strong>' + esc(target) + '</strong><small>Every ' + esc(item.interval_hours) + 'h · keep ' + esc(item.retention_days) + 'd · next ' + new Date(item.next_run * 1000).toLocaleString() + (item.last_error ? ' · ERROR: ' + esc(item.last_error) : "") + '</small></div><div class="database-row-actions"><button class="button button-danger button-small" data-backup-schedule-delete="' + esc(item.id) + '">Remove</button></div></div>';
  }).join("") || '<div class="database-empty">No scheduled backups configured.</div>';
}
async function downloadSystemBackup(filename) {
  const response = await fetch("/api/backups/system/download/" + encodeURIComponent(filename), {credentials:"same-origin"});
  if (!response.ok) {
    let data = {};
    try { data = await response.json(); } catch(_) {}
    throw new Error(data.detail || "Backup download failed.");
  }
  const url = URL.createObjectURL(await response.blob());
  const anchor = document.createElement("a");
  anchor.href = url; anchor.download = filename; anchor.click();
  URL.revokeObjectURL(url);
}

function monitorPath(samples, key) {
  const values = samples.map(item => item[key]).filter(value => value != null);
  if (!values.length) return "";
  const width = 850, height = 160, left = 25, top = 16;
  return values.map((value,index) => {
    const x = left + (values.length < 2 ? 0 : index / (values.length - 1) * width);
    const y = top + height - Math.max(0,Math.min(100,Number(value))) / 100 * height;
    return (index ? "L" : "M") + x.toFixed(1) + " " + y.toFixed(1);
  }).join(" ");
}
async function loadMonitoring(){
 const d=await api("/api/monitoring?hours="+Number($("#monitor-hours").value||24)),samples=d.samples||[],last=samples[samples.length-1]||{},names={cpu:"CPU",memory:"RAM",disk:"Disk",temperature:"Suhu"},colors={cpu:"var(--accent-text)",memory:"#0EA5E9",disk:"#F59E0B",temperature:"#22C55E"};
 $("#monitor-stat-grid").innerHTML=["cpu","memory","disk","temperature"].map(m=>'<div class="card card-hover p-4 sm:p-5"><div class="text-[12.5px] font-medium" style="color:var(--text-3);">'+names[m]+'</div><div class="text-[28px] font-extrabold mt-1 tabular" style="color:'+colors[m]+';">'+(last[m]==null?"—":Number(last[m]).toFixed(1)+(m==="temperature"?"°C":"%"))+'</div></div>').join("");
 const cpu=monitorPath(samples,"cpu"),mem=monitorPath(samples,"memory"),disk=monitorPath(samples,"disk");$("#monitor-chart").innerHTML='<path class="grid-line" d="M25 16H875 M25 96H875 M25 176H875"/><path class="cpu-line" d="'+cpu+'"/><path class="memory-line" d="'+mem+'"/><path class="disk-line" d="'+disk+'"/>'+(samples.length?"":'<text x="25" y="35" fill="#9aa8ca">Belum ada sampel. Monitor mencatat setiap 30 detik.</text>');
 const t=d.thresholds||{};["cpu","memory","disk","temperature"].forEach(m=>$("#threshold-"+m).value=t[m]==null?"":t[m]);const alerts=d.alerts||[];$("#monitor-alert-count").textContent=alerts.length+" CATATAN";
 $("#monitor-alert-list").innerHTML=alerts.map(a=>'<div class="p-3.5 rounded-2xl flex justify-between items-center gap-3 text-[13px]" style="background:var(--surface-2);"><div class="min-w-0"><strong class="capitalize">'+esc(a.metric)+' '+Number(a.value).toFixed(1)+(a.metric==="temperature"?" °C":"%")+' (batas '+esc(a.threshold)+')</strong><div class="text-[11.5px]" style="color:var(--text-3);">'+(a.resolved_at?"Sudah normal":"Masih aktif")+(a.acknowledged_at?" • Sudah dibaca":"")+' · '+new Date(a.ts*1000).toLocaleString()+'</div></div>'+(!a.acknowledged_at?'<button class="btn btn-sm shrink-0" data-alert-ack="'+a.id+'">Oke</button>':"")+'</div>').join("")||'<div class="text-[13px] py-4 text-center" style="color:var(--text-3);">Semua rapi, nggak ada alert aktif.</div>';
}

async function loadAppUpdate(force) {
  $("#app-update-summary").textContent = "Checking repository main…";
  try {
    const data = await api("/api/system/app-update" + (force ? "?force=true" : ""));
    const installed = data.installed_commit && data.installed_commit !== "unknown" ? data.installed_commit.slice(0,7) : "unknown";
    const latest = data.latest_short || "unavailable";
    $("#app-update-details").innerHTML = '<div class="setting-row"><span>INSTALLED BUILD</span><strong>' + esc(installed) + '</strong></div><div class="setting-row"><span>LATEST MAIN</span><strong>' + esc(latest) + '</strong></div>' +
      (data.latest_message ? '<div class="setting-row"><span>LATEST COMMIT</span><strong>' + esc(data.latest_message) + '</strong></div>' : "") +
      (data.latest_date ? '<div class="setting-row"><span>COMMIT DATE</span><strong>' + esc(new Date(data.latest_date).toLocaleString()) + '</strong></div>' : "");
    $("#app-update-led").classList.toggle("update-available", data.update_available === true);
    if (data.update_available === true) $("#app-update-summary").textContent = "A newer NexthiraHome commit is available.";
    else if (data.error) $("#app-update-summary").textContent = "Update check failed: " + data.error;
    else if (!data.installed_build_known) $("#app-update-summary").textContent = "Installed build is unknown. Re-run install.sh from a Git clone to register this build.";
    else $("#app-update-summary").textContent = "NexthiraHome is up to date.";
    $("#app-update-command").textContent = data.update_available && !String(data.update_command || "").startsWith("git -C ") ? "cd /path/to/NexthiraHome\n" + data.update_command : data.update_command;
    $("#app-update-command").classList.toggle("hidden", !data.update_available);
  } catch(error) { $("#app-update-summary").textContent = error.message; }
}

async function loadSystem() {
  const d = await api("/api/system/info");
  const p = d.platform || {};
  const pretty = p.os_name || (d.os_release.match(/PRETTY_NAME="([^"]+)"/) || [,"Unknown OS"])[1];
  const rows = [
    ["HOSTNAME",d.hostname],["OPERATING SYSTEM",pretty],["OS FAMILY",p.os_family || "unknown"],
    ["RUNTIME MODE",p.mode || "unknown"],["KERNEL",d.kernel],["ARCHITECTURE",d.architecture],
    ["PYTHON",d.python],["PACKAGE MANAGER",d.package_manager],["INIT SYSTEM",p.init_system || "none"],
    ["PRIVILEGE",p.is_root ? "Root" : "Unprivileged"]
  ];
  $("#system-details").innerHTML = rows.map(r => '<div class="setting-row"><span>' + r[0] + '</span><strong>' + esc(r[1]) + '</strong></div>').join("");
  const names = {
    system_metrics:"Host metrics",terminal:"Web terminal",package_updates:"OS package updates",
    service_management:"Service management",system_logs:"System logs",user_management:"Linux users",
    storage_management:"Disk and mount controls",smart_health:"SMART health",database_management:"Database manager",
    app_store:"Docker App Store",power_management:"Host power controls",network_diagnostics:"Network diagnostics",
    backup_restore:"Backup and restore"
  };
  const capabilities = p.capabilities || {};
  $("#platform-capabilities").innerHTML = '<div class="capability-heading">DETECTED FEATURE SUPPORT · ' + esc(String(p.mode || "unknown").toUpperCase()) + '</div>' +
    Object.entries(names).map(([key,label]) => {
      const capability = capabilities[key] || {};
      const available = capability.supported === true;
      return '<div class="platform-capability"><span><strong>' + label + '</strong><small>' + esc(capability.reason || "Capability was not reported by this OS adapter.") + '</small></span><b class="' + (available ? 'capability-supported' : 'capability-unavailable') + '">' + (available ? 'AVAILABLE' : 'UNAVAILABLE') + '</b></div>';
    }).join("");
  const gatedPages = {
    storage:"storage_management",services:"service_management",logs:"system_logs",
    apps:"app_store",databases:"database_management",users:"user_management",terminal:"terminal"
  };
  Object.entries(gatedPages).forEach(([page,key]) => {
    const supported = Boolean(capabilities[key] && capabilities[key].supported);
    document.querySelectorAll('[data-page="' + page + '"], [data-mob="' + page + '"], [data-sheet="' + page + '"]').forEach(item => item.classList.toggle("hidden", !supported));
  });
  const packageCapability = capabilities.package_updates || {};
  $("#run-update").disabled = packageCapability.supported !== true;
  $("#package-update-description").textContent = packageCapability.supported
    ? "NexthiraHome detected " + (p.package_manager || "a package manager") + " and will use it for system updates."
    : (packageCapability.reason || "System package updates are unavailable in this environment.");
  const powerCapability = capabilities.power_management || {};
  document.querySelectorAll("[data-power]").forEach(button => { button.disabled = powerCapability.supported !== true; });
  $("#power-description").textContent = powerCapability.supported
    ? "Power actions are handled by " + (p.init_system || "the detected init system") + "."
    : (powerCapability.reason || "Host restart and shutdown are not available in this environment.");
  const userCapability = capabilities.user_management || {};
  const addUser = $("#add-user-open");
  if (addUser) addUser.disabled = userCapability.supported !== true;
  const accessLevel = $("#access-level");
  if (accessLevel) accessLevel.textContent = p.is_root ? "ROOT ACCESS" : "UNPRIVILEGED";
  $("#kernel-value").textContent = d.kernel; $("#footer-kernel").textContent = d.kernel; $("#terminal-host").textContent = d.hostname; $("#host-platform").textContent = pretty;
}
async function refreshAll() {
  try {
    const results = await Promise.all([api("/api/overview"),api("/api/storage"),api("/api/network"),api("/api/services"),api("/api/processes")]);
    renderOverview(results[0]); renderStorage(results[1].devices || []); renderOverviewStorage(results[1].devices || []);
    renderNetwork(results[2]); renderServices(results[3].services || []); renderProcesses(results[4].processes || [], "#overview-processes");
  } catch(e) { $("#sidebar-led").classList.add("offline"); toast(e.message, true); }
}
const ROUTABLE_PAGES = new Set(["overview","storage","network","monitoring","files","services","processes","logs","terminal","apps","databases","backups","users","settings"]);
function readRoute() {
  const raw = location.hash.replace(/^#\/?/, "");
  const [pagePart, queryPart] = raw.split("?");
  const page = ROUTABLE_PAGES.has(pagePart) ? pagePart : "overview";
  const params = new URLSearchParams(queryPart || "");
  return { page, filePath: page === "files" ? (params.get("path") || "/") : null };
}
function renderAppStore(data) {
  state.appStoreData = data;
  const runtime = data.runtime || {};
  const ready = runtime.installed && runtime.running;
  const badge = $("#app-runtime-badge");
  badge.className = "app-runtime-badge " + (ready ? "good" : runtime.installed ? "warning" : "muted");
  badge.textContent = ready ? "READY" : runtime.installed ? "STOPPED" : "NOT INSTALLED";
  if (!runtime.installed) {
    $("#app-runtime-summary").textContent = "Docker Engine is not installed. The App Store uses Docker only for catalog apps; NexthiraHome itself does not depend on it.";
  } else if (!runtime.running) {
    $("#app-runtime-summary").textContent = "Docker is installed but the daemon is unavailable. " + (runtime.error || "Start the Docker service to install and manage apps.");
  } else {
    $("#app-runtime-summary").textContent = "Docker Engine " + (runtime.version || "") + " is running on " + (runtime.architecture || "this device") + ".";
  }
  const runtimeAction = $("#app-runtime-action");
  runtimeAction.classList.toggle("hidden", Boolean(ready));
  runtimeAction.dataset.runtimeAction = runtime.installed ? "start" : "install";
  runtimeAction.textContent = runtime.installed ? "Start Docker Engine" : "Install Docker Engine";

  const catalog = data.catalog || [];
  $("#app-catalog-count").textContent = catalog.length + " APPS";
  $("#app-catalog-grid").innerHTML = catalog.map(app => {
    const status = app.installed ? "INSTALLED" : app.compatible ? "AVAILABLE" : "UNSUPPORTED";
    const tone = app.installed ? "installed" : app.compatible ? "available" : "unsupported";
    const ports = (app.ports || []).map(port => esc(port.label) + " · " + esc(port.host)).join(" / ");
    const disabled = !ready || !app.compatible || app.installed;
    const note = !app.compatible ? app.reason : app.installed ? "Already installed on this device." : (app.resource_level === "heavy" ? "Higher resource use · better suited to a device with more memory." : app.resource_level === "medium" ? "Moderate resource use." : "Lightweight for a small home server.");
    const security = app.security_note ? '<div class="app-card-warning">' + esc(app.security_note) + '</div>' : "";
    return '<article class="app-card">' +
      '<div class="app-card-top"><span class="app-card-icon">' + esc(app.icon || "📦") + '</span><span class="app-card-status ' + tone + '">' + status + '</span></div>' +
      '<div class="app-card-title"><h3>' + esc(app.name) + '</h3><span>' + esc(app.category) + '</span></div>' +
      '<p class="app-card-description">' + esc(app.description) + '</p>' + security +
      '<div class="app-card-meta"><span>IMAGE</span><code>' + esc(app.image) + '</code></div>' +
      '<div class="app-card-meta"><span>PORTS</span><small>' + ports + '</small></div>' +
      '<div class="app-card-foot"><small>' + esc(note) + '</small><button class="button button-primary button-small" data-app-install="' + esc(app.id) + '"' + (disabled ? " disabled" : "") + '>' + (app.installed ? "Installed" : "Install") + '</button></div>' +
    '</article>';
  }).join("") || '<div class="database-empty">No apps are available in the catalog.</div>';

  const installed = data.installed || [];
  $("#app-installed-count").textContent = installed.length + " INSTALLED";
  $("#app-installed-list").innerHTML = installed.map(app => {
    const running = app.state === "running";
    const portText = app.primary_port ? "Web UI · " + app.primary_port : "No published web port";
    const access = app.primary_port ? '<a class="button button-quiet button-small" href="' + esc(location.protocol + "//" + location.hostname + ":" + app.primary_port) + '" target="_blank" rel="noopener">Open</a>' : "";
    return '<div class="app-installed-row">' +
      '<span class="app-card-icon compact">' + esc((catalog.find(item => item.id === app.id) || {}).icon || "📦") + '</span>' +
      '<div class="app-installed-main"><strong>' + esc(app.name) + '</strong><small>' + esc(app.image) + ' · ' + esc(portText) + '</small><span class="app-installed-state ' + (running ? "running" : "stopped") + '">' + esc(app.status || app.state) + '</span></div>' +
      '<div class="app-installed-actions">' + access +
      '<button class="button button-quiet button-small" data-app-action="' + (running ? "stop" : "start") + '" data-app-id="' + esc(app.id) + '">' + (running ? "Stop" : "Start") + '</button>' +
      '<button class="button button-quiet button-small" data-app-action="restart" data-app-id="' + esc(app.id) + '">Restart</button>' +
      '<button class="button button-quiet button-small" data-app-logs="' + esc(app.id) + '">Logs</button>' +
      '<button class="button button-danger button-small" data-app-uninstall="' + esc(app.id) + '">Uninstall</button></div></div>';
  }).join("") || '<div class="database-empty">No catalog apps installed yet.</div>';

  const operation = data.operation;
  const operationPanel = $("#app-operation-panel");
  operationPanel.classList.toggle("hidden", !operation);
  if (operation) {
    const app = catalog.find(item => item.id === operation.app_id);
    $("#app-operation-title").textContent = operation.type === "runtime-install" ? "Installing Docker Engine" : operation.type === "runtime-start" ? "Starting Docker Engine" : (app ? app.name : "App Store") + " · " + operation.type;
    $("#app-operation-status").className = "app-runtime-badge " + (operation.status === "running" ? "warning" : operation.status === "completed" ? "good" : "error");
    $("#app-operation-status").textContent = String(operation.status || "unknown").toUpperCase();
    $("#app-operation-message").textContent = operation.message || "Working…";
    $("#app-operation-output").textContent = operation.output || "Waiting for command output…";
  }
}

async function loadAppStore() {
  if (state.appStorePollTimer) { clearTimeout(state.appStorePollTimer); state.appStorePollTimer = null; }
  const data = await api("/api/apps");
  renderAppStore(data);
  if (data.operation && data.operation.status === "running" && state.page === "apps") {
    state.appStorePollTimer = setTimeout(() => loadAppStore().catch(error => toast(error.message, true)), 2200);
  }
}

function openAppInstall(appId) {
  const data = state.appStoreData;
  const app = data && (data.catalog || []).find(item => item.id === appId);
  if (!app || !app.compatible || app.installed) return;
  state.appInstallTarget = appId;
  $("#app-install-title").textContent = "Install " + app.name;
  $("#app-install-description").textContent = app.description + (app.security_note ? " " + app.security_note : "");
  $("#app-install-port").value = app.default_port;
  $("#app-install-media").value = "";
  $("#app-install-media-row").classList.toggle("hidden", !app.media_mount);
  $("#app-install-storage-note").textContent = app.storage_note + ". Uninstalling the container keeps this data directory.";
  const locations = data.locations || [];
  $("#app-install-location").innerHTML = locations.map(item => '<option value="' + esc(item.id) + '">' + esc(item.label) + ' · ' + bytes(item.free_bytes) + ' free</option>').join("");
  if (!locations.length) {
    toast("No writable application storage location was found.", true);
    return;
  }
  $("#app-install-modal").classList.remove("hidden");
}

async function submitAppInstall(event) {
  event.preventDefault();
  if (!state.appInstallTarget) return;
  const appId = state.appInstallTarget;
  const button = $("#app-install-submit");
  button.disabled = true;
  try {
    await api("/api/apps/" + encodeURIComponent(appId) + "/install", {
      method:"POST",
      body:{
        location:$("#app-install-location").value,
        port:Number($("#app-install-port").value),
        media_path:$("#app-install-media").value.trim()
      }
    });
    $("#app-install-modal").classList.add("hidden");
    state.appInstallTarget = null;
    toast("Installation started. You can follow its output below.");
    await loadAppStore();
  } catch(error) { toast(error.message, true); }
  finally { button.disabled = false; }
}

async function handleInstalledAppClick(event) {
  const action = event.target.closest("[data-app-action]");
  const uninstall = event.target.closest("[data-app-uninstall]");
  const logs = event.target.closest("[data-app-logs]");
  if (action) {
    const appId = action.dataset.appId;
    try {
      await api("/api/apps/" + encodeURIComponent(appId) + "/action", {method:"POST",body:{action:action.dataset.appAction}});
      toast(action.dataset.appAction + " requested for " + appId + ".");
      await loadAppStore();
    } catch(error) { toast(error.message, true); }
    return;
  }
  if (uninstall) {
    const appId = uninstall.dataset.appUninstall;
    if (!confirm("Uninstall " + appId + "? The container will be removed, but its app data will be kept.")) return;
    try {
      await api("/api/apps/" + encodeURIComponent(appId), {method:"DELETE",body:{}});
      toast("Uninstall started. App data has been preserved.");
      await loadAppStore();
    } catch(error) { toast(error.message, true); }
    return;
  }
  if (logs) {
    const appId = logs.dataset.appLogs;
    try {
      const data = await api("/api/apps/" + encodeURIComponent(appId) + "/logs");
      $("#app-logs-title").textContent = (APP_NAME_FOR_ID(appId)) + " · Logs";
      $("#app-logs-output").textContent = data.output || "No log output.";
      $("#app-logs-modal").classList.remove("hidden");
    } catch(error) { toast(error.message, true); }
  }
}

function APP_NAME_FOR_ID(appId) {
  const app = state.appStoreData && (state.appStoreData.catalog || []).find(item => item.id === appId);
  return app ? app.name : appId;
}

async function appRuntimeAction() {
  const action = $("#app-runtime-action").dataset.runtimeAction;
  if (action === "install" && !confirm("Install Docker Engine using the system APT repository? This will download and install the Docker package.")) return;
  try {
    await api("/api/apps/runtime/" + action, {method:"POST",body:{}});
    toast(action === "install" ? "Docker Engine installation started." : "Docker Engine start requested.");
    await loadAppStore();
  } catch(error) { toast(error.message, true); }
}

async function navigate(page, options) {
  options = options || {};
  if (!ROUTABLE_PAGES.has(page) || !$("#page-" + page)) page = "overview";
  const requestedNav = Array.from(document.querySelectorAll('[data-page="' + page + '"], [data-mob="' + page + '"], [data-sheet="' + page + '"]'));
  if (requestedNav.length && requestedNav.every(item => item.classList.contains("hidden"))) page = "overview";
  if (options.updateUrl !== false) {
    const route = page === "files"
      ? "#/files?path=" + encodeURIComponent(state.filePath || "/")
      : "#/" + page;
    if (location.hash !== route) history.pushState(null, "", route);
  }
  state.page = page;
  const appShell = $(".app-shell");
  if (appShell) appShell.classList.toggle("terminal-mode", page === "terminal");
  if (page === "terminal") window.scrollTo(0, 0);
  $$("[data-page], [data-mob], [data-sheet]").forEach(b => b.classList.toggle("active", (b.dataset.page || b.dataset.mob || b.dataset.sheet) === page));
  $$(".page-view").forEach(v => v.classList.toggle("active", v.id === "page-" + page));
  const names = {overview:"Overview",storage:"Storage",network:"Network",monitoring:"Monitoring",files:"File manager",services:"Services",processes:"Processes",logs:"System logs",terminal:"Terminal",apps:"App Store",databases:"Databases",backups:"Backup Center",users:"Users",settings:"System"};
  $("#breadcrumb-current").textContent = names[page] || page;
  $("#sidebar")?.classList.remove("open");
  try {
    if (page === "storage") await loadStorage();
    if (page === "network") await loadNetworkDiagnostics();
    if (page === "monitoring") await loadMonitoring();
    if (page === "backups") await loadSystemBackups();
    if (page === "files") await loadFiles(options.filePath || state.filePath || "/");
    if (page === "services") await loadServices();
    if (page === "processes") await loadProcesses();
    if (page === "logs") await loadLogs();
    if (page === "users") await loadUsers();
    if (page === "databases") await loadDatabases();
    if (page === "settings") { await loadSystem(); await loadAppUpdate(); await pollUpdate(); }
    if (page === "terminal") {
      connectTerminal();
      requestAnimationFrame(fitTerminal);
    }
    if (page === "apps") await loadAppStore();
  } catch(e) { toast(e.message, true); }
}
window.showPage = page => navigate(page);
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
$$("[data-page], [data-mob], [data-sheet]").forEach(b => b.addEventListener("click", () => {
  const page = b.dataset.page || b.dataset.mob || b.dataset.sheet;
  if (page) navigate(page);
  $("#more-menu")?.classList.add("hidden");
  const sheet = $("#mob-sheet-backdrop");
  if (sheet) { sheet.classList.add("hidden"); sheet.classList.remove("flex"); }
}));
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

$("#db-refresh").addEventListener("click", () => loadDatabases().catch(error => toast(error.message, true)));
["#db-engine-select","#db-user-engine","#db-backup-engine","#db-remote-engine"].forEach(selector => {
  $(selector).addEventListener("change", syncDatabaseSelectors);
});
$("#db-create-form").addEventListener("submit", async event => {
  event.preventDefault();
  try {
    const engine = $("#db-engine-select").value;
    const name = $("#db-new-name").value.trim();
    await api("/api/databases/database", {method:"POST",body:{engine:engine,name:name}});
    $("#db-new-name").value = "";
    toast("Database " + name + " created.");
    await loadDatabases();
  } catch(error) { toast(error.message, true); }
});
$("#db-user-form").addEventListener("submit", async event => {
  event.preventDefault();
  try {
    const payload = {
      engine:$("#db-user-engine").value, database:$("#db-user-database").value,
      username:$("#db-user-name").value.trim(), password:$("#db-user-password").value,
      host:$("#db-user-host").value.trim() || "localhost", privilege:$("#db-user-privilege").value
    };
    await api("/api/databases/users", {method:"POST",body:payload});
    $("#db-user-form").reset();
    $("#db-user-host").value = "localhost";
    toast("Database user " + payload.username + " created.");
    await loadDatabases();
  } catch(error) { toast(error.message, true); }
});
$("#db-remote-form").addEventListener("submit", async event => {
  event.preventDefault();
  const engine = $("#db-remote-engine").value;
  const enabled = $("#db-remote-enabled").checked;
  const cidr = $("#db-remote-cidr").value.trim();
  if (enabled && !confirm("Enable the database listener for remote connections? The OS firewall will not be changed. Keep the port restricted to a trusted LAN or VPN.")) return;
  try {
    await api("/api/databases/remote", {method:"POST",body:{engine:engine,enabled:enabled,cidr:cidr,port:Number($("#db-remote-port").value)}});
    toast(enabled ? "Remote listener configuration applied." : "Remote listener disabled.");
    await loadDatabases();
  } catch(error) { toast(error.message, true); }
});
$("#db-backup-form").addEventListener("submit", async event => {
  event.preventDefault();
  await createDatabaseBackup($("#db-backup-engine").value, $("#db-backup-database").value);
});
$("#database-engine-grid").addEventListener("click", async event => {
  const install = event.target.closest("[data-db-install]");
  const service = event.target.closest("[data-db-service]");
  try {
    if (install) {
      await api("/api/databases/install", {method:"POST",body:{engine:install.dataset.dbInstall}});
      toast("Database engine installation started.");
      await loadDatabases();
    } else if (service) {
      await api("/api/databases/service", {method:"POST",body:{engine:service.dataset.dbEngine,action:service.dataset.dbService}});
      toast("Database service " + service.dataset.dbService + " completed.");
      await loadDatabases();
    }
  } catch(error) { toast(error.message, true); }
});
$("#db-database-list").addEventListener("click", event => {
  const button = event.target.closest("[data-db-drop], [data-db-backup-one]");
  if (button) databaseRowAction(button);
});
$("#db-user-list").addEventListener("click", async event => {
  const button = event.target.closest("[data-db-user-grant], [data-db-user-reset], [data-db-user-delete]");
  if (!button) return;
  const engine = button.dataset.dbEngine;
  const username = button.dataset.dbUserGrant || button.dataset.dbUserReset || button.dataset.dbUserDelete;
  const host = button.dataset.dbHost || "localhost";
  try {
    if (button.hasAttribute("data-db-user-delete")) {
      if (!confirm("Delete database account " + username + (engine === "mariadb" ? "@" + host : "") + "? PostgreSQL refuses to drop roles that still own objects.")) return;
      await api("/api/databases/users/drop", {method:"POST",body:{engine:engine,username:username,host:host}});
      toast("Database user deleted.");
    } else if (button.hasAttribute("data-db-user-reset")) {
      const password = prompt("Enter a new password (minimum 12 characters) for " + username + ":");
      if (password === null) return;
      await api("/api/databases/users/password", {method:"POST",body:{engine:engine,username:username,host:host,password:password}});
      toast("Database password updated.");
    } else {
      const database = prompt("Database name to grant access to:");
      if (!database) return;
      const privilege = prompt("Privilege: read-only, read-write, or admin", "read-write");
      if (!privilege) return;
      await api("/api/databases/users/privileges", {method:"POST",body:{engine:engine,username:username,host:host,database:database.trim(),privilege:privilege.trim()}});
      toast("Privileges updated for " + username + ".");
    }
    await loadDatabases();
  } catch(error) { toast(error.message, true); }
});
$("#db-backup-list").addEventListener("click", async event => {
  const download = event.target.closest("[data-db-download]");
  const restore = event.target.closest("[data-db-restore]");
  if (download) { await downloadDatabaseBackup(download.dataset.dbDownload); return; }
  if (restore) {
    const filename = restore.dataset.dbRestore;
    const engine = restore.dataset.dbEngine;
    const fallback = restore.dataset.dbName;
    const target = prompt("Restore this backup into which existing database?", fallback);
    if (!target) return;
    const confirmation = prompt('This can overwrite objects in "' + target + '". Type the exact database name to continue:');
    if (confirmation === null) return;
    try {
      await api("/api/databases/restore", {method:"POST",body:{engine:engine,filename:filename,database:target.trim(),confirmation:confirmation}});
      toast("Database restore completed.");
      await loadDatabases();
    } catch(error) { toast(error.message, true); }
  }
});

$("#network-refresh").addEventListener("click", () => loadNetworkDiagnostics().catch(error => toast(error.message,true)));
$("#network-ping-form").addEventListener("submit", event => { event.preventDefault(); runNetworkTest("ping"); });
$("#network-dns-form").addEventListener("submit", event => { event.preventDefault(); runNetworkTest("dns"); });
$("#backup-refresh").addEventListener("click", () => loadSystemBackups().catch(error => toast(error.message,true)));
$("#system-backup-form").addEventListener("submit", async event => {
  event.preventDefault();
  try {
    await api("/api/backups/system/create",{method:"POST",body:{source:$("#system-backup-source").value.trim()}});
    toast("System backup created."); await loadSystemBackups();
  } catch(error) { toast(error.message,true); }
});
$("#backup-schedule-form").addEventListener("submit", async event => {
  event.preventDefault();
  const type = $("#backup-schedule-type").value;
  const payload = {
    type:type,
    source:$("#backup-schedule-source").value.trim(),
    engine:$("#backup-schedule-engine").value,
    database:$("#backup-schedule-database").value,
    interval_hours:Number($("#backup-schedule-interval").value),
    retention_days:Number($("#backup-schedule-retention").value)
  };
  try {
    await api("/api/backups/system/schedules",{method:"POST",body:payload});
    toast(type === "database" ? "Database backup schedule added." : "File backup schedule added.");
    await loadSystemBackups();
  } catch(error) { toast(error.message,true); }
});
$("#backup-schedule-type").addEventListener("change", syncBackupScheduleType);
$("#backup-schedule-engine").addEventListener("change", () => { syncBackupScheduleDbOptions(); syncBackupScheduleType(); });
$("#backup-schedule-database").addEventListener("change", syncBackupScheduleType);
$("#system-restore-form").addEventListener("submit", async event => {
  event.preventDefault();
  const filename=$("#system-restore-file").value, confirmation=$("#system-restore-confirmation").value.trim(), destination=$("#system-restore-destination").value.trim();
  if (!filename || confirmation !== filename) { toast("Backup filename confirmation does not match.",true); return; }
  if (!confirm("Restore archive into " + destination + "? Existing files will not be overwritten.")) return;
  try {
    const result=await api("/api/backups/system/restore",{method:"POST",body:{filename:filename,destination:destination,confirmation:confirmation}});
    toast("Restore completed. " + result.restored_files + " files restored."); $("#system-restore-confirmation").value="";
  } catch(error) { toast(error.message,true); }
});
$("#system-backup-list").addEventListener("click", async event => {
  const button=event.target.closest("[data-system-backup-download]");
  if (!button) return;
  try { await downloadSystemBackup(button.dataset.systemBackupDownload); }
  catch(error) { toast(error.message,true); }
});
$("#backup-schedule-list").addEventListener("click", async event => {
  const button=event.target.closest("[data-backup-schedule-delete]");
  if (!button) return;
  if (!confirm("Remove this scheduled backup? Existing archives will be kept.")) return;
  try {
    await api("/api/backups/system/schedules/" + encodeURIComponent(button.dataset.backupScheduleDelete),{method:"DELETE",body:{}});
    toast("Schedule removed."); await loadSystemBackups();
  } catch(error) { toast(error.message,true); }
});
$("#monitor-refresh").addEventListener("click", () => loadMonitoring().catch(error => toast(error.message,true)));
$("#monitor-hours").addEventListener("change", () => loadMonitoring().catch(error => toast(error.message,true)));
$("#monitor-threshold-form").addEventListener("submit", async event => {
  event.preventDefault();
  const thresholds={cpu:Number($("#threshold-cpu").value),memory:Number($("#threshold-memory").value),disk:Number($("#threshold-disk").value),temperature:Number($("#threshold-temperature").value)};
  try {
    await api("/api/monitoring/thresholds",{method:"POST",body:{thresholds}});
    toast("Monitoring thresholds saved."); await loadMonitoring();
  } catch(error) { toast(error.message,true); }
});
$("#monitor-alert-list").addEventListener("click", async event => {
  const button=event.target.closest("[data-alert-ack]");
  if (!button) return;
  try {
    await api("/api/monitoring/alerts/" + button.dataset.alertAck + "/acknowledge",{method:"POST",body:{}});
    await loadMonitoring(); toast("Alert acknowledged.");
  } catch(error) { toast(error.message,true); }
});
$("#app-update-check").addEventListener("click", () => loadAppUpdate(true).catch(error => toast(error.message,true)));
$("#app-store-refresh").addEventListener("click", () => loadAppStore().catch(error => toast(error.message,true)));
$("#app-runtime-action").addEventListener("click", appRuntimeAction);
$("#app-install-form").addEventListener("submit", submitAppInstall);
$("#app-install-close").addEventListener("click", () => { $("#app-install-modal").classList.add("hidden"); state.appInstallTarget = null; });
$("#app-install-cancel").addEventListener("click", () => { $("#app-install-modal").classList.add("hidden"); state.appInstallTarget = null; });
$("#app-install-modal").addEventListener("click", event => { if (event.target === $("#app-install-modal")) { $("#app-install-modal").classList.add("hidden"); state.appInstallTarget = null; } });
$("#app-catalog-grid").addEventListener("click", event => { const button = event.target.closest("[data-app-install]"); if (button) openAppInstall(button.dataset.appInstall); });
$("#app-installed-list").addEventListener("click", handleInstalledAppClick);
$("#app-logs-close").addEventListener("click", () => $("#app-logs-modal").classList.add("hidden"));
$("#app-logs-modal").addEventListener("click", event => { if (event.target === $("#app-logs-modal")) $("#app-logs-modal").classList.add("hidden"); });


initShell();
setInterval(() => {
  const now = new Date();
  const clock = $("#clock"); if (clock) clock.textContent = now.toLocaleTimeString([], {hour12:false});
  const date = $("#clock-date"); if (date) date.textContent = now.toLocaleDateString("id-ID", {weekday:"short",day:"numeric",month:"short"});
  const greeting = $("#greeting-title");
  if (greeting && !greeting.dataset.initialized) {
    const hour = now.getHours();
    greeting.textContent = (hour < 11 ? "Selamat pagi, server kamu santai " : hour < 15 ? "Selamat siang, server kamu santai " : hour < 18 ? "Selamat sore, server kamu santai " : "Selamat malam, server kamu santai ") + "👋";
    greeting.dataset.initialized = "true";
  }
}, 1000);
setInterval(() => { if (state.page === "overview" && !$("#app-view").classList.contains("hidden")) refreshAll(); }, 5000);
setInterval(() => { if (state.page === "network" && !$("#app-view").classList.contains("hidden")) loadNetworkDiagnostics().catch(error => toast(error.message,true)); }, 5000);
setInterval(() => { if (state.page === "monitoring" && !$("#app-view").classList.contains("hidden")) loadMonitoring().catch(error => toast(error.message,true)); }, 30000);
(async function init() { try { await api("/api/session"); showApp(); await loadSystem(); const route = readRoute(); await navigate(route.page, {updateUrl:false, filePath:route.filePath}); } catch(_) { showLogin(); } })();

$("#file-refresh").addEventListener("click",()=>loadFiles(state.filePath).catch(e=>toast(e.message,true)));
$("#file-go").addEventListener("click",()=>loadFiles($("#file-path-input").value).catch(e=>toast(e.message,true)));
$("#file-path-input").addEventListener("keydown",e=>{if(e.key==="Enter")$("#file-go").click();});
$("#file-new-folder").addEventListener("click",async()=>{const name=prompt("Folder name:");if(!name)return;try{await api("/api/files/mkdir",{method:"POST",body:{directory:state.filePath,name}});toast("Folder created.");await loadFiles(state.filePath);}catch(e){toast(e.message,true);}});
$("#file-upload").addEventListener("click",()=>$("#file-upload-input").click());
$("#file-upload-input").addEventListener("change",async e=>{try{await uploadFiles(e.target.files);}catch(err){toast(err.message,true);}finally{e.target.value="";}});
