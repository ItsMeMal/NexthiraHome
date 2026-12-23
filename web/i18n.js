(() => {
  "use strict";
  const PREFS = "nexthira_home_ui_prefs_v1";
  const pairs = [
    ["Masuk sebentar buat nyapa server rumah kamu","Sign in to check on your home server"],
    ["Lihat","Show"],["Masuk ke Beranda","Sign in to Dashboard"],["Sesi aman","Secure session"],
    ["Ganti tema","Toggle theme"],["Server lokal pribadi ·","Private local server ·"],
    ["Beranda","Overview"],["Aplikasi","Apps"],["Servis","Services"],["Lainnya","More"],
    ["Monitoring Proxmox","Proxmox Monitoring"],["Perangkat LAN","LAN Devices"],
    ["Riwayat & Alert","History & Alerts"],["Proses","Processes"],["Log Sistem","System Logs"],
    ["Pengguna","Users"],["Pengaturan","Settings"],["Cari...","Search..."],
    ["Matikan server","Shut down server"],["Semua lancar","All systems operational"],
    ["Nyala","Online"],["Selamat malam, server kamu santai","Good evening, your server is taking it easy"],
    ["Selamat sore, server kamu santai","Good afternoon, your server is taking it easy"],
    ["Selamat siang, server kamu santai","Good afternoon, your server is taking it easy"],
    ["Selamat pagi, server kamu santai","Good morning, your server is taking it easy"],
    ["core aktif","active cores"],["Santai","Idle"],["Memori","Memory"],["Lega","Healthy"],
    ["Suhu","Temperature"],["Sensor papan","Board sensor"],["Adem","Cool"],["Disk Sistem","System disk"],
    ["Pemakaian listrik","Power usage"],["Memeriksa sensor daya…","Checking power sensors…"],
    ["Hari ini","Today"],["Bulan ini","This month"],["Detail","Details"],["Aplikasi kamu","Your apps"],
    ["Layanan favorit yang jalan di server rumah","Favorite services running on your home server"],
    ["+ Tambah baru","+ Add new"],["Aktivitas server","Server activity"],
    ["Sentuh atau arahkan kursor buat lihat detail per titik","Touch or hover over a point to see its details"],
    ["Semua","All"],["Lihat riwayat lengkap →","View full history →"],["Penyimpanan","Storage"],
    ["Kelola","Manage"],["Cek ping","Test ping"],["Masuk (RX)","Incoming (RX)"],["Keluar (TX)","Outgoing (TX)"],
    ["Servis utama","Key services"],["Semua servis","All services"],["Proses teratas","Top processes"],
    ["Yang paling banyak pakai RAM","Highest RAM usage"],["Lihat semua","View all"],["Nama","Name"],
    ["Disinkronkan pukul","Last synced at"],["Pasang dan atur aplikasi Docker buat kebutuhan di rumah","Install and manage Docker apps for your home"],
    ["Mengecek...","Checking..."],["Segarkan","Refresh"],["Mengecek status Docker...","Checking Docker status..."],
    ["Pasang Docker","Install Docker"],["Sudah terpasang","Installed"],["Katalog aplikasi","App catalog"],
    ["Operasi aplikasi","App operations"],["Asisten untuk Linux, Docker, jaringan, dan homelab.","An assistant for Linux, Docker, networking, and your homelab."],
    ["Belum dikonfigurasi","Not configured"],["Provider AI","AI provider"],
    ["OpenAI-compatible · cloud API atau Ollama lokal","OpenAI-compatible · cloud API or local Ollama"],
    ["Hapus API key yang tersimpan","Remove saved API key"],["API key disimpan pada server.","API key is stored on the server."],
    ["Simpan provider","Save provider"],["Satu endpoint OpenAI-compatible untuk provider dan aplikasi lain.","A single OpenAI-compatible endpoint for providers and other apps."],
    ["Salin endpoint","Copy endpoint"],["Provider terdaftar","Configured providers"],["Belum ada provider tambahan.","No additional providers yet."],
    ["Tambah provider","Add provider"],["ID provider","Provider ID"],["Nama provider","Provider name"],
    ["API keys untuk client","Client API keys"],["Buat API key","Create API key"],["Salin API key","Copy API key"],
    ["Belum ada API key.","No API keys yet."],["Percakapan","Conversation"],["Bersihkan","Clear"],
    ["Asisten homelab siap membantu.","Your homelab assistant is ready."],["Kirim","Send"],
    ["Telusuri, upload, dan rapikan file langsung di server","Browse, upload, and organize files directly on the server"],
    ["Folder baru","New folder"],["Buka","Open"],["Unduh","Download"],["Ubah nama","Rename"],["Hapus","Delete"],
    ["Disk & Penyimpanan","Disks & Storage"],["Pindai ulang","Rescan"],["Daftar disk & partisi","Disks & partitions"],
    ["Cek kesehatan (SMART)","Health check (SMART)"],["Terputus","Disconnected"],["Hubungkan ulang","Reconnect"],
    ["Rute utama & DNS","Default route & DNS"],["Antarmuka jaringan","Network interfaces"],["Tes Ping","Ping test"],
    ["Belum dites.","Not tested yet."],["Cek DNS Domain","Domain DNS lookup"],["Belum dicari.","Not searched yet."],
    ["Hubungkan server Proxmox","Connect a Proxmox server"],["Nama server","Server name"],
    ["Uji koneksi & simpan","Test connection & save"],["Server terhubung","Connected servers"],
    ["Belum ada server Proxmox yang ditambahkan.","No Proxmox servers have been added yet."],
    ["Node Proxmox","Proxmox nodes"],["Memuat node Proxmox…","Loading Proxmox nodes…"],
    ["Riwayat node","Node history"],["Pilih node untuk melihat grafik.","Select a node to view its charts."],
    ["Tidak ada node online","No nodes online"],["Storage Proxmox","Proxmox storage"],["Memuat storage…","Loading storage…"],
    ["VM & LXC","VMs & LXCs"],["Memuat VM dan LXC…","Loading VMs and LXCs…"],
    ["Pindai jaringan lokal","Scan local network"],["Belum dipindai","Not scanned yet"],
    ["Mendeteksi jaringan…","Detecting networks…"],["Pindai perangkat","Scan devices"],
    ["Hasil pemindaian","Scan results"],["Belum ada hasil.","No results yet."],["Pilih jaringan lokal lalu jalankan pemindaian.","Select a local network, then start a scan."],
    ["Pantau performa dari waktu ke waktu dan atur batas pengingat","Track performance over time and configure alert thresholds"],
    ["Profil perangkat otomatis","Automatic device profile"],["Referensi","Reference"],
    ["Kalibrasi manual (opsional)","Manual calibration (optional)"],["Gunakan profil manual","Use manual profile"],
    ["Daya idle manual (W)","Manual idle power (W)"],["Daya beban puncak manual (W)","Manual peak-load power (W)"],
    ["Mendeteksi profil perangkat…","Detecting device profile…"],["Simpan pengaturan","Save settings"],
    ["Grafik pemakaian","Usage chart"],["Batas peringatan","Alert thresholds"],["Simpan batas","Save thresholds"],
    ["Catatan alert","Alert history"],["Program yang lagi jalan dan porsi pemakaian memorinya","Running processes and their memory usage"],
    ["Log sistem","System logs"],["Catatan aktivitas terbaru dari journald","Recent activity from journald"],
    ["80 baris","80 lines"],["160 baris","160 lines"],["300 baris","300 lines"],["Unduh .log","Download .log"],
    ["Atur database MariaDB / PostgreSQL, user, dan backup","Manage MariaDB / PostgreSQL databases, users, and backups"],
    ["Daftar database","Databases"],["Mesin","Engine"],["Nama database","Database name"],["+ Buat database","+ Create database"],
    ["User database","Database user"],["Baca saja","Read only"],["Baca & tulis","Read & write"],["Buat user","Create user"],
    ["Akses dari luar (LAN)","Remote access (LAN)"],["Izinkan koneksi jarak jauh","Allow remote connections"],
    ["Simpan aturan","Save rules"],["Backup database","Database backup"],["Backup sekarang","Back up now"],
    ["Folder yang mau dibackup","Folders to back up"],["Buat arsip sekarang","Create archive now"],
    ["Jadwal otomatis","Automatic schedule"],["Path folder","Folder path"],["Tambah jadwal","Add schedule"],
    ["Pulihkan arsip","Restore archive"],["Pilih file backup","Select backup file"],["Folder tujuan","Destination folder"],
    ["Kelola akun Linux di server rumah ini","Manage Linux accounts on this home server"],["Tambah akun","Add account"],
    ["Suasana & Warna","Appearance & colors"],["Mode warna","Color mode"],["Gelap","Dark"],["Terang","Light"],
    ["Nuansa aksen","Accent color"],["Biru","Blue"],["Hijau","Green"],["Hangat","Warm"],["Koral","Coral"],
    ["Info server & fitur","Server & feature information"],["Cek update","Check for updates"],
    ["Update paket sistem","System package updates"],["Jalankan update & upgrade","Run update & upgrade"],
    ["Belum ada update yang dijalankan.","No update task has been started."],["Daya & password","Power & password"],
    ["Password sekarang","Current password"],["Password baru (min 16 karakter)","New password (minimum 16 characters)"],
    ["Ganti password dashboard","Change dashboard password"],["Menu lainnya","More menu items"],["Monitoring PVE","PVE Monitoring"],
    ["Pengaturan tampilan & server","Appearance & server settings"],["Tambah akun Linux","Add Linux account"],
    ["Jadikan admin (sudo)","Grant admin access (sudo)"],["Batal","Cancel"],["Simpan","Save"],
    ["Pasang aplikasi","Install application"],["Simpan data di","Store data in"],["Pasang sekarang","Install now"],
    ["Log aplikasi","Application logs"],["Snapshot VM / LXC","VM / LXC snapshot"],["Buat snapshot","Create snapshot"],
    ["Nama snapshot","Snapshot name"],["Deskripsi (opsional)","Description (optional)"],["Snapshot tersimpan","Snapshot saved"],
    ["Memuat snapshot…","Loading snapshots…"],["Konfirmasi","Confirmation"],["Oke","OK"],["Editor file","File editor"],
    ["Belum disimpan","Unsaved"],["Tanya AI","Ask AI"],["Tutup","Close"],["Masukkan password...","Enter password..."],
    ["Cari cepat (Ctrl+K)","Quick search (Ctrl+K)"],["Cari cepat","Quick search"],["Segarkan data","Refresh data"],
    ["Daya server","Server power"],["Menu daya","Power menu"],["Keluar","Sign out"],
    ["Nama client, misalnya Nolthira Agent","Client name, e.g. Nolthira Agent"],
    ["Tanyakan sesuatu tentang homelab kamu...","Ask something about your homelab..."],
    ["Segarkan folder","Refresh folder"],["Cari nama servis...","Search service names..."],
    ["Cari proses, PID, atau user...","Search process, PID, or user..."],["Segarkan log","Refresh logs"],
    ["Segarkan pengguna","Refresh users"],["Menu Mobile","Mobile menu"],
    ["Mau buka halaman atau jalankan aksi apa?","Which page would you like to open, or what action should run?"],
    ["Hasil sebelumnya","Previous result"],["Hasil berikutnya","Next result"],
    ["Terhubung","Connected"],["Tidak ada antarmuka aktif.","No active network interfaces."],
    ["Belum ada IP","No IP address"],["Tidak ada perangkat penyimpanan.","No storage devices found."],
    ["Belum mount","Not mounted"],["Disk fisik","Physical disk"],["Belum ada servis yang terdeteksi.","No services detected."],
    ["Jalan","Running"],["Berhenti","Stopped"],["Belum ada proses.","No processes found."],
    ["Tidak ada proses yang cocok.","No matching processes."],["Dilindungi","Protected"],["Kunci","Lock"],["Biasa","Standard"],
    ["Belum ada akun lokal.","No local accounts found."],["File tersimpan. Backup versi sebelumnya dibuat otomatis.","File saved. A backup of the previous version was created automatically."],
    ["File tidak berubah.","No changes to the file."],["Teks tidak ditemukan.","Text not found."],
    ["Jadikan default","Make default"],["Cabut key","Revoke key"],["Belum ada provider terdaftar.","No providers registered yet."],
    ["Provider siap · API key tersimpan","Provider ready · API key saved"],["Provider siap · tanpa API key","Provider ready · no API key"],
    ["Provider tersimpan","Provider saved"],["Konfigurasi AI tersimpan.","AI configuration saved."],
    ["Menunggu respons AI…","Waiting for AI response…"],["Memuat folder…","Loading folder…"],
    ["Beranda file","File home"],["Folder ini masih kosong.","This folder is empty."],["Folder tidak dapat dibuka.","Could not open folder."],
    ["Tidak ada baris log yang cocok.","No matching log lines."],["Belum terpasang","Not installed"],["Versi tidak diketahui","Unknown version"],
    ["Belum ada mesin database yang tersedia.","No database engines available."],
    ["Belum ada database. Pasang mesin dan buat database pertamamu.","No databases yet. Install an engine and create your first database."],
    ["Belum ada user database.","No database users yet."],["Belum ada backup database.","No database backups yet."],
    ["Tidak diketahui","Unknown"],["Belum ada backup file sistem.","No system file backups yet."],
    ["Belum ada jadwal backup.","No backup schedules yet."],["Sensor daya","Power sensor"],
    ["Sensor daya tidak ditemukan dan belum ada preset untuk perangkat ini.","No power sensor or device preset was found for this device."],
    ["Profil terdeteksi","Detected profile"],["Profil manual aktif · menggantikan preset otomatis","Manual profile active · overrides the automatic preset"],
    ["Data belum tersedia","Data not available"],["Estimasi otomatis aktif","Automatic estimate active"],["Estimasi manual aktif","Manual estimate active"],
    ["Sudah normal","Resolved"],["Masih aktif","Still active"],["Sudah dibaca","Acknowledged"],
    ["Semua rapi, nggak ada alert aktif.","All clear. No active alerts."],
    ["NexthiraHome sudah versi terbaru.","NexthiraHome is up to date."],["TERSEDIA","AVAILABLE"],["TIDAK TERSEDIA","UNAVAILABLE"],
    ["Memindai…","Scanning…"],["NexthiraHome berhasil dipasang.","NexthiraHome was installed successfully."],
    ["Language changed to English.","Bahasa tampilan diubah ke English."],
    ["Bahasa tampilan diubah ke Indonesia.","Display language changed to Bahasa Indonesia."]
  ];

  const idToEn = Object.freeze(Object.fromEntries(pairs));
  const enToId = Object.freeze(Object.assign(
    Object.fromEntries(pairs.map(([id,en]) => [en,id])),
    {
      "Language & region":"Bahasa & wilayah",
      "Dashboard language":"Bahasa dashboard",
      "Choose the language used throughout the dashboard.":"Pilih bahasa yang digunakan di seluruh dashboard."
    }
  ));

  function language() {
    try { return JSON.parse(localStorage.getItem(PREFS) || "{}").language === "id" ? "id" : "en"; }
    catch (_) { return "en"; }
  }
  function translate(value, lang) {
    const text = String(value == null ? "" : value);
    const match = text.match(/^(\s*)([\s\S]*?)(\s*)$/);
    const core = (match && match[2]) || text;
    const dict = lang === "id" ? enToId : idToEn;
    let out = Object.prototype.hasOwnProperty.call(dict, core) ? dict[core] : core;
    if (lang === "en") {
      let m = out.match(/^Matikan (.+)\?$/);
      if (m) out = "Shut down " + m[1] + "?";
      m = out.match(/^Selamat (pagi|siang|sore|malam), server kamu santai\s*(👋)?$/);
      if (m) out = "Good " + ({pagi:"morning",siang:"afternoon",sore:"afternoon",malam:"evening"})[m[1]] + ", your server is taking it easy" + (m[2] ? " 👋" : "");
      m = out.match(/^Server (restart|shut down) requested\.$/);
      if (m) out = "Server " + m[1] + " request submitted.";
    } else {
      let m = out.match(/^Shut down (.+)\?$/);
      if (m) out = "Matikan " + m[1] + "?";
      if (out === "Are you sure you want to restart the server?") out = "Yakin ingin me-restart server?";
      if (out === "Are you sure you want to shut down the server?") out = "Yakin ingin mematikan server?";
      m = out.match(/^Good (morning|afternoon|evening), your server is taking it easy\s*(👋)?$/);
      if (m) out = "Selamat " + ({morning:"pagi",afternoon:"siang",evening:"malam"})[m[1]] + ", server kamu santai" + (m[2] ? " 👋" : "");
      m = out.match(/^Server (restart|shut down) request submitted\.$/);
      if (m) out = "Permintaan " + (m[1] === "restart" ? "restart" : "mematikan") + " server telah dikirim.";
    }
    return (match ? match[1] : "") + out + (match ? match[3] : "");
  }
  function excluded(node) {
    const p = node && node.parentElement;
    return !p || !!p.closest("script,style,textarea,code,pre,svg,#terminal-container,#log-output,#update-output,#app-operation-output");
  }
  function apply(root, lang) {
    if (!root) return;
    if (root.nodeType === Node.TEXT_NODE) {
      if (!excluded(root)) {
        const next = translate(root.nodeValue, lang);
        if (next !== root.nodeValue) root.nodeValue = next;
      }
      return;
    }
    if (root.nodeType === Node.ELEMENT_NODE && root.matches("script,style,textarea,code,pre,svg,#terminal-container")) return;
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    let node;
    while ((node = walker.nextNode())) {
      if (!excluded(node)) {
        const next = translate(node.nodeValue, lang);
        if (next !== node.nodeValue) node.nodeValue = next;
      }
    }
    const base = root.nodeType === Node.ELEMENT_NODE ? root : root.parentElement;
    if (base) {
      const list = [];
      if (base.matches("[placeholder],[title],[aria-label]")) list.push(base);
      list.push(...base.querySelectorAll("[placeholder],[title],[aria-label]"));
      list.forEach(el => ["placeholder","title","aria-label"].forEach(attr => {
        if (el.hasAttribute(attr)) {
          const value = el.getAttribute(attr), next = translate(value, lang);
          if (next !== value) el.setAttribute(attr, next);
        }
      }));
    }
  }

  let observer;
  function setLanguage(lang, persist = true) {
    const next = lang === "id" ? "id" : "en";
    document.documentElement.lang = next;
    document.documentElement.dataset.lang = next;
    if (document.body) apply(document.body, next);
    const select = document.getElementById("pref-language");
    if (select) select.value = next;
    if (persist) {
      try {
        const prefs = JSON.parse(localStorage.getItem(PREFS) || "{}");
        prefs.language = next;
        localStorage.setItem(PREFS, JSON.stringify(prefs));
      } catch (_) {}
    }
    return next;
  }
  function init() {
    setLanguage(language(), false);
    if (!observer && document.body) {
      observer = new MutationObserver(records => records.forEach(record => {
        const lang = language();
        if (record.type === "childList") record.addedNodes.forEach(node => {
          if (node.nodeType === Node.ELEMENT_NODE || node.nodeType === Node.TEXT_NODE) apply(node, lang);
        });
        else if (record.type === "attributes" && ["placeholder","title","aria-label"].includes(record.attributeName)) {
          const el = record.target, value = el.getAttribute(record.attributeName), next = translate(value, lang);
          if (next !== value) el.setAttribute(record.attributeName, next);
        }
      }));
      observer.observe(document.body, {subtree:true,childList:true,attributes:true,attributeFilter:["placeholder","title","aria-label"]});
    }
  }
  window.NexthiraI18n = Object.freeze({init,getLanguage:language,setLanguage,t:value=>translate(value,language())});
})();