(() => {
  "use strict";
  const PREFS = "nexthira_home_ui_prefs_v1";
  const pairs = [
    ["＋ Lampirkan","＋ Attach"],
    ["Mengunggah…","Uploading…"],
    ["Tanyakan sesuatu tentang homelab kamu...","Ask something about your homelab..."],
    ["Tulis pesan atau lampirkan file...","Write a message or attach a file..."],
    ["Maksimal 5 file per pesan · 8 MB per file. PDF, Office, teks/kode, dan gambar. PDF hasil scan tanpa teks belum didukung.","Up to 5 files per message · 8 MB per file. PDF, Office, text/code, and images. Scanned PDFs without a text layer are not supported yet."],
    ["file siap dilampirkan.","files ready to attach."],
    ["Gagal membaca file ","Could not read file "],
    ["Format file tidak dapat dibaca: ","Could not read file format: "],
    ["Maksimal 5 file per pesan.","Maximum 5 files per message."],
    ["Ukuran setiap file maksimal 8 MB: ","Each file must be 8 MB or smaller: "],
    ["File kosong.","The file is empty."],
    ["Menganalisis lampiran…","Analyzing attachments…"],
    ["Lampiran","Attachments"],
    ["File kedaluwarsa. Lampirkan ulang sebelum mengirim pesan.","Attachment expired. Attach the file again before sending your message."],

    ["Masuk sebentar buat nyapa server rumah kamu","Sign in to check on your home server"],
    ["Lihat","Show"],["Masuk ke Beranda","Sign in to Dashboard"],["Sesi aman","Secure session"],
    ["Ganti tema","Toggle theme"],["Server lokal pribadi ·","Private local server ·"],
    ["Beranda","Overview"],["Aplikasi","Apps"],["Servis","Services"],["Lainnya","More"],
    ["Monitoring Proxmox","Proxmox Monitoring"],["Perangkat LAN","LAN Devices"],
    ["Riwayat & Alert","History & Alerts"],["Proses","Processes"],["Log Sistem","System Logs"],
    ["Pengguna","Users"],["Pengaturan","Settings"],["Cari...","Search..."],
    ["Server Android","Android Phone Server"],["Akses jaringan, sensor baterai, dan startup otomatis HP.","Manage network access, battery sensors, and automatic startup for this phone."],
    ["Persentase baterai","Battery level"],["Suhu baterai","Battery temperature"],["Tegangan baterai","Battery voltage"],["Arus baterai","Battery current"],["Kesehatan baterai","Battery health"],["Status baterai","Battery status"],
    ["Siklus baterai","Battery cycles"],["Sumber daya","Power source"],["Teknologi baterai","Battery technology"],["Baterai terpasang","Battery present"],
    ["Sensor perangkat","Device sensors"],["Sensor terdeteksi","Sensors detected"],["Sensor hardware yang dilaporkan Android. Daftar bergantung pada model HP dan driver.","Hardware sensors reported by Android. Availability depends on the phone model and drivers."],
    ["Zona suhu Android","Android thermal zones"],["Baca seluruh sensor sekali","Sample all sensors once"],["Pembacaan dilakukan atas permintaan, bukan terus-menerus, untuk membatasi penggunaan baterai.","Sampling is on demand rather than continuous to limit battery use."],
    ["Belum ada sensor yang terdeteksi.","No hardware sensors were detected."],["Data suhu perangkat belum tersedia.","Device temperature data is not available yet."],["Data zona suhu tidak tersedia pada perangkat ini.","Thermal-zone data is not exposed by this device."],
    ["Sensor perangkat belum tersedia.","Device sensors are unavailable."],["Memindai sensor perangkat…","Scanning device sensors…"],["Membaca data sensor…","Reading sensor data…"],["Belum ada sampel sensor.","No sensor samples yet."],["Sensor belum mengirim data pada pemindaian ini.","Sensors did not provide readings during this scan."],
    ["Sensor baterai belum tersedia.","Battery sensor is not available."],["Membaca sensor baterai…","Reading battery sensors…"],
    ["Akses dashboard","Dashboard access"],["Hanya HP ini","This phone only"],["Wi-Fi / LAN privat","Private Wi-Fi / LAN"],
    ["Akses LAN dibatasi ke alamat privat Wi-Fi/Ethernet. Jangan gunakan port forwarding publik.","LAN access binds only to a private Wi-Fi/Ethernet address. Do not use public port forwarding."],
    ["Simpan akses jaringan","Save network access"],["Mulai otomatis setelah HP dinyalakan","Start automatically when the phone boots"],
    ["Gunakan wake lock agar server tetap aktif saat layar mati","Use a wake lock to keep the server active while the screen is off"],
    ["Simpan startup otomatis","Save automatic startup"],["Termux:Boot harus dipasang dari sumber yang sama dengan Termux dan dibuka sekali sebelum startup otomatis bekerja.","Install Termux:Boot from the same source as Termux and open it once before automatic startup can work."],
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
    ["Bahasa tampilan diubah ke English.","Language changed to English."],
    ["Bahasa tampilan diubah ke Indonesia.","Display language changed to Bahasa Indonesia."],
    ["Bikin dashboard makin sesuai seleramu, plus info perangkat & keamanan","Customize your dashboard and view device and security information"],
    ["Gelap adem buat malam, terang segar buat siang","A comfortable dark mode for night and a bright mode for daytime"],
    ["Geser saklar buat nyalain atau matiin cepat","Toggle the switch to quickly start or stop a service"],
    ["Pantau kapasitas HDD/eMMC, mount partisi, dan cek kesehatan SMART","Monitor HDD/eMMC capacity, mount partitions, and check SMART health"],
    ["Klik tombol","Click the"],
    ["di salah satu disk fisik buat melihat suhu, jam hidup, dan kondisinya.","button on a physical disk to view its temperature, power-on hours, and health."],
    ["Nyalakan, hentikan, atau restart layanan latar belakang dengan sekali klik","Start, stop, or restart background services with one click"],
    ["Akses baris perintah langsung ke","Direct command-line access to"],
    ["Cek alamat IP, gateway rumah, DNS, dan tes koneksi ping","Check IP address, home gateway, DNS, and ping connectivity"],
    ["Coba","Run test"],
    ["Cari","Search"],
    ["Lihat VM dan LXC dari beberapa node Proxmox dalam satu tempat","View VMs and LXCs from multiple Proxmox nodes in one place"],
    ["Gunakan API Token khusus dengan hak akses minimum.","Use a dedicated API token with the minimum required permissions."],
    ["Verifikasi sertifikat TLS (matikan hanya untuk sertifikat self-signed di jaringan tepercaya)","Verify TLS certificates (disable only for self-signed certificates on a trusted network)"],
    ["Secret token disimpan di backend dengan permission file 0600 dan tidak dikirim kembali ke browser.","The token secret is stored on the backend with file permissions set to 0600 and is never sent back to the browser."],
    ["Resource dan kontrol VM / LXC dari seluruh server yang terdaftar","VM / LXC resources and controls across all registered servers"],
    ["Tambahkan server Proxmox untuk mulai melihat VM dan LXC.","Add a Proxmox server to start viewing VMs and LXCs."],
    ["Kondisi node, VM/LXC, storage, dan riwayat resource dari Proxmox API","Node, VM/LXC, storage, and resource history from the Proxmox API"],
    ["CPU, RAM, root disk, load average, dan uptime","CPU, RAM, root disk, load average, and uptime"],
    ["Kapasitas dan ruang tersedia per node","Capacity and available space per node"],
    ["Pemakaian resource saat ini dari seluruh koneksi Proxmox","Current resource usage across all Proxmox connections"],
    ["Temukan perangkat di jaringan rumah dan nyalakan perangkat yang mendukung Wake-on-LAN","Discover devices on your home network and wake devices that support Wake-on-LAN"],
    ["Pemindaian dibatasi ke subnet IPv4 privat yang terhubung langsung ke host NexthiraHome.","Scanning is limited to private IPv4 subnets directly connected to the NexthiraHome host."],
    ["Wake-on-LAN memerlukan dukungan NIC / motherboard, pengaturan BIOS, dan target pada jaringan lokal yang sama. Perangkat yang memblokir ping dapat tidak terdeteksi.","Wake-on-LAN requires NIC / motherboard support, a BIOS setting, and a target on the same local network. Devices that block ping may not be discovered."],
    ["Pembacaan Watt dan akumulasi energi dari sensor yang tersedia di perangkat ini.","Watt readings and accumulated energy from sensors available on this device."],
    ["Mendeteksi sumber pembacaan daya…","Detecting power-reading sources…"],
    ["Cakupan pengukuran mengikuti sensor dan driver. Sensor yang berbeda tidak dijumlahkan untuk menghindari hitung ganda.","Measurement coverage depends on the sensor and driver. Different sensors are not added together to avoid double counting."],
    ["Profil perangkat yang dikenal akan dipilih otomatis. Isi manual hanya untuk mengganti preset atau perangkat yang belum dikenali.","Known device profiles are selected automatically. Enter manual values only to override a preset or configure an unrecognized device."],
    ["Model menghitung Watt secara linier dari beban CPU. Gunakan data perangkat atau meter listrik untuk kalibrasi; jangan memakai rating maksimum adaptor sebagai konsumsi aktual. Semua angka tetap estimasi, bukan pengukuran meter.","The model estimates watts linearly from CPU load. Use device data or a power meter for calibration; do not treat the adapter's maximum rating as actual consumption. All values remain estimates, not meter readings."],
    ["Simpan salinan folder penting dan jadwalkan backup rutin","Save copies of important folders and schedule regular backups"],
    ["Diekstrak ke folder terpisah biar nggak menimpa file yang ada.","Extracted to a separate folder so existing files are not overwritten."],
    ["Simpan titik pemulihan sebelum melakukan perubahan penting.","Create a restore point before making important changes."],
    ["Snapshot bergantung pada dukungan storage Proxmox dan bukan pengganti backup terpisah. Rollback dapat membuang perubahan setelah titik snapshot.","Snapshots depend on Proxmox storage support and are not a replacement for separate backups. Rolling back may discard changes made after the snapshot."],
    ["Maksimal 1 MB · Backup otomatis sebelum overwrite · Ctrl+S untuk simpan","1 MB maximum · Automatic backup before overwrite · Ctrl+S to save"],
    ["Key hanya ditampilkan sekali saat dibuat. Simpan di aplikasi client, jangan taruh di browser publik.","Keys are shown only once. Save them in your client app; do not store them in a public browser."],
    ["Riwayat hanya disimpan di browser selama halaman terbuka.","Conversation history is kept only in this browser tab while it remains open."],
    ["Atur provider terlebih dahulu, lalu mulai bertanya.","Configure a provider first, then start asking questions."],
    ["Pesan dikirim ke provider yang kamu atur. AI dapat menyiapkan instalasi dari katalog App Store; server baru menjalankan instalasi setelah kamu menyetujui proposal.","Messages are sent to your configured provider. AI can prepare an installation from the App Store catalog; the server starts it only after you approve the proposal."],
    ["Maksimal upload 100 MB • Folder harus kosong dulu sebelum dihapus","100 MB upload limit · Folders must be empty before deletion"],
    ["Password baru (min 16 karakter)","New password (minimum 16 characters)"],
    ["Di Safari, tekan tombol Bagikan, pilih Tambahkan ke Layar Utama, lalu tekan Tambah.","In Safari, tap Share, choose Add to Home Screen, then tap Add."],
    ["Di Chrome atau browser berbasis Chromium, buka menu ⋮ lalu pilih Install app atau Tambahkan ke layar utama.","In Chrome or a Chromium-based browser, open the ⋮ menu and choose Install app or Add to Home screen."],
    ["Di Safari macOS, pilih File → Add to Dock untuk memasang NexthiraHome.","In macOS Safari, choose File → Add to Dock to install NexthiraHome."],
    ["Buka menu browser dan pilih Install NexthiraHome atau Install page as app. Pada Chrome/Edge, opsi ini biasanya ada di menu browser atau ikon instal di address bar.","Open the browser menu and choose Install NexthiraHome or Install page as app. In Chrome/Edge, this is usually in the browser menu or the install icon in the address bar."],
    ["PWA membutuhkan HTTPS. Akses melalui domain HTTPS atau localhost/127.0.0.1. Alamat HTTP dengan IP LAN biasa tidak bisa memasang PWA di browser modern.","PWA installation requires HTTPS. Open NexthiraHome through an HTTPS domain or localhost/127.0.0.1. Regular HTTP on a LAN IP cannot install a PWA in modern browsers."],
    ["Browser belum memberikan prompt instal otomatis.\\n\\n","The browser did not provide an automatic installation prompt.\\n\\n"],
    ["Instalasi tidak dapat dimulai: ","Installation could not start: "],
    ["Dashboard gagal dimuat: ","Dashboard failed to load: "],
    ["Language changed to English.","Bahasa tampilan diubah ke English."],
    ["Bahasa tampilan diubah ke Indonesia.","Display language changed to Bahasa Indonesia."],
    ["Permintaan instalasi NexthiraHome diterima.","NexthiraHome installation request accepted."],
    ["Jaringan","Network"],
    ["Asisten AI","AI Assistant"],
    ["Buka Terminal","Open Terminal"],
    ["Batas 75°C","75°C limit"],
    ["— tersisa","— remaining"],
    ["Cukup","Adequate"],
    ["Cek disk →","Check disk →"],
    ["Memeriksa sensor","Checking sensors"],
    ["Daya","Power"],
    ["0 aplikasi","0 apps"],
    ["0 provider","0 providers"],
    ["0 server","0 servers"],
    ["0 guest","0 guests"],
    ["1 jam","1 hour"],
    ["24 jam","24 hours"],
    ["7 hari","7 days"],
    ["30 hari","30 days"],
    ["6 jam","6 hours"],
    ["0 storage","0 storage pools"],
    ["0 perangkat","0 devices"],
    ["Jenis / ID","Type / ID"],
    ["Memuat log...","Loading logs..."],
    ["Akses","Access"],
    ["Simpan (hari)","Retention (days)"],
    ["Ketik ulang nama file","Re-enter the filename"],
    ["Cek apakah ada versi terbaru di GitHub.","Check whether a newer version is available on GitHub."],
    ["Memeriksa pengelola paket sistem…","Checking the system package manager…"],
    ["Memeriksa dukungan kontrol daya…","Checking power-control support…"],
    ["Nexthira Home • Ruang kendali server pribadi","Nexthira Home • Personal server console"],
    ["Folder film/musik (opsional)","Media folder (optional)"],
    ["Upload","Upload"],
    ["Port","Port"],
    ["Target","Target"],
    ["Folder / file","Folder / file"],
    ["CPU (%)","CPU (%)"],
    ["RAM (%)","RAM (%)"],
    ["Disk (%)","Disk (%)"],
    ["Suhu (°C)","Temperature (°C)"],
    ["Username","Username"],
    ["Password (min 12)","Password (minimum 12 characters)"],
    ["Host","Host"],
    ["Admin","Admin"],
    ["Port TCP","TCP port"],
    ["IP / CIDR terpercaya","Trusted IP / CIDR"],
    ["Update Nexthira Home","Nexthira Home update"],
    ["Teal","Teal"],
    ["Info","Info"],
    ["Warn","Warn"],
    ["Error","Error"],
    ["Messaging Gateway","Messaging Gateway"],
    ["Hubungkan NexthiraHome AI ke Telegram dan WhatsApp. Kedua channel memakai provider AI yang sudah dikonfigurasi.","Connect NexthiraHome AI to Telegram and WhatsApp using the configured provider."],
    ["Segarkan status","Refresh status"],
    ["Gunakan token bot dari BotFather. NexthiraHome menerima pesan melalui long polling, jadi tidak perlu membuka port webhook.","Use a bot token from BotFather. NexthiraHome receives messages through long polling, so no webhook port is required."],
    ["Bot token","Bot token"],
    ["Simpan & hubungkan","Save & connect"],
    ["Token disimpan di server dengan permission 0600.","The token is stored on the server with 0600 permissions."],
    ["Putuskan sementara","Disconnect temporarily"],
    ["Hapus token","Remove token"],
    ["WhatsApp Web","WhatsApp Web"],
    ["Menggunakan Baileys dan sesi Linked Devices melalui QR. Tidak memakai Meta Cloud API. Membutuhkan Node.js 20+ dan npm.","Uses Baileys and a Linked Devices session through QR. Does not use the Meta Cloud API. Requires Node.js 20+ and npm."],
    ["Paket bridge belum dipasang.","Bridge package is not installed."],
    ["Pasang dependensi bridge","Install bridge dependencies"],
    ["Hubungkan WhatsApp","Connect WhatsApp"],
    ["Logout & hapus sesi","Log out & remove session"],
    ["QR pairing WhatsApp","WhatsApp pairing QR"],
    ["WhatsApp → Perangkat tertaut → Tautkan perangkat, lalu pindai QR ini.","WhatsApp → Linked devices → Link a device, then scan this QR."],
    ["Baileys adalah implementasi WhatsApp Web tidak resmi. WhatsApp dapat memutus sesi atau membatasi akun. Gunakan akun sendiri, jangan untuk spam atau pesan massal.","Baileys is an unofficial WhatsApp Web implementation. WhatsApp may disconnect the session or restrict the account. Use your own account; do not send spam or bulk messages."],
    ["Permintaan pairing","Pairing requests"],
    ["0 menunggu","0 pending"],
    ["Belum ada permintaan pairing.","No pairing requests yet."],
    ["Chat yang diizinkan","Allowed chats"],
    ["0 chat","0 chats"],
    ["Belum ada chat yang dipasangkan.","No chats are paired yet."],
    ["Chat baru tidak dapat memakai AI sampai pairing disetujui di dashboard. Riwayat disimpan per chat di server. Proposal instalasi aplikasi dari bot tetap memerlukan persetujuan melalui dashboard.","New chats cannot use AI until pairing is approved in the dashboard. Chat history is stored per chat on the server. App installation proposals from bots still require dashboard approval."],
    ["Belum dikonfigurasi","Not configured"],
    ["Terhubung","Connected"],
    ["Menghubungkan","Connecting"],
    ["Terputus","Disconnected"],
    ["Belum disiapkan","Not set up"],
    ["Menunggu pemindaian QR","Waiting for QR scan"],
    ["Memulai bridge…","Starting bridge…"],
    ["Menghubungkan ulang","Reconnecting"],
    ["Node.js 20+ diperlukan","Node.js 20+ required"],
    ["Dependensi belum dipasang","Dependencies not installed"],
    ["Sesi keluar","Logged out"],
    ["Kesalahan bridge","Bridge error"],
    ["Dependensi terpasang","Dependencies installed"],
    ["Memasang dependensi…","Installing dependencies…"],
    ["Tolak","Reject"],
    ["Setujui","Approve"],
    ["Cabut","Revoke"],
    ["Terminal & deployment access","Terminal & deployment access"],
    ["Approval required","Persetujuan diperlukan"],
    ["AI Agent dapat menyiapkan command shell untuk deploy repository, install dependency, build, dan maintenance. Setiap command ditampilkan lengkap di percakapan dan tidak dijalankan sebelum kamu menyetujuinya.","The AI Agent can prepare shell commands to deploy repositories, install dependencies, build, and perform maintenance. Every command is shown in full in the conversation and is not executed until you approve it."],
    ["Command berjalan dengan permission OS milik service NexthiraHome. Pada instalasi systemd, service berjalan sebagai root. Periksa command dan direktori kerjanya sebelum menyetujui.","Commands run with the OS permissions of the NexthiraHome service. On systemd installations, the service runs as root. Review the command and working directory before approving."],
    ["Memories and skills are stored locally with restricted file permissions. Credentials and secret-like values are rejected as memories. Skill text remains non-executable.","Memories and skills are stored locally with restricted file permissions. Credentials and secret-like values are rejected as memories. Skill text remains non-executable."],
    ["Permintaan eksekusi shell","Shell execution request"],
    ["Menunggu persetujuan","Awaiting approval"],
    ["COMMAND","COMMAND"],
    ["Working directory","Working directory"],
    ["Timeout","Timeout"],
    ["seconds","seconds"],
    ["Command akan berjalan dengan permission OS milik service NexthiraHome. Pada instalasi systemd, service berjalan sebagai root. Periksa command sebelum menyetujui.","The command runs with the OS permissions of the NexthiraHome service. On systemd installations, the service runs as root. Review it before approving."],
    ["Tolak","Reject"],
    ["Setujui & jalankan command","Approve & run command"],
    ["Persetujuan berlaku untuk command ini saja. Proposal kedaluwarsa dalam 15 menit.","Approval applies only to this command. The proposal expires after 15 minutes."],
    ["Jalankan command berikut dengan permission OS service NexthiraHome? Pada instalasi systemd, ini berarti root.","Run this command with the OS permissions of the NexthiraHome service? On systemd installations, this means root."],
    ["Direktori","Directory"],
    ["Menjalankan…","Running…"],
    ["Eksekusi shell:","Shell execution:"],
    ["Selesai","Completed"],
    ["Gagal","Failed"],
    ["detik","seconds"],
    ["Tidak ada output.","No output."],
    ["Command melewati batas waktu.","Command timed out."],
    ["Permintaan eksekusi shell ditolak. Tidak ada command yang dijalankan.","Shell execution request rejected. No command was run."],
    ["Command selesai.","Command completed."],
    ["Command gagal; periksa output.","Command failed; check the output."],

    ["Aktifkan bot","Enable bot"],
    ["Bot Telegram khusus untuk status server dan notifikasi alert. Konfigurasinya terpisah dari AI Agent.","A dedicated Telegram bot for server status and alert notifications. Its configuration is separate from the AI Agent."],
    ["Token belum disimpan.","No token saved."],
    ["Nonaktifkan bot","Disable bot"],
    ["Mengaktifkan bot","Enable bot"],
    ["Token bot Telegram","Telegram bot token"],
    ["Koneksi bot Telegram","Telegram bot connection"],
    ["Masukkan token dari BotFather untuk bot monitoring yang khusus. Ini bukan token Telegram pada halaman Asisten AI.","Enter the BotFather token for the dedicated monitoring bot. This is not the Telegram token on the AI Assistant page."],
    ["Token bot Monitoring Bot","Monitoring Bot token"],
    ["Simpan & hubungkan","Save & connect"],
    ["Token tidak pernah dikirim kembali ke browser.","The token is never returned to the browser."],
    ["Token tersimpan aman di server; token tidak ditampilkan kembali.","Token is stored securely on the server and is never shown again."],
    ["Pengaturan notifikasi","Notification settings"],
    ["Pilih alert yang dikirim bot. Ambang batas angka tetap mengikuti pengaturan pada bagian Batas peringatan di halaman ini.","Choose which alerts the bot sends. Numeric thresholds follow the Alert thresholds section on this page."],
    ["CPU","CPU"],["Pemakaian prosesor","Processor usage"],
    ["RAM","RAM"],["Penggunaan memori","Memory usage"],
    ["Disk","Disk"],["Ruang penyimpanan","Storage space"],
    ["Suhu","Temperature"],["Temperatur perangkat","Device temperature"],
    ["Kirim notifikasi pemulihan","Send recovery notifications"],
    ["Beri tahu saat metrik kembali normal","Notify when a metric returns to normal"],
    ["Quiet hours / jam senyap","Quiet hours"],
    ["Menunda pengiriman alert pada jam tertentu","Pause alert delivery during selected hours"],
    ["Mulai","Start"],["Selesai","End"],
    ["Jam senyap mengikuti zona waktu lokal server NexthiraHome.","Quiet hours use the NexthiraHome server's local time zone."],
    ["Pengaturan belum diubah.","No unsaved changes."],
    ["Pengaturan tersimpan.","Settings saved."],
    ["Ada perubahan yang belum disimpan.","There are unsaved changes."],
    ["Simpan pengaturan bot","Save bot settings"],
    ["Kirim pesan uji","Send test message"],
    ["Pastikan token dan pengiriman pesan Telegram sudah berfungsi.","Verify that the token and Telegram message delivery are working."],
    ["Pilih chat yang disetujui","Choose an approved chat"],
    ["Kirim tes Telegram","Send Telegram test"],
    ["Permintaan pairing","Pairing requests"],
    ["0 menunggu","0 pending"],
    ["Belum ada permintaan pairing.","No pairing requests yet."],
    ["Chat yang diizinkan","Allowed chats"],
    ["0 chat","0 chats"],
    ["Belum ada chat yang dipasangkan.","No chats are paired yet."],
    ["Alert aktif","Alerts on"],
    ["Aktifkan alert","Enable alerts"],
    ["Cabut","Revoke"],
    ["Bot ini tidak menggunakan token, chat, atau sesi AI Agent. Chat harus disetujui sebelum menerima data server. Perintah Telegram tetap bersifat read-only.","This bot does not use the AI Agent token, chats, or sessions. A chat must be approved before receiving server data. Telegram commands remain read-only."],
    ["Belum dikonfigurasi","Not configured"],
    ["Terhubung","Connected"],
    ["Menghubungkan","Connecting"],
    ["Nonaktif","Disabled"],
    ["chat disetujui","approved chats"],
    ["langganan alert","alert subscriptions"],
    ["menunggu","pending"],
    ["chat","chats"],
    ["Kode","Code"],
    ["Tolak","Reject"],
    ["Setujui","Approve"],
    ["Akses chat dicabut.","Chat access revoked."],
    ["Notifikasi alert chat diaktifkan.","Chat alert notifications enabled."],
    ["Notifikasi alert chat dinonaktifkan.","Chat alert notifications disabled."],
    ["Pesan uji Monitoring Bot berhasil dikirim ke Telegram.","Monitoring Bot test message was sent to Telegram."],
    ["Pengaturan Monitoring Bot disimpan.","Monitoring Bot settings saved."],
    ["Jam mulai dan selesai tidak boleh sama.","Quiet hours start and end must be different."]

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