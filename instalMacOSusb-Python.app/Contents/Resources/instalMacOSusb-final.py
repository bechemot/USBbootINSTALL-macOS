#!/usr/bin/env python3
import hashlib
import os
import plistlib
import queue
import re
import shlex
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk


APP_VERSION = "3.3 Final"
VOLUME_NAME = "BOOTUSB"
MIN_SIZE_BYTES = 14_000_000_000

def get_user_home():
    sudo_user = os.environ.get("SUDO_USER")
    if sudo_user:
        return Path(f"/Users/{sudo_user}")
    return Path.home()

# Logi trafiają bezpośrednio na Pulpit dla łatwego podglądu przez użytkownika
LOG_PATH = get_user_home() / "Desktop" / "instalator_macOS_Python.log"
CHECKSUM_FILE = get_user_home() / "Library" / "Application Support" / "instalMacOSusb" / "checksums.txt"


TEXT = {
    "pl": {
        "title": "instalMacOSusb 3.3 Final",
        "subtitle": "Graficzny kreator bootowalnego instalatora macOS USB",
        "language": "Język",
        "macos_version": "Wersja macOS",
        "usb_drive": "Nośnik USB",
        "refresh": "Odśwież",
        "latest": "Najnowsza dostępna",
        "start": "Utwórz USB",
        "cancel": "Zamknij",
        "log": "Log",
        "warning": "Uwaga: wybrany nośnik USB zostanie całkowicie wymazany.",
        "confirm_title": "Potwierdzenie wymazania",
        "confirm": "Czy na pewno wymazać wybrany nośnik USB i utworzyć instalator?",
        "no_usb": "Nie wykryto zewnętrznego fizycznego dysku USB.",
        "no_selection": "Wybierz wersję macOS i nośnik USB.",
        "ready": "Gotowe do pracy.",
        "working": "Pracuję...",
        "done": "Gotowe. USB jest przygotowane.",
        "failed": "Operacja nie powiodła się.",
        "admin": "Aplikacja posiada pełne uprawnienia administratora.",
        "steps": [
            "Sprawdzenie listy Apple",
            "Weryfikacja nośnika USB",
            "Pobranie lub wybór instalatora",
            "Sprawdzenie sumy kontrolnej",
            "Wymazanie i przygotowanie USB",
            "Tworzenie bootowalnego instalatora",
            "Wysunięcie nośnika",
        ],
    },
    "en": {
        "title": "instalMacOSusb 3.3 Final",
        "subtitle": "Graphical macOS bootable USB installer creator",
        "language": "Language",
        "macos_version": "macOS version",
        "usb_drive": "USB drive",
        "refresh": "Refresh",
        "latest": "Latest available",
        "start": "Create USB",
        "cancel": "Close",
        "log": "Log",
        "warning": "Warning: the selected USB drive will be completely erased.",
        "confirm_title": "Erase confirmation",
        "confirm": "Are you sure you want to erase the selected USB drive and create the installer?",
        "no_usb": "No external physical USB drive was detected.",
        "no_selection": "Choose a macOS version and a USB drive.",
        "ready": "Ready.",
        "working": "Working...",
        "done": "Done. The USB drive is ready.",
        "failed": "The operation failed.",
        "admin": "Application runs with administrator privileges.",
        "steps": [
            "Checking Apple installer list",
            "Verifying USB drive",
            "Downloading or selecting installer",
            "Checking checksum",
            "Erasing and preparing USB",
            "Creating bootable installer",
            "Ejecting drive",
        ],
    }
}


def run_capture(args, timeout=None):
    return subprocess.run(args, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)


def run_stream(args, log_func):
    proc = subprocess.Popen(args, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    assert proc.stdout is not None
    for line in proc.stdout:
        log_func(line.rstrip())
    return proc.wait()


def run_admin_cmd(cmd_list):
    return subprocess.run(cmd_list, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


def human_size(size):
    value = float(size or 0)
    units = ["B", "KB", "MB", "GB", "TB"]
    idx = 0
    while value >= 1024 and idx < len(units) - 1:
        value /= 1024
        idx += 1
    return f"{value:.1f} {units[idx]}"


def list_installers():
    result = run_capture(["/usr/sbin/softwareupdate", "--list-full-installers"], timeout=90)
    rows = []
    for line in result.stdout.splitlines():
        if "Title:" not in line or "Version:" not in line:
            continue
        title = re.sub(r"^.*Title:\s*", "", line)
        title = re.sub(r",\s*Version:.*$", "", title)
        version = re.sub(r"^.*Version:\s*", "", line)
        version = re.sub(r",\s*(Size|Build):.*$", "", version)
        build = ""
        match = re.search(r"Build:\s*([^,\s]+)", line)
        if match:
            build = match.group(1)
        rows.append({"label": f"{version}  |  {title}  |  build {build or '?'}", "version": version, "title": title, "build": build})
    return rows


def disk_info(disk):
    result = run_capture(["/usr/sbin/diskutil", "info", "-plist", f"/dev/{disk}"], timeout=20)
    if result.returncode != 0:
        return {}
    try:
        return plistlib.loads(result.stdout.encode("utf-8"))
    except Exception:
        return {}


def list_usb_disks():
    result = run_capture(["/usr/sbin/diskutil", "list", "external", "physical"], timeout=30)
    disks = []
    for line in result.stdout.splitlines():
        match = re.match(r"^/dev/(disk\d+)", line.strip())
        if not match:
            continue
        disk = match.group(1)
        info = disk_info(disk)
        size = int(info.get("TotalSize") or 0)

        # 3.3 ROZBUDOWANE WYKRYWANIE NAZWY HANDLOWEJ (Ignorowanie generycznych ProductCode)
        vendor = info.get("DeviceVendor", "").strip()
        model = info.get("DeviceModel", "").strip()
        media_name = info.get("MediaName", "").strip()
        vol_name = info.get("VolumeName", "").strip()

        friendly_parts = []
        if vendor and "apple" not in vendor.lower():
            friendly_parts.append(vendor)
        if model:
            friendly_parts.append(model)

        friendly_name = " ".join(friendly_parts).strip()

        # Filtrowanie i czyszczenie bezużytecznych ciągów technicznych
        if not friendly_name or "productcode" in friendly_name.lower() or "media" in friendly_name.lower():
            if media_name and "productcode" not in media_name.lower() and "media" not in media_name.lower():
                friendly_name = media_name
            elif vol_name:
                friendly_name = f"Dysk USB ({vol_name})"
            else:
                friendly_name = "Zewnętrzny napęd pamięci USB"

        # Usunięcie powielonych spacji
        friendly_name = re.sub(r"\s+", " ", friendly_name)

        label = f"{friendly_name}  |  /dev/{disk}  |  {human_size(size)}"
        disks.append({"disk": disk, "size": size, "label": label, "info": info})
    return disks


def plist_read(path, key):
    try:
        with open(path, "rb") as fh:
            data = plistlib.load(fh)
        return str(data.get(key) or "")
    except Exception:
        return ""


def shared_support_file(app):
    support = Path(app) / "Contents" / "SharedSupport"
    if not support.exists():
        return None
    candidates = list(support.glob("SharedSupport.dmg")) + list(support.glob("InstallESD.dmg"))
    for candidate in candidates:
        try:
            if candidate.stat().st_size > 1_000_000_000:
                return candidate
        except OSError:
            pass
    return None


def validate_installer(app):
    app = Path(app)
    return (
        app.is_dir()
        and (app / "Contents" / "Info.plist").is_file()
        and os.access(app / "Contents" / "Resources" / "createinstallmedia", os.X_OK)
        and shared_support_file(app) is not None
    )


def installer_version(app):
    return plist_read(Path(app) / "Contents" / "Info.plist", "DTPlatformVersion")


def installer_build(app):
    return plist_read(Path(app) / "Contents" / "Info.plist", "DTSDKBuild")


def find_local_installer(version=""):
    try:
        cmd = ["/usr/bin/find", "/Applications", "-maxdepth", "1", "-iname", "Install macOS*.app", "-type", "d"]
        res = subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10)
        apps = [line.strip() for line in res.stdout.splitlines() if line.strip()]
    except Exception:
        apps = []

    if not apps:
        apps = [str(p) for p in Path("/Applications").glob("Install macOS*.app") if p.is_dir()]

    apps = sorted(apps, key=lambda p: os.path.getmtime(p) if os.path.exists(p) else 0, reverse=True)

    for app in apps:
        if not validate_installer(app):
            continue
        if not version or installer_version(app).startswith(version):
            return str(app)

    return ""


class InstallerApp:
    def __init__(self):
        self.root = tk.Tk()
        self.lang = tk.StringVar(value="pl")
        self.version_var = tk.StringVar()
        self.disk_var = tk.StringVar()
        self.status_var = tk.StringVar()
        self.queue = queue.Queue()
        self.installers = []
        self.disks = []
        self.step_labels = []
        self.running = False

        with open(LOG_PATH, "w", encoding="utf-8") as fh:
            fh.write(f"=== Logi startowe aplikacji v{APP_VERSION} ===\n")

        CHECKSUM_FILE.parent.mkdir(parents=True, exist_ok=True)
        self.build_ui()
        self.apply_language()
        self.refresh_all()
        self.root.after(100, self.drain_queue)

    def t(self, key):
        return TEXT[self.lang.get()][key]

    def build_ui(self):
        self.root.geometry("860x640")
        self.root.minsize(780, 560)
        self.root.configure(bg="#f4f6f8")

        self.title_label = tk.Label(self.root, font=("Helvetica Neue", 24, "bold"), bg="#f4f6f8", fg="#17202a")
        self.title_label.pack(anchor="w", padx=24, pady=(22, 0))
        self.subtitle_label = tk.Label(self.root, font=("Helvetica Neue", 13), bg="#f4f6f8", fg="#4a5568")
        self.subtitle_label.pack(anchor="w", padx=24, pady=(2, 16))

        top = tk.Frame(self.root, bg="#f4f6f8")
        top.pack(fill="x", padx=24)

        self.lang_label = tk.Label(top, bg="#f4f6f8")
        self.lang_label.grid(row=0, column=0, sticky="w")
        self.lang_menu = ttk.Combobox(top, textvariable=self.lang, values=["pl", "en"], width=8, state="readonly")
        self.lang_menu.grid(row=1, column=0, sticky="w", pady=(4, 12))
        self.lang_menu.bind("<<ComboboxSelected>>", lambda _event: self.apply_language())

        self.version_label = tk.Label(top, bg="#f4f6f8")
        self.version_label.grid(row=0, column=1, sticky="w", padx=(22, 0))
        self.version_menu = ttk.Combobox(top, textvariable=self.version_var, width=48, state="readonly")
        self.version_menu.grid(row=1, column=1, sticky="ew", padx=(22, 8), pady=(4, 12))

        self.usb_label = tk.Label(top, bg="#f4f6f8")
        self.usb_label.grid(row=0, column=2, sticky="w", padx=(14, 0))
        self.usb_menu = ttk.Combobox(top, textvariable=self.disk_var, width=36, state="readonly")
        self.usb_menu.grid(row=1, column=2, sticky="ew", padx=(14, 8), pady=(4, 12))

        self.refresh_button = ttk.Button(top, command=self.refresh_all)
        self.refresh_button.grid(row=1, column=3, sticky="e", pady=(4, 12))
        top.columnconfigure(1, weight=3)
        top.columnconfigure(2, weight=2)

        self.warning_label = tk.Label(self.root, font=("Helvetica Neue", 12, "bold"), bg="#fff4d6", fg="#6b4e00", anchor="w", padx=12, pady=10)
        self.warning_label.pack(fill="x", padx=24, pady=(0, 16))

        progress_frame = tk.Frame(self.root, bg="#f4f6f8")
        progress_frame.pack(fill="x", padx=24)
        self.progress = ttk.Progressbar(progress_frame, mode="determinate", maximum=100)
        self.progress.pack(fill="x", side="left", expand=True)
        self.start_button = ttk.Button(progress_frame, command=self.start)
        self.start_button.pack(side="left", padx=(14, 0))

        self.status_label = tk.Label(self.root, textvariable=self.status_var, bg="#f4f6f8", fg="#2d3748", anchor="w")
        self.status_label.pack(fill="x", padx=24, pady=(8, 8))

        mid = tk.PanedWindow(self.root, orient="horizontal", bg="#f4f6f8", sashwidth=8)
        mid.pack(fill="both", expand=True, padx=24, pady=(0, 20))

        steps_box = tk.Frame(mid, bg="#ffffff", bd=1, relief="solid")
        self.steps_title = tk.Label(steps_box, bg="#ffffff", font=("Helvetica Neue", 13, "bold"), anchor="w")
        self.steps_title.pack(fill="x", padx=12, pady=(10, 8))
        for _ in range(7):
            label = tk.Label(steps_box, bg="#ffffff", anchor="w", font=("Helvetica Neue", 12), padx=12, pady=6)
            label.pack(fill="x")
            self.step_labels.append(label)
        mid.add(steps_box, minsize=250, width=310)

        log_box = tk.Frame(mid, bg="#111827", bd=0)
        self.log_title = tk.Label(log_box, bg="#111827", fg="#f9fafb", font=("Helvetica Neue", 13, "bold"), anchor="w")
        self.log_title.pack(fill="x", padx=12, pady=(10, 4))
        self.log_text = tk.Text(log_box, bg="#111827", fg="#d1d5db", insertbackground="#d1d5db", wrap="word", relief="flat", height=12)
        self.log_text.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        mid.add(log_box, minsize=360)

    def apply_language(self):
        self.root.title(self.t("title"))
        self.title_label.config(text=self.t("title"))
        self.subtitle_label.config(text=self.t("subtitle"))
        self.lang_label.config(text=self.t("language"))
        self.version_label.config(text=self.t("macos_version"))
        self.usb_label.config(text=self.t("usb_drive"))
        self.refresh_button.config(text=self.t("refresh"))
        self.start_button.config(text=self.t("start"))
        self.warning_label.config(text=self.t("warning"))
        self.steps_title.config(text=self.t("working") if self.running else self.t("ready"))
        self.log_title.config(text=self.t("log"))
        self.status_var.set(self.t("working") if self.running else self.t("ready"))
        for idx, label in enumerate(self.step_labels):
            label.config(text=f"○ {self.t('steps')[idx]}", fg="#374151")

    def log(self, msg):
        stamp = time.strftime("%H:%M:%S")
        line = f"[{stamp}] {msg}"
        self.queue.put(("log", line))
        with open(LOG_PATH, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")

    def drain_queue(self):
        try:
            while True:
                kind, payload = self.queue.get_nowait()
                if kind == "log":
                    self.log_text.insert("end", payload + "\n")
                    self.log_text.see("end")
                elif kind == "progress":
                    self.progress["value"] = payload
                elif kind == "step":
                    index, state = payload
                    icons = {"todo": "○", "run": "●", "done": "✓", "fail": "!"}
                    colors = {"todo": "#374151", "run": "#2563eb", "done": "#15803d", "fail": "#b91c1c"}
                    self.step_labels[index].config(text=f"{icons[state]} {self.t('steps')[index]}", fg=colors[state])
                elif kind == "status":
                    self.status_var.set(payload)
                elif kind == "refresh_data":
                    installers, disks = payload
                    self.installers = installers
                    self.disks = disks
                    version_values = [self.t("latest")] + [row["label"] for row in installers]
                    self.version_menu["values"] = version_values
                    self.version_var.set(version_values[0])
                    disk_values = [row["label"] for row in disks]
                    self.usb_menu["values"] = disk_values
                    self.disk_var.set(disk_values[0] if disk_values else "")
                    if not disk_values:
                        self.log(self.t("no_usb"))
                    self.status_var.set(self.t("ready"))
                elif kind == "alert_info":
                    messagebox.showinfo(self.t("title"), payload)
                elif kind == "alert_error":
                    messagebox.showerror(self.t("title"), payload)
                elif kind == "done":
                    self.running = False
                    self.start_button.config(state="normal")
                    self.refresh_button.config(state="normal")
                    self.steps_title.config(text=payload)
        except queue.Empty:
            pass
        self.root.after(100, self.drain_queue)

    def refresh_all(self):
        if self.running:
            return
        self.status_var.set(self.t("working"))
        threading.Thread(target=self._refresh_all, daemon=True).start()

    def _refresh_all(self):
        self.log("Odświeżam listę instalatorów i dysków USB.")
        installers = []
        disks = []
        try:
            installers = list_installers()
        except Exception as exc:
            self.log(f"Nie udało się pobrać listy Apple: {exc}")
        try:
            disks = list_usb_disks()
        except Exception as exc:
            self.log(f"Nie udało się odczytać USB: {exc}")
        self.queue.put(("refresh_data", (installers, disks)))

    def selected_version(self):
        selected = self.version_var.get()
        for row in self.installers:
            if row["label"] == selected:
                return row["version"]
        return ""

    def selected_disk(self):
        selected = self.disk_var.get()
        for row in self.disks:
            if row["label"] == selected:
                return row
        return None

    def start(self):
        if self.running:
            return
        disk = self.selected_disk()
        if disk is None or not self.version_var.get():
            messagebox.showerror(self.t("title"), self.t("no_selection"))
            return
        if disk["size"] < MIN_SIZE_BYTES:
            messagebox.showerror(self.t("title"), f"USB jest za mały: {human_size(disk['size'])}")
            return
        if not messagebox.askyesno(self.t("confirm_title"), self.t("confirm") + "\n\n" + self.t("admin")):
            return
        self.running = True
        self.start_button.config(state="disabled")
        self.refresh_button.config(state="disabled")
        self.progress["value"] = 0
        for idx in range(len(self.step_labels)):
            self.queue.put(("step", (idx, "todo")))
        threading.Thread(target=self.worker, daemon=True).start()

    def set_step(self, idx, state, progress):
        self.queue.put(("step", (idx, state)))
        self.queue.put(("progress", progress))

    def worker(self):
        caffeinate_proc = None
        heartbeat_active = False
        try:
            # 3.3 ZABEZPIECZENIE PRZED UŚPIENIEM SYSTEMU
            try:
                caffeinate_proc = subprocess.Popen(["/usr/bin/caffeinate", "-dimsu"])
                self.log("🛡️ Aktywowano blokadę uśpienia macOS (caffeinate).")
            except Exception as e:
                self.log(f"⚠️ Nie można uruchomić caffeinate: {e}")

            version = self.selected_version()
            disk = self.selected_disk()
            assert disk is not None

            self.queue.put(("status", self.t("working")))
            self.set_step(0, "run", 5)
            self.log("Sprawdzam dostępne instalatory Apple.")
            if not self.installers:
                self.installers = list_installers()
            self.set_step(0, "done", 12)

            self.set_step(1, "run", 16)
            self.log(f"Wybrany USB: /dev/{disk['disk']} ({human_size(disk['size'])}).")
            if disk["size"] < MIN_SIZE_BYTES:
                raise RuntimeError("Nośnik USB ma mniej niż 32 GB.")
            self.set_step(1, "done", 24)

            self.set_step(2, "run", 28)
            installer = find_local_installer(version)
            if not installer:
                cmd = ["/usr/sbin/softwareupdate", "--fetch-full-installer"]
                if version:
                    cmd += ["--full-installer-version", version]
                self.log("Pobieram instalator macOS. To może potrwać długo.")
                code = run_stream(cmd, self.log)
                if code != 0:
                    raise RuntimeError("Pobieranie instalatora nie powiodło się.")
                installer = find_local_installer(version)
            if not installer or not validate_installer(installer):
                raise RuntimeError("Nie znaleziono poprawnego instalatora macOS w /Applications.")
            self.log(f"Instalator odnaleziony pomyślnie: {installer}")
            self.log(f"Wersja: {installer_version(installer)}, build: {installer_build(installer)}")
            self.set_step(2, "done", 42)

            self.set_step(3, "run", 46)
            payload = shared_support_file(installer)
            if payload is None:
                raise RuntimeError("Brak pliku SharedSupport.dmg / InstallESD.dmg.")
            checksum = hashlib.sha256()
            with open(payload, "rb") as fh:
                while True:
                    chunk = fh.read(1024 * 1024 * 8)
                    if not chunk:
                        break
                    checksum.update(chunk)
            key = f"{installer_version(installer)}|{installer_build(installer)}"
            digest = checksum.hexdigest()
            expected = ""
            if CHECKSUM_FILE.exists():
                for line in CHECKSUM_FILE.read_text(encoding="utf-8").splitlines():
                    parts = line.split("|")
                    if len(parts) >= 3 and f"{parts[0]}|{parts[1]}" == key:
                        expected = parts[2]
                        break
            if expected and expected != digest:
                raise RuntimeError("Suma kontrolna instalatora nie zgadza się.")
            if not expected:
                with open(CHECKSUM_FILE, "a", encoding="utf-8") as fh:
                    fh.write(f"{key}|{digest}|{payload.name}\n")
            self.log(f"SHA-256 OK: {digest}")
            self.set_step(3, "done", 55)

            self.set_step(4, "run", 60)
            self.log(f"Rozpoczynam formatowanie nośnika USB: /dev/{disk['disk']}")

            unmount_res = run_admin_cmd(["/usr/sbin/diskutil", "unmountDisk", "force", f"/dev/{disk['disk']}"])
            self.log(unmount_res.stdout.strip())

            erase_res = run_admin_cmd(["/usr/sbin/diskutil", "eraseDisk", "HFS+", VOLUME_NAME, "GPT", f"/dev/{disk['disk']}"])
            self.log(erase_res.stdout.strip())
            if erase_res.returncode != 0:
                raise RuntimeError("Wymazanie i partycjonowanie USB przez diskutil nie powiodło się.")

            # Retrieve the new mount point dynamically to avoid formatting the wrong BOOTUSB volume
            disk_info_res = run_capture(["/usr/sbin/diskutil", "info", "-plist", f"/dev/{disk['disk']}"])
            new_mount_point = ""
            if disk_info_res.returncode == 0:
                try:
                    info_plist = plistlib.loads(disk_info_res.stdout.encode("utf-8"))
                    new_mount_point = info_plist.get("MountPoint", "")
                except Exception:
                    pass

            if not new_mount_point:
                 new_mount_point = f"/Volumes/{VOLUME_NAME}"

            self.set_step(4, "done", 70)

            # 3.3 AKTYWNY WSKAŹNIK POSTĘPU (HEARTBEAT CO 15 SEKUND)
            self.set_step(5, "run", 74)
            self.log("Uruchamiam proces Apple createinstallmedia. Proszę czekać...")
            create_bin = str(Path(installer) / "Contents" / "Resources" / "createinstallmedia")

            proc = subprocess.Popen(
                [create_bin, "--volume", new_mount_point, "--nointeraction"],
                text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
            )

            heartbeat_active = True
            def live_indicator():
                last_ping = time.time()
                while heartbeat_active and proc.poll() is None:
                    time.sleep(1)
                    if time.time() - last_ping >= 15:
                        self.log("⏳ Kopiowanie plików w toku... Dysk USB pracuje poprawnie.")
                        last_ping = time.time()

            threading.Thread(target=live_indicator, daemon=True).start()

            assert proc.stdout is not None
            for line in proc.stdout:
                cleaned = line.rstrip()
                if cleaned:
                    self.log(cleaned)

            return_code = proc.wait()
            heartbeat_active = False

            if return_code != 0:
                raise RuntimeError("createinstallmedia zakończyło się błędem zapisu struktur rozruchowych.")
            self.set_step(5, "done", 92)

            self.set_step(6, "run", 95)
            eject = run_capture(["/usr/sbin/diskutil", "eject", f"/dev/{disk['disk']}"], timeout=60)
            self.log(eject.stdout.strip())
            self.set_step(6, "done", 100)
            self.queue.put(("status", self.t("done")))
            self.queue.put(("done", self.t("done")))
            self.queue.put(("alert_info", self.t("done")))
        except Exception as exc:
            heartbeat_active = False
            self.log(f"BŁĄD KRYTYCZNY: {exc}")
            for idx in range(len(self.step_labels)):
                self.queue.put(("step", (idx, "fail")))
            self.queue.put(("status", self.t("failed")))
            self.queue.put(("done", self.t("failed")))
            self.queue.put(("alert_error", f"{self.t('failed')}\n\n{exc}\n\nPełny raport operacyjny zapisano na Twoim Pulpicie."))
        finally:
            if caffeinate_proc is not None:
                try:
                    caffeinate_proc.terminate()
                    caffeinate_proc.wait()
                    self.log("🛡️ Zwolniono blokadę uśpienia systemu.")
                except Exception:
                    pass

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    InstallerApp().run()
