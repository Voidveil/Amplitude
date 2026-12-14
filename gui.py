import json
from math import exp, sin
from time import monotonic
import os
from queue import Empty, SimpleQueue
import sys
import subprocess
import threading
import webbrowser
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog

BOT_DIR = os.path.dirname(os.path.abspath(__file__))
BOT_SCRIPT = os.path.join(BOT_DIR, "bot.py")
ENV_PATH = os.path.join(BOT_DIR, ".env")
PROFILES_PATH = os.path.join(BOT_DIR, "profiles.json")

DISCORD_DEV_URL = "https://discord.com/developers/applications"
SPOTIFY_DEV_URL = "https://developer.spotify.com/dashboard"

SETTING_KEYS = [
    "DISCORD_TOKEN",
    "SPOTIFY_CLIENT_ID",
    "SPOTIFY_CLIENT_SECRET",
    "ALLOWED_CHANNEL_ID",
]


def empty_settings() -> dict[str, str]:
    return {
        "DISCORD_TOKEN": "",
        "SPOTIFY_CLIENT_ID": "",
        "SPOTIFY_CLIENT_SECRET": "",
        "ALLOWED_CHANNEL_ID": "1582069325261705368",
    }


def load_env_dict() -> dict[str, str]:
    data = empty_settings()
    if os.path.exists(ENV_PATH):
        with open(ENV_PATH, "r", encoding="utf-8-sig") as f:
            for raw in f:
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                data[k.strip()] = v.strip()
    return data


def save_env_dict(values: dict[str, str]) -> None:
    existing_lines = []
    seen = set()
    if os.path.exists(ENV_PATH):
        with open(ENV_PATH, "r", encoding="utf-8-sig") as f:
            for raw in f:
                line = raw.rstrip("\r\n")
                if "=" in line and not line.lstrip().startswith("#"):
                    k = line.split("=", 1)[0].strip()
                    if k in values:
                        existing_lines.append(f"{k}={values[k].strip()}")
                        seen.add(k)
                        continue
                existing_lines.append(line)

    for k, v in values.items():
        if k not in seen:
            existing_lines.append(f"{k}={v.strip()}")

    with open(ENV_PATH, "w", encoding="utf-8") as f:
        f.write("\n".join(existing_lines).strip() + "\n")


def load_profiles_store() -> dict:
    if os.path.exists(PROFILES_PATH):
        try:
            with open(PROFILES_PATH, "r", encoding="utf-8") as f:
                store = json.load(f)
            if isinstance(store, dict) and isinstance(store.get("profiles"), dict) and store["profiles"]:
                active = store.get("active")
                if active not in store["profiles"]:
                    active = next(iter(store["profiles"].keys()))
                return {"active": active, "profiles": store["profiles"]}
        except Exception:
            pass

    initial = load_env_dict()
    return {
        "active": "Default",
        "profiles": {
            "Default": initial,
        },
    }


def save_profiles_store(store: dict) -> None:
    with open(PROFILES_PATH, "w", encoding="utf-8") as f:
        json.dump(store, f, indent=2)


class AmplitudeGUI:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Amplitude")
        self.root.geometry("780x260")
        self.root.minsize(700, 240)
        self.root.configure(bg="#060e0a")

        self.process: subprocess.Popen | None = None
        self.events = SimpleQueue()
        self.tray = None
        self.tray_pending = False
        self.restart_pending = False
        self.exiting = False
        self.connection_state = "offline"
        self.signal_job = None
        self.show_secrets = tk.BooleanVar(value=False)
        self.store = load_profiles_store()
        self.current_profile = self.store["active"]

        self._build_styles()
        self._build_ui()
        self.root.after_idle(self._fit_panels)
        self._refresh_profile_combo(select_name=self.current_profile)
        self._load_profile_into_fields(self.current_profile, sync_env=True)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.bind("<Unmap>", self._on_minimized)
        self.root.bind("<Map>", self._on_restored)
        self.root.after(80, self._poll_events)

    def _build_styles(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TFrame", background="#060e0a")
        style.configure("Card.TFrame", background="#0d1a12")
        style.configure("TLabel", background="#0d1a12", foreground="#c4e8cd", font=("Consolas", 10))
        style.configure("TCombobox", foreground="#e1ffe7", selectforeground="#e1ffe7",
                        arrowsize=14, arrowcolor="#e1ffe7", bordercolor="#376847",
                        background="#14291b", lightcolor="#376847", darkcolor="#376847")
        style.map("TCombobox", fieldbackground=[("readonly", "#060e0a")],
                  selectbackground=[("readonly", "#060e0a")],
                  foreground=[("readonly", "#e1ffe7")])
        style.configure("TCheckbutton", background="#0d1a12", foreground="#92b79b",
                        indicatorbackground="#14291b", font=("Consolas", 10))
        style.map("TCheckbutton", background=[("active", "#0d1a12")])
        style.configure("TEntry", fieldbackground="#07120a", foreground="#e1ffe7",
                        insertcolor="#e1ffe7", bordercolor="#376847", lightcolor="#376847",
                        darkcolor="#376847", padding=4)
        style.configure("Vertical.TScrollbar", background="#376847", troughcolor="#040b06",
                        arrowcolor="#92b79b", bordercolor="#040b06", lightcolor="#376847",
                        darkcolor="#376847")

    def _chassis(self, parent, *, accent=False):
        panel = tk.Frame(parent, bg="#060e0a", padx=8, pady=7)
        surface = tk.Canvas(panel, bg="#060e0a", highlightthickness=0)
        surface.place(relwidth=1, relheight=1, bordermode="outside")

        def draw(event):
            w, h = event.width - 1, event.height - 1
            cut = 12
            if min(w, h) < 2 * cut:
                return
            surface.delete("chassis")
            edge = "#6ac486" if accent else "#335d3e"
            surface.create_polygon(cut, 1, w, 1, w, h - cut, w - cut, h,
                                   1, h, 1, cut, fill="#0d1a12", outline=edge,
                                   tags="chassis")
            surface.create_line(cut + 2, 4, 54 if accent else 35, 4,
                                fill=edge, width=2, tags="chassis")
            surface.create_line(w - 26, h - 3, w - cut - 2, h - 3, w - 3, h - cut - 2,
                                fill=edge, tags="chassis")
        surface.bind("<Configure>", draw)
        return panel

    def _button(self, parent, text, command, *, primary=False):
        return tk.Button(
            parent, text=text, command=command,
            bg="#8bf9a5" if primary else "#14291b",
            fg="#07120a" if primary else "#c4e8cd",
            activebackground="#c3ffd1" if primary else "#376847",
            activeforeground="#07120a" if primary else "#e1ffe7",
            disabledforeground="#7d9a83", relief="flat", borderwidth=0,
            highlightbackground="#376847", highlightcolor="#8bf9a5",
            highlightthickness=1, font=("Consolas", 10, "bold"),
            padx=12, pady=7, cursor="hand2",
        )

    def _fit_panels(self):
        self.root.update_idletasks()
        height = max(240, self.root.winfo_reqheight())
        self.root.minsize(700, height)
        self.root.geometry(f"{max(700, self.root.winfo_width())}x{height}")

    def _collapsible_panel(self, parent, title, *, expand=False):
        panel = self._chassis(parent)
        panel.pack(fill="x", pady=(0, 8))
        body = ttk.Frame(panel, style="Card.TFrame", padding=12)
        opened = False

        def toggle():
            nonlocal opened
            opened = not opened
            if opened:
                panel.pack_configure(fill="both" if expand else "x", expand=expand)
                body.pack(fill="both" if expand else "x", expand=expand)
            else:
                body.pack_forget()
                panel.pack_configure(fill="x", expand=False)
            header.configure(text=f"{'▾' if opened else '▸'}   {title}")
            self._fit_panels()

        header = self._button(panel, f"▸   {title}", toggle)
        header.configure(anchor="w", bg="#0d1a12", highlightthickness=0, padx=8, pady=5)
        header.pack(fill="x")
        return body

    def _build_ui(self):
        top = self._chassis(self.root, accent=True)
        top.pack(fill="x", padx=20, pady=(18, 12))

        mark = tk.Canvas(top, width=65, height=48, bg="#0d1a12", highlightthickness=0)
        mark.pack(side="left", padx=(8, 10), pady=6)
        mark.create_polygon(11, 3, 62, 3, 62, 32, 50, 44, 2, 44, 2, 12,
                            outline="#6ac486", fill="#040b06")
        for y in range(9, 40, 4):
            mark.create_line(12, y, 51, y, fill="#14291b")
        mark.create_line(9, 24, 19, 24, 25, 13, 33, 35, 41, 19, 54, 19,
                         fill="#8bf9a5", width=2, joinstyle="miter")
        identity = tk.Frame(top, bg="#0d1a12")
        identity.pack(side="left")
        tk.Label(identity, text="AMPLITUDE", bg="#0d1a12", fg="#e1ffe7",
                 font=("Consolas", 23, "bold")).pack(anchor="w")
        tk.Label(identity, text="DISCORD AUDIO TERMINAL", bg="#0d1a12", fg="#92b79b",
                 font=("Consolas", 9)).pack(anchor="w")

        self._button(top, "Minimize to tray", self.minimize_to_tray).pack(
            side="right", padx=12, pady=10
        )
        self.power_btn = self._button(top, "", self.toggle_bot)
        self.power_btn.configure(width=21)
        self.power_btn.pack(side="right", padx=(4, 0))

        workspace = ttk.Frame(self.root)
        workspace.pack(fill="both", expand=True, padx=20, pady=(0, 12))

        controls = self._chassis(workspace)
        controls.pack(side="left", anchor="n", padx=(0, 12))
        self.signal = tk.Canvas(controls, width=170, height=90, bg="#040b06",
                                highlightbackground="#335d3e", highlightthickness=1)
        self.signal.pack(padx=2, pady=(2, 8))
        self.signal.bind("<Configure>", self._draw_signal_grid)
        self.restart_btn = self._button(controls, "↻   Restart bot", self.restart_bot)
        self.restart_btn.configure(anchor="w")
        self.restart_btn.pack(fill="x", padx=2, pady=(0, 2))

        self.profile_var = tk.StringVar(value=self.current_profile)
        panels = ttk.Frame(workspace)
        panels.pack(side="left", fill="both", expand=True)

        profile_summary = self._chassis(panels, accent=True)
        profile_summary.pack(fill="x", pady=(0, 8))
        vents = tk.Canvas(profile_summary, width=41, height=20, bg="#0d1a12", highlightthickness=0)
        vents.pack(side="right", padx=4)
        for x in range(3, 31, 6):
            vents.create_line(x, 15, x + 6, 5, fill="#6ac486", width=2)
        tk.Label(profile_summary, text="ACTIVE PROFILE", bg="#0d1a12", fg="#92b79b",
                 font=("Consolas", 9)).pack(side="left", padx=(11, 15), pady=11)
        tk.Label(profile_summary, textvariable=self.profile_var, bg="#0d1a12", fg="#e1ffe7",
                 font=("Consolas", 11, "bold"), anchor="w").pack(
            side="left", fill="x", expand=True, padx=(0, 12), pady=8
        )

        card = self._collapsible_panel(panels, "Profiles")
        card.columnconfigure(1, weight=1)

        # Profile selector row
        ttk.Label(card, text="Active Profile").grid(row=0, column=0, sticky="w", padx=(0, 10), pady=(0, 8))

        profile_bar = ttk.Frame(card, style="Card.TFrame")
        profile_bar.grid(row=0, column=1, sticky="ew", pady=(0, 8))
        profile_bar.columnconfigure(0, weight=1)

        self.profile_combo = ttk.Combobox(profile_bar, textvariable=self.profile_var, state="readonly")
        self.profile_combo.grid(row=0, column=0, sticky="ew", padx=(0, 6))
        self.profile_combo.bind("<<ComboboxSelected>>", self._on_profile_selected)

        tk.Button(
            profile_bar,
            text="+ New",
            command=self.new_profile,
            bg="#14291b",
            fg="#e1ffe7",
            activebackground="#376847",
            activeforeground="#e1ffe7",
            relief="flat",
            font=("Consolas", 8, "bold"),
            padx=10,
            pady=3,
            cursor="hand2",
        ).grid(row=0, column=1, padx=(0, 4))

        tk.Button(
            profile_bar,
            text="Delete",
            command=self.delete_profile,
            bg="#14291b",
            fg="#f5cc76",
            activebackground="#376847",
            activeforeground="#f5cc76",
            relief="flat",
            font=("Consolas", 8, "bold"),
            padx=10,
            pady=3,
            cursor="hand2",
        ).grid(row=0, column=2)

        # Credential/setting rows
        self.entries: dict[str, ttk.Entry] = {}
        fields = [
            ("DISCORD_TOKEN", "Discord Bot Token", True),
            ("SPOTIFY_CLIENT_ID", "Spotify Client ID", False),
            ("SPOTIFY_CLIENT_SECRET", "Spotify Client Secret", True),
            ("ALLOWED_CHANNEL_ID", "Allowed Channel ID", False),
        ]

        for idx, (key, label, is_secret) in enumerate(fields, start=1):
            ttk.Label(card, text=label).grid(row=idx, column=0, sticky="w", padx=(0, 10), pady=4)
            entry = ttk.Entry(card, show="*" if is_secret else "")
            entry.grid(row=idx, column=1, sticky="ew", pady=4)
            entry._is_secret = is_secret  # type: ignore[attr-defined]
            self.entries[key] = entry

        action_row = len(fields) + 1
        cred_actions = ttk.Frame(card, style="Card.TFrame")
        cred_actions.grid(row=action_row, column=0, columnspan=2, sticky="ew", pady=(8, 0))

        ttk.Checkbutton(
            cred_actions,
            text="Show secrets",
            variable=self.show_secrets,
            command=self._toggle_secrets,
        ).pack(side="left")

        tk.Button(
            cred_actions,
            text="Save Profile",
            command=self.save_profile,
            bg="#8bf9a5",
            fg="#07120a",
            activebackground="#8bf9a5",
            activeforeground="#07120a",
            relief="flat",
            font=("Consolas", 9, "bold"),
            padx=14,
            pady=4,
            cursor="hand2",
        ).pack(side="right")

        portals = ttk.Frame(card, style="Card.TFrame")
        portals.grid(row=action_row + 1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        tk.Button(
            portals,
            text="Spotify portal",
            command=lambda: self.open_portal("Spotify Developer Dashboard", SPOTIFY_DEV_URL),
            bg="#14291b",
            fg="#c4e8cd",
            activebackground="#376847",
            activeforeground="#e1ffe7",
            relief="flat",
            font=("Consolas", 9, "bold"),
            padx=12,
            pady=4,
            cursor="hand2",
        ).pack(side="left", padx=(0, 8))

        tk.Button(
            portals,
            text="Discord portal",
            command=lambda: self.open_portal("Discord Developer Portal", DISCORD_DEV_URL),
            bg="#14291b",
            fg="#c4e8cd",
            activebackground="#376847",
            activeforeground="#e1ffe7",
            relief="flat",
            font=("Consolas", 9, "bold"),
            padx=12,
            pady=4,
            cursor="hand2",
        ).pack(side="left")

        log_frame = self._collapsible_panel(panels, "Activity log", expand=True)
        log_frame.rowconfigure(1, weight=1)
        log_frame.columnconfigure(0, weight=1)
        tk.Button(log_frame, text="Clear log", command=self.clear_log,
                  bg="#14291b", fg="#c4e8cd", activebackground="#376847",
                  activeforeground="#e1ffe7", relief="flat", padx=10, pady=3,
                  font=("Consolas", 9), cursor="hand2").grid(row=0, column=0, sticky="e", pady=(0, 8))

        self.log_text = tk.Text(
            log_frame,
            bg="#040b06",
            fg="#9be8ad",
            insertbackground="#e1ffe7",
            relief="flat",
            font=("Consolas", 9),
            wrap="word",
            height=12,
            padx=8,
            pady=6,
            state="disabled",
        )
        self._set_connection_state("offline")
        scrollbar = ttk.Scrollbar(log_frame, command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=scrollbar.set)

        self.log_text.grid(row=1, column=0, sticky="nsew")
        scrollbar.grid(row=1, column=1, sticky="ns")

    def _refresh_profile_combo(self, select_name: str | None = None):
        names = list(self.store["profiles"].keys())
        self.profile_combo["values"] = names
        target = select_name if select_name in names else names[0]
        self.current_profile = target
        self.profile_var.set(target)

    def _collect_field_values(self) -> dict[str, str]:
        return {k: self.entries[k].get().strip() for k in SETTING_KEYS}

    def _load_profile_into_fields(self, name: str, sync_env: bool = False):
        data = empty_settings()
        data.update(self.store["profiles"].get(name, {}))
        for key in SETTING_KEYS:
            entry = self.entries[key]
            entry.delete(0, tk.END)
            entry.insert(0, data.get(key, ""))
        self.current_profile = name
        self.store["active"] = name
        save_profiles_store(self.store)
        if sync_env:
            save_env_dict(data)

    def _on_profile_selected(self, _event=None):
        chosen = self.profile_var.get().strip()
        if not chosen or chosen == self.current_profile:
            return
        self._load_profile_into_fields(chosen, sync_env=True)
        self.append_log(f"[GUI] Switched to profile '{chosen}' and synced .env\n")

    def new_profile(self):
        name = simpledialog.askstring("New Profile", "Enter a profile name:", parent=self.root)
        if not name:
            return
        name = name.strip()
        if not name:
            return
        if name in self.store["profiles"]:
            messagebox.showwarning("Profile Exists", f"A profile named '{name}' already exists.")
            return

        current_vals = self._collect_field_values()
        self.store["profiles"][name] = current_vals
        self.store["active"] = name
        save_profiles_store(self.store)
        save_env_dict(current_vals)
        self._refresh_profile_combo(select_name=name)
        self.append_log(f"[GUI] Created and activated profile '{name}'\n")

    def delete_profile(self):
        if len(self.store["profiles"]) <= 1:
            messagebox.showwarning("Cannot Delete", "You need at least one profile.")
            return
        target = self.current_profile
        confirm = messagebox.askyesno("Delete Profile", f"Delete profile '{target}'?", parent=self.root)
        if not confirm:
            return
        del self.store["profiles"][target]
        next_name = next(iter(self.store["profiles"].keys()))
        self._refresh_profile_combo(select_name=next_name)
        self._load_profile_into_fields(next_name, sync_env=True)
        self.append_log(f"[GUI] Deleted profile '{target}'; switched to '{next_name}'\n")

    def save_profile(self):
        name = self.current_profile
        values = self._collect_field_values()
        self.store["profiles"][name] = values
        self.store["active"] = name
        save_profiles_store(self.store)
        save_env_dict(values)
        self.append_log(f"[GUI] Saved profile '{name}' and synced .env\n")

    def open_portal(self, name: str, url: str):
        webbrowser.open(url)
        self.append_log(f"[GUI] Opened {name}: {url}\n")

    def _toggle_secrets(self):
        show = self.show_secrets.get()
        for entry in self.entries.values():
            if getattr(entry, "_is_secret", False):
                entry.configure(show="" if show else "*")

    def append_log(self, text: str):
        self.log_text.configure(state="normal")
        self.log_text.insert(tk.END, text)
        line_count = int(self.log_text.index("end-1c").split(".")[0])
        if line_count > 2200:
            self.log_text.delete("1.0", f"{line_count - 2000}.0")
        self.log_text.see(tk.END)
        self.log_text.configure(state="disabled")

    def clear_log(self):
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", tk.END)
        self.log_text.configure(state="disabled")

    def _draw_signal_grid(self, _=None):
        screen = self.signal
        width, height = screen.winfo_width(), screen.winfo_height()
        screen.delete("grid")
        for y in range(4, height, 3):
            screen.create_line(1, y, width - 1, y, fill="#0b1a10", tags="grid")
        for x in range(12, width, 16):
            screen.create_line(x, 24, x, height - 10, fill="#132c20", tags="grid")
        for y in range(24, height - 8, 12):
            screen.create_line(8, y, width - 8, y, fill="#132c20", tags="grid")
        screen.create_text(10, 11, text="GATEWAY", anchor="w", fill="#92b79b",
                           font=("Consolas", 8, "bold"), tags="grid")
        screen.tag_lower("grid")
        self._draw_signal()

    def _draw_signal(self):
        screen = self.signal
        screen.delete("signal")
        width, height = screen.winfo_width(), screen.winfo_height()
        if width < 26 or height < 45:
            return
        online = self.connection_state == "online"
        phase = monotonic() * 3.2
        center = (height + 14) / 2
        points = []
        for x in range(8, width - 6, 2):
            travel = x / 20 - phase
            envelope = exp(-((travel % 6.5 - 3.25) / 1.45) ** 2)
            amplitude = (3 + 25 * envelope) if online else 0
            points.extend((x, center + amplitude * sin(travel * 4.0)))
        if online:
            screen.create_line(points, fill="#245c39", width=5, tags="signal")
        screen.create_line(points, fill="#8bf9a5" if online else "#497957",
                           width=1, tags="signal")
        for index in range(5):
            x = width - 10 - index * 8
            color = "#d677b8" if online and index == int(phase * 2) % 5 else "#335d3e"
            screen.create_rectangle(x - 4, 9, x, 13, fill=color, outline="", tags="signal")

    def _tick_signal(self):
        self.signal_job = None
        if self.connection_state != "online" or self.root.state() in ("iconic", "withdrawn") or self.exiting:
            return
        self._draw_signal()
        self.signal_job = self.root.after(48, self._tick_signal)

    def _on_restored(self, event):
        if event.widget is self.root and self.signal_job is None:
            self._tick_signal()

    def _set_connection_state(self, state):
        self.connection_state = state
        text, foreground, background = {
            "offline": ("● OFFLINE  /  START", "#f5cc76", "#14291b"),
            "starting": ("◌ CONNECTING / STOP", "#f5cc76", "#14291b"),
            "online": ("● ONLINE  /  STOP", "#07120a", "#8bf9a5"),
            "stopping": ("◌ STOPPING", "#f5cc76", "#14291b"),
        }[state]
        self.power_btn.configure(text=text, fg=foreground, bg=background,
                                 state="disabled" if state == "stopping" else "normal")
        self.restart_btn.configure(state="normal" if state == "online" else "disabled")
        if self.signal_job is not None:
            self.root.after_cancel(self.signal_job)
            self.signal_job = None
        self._draw_signal()
        self._tick_signal()

    def toggle_bot(self):
        if self.process is None:
            self.start_bot()
        else:
            self.stop_bot()

    def start_bot(self):
        if self.process is not None or self.exiting:
            return

        if not os.path.exists(BOT_SCRIPT):
            messagebox.showerror("Missing bot.py", f"Could not find {BOT_SCRIPT}")
            return

        self.save_profile()
        self.append_log(f"[GUI] Starting bot.py using profile '{self.current_profile}'...\n")

        python_exe = os.path.join(BOT_DIR, ".venv", "Scripts", "python.exe")
        if not os.path.exists(python_exe):
            python_exe = sys.executable

        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"

        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            self.process = subprocess.Popen(
                [python_exe, "-u", BOT_SCRIPT],
                cwd=BOT_DIR,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                env=env,
                creationflags=creationflags,
            )
        except OSError as exc:
            self.append_log(f"[GUI] Could not start the bot: {exc}\n")
            return

        self._set_connection_state("starting")
        threading.Thread(target=self._read_output, args=(self.process,), daemon=True).start()

    def _read_output(self, process):
        with process.stdout as output:
            for line in output:
                self.events.put(("log", line))
                if line.startswith(("Logged in as ", "[Gateway] Session resumed.")):
                    self.events.put(("online", process))
                elif line.startswith("[Gateway] Disconnected;"):
                    self.events.put(("reconnecting", process))
        self.events.put(("exit", (process, process.wait())))

    def _poll_events(self):
        lines = []
        handlers = {"exit": self._on_process_exit, "online": self._on_bot_online,
                    "reconnecting": self._on_bot_reconnecting,
                    "show": self.restore_window,
                    "quit": self.on_close, "tray-ready": self._tray_ready,
                    "tray-error": self._tray_failed}
        for _ in range(250):
            try:
                event, value = self.events.get_nowait()
            except Empty:
                break
            if event == "log":
                lines.append(value)
                continue
            if lines:
                self.append_log("".join(lines))
                lines.clear()
            handlers[event](value)
            if self.exiting and self.process is None:
                return
        if lines:
            self.append_log("".join(lines))
        self.root.after(80, self._poll_events)

    def _on_bot_online(self, process):
        if self.process is process and self.connection_state == "starting":
            self._set_connection_state("online")

    def _on_bot_reconnecting(self, process):
        if self.process is process and self.connection_state == "online":
            self._set_connection_state("starting")

    def _on_process_exit(self, result):
        process, code = result
        if self.process is not process:
            return
        self.append_log(f"[GUI] Bot exited (code {code}).\n")
        self.process = None
        self._set_connection_state("offline")
        if self.exiting:
            self._finish_close()
        elif self.restart_pending:
            self.restart_pending = False
            self.start_bot()

    def stop_bot(self):
        self.restart_pending = False
        if self.process and self.process.poll() is None:
            self.append_log("[GUI] Stopping bot…\n")
            self._set_connection_state("stopping")
            self.process.terminate()

    def restart_bot(self):
        if self.process is None:
            self.start_bot()
        else:
            self.stop_bot()
            self.restart_pending = True

    def _on_minimized(self, event):
        if event.widget is self.root and self.root.state() == "iconic":
            self.minimize_to_tray()

    def minimize_to_tray(self):
        if self.tray is not None:
            if not self.tray_pending:
                self.root.withdraw()
            return
        try:
            import pystray
            from PIL import Image, ImageDraw
        except ImportError:
            self.append_log("[GUI] Tray unavailable. Install pystray and Pillow.\n")
            return

        image = Image.new("RGBA", (64, 64))
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((1, 1, 62, 62), radius=15, fill="#8bf9a5")
        for x, height in ((15, 14), (26, 28), (37, 38), (48, 20)):
            draw.rounded_rectangle((x - 3, 32 - height // 2, x + 3, 32 + height // 2),
                                   radius=3, fill="#e1ffe7")
        menu = pystray.Menu(
            pystray.MenuItem("Open Amplitude", lambda icon, item: self.events.put(("show", None)),
                             default=True),
            pystray.MenuItem("Exit Amplitude", lambda icon, item: self.events.put(("quit", None))),
        )
        self.tray = pystray.Icon("Amplitude", image, "Amplitude", menu)
        self.tray_pending = True
        threading.Thread(target=self._run_tray, args=(self.tray,), daemon=True).start()

    def _run_tray(self, tray):
        def show(icon):
            try:
                icon.visible = True
                self.events.put(("tray-ready", None))
            except Exception as exc:
                self.events.put(("tray-error", str(exc)))
                icon.stop()
        try:
            tray.run(setup=show)
        except Exception as exc:
            self.events.put(("tray-error", str(exc)))

    def _tray_ready(self, _):
        self.tray_pending = False
        if not self.exiting:
            self.root.withdraw()

    def _tray_failed(self, detail):
        self.tray = None
        self.tray_pending = False
        self.append_log(f"[GUI] Could not open the notification area: {detail}\n")
        self.restore_window()

    def restore_window(self, _=None):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def on_close(self, _=None):
        self.exiting = True
        if self.process is None:
            self._finish_close()
        else:
            self.stop_bot()

    def _finish_close(self):
        if self.tray is not None:
            self.tray.stop()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    if sys.platform == "win32":
        import ctypes
        root.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
        dark = ctypes.c_int(1)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            hwnd, 20, ctypes.byref(dark), ctypes.sizeof(dark)
        )
    app = AmplitudeGUI(root)
    root.mainloop()
