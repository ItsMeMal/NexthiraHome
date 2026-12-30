const $ = (s, root = document) => root.querySelector(s);
const $$ = (s, root = document) => Array.from(root.querySelectorAll(s));
const state = { filePath: "/", page: "overview", services: [], processes: [], storage: [], terminal: null, term: null, fitAddon: null, terminalObserver: null, cpu: [], memory: [], updateTimer: null, databaseSnapshot: null, databaseInstallTimer: null, appStoreData: null, appInstallTarget: null, appStorePollTimer: null, chartMode: "all", appCategory: "Semua", overviewAppsLoaded: false, lastOverview: null, logLines: [], logLevel: "ALL", proxmoxMonitoring: null, proxmoxSnapshotTarget: null, fileEditor: null, aiMessages: [], aiPendingAttachments: [], aiConfig: null, aiBusy: false, aiProviders: [], aiGatewayKeys: [], aiDeployments: [], aiShellCommands: [], aiGatewayNewKey: "", messaging: null, messagingPollTimer: null, monitoringBot: null, monitoringBotPollTimer: null, monitoringBotSettingsDirty: false, aiAgentWorkspace: null };

function esc(v) { return String(v == null ? "" : v).replace(/[&<>"']/g, c => ({ "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;" }[c])); }

const APP_VISUALS={"uptime-kuma":{bg:"linear-gradient(135deg,#22C55E,#0D9488)",icon:"i-pulse"},"jellyfin":{bg:"linear-gradient(135deg,#3B82F6,#06B6D4)",icon:"i-play"},"pihole":{bg:"linear-gradient(135deg,#F43F5E,#E11D48)",icon:"i-shield"},"filebrowser":{bg:"linear-gradient(135deg,#F59E0B,#EA5800)",icon:"i-folder"},"vaultwarden":{bg:"linear-gradient(135deg,#0EA5E9,#2563EB)",icon:"i-lock"},"portainer":{bg:"linear-gradient(135deg,#14B8A6,#0284C7)",icon:"i-box"},"gitea":{bg:"linear-gradient(135deg,#F97316,#DC2626)",icon:"i-git-branch"},"mealie":{bg:"linear-gradient(135deg,#16A34A,#0D9488)",icon:"i-chef-hat"},"changedetection":{bg:"linear-gradient(135deg,#8B5CF6,#4F46E5)",icon:"i-search"}};
function appSquircle(id,icon,size){const v=APP_VISUALS[id],s=size||"";return v?'<span class="app-squircle '+s+'" style="background:'+v.bg+';"><svg class="icon !w-5 !h-5"><use href="#'+v.icon+'"/></svg></span>':'<span class="app-squircle '+s+'" style="background:linear-gradient(135deg,var(--accent),var(--accent-2));">'+(icon?'<span class="text-[20px]">'+esc(icon)+'</span>':'<svg class="icon !w-5 !h-5"><use href="#i-grid"/></svg>')+'</span>';}
function serviceVisual(unit){const n=String(unit||"").toLowerCase();if(n.includes("cloudflared"))return{icon:"i-cloud",bg:"rgba(245,158,11,.16)",fg:"#F59E0B"};if(n.includes("docker"))return{icon:"i-box",bg:"rgba(14,165,233,.16)",fg:"#0EA5E9"};if(n.includes("maria")||n.includes("mysql")||n.includes("postgres"))return{icon:"i-database",bg:"rgba(16,185,129,.16)",fg:"#10B981"};if(n.includes("nginx")||n.includes("caddy"))return{icon:"i-wifi",bg:"rgba(20,184,166,.16)",fg:"#14B8A6"};if(n.includes("ssh"))return{icon:"i-terminal",bg:"rgba(148,163,184,.18)",fg:"var(--text)"};if(n.includes("tailscale"))return{icon:"i-shield",bg:"rgba(59,130,246,.16)",fg:"#3B82F6"};if(n.includes("fail2ban"))return{icon:"i-lock",bg:"rgba(244,63,94,.16)",fg:"#F43F5E"};return{icon:"i-layers",bg:"var(--accent-soft)",fg:"var(--accent-text)"};}
const AVATAR_GRADS=["linear-gradient(135deg,#3B82F6,#06B6D4)","linear-gradient(135deg,#10B981,#14B8A6)","linear-gradient(135deg,#F59E0B,#F97316)","linear-gradient(135deg,#F43F5E,#FB7185)","linear-gradient(135deg,#0EA5E9,#2563EB)"];
function bindServiceButtons(selector){$$(selector+" [data-service-action]").forEach(b=>b.onclick=async()=>{const action=b.dataset.serviceAction,unit=b.dataset.unit;if(action==="stop"&&!await dialogConfirm("Matikan "+unit.replace(/\.service$/,"")+"?"))return;b.disabled=true;try{await api("/api/services/"+encodeURIComponent(unit)+"/"+action,{method:"POST",body:{}});toast(unit.replace(/\.service$/,"")+" berhasil di-"+(action==="start"?"nyalakan":action==="stop"?"matikan":"restart")+".");await loadServices();}catch(e){toast(e.message,true);}finally{b.disabled=false;}});}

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
  el.textContent = window.NexthiraI18n ? window.NexthiraI18n.t(message) : message;
  $("#toast-region").append(el);
  setTimeout(() => el.remove(), 4200);
}

let pendingDialogResolver = null;
let pendingDialogKind = "alert";
let dialogReturnFocus = null;

function finishDialog(value) {
  if (!pendingDialogResolver) return;
  const resolve = pendingDialogResolver;
  const focusTarget = dialogReturnFocus;
  pendingDialogResolver = null;
  dialogReturnFocus = null;
  const modal = $("#dialog-modal");
  modal?.classList.add("hidden");
  modal?.classList.remove("flex");
  const input = $("#dialog-input");
  if (input) input.value = "";
  resolve(value);
  setTimeout(() => {
    if (focusTarget && document.contains(focusTarget)) focusTarget.focus();
  }, 0);
}

function openDialog(options = {}) {
  const modal = $("#dialog-modal");
  const form = $("#dialog-form");
  const input = $("#dialog-input");
  const kind = options.kind || "alert";
  if (!modal || !form) return Promise.resolve(kind === "confirm" ? false : null);
  if (pendingDialogResolver) finishDialog(pendingDialogKind === "confirm" ? false : null);

  const inputWrap = $("#dialog-input-wrap");
  const cancel = $("#dialog-cancel");
  const confirm = $("#dialog-confirm");
  const title = $("#dialog-title");
  const message = $("#dialog-message");
  pendingDialogKind = kind;
  title.textContent = window.NexthiraI18n ? window.NexthiraI18n.t(options.title || (kind === "confirm" ? "Konfirmasi" : kind === "prompt" ? "Masukkan nilai" : "Informasi")) : (options.title || (kind === "confirm" ? "Konfirmasi" : kind === "prompt" ? "Masukkan nilai" : "Informasi"));
  message.textContent = window.NexthiraI18n ? window.NexthiraI18n.t(String(options.message || "")) : String(options.message || "");
  message.style.whiteSpace = "pre-line";
  inputWrap.classList.toggle("hidden", kind !== "prompt");
  cancel.classList.toggle("hidden", kind === "alert");
  cancel.textContent = window.NexthiraI18n ? window.NexthiraI18n.t(options.cancelLabel || "Batal") : (options.cancelLabel || "Batal");
  confirm.textContent = window.NexthiraI18n ? window.NexthiraI18n.t(options.confirmLabel || (kind === "alert" ? "Tutup" : "Lanjutkan")) : (options.confirmLabel || (kind === "alert" ? "Tutup" : "Lanjutkan"));
  confirm.classList.toggle("btn-danger", options.danger === true);
  confirm.classList.toggle("btn-primary", options.danger !== true);
  if (input) {
    input.type = options.inputType || "text";
    input.value = String(options.defaultValue == null ? "" : options.defaultValue);
    input.placeholder = window.NexthiraI18n ? window.NexthiraI18n.t(options.placeholder || "") : (options.placeholder || "");
    input.autocomplete = options.inputType === "password" ? "new-password" : "off";
  }
  dialogReturnFocus = document.activeElement;
  modal.classList.remove("hidden");
  modal.classList.add("flex");
  setTimeout(() => {
    if (kind === "prompt") { input?.focus(); input?.select(); }
    else confirm?.focus();
  }, 0);

  return new Promise(resolve => { pendingDialogResolver = resolve; });
}

function dialogConfirm(message, options = {}) {
  return openDialog(Object.assign({}, options, {kind:"confirm", message}));
}
function dialogPrompt(message, defaultValue = "", options = {}) {
  return openDialog(Object.assign({}, options, {kind:"prompt", message, defaultValue}));
}
function dialogAlert(message, options = {}) {
  return openDialog(Object.assign({}, options, {kind:"alert", message}));
}

$("#dialog-form")?.addEventListener("submit", event => {
  event.preventDefault();
  finishDialog(pendingDialogKind === "prompt" ? $("#dialog-input").value : true);
});
$("#dialog-cancel")?.addEventListener("click", () => {
  finishDialog(pendingDialogKind === "confirm" ? false : null);
});
$("#dialog-modal")?.addEventListener("click", event => {
  if (event.target === $("#dialog-modal")) finishDialog(pendingDialogKind === "confirm" ? false : null);
});
document.addEventListener("keydown", event => {
  if (event.key === "Escape" && pendingDialogResolver) {
    event.preventDefault();
    finishDialog(pendingDialogKind === "confirm" ? false : null);
  }
});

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
    ["overview","Beranda"],["apps","Aplikasi"],["files","File"],["ai","Asisten AI"],["storage","Disk"],["services","Servis"],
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

function setRing(selector,value,color){
 const element=$(selector);if(!element)return;
 const circumference=2*Math.PI*33,percent=Math.max(0,Math.min(100,Number(value||0)));
 element.style.strokeDasharray=String(circumference);
 element.style.strokeDashoffset=String(circumference*(1-percent/100));
 if(color)element.setAttribute("stroke",color);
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

function getTimeGreeting(){
 const hour=new Date().getHours();
 if(hour<4)return "Belum tidur ya";
 if(hour<11)return "Selamat pagi";
 if(hour<15)return "Selamat siang";
 if(hour<18)return "Selamat sore";
 return "Selamat malam";
}
function updateGreeting(data){
 const title=$("#greeting-title");if(!title)return;
 const temp=data&&data.temperature!=null?Number(data.temperature):47;
 const cpu=data&&data.cpu?Number(data.cpu.percent):20;
 const mem=data&&data.memory?Number(data.memory.percent):45;
 let tail="server kamu santai",mood="Semua lancar",tone="pill-ok";
 if(temp>=75){tail="server agak panas nih";mood="Perlu dicek";tone="pill-bad";}
 else if(cpu>=85||mem>=88){tail="server lagi kerja keras";mood="Beban tinggi";tone="pill-warn";}
 else if(cpu>=60){tail="server lagi lumayan sibuk";mood="Agak ramai";tone="pill-warn";}
 title.innerHTML=getTimeGreeting()+", "+tail+' <span class="wave-hand">👋</span>';
 title.dataset.initialized="true";
 const pill=$("#hero-status-pill");
 if(pill){pill.className="pill "+tone;pill.innerHTML='<span class="live-ping" style="color:currentColor;transform:scale(.8);"></span><span>'+mood+'</span>';}
}
function sparkSvgPath(values,color){
 const data=(values||[]).slice(-14);if(data.length<2)return "";
 const max=Math.max(...data,30),min=Math.min(...data,0),span=Math.max(10,max-min),w=70,h=26,p=2;
 const points=data.map((v,i)=>({x:p+(i/(data.length-1))*(w-p*2),y:h-p-((v-min)/span)*(h-p*2)}));
 let path="M"+points[0].x.toFixed(1)+" "+points[0].y.toFixed(1);
 for(let i=0;i<points.length-1;i++){
  const cx=((points[i].x+points[i+1].x)/2).toFixed(1),cy=((points[i].y+points[i+1].y)/2).toFixed(1);
  path+=" Q"+points[i].x.toFixed(1)+" "+points[i].y.toFixed(1)+" "+cx+" "+cy;
 }
 path+=" L"+points[points.length-1].x.toFixed(1)+" "+points[points.length-1].y.toFixed(1);
 const last=points[points.length-1];
 return '<path d="'+path+'" fill="none" stroke="'+color+'" stroke-width="2" stroke-linecap="round" opacity=".88"/><circle cx="'+last.x.toFixed(1)+'" cy="'+last.y.toFixed(1)+'" r="2.6" fill="'+color+'"/>';
}
function renderMiniSparks(){
 const accent=getComputedStyle(document.documentElement).getPropertyValue("--accent").trim()||"#3B82F6";
 const cpu=$("#spark-cpu"),mem=$("#spark-mem");
 if(cpu)cpu.innerHTML=sparkSvgPath(state.cpu,accent);
 if(mem)mem.innerHTML=sparkSvgPath(state.memory,"#0EA5E9");
}

function renderOverviewPower(data){
 const status=$("#overview-power-status"),meta=$("#overview-power-meta");
 const watts=$("#overview-power-watts"),today=$("#overview-power-today"),month=$("#overview-power-month");
 const readings=data&&Array.isArray(data.readings)?data.readings.filter(item=>item&&typeof item==="object"):[];
 const profile=data&&data.estimate_profile&&typeof data.estimate_profile==="object"?data.estimate_profile:{};
 const formatEnergy=value=>{
  if(value==null)return "—";
  const number=Number(value);
  return Number.isFinite(number)&&number>=0?number.toFixed(3)+" kWh":"—";
 };
 if(!data||data.available!==true||!readings.length){
  status.className="pill pill-muted !py-0.5 !px-2 !text-[10px]";
  status.textContent="Belum tersedia";
  meta.textContent="Sensor daya tidak ditemukan dan belum ada preset untuk perangkat ini.";
  watts.textContent="—";
  today.textContent="—";
  month.textContent="—";
  return;
 }
 const reading=readings[0];
 const estimated=data.mode==="estimated";
 const automatic=profile.source==="automatic";
 status.className=(estimated?"pill pill-warn":"pill pill-ok")+" !py-0.5 !px-2 !text-[10px]";
 status.textContent=estimated?(automatic?"Estimasi otomatis":"Estimasi manual"):readings.length+" sensor";
 const label=typeof reading.label==="string"&&reading.label.trim()?reading.label.trim():"Sensor daya";
 const scope=typeof reading.scope==="string"&&reading.scope.trim()?reading.scope.trim():"Cakupan sensor tidak diketahui";
 meta.textContent=estimated
  ?String(profile.name||"Profil perangkat")+" · estimasi dari beban CPU"
  :label+" · "+scope;
 const current=reading.watts==null?null:Number(reading.watts);
 watts.textContent=current!==null&&Number.isFinite(current)&&current>=0?current.toFixed(2)+" W":"Menunggu sampel";
 today.textContent=formatEnergy(reading.today_kwh);
 month.textContent=formatEnergy(reading.month_kwh);
}
function renderOverview(d){
 state.lastOverview=d;
 $("#topbar-host").textContent=d.hostname;
 $("#sidebar-host").textContent=d.hostname;
 $("#host-name").textContent=d.hostname;
 $("#login-host-hint").textContent=d.hostname;
 $("#terminal-host").textContent=d.hostname;
 $("#host-platform").textContent=d.platform;
 $("#uptime-value").textContent=duration(d.uptime_seconds);
 $("#cpu-cores").textContent=d.cpu.cores+" core";
 $("#core-count").textContent=d.cpu.cores;
 $("#architecture-value").textContent=d.architecture;
 $("#last-updated").textContent=new Date().toLocaleTimeString("id-ID",{hour:"2-digit",minute:"2-digit",second:"2-digit"});
 const cpu=Math.round(d.cpu.percent),mem=Math.round(d.memory.percent);
 const temp=d.temperature==null?null:Number(d.temperature),disk=Math.round(d.root_disk.percent);
 $("#cpu-value").textContent=cpu;
 $("#cpu-mood").textContent=cpu<40?"Santai":cpu<75?"Lumayan":"Padat";
 $("#memory-value").textContent=mem;
 $("#mem-mood").textContent=mem<60?"Lega":mem<82?"Sedang":"Penuh";
 $("#memory-detail").textContent=bytes(d.memory.used)+" / "+bytes(d.memory.total);
 $("#temperature-value").textContent=temp==null?"—":temp.toFixed(1);
 $("#temperature-state").textContent=temp==null?"Tidak ada":temp<58?"Adem":temp<72?"Hangat":"Panas nih";
 $("#temperature-indicator").style.background=temp==null?"#708090":temp<58?"#22C55E":temp<72?"#F59E0B":"#EF4444";
 $("#disk-value").textContent=disk;
 $("#disk-mood").textContent=disk<65?"Lega":disk<85?"Cukup":"Hampir penuh";
 $("#disk-detail").textContent=bytes(d.root_disk.free)+" tersisa";
 setRing("#ring-cpu",cpu,cpu>80?"#EF4444":"var(--accent)");
 setRing("#ring-mem",mem,mem>85?"#EF4444":"#0EA5E9");
 setRing("#ring-temp",temp==null?0:Math.min(100,Math.max(8,((temp-25)/60)*100)),temp==null?"#708090":temp<58?"#22C55E":temp<72?"#F59E0B":"#EF4444");
 setRing("#ring-disk",disk,disk>85?"#EF4444":disk>70?"#F59E0B":"#22C55E");
 updateGreeting(d);
 state.cpu.push(cpu);state.cpu=state.cpu.slice(-24);
 state.memory.push(mem);state.memory=state.memory.slice(-24);
 renderMiniSparks();drawOverviewChart();
 $("#sidebar-led").classList.remove("offline");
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
 $$("#storage-device-list [data-mount-uuid]").forEach(b=>b.addEventListener("click",async()=>{const uuid=b.dataset.mountUuid,mountpoint=await dialogPrompt("Mountpoint di bawah /mnt:","/mnt/nexthira/"+uuid.slice(0,8));if(!mountpoint)return;const persistent=await dialogConfirm("Mount otomatis setiap restart? Ini menambahkan entri UUID ke /etc/fstab.");try{await api("/api/storage/mount-config",{method:"POST",body:{action:"mount",uuid,mountpoint,persistent}});toast("Disk berhasil di-mount.");await loadStorage();}catch(e){toast(e.message,true);}}));
 $$("#storage-device-list [data-unmount-uuid]").forEach(b=>b.addEventListener("click",async()=>{if(!await dialogConfirm("Unmount "+b.dataset.unmount+" dan hapus entri fstab Nexthira bila ada?"))return;try{await api("/api/storage/mount-config",{method:"POST",body:{action:"unmount",uuid:b.dataset.unmountUuid,mountpoint:b.dataset.unmount,remove_persistent:true}});toast("Filesystem berhasil di-unmount.");await loadStorage();}catch(e){toast(e.message,true);}}));
 $$("#storage-device-list [data-smart]").forEach(b=>b.addEventListener("click",()=>loadStorageSmart(b.dataset.smart).catch(e=>toast(e.message,true))));
}
function renderServices(services){
 state.services=services||[];$("#service-count").textContent=state.services.length+" servis";
 $("#overview-services").innerHTML=state.services.slice(0,5).map(s=>{const active=s.active==="active",v=serviceVisual(s.name);return '<div class="px-5 py-3.5 flex items-center justify-between gap-3 hover:bg-[var(--surface-2)] transition-colors"><div class="flex items-center gap-3 min-w-0"><span class="w-9 h-9 rounded-[13px] flex items-center justify-center shrink-0" style="background:'+v.bg+';color:'+v.fg+';"><svg class="icon !w-4 !h-4"><use href="#'+v.icon+'"/></svg></span><div class="min-w-0"><div class="font-semibold text-[13.5px] truncate">'+esc(s.name.replace(/\.service$/,""))+'</div><div class="text-[11.5px] truncate" style="color:var(--text-3);">'+esc(s.description)+'</div></div></div><div class="flex items-center gap-2.5 shrink-0"><button class="btn btn-sm !p-2" data-service-action="restart" data-unit="'+esc(s.name)+'" title="Restart"><svg class="icon !w-3.5 !h-3.5"><use href="#i-refresh"/></svg></button><button class="toggle-btn '+(active?"on":"")+'" data-service-action="'+(active?"stop":"start")+'" data-unit="'+esc(s.name)+'" aria-label="'+(active?"Matikan ":"Nyalakan ")+esc(s.name)+'"></button></div></div>';}).join("")||'<div class="p-5 text-[13px]" style="color:var(--text-3);">Belum ada servis yang terdeteksi.</div>';
 bindServiceButtons("#overview-services");renderServiceList();
}
function renderServiceList(){
 const q=($("#service-search").value||"").toLowerCase(),rows=state.services.filter(s=>(s.name+" "+s.description+" "+s.active).toLowerCase().includes(q));
 $("#service-list").innerHTML=rows.map(s=>{const active=s.active==="active",v=serviceVisual(s.name);return '<div class="px-5 py-4 flex flex-wrap items-center justify-between gap-3 hover:bg-[var(--surface-2)] transition-colors"><div class="flex items-center gap-3.5 min-w-0 flex-1"><span class="w-10 h-10 rounded-[14px] flex items-center justify-center shrink-0" style="background:'+v.bg+';color:'+v.fg+';"><svg class="icon !w-4 !h-4"><use href="#'+v.icon+'"/></svg></span><div class="min-w-0"><div class="flex items-center gap-2"><strong class="text-[14.5px]">'+esc(s.name.replace(/\.service$/,""))+'</strong><span class="pill '+(active?"pill-ok":"pill-muted")+'">'+(active?"Jalan":"Mati")+'</span></div><div class="text-[12.5px] mt-0.5 truncate" style="color:var(--text-3);">'+esc(s.description)+'</div></div></div><div class="flex items-center gap-2"><button class="btn btn-sm" data-service-action="restart" data-unit="'+esc(s.name)+'">Restart</button><button class="toggle-btn '+(active?"on":"")+'" data-service-action="'+(active?"stop":"start")+'" data-unit="'+esc(s.name)+'" aria-label="'+(active?"Matikan ":"Nyalakan ")+esc(s.name)+'"></button></div></div>';}).join("")||'<div class="p-10 text-center text-[13.5px]" style="color:var(--text-3);">Nggak ada servis yang cocok.</div>';
 bindServiceButtons("#service-list");
}
function renderProcesses(processes,target){
 state.processes=processes||[];
 const compact=target==="#overview-processes";
 const query=compact?"":($("#process-search").value||"").toLowerCase();
 const rows=state.processes.filter(p=>(p.name+" "+p.user+" "+p.pid).toLowerCase().includes(query)).slice(0,compact?5:30);
 const maxMemory=Math.max(1,...state.processes.map(p=>Number(p.memory||0)));
 $(target).innerHTML=rows.map(p=>{
  const share=Math.max(8,Math.round((Number(p.memory||0)/maxMemory)*100));
  const memory='<div class="min-w-[82px]"><div class="tabular font-semibold text-[12.5px]">'+bytes(p.memory)+'</div><div class="h-1.5 rounded-full mt-1 overflow-hidden" style="background:var(--surface-2);"><i class="block h-full rounded-full" style="width:'+share+'%;background:var(--accent);"></i></div></div>';
  const status='<span class="pill '+(p.status==="running"?"pill-ok":"pill-muted")+'">'+(p.status==="running"?"Aktif":"Tidur")+'</span>';
  return compact
   ? '<tr><td style="color:var(--text);"><strong class="font-semibold">'+esc(p.name||"—")+'</strong></td><td>'+memory+'</td><td>'+status+'</td></tr>'
   : '<tr><td style="color:var(--text);"><strong class="font-semibold">'+esc(p.name||"—")+'</strong></td><td class="tabular font-mono">'+p.pid+'</td><td>'+esc(p.user)+'</td><td>'+memory+'</td><td>'+status+'</td></tr>';
 }).join("")||(compact?'<tr><td colspan="3" class="loading-row">Belum ada proses.</td></tr>':'<tr><td colspan="5" class="loading-row">Tidak ada proses yang cocok.</td></tr>');
}
function renderUsers(users){
 $("#user-list").innerHTML=(users||[]).map((u,i)=>{const admin=u.uid===0||(u.groups||[]).includes("sudo"),protectedUser=u.uid===0||u.username==="mallssz",actions=protectedUser?'<span class="pill pill-muted">Dilindungi</span>':'<div class="flex flex-wrap gap-1.5"><button class="btn btn-sm" data-user-action="lock" data-user="'+esc(u.username)+'">Kunci</button><button class="btn btn-sm" data-user-action="unlock" data-user="'+esc(u.username)+'">Buka</button><button class="btn btn-sm btn-danger" data-user-action="delete" data-user="'+esc(u.username)+'">Hapus</button></div>';return '<div class="px-5 py-4 flex flex-wrap justify-between items-center gap-3 text-[13.5px] hover:bg-[var(--surface-2)] transition-colors"><div class="flex items-center gap-3.5 min-w-0"><span class="w-10 h-10 rounded-full flex items-center justify-center text-white font-bold text-[13px] shrink-0" style="background:'+AVATAR_GRADS[i%AVATAR_GRADS.length]+';box-shadow:inset 0 1px 0 rgba(255,255,255,.35);">'+esc((u.username||"?").slice(0,2).toUpperCase())+'</span><div class="min-w-0"><div class="flex flex-wrap items-center gap-2"><strong>'+esc(u.username)+'</strong><span class="pill '+(admin?"pill-accent":"pill-muted")+'">'+(admin?"Admin":"Biasa")+'</span></div><div class="text-[12px] truncate" style="color:var(--text-3);">UID '+u.uid+' • '+esc(u.home)+' • '+esc(String(u.shell||"").split("/").pop())+'</div></div></div>'+actions+'</div>';}).join("")||'<div class="p-10 text-center text-[13.5px]" style="color:var(--text-3);">Belum ada akun lokal.</div>';
 $$("#user-list [data-user-action]").forEach(b=>b.addEventListener("click",async()=>{const action=b.dataset.userAction,user=b.dataset.user;if(action==="delete"&&!await dialogConfirm("Hapus akun "+user+" beserta direktori home-nya?"))return;try{await api("/api/users/"+encodeURIComponent(user)+"/"+action,{method:"POST",body:{}});toast("Akun "+user+": "+action+".");await loadUsers();}catch(e){toast(e.message,true);}}));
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


function fileEditorMode(path) {
  const ext = String(path || "").split(".").pop().toLowerCase();
  return ({py:"python",js:"javascript",mjs:"javascript",cjs:"javascript",ts:"javascript",tsx:"javascript",jsx:"javascript",json:"javascript",html:"htmlmixed",htm:"htmlmixed",xhtml:"htmlmixed",css:"css",scss:"css",yaml:"yaml",yml:"yaml",sh:"shell",bash:"shell",zsh:"shell",sql:"sql",md:"markdown",markdown:"markdown",xml:"xml",svg:"xml"})[ext] || "text/plain";
}
function fileEditorValue() {
  const current = state.fileEditor;
  if (!current) return "";
  return current.editor ? current.editor.getValue() : $("#file-editor-source").value;
}
async function openFileEditor(path) {
  try {
    const data = await api("/api/files/read?path=" + encodeURIComponent(path));
    const textarea = $("#file-editor-source"), modal = $("#file-editor-modal");
    if (state.fileEditor?.editor) state.fileEditor.editor.toTextArea();
    state.fileEditor = {path:data.path, original:data.content, editor:null};
    $("#file-editor-title").textContent = data.path.split("/").pop();
    $("#file-editor-path").textContent = data.path;
    $("#file-editor-language").textContent = fileEditorMode(data.path).replace("text/plain","Plain text").toUpperCase();
    textarea.value = data.content;
    $("#file-editor-search").value = "";
    $("#file-editor-lines").textContent = data.content.split("\n").length + " lines";
    modal.classList.remove("hidden"); modal.classList.add("flex");
    if (window.CodeMirror && typeof window.CodeMirror.fromTextArea === "function") {
      const editor = window.CodeMirror.fromTextArea(textarea, {lineNumbers:true,mode:fileEditorMode(data.path),theme:"material-darker",lineWrapping:false,indentUnit:2,tabSize:2,autofocus:true,viewportMargin:20});
      editor.setSize("100%","min(58vh, 620px)");
      editor.on("change", instance => {
        $("#file-editor-lines").textContent = instance.lineCount() + " lines";
        $("#file-editor-dirty").classList.toggle("hidden", instance.getValue() === state.fileEditor?.original);
      });
      state.fileEditor.editor = editor;
      setTimeout(() => editor.refresh(), 30);
    } else {
      textarea.focus();
      textarea.oninput = () => {
        $("#file-editor-lines").textContent = textarea.value.split("\n").length + " lines";
        $("#file-editor-dirty").classList.toggle("hidden", textarea.value === state.fileEditor?.original);
      };
    }
    $("#file-editor-dirty").classList.add("hidden");
  } catch(error) { toast(error.message,true); }
}
async function closeFileEditor(force = false) {
  if (!state.fileEditor) return;
  if (!force && fileEditorValue() !== state.fileEditor.original && !await dialogConfirm("Perubahan belum disimpan. Tutup editor dan buang perubahan?")) return;
  if (state.fileEditor.editor) state.fileEditor.editor.toTextArea();
  state.fileEditor = null;
  $("#file-editor-modal").classList.add("hidden"); $("#file-editor-modal").classList.remove("flex");
}
async function saveFileEditor() {
  if (!state.fileEditor) return;
  const button = $("#file-editor-save"); button.disabled = true;
  try {
    const result = await api("/api/files/write",{method:"POST",body:{path:state.fileEditor.path,content:fileEditorValue()}});
    state.fileEditor.original = fileEditorValue();
    $("#file-editor-dirty").classList.add("hidden");
    toast(result.backup_created ? "File tersimpan. Backup versi sebelumnya dibuat otomatis." : "File tidak berubah.");
    await loadFiles(state.filePath);
  } catch(error) { toast(error.message,true); }
  finally { button.disabled = false; }
}
function searchFileEditor(direction = 1) {
  const query = $("#file-editor-search").value;
  if (!query || !state.fileEditor) return;
  const editor = state.fileEditor.editor;
  if (editor && typeof editor.getSearchCursor === "function") {
    let cursor = editor.getSearchCursor(query, editor.getCursor());
    let found = direction < 0 ? cursor.findPrevious() : cursor.findNext();
    if (!found) {
      cursor = editor.getSearchCursor(query, direction < 0 ? {line:editor.lineCount(),ch:0} : {line:0,ch:0});
      found = direction < 0 ? cursor.findPrevious() : cursor.findNext();
    }
    if (!found) return toast("Teks tidak ditemukan.",true);
    editor.setSelection(cursor.from(),cursor.to()); editor.focus(); return;
  }
  const input = $("#file-editor-source"), content = input.value;
  const start = direction < 0 ? Math.max(0,input.selectionStart-1) : input.selectionEnd;
  let index = direction < 0 ? content.lastIndexOf(query,start) : content.indexOf(query,start);
  if (index < 0) index = direction < 0 ? content.lastIndexOf(query) : content.indexOf(query);
  if (index < 0) return toast("Teks tidak ditemukan.",true);
  input.focus(); input.setSelectionRange(index,index+query.length);
}
async function sendFileToAI() {
  if (!state.fileEditor) return;
  const content = fileEditorValue();
  if (content.length > 9000) return toast("File terlalu besar untuk dikirim ke AI dari editor (maksimal 9.000 karakter).",true);
  const name = state.fileEditor.path.split("/").pop();
  await closeFileEditor(true);
  await navigate("ai");
  $("#ai-chat-input").value = "Bantu analisis file " + name + ". Jelaskan fungsinya dan beri saran perbaikan tanpa mengubah file secara otomatis.\n\nIsi file:\n" + content;
  $("#ai-chat-input").focus();
}
function renderAIGateway() {
  const endpoint = $("#ai-gateway-endpoint");
  if (endpoint) endpoint.textContent = location.origin + "/v1";
  const count = $("#ai-provider-count");
  if (count) count.textContent = state.aiProviders.length + " provider";
  const providerList = $("#ai-provider-list");
  if (providerList) providerList.innerHTML = state.aiProviders.map(provider => '<div class="rounded-xl border p-3 flex flex-wrap items-center justify-between gap-2" style="border-color:var(--line-soft);"><div class="min-w-0"><div class="flex flex-wrap items-center gap-2"><strong class="text-[12px]">'+esc(provider.name)+'</strong>'+(provider.default?'<span class="pill pill-ok">Default</span>':'')+'<span class="pill pill-muted">'+esc(provider.id)+'</span></div><p class="text-[11px] mt-1 truncate" style="color:var(--text-3);">'+esc(provider.model)+' · '+esc(provider.base_url)+'</p><p class="text-[10px] mt-1" style="color:var(--text-3);">'+(provider.api_key_configured?'API key tersimpan':'Tanpa API key')+'</p></div><div class="flex items-center gap-2">'+(provider.default?'':'<button type="button" class="btn btn-sm" data-ai-provider-default="'+esc(provider.id)+'">Jadikan default</button>')+'<button type="button" class="btn btn-sm" data-ai-provider-delete="'+esc(provider.id)+'">Hapus</button></div></div>').join("") || '<p class="text-[12px]" style="color:var(--text-3);">Belum ada provider terdaftar.</p>';
  const keyList = $("#ai-gateway-key-list");
  if (keyList) keyList.innerHTML = state.aiGatewayKeys.map(key => '<div class="rounded-xl border p-3 flex items-center justify-between gap-2" style="border-color:var(--line-soft);"><div class="min-w-0"><strong class="block text-[12px]">'+esc(key.name)+'</strong><span class="text-[10px]" style="color:var(--text-3);">••••'+esc(key.last_four)+' · '+esc(key.created_at||"")+'</span></div><button type="button" class="btn btn-sm" data-ai-gateway-key-delete="'+esc(key.id)+'">Cabut key</button></div>').join("") || '<p class="text-[12px]" style="color:var(--text-3);">Belum ada API key.</p>';
}

function formatAIAttachmentSize(size) {
  const value = Number(size || 0);
  return value >= 1048576 ? (value / 1048576).toFixed(1) + " MB" : Math.max(1, Math.round(value / 1024)) + " KB";
}
function renderPendingAIAttachments() {
  const target = $("#ai-chat-pending-files");
  if (!target) return;
  target.innerHTML = state.aiPendingAttachments.map(item =>
    '<span class="inline-flex items-center gap-2 rounded-xl border px-2.5 py-1.5 text-[10px]" style="border-color:var(--line-soft);background:var(--surface-2);">' +
      '<span>📎 '+esc(item.name)+' · '+formatAIAttachmentSize(item.size)+'</span>' +
      '<button type="button" class="font-bold" data-ai-pending-attachment-remove="'+esc(item.id)+'" aria-label="Remove '+esc(item.name)+'">×</button></span>'
  ).join("");
  target.classList.toggle("hidden", state.aiPendingAttachments.length === 0);
}
function readAIFileAsDataUrl(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ""));
    reader.onerror = () => reject(new Error("Gagal membaca file " + file.name + "."));
    reader.readAsDataURL(file);
  });
}
async function uploadAIAttachment(file) {
  if (file.size <= 0) throw new Error("File kosong: " + file.name);
  const dataUrl = await readAIFileAsDataUrl(file);
  const comma = dataUrl.indexOf(",");
  if (comma < 0) throw new Error("Format file tidak dapat dibaca: " + file.name);
  const result = await api("/api/ai/files", {
    method: "POST",
    body: {name: file.name, data: dataUrl.slice(comma + 1)}
  });
  state.aiPendingAttachments.push(result.attachment);
  renderPendingAIAttachments();
}
async function handleAIAttachmentSelection(event) {
  const files = Array.from(event.target.files || []);
  event.target.value = "";
  if (!files.length) return;
  const button = $("#ai-chat-attach");
  if (button) { button.disabled = true; button.textContent = "Mengunggah…"; }
  try {
    for (const file of files) await uploadAIAttachment(file);
    toast(files.length + " file siap dilampirkan.");
  } catch (error) {
    toast(error.message, true);
  } finally {
    if (button) { button.disabled = false; button.textContent = "＋ Lampirkan"; }
  }
}
async function removePendingAIAttachment(attachmentId) {
  const item = state.aiPendingAttachments.find(file => file.id === attachmentId);
  if (!item) return;
  state.aiPendingAttachments = state.aiPendingAttachments.filter(file => file.id !== attachmentId);
  renderPendingAIAttachments();
  try { await api("/api/ai/files/" + encodeURIComponent(attachmentId), {method:"DELETE", body:{}}); }
  catch (_) {}
}

function renderAIChat() {
  const target = $("#ai-chat-messages");
  if (!target) return;
  const rows = state.aiMessages.map(message => {
    const user = message.role === "user";
    const files = (message.attachments || []).map(file =>
      '<span class="inline-flex items-center gap-1.5 rounded-lg px-2 py-1 text-[10px] border" style="border-color:var(--line-soft);background:var(--surface-2);">📎 '+esc(file.name)+' · '+(Number(file.size||0)/1048576).toFixed(2)+' MB</span>'
    ).join("");
    return '<div class="ai-message '+(user?"user":"assistant")+'"><span class="ai-message-label">'+(user?"Kamu":"Nexthira AI")+'</span><div class="ai-message-body">'+esc(message.content)+'</div>'+(files?'<div class="flex flex-wrap gap-1.5 mt-2">'+files+'</div>':'')+'</div>';
  });
  const proposals = state.aiDeployments.map(item => '<div class="rounded-xl border p-3 space-y-2" style="border-color:var(--line-soft);background:var(--surface-2);"><div class="flex items-center justify-between gap-2"><strong class="text-[12px]">Proposal deploy: '+esc(item.name)+'</strong><span class="pill pill-warn">Menunggu persetujuan</span></div><p class="text-[11px]" style="color:var(--text-2);">'+esc(item.description)+'</p><div class="text-[11px] font-mono" style="color:var(--text-3);">App: '+esc(item.app_id)+' · Port: '+esc(item.port)+' · Data: '+esc(item.storage)+'</div><button type="button" class="btn btn-primary btn-sm" data-ai-deploy-approve="'+esc(item.id)+'">Setujui & deploy</button><p class="text-[10px]" style="color:var(--text-3);">Proposal kedaluwarsa otomatis setelah 15 menit.</p></div>').join("");
  const shellProposals = state.aiShellCommands.map(item => '<div class="rounded-xl border p-4 space-y-3" style="border-color:var(--warn);background:var(--surface-2);"><div class="flex flex-wrap items-center justify-between gap-2"><strong class="text-[12px]">Permintaan eksekusi shell</strong><span class="pill pill-warn">Menunggu persetujuan</span></div><div><p class="text-[10px] font-semibold mb-1" style="color:var(--text-3);">COMMAND</p><pre class="font-mono text-[11px] leading-relaxed whitespace-pre-wrap break-words rounded-xl p-3 overflow-auto max-h-64" style="background:var(--bg);color:var(--text);">'+esc(item.command)+'</pre></div><div class="grid grid-cols-1 sm:grid-cols-2 gap-2 text-[10px]" style="color:var(--text-2);"><div><strong>Working directory</strong><p class="font-mono break-all">'+esc(item.cwd)+'</p></div><div><strong>Timeout</strong><p>'+esc(item.timeout_seconds)+' seconds</p></div></div><p class="text-[10px] leading-relaxed" style="color:var(--warn);">Command akan berjalan dengan permission OS milik service NexthiraHome. Pada instalasi systemd, service berjalan sebagai root. Periksa command sebelum menyetujui.</p><div class="flex flex-wrap justify-end gap-2"><button type="button" class="btn btn-sm" data-ai-shell-reject="'+esc(item.id)+'">Tolak</button><button type="button" class="btn btn-primary btn-sm" data-ai-shell-approve="'+esc(item.id)+'">Setujui & jalankan command</button></div><p class="text-[10px]" style="color:var(--text-3);">Persetujuan berlaku untuk command ini saja. Proposal kedaluwarsa dalam 15 menit.</p></div>').join("");
  target.innerHTML = (rows.join("") || '<div class="ai-chat-empty"><strong>Asisten homelab siap membantu.</strong><span>Tanyakan Docker, Linux, Proxmox, jaringan, atau konfigurasi server.</span></div>') + proposals + shellProposals;
  target.scrollTop = target.scrollHeight;
}

function renderAgentWorkspace(data) {
  if (!data) return;
  const status = $("#ai-agent-workspace-status");
  if (status) {
    status.textContent = (data.status?.memories || 0) + " memories · " + (data.status?.active_skills || 0) + " active skills";
    status.className = "pill " + ((data.status?.memories || data.status?.skills) ? "pill-ok" : "pill-muted");
  }
  const memories = data.memories || [], skills = data.skills || [];
  const memoryCount = $("#ai-agent-memory-count"), skillCount = $("#ai-agent-skill-count");
  if (memoryCount) memoryCount.textContent = String(memories.length);
  if (skillCount) skillCount.textContent = String(skills.length);
  const memoryList = $("#ai-agent-memory-list");
  if (memoryList) memoryList.innerHTML = memories.map(item =>
    '<div class="rounded-xl border p-2.5 flex items-start justify-between gap-2" style="border-color:var(--line-soft);background:var(--surface);">' +
      '<div class="min-w-0"><p class="text-[12px] leading-relaxed break-words">' + esc(item.content) + '</p><p class="text-[10px] mt-1" style="color:var(--text-3);">' + esc(item.source || "user") + ' · ' + (item.updated_at ? new Date(item.updated_at * 1000).toLocaleString() : "") + '</p></div>' +
      '<button type="button" class="btn btn-sm btn-danger shrink-0" data-agent-memory-delete="' + esc(item.id) + '" aria-label="Delete memory">×</button>' +
    '</div>'
  ).join("") || '<p class="text-[12px] py-2" style="color:var(--text-3);">No saved memories yet. Ask the agent to remember a fact or add one here.</p>';
  const skillList = $("#ai-agent-skill-list");
  if (skillList) skillList.innerHTML = skills.map(item =>
    '<div class="rounded-xl border p-2.5 flex items-start justify-between gap-2" style="border-color:var(--line-soft);background:var(--surface);">' +
      '<div class="min-w-0"><div class="flex flex-wrap items-center gap-1.5"><strong class="text-[12px]">' + esc(item.name) + '</strong><span class="pill ' + (item.enabled ? 'pill-ok' : 'pill-muted') + '">' + (item.enabled ? 'Active' : 'Disabled') + '</span></div><p class="text-[10.5px] font-mono mt-1" style="color:var(--text-3);">' + esc(item.slug) + '</p><p class="text-[11px] mt-1" style="color:var(--text-2);">' + esc(item.description || "No description") + '</p></div>' +
      '<button type="button" class="btn btn-sm btn-danger shrink-0" data-agent-skill-delete="' + esc(item.slug) + '">Delete</button>' +
    '</div>'
  ).join("") || '<p class="text-[12px] py-2" style="color:var(--text-3);">No skills yet. Add reusable instructions above.</p>';
}
async function loadAgentWorkspace() {
  const [status, memories, skills] = await Promise.all([
    api("/api/ai/agent/status"), api("/api/ai/agent/memories"), api("/api/ai/agent/skills")
  ]);
  state.aiAgentWorkspace = {status, memories: memories.memories || [], skills: skills.skills || []};
  renderAgentWorkspace(state.aiAgentWorkspace);
}

async function loadAIGateway() {
  const [providers, keys, deployments] = await Promise.all([
    api("/api/ai/providers"), api("/api/ai/gateway/keys"), api("/api/ai/deployments")
  ]);
  state.aiProviders = providers.providers || [];
  state.aiGatewayKeys = keys.keys || [];
  state.aiDeployments = deployments.pending || [];
  renderAIGateway();
  renderAIChat();
}

function renderMessaging(data) {
  if (!data) return;
  const tg = data.telegram || {}, wa = data.whatsapp || {};
  const tgStatus = $("#messaging-telegram-status");
  if (tgStatus) {
    tgStatus.textContent = !tg.configured ? "Belum dikonfigurasi" : tg.connected ? "Terhubung" : tg.enabled ? "Menghubungkan" : "Terputus";
    tgStatus.className = "pill " + (tg.connected ? "pill-ok" : tg.enabled ? "pill-warn" : "pill-muted");
  }
  const tgMeta = $("#messaging-telegram-meta");
  if (tgMeta) tgMeta.textContent = (tg.bot_username ? "@" + tg.bot_username + " · " : "") + (tg.paired_count || 0) + " chat diizinkan" + (tg.last_update_at ? " · Pesan terakhir " + new Date(tg.last_update_at).toLocaleString() : "");
  const tgError = $("#messaging-telegram-error");
  if (tgError) { tgError.textContent = tg.last_error || ""; tgError.classList.toggle("hidden", !tg.last_error); }
  const tgDisconnect = $("#messaging-telegram-disconnect"), tgRemove = $("#messaging-telegram-remove");
  if (tgDisconnect) tgDisconnect.disabled = !tg.enabled;
  if (tgRemove) tgRemove.disabled = !tg.configured;

  const waLabels = {
    stopped:"Terputus", starting:"Memulai bridge…", waiting_qr:"Menunggu pemindaian QR",
    connected:"Terhubung", reconnecting:"Menghubungkan ulang", node_required:"Node.js 20+ diperlukan",
    dependencies_required:"Dependensi belum dipasang", logged_out:"Sesi keluar", error:"Kesalahan bridge"
  };
  const waStatus = $("#messaging-whatsapp-status");
  if (waStatus) {
    waStatus.textContent = waLabels[wa.status] || (wa.status || "Tidak diketahui");
    waStatus.className = "pill " + (wa.connected ? "pill-ok" : wa.enabled ? "pill-warn" : "pill-muted");
  }
  const waMeta = $("#messaging-whatsapp-meta");
  if (waMeta) waMeta.textContent = "Node.js " + (wa.node_version || "tidak ditemukan") + " · " + (wa.bridge_installed ? "Baileys terpasang" : "Baileys belum dipasang") + " · " + (wa.paired_count || 0) + " chat diizinkan";
  const waError = $("#messaging-whatsapp-error");
  if (waError) { waError.textContent = wa.last_error || ""; waError.classList.toggle("hidden", !wa.last_error); }
  const install = $("#messaging-whatsapp-install"), start = $("#messaging-whatsapp-start"), stop = $("#messaging-whatsapp-stop"), logout = $("#messaging-whatsapp-logout");
  if (install) { install.disabled = !wa.node_supported || !wa.npm_available || wa.bridge_installed || wa.enabled; install.textContent = wa.bridge_installed ? "Dependensi terpasang" : "Pasang dependensi bridge"; }
  if (start) { start.disabled = !wa.node_supported || !wa.bridge_installed || wa.enabled; }
  if (stop) { stop.disabled = !wa.enabled; }
  if (logout) { logout.disabled = !wa.enabled && wa.status === "stopped"; }
  const qrWrap = $("#messaging-whatsapp-qr-wrap"), qr = $("#messaging-whatsapp-qr");
  const qrUrl = typeof wa.qr_data_url === "string" && wa.qr_data_url.startsWith("data:image/png;base64,") ? wa.qr_data_url : "";
  if (qrWrap) qrWrap.classList.toggle("hidden", !qrUrl);
  if (qr && qrUrl && qr.src !== qrUrl) qr.src = qrUrl;

  const pairings = data.pending_pairings || [];
  const pendingCount = $("#messaging-pending-count");
  if (pendingCount) pendingCount.textContent = pairings.length + " menunggu";
  const pairList = $("#messaging-pairing-list");
  if (pairList) pairList.innerHTML = pairings.map(item =>
    '<div class="rounded-xl border p-3 space-y-2" style="border-color:var(--line-soft);">' +
      '<div class="flex flex-wrap items-center justify-between gap-2"><strong class="text-[12px]">' + esc(item.name) + '</strong><span class="pill pill-muted">' + esc(item.platform) + '</span></div>' +
      '<div class="text-[10.5px] font-mono break-all" style="color:var(--text-3);">' + esc(item.chat_id) + ' · Code ' + esc(item.code) + '</div>' +
      '<div class="flex justify-end gap-2"><button type="button" class="btn btn-sm btn-danger" data-msg-pair-reject="' + esc(item.id) + '">Tolak</button><button type="button" class="btn btn-sm btn-primary" data-msg-pair-approve="' + esc(item.id) + '">Setujui</button></div>' +
    '</div>'
  ).join("") || '<p class="text-[12px]" style="color:var(--text-3);">Belum ada permintaan pairing.</p>';

  const connections = data.connections || [];
  const connectionCount = $("#messaging-connection-count");
  if (connectionCount) connectionCount.textContent = connections.length + " chat";
  const connectionList = $("#messaging-connection-list");
  if (connectionList) connectionList.innerHTML = connections.map(item =>
    '<div class="rounded-xl border p-3 flex items-center justify-between gap-2" style="border-color:var(--line-soft);">' +
      '<div class="min-w-0"><strong class="block text-[12px] truncate">' + esc(item.name) + '</strong><span class="text-[10px] font-mono break-all" style="color:var(--text-3);">' + esc(item.platform) + ' · ' + esc(item.chat_id) + '</span></div>' +
      '<button type="button" class="btn btn-sm btn-danger shrink-0" data-msg-connection-remove="' + esc(item.platform) + '" data-msg-chat-id="' + esc(item.chat_id) + '">Cabut</button>' +
    '</div>'
  ).join("") || '<p class="text-[12px]" style="color:var(--text-3);">Belum ada chat yang dipasangkan.</p>';
}
async function loadMessaging() {
  if (state.messagingPollTimer) { clearTimeout(state.messagingPollTimer); state.messagingPollTimer = null; }
  const data = await api("/api/ai/messaging/status");
  state.messaging = data;
  renderMessaging(data);
  if (state.page === "ai" && ((data.telegram || {}).enabled || (data.whatsapp || {}).enabled)) {
    state.messagingPollTimer = setTimeout(() => loadMessaging().catch(() => {}), 4500);
  }
}
async function runMessagingAction(path, successMessage) {
  try {
    await api("/api/ai/messaging/" + path, {method:"POST", body:{}});
    if (successMessage) toast(successMessage);
    await loadMessaging();
  } catch (error) { toast(error.message, true); }
}

async function loadAgentShellCommands() {
  const result = await api("/api/ai/agent/shell/pending");
  state.aiShellCommands = result.pending || [];
  renderAIChat();
}
async function loadAI() {
  const config = await api("/api/ai/config");
  state.aiConfig = config;
  $("#ai-base-url").value = config.base_url || "";
  $("#ai-model").value = config.model || "";
  $("#ai-api-key").value = "";
  $("#ai-api-key-hint").textContent = config.api_key_configured ? "API key tersimpan di server. Kosongkan untuk mempertahankannya." : "Belum ada API key tersimpan. Untuk Ollama lokal, API key bisa dikosongkan.";
  $("#ai-status").textContent = config.configured ? (config.api_key_configured ? "Provider siap · API key tersimpan" : "Provider siap · tanpa API key") : "Belum dikonfigurasi";
  $("#ai-status").className = "pill " + (config.configured ? "pill-ok" : "pill-warn");
  await loadAIGateway();
  await loadAgentWorkspace();
  await loadAgentShellCommands();
  await loadMessaging();
}
async function saveAIConfig(event) {
  event.preventDefault();
  const button = $("#ai-config-save"); button.disabled = true;
  try {
    const config = await api("/api/ai/config",{method:"POST",body:{base_url:$("#ai-base-url").value.trim(),model:$("#ai-model").value.trim(),api_key:$("#ai-api-key").value,clear_api_key:$("#ai-clear-key").checked,provider_id:state.aiConfig?.provider_id||"default",provider_name:state.aiConfig?.provider_name||"Default"}});
    state.aiConfig = config;
    $("#ai-api-key").value = ""; $("#ai-clear-key").checked = false;
    $("#ai-api-key-hint").textContent = config.api_key_configured ? "API key tersimpan di server. Kosongkan untuk mempertahankannya." : "Tanpa API key.";
    $("#ai-status").textContent = config.configured ? "Provider tersimpan" : "Belum dikonfigurasi";
    $("#ai-status").className = "pill " + (config.configured ? "pill-ok" : "pill-warn");
    await loadAIGateway();
    toast("Konfigurasi AI tersimpan.");
  } catch(error) { toast(error.message,true); }
  finally { button.disabled = false; }
}
async function sendAIMessage(event) {
  if (event) event.preventDefault();
  const input = $("#ai-chat-input"), textValue = input.value.trim();
  const attachments = state.aiPendingAttachments.slice();
  if ((!textValue && !attachments.length) || state.aiBusy) return;
  if (!state.aiConfig?.configured) { toast("Atur provider AI dan model terlebih dahulu.",true); $("#ai-base-url").focus(); return; }
  state.aiMessages = state.aiMessages.slice(-23);
  state.aiMessages.push({
    role:"user",
    content:textValue || "Tolong analisis lampiran yang saya kirim.",
    attachments
  });
  state.aiPendingAttachments = [];
  renderPendingAIAttachments();
  input.value = ""; state.aiBusy = true; $("#ai-chat-send").disabled = true;
  $("#ai-status").textContent = "Menunggu respons AI…"; renderAIChat();
  try {
    const result = await api("/api/ai/chat",{method:"POST",body:{messages:state.aiMessages}});
    state.aiMessages.push({role:"assistant",content:result.message});
    (result.pending_deployments||[]).forEach(item=>{if(!state.aiDeployments.some(existing=>existing.id===item.id))state.aiDeployments.push(item);});
    (result.pending_shell_commands||[]).forEach(item=>{if(!state.aiShellCommands.some(existing=>existing.id===item.id))state.aiShellCommands.push(item);});
    $("#ai-status").textContent = "Terhubung · " + (result.model || state.aiConfig.model);
    $("#ai-status").className = "pill pill-ok";
  } catch(error) {
    state.aiMessages.push({role:"assistant",content:"Gagal menghubungi AI: " + error.message});
    $("#ai-status").textContent = "Provider error"; $("#ai-status").className = "pill pill-warn";
  } finally {
    state.aiBusy = false; $("#ai-chat-send").disabled = false; renderAIChat(); input.focus();
  }
}
async function resetAIChat() {
  if (state.aiBusy) return;
  const ids = [
    ...state.aiPendingAttachments.map(item => item.id),
    ...state.aiMessages.flatMap(item => (item.attachments || []).map(file => file.id))
  ];
  state.aiMessages = [];
  state.aiPendingAttachments = [];
  renderPendingAIAttachments();
  renderAIChat();
  await Promise.all(ids.map(id => api("/api/ai/files/" + encodeURIComponent(id), {method:"DELETE", body:{}}).catch(() => null)));
}

async function loadFiles(path){
 const list=$("#file-list");list.innerHTML='<div class="p-8 text-center text-[13px]" style="color:var(--text-3);">Memuat folder…</div>';
 try{const d=await api("/api/files?path="+encodeURIComponent(path||state.filePath||"/"));state.filePath=d.path;if(state.page==="files")history.replaceState(null,"","#/files?path="+encodeURIComponent(d.path));$("#file-path-input").value=d.path;
 let cur="",crumbs=['<button type="button" data-file-path="/" class="font-bold px-2 py-0.5 rounded-full hover:bg-[var(--surface-hover)]" style="color:var(--accent-text);">Beranda file</button>'];d.path.split("/").filter(Boolean).forEach(p=>{cur+="/"+p;crumbs.push('<span style="color:var(--text-3);">/</span><button type="button" data-file-path="'+esc(cur)+'" class="font-medium px-2 py-0.5 rounded-full hover:bg-[var(--surface-hover)]">'+esc(p)+'</button>');});$("#file-breadcrumb").innerHTML=crumbs.join("");$$("#file-breadcrumb [data-file-path]").forEach(b=>b.addEventListener("click",()=>loadFiles(b.dataset.filePath).catch(e=>toast(e.message,true))));
 const rows=[];if(d.parent!==null)rows.push('<div class="px-5 py-3"><button data-file-open="'+esc(d.parent)+'" class="text-[13px] font-semibold hover:underline" style="color:var(--text-2);">← Kembali ke folder atas</button></div>');
 (d.entries||[]).forEach(f=>{const dir=f.type==="directory",meta=dir?"Folder":bytes(f.size);rows.push('<div class="px-5 py-3.5 flex flex-wrap items-center justify-between gap-3 hover:bg-[var(--surface-2)] transition-colors"><div class="flex items-center gap-3.5 min-w-0 flex-1 text-[13.5px]"><span class="w-9 h-9 rounded-[12px] flex items-center justify-center shrink-0" style="background:'+(dir?"var(--accent-soft)":"var(--surface-2)")+';color:'+(dir?"var(--accent-text)":"var(--text-3)")+';"><svg class="icon !w-4 !h-4"><use href="#'+(dir?"i-folder":"i-file")+'"/></svg></span>'+(dir?'<button data-file-open="'+esc(f.path)+'" class="hover:underline font-semibold truncate">'+esc(f.name)+'</button>':'<span class="truncate font-medium">'+esc(f.name)+'</span>')+'</div><div class="flex flex-wrap items-center gap-2 text-[12px]"><span class="hidden sm:inline mr-1" style="color:var(--text-3);">'+meta+'</span><button class="btn btn-sm !px-2.5" data-fact="download" data-name="'+esc(f.name)+'"'+(dir?" disabled":"")+'>Unduh</button>'+(!dir&&f.size<=1048576?'<button class="btn btn-sm" data-fact="edit" data-name="'+esc(f.name)+'">Edit</button>':"")+'<button class="btn btn-sm" data-fact="rename" data-name="'+esc(f.name)+'">Ubah nama</button><button class="btn btn-sm btn-danger" data-fact="delete" data-name="'+esc(f.name)+'">Hapus</button></div></div>');});
 list.innerHTML=rows.join("")||'<div class="p-12 text-center text-[13.5px]" style="color:var(--text-3);">Folder ini masih kosong.</div>';$$("#file-list [data-file-open]").forEach(b=>b.addEventListener("click",()=>loadFiles(b.dataset.fileOpen).catch(e=>toast(e.message,true))));$$("#file-list [data-fact]").forEach(b=>b.addEventListener("click",()=>fileAction(b.dataset.fact,b.dataset.name)));
 }catch(e){list.innerHTML='<div class="p-10 text-center text-[13px]" style="color:var(--bad);">'+esc(e.message||"Folder tidak dapat dibuka.")+'</div>';throw e;}
}
async function fileAction(action,name){
 const path=state.filePath+(state.filePath==="/"?"":"/")+name;
 if(action==="download"){const r=await fetch("/api/files/download?path="+encodeURIComponent(path),{credentials:"same-origin"});if(!r.ok){toast("Download failed.",true);return;}const blob=await r.blob(),a=document.createElement("a");a.href=URL.createObjectURL(blob);a.download=name;a.click();URL.revokeObjectURL(a.href);return;}
 if(action==="edit"){await openFileEditor(path);return;}
 if(action==="delete"){if(!await dialogConfirm('Delete "'+name+'"? Folders must be empty.'))return;try{await api("/api/files/delete",{method:"POST",body:{directory:state.filePath,name}});toast("Deleted.");await loadFiles(state.filePath);}catch(e){toast(e.message,true);}return;}
 const next=await dialogPrompt("New name:",name);if(!next||next===name)return;try{await api("/api/files/rename",{method:"POST",body:{directory:state.filePath,name,new_name:next}});toast("Renamed.");await loadFiles(state.filePath);}catch(e){toast(e.message,true);}
}
async function uploadFiles(list){for(const f of Array.from(list||[])){const u="/api/files/upload?directory="+encodeURIComponent(state.filePath)+"&filename="+encodeURIComponent(f.name);const r=await fetch(u,{method:"POST",credentials:"same-origin",headers:{"X-Requested-With":"NexthiraHome","Content-Type":"application/octet-stream"},body:f});let d={};try{d=await r.json();}catch(_){}if(!r.ok)throw new Error(d.detail||"Upload failed.");}toast("Upload complete.");await loadFiles(state.filePath);}

async function loadStorage() {
  const d = await api("/api/storage"); renderStorage(d.devices || []); renderOverviewStorage(d.devices || []);
}
async function loadServices() { const d = await api("/api/services"); renderServices(d.services || []); }
async function loadProcesses(){
 const data=await api("/api/processes");
 renderProcesses(data.processes||[],"#process-list");
}
async function loadLogs(){
 const data=await api("/api/logs?lines="+$("#log-lines").value);
 state.logLines=data.lines||[];
 renderFilteredLogs();
}
function renderFilteredLogs(){
 const lines=state.logLevel==="ALL"?state.logLines:state.logLines.filter(line=>line.toUpperCase().includes(state.logLevel));
 $("#log-output").innerHTML=lines.map(line=>{
  const error=line.includes("ERROR"),warning=line.includes("WARN"),info=line.includes("INFO");
  const bg=error?"rgba(239,68,68,.14)":warning?"rgba(245,158,11,.14)":info?"rgba(34,197,94,.12)":"rgba(255,255,255,.06)";
  const fg=error?"#F87171":warning?"#FBBF24":info?"#4ADE80":"#E5E7EB";
  return '<div class="px-3 py-2 rounded-xl" style="background:'+bg+';color:'+fg+';">'+esc(line)+'</div>';
 }).join("")||'<div class="p-6 text-center" style="color:#9CA3AF;">Tidak ada baris log yang cocok.</div>';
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
    const installed = Boolean(engine.installed);
    const ready = Boolean(engine.ready);
    const status = ready ? "Siap" : installed ? (engine.active ? "Perlu pemeriksaan" : "Berhenti") : "Belum terpasang";
    const tone = ready ? "pill-ok" : installed ? "pill-warn" : "pill-muted";
    let actions = "";
    if (!installed) {
      actions = '<button type="button" class="btn btn-sm btn-primary" data-db-install="' + esc(engine.id) + '">' + (engine.id === "mariadb" ? "Pasang MariaDB" : "Pasang PostgreSQL") + '</button>';
    } else if (engine.active) {
      actions = '<button type="button" class="btn btn-sm" data-db-service="restart" data-db-engine="' + esc(engine.id) + '">Restart</button><button type="button" class="btn btn-sm btn-danger" data-db-service="stop" data-db-engine="' + esc(engine.id) + '">Stop</button>';
    } else {
      actions = '<button type="button" class="btn btn-sm btn-primary" data-db-service="start" data-db-engine="' + esc(engine.id) + '">Start service</button>';
    }
    return '<div class="card card-hover p-5 flex flex-wrap justify-between items-center gap-3"><div class="flex items-center gap-3.5 min-w-0">' +
      '<span class="app-squircle !w-11 !h-11" style="background:' + (ready ? 'linear-gradient(135deg,#10B981,#0D9488)' : 'var(--surface-2)') + ';color:' + (ready ? '#fff' : 'var(--text-3)') + ';"><svg class="icon !w-5 !h-5"><use href="#i-database"/></svg></span>' +
      '<div class="min-w-0"><strong class="text-[16px]">' + esc(engine.label) + '</strong><div class="text-[12.5px] mt-0.5" style="color:var(--text-3);">' +
      esc(engine.version || (installed ? "Versi tidak diketahui" : "Belum terpasang")) + ' • Port ' + esc(engine.port) +
      (engine.error ? ' • ' + esc(engine.error) : "") + '</div></div></div><div class="flex flex-wrap items-center gap-2"><span class="pill ' + tone + '">' +
      status + '</span>' + actions + '</div></div>';
  }).join("") || '<div class="p-8 text-center text-[13px]" style="color:var(--text-3);">Belum ada mesin database yang tersedia.</div>';
  const output = (install && install.output || []).join("\n");
  $("#db-install-output").textContent = output;
  $("#db-install-output").classList.toggle("hidden", !output);
}
function renderDatabaseList(rows) {
  const items = rows || [];
  $("#db-database-count").textContent = items.length + " DATABASES";
  $("#db-database-list").innerHTML = items.map(row =>
    '<div class="px-5 py-3.5 flex flex-wrap justify-between items-center gap-3 text-[13.5px] hover:bg-[var(--surface-2)] transition-colors">' +
      '<div class="flex items-center gap-3 min-w-0"><span class="w-9 h-9 rounded-[12px] flex items-center justify-center" style="background:var(--accent-soft);color:var(--accent-text);"><svg class="icon !w-4 !h-4"><use href="#i-database"/></svg></span>' +
      '<div><strong>' + esc(row.name) + '</strong><div class="text-[11.5px]" style="color:var(--text-3);">' + esc(databaseEngineLabel(row.engine)) + '</div></div></div>' +
      '<div class="flex gap-1.5"><button type="button" class="btn btn-sm" data-db-backup-one="' + esc(row.name) + '" data-db-engine="' + esc(row.engine) + '">Backup</button>' +
      '<button type="button" class="btn btn-sm btn-danger" data-db-drop="' + esc(row.name) + '" data-db-engine="' + esc(row.engine) + '">Hapus</button></div></div>'
  ).join("") || '<div class="p-10 text-center text-[13.5px]" style="color:var(--text-3);">Belum ada database. Pasang mesin dan buat database pertamamu.</div>';
}
function renderDatabaseUsers(rows) {
  const items = rows || [];
  $("#db-user-count").textContent = items.length + " USERS";
  $("#db-user-list").innerHTML = items.map(row =>
    '<div class="px-5 py-3.5 flex flex-wrap justify-between items-center gap-3 text-[13px] hover:bg-[var(--surface-2)] transition-colors">' +
      '<div class="flex items-center gap-3 min-w-0"><span class="w-9 h-9 rounded-[12px] flex items-center justify-center" style="background:var(--sky-soft);color:var(--sky);"><svg class="icon !w-4 !h-4"><use href="#i-users"/></svg></span>' +
      '<div><strong>' + esc(row.username) + '</strong><div class="text-[11.5px]" style="color:var(--text-3);">' + esc(databaseEngineLabel(row.engine)) + ' · host ' + esc(row.host) + '</div></div></div>' +
      '<div class="flex flex-wrap gap-1.5"><button type="button" class="btn btn-sm" data-db-user-grant="' + esc(row.username) + '" data-db-engine="' + esc(row.engine) + '" data-db-host="' + esc(row.host) + '">Hak akses</button>' +
      '<button type="button" class="btn btn-sm" data-db-user-reset="' + esc(row.username) + '" data-db-engine="' + esc(row.engine) + '" data-db-host="' + esc(row.host) + '">Password</button>' +
      '<button type="button" class="btn btn-sm btn-danger" data-db-user-delete="' + esc(row.username) + '" data-db-engine="' + esc(row.engine) + '" data-db-host="' + esc(row.host) + '">Hapus</button></div></div>'
  ).join("") || '<div class="p-8 text-center text-[13px]" style="color:var(--text-3);">Belum ada user database.</div>';
}
function renderDatabaseBackups(rows) {
  const items = rows || [];
  $("#db-backup-list").innerHTML = items.map(row =>
    '<div class="px-5 py-3.5 flex flex-wrap justify-between items-center gap-3 text-[13px] hover:bg-[var(--surface-2)] transition-colors">' +
      '<div class="flex items-center gap-3 min-w-0"><span class="w-9 h-9 rounded-[12px] flex items-center justify-center" style="background:var(--surface-2);color:var(--text-2);"><svg class="icon !w-4 !h-4"><use href="#i-file"/></svg></span>' +
      '<div class="min-w-0"><strong class="font-mono text-[12px]">' + esc(row.filename) + '</strong><div class="text-[11px]" style="color:var(--text-3);">' +
      esc(row.database) + ' · ' + esc(databaseEngineLabel(row.engine)) + ' · ' + esc(row.created) + ' UTC · ' + bytes(row.size) + '</div></div></div>' +
      '<div class="flex flex-wrap gap-1.5"><button type="button" class="btn btn-sm" data-db-download="' + esc(row.filename) + '">Unduh</button>' +
      '<button type="button" class="btn btn-sm" data-db-restore="' + esc(row.filename) + '" data-db-engine="' + esc(row.engine) + '" data-db-name="' + esc(row.database) + '">Pulihkan</button></div></div>'
  ).join("") || '<div class="p-8 text-center text-[13px]" style="color:var(--text-3);">Belum ada backup database.</div>';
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
    const confirmation = await dialogPrompt('Type "' + name + '" to permanently delete this database:');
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
async function loadSystemBackups(){
 const d=await api("/api/backups/system");let db={engines:[],databases:[]};try{db=await api("/api/databases");}catch(_){}state.backupDatabaseSnapshot=db;
 const sel=$("#backup-schedule-engine"),prev=sel.value,ready=(db.engines||[]).filter(x=>x.ready);sel.innerHTML=ready.map(x=>'<option value="'+esc(x.id)+'">'+esc(x.label)+'</option>').join("")||'<option value="">Tidak ada mesin siap</option>';if(ready.some(x=>x.id===prev))sel.value=prev;syncBackupScheduleDbOptions();syncBackupScheduleType();
 const backups=d.backups||[];$("#system-backup-list").innerHTML=backups.map(x=>'<div class="px-5 py-3.5 flex flex-wrap justify-between items-center gap-3 text-[13px] hover:bg-[var(--surface-2)] transition-colors"><div class="flex items-center gap-3 min-w-0"><span class="w-9 h-9 rounded-[12px] flex items-center justify-center" style="background:var(--accent-soft);color:var(--accent-text);">▣</span><div class="min-w-0"><strong class="font-mono text-[12px]">'+esc(x.filename)+'</strong><div class="text-[11.5px]" style="color:var(--text-3);">'+esc(x.created)+' · '+bytes(x.size)+'</div></div></div><button class="btn btn-sm" data-system-backup-download="'+esc(x.filename)+'">Unduh</button></div>').join("")||'<div class="p-8 text-center text-[13px]" style="color:var(--text-3);">Belum ada backup file sistem.</div>';
 $("#system-restore-file").innerHTML=backups.map(x=>'<option value="'+esc(x.filename)+'">'+esc(x.filename)+'</option>').join("")||'<option value="">Tidak ada arsip backup</option>';$("#system-restore-file").disabled=!backups.length;$("#system-restore-form").querySelector('button[type="submit"]').disabled=!backups.length;
 const schedules=d.schedules||[];$("#backup-schedule-list").innerHTML=schedules.map(x=>{const target=x.type==="database"?"Database · "+x.engine+" / "+x.database:"File · "+x.source;return '<div class="px-5 py-3.5 flex flex-wrap justify-between items-center gap-3 text-[13px] hover:bg-[var(--surface-2)] transition-colors"><div class="min-w-0"><strong>'+esc(target)+'</strong><div class="text-[11.5px]" style="color:var(--text-3);">Setiap '+esc(x.interval_hours)+' jam · simpan '+esc(x.retention_days)+' hari · berikutnya '+new Date(x.next_run*1000).toLocaleString()+(x.last_error?" · ERROR: "+esc(x.last_error):"")+'</div></div><button class="btn btn-sm btn-danger" data-backup-schedule-delete="'+esc(x.id)+'">Hapus jadwal</button></div>';}).join("")||'<div class="p-8 text-center text-[13px]" style="color:var(--text-3);">Belum ada jadwal backup.</div>';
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
function powerDisplayText(value,fallback){
 return typeof value==="string"&&value.trim()?value.trim():fallback;
}
function renderPowerMonitoring(data){
 const readings=data&&Array.isArray(data.readings)?data.readings.filter(item=>item&&typeof item==="object"):[];
 const status=$("#power-monitor-status"),grid=$("#power-monitor-grid"),note=$("#power-monitor-note");
 const config=data&&data.estimate_config&&typeof data.estimate_config==="object"?data.estimate_config:{};
 const profile=data&&data.estimate_profile&&typeof data.estimate_profile==="object"?data.estimate_profile:{};
 const autoProfile=data&&data.auto_profile&&typeof data.auto_profile==="object"?data.auto_profile:(profile.source==="automatic"?profile:null);
 const enabled=$("#power-estimate-enabled"),idleInput=$("#power-estimate-idle"),peakInput=$("#power-estimate-peak"),formStatus=$("#power-estimate-form-status");
 const autoCard=$("#power-estimate-auto-card"),autoName=$("#power-estimate-auto-name"),autoSummary=$("#power-estimate-auto-summary"),confidence=$("#power-estimate-confidence");
 if(enabled)enabled.checked=config.enabled===true;
 if(idleInput)idleInput.value=config.idle_watts==null?"":String(config.idle_watts);
 if(peakInput)peakInput.value=config.peak_watts==null?"":String(config.peak_watts);
 if(autoCard)autoCard.classList.toggle("hidden",!autoProfile);
 if(autoName&&autoProfile)autoName.textContent=String(autoProfile.name||"Profil perangkat otomatis");
 if(autoSummary&&autoProfile){
  const idle=Number(autoProfile.idle_watts),active=Number(autoProfile.peak_watts);
  const sensorPrefix=data&&data.mode==="measured"?"Sensor aktual sedang dipakai; preset ini hanya cadangan. ":"";
  autoSummary.textContent=sensorPrefix+"Preset "+String(autoProfile.hardware_match||autoProfile.name||"perangkat terdeteksi")+
   ": sekitar "+(Number.isFinite(idle)?idle.toFixed(1):"—")+" W saat idle dan "+(Number.isFinite(active)?active.toFixed(1):"—")+
   " W sebagai referensi beban ringan. Ini kisaran acuan, bukan batas maksimum pasti.";
 }
 if(confidence)confidence.textContent=autoProfile&&autoProfile.confidence==="low"?"Referensi · akurasi rendah":"Profil terdeteksi";
 if(formStatus){
  formStatus.textContent=data&&data.mode==="measured"
   ?"Sensor aktual menjadi sumber utama. Estimasi hanya cadangan."
   :config.enabled&&config.configured
    ?"Profil manual aktif · menggantikan preset otomatis"
    :autoProfile
     ?"Profil otomatis akan dipakai. Tidak perlu mengisi angka manual."
     :config.configured
      ?"Profil manual tersimpan tetapi nonaktif."
      :"Perangkat belum punya preset otomatis. Kalibrasi manual hanya opsional.";
 }
 if(!data||data.available!==true||!readings.length){
  status.className="pill pill-muted";
  status.textContent="Data belum tersedia";
  grid.innerHTML='<div class="rounded-2xl p-4 text-[13px] md:col-span-2 xl:col-span-3" style="background:var(--surface-2);color:var(--text-2);">Sensor daya aktual tidak ditemukan. Jika perangkat punya preset otomatis, NexthiraHome akan menghitung estimasinya tanpa input manual.</div>';
  note.textContent="Perangkat yang belum dikenal tidak akan diberi angka Watt secara asal. Kalibrasi manual hanya tersedia sebagai opsi.";
  return;
 }
 const estimated=data.mode==="estimated";
 const automatic=profile.source==="automatic";
 status.className=estimated?"pill pill-warn":"pill pill-ok";
 status.textContent=estimated?(automatic?"Estimasi otomatis aktif":"Estimasi manual aktif"):readings.length+" sensor terdeteksi";
 note.textContent=estimated
  ?powerDisplayText(data.message,"Estimasi software berdasarkan beban CPU dan profil perangkat, bukan pengukuran langsung.")
  :powerDisplayText(data.message,"Pembacaan sensor aktual. Cakupan pengukuran mengikuti sensor dan driver.");
 grid.innerHTML=readings.map(reading=>{
  const current=reading.watts==null?null:Number(reading.watts);
  const watts=current!==null&&Number.isFinite(current)&&current>=0?current.toFixed(2)+" W":"Menunggu sampel";
  const formatEnergy=value=>{if(value==null)return "—";const number=Number(value);return Number.isFinite(number)&&number>=0?number.toFixed(4)+" kWh":"—";};
  const energy=formatEnergy(reading.energy_kwh),today=formatEnergy(reading.today_kwh),month=formatEnergy(reading.month_kwh);
  return '<div class="rounded-2xl p-4 border space-y-3" style="border-color:var(--line-soft);background:var(--surface-2);">'+
   '<div class="min-w-0"><div class="font-semibold text-[13px] truncate">'+esc(powerDisplayText(reading.label,"Sensor daya"))+'</div><div class="text-[11px] mt-1" style="color:var(--text-3);">'+esc(powerDisplayText(reading.provider,"Provider tidak diketahui"))+' · '+esc(powerDisplayText(reading.scope,"Cakupan tidak diketahui"))+'</div></div>'+
   '<div><div class="text-[11px]" style="color:var(--text-3);">Daya saat ini</div><div class="text-[25px] font-extrabold tabular mt-0.5">'+watts+'</div></div>'+
   '<div class="grid grid-cols-2 gap-3 text-[12px]">'+
    '<div><div style="color:var(--text-3);">Hari ini</div><strong class="tabular">'+today+'</strong></div>'+
    '<div><div style="color:var(--text-3);">Bulan ini</div><strong class="tabular">'+month+'</strong></div>'+
    '<div class="col-span-2"><div style="color:var(--text-3);">Terpantau sejak NexthiraHome merekam</div><strong class="tabular">'+energy+'</strong></div>'+
   '</div></div>';
 }).join("");
}

function renderMonitoringBot(data) {
  if (!data) return;
  const status = $("#monitoring-bot-status");
  if (status) {
    status.textContent = !data.configured ? "Belum dikonfigurasi" : data.connected ? "Terhubung" : data.enabled ? "Menghubungkan" : "Nonaktif";
    status.className = "pill " + (data.connected ? "pill-ok" : data.enabled ? "pill-warn" : "pill-muted");
  }
  const meta = $("#monitoring-bot-meta");
  if (meta) {
    const last = data.last_update_at ? " · Update " + new Date(data.last_update_at).toLocaleString() : "";
    meta.textContent = (data.bot_username ? "@" + data.bot_username + " · " : "") +
      (data.paired_count || 0) + " chat disetujui · " + (data.subscribed_count || 0) + " langganan alert" + last;
  }
  const tokenState = $("#monitoring-bot-token-state");
  if (tokenState) tokenState.textContent = data.configured ? "Token tersimpan aman di server; token tidak ditampilkan kembali." : "Token belum disimpan.";
  const error = $("#monitoring-bot-error");
  if (error) { error.textContent = data.last_error || ""; error.classList.toggle("hidden", !data.last_error); }
  const toggle = $("#monitoring-bot-toggle"), remove = $("#monitoring-bot-remove");
  if (toggle) { toggle.disabled = !data.configured; toggle.textContent = data.enabled ? "Nonaktifkan bot" : "Aktifkan bot"; }
  if (remove) remove.disabled = !data.configured;

  const settings = data.notification_settings || {};
  const metrics = settings.metrics || {};
  if (!state.monitoringBotSettingsDirty) {
    ["cpu","memory","disk","temperature"].forEach(metric => {
      const input = $("#monitoring-bot-alert-" + metric);
      if (input) input.checked = metrics[metric] !== false;
    });
    const recovery = $("#monitoring-bot-send-recovery");
    if (recovery) recovery.checked = settings.send_recovery !== false;
    const quiet = settings.quiet_hours || {};
    const quietEnabled = $("#monitoring-bot-quiet-enabled");
    const quietStart = $("#monitoring-bot-quiet-start");
    const quietEnd = $("#monitoring-bot-quiet-end");
    if (quietEnabled) quietEnabled.checked = quiet.enabled === true;
    if (quietStart) quietStart.value = quiet.start || "22:00";
    if (quietEnd) quietEnd.value = quiet.end || "07:00";
    if (quietStart) quietStart.disabled = quiet.enabled !== true;
    if (quietEnd) quietEnd.disabled = quiet.enabled !== true;
    const settingsStatus = $("#monitoring-bot-settings-status");
    if (settingsStatus) settingsStatus.textContent = "Pengaturan tersimpan.";
  }

  const pairings = data.pending_pairings || [];
  const pendingCount = $("#monitoring-bot-pending-count");
  if (pendingCount) pendingCount.textContent = pairings.length + " menunggu";
  const pairingList = $("#monitoring-bot-pairing-list");
  if (pairingList) pairingList.innerHTML = pairings.map(item =>
    '<div class="mbot-list-item"><div class="mbot-list-item-main"><strong>' + esc(item.name) + '</strong><span class="mbot-chat-id">' + esc(item.chat_id) + ' · Kode ' + esc(item.code) + '</span></div>' +
    '<div class="mbot-row-actions"><button type="button" class="btn btn-sm btn-danger" data-monitor-pair-reject="' + esc(item.id) + '">Tolak</button><button type="button" class="btn btn-sm btn-primary" data-monitor-pair-approve="' + esc(item.id) + '">Setujui</button></div></div>'
  ).join("") || '<p class="mbot-empty">Belum ada permintaan pairing.</p>';

  const connections = data.connections || [];
  const subscriptions = new Set((data.subscriptions || []).map(String));
  const connectionCount = $("#monitoring-bot-connection-count");
  if (connectionCount) connectionCount.textContent = connections.length + " chat";
  const connectionList = $("#monitoring-bot-connection-list");
  if (connectionList) connectionList.innerHTML = connections.map(item => {
    const chatId = String(item.chat_id);
    const subscribed = subscriptions.has(chatId);
    return '<div class="mbot-list-item"><div class="mbot-list-item-main"><strong>' + esc(item.name) + '</strong><span class="mbot-chat-id">Telegram · ' + esc(chatId) + '</span></div>' +
      '<div class="mbot-row-actions"><button type="button" class="btn btn-sm ' + (subscribed ? "btn-primary" : "") + '" data-monitor-chat-subscription="' + esc(chatId) + '" data-enabled="' + (subscribed ? "true" : "false") + '">' + (subscribed ? "Alert aktif" : "Aktifkan alert") + '</button>' +
      '<button type="button" class="btn btn-sm btn-danger" data-monitor-chat-remove="' + esc(chatId) + '">Cabut</button></div></div>';
  }).join("") || '<p class="mbot-empty">Belum ada chat yang dipasangkan.</p>';

  const testChat = $("#monitoring-bot-test-chat");
  if (testChat) {
    const selected = testChat.value;
    testChat.innerHTML = '<option value="">Pilih chat yang disetujui</option>' + connections.map(item =>
      '<option value="' + esc(item.chat_id) + '">' + esc(item.name) + ' · ' + esc(item.chat_id) + '</option>'
    ).join("");
    if (connections.some(item => String(item.chat_id) === selected)) testChat.value = selected;
    else if (connections.length === 1) testChat.value = String(connections[0].chat_id);
  }
  const testButton = $("#monitoring-bot-test-send");
  if (testButton) testButton.disabled = !data.configured || !connections.length || !testChat?.value;
}

async function loadMonitoringBot() {
  if (state.monitoringBotPollTimer) { clearTimeout(state.monitoringBotPollTimer); state.monitoringBotPollTimer = null; }
  const data = await api("/api/monitoring-bot/status");
  state.monitoringBot = data;
  renderMonitoringBot(data);
  if (state.page === "monitoring" && data.enabled) {
    state.monitoringBotPollTimer = setTimeout(() => loadMonitoringBot().catch(() => {}), 5000);
  }
}
async function saveMonitoringBot(event) {
  event.preventDefault();
  const button = $("#monitoring-bot-connect"), input = $("#monitoring-bot-token");
  button.disabled = true;
  try {
    await api("/api/monitoring-bot/config", {method:"POST", body:{token:input.value.trim()}});
    input.value = "";
    toast("Monitoring Bot Telegram token tersimpan dan diverifikasi.");
    await loadMonitoringBot();
  } catch (error) { toast(error.message, true); }
  finally { button.disabled = false; }
}

async function saveMonitoringBotSettings(event) {
  event.preventDefault();
  const button = $("#monitoring-bot-settings-save");
  const start = $("#monitoring-bot-quiet-start").value;
  const end = $("#monitoring-bot-quiet-end").value;
  if ($("#monitoring-bot-quiet-enabled").checked && start === end) {
    toast("Jam mulai dan selesai tidak boleh sama.", true);
    return;
  }
  const notification_settings = {
    metrics: {
      cpu: $("#monitoring-bot-alert-cpu").checked,
      memory: $("#monitoring-bot-alert-memory").checked,
      disk: $("#monitoring-bot-alert-disk").checked,
      temperature: $("#monitoring-bot-alert-temperature").checked
    },
    send_recovery: $("#monitoring-bot-send-recovery").checked,
    quiet_hours: {
      enabled: $("#monitoring-bot-quiet-enabled").checked,
      start,
      end
    }
  };
  button.disabled = true;
  try {
    await api("/api/monitoring-bot/settings", {method:"POST", body:{notification_settings}});
    state.monitoringBotSettingsDirty = false;
    toast("Pengaturan Monitoring Bot disimpan.");
    await loadMonitoringBot();
  } catch (error) { toast(error.message, true); }
  finally { button.disabled = false; }
}

async function sendMonitoringBotTest() {
  const button = $("#monitoring-bot-test-send");
  const chat_id = $("#monitoring-bot-test-chat").value;
  if (!chat_id) return;
  button.disabled = true;
  try {
    await api("/api/monitoring-bot/test", {method:"POST", body:{chat_id}});
    toast("Pesan uji Monitoring Bot berhasil dikirim ke Telegram.");
    await loadMonitoringBot();
  } catch (error) { toast(error.message, true); }
  finally { button.disabled = false; }
}

async function loadMonitoring(){
 const [d,power]=await Promise.all([
  api("/api/monitoring?hours="+Number($("#monitor-hours").value||24)),
  api("/api/power").catch(error=>({available:false,message:error.message,readings:[]})),
 ]);
 const samples=d.samples||[],last=samples[samples.length-1]||{},names={cpu:"CPU",memory:"RAM",disk:"Disk",temperature:"Suhu"},colors={cpu:"var(--accent-text)",memory:"#0EA5E9",disk:"#F59E0B",temperature:"#22C55E"};
 renderPowerMonitoring(power);
 $("#monitor-stat-grid").innerHTML=["cpu","memory","disk","temperature"].map(m=>'<div class="card card-hover p-4 sm:p-5"><div class="text-[12.5px] font-medium" style="color:var(--text-3);">'+names[m]+'</div><div class="text-[28px] font-extrabold mt-1 tabular" style="color:'+colors[m]+';">'+(last[m]==null?"—":Number(last[m]).toFixed(1)+(m==="temperature"?"°C":"%"))+'</div></div>').join("");
 const cpu=monitorPath(samples,"cpu"),mem=monitorPath(samples,"memory"),disk=monitorPath(samples,"disk");$("#monitor-chart").innerHTML='<path class="grid-line" d="M25 16H875 M25 96H875 M25 176H875"/><path class="cpu-line" d="'+cpu+'"/><path class="memory-line" d="'+mem+'"/><path class="disk-line" d="'+disk+'"/>'+(samples.length?"":'<text x="25" y="35" fill="#9aa8ca">Belum ada sampel. Monitor mencatat setiap 30 detik.</text>');
 const t=d.thresholds||{};["cpu","memory","disk","temperature"].forEach(m=>$("#threshold-"+m).value=t[m]==null?"":t[m]);const alerts=d.alerts||[];$("#monitor-alert-count").textContent=alerts.length+" CATATAN";
 loadMonitoringBot().catch(error=>{const target=$("#monitoring-bot-error");if(target){target.textContent=error.message;target.classList.remove("hidden");}});
 $("#monitor-alert-list").innerHTML=alerts.map(a=>'<div class="p-3.5 rounded-2xl flex justify-between items-center gap-3 text-[13px]" style="background:var(--surface-2);"><div class="min-w-0"><strong class="capitalize">'+esc(a.metric)+' '+Number(a.value).toFixed(1)+(a.metric==="temperature"?" °C":"%")+' (batas '+esc(a.threshold)+')</strong><div class="text-[11.5px]" style="color:var(--text-3);">'+(a.resolved_at?"Sudah normal":"Masih aktif")+(a.acknowledged_at?" • Sudah dibaca":"")+' · '+new Date(a.ts*1000).toLocaleString()+'</div></div>'+(!a.acknowledged_at?'<button class="btn btn-sm shrink-0" data-alert-ack="'+a.id+'">Oke</button>':"")+'</div>').join("")||'<div class="text-[13px] py-4 text-center" style="color:var(--text-3);">Semua rapi, nggak ada alert aktif.</div>';
}

async function loadAppUpdate(force){
 $("#app-update-summary").textContent="Memeriksa branch main…";
 try{const d=await api("/api/system/app-update"+(force?"?force=true":"")),installed=d.installed_commit&&d.installed_commit!=="unknown"?d.installed_commit.slice(0,7):"unknown";
 $("#app-update-details").innerHTML='<div class="py-2.5 flex justify-between gap-3"><span style="color:var(--text-3);">Build terpasang</span><strong class="text-right">'+esc(installed)+'</strong></div><div class="py-2.5 flex justify-between gap-3"><span style="color:var(--text-3);">Main terbaru</span><strong class="text-right">'+esc(d.latest_short||"unavailable")+'</strong></div>'+(d.latest_message?'<div class="py-2.5 flex justify-between gap-3"><span style="color:var(--text-3);">Commit terbaru</span><strong class="text-right">'+esc(d.latest_message)+'</strong></div>':"")+(d.latest_date?'<div class="py-2.5 flex justify-between gap-3"><span style="color:var(--text-3);">Tanggal commit</span><strong class="text-right">'+esc(new Date(d.latest_date).toLocaleString())+'</strong></div>':"");
 $("#app-update-led").classList.toggle("update-available",d.update_available===true);$("#app-update-summary").textContent=d.update_available?"Versi NexthiraHome yang lebih baru tersedia.":d.error?"Pemeriksaan update gagal: "+d.error:!d.installed_build_known?"Build terpasang tidak diketahui. Jalankan ulang install.sh dari Git clone.":"NexthiraHome sudah versi terbaru.";
 $("#app-update-command").textContent=d.update_available&&!String(d.update_command||"").startsWith("git -C ")?"cd /path/to/NexthiraHome\n"+d.update_command:d.update_command;$("#app-update-command").classList.toggle("hidden",!d.update_available);
 }catch(e){$("#app-update-summary").textContent=e.message;}
}

async function loadSystem(){
 const d=await api("/api/system/info"),p=d.platform||{},pretty=p.os_name||(d.os_release.match(/PRETTY_NAME="([^"]+)"/)||[,"Unknown OS"])[1];
 const rows=[["Nama server",d.hostname],["Sistem",pretty],["Keluarga OS",p.os_family||"unknown"],["Mode runtime",p.mode||"unknown"],["Kernel",d.kernel],["Arsitektur",d.architecture],["Python",d.python],["Paket manager",d.package_manager],["Init system",p.init_system||"none"],["Hak akses",p.is_root?"Root":"Unprivileged"]];
 $("#system-details").innerHTML=rows.map(r=>'<div class="py-2.5 flex justify-between gap-3"><span style="color:var(--text-3);">'+esc(r[0])+'</span><strong class="font-semibold text-right">'+esc(r[1])+'</strong></div>').join("");
 const names={system_metrics:"Metrik host",terminal:"Terminal web",package_updates:"Update paket OS",service_management:"Manajemen servis",system_logs:"Log sistem",user_management:"Pengguna Linux",storage_management:"Disk dan mount",smart_health:"SMART health",database_management:"Manajer database",app_store:"App Store Docker",power_management:"Kontrol daya host",network_diagnostics:"Diagnostik jaringan",backup_restore:"Backup dan pemulihan",mobile_server:"Mode server Android",battery_monitoring:"Sensor baterai Android",boot_startup:"Autostart Termux:Boot"},caps=p.capabilities||{};
 $("#mobile-server-card")?.classList.toggle("hidden",p.is_termux!==true);
 if(p.is_termux===true) await loadMobileServer();
 $("#platform-capabilities").innerHTML='<div class="capability-heading">DUKUNGAN FITUR · '+esc(String(p.mode||"unknown").toUpperCase())+'</div>'+Object.entries(names).map(([k,label])=>{const c=caps[k]||{},ok=c.supported===true;return '<div class="platform-capability"><span><strong>'+label+'</strong><small>'+esc(c.reason||"Tidak dilaporkan oleh adapter OS.")+'</small></span><b class="'+(ok?"capability-supported":"capability-unavailable")+'">'+(ok?"TERSEDIA":"TIDAK TERSEDIA")+'</b></div>';}).join("");
 const gated={storage:"storage_management",services:"service_management",logs:"system_logs",apps:"app_store",databases:"database_management",users:"user_management",terminal:"terminal"};
 Object.entries(gated).forEach(([page,key])=>{const ok=Boolean(caps[key]&&caps[key].supported);document.querySelectorAll('[data-page="'+page+'"],[data-mob="'+page+'"],[data-sheet="'+page+'"]').forEach(el=>el.classList.toggle("hidden",!ok));});
 const pack=caps.package_updates||{};$("#run-update").disabled=pack.supported!==true;$("#package-update-description").textContent=pack.supported?"NexthiraHome mendeteksi "+(p.package_manager||"package manager")+" untuk update sistem.":(pack.reason||"Update paket tidak tersedia di lingkungan ini.");
 const power=caps.power_management||{};document.querySelectorAll("[data-power]").forEach(b=>b.disabled=power.supported!==true);$("#power-description").textContent=power.supported?"Kontrol daya ditangani oleh "+(p.init_system||"init system")+".":(power.reason||"Restart dan shutdown tidak tersedia di lingkungan ini.");
 const add=$("#add-user-open");if(add)add.disabled=(caps.user_management||{}).supported!==true;const access=$("#access-level");if(access)access.textContent=p.is_root?"ROOT ACCESS":"UNPRIVILEGED";
 $("#kernel-value").textContent=d.kernel;$("#footer-kernel").textContent=d.kernel;$("#terminal-host").textContent=d.hostname;$("#host-platform").textContent=pretty;
}

async function loadMobileServer(){
 const card=$("#mobile-server-card");if(!card)return;
 try{
  const d=await api("/api/mobile/status");
  card.classList.toggle("hidden",d.mobile!==true);
  if(d.mobile!==true)return;
  const battery=d.battery||{};
  const tile=(label,value)=>'<div class="rounded-2xl p-3" style="background:var(--surface-2);border:1px solid var(--line-soft)"><div class="text-[11px]" style="color:var(--text-3)">'+esc(label)+'</div><strong class="block text-[14px] mt-1 tabular-nums">'+esc(value)+'</strong></div>';
  if(battery.available){
   const values=[
    ["Persentase baterai",battery.percentage==null?"—":battery.percentage+"%"],
    ["Suhu baterai",battery.temperature_c==null?"—":battery.temperature_c+" °C"],
    ["Tegangan baterai",battery.voltage_mv==null?"—":battery.voltage_mv+" mV"],
    ["Arus baterai",battery.current_ma==null?"—":battery.current_ma+" mA"],
    ["Kesehatan baterai",battery.health||"—"],
    ["Status baterai",battery.status||"—"],
    ["Siklus baterai",battery.cycle_count==null?"—":battery.cycle_count],
    ["Sumber daya",battery.plugged||"—"],
    ["Teknologi baterai",battery.technology||"—"],
    ["Baterai terpasang",battery.present==null?"—":battery.present?"Ya":"Tidak"]
   ];
   $("#mobile-battery-grid").innerHTML=values.map(item=>tile(item[0],item[1])).join("");
  }else{
   $("#mobile-battery-grid").innerHTML='<div class="col-span-full rounded-2xl p-3 text-[12px]" style="background:var(--surface-2);color:var(--text-3)">'+esc(battery.message||"Sensor baterai belum tersedia.")+'</div>';
  }
  const hardware=d.hardware_sensors||{},sensorList=hardware.sensors||[];
  $("#mobile-sensor-count").textContent=hardware.available?String(hardware.count??sensorList.length):"—";
  $("#mobile-sensor-inventory").innerHTML=hardware.available&&sensorList.length
   ?sensorList.map(sensor=>{
     const detail=[sensor.vendor,sensor.sensor_type,sensor.resolution==null?"":"res "+sensor.resolution,sensor.power_ma==null?"":"power "+sensor.power_ma+" mA"].filter(Boolean).join(" · ");
     return '<div class="rounded-xl p-2.5 min-w-0" style="background:var(--surface-2);border:1px solid var(--line-soft)"><div class="text-[12px] font-semibold break-words">'+esc(sensor.name)+'</div><div class="text-[10.5px] mt-1 break-words" style="color:var(--text-3)">'+esc(detail||"Metadata tidak dilaporkan")+'</div></div>';
    }).join("")
   :'<div class="col-span-full text-[12px]" style="color:var(--text-3)">'+esc(hardware.message||"Sensor perangkat belum tersedia.")+'</div>';
  const zones=d.thermal_zones||[];
  $("#mobile-thermal-grid").innerHTML=zones.length
   ?zones.map(zone=>tile(zone.name,zone.temperature_c+" °C")).join("")
   :'<div class="col-span-full text-[11.5px]" style="color:var(--text-3)">Data zona suhu tidak tersedia pada perangkat ini.</div>';
  $("#mobile-server-state").textContent=d.listen_host==="127.0.0.1"?"LOCAL ONLY":"LAN ACTIVE";
  $("#mobile-network-mode").value=d.network_mode||"local";
  $("#mobile-boot-enabled").checked=d.boot_enabled===true;
  $("#mobile-wake-lock").checked=d.wake_lock_enabled===true;
  const lines=[d.network_message||""];
  if(d.active_url)lines.push("Aktif: "+d.active_url);
  if(d.lan_url)lines.push("Alamat LAN: "+d.lan_url);
  if(d.restart_required)lines.push("Jalankan nexthira-home restart di Termux untuk menerapkan perubahan.");
  if(d.boot_enabled)lines.push("Skrip Termux:Boot sudah dibuat.");
  $("#mobile-server-status").textContent=lines.filter(Boolean).join(" ");
 }catch(error){
  card.classList.remove("hidden");
  $("#mobile-server-status").textContent=error.message;
 }
}

function initMobileServerControls(){
 $("#mobile-network-form")?.addEventListener("submit",async event=>{
  event.preventDefault();
  const button=event.currentTarget.querySelector('button[type="submit"]');button.disabled=true;
  try{
   const result=await api("/api/mobile/network",{method:"POST",body:{mode:$("#mobile-network-mode").value}});
   toast(result.restart_required?"Mode jaringan disimpan. Restart NexthiraHome dari Termux untuk menerapkannya.":"Mode jaringan disimpan.");
   await loadMobileServer();
  }catch(error){toast(error.message,true);}
  finally{button.disabled=false;}
 });
 $("#mobile-boot-form")?.addEventListener("submit",async event=>{
  event.preventDefault();
  const button=event.currentTarget.querySelector('button[type="submit"]');button.disabled=true;
  try{
   const result=await api("/api/mobile/boot",{method:"POST",body:{enabled:$("#mobile-boot-enabled").checked,wake_lock:$("#mobile-wake-lock").checked}});
   toast(result.enabled?"Skrip Termux:Boot dibuat. Pastikan aplikasi pendamping sudah dibuka sekali.":"Autostart dinonaktifkan.");
   await loadMobileServer();
  }catch(error){toast(error.message,true);}
  finally{button.disabled=false;}
 });
 $("#mobile-server-refresh")?.addEventListener("click",()=>loadMobileServer().catch(error=>toast(error.message,true)));
 $("#mobile-sensor-scan")?.addEventListener("click",async event=>{
  const button=event.currentTarget,status=$("#mobile-sensor-status"),readings=$("#mobile-sensor-readings");
  button.disabled=true;button.textContent="Membaca data sensor…";
  status.textContent="";readings.innerHTML="";
  try{
   const result=await api("/api/mobile/sensors");
   const samples=result.sensors||[];
   if(samples.length){
    readings.innerHTML=samples.map(sensor=>{
     const values=(sensor.values||[]).map(value=>Number(value).toFixed(3)).join(", ");
     return '<div class="rounded-2xl p-3" style="background:var(--surface-2);border:1px solid var(--line-soft)"><div class="text-[11px] font-semibold" style="color:var(--text-3)">'+esc(sensor.name)+'</div><strong class="block text-[13px] mt-1 tabular-nums break-words">'+esc(values+(sensor.unit?" "+sensor.unit:""))+'</strong>'+(sensor.accuracy?'<div class="text-[10px] mt-1" style="color:var(--text-3)">Accuracy '+esc(sensor.accuracy)+'</div>':"")+'</div>';
    }).join("");
   }
   status.textContent=result.message||("Sampel diterima: "+samples.length);
   if(result.sampled_at)status.textContent+=" · "+new Date(result.sampled_at*1000).toLocaleTimeString();
   if(!result.available)toast(result.message||"Sensor perangkat tidak tersedia.",true);
  }catch(error){status.textContent=error.message;toast(error.message,true);}
  finally{button.disabled=false;button.textContent="Baca seluruh sensor sekali";}
 });
}

async function refreshAll() {
  try {
    const results = await Promise.all([
      api("/api/overview"),api("/api/storage"),api("/api/network"),api("/api/services"),api("/api/processes"),
      api("/api/power").catch(()=>({available:false,readings:[]}))
    ]);
    renderOverview(results[0]); renderStorage(results[1].devices || []); renderOverviewStorage(results[1].devices || []);
    renderNetwork(results[2]); renderServices(results[3].services || []); renderProcesses(results[4].processes || [], "#overview-processes");
    renderOverviewPower(results[5]);
  } catch(e) { $("#sidebar-led").classList.add("offline"); toast(e.message, true); }
}
const ROUTABLE_PAGES = new Set(["overview","storage","network","proxmox","proxmox-monitoring","lan","monitoring","files","services","processes","logs","terminal","apps","ai","databases","backups","users","settings"]);
function readRoute() {
  const raw = location.hash.replace(/^#\/?/, "");
  const [pagePart, queryPart] = raw.split("?");
  const page = ROUTABLE_PAGES.has(pagePart) ? pagePart : "overview";
  const params = new URLSearchParams(queryPart || "");
  return { page, filePath: page === "files" ? (params.get("path") || "/") : null };
}

function renderOverviewApps(data){
 const wrap=$("#overview-apps");if(!wrap)return;const installed=data.installed||[];
 const cards=installed.map(a=>{const running=(a.state||a.status)==="running",port=a.primary_port||a.port||"—";return '<div class="card card-hover p-4 flex items-center justify-between gap-3"><div class="flex items-center gap-3.5 min-w-0">'+appSquircle(a.id,a.icon)+'<div class="min-w-0"><div class="font-bold text-[14.5px] truncate">'+esc(a.name)+'</div><div class="text-[12px] flex items-center gap-1.5 mt-0.5" style="color:var(--text-3);"><span class="w-2 h-2 rounded-full" style="background:'+(running?"var(--ok)":"var(--warn)")+';"></span><span>'+(running?"Jalan lancar":"Berhenti")+(port!=="—"?" · :"+esc(port):" · tanpa port web")+'</span></div></div></div><div class="flex items-center gap-1.5 shrink-0"><button class="btn btn-sm !p-2" data-ov-applog="'+esc(a.id)+'" data-ov-appname="'+esc(a.name)+'" title="Lihat log"><svg class="icon !w-3.5 !h-3.5"><use href="#i-file"/></svg></button><button class="btn btn-sm !px-3" data-go="apps">Atur</button></div></div>';});
 cards.push('<button data-go="apps" class="card card-hover p-4 flex items-center justify-center gap-2.5 text-[13.5px] font-semibold cursor-pointer" style="border-style:dashed;border-width:1.5px;color:var(--text-2);background:transparent;box-shadow:none;"><span class="w-9 h-9 rounded-full flex items-center justify-center" style="background:var(--surface-2);"><svg class="icon !w-4 !h-4"><use href="#i-plus"/></svg></span>Pasang aplikasi lain</button>');
 wrap.innerHTML=cards.join("");$$("#overview-apps [data-go]").forEach(b=>b.onclick=()=>navigate(b.dataset.go));
 $$("#overview-apps [data-ov-applog]").forEach(b=>b.onclick=async()=>{try{const d=await api("/api/apps/"+encodeURIComponent(b.dataset.ovApplog)+"/logs");$("#app-logs-title").textContent="Log "+b.dataset.ovAppname;$("#app-logs-output").textContent=d.output||"Tidak ada output log.";$("#app-logs-modal").classList.remove("hidden");}catch(e){toast(e.message,true);}});
}
async function loadOverviewApps(){if(state.overviewAppsLoaded)return;const data=state.appStoreData||await api("/api/apps");state.appStoreData=data;renderOverviewApps(data);state.overviewAppsLoaded=true;}

function renderAppStore(data){
 state.appStoreData=data;renderOverviewApps(data);
 const runtime=data.runtime||{},ready=Boolean(runtime.installed&&runtime.running),badge=$("#app-runtime-badge");
 badge.className="app-runtime-badge "+(ready?"good":runtime.installed?"warning":"muted");badge.textContent=ready?"READY":runtime.installed?"STOPPED":"NOT INSTALLED";
 $("#app-runtime-summary").textContent=!runtime.installed?"Docker Engine belum terpasang. App Store menggunakan Docker hanya untuk katalog aplikasi; NexthiraHome tidak bergantung pada Docker.":!runtime.running?"Docker terpasang tetapi daemon tidak berjalan. "+(runtime.error||"Jalankan Docker untuk mengelola aplikasi."):"Docker Engine "+(runtime.version||"")+" berjalan pada "+(runtime.architecture||"perangkat ini")+".";
 const action=$("#app-runtime-action");action.classList.toggle("hidden",ready);action.dataset.runtimeAction=runtime.installed?"start":"install";action.textContent=runtime.installed?"Start Docker Engine":"Install Docker Engine";
 const catalog=data.catalog||[],categories=["Semua",...new Set(catalog.map(x=>x.category).filter(Boolean))];if(!categories.includes(state.appCategory))state.appCategory="Semua";
 $("#app-cat-pills").innerHTML=categories.map(c=>'<button class="btn btn-sm '+(state.appCategory===c?"btn-primary":"")+'" data-app-category="'+esc(c)+'">'+esc(c)+'</button>').join("");
 $$("#app-cat-pills [data-app-category]").forEach(b=>b.addEventListener("click",()=>{state.appCategory=b.dataset.appCategory;renderAppStore(state.appStoreData);}));
 const visible=state.appCategory==="Semua"?catalog:catalog.filter(x=>x.category===state.appCategory);$("#app-catalog-count").textContent=visible.length+" pilihan";
 $("#app-catalog-grid").innerHTML=visible.map(app=>{
  const installed=Boolean(app.installed),compatible=app.compatible!==false,port=(app.ports||[])[0],portText=port?(port.label?port.label+" · ":"")+port.host:"Port —",status=installed?"Terpasang":compatible?"Tersedia":"Tidak didukung",tone=installed?"pill-ok":compatible?"pill-muted":"pill-warn";
  const note=!compatible?(app.reason||"Tidak kompatibel dengan perangkat ini."):app.security_note||"";
  return '<article class="card card-hover p-5 flex flex-col justify-between gap-4"><div class="space-y-3"><div class="flex items-start justify-between gap-2"><div class="flex items-center gap-3.5">'+appSquircle(app.id,app.icon)+'<div><strong class="block text-[15.5px] font-bold">'+esc(app.name)+'</strong><span class="text-[12px]" style="color:var(--text-3);">'+esc(app.category||"Aplikasi")+(app.resource_level?" • "+esc(app.resource_level):"")+'</span></div></div><div class="flex items-center gap-1.5"><span class="pill '+tone+'">'+status+'</span>'+(app.is_custom?'<span class="pill pill-muted">CUSTOM</span>':"")+'</div></div><p class="text-[13px] leading-relaxed" style="color:var(--text-2);">'+esc(app.description)+'</p>'+(note?'<p class="text-[11.5px] leading-relaxed" style="color:'+(app.security_note?"var(--warn)":"var(--text-3)")+';">'+esc(note)+'</p>':"")+(app.image?'<div class="text-[11px] font-mono truncate" style="color:var(--text-3);">'+esc(app.image)+'</div>':"")+'</div><div class="pt-3.5 border-t flex items-center justify-between gap-2" style="border-color:var(--line-soft);"><span class="text-[12px] font-mono" style="color:var(--text-3);">'+esc(portText)+'</span><button class="btn btn-sm '+(!installed&&ready&&compatible?"btn-primary":"")+'" data-app-install="'+esc(app.id)+'" '+(installed||!ready||!compatible?"disabled":"")+'>'+(installed?"Sudah ada":compatible?"Pasang":"Tidak tersedia")+'</button>'+(app.is_custom&&!installed?'<button class="btn btn-sm btn-danger" data-app-custom-remove="'+esc(app.id)+'">Hapus</button>':"")+'</div></article>';
 }).join("")||'<div class="p-10 text-center text-[13.5px]" style="color:var(--text-3);">Tidak ada aplikasi pada kategori ini.</div>';
 const installed=data.installed||[];$("#app-installed-count").textContent=installed.length+" aplikasi";
 $("#app-installed-list").innerHTML=installed.map(a=>{const running=a.state==="running"||a.status==="running",port=a.primary_port||a.port||null,icon=(catalog.find(x=>x.id===a.id)||{}).icon,access=port?'<a class="btn btn-sm" href="'+esc(location.protocol+"//"+location.hostname+":"+port)+'" target="_blank" rel="noopener">Buka</a>':"";return '<div class="px-5 py-4 flex flex-wrap items-center justify-between gap-3 hover:bg-[var(--surface-2)] transition-colors"><div class="flex items-center gap-3.5 min-w-0">'+appSquircle(a.id,icon,'!w-11 !h-11')+'<div class="min-w-0"><div class="flex flex-wrap items-center gap-2"><strong class="text-[14.5px]">'+esc(a.name)+'</strong><span class="pill '+(running?"pill-ok":"pill-warn")+'">'+(running?"Jalan":"Berhenti")+'</span></div><div class="text-[12px] mt-0.5 truncate" style="color:var(--text-3);">'+(port?"Port :"+esc(port):"Tidak ada port web")+(a.data_dir?" • "+esc(a.data_dir):"")+'</div></div></div><div class="flex flex-wrap gap-1.5">'+access+'<button class="btn btn-sm" data-app-action="'+(running?"stop":"start")+'" data-app-id="'+esc(a.id)+'">'+(running?"Stop":"Start")+'</button><button class="btn btn-sm" data-app-action="restart" data-app-id="'+esc(a.id)+'">Restart</button><button class="btn btn-sm" data-app-logs="'+esc(a.id)+'" data-app-name="'+esc(a.name)+'">Log</button><button class="btn btn-sm btn-danger" data-app-uninstall="'+esc(a.id)+'">Hapus</button></div></div>';}).join("")||'<div class="p-10 text-center text-[13.5px]" style="color:var(--text-3);">Belum ada aplikasi yang dipasang.</div>';
 const op=data.operation,panel=$("#app-operation-panel");panel.classList.toggle("hidden",!op);if(op){const app=catalog.find(x=>x.id===op.app_id);$("#app-operation-title").textContent=op.type==="runtime-install"?"Installing Docker Engine":op.type==="runtime-start"?"Starting Docker Engine":(app?app.name:"App Store")+" · "+op.type;$("#app-operation-status").className="app-runtime-badge "+(op.status==="running"?"warning":op.status==="completed"?"good":"error");$("#app-operation-status").textContent=String(op.status||"unknown").toUpperCase();$("#app-operation-message").textContent=op.message||"Working…";$("#app-operation-output").textContent=op.output||"Waiting for command output…";}
}

async function loadAppStore(){
 if(state.appStorePollTimer){clearTimeout(state.appStorePollTimer);state.appStorePollTimer=null;}const d=await api("/api/apps");renderAppStore(d);
 if(d.operation&&d.operation.status==="running"&&state.page==="apps")state.appStorePollTimer=setTimeout(()=>loadAppStore().catch(e=>toast(e.message,true)),2200);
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
    if (!await dialogConfirm("Uninstall " + appId + "? The container will be removed, but its app data will be kept.")) return;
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

function openCustomAppModal(){
  $("#app-custom-form").reset();
  $("#app-custom-host-port").value="18080";
  $("#app-custom-container-port").value="80";
  $("#app-custom-modal").classList.remove("hidden");
}

async function submitCustomApp(event){
  event.preventDefault();
  const button=$("#app-custom-submit");
  button.disabled=true;
  try{
    const result=await api("/api/apps/custom",{method:"POST",body:{
      name:$("#app-custom-name").value.trim(),
      image:$("#app-custom-image").value.trim(),
      description:$("#app-custom-description").value.trim(),
      category:$("#app-custom-category").value.trim()||"Custom",
      icon:$("#app-custom-icon").value.trim()||"📦",
      host_port:Number($("#app-custom-host-port").value),
      container_port:Number($("#app-custom-container-port").value),
      additional_ports:$("#app-custom-ports").value,
      volumes:$("#app-custom-volumes").value,
      environment:$("#app-custom-environment").value,
      command:$("#app-custom-command").value
    }});
    $("#app-custom-modal").classList.add("hidden");
    $("#app-custom-form").reset();
    toast("Custom app "+(result.name||"")+" ditambahkan ke katalog.");
    await loadAppStore();
  }catch(error){toast(error.message,true);}
  finally{button.disabled=false;}
}

async function removeCustomAppFromCatalog(appId){
  const app=(state.appStoreData?.catalog||[]).find(item=>item.id===appId);
  if(!app||!app.is_custom||app.installed)return;
  if(!await dialogConfirm("Hapus definisi "+app.name+" dari katalog? Direktori data aplikasi tidak ikut dihapus."))return;
  try{
    await api("/api/apps/custom/"+encodeURIComponent(appId),{method:"DELETE",body:{}});
    toast("Custom app dihapus dari katalog.");
    await loadAppStore();
  }catch(error){toast(error.message,true);}
}

async function appRuntimeAction() {
  const action = $("#app-runtime-action").dataset.runtimeAction;
  if (action === "install" && !await dialogConfirm("Install Docker Engine using the system APT repository? This will download and install the Docker package.")) return;
  try {
    await api("/api/apps/runtime/" + action, {method:"POST",body:{}});
    toast(action === "install" ? "Docker Engine installation started." : "Docker Engine start requested.");
    await loadAppStore();
  } catch(error) { toast(error.message, true); }
}


async function loadProxmoxData(){
  const data=await api("/api/proxmox/overview");
  const connections=data.connections||[],guests=data.guests||[];
  $("#proxmox-connection-count").textContent=connections.length+" server";
  $("#proxmox-guest-count").textContent=guests.length+" guest";
  $("#proxmox-connection-list").innerHTML=connections.map(connection=>{
    const connected=connection.connected===true;
    return '<div class="px-5 py-4 flex flex-wrap items-center justify-between gap-3"><div class="min-w-0 flex-1"><div class="flex items-center gap-2 flex-wrap"><strong class="text-[14px]">'+esc(connection.label)+'</strong><span class="pill '+(connected?"pill-ok":"pill-bad")+'">'+(connected?"Terhubung":"Gagal terhubung")+'</span></div><div class="font-mono text-[11.5px] mt-1 truncate" style="color:var(--text-3);">'+esc(connection.url)+' · '+esc(connection.token_id)+'</div>'+(connection.error?'<p class="text-[12px] mt-1" style="color:var(--bad);">'+esc(connection.error)+'</p>':'<p class="text-[12px] mt-1" style="color:var(--text-3);">'+Number(connection.guest_count||0)+' VM / LXC terdeteksi</p>')+'</div><button type="button" class="btn btn-sm btn-danger" data-proxmox-remove="'+esc(connection.id)+'">Hapus</button></div>';
  }).join("")||'<div class="p-5 text-[13px]" style="color:var(--text-3);">Belum ada server Proxmox. Tambahkan koneksi di formulir.</div>';
  $("#proxmox-guest-list").innerHTML=guests.map(guest=>{
    const running=guest.status==="running",stopped=guest.status==="stopped";
    const statusClass=running?"pill-ok":stopped?"pill-muted":"pill-warn";
    const statusLabel=running?"Running":stopped?"Stopped":String(guest.status||"Unknown");
    let actions="";
    if(stopped) actions='<button type="button" class="btn btn-sm btn-primary" data-proxmox-action="start" data-id="'+esc(guest.connection_id)+'" data-node="'+esc(guest.node)+'" data-type="'+esc(guest.type)+'" data-vmid="'+esc(guest.vmid)+'">Start</button>';
    if(running) actions='<button type="button" class="btn btn-sm" data-proxmox-action="shutdown" data-id="'+esc(guest.connection_id)+'" data-node="'+esc(guest.node)+'" data-type="'+esc(guest.type)+'" data-vmid="'+esc(guest.vmid)+'">Shutdown</button><button type="button" class="btn btn-sm" data-proxmox-action="reboot" data-id="'+esc(guest.connection_id)+'" data-node="'+esc(guest.node)+'" data-type="'+esc(guest.type)+'" data-vmid="'+esc(guest.vmid)+'">Reboot</button><button type="button" class="btn btn-sm btn-danger" data-proxmox-action="stop" data-id="'+esc(guest.connection_id)+'" data-node="'+esc(guest.node)+'" data-type="'+esc(guest.type)+'" data-vmid="'+esc(guest.vmid)+'">Force stop</button>';
    const memory=guest.max_memory?bytes(guest.memory)+" / "+bytes(guest.max_memory):"—";
    const disk=guest.max_disk?bytes(guest.disk)+" / "+bytes(guest.max_disk):"—";
    const snapshotButton='<button type="button" class="btn btn-sm" data-proxmox-snapshots="1" data-id="'+esc(guest.connection_id)+'" data-node="'+esc(guest.node)+'" data-type="'+esc(guest.type)+'" data-vmid="'+esc(guest.vmid)+'" data-name="'+esc(guest.name)+'" data-connection-label="'+esc(guest.connection_label)+'">Snapshots</button>';
    return '<div class="px-5 py-4 flex flex-col xl:flex-row xl:items-center gap-3"><div class="flex items-center gap-3 min-w-0 flex-1"><span class="w-10 h-10 rounded-[14px] flex items-center justify-center shrink-0" style="background:'+(guest.type==="lxc"?"var(--ok-soft)":"var(--accent-soft)")+';color:'+(guest.type==="lxc"?"var(--ok)":"var(--accent-text)")+';"><svg class="icon !w-5 !h-5"><use href="#'+(guest.type==="lxc"?"i-box":"i-cpu")+'"/></svg></span><div class="min-w-0"><div class="flex items-center gap-2 flex-wrap"><strong class="text-[14px]">'+esc(guest.name)+'</strong><span class="pill '+statusClass+'">'+esc(statusLabel)+'</span><span class="pill pill-muted">'+(guest.type==="lxc"?"LXC":"VM")+' · '+esc(guest.vmid)+'</span></div><div class="text-[11.5px] mt-1 truncate" style="color:var(--text-3);">'+esc(guest.connection_label)+' · node '+esc(guest.node)+'</div><div class="flex flex-wrap gap-x-3 gap-y-1 mt-1 text-[11.5px] tabular" style="color:var(--text-2);"><span>CPU '+Number(guest.cpu_percent||0).toFixed(1)+'%</span><span>RAM '+esc(memory)+'</span><span>Disk '+esc(disk)+'</span></div></div></div><div class="flex flex-wrap gap-1.5 xl:justify-end">'+actions+snapshotButton+'</div></div>';
  }).join("")||'<div class="p-5 text-[13px]" style="color:var(--text-3);">'+(connections.length?"Belum ada VM atau LXC yang ditemukan.":"Tambahkan server Proxmox untuk mulai melihat VM dan LXC.")+'</div>';
}


function proxmoxSnapshotPath(target) {
  return "/api/proxmox/connections/" + encodeURIComponent(target.connectionId) +
    "/guests/" + encodeURIComponent(target.node) + "/" + encodeURIComponent(target.type) +
    "/" + encodeURIComponent(target.vmid) + "/snapshots";
}

function renderProxmoxSnapshots(snapshots) {
  const list = $("#proxmox-snapshot-list");
  if (!list) return;
  if (!snapshots.length) {
    list.innerHTML = '<div class="p-5 text-[13px]" style="color:var(--text-3);">Belum ada snapshot untuk guest ini.</div>';
    return;
  }
  list.innerHTML = snapshots.map(snapshot => {
    const created = snapshot.snaptime ? new Date(snapshot.snaptime * 1000).toLocaleString("id-ID") : "Waktu tidak tersedia";
    return '<div class="px-4 py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b" style="border-color:var(--line-soft);">' +
      '<div class="min-w-0 flex-1"><div class="flex items-center gap-2 flex-wrap"><strong class="text-[13px]">' + esc(snapshot.name) + '</strong>' +
      (snapshot.vmstate ? '<span class="pill pill-muted">RAM tersimpan</span>' : '') + '</div>' +
      '<p class="text-[12px] mt-1" style="color:var(--text-2);">' + esc(snapshot.description || "Tanpa deskripsi") + '</p>' +
      '<p class="text-[11px] mt-1" style="color:var(--text-3);">' + esc(created) + (snapshot.parent ? " · parent " + esc(snapshot.parent) : "") + '</p></div>' +
      '<div class="flex gap-1.5 shrink-0"><button type="button" class="btn btn-sm" data-proxmox-snapshot-action="rollback" data-snapshot-name="' + esc(snapshot.name) + '">Pulihkan</button>' +
      '<button type="button" class="btn btn-sm btn-danger" data-proxmox-snapshot-action="delete" data-snapshot-name="' + esc(snapshot.name) + '">Hapus</button></div></div>';
  }).join("");
}

async function loadProxmoxSnapshots() {
  const target = state.proxmoxSnapshotTarget;
  if (!target) return;
  const list = $("#proxmox-snapshot-list");
  list.innerHTML = '<div class="p-5 text-[13px]" style="color:var(--text-3);">Memuat snapshot…</div>';
  const data = await api(proxmoxSnapshotPath(target));
  renderProxmoxSnapshots(data.snapshots || []);
}

function openProxmoxSnapshots(target) {
  state.proxmoxSnapshotTarget = target;
  $("#proxmox-snapshot-guest").textContent = target.name + " · " + target.type.toUpperCase() + " " + target.vmid;
  $("#proxmox-snapshot-description").textContent = target.connectionLabel + " · node " + target.node;
  $("#proxmox-snapshot-modal").classList.remove("hidden");
  $("#proxmox-snapshot-modal").classList.add("flex");
  $("#proxmox-snapshot-name").value = "";
  $("#proxmox-snapshot-note").value = "";
  loadProxmoxSnapshots().catch(error => {
    $("#proxmox-snapshot-list").innerHTML = '<div class="p-5 text-[13px]" style="color:var(--bad);">' + esc(error.message) + '</div>';
  });
}

function closeProxmoxSnapshots() {
  $("#proxmox-snapshot-modal").classList.add("hidden");
  $("#proxmox-snapshot-modal").classList.remove("flex");
  state.proxmoxSnapshotTarget = null;
}

function proxmoxMonitorPath(samples, key) {
  const values = (samples || []).map(item => item[key]).filter(value => value != null && Number.isFinite(Number(value)));
  if (!values.length) return "";
  const width = 850, height = 160, left = 25, top = 16;
  return values.map((value,index) => {
    const x = left + (values.length < 2 ? 0 : index / (values.length - 1) * width);
    const y = top + height - Math.max(0,Math.min(100,Number(value))) / 100 * height;
    return (index ? "L" : "M") + x.toFixed(1) + " " + y.toFixed(1);
  }).join(" ");
}
function pveMonitorPercent(value) {
  if (value == null || !Number.isFinite(Number(value))) return null;
  return Math.max(0, Math.min(100, Number(value)));
}
function pveMonitorProgress(value, color) {
  const percent = pveMonitorPercent(value);
  if (percent == null) return '<div class="pve-resource-track"><i style="width:0"></i></div>';
  return '<div class="pve-resource-track"><i style="--pve-percent:'+percent.toFixed(1)+'%;--pve-color:'+color+'"></i></div>';
}
function renderProxmoxMonitoring(data) {
  const summary = data.summary || {};
  const nodes = Array.isArray(data.nodes) ? data.nodes : [];
  const guests = Array.isArray(data.guests) ? data.guests : [];
  const storages = Array.isArray(data.storages) ? data.storages : [];
  const connections = Array.isArray(data.connections) ? data.connections : [];
  const connected = Number(summary.connected_count || 0);
  const onlineNodes = Number(summary.online_nodes || 0);
  const connectionErrors = connections.filter(item => item.error || item.guest_error);
  const hasNoConnections = connections.length === 0;

  const overall = $("#pve-monitor-overall-status");
  const statusDot = $("#pve-monitor-status-dot");
  const updated = $("#pve-monitor-updated");
  if (overall) {
    overall.textContent = hasNoConnections
      ? "Belum ada koneksi Proxmox"
      : connectionErrors.length
        ? "Sebagian data memerlukan perhatian"
        : connected + " dari " + connections.length + " API terhubung";
  }
  if (statusDot) {
    statusDot.className = "pve-status-dot" + (hasNoConnections ? " is-loading" : connectionErrors.length ? " is-warn" : " is-online");
  }
  if (updated) {
    const stamp = state.proxmoxMonitoringUpdatedAt || Date.now();
    updated.textContent = "Diperbarui " + new Date(stamp).toLocaleTimeString("id-ID", {hour:"2-digit",minute:"2-digit"});
  }

  const connectionSummary = $("#pve-monitor-connection-status");
  if (connectionSummary) {
    if (hasNoConnections) {
      connectionSummary.innerHTML = '<span class="pve-connection-muted">Tambahkan server dari Proxmox Manager untuk memulai monitoring.</span>';
    } else if (!connectionErrors.length) {
      connectionSummary.innerHTML = '<span class="pve-connection-ok">'+connected+' koneksi aktif</span><span>·</span><span>'+nodes.length+' node terdeteksi</span>';
    } else {
      connectionSummary.innerHTML = connectionErrors.map(item =>
        '<span class="pve-connection-error" title="'+esc(item.error || item.guest_error)+'">'+esc(item.label)+': '+esc(item.error || item.guest_error)+'</span>'
      ).join('<span>·</span>');
    }
  }

  const timeframeLabels = {"1h":"1 jam terakhir","24h":"24 jam terakhir","7d":"7 hari terakhir","30d":"30 hari terakhir"};
  const timeframe = data.timeframe || $("#pve-monitor-timeframe")?.value || "24h";
  const rangeLabel = $("#pve-monitor-chart-range");
  if (rangeLabel) rangeLabel.textContent = timeframeLabels[timeframe] || "Rentang terpilih";

  const cpuCluster = pveMonitorPercent(summary.cpu_percent);
  const memoryCluster = pveMonitorPercent(summary.memory_percent);
  const stats = [
    {
      label:"Server tersambung",
      value:connections.length ? connected + " / " + connections.length : "0",
      note:connectionErrors.length ? connectionErrors.length + " koneksi perlu diperiksa" : "API Proxmox",
      color:"var(--accent)"
    },
    {
      label:"Node online",
      value:onlineNodes + " / " + Number(summary.node_count || 0),
      note:"Hypervisor terdeteksi",
      color:"var(--ok)"
    },
    {
      label:"Guest berjalan",
      value:Number(summary.running_guests || 0) + " / " + guests.length,
      note:"VM dan container",
      color:"var(--sky)"
    },
    {
      label:"CPU cluster",
      value:cpuCluster == null ? "—" : cpuCluster.toFixed(1) + "%",
      note:"Rata-rata berbobot core",
      color:"var(--accent)",
      progress:cpuCluster
    },
    {
      label:"RAM cluster",
      value:memoryCluster == null ? "—" : memoryCluster.toFixed(1) + "%",
      note:summary.memory_total ? bytes(summary.memory_used) + " / " + bytes(summary.memory_total) : "Kapasitas tidak tersedia",
      color:"#0EA5E9",
      progress:memoryCluster
    }
  ];
  $("#pve-monitor-stat-grid").innerHTML = stats.map(item =>
    '<article class="pve-stat-card" style="--pve-stat-color:'+item.color+';">' +
      '<div class="pve-stat-label">'+item.label+'</div>' +
      '<strong class="pve-stat-value">'+esc(item.value)+'</strong>' +
      '<div class="pve-stat-note">'+esc(item.note)+'</div>' +
      (item.progress == null ? "" : '<div class="pve-stat-meter"><span style="width:'+item.progress.toFixed(1)+'%;"></span></div>') +
    '</article>'
  ).join("");

  const nodeCount = $("#pve-monitor-node-count");
  if (nodeCount) nodeCount.textContent = nodes.length + " node";
  $("#pve-monitor-node-list").innerHTML = nodes.map(node => {
    const online = node.status === "online";
    const history = Array.isArray(node.history) ? node.history : [];
    const latest = history.length ? history[history.length - 1] : null;
    const statusLabel = online ? "Online" : String(node.status || "Unknown").replace(/[-_]/g, " ");
    const memory = node.memory_total ? bytes(node.memory_used) + " / " + bytes(node.memory_total) : "—";
    const disk = node.disk_total ? bytes(node.disk_used) + " / " + bytes(node.disk_total) : "—";
    const load = Array.isArray(node.load_average) && node.load_average.length
      ? node.load_average.map(esc).join(" / ")
      : "—";
    const network = latest
      ? bytes(latest.net_in) + "/s in · " + bytes(latest.net_out) + "/s out"
      : "—";
    const resource = (label, value, color) => {
      const formatted = value == null || !Number.isFinite(Number(value)) ? "—" : Number(value).toFixed(1) + "%";
      return '<div class="pve-resource"><div class="pve-resource-head"><span>'+label+'</span><strong>'+formatted+'</strong></div>'+pveMonitorProgress(value,color)+'</div>';
    };
    const errors = [node.status_error, node.history_error, node.storage_error].filter(Boolean);
    return '<article class="pve-node-card">' +
      '<div class="pve-node-top">' +
        '<div class="pve-node-identity"><span class="pve-node-glyph"><svg class="icon"><use href="#i-server"/></svg></span><div class="min-w-0">' +
          '<div class="pve-node-name">'+esc(node.node)+'</div>' +
          '<div class="pve-node-origin">'+esc(node.connection_label)+' · '+esc(duration(node.uptime))+' uptime</div>' +
        '</div></div>' +
        '<span class="pve-node-status '+(online?"is-online":"is-offline")+'">'+esc(statusLabel)+'</span>' +
      '</div>' +
      '<div class="pve-node-resources">' +
        resource("CPU",node.cpu_percent,"var(--accent)") +
        resource("Memory",node.memory_percent,"#0EA5E9") +
        resource("Root disk",node.disk_percent,"#F59E0B") +
      '</div>' +
      '<div class="pve-node-details">' +
        '<span>Swap <b>'+(node.swap_total?esc(bytes(node.swap_used))+" / "+esc(bytes(node.swap_total)):"—")+'</b></span>' +
        '<span>Load <b>'+load+'</b></span>' +
        '<span>Network <b>'+network+'</b></span>' +
        '<span>CPU cores <b>'+Number(node.cpu_cores||0)+'</b></span>' +
      '</div>' +
      (errors.length ? '<div class="pve-node-error">'+esc(errors.join(" · "))+'</div>' : '') +
    '</article>';
  }).join("") || '<div class="pve-empty-state">Belum ada node yang dapat dibaca. Tambahkan koneksi melalui Proxmox Manager.</div>';

  const selector = $("#pve-monitor-node");
  const previous = selector.value;
  selector.innerHTML = nodes.filter(node => node.status === "online").map(node =>
    '<option value="'+esc(node.connection_id+"|"+node.node)+'">'+esc(node.connection_label+" · "+node.node)+'</option>'
  ).join("") || '<option value="">Tidak ada node online</option>';
  if (Array.from(selector.options).some(option => option.value === previous)) selector.value = previous;
  const selected = nodes.find(node => node.connection_id+"|"+node.node === selector.value);
  const history = selected && Array.isArray(selected.history) ? selected.history : [];
  $("#pve-monitor-node-meta").textContent = selected
    ? (selected.cpu_cores || "—") + " CPU cores · uptime " + duration(selected.uptime) + (selected.history_error ? " · " + selected.history_error : "")
    : "Pilih node online untuk melihat tren resource.";
  const cpuPath = proxmoxMonitorPath(history,"cpu_percent");
  const memoryPath = proxmoxMonitorPath(history,"memory_percent");
  $("#pve-monitor-chart").innerHTML =
    '<path class="grid-line" d="M25 16H875 M25 96H875 M25 176H875"/>' +
    '<path class="cpu-line" d="'+cpuPath+'"/>' +
    '<path class="memory-line" d="'+memoryPath+'"/>' +
    (history.length ? "" : '<text class="pve-chart-empty" x="450" y="112" text-anchor="middle">Data historis belum tersedia untuk node ini.</text>');

  $("#pve-monitor-storage-count").textContent = storages.length + " storage";
  $("#pve-monitor-storage-list").innerHTML = storages.map(storage => {
    const percent = pveMonitorPercent(storage.used_percent);
    const inactive = storage.active === false || storage.enabled === false;
    const color = percent == null ? "var(--text-3)" : percent >= 90 ? "var(--bad)" : percent >= 75 ? "var(--warn)" : "var(--ok)";
    const label = inactive ? "Inactive" : percent == null ? "Unknown" : percent >= 90 ? "High usage" : percent >= 75 ? "Near capacity" : "Active";
    const tone = inactive ? "is-inactive" : percent != null && percent >= 75 ? "is-warning" : "";
    return '<article class="pve-storage-card">' +
      '<div class="pve-storage-top"><div class="min-w-0">' +
        '<div class="pve-storage-name">'+esc(storage.storage)+'</div>' +
        '<div class="pve-storage-kind">'+esc(storage.connection_label)+' · '+esc(storage.node)+' · '+esc(storage.type)+(storage.shared?" · Shared":"")+'</div>' +
      '</div><span class="pve-storage-state '+tone+'">'+label+'</span></div>' +
      '<div class="pve-storage-top" style="align-items:baseline;margin-top:12px;"><strong class="pve-storage-percent">'+(percent == null ? "—" : percent.toFixed(1)+"%")+'</strong><span class="pve-storage-kind">'+esc(storage.content || "Storage pool")+'</span></div>' +
      '<div class="pve-storage-track"><i style="--pve-percent:'+(percent == null ? 0 : percent)+'%;--pve-color:'+color+'"></i></div>' +
      '<div class="pve-storage-footer"><span><b>'+esc(bytes(storage.used))+'</b> used / '+esc(bytes(storage.total))+'</span><span>'+esc(bytes(storage.available))+' free</span></div>' +
    '</article>';
  }).join("") || '<div class="pve-empty-state">Tidak ada storage yang tersedia dari node terhubung.</div>';

  $("#pve-monitor-guest-count").textContent = guests.length + " guest";
  $("#pve-monitor-guest-list").innerHTML = guests.map(guest => {
    const running = guest.status === "running";
    const type = String(guest.type || "").toLowerCase();
    const typeLabel = type === "qemu" ? "VM" : type === "lxc" ? "LXC" : type.toUpperCase() || "GUEST";
    const guestMetric = (value, detail, color) => {
      const percent = pveMonitorPercent(value);
      const label = percent == null ? "—" : percent.toFixed(1) + "%";
      return '<div class="pve-guest-metric"><strong>'+label+'</strong>' +
        (detail ? '<small>'+esc(detail)+'</small>' : '') +
        (percent == null ? "" : '<div class="pve-resource-track"><i style="--pve-percent:'+percent+'%;--pve-color:'+color+'"></i></div>') +
      '</div>';
    };
    const memoryDetail = guest.max_memory ? bytes(guest.memory) + " / " + bytes(guest.max_memory) : "";
    const diskDetail = guest.max_disk ? bytes(guest.disk) + " / " + bytes(guest.max_disk) : "";
    return '<tr>' +
      '<td><div class="pve-guest-identity"><span class="pve-guest-glyph">'+typeLabel+'</span><div class="min-w-0"><div class="pve-guest-name">'+esc(guest.name)+'</div><div class="pve-guest-id">'+typeLabel+' · ID '+esc(guest.vmid)+'</div></div></div></td>' +
      '<td><div class="pve-guest-origin">'+esc(guest.connection_label)+'<small>'+esc(guest.node)+'</small></div></td>' +
      '<td><span class="pve-guest-state '+(running?"is-running":"is-stopped")+'">'+esc(guest.status || "unknown")+'</span></td>' +
      '<td>'+guestMetric(guest.cpu_percent,null,"var(--accent)")+'</td>' +
      '<td>'+guestMetric(guest.memory_percent,memoryDetail,"#0EA5E9")+'</td>' +
      '<td>'+guestMetric(guest.disk_percent,diskDetail,"#F59E0B")+'</td>' +
    '</tr>';
  }).join("") || '<tr><td colspan="6"><div class="pve-empty-state">Belum ada VM atau LXC yang dapat ditampilkan.</div></td></tr>';
}
async function loadProxmoxMonitoring() {
  const button = $("#pve-monitor-refresh");
  const timeframe = $("#pve-monitor-timeframe").value || "24h";
  if (button) {
    button.disabled = true;
    button.classList.add("is-loading");
  }
  try {
    const data = await api("/api/proxmox/monitoring?timeframe=" + encodeURIComponent(timeframe));
    state.proxmoxMonitoring = data;
    state.proxmoxMonitoringUpdatedAt = Date.now();
    renderProxmoxMonitoring(data);
  } catch (error) {
    const status = $("#pve-monitor-overall-status");
    const dot = $("#pve-monitor-status-dot");
    if (status) status.textContent = "Gagal memperbarui monitoring";
    if (dot) dot.className = "pve-status-dot is-bad";
    throw error;
  } finally {
    if (button) {
      button.disabled = false;
      button.classList.remove("is-loading");
    }
  }
}

async function loadLanNetworks(){
  const data=await api("/api/network/lan/networks"),select=$("#lan-network-select"),button=$("#lan-scan-button");
  const networks=data.networks||[],previous=select.value;
  select.innerHTML=networks.map(network=>'<option value="'+esc(network.cidr)+'">'+esc(network.cidr)+' · '+esc(network.interface)+' · '+esc(network.address)+'</option>').join("")||'<option value="">Tidak ada subnet lokal yang bisa dipindai</option>';
  if(networks.some(network=>network.cidr===previous))select.value=previous;
  button.disabled=!networks.length;
  if(!networks.length){
    $("#lan-discovery-status").textContent="Tidak tersedia";
    $("#lan-scan-summary").textContent="Tidak ada subnet privat /24 atau lebih kecil yang terhubung langsung.";
    $("#lan-scan-results").innerHTML='<div class="p-5 text-[13px]" style="color:var(--text-3);">Pastikan host memiliki interface IPv4 privat dan perintah iproute2 serta ping terpasang.</div>';
  }else{
    $("#lan-discovery-status").textContent=networks.length+" jaringan tersedia";
  }
}

async function scanLanDevices(){
  const cidr=$("#lan-network-select").value,button=$("#lan-scan-button");
  if(!cidr){toast("Pilih jaringan lokal terlebih dahulu.",true);return;}
  button.disabled=true;
  button.textContent="Memindai…";
  $("#lan-discovery-status").textContent="Sedang memindai";
  try{
    const data=await api("/api/network/lan/scan",{method:"POST",body:{cidr}});
    const devices=data.devices||[];
    $("#lan-discovery-status").textContent="Pemindaian selesai";
    $("#lan-scan-summary").textContent="Subnet "+data.network+" · "+Number(data.scanned||0)+" alamat diperiksa";
    $("#lan-device-count").textContent=devices.length+" perangkat";
    $("#lan-scan-results").innerHTML=devices.map(device=>{
      const online=device.online===true,mac=device.mac||"MAC belum diketahui";
      const wake=!online&&device.mac?'<button type="button" class="btn btn-sm" data-lan-wol="'+esc(device.mac)+'" data-lan-cidr="'+esc(data.network)+'">Wake-on-LAN</button>':"";
      return '<div class="px-5 py-4 flex flex-wrap items-center justify-between gap-3"><div class="flex items-center gap-3 min-w-0"><span class="w-9 h-9 rounded-[13px] flex items-center justify-center shrink-0" style="background:'+(online?"var(--ok-soft)":"var(--surface-2)")+';color:'+(online?"var(--ok)":"var(--text-3)")+';"><svg class="icon !w-4 !h-4"><use href="#i-'+(online?"wifi":"box")+'"/></svg></span><div class="min-w-0"><div class="flex flex-wrap items-center gap-2"><strong class="font-mono text-[13px]">'+esc(device.ip)+'</strong><span class="pill '+(online?"pill-ok":"pill-muted")+'">'+(online?"Online":"Offline")+'</span></div><div class="text-[11.5px] mt-1 truncate" style="color:var(--text-3);">MAC '+esc(mac)+' · '+esc(device.interface||"")+'</div></div></div><div class="flex flex-wrap items-center gap-2"><span class="text-[11.5px] tabular" style="color:var(--text-3);">'+(device.latency_ms==null?"":Number(device.latency_ms).toFixed(1)+" ms")+'</span>'+wake+'</div></div>';
    }).join("")||'<div class="p-5 text-[13px]" style="color:var(--text-3);">Tidak ada perangkat yang merespons atau tercatat di neighbor table untuk subnet ini.</div>';
  }catch(error){
    $("#lan-discovery-status").textContent="Pemindaian gagal";
    toast(error.message,true);
  }finally{
    button.disabled=false;
    button.innerHTML='<svg class="icon !w-4 !h-4"><use href="#i-search"/></svg>Pindai perangkat';
  }
}

async function wakeLanDevice(mac,cidr){
  if(!cidr||!mac)return;
  if(!await dialogConfirm("Kirim Wake-on-LAN ke perangkat "+mac+" pada subnet "+cidr+"?"))return;
  try{
    const result=await api("/api/network/lan/wake-on-lan",{method:"POST",body:{mac,cidr}});
    toast("Magic Packet terkirim ke "+result.mac+" melalui "+result.broadcast+".");
  }catch(error){toast(error.message,true);}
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
  const names = {overview:"Overview",storage:"Storage",network:"Network",proxmox:"Proxmox Manager","proxmox-monitoring":"Monitoring Proxmox",lan:"Perangkat LAN",monitoring:"Monitoring",files:"File manager",services:"Services",processes:"Processes",logs:"System logs",terminal:"Terminal",apps:"App Store",ai:"Asisten AI",databases:"Databases",backups:"Backup Center",users:"Users",settings:"System"};
  $("#breadcrumb-current").textContent = names[page] || page;
  $("#sidebar")?.classList.remove("open");
  try {
    if (page === "storage") await loadStorage();
    if (page === "network") await loadNetworkDiagnostics();
    if (page === "proxmox") await loadProxmoxData();
    if (page === "proxmox-monitoring") await loadProxmoxMonitoring();
    if (page === "lan") await loadLanNetworks();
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
    if (page === "ai") await loadAI();
  } catch(e) { toast(e.message, true); }
}
window.showPage = page => navigate(page);
async function power(action) {
  const verb = action === "reboot" ? "restart" : "shut down";
  if (!await dialogConfirm("Are you sure you want to " + verb + " the server?")) return;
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
  if (!await dialogConfirm("Run apt-get update and upgrade all installed packages? This can take a while.")) return;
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
$("#log-level-group").addEventListener("click",event=>{
 const button=event.target.closest("[data-lvl]");if(!button)return;
 state.logLevel=button.dataset.lvl;
 $$("#log-level-group [data-lvl]").forEach(item=>{
  item.classList.toggle("btn-primary",item.dataset.lvl===state.logLevel);
  item.classList.toggle("btn-ghost",item.dataset.lvl!==state.logLevel);
 });
 renderFilteredLogs();
});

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
  if (enabled && !await dialogConfirm("Enable the database listener for remote connections? The OS firewall will not be changed. Keep the port restricted to a trusted LAN or VPN.")) return;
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
      if (!await dialogConfirm("Delete database account " + username + (engine === "mariadb" ? "@" + host : "") + "? PostgreSQL refuses to drop roles that still own objects.")) return;
      await api("/api/databases/users/drop", {method:"POST",body:{engine:engine,username:username,host:host}});
      toast("Database user deleted.");
    } else if (button.hasAttribute("data-db-user-reset")) {
      const password = await dialogPrompt("Enter a new password (minimum 12 characters) for " + username + ":", "", {inputType:"password"});
      if (password === null) return;
      await api("/api/databases/users/password", {method:"POST",body:{engine:engine,username:username,host:host,password:password}});
      toast("Database password updated.");
    } else {
      const database = await dialogPrompt("Database name to grant access to:");
      if (!database) return;
      const privilege = await dialogPrompt("Privilege: read-only, read-write, or admin", "read-write");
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
    const target = await dialogPrompt("Restore this backup into which existing database?", fallback);
    if (!target) return;
    const confirmation = await dialogPrompt('This can overwrite objects in "' + target + '". Type the exact database name to continue:');
    if (confirmation === null) return;
    try {
      await api("/api/databases/restore", {method:"POST",body:{engine:engine,filename:filename,database:target.trim(),confirmation:confirmation}});
      toast("Database restore completed.");
      await loadDatabases();
    } catch(error) { toast(error.message, true); }
  }
});

$("#proxmox-refresh").addEventListener("click", () => loadProxmoxData().catch(error => toast(error.message,true)));
$("#proxmox-connection-form").addEventListener("submit", async event => {
  event.preventDefault();
  const button=event.currentTarget.querySelector('button[type="submit"]');
  const payload={
    label:$("#proxmox-label").value.trim(),
    url:$("#proxmox-url").value.trim(),
    token_id:$("#proxmox-token-id").value.trim(),
    token_secret:$("#proxmox-token-secret").value,
    verify_tls:$("#proxmox-verify-tls").checked
  };
  button.disabled=true;
  try{
    await api("/api/proxmox/connections",{method:"POST",body:payload});
    $("#proxmox-token-secret").value="";
    $("#proxmox-connection-form").reset();
    $("#proxmox-verify-tls").checked=true;
    toast("Server Proxmox berhasil diuji dan disimpan.");
    await loadProxmoxData();
  }catch(error){toast(error.message,true);}
  finally{button.disabled=false;}
});
$("#proxmox-connection-list").addEventListener("click",async event=>{
  const button=event.target.closest("[data-proxmox-remove]");
  if(!button)return;
  const id=button.dataset.proxmoxRemove;
  if(!await dialogConfirm("Hapus koneksi Proxmox ini dari NexthiraHome?"))return;
  button.disabled=true;
  try{
    await api("/api/proxmox/connections/"+encodeURIComponent(id),{method:"DELETE",body:{}});
    toast("Koneksi Proxmox dihapus.");
    await loadProxmoxData();
  }catch(error){toast(error.message,true);button.disabled=false;}
});
$("#proxmox-guest-list").addEventListener("click",async event=>{
  const snapshotButton=event.target.closest("[data-proxmox-snapshots]");
  if(snapshotButton){
    openProxmoxSnapshots({
      connectionId:snapshotButton.dataset.id,
      node:snapshotButton.dataset.node,
      type:snapshotButton.dataset.type,
      vmid:snapshotButton.dataset.vmid,
      name:snapshotButton.dataset.name,
      connectionLabel:snapshotButton.dataset.connectionLabel
    });
    return;
  }
  const button=event.target.closest("[data-proxmox-action]");
  if(!button)return;
  const action=button.dataset.proxmoxAction;
  const verb=action==="start"?"menyalakan":action==="shutdown"?"shutdown":action==="reboot"?"reboot":"force stop";
  if(!await dialogConfirm("Jalankan "+verb+" pada "+button.dataset.type.toUpperCase()+" "+button.dataset.vmid+"?"))return;
  button.disabled=true;
  const path="/api/proxmox/connections/"+encodeURIComponent(button.dataset.id)+"/guests/"+encodeURIComponent(button.dataset.node)+"/"+encodeURIComponent(button.dataset.type)+"/"+encodeURIComponent(button.dataset.vmid)+"/action";
  try{
    await api(path,{method:"POST",body:{action}});
    toast("Aksi "+verb+" dikirim ke Proxmox.");
    await loadProxmoxData();
  }catch(error){toast(error.message,true);button.disabled=false;}
});

$("#proxmox-snapshot-close").addEventListener("click", closeProxmoxSnapshots);
$("#proxmox-snapshot-modal").addEventListener("click", event => {
  if (event.target === $("#proxmox-snapshot-modal")) closeProxmoxSnapshots();
});
$("#proxmox-snapshot-refresh").addEventListener("click", () => loadProxmoxSnapshots().catch(error => toast(error.message,true)));
$("#proxmox-snapshot-form").addEventListener("submit", async event => {
  event.preventDefault();
  const target=state.proxmoxSnapshotTarget;
  if(!target)return;
  const button=event.currentTarget.querySelector('button[type="submit"]');
  const snapname=$("#proxmox-snapshot-name").value.trim();
  const description=$("#proxmox-snapshot-note").value.trim();
  if(!/^[A-Za-z0-9_][A-Za-z0-9_.-]{0,39}$/.test(snapname)||snapname.toLowerCase()==="current"){
    toast("Nama snapshot harus 1–40 karakter: huruf, angka, titik, strip, atau underscore.",true);
    return;
  }
  button.disabled=true;
  try{
    await api(proxmoxSnapshotPath(target),{method:"POST",body:{snapname,description}});
    toast("Permintaan pembuatan snapshot dikirim ke Proxmox.");
    $("#proxmox-snapshot-name").value="";
    $("#proxmox-snapshot-note").value="";
    await loadProxmoxSnapshots();
  }catch(error){toast(error.message,true);}
  finally{button.disabled=false;}
});
$("#proxmox-snapshot-list").addEventListener("click",async event=>{
  const button=event.target.closest("[data-proxmox-snapshot-action]");
  if(!button||!state.proxmoxSnapshotTarget)return;
  const target=state.proxmoxSnapshotTarget;
  const action=button.dataset.proxmoxSnapshotAction;
  const snapname=button.dataset.snapshotName;
  if(action==="rollback"){
    const confirmed=await dialogConfirm(
      "Pulihkan "+target.name+" ke snapshot '"+snapname+"'? Perubahan data setelah snapshot ini dapat hilang.",
      {title:"Pulihkan snapshot",confirmLabel:"Pulihkan",danger:true}
    );
    if(!confirmed)return;
  }else if(action==="delete"){
    const confirmed=await dialogConfirm(
      "Hapus snapshot '"+snapname+"' dari "+target.name+"? Titik pemulihan ini tidak dapat digunakan lagi.",
      {title:"Hapus snapshot",confirmLabel:"Hapus snapshot",danger:true}
    );
    if(!confirmed)return;
  }else return;
  button.disabled=true;
  const path=proxmoxSnapshotPath(target)+"/"+encodeURIComponent(snapname)+(action==="rollback"?"/rollback":"");
  try{
    await api(path,{method:action==="delete"?"DELETE":"POST",body:{}});
    toast(action==="delete"?"Permintaan penghapusan snapshot dikirim.":"Permintaan rollback snapshot dikirim.");
    await loadProxmoxSnapshots();
    await loadProxmoxData();
  }catch(error){toast(error.message,true);button.disabled=false;}
});

$("#pve-monitor-refresh").addEventListener("click", () => loadProxmoxMonitoring().catch(error => toast(error.message,true)));
$("#pve-monitor-timeframe").addEventListener("change", () => loadProxmoxMonitoring().catch(error => toast(error.message,true)));
$("#pve-monitor-node").addEventListener("change", () => { if(state.proxmoxMonitoring) renderProxmoxMonitoring(state.proxmoxMonitoring); });
$("#lan-scan-form").addEventListener("submit",event=>{event.preventDefault();scanLanDevices();});
$("#lan-network-select").addEventListener("change",()=>{$("#lan-discovery-status").textContent="Jaringan berubah";$("#lan-scan-summary").textContent="Jalankan pemindaian untuk jaringan yang dipilih.";$("#lan-device-count").textContent="0 perangkat";$("#lan-scan-results").innerHTML='<div class="p-5 text-[13px]" style="color:var(--text-3);">Belum ada hasil untuk subnet ini.</div>';});
$("#lan-scan-results").addEventListener("click",event=>{
  const button=event.target.closest("[data-lan-wol]");
  if(button)wakeLanDevice(button.dataset.lanWol,button.dataset.lanCidr);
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
  if (!await dialogConfirm("Restore archive into " + destination + "? Existing files will not be overwritten.")) return;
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
  if (!await dialogConfirm("Remove this scheduled backup? Existing archives will be kept.")) return;
  try {
    await api("/api/backups/system/schedules/" + encodeURIComponent(button.dataset.backupScheduleDelete),{method:"DELETE",body:{}});
    toast("Schedule removed."); await loadSystemBackups();
  } catch(error) { toast(error.message,true); }
});
$("#monitor-refresh").addEventListener("click", () => loadMonitoring().catch(error => toast(error.message,true)));
$("#monitor-hours").addEventListener("change", () => loadMonitoring().catch(error => toast(error.message,true)));
$("#power-estimate-form").addEventListener("submit", async event => {
  event.preventDefault();
  const enabled=$("#power-estimate-enabled").checked;
  const idleRaw=$("#power-estimate-idle").value.trim();
  const peakRaw=$("#power-estimate-peak").value.trim();
  const idle=idleRaw===""?null:Number(idleRaw);
  const peak=peakRaw===""?null:Number(peakRaw);
  if(enabled&&(!Number.isFinite(idle)||!Number.isFinite(peak)||idle<0||peak<=idle||peak>5000)){
    toast("Isi daya idle dan daya maksimum yang valid. Daya maksimum harus lebih besar.",true);
    return;
  }
  const button=$("#power-estimate-save"),status=$("#power-estimate-form-status");
  button.disabled=true;
  status.textContent="Menyimpan profil…";
  try{
    await api("/api/power/estimate",{method:"POST",body:{enabled,idle_watts:idle,peak_watts:peak}});
    await loadMonitoring();
    await refreshAll();
    toast(enabled?"Profil manual disimpan dan menjadi override.":"Profil manual dinonaktifkan; preset otomatis akan dipakai bila tersedia.");
  }catch(error){
    status.textContent=error.message;
    toast(error.message,true);
  }finally{
    button.disabled=false;
  }
});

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
$("#app-add-custom").addEventListener("click", openCustomAppModal);
$("#app-custom-form").addEventListener("submit", submitCustomApp);
$("#app-custom-close").addEventListener("click", () => $("#app-custom-modal").classList.add("hidden"));
$("#app-custom-cancel").addEventListener("click", () => $("#app-custom-modal").classList.add("hidden"));
$("#app-custom-modal").addEventListener("click", event => { if(event.target===$("#app-custom-modal"))$("#app-custom-modal").classList.add("hidden"); });
$("#app-install-form").addEventListener("submit", submitAppInstall);
$("#app-install-close").addEventListener("click", () => { $("#app-install-modal").classList.add("hidden"); state.appInstallTarget = null; });
$("#app-install-cancel").addEventListener("click", () => { $("#app-install-modal").classList.add("hidden"); state.appInstallTarget = null; });
$("#app-install-modal").addEventListener("click", event => { if (event.target === $("#app-install-modal")) { $("#app-install-modal").classList.add("hidden"); state.appInstallTarget = null; } });
$("#app-catalog-grid").addEventListener("click", async event => {
  const remove=event.target.closest("[data-app-custom-remove]");
  if(remove){await removeCustomAppFromCatalog(remove.dataset.appCustomRemove);return;}
  const button=event.target.closest("[data-app-install]");
  if(button)openAppInstall(button.dataset.appInstall);
});
$("#app-installed-list").addEventListener("click", handleInstalledAppClick);
$("#app-logs-close").addEventListener("click", () => $("#app-logs-modal").classList.add("hidden"));
$("#app-logs-modal").addEventListener("click", event => { if (event.target === $("#app-logs-modal")) $("#app-logs-modal").classList.add("hidden"); });


$("#pref-language")?.addEventListener("change", event => {
  const language = window.NexthiraI18n ? window.NexthiraI18n.setLanguage(event.target.value) : "en";
  toast(language === "id" ? "Bahasa tampilan diubah ke Indonesia." : "Language changed to English.");
});
window.NexthiraI18n?.init();
initShell();
initMobileServerControls();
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
setInterval(() => { if (state.page === "proxmox" && !$("#app-view").classList.contains("hidden")) loadProxmoxData().catch(error => toast(error.message,true)); }, 30000);
setInterval(() => { if (state.page === "proxmox-monitoring" && !$("#app-view").classList.contains("hidden")) loadProxmoxMonitoring().catch(error => toast(error.message,true)); }, 30000);
setInterval(() => { if (state.page === "monitoring" && !$("#app-view").classList.contains("hidden")) loadMonitoring().catch(error => toast(error.message,true)); }, 30000);
setInterval(() => { if (state.page === "settings" && !$("#mobile-server-card")?.classList.contains("hidden")) loadMobileServer().catch(error => toast(error.message,true)); }, 30000);
(async function init() { try { await api("/api/session"); showApp(); await loadSystem(); const route = readRoute(); await navigate(route.page, {updateUrl:false, filePath:route.filePath}); } catch(_) { showLogin(); } })();

$("#file-refresh").addEventListener("click",()=>loadFiles(state.filePath).catch(e=>toast(e.message,true)));
$("#file-go").addEventListener("click",()=>loadFiles($("#file-path-input").value).catch(e=>toast(e.message,true)));
$("#file-path-input").addEventListener("keydown",e=>{if(e.key==="Enter")$("#file-go").click();});
$("#file-new-folder").addEventListener("click",async()=>{const name=await dialogPrompt("Folder name:");if(!name)return;try{await api("/api/files/mkdir",{method:"POST",body:{directory:state.filePath,name}});toast("Folder created.");await loadFiles(state.filePath);}catch(e){toast(e.message,true);}});
$("#file-upload").addEventListener("click",()=>$("#file-upload-input").click());
$("#file-upload-input").addEventListener("change",async e=>{try{await uploadFiles(e.target.files);}catch(err){toast(err.message,true);}finally{e.target.value="";}});
$("#file-editor-close").addEventListener("click",()=>closeFileEditor());
$("#file-editor-cancel").addEventListener("click",()=>closeFileEditor());
$("#file-editor-modal").addEventListener("click",event=>{if(event.target===$("#file-editor-modal"))closeFileEditor();});
$("#file-editor-save").addEventListener("click",saveFileEditor);
$("#file-editor-ai").addEventListener("click",sendFileToAI);
$("#file-editor-search-next").addEventListener("click",()=>searchFileEditor(1));
$("#file-editor-search-prev").addEventListener("click",()=>searchFileEditor(-1));
$("#file-editor-search").addEventListener("keydown",event=>{if(event.key==="Enter"){event.preventDefault();searchFileEditor(1);}});
document.addEventListener("keydown",event=>{
  if($("#file-editor-modal")&&!$("#file-editor-modal").classList.contains("hidden")&&(event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==="s"){event.preventDefault();saveFileEditor();}
  if(event.key==="Escape"&&state.fileEditor)closeFileEditor();
});

$("#ai-agent-memory-form").addEventListener("submit", async event => {
  event.preventDefault();
  const input=$("#ai-agent-memory-input"), button=event.currentTarget.querySelector('button[type="submit"]');
  button.disabled=true;
  try {
    await api("/api/ai/agent/memories",{method:"POST",body:{content:input.value.trim()}});
    input.value=""; await loadAgentWorkspace(); toast("Memory saved.");
  } catch(error) { toast(error.message,true); }
  finally { button.disabled=false; }
});
$("#ai-agent-memory-list").addEventListener("click", async event => {
  const button=event.target.closest("[data-agent-memory-delete]"); if(!button)return;
  if(!await dialogConfirm("Delete this persistent memory?"))return;
  button.disabled=true;
  try { await api("/api/ai/agent/memories/"+encodeURIComponent(button.dataset.agentMemoryDelete),{method:"DELETE",body:{}}); await loadAgentWorkspace(); toast("Memory deleted."); }
  catch(error) { button.disabled=false; toast(error.message,true); }
});
$("#ai-agent-skill-form").addEventListener("submit", async event => {
  event.preventDefault();
  const button=event.currentTarget.querySelector('button[type="submit"]'); button.disabled=true;
  try {
    await api("/api/ai/agent/skills",{method:"POST",body:{
      slug:$("#ai-agent-skill-slug").value.trim(),name:$("#ai-agent-skill-name").value.trim(),
      description:$("#ai-agent-skill-description").value.trim(),instructions:$("#ai-agent-skill-instructions").value
    }});
    event.currentTarget.reset(); await loadAgentWorkspace(); toast("Agent skill saved.");
  } catch(error) { toast(error.message,true); }
  finally { button.disabled=false; }
});
$("#ai-agent-skill-list").addEventListener("click", async event => {
  const button=event.target.closest("[data-agent-skill-delete]"); if(!button)return;
  if(!await dialogConfirm("Delete skill "+button.dataset.agentSkillDelete+"?"))return;
  button.disabled=true;
  try { await api("/api/ai/agent/skills/"+encodeURIComponent(button.dataset.agentSkillDelete),{method:"DELETE",body:{}}); await loadAgentWorkspace(); toast("Skill deleted."); }
  catch(error) { button.disabled=false; toast(error.message,true); }
});
$("#monitoring-bot-form").addEventListener("submit", saveMonitoringBot);
$("#monitoring-bot-settings-form").addEventListener("submit", saveMonitoringBotSettings);
$("#monitoring-bot-settings-form").addEventListener("input", () => {
  state.monitoringBotSettingsDirty = true;
  const status = $("#monitoring-bot-settings-status");
  if (status) status.textContent = "Ada perubahan yang belum disimpan.";
});
$("#monitoring-bot-quiet-enabled").addEventListener("change", event => {
  $("#monitoring-bot-quiet-start").disabled = !event.target.checked;
  $("#monitoring-bot-quiet-end").disabled = !event.target.checked;
});
$("#monitoring-bot-test-chat").addEventListener("change", () => {
  $("#monitoring-bot-test-send").disabled = !state.monitoringBot?.configured || !$("#monitoring-bot-test-chat").value;
});
$("#monitoring-bot-test-send").addEventListener("click", sendMonitoringBotTest);
$("#monitoring-bot-toggle").addEventListener("click", async () => {
  const button=$("#monitoring-bot-toggle"); if(!state.monitoringBot?.configured)return;
  button.disabled=true;
  try {
    const enabled=!state.monitoringBot.enabled;
    await api("/api/monitoring-bot/enabled",{method:"POST",body:{enabled}});
    toast(enabled?"Monitoring Bot enabled.":"Monitoring Bot disabled.");
    await loadMonitoringBot();
  } catch(error) { toast(error.message,true); }
  finally { button.disabled=false; }
});
$("#monitoring-bot-remove").addEventListener("click", async () => {
  if(!await dialogConfirm("Remove the dedicated Monitoring Bot token and revoke all its paired chats?"))return;
  try { await api("/api/monitoring-bot/config",{method:"DELETE",body:{}}); toast("Monitoring Bot token removed."); await loadMonitoringBot(); }
  catch(error) { toast(error.message,true); }
});
$("#monitoring-bot-pairing-list").addEventListener("click", async event => {
  const approve=event.target.closest("[data-monitor-pair-approve]");
  const reject=event.target.closest("[data-monitor-pair-reject]");
  const target=approve||reject; if(!target)return;
  target.disabled=true;
  const id=approve?approve.dataset.monitorPairApprove:reject.dataset.monitorPairReject;
  try {
    await api("/api/monitoring-bot/pairings/"+encodeURIComponent(id)+(approve?"/approve":"/reject"),{method:"POST",body:{}});
    toast(approve?"Monitoring chat approved.":"Pairing request rejected.");
    await loadMonitoringBot();
  } catch(error) { target.disabled=false; toast(error.message,true); }
});
$("#monitoring-bot-connection-list").addEventListener("click", async event => {
  const subscription=event.target.closest("[data-monitor-chat-subscription]");
  const remove=event.target.closest("[data-monitor-chat-remove]");
  if (subscription) {
    subscription.disabled=true;
    const enabled=subscription.dataset.enabled!=="true";
    try {
      await api("/api/monitoring-bot/connections/"+encodeURIComponent(subscription.dataset.monitorChatSubscription)+"/subscription",{method:"POST",body:{enabled}});
      await loadMonitoringBot();
      toast(enabled?"Notifikasi alert chat diaktifkan.":"Notifikasi alert chat dinonaktifkan.");
    } catch(error) { subscription.disabled=false; toast(error.message,true); }
    return;
  }
  if (!remove) return;
  if (!await dialogConfirm("Cabut akses chat Monitoring Bot ini?")) return;
  remove.disabled=true;
  try { await api("/api/monitoring-bot/connections/"+encodeURIComponent(remove.dataset.monitorChatRemove),{method:"DELETE",body:{}}); await loadMonitoringBot(); toast("Akses chat dicabut."); }
  catch(error) { remove.disabled=false; toast(error.message,true); }
});

$("#ai-config-form").addEventListener("submit",saveAIConfig);
$("#ai-chat-form").addEventListener("submit",sendAIMessage);
$("#ai-chat-input").addEventListener("keydown",event=>{if(event.key==="Enter"&&!event.shiftKey){event.preventDefault();sendAIMessage();}});
$("#ai-chat-reset").addEventListener("click",resetAIChat);
$("#ai-chat-attach").addEventListener("click",() => $("#ai-chat-files").click());
$("#ai-chat-files").addEventListener("change",handleAIAttachmentSelection);
$("#ai-chat-pending-files").addEventListener("click", event => {
  const button=event.target.closest("[data-ai-pending-attachment-remove]");
  if(button) removePendingAIAttachment(button.dataset.aiPendingAttachmentRemove);
});

$("#ai-provider-add-form").addEventListener("submit",async event=>{
  event.preventDefault();
  const button=event.currentTarget.querySelector('button[type="submit"]');button.disabled=true;
  try{
    await api("/api/ai/providers",{method:"POST",body:{id:$("#ai-provider-id").value.trim(),name:$("#ai-provider-name").value.trim(),base_url:$("#ai-provider-url").value.trim(),model:$("#ai-provider-model").value.trim(),api_key:$("#ai-provider-key").value}});
    event.currentTarget.reset();await loadAIGateway();toast("Provider ditambahkan.");
  }catch(error){toast(error.message,true);}finally{button.disabled=false;}
});
$("#ai-provider-list").addEventListener("click",async event=>{
  const makeDefault=event.target.closest("[data-ai-provider-default]");
  const remove=event.target.closest("[data-ai-provider-delete]");
  try{
    if(makeDefault){await api("/api/ai/providers/"+encodeURIComponent(makeDefault.dataset.aiProviderDefault)+"/default",{method:"POST",body:{}});await loadAI();toast("Provider default diubah.");}
    else if(remove){if(!await dialogConfirm("Hapus provider "+remove.dataset.aiProviderDelete+" dari Gateway?"))return;await api("/api/ai/providers/"+encodeURIComponent(remove.dataset.aiProviderDelete),{method:"DELETE"});await loadAI();toast("Provider dihapus.");}
  }catch(error){toast(error.message,true);}
});
$("#ai-gateway-key-form").addEventListener("submit",async event=>{
  event.preventDefault();const button=event.currentTarget.querySelector('button[type="submit"]');button.disabled=true;
  try{
    const result=await api("/api/ai/gateway/keys",{method:"POST",body:{name:$("#ai-gateway-key-name").value.trim()}});
    $("#ai-gateway-key-name").value="";$("#ai-gateway-key-once").textContent=result.key;$("#ai-gateway-key-result").classList.remove("hidden");
    state.aiGatewayNewKey=result.key;await loadAIGateway();toast("API key dibuat. Salin sebelum meninggalkan halaman.");
  }catch(error){toast(error.message,true);}finally{button.disabled=false;}
});
$("#ai-gateway-copy-endpoint").addEventListener("click",async()=>{try{await navigator.clipboard.writeText(location.origin+"/v1");toast("Endpoint disalin.");}catch(_){toast("Clipboard tidak tersedia.",true);}});
$("#ai-gateway-copy-key").addEventListener("click",async()=>{try{await navigator.clipboard.writeText(state.aiGatewayNewKey);toast("API key disalin.");}catch(_){toast("Clipboard tidak tersedia.",true);}});
$("#ai-gateway-key-list").addEventListener("click",async event=>{
  const remove=event.target.closest("[data-ai-gateway-key-delete]");if(!remove)return;
  if(!await dialogConfirm("Cabut API key ini? Client yang menggunakannya akan kehilangan akses."))return;
  try{await api("/api/ai/gateway/keys/"+encodeURIComponent(remove.dataset.aiGatewayKeyDelete),{method:"DELETE"});await loadAIGateway();toast("API key dicabut.");}catch(error){toast(error.message,true);}
});
$("#messaging-telegram-form").addEventListener("submit", async event => {
  event.preventDefault();
  const button = $("#messaging-telegram-connect");
  const tokenInput = $("#messaging-telegram-token");
  button.disabled = true;
  try {
    await api("/api/ai/messaging/telegram/connect", {method:"POST", body:{token:tokenInput.value.trim()}});
    tokenInput.value = "";
    toast("Telegram bot tersimpan dan polling dimulai.");
    await loadMessaging();
  } catch (error) { toast(error.message, true); }
  finally { button.disabled = false; }
});
$("#messaging-telegram-disconnect").addEventListener("click", () => runMessagingAction("telegram/disconnect", "Telegram diputus sementara."));
$("#messaging-telegram-remove").addEventListener("click", async () => {
  if (!await dialogConfirm("Hapus token Telegram dan semua chat Telegram yang dipasangkan?")) return;
  try { await api("/api/ai/messaging/telegram", {method:"DELETE", body:{}}); toast("Konfigurasi Telegram dihapus."); await loadMessaging(); }
  catch (error) { toast(error.message, true); }
});
$("#messaging-whatsapp-install").addEventListener("click", async () => {
  const button = $("#messaging-whatsapp-install");
  button.disabled = true; button.textContent = "Memasang dependensi…";
  try { await api("/api/ai/messaging/whatsapp/install", {method:"POST", body:{}}); toast("Dependensi WhatsApp berhasil dipasang."); await loadMessaging(); }
  catch (error) { toast(error.message, true); await loadMessaging().catch(() => {}); }
  finally { button.disabled = false; }
});
$("#messaging-whatsapp-start").addEventListener("click", () => runMessagingAction("whatsapp/start", "WhatsApp bridge dimulai. Tunggu QR muncul."));
$("#messaging-whatsapp-stop").addEventListener("click", () => runMessagingAction("whatsapp/stop", "WhatsApp bridge diputus sementara."));
$("#messaging-whatsapp-logout").addEventListener("click", async () => {
  if (!await dialogConfirm("Logout WhatsApp dan hapus seluruh kredensial perangkat tertaut dari server? Kamu perlu memindai QR lagi untuk menyambungkan kembali.")) return;
  try { await api("/api/ai/messaging/whatsapp/logout", {method:"POST", body:{}}); toast("Sesi WhatsApp dihapus."); await loadMessaging(); }
  catch (error) { toast(error.message, true); }
});
$("#messaging-refresh").addEventListener("click", () => loadMessaging().catch(error => toast(error.message, true)));
$("#messaging-pairing-list").addEventListener("click", async event => {
  const approve = event.target.closest("[data-msg-pair-approve]");
  const reject = event.target.closest("[data-msg-pair-reject]");
  const target = approve || reject;
  if (!target) return;
  target.disabled = true;
  const id = target.dataset.msgPairApprove || target.dataset.msgPairReject;
  try {
    await api("/api/ai/messaging/pairings/" + encodeURIComponent(id) + (approve ? "/approve" : "/reject"), {method:"POST", body:{}});
    toast(approve ? "Chat berhasil dipasangkan." : "Permintaan pairing ditolak.");
    await loadMessaging();
  } catch (error) { target.disabled = false; toast(error.message, true); }
});
$("#messaging-connection-list").addEventListener("click", async event => {
  const remove = event.target.closest("[data-msg-connection-remove]");
  if (!remove) return;
  if (!await dialogConfirm("Cabut akses chat " + remove.dataset.msgChatId + "? Riwayat percakapannya juga akan dihapus.")) return;
  remove.disabled = true;
  try {
    await api("/api/ai/messaging/connections/" + encodeURIComponent(remove.dataset.msgConnectionRemove) + "/" + encodeURIComponent(remove.dataset.msgChatId), {method:"DELETE", body:{}});
    toast("Akses chat dicabut.");
    await loadMessaging();
  } catch (error) { remove.disabled = false; toast(error.message, true); }
});
$("#ai-chat-messages").addEventListener("click",async event=>{
  const shellApprove=event.target.closest("[data-ai-shell-approve]");
  const shellReject=event.target.closest("[data-ai-shell-reject]");
  if (shellApprove) {
    const item=state.aiShellCommands.find(row=>row.id===shellApprove.dataset.aiShellApprove);
    if (!item) return;
    if (!await dialogConfirm("Jalankan command berikut dengan permission OS service NexthiraHome? Pada instalasi systemd, ini berarti root.\n\n"+item.command+"\n\nDirektori: "+item.cwd)) return;
    shellApprove.disabled=true; shellApprove.textContent="Menjalankan…";
    try {
      const result=await api("/api/ai/agent/shell/"+encodeURIComponent(item.id)+"/approve",{method:"POST",body:{}});
      const operation=result.operation||{};
      state.aiShellCommands=state.aiShellCommands.filter(row=>row.id!==item.id);
      const status=operation.ok?"Selesai":"Gagal";
      const output=[operation.stdout,operation.stderr].filter(Boolean).join("\n");
      state.aiMessages.push({role:"assistant",content:"Eksekusi shell: "+status+" · exit code "+operation.exit_code+" · "+operation.duration_seconds+" detik\nDirektori: "+operation.cwd+"\n\n$ "+operation.command+(output?"\n\n"+output:"\n\nTidak ada output.")+(operation.timed_out?"\n\nCommand melewati batas waktu.":"")});
      renderAIChat();
      toast(operation.ok?"Command selesai.":"Command gagal; periksa output.",!operation.ok);
    } catch(error) { shellApprove.disabled=false; shellApprove.textContent="Setujui & jalankan command"; toast(error.message,true); }
    return;
  }
  if (shellReject) {
    shellReject.disabled=true;
    try {
      await api("/api/ai/agent/shell/"+encodeURIComponent(shellReject.dataset.aiShellReject),{method:"DELETE",body:{}});
      state.aiShellCommands=state.aiShellCommands.filter(row=>row.id!==shellReject.dataset.aiShellReject);
      state.aiMessages.push({role:"assistant",content:"Permintaan eksekusi shell ditolak. Tidak ada command yang dijalankan."});
      renderAIChat();
    } catch(error) { shellReject.disabled=false; toast(error.message,true); }
    return;
  }
  const approve=event.target.closest("[data-ai-deploy-approve]");if(!approve)return;
  approve.disabled=true;approve.textContent="Memulai deployment…";
  try{
    const result=await api("/api/ai/deployments/"+encodeURIComponent(approve.dataset.aiDeployApprove)+"/approve",{method:"POST",body:{}});
    state.aiDeployments=state.aiDeployments.filter(item=>item.id!==approve.dataset.aiDeployApprove);
    state.aiMessages.push({role:"assistant",content:"Persetujuan diterima. Operasi instalasi dimulai dengan ID "+(result.operation?.id||"tidak tersedia")+". Pantau progresnya di App Store."});
    renderAIChat();toast("Deployment dimulai. Pantau status di App Store.");
  }catch(error){approve.disabled=false;approve.textContent="Setujui & deploy";toast(error.message,true);}
});




// Progressive Web App installation flow.
let nexthiraInstallPrompt = null;
function isNexthiraStandalone() {
  return Boolean(
    (window.matchMedia && window.matchMedia("(display-mode: standalone)").matches) ||
    window.navigator.standalone === true
  );
}
function refreshPwaInstallButton() {
  const button = document.getElementById("pwa-install-btn");
  if (!button) return;
  const installed = isNexthiraStandalone();
  button.classList.toggle("hidden", installed);
  button.disabled = false;
  button.title = nexthiraInstallPrompt
    ? "Install NexthiraHome"
    : "Lihat cara memasang NexthiraHome";
}
window.addEventListener("beforeinstallprompt", event => {
  event.preventDefault();
  nexthiraInstallPrompt = event;
  refreshPwaInstallButton();
});
window.addEventListener("appinstalled", () => {
  nexthiraInstallPrompt = null;
  refreshPwaInstallButton();
  toast("NexthiraHome berhasil dipasang.");
});
if (window.matchMedia) {
  const standaloneQuery = window.matchMedia("(display-mode: standalone)");
  if (standaloneQuery.addEventListener) standaloneQuery.addEventListener("change", refreshPwaInstallButton);
  else if (standaloneQuery.addListener) standaloneQuery.addListener(refreshPwaInstallButton);
}
document.getElementById("pwa-install-btn")?.addEventListener("click", async () => {
  if (isNexthiraStandalone()) {
    refreshPwaInstallButton();
    return;
  }
  if (!window.isSecureContext) {
    await dialogAlert("PWA membutuhkan HTTPS. Akses melalui domain HTTPS atau localhost/127.0.0.1. Alamat HTTP dengan IP LAN biasa tidak bisa memasang PWA di browser modern.");
    return;
  }
  if (nexthiraInstallPrompt) {
    const promptEvent = nexthiraInstallPrompt;
    nexthiraInstallPrompt = null;
    const button = document.getElementById("pwa-install-btn");
    if (button) button.disabled = true;
    try {
      await promptEvent["prompt"]();
      const choice = await promptEvent.userChoice;
      if (choice && choice.outcome === "accepted") toast("Permintaan instalasi NexthiraHome diterima.");
    } catch (error) {
      toast("Instalasi tidak dapat dimulai: " + (error && error.message ? error.message : "browser menolak permintaan."), true);
    } finally {
      refreshPwaInstallButton();
    }
    return;
  }
  const ua = navigator.userAgent || "";
  const isIOS = /iPad|iPhone|iPod/.test(ua) ||
    (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  let instructions;
  if (isIOS) {
    instructions = "Di Safari, tekan tombol Bagikan, pilih Tambahkan ke Layar Utama, lalu tekan Tambah.";
  } else if (/Android/i.test(ua)) {
    instructions = "Di Chrome atau browser berbasis Chromium, buka menu ⋮ lalu pilih Install app atau Tambahkan ke layar utama.";
  } else if (/Safari/i.test(ua) && !/Chrome|Chromium|Edg/i.test(ua)) {
    instructions = "Di Safari macOS, pilih File → Add to Dock untuk memasang NexthiraHome.";
  } else {
    instructions = "Buka menu browser dan pilih Install NexthiraHome atau Install page as app. Pada Chrome/Edge, opsi ini biasanya ada di menu browser atau ikon instal di address bar.";
  }
  await dialogAlert("Browser belum memberikan prompt instal otomatis.\\n\\n" + instructions);
});
refreshPwaInstallButton();
