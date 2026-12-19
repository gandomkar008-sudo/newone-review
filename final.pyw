# v30 ULTRA SPEED FIXED: based on working manual workflow; Telegram detection/click/phone path optimized; no country selection.
import os
import re
import shutil
import json
import subprocess
import threading
import shlex
import time
import queue
import random
import string
import logging
import traceback
import tempfile
from io import BytesIO
from collections import deque
import ctypes
import ctypes.wintypes
import xml.etree.ElementTree as ET
import tkinter as tk
from tkinter import messagebox

import customtkinter as ctk
from PIL import Image, ImageDraw, ImageTk

# ============================================================
# Missed Call Creator Pro — Premium UI Edition
# Keeps the original Android/ADB functionality, with a full
# responsive UI refresh, safer state handling, and cleaner
# background monitoring.
# ============================================================

APP_TITLE = "Missed Call Creator Pro"
DEFAULT_TELEGRAM_PACKAGE = "org.telegram.messenger.web"
# Optional fast UI reader. Used automatically only if `pip install uiautomator2` has been done;
# otherwise (or if it ever misbehaves) the app silently keeps using the standard adb method.
USE_UIAUTOMATOR2 = True
# The VPN must exit in this country (ISO code) before Telegram is opened. "" disables the check.
NORD_REQUIRED_COUNTRY = "CA"
# False = do NOT stop when the VPN exit country differs (e.g. Double VPN exits elsewhere). True = enforce it.
ENFORCE_REQUIRED_COUNTRY = False
# Short beep when the workflow finishes (rising = success, low = problem). Non-blocking.
NOTIFY_SOUND = True
NORDVPN_PACKAGE = "com.nordvpn.android"

# NordVPN 9.13.2 (build 2102) connection-card layout anchors.
NORD_9132_MENU_POINT = (0.859, 0.447)
NORD_9132_RECONNECT_POINT = (0.500, 0.695)

def _newone_debug_logger():
    """Return a persistent UTF-8 logger for the NewOne automation only."""
    logger = logging.getLogger("missed_call_creator.newone")
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    if not getattr(logger, "_newone_handler_ready", False):
        candidates = []
        try:
            candidates.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "newone_debug.log"))
        except Exception:
            pass
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        if base:
            candidates.append(os.path.join(base, "MissedCallCreatorPro", "newone_debug.log"))
        candidates.append(os.path.join(tempfile.gettempdir(), "newone_debug.log"))
        for log_path in candidates:
            try:
                os.makedirs(os.path.dirname(log_path), exist_ok=True)
                handler = logging.FileHandler(log_path, mode="a", encoding="utf-8")
                handler.setFormatter(logging.Formatter("%(asctime)s.%(msecs)03d [%(levelname)s] %(message)s", datefmt="%Y-%m-%d %H:%M:%S"))
                logger.addHandler(handler)
                logger._newone_handler_ready = True
                logger._newone_log_path = log_path
                break
            except Exception:
                continue
    return logger


# ------------------------------
# Theme
# ------------------------------
BG = "#070C16"
SURFACE = "#0D1524"
SURFACE_2 = "#111C2E"
CARD = "#152236"
CARD_HOVER = "#1B2C45"
INPUT = "#09111E"
BORDER = "#243752"
BORDER_SOFT = "#1B2A40"
TEXT = "#F7FAFF"
TEXT_2 = "#D6DFEC"
MUTED = "#8A9AB0"
SUBTLE = "#65758D"
BLUE = "#3B82F6"
BLUE_HOVER = "#2563EB"
BLUE_SOFT = "#15365D"
GREEN = "#22C55E"
GREEN_HOVER = "#16A34A"
GREEN_DARK = "#14532D"
RED = "#EF4444"
RED_DARK = "#6F1D25"
AMBER = "#F59E0B"
AMBER_DARK = "#5D430B"
CYAN = "#38BDF8"


def safe_creationflags():
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)


def set_windows_dpi_awareness():
    """Reduce blurry scaling on Windows while staying safe on older systems."""
    if os.name != "nt":
        return
    try:
        user32 = ctypes.windll.user32
        try:
            user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        except Exception:
            try:
                ctypes.windll.shcore.SetProcessDpiAwareness(2)
            except Exception:
                pass
    except Exception:
        pass


set_windows_dpi_awareness()

ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("blue")


def build_call_glyph(size=256, ring=BLUE, glyph="#EAF2FF", bg="#12233B"):
    scale = 4
    s = size * scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    pad = int(s * 0.05)
    draw.rounded_rectangle(
        (pad, pad, s - pad, s - pad),
        radius=int(s * 0.24),
        fill=bg,
        outline=ring,
        width=max(3, int(s * 0.012)),
    )

    cx, cy = s * 0.39, s * 0.62
    ex, ey = s * 0.63, s * 0.38
    r = s * 0.105
    draw.ellipse((cx - r, cy - r * 1.5, cx + r, cy + r * 0.45), fill=glyph)
    draw.ellipse((ex - r, ey - r * 0.45, ex + r, ey + r * 1.5), fill=glyph)
    draw.line((cx, cy - r * 0.35, ex, ey + r * 0.35), fill=glyph, width=int(s * 0.082))

    ax, ay = s * 0.72, s * 0.22
    al = s * 0.105
    draw.line((ax - al, ay, ax, ay + al), fill=AMBER, width=int(s * 0.026))
    draw.line((ax, ay + al, ax + al, ay), fill=AMBER, width=int(s * 0.026))
    draw.line(
        (ax - al * 0.85, ay + al * 0.02, ax - al * 0.02, ay + al * 0.85),
        fill=AMBER,
        width=int(s * 0.026),
    )
    return img.resize((size, size), Image.LANCZOS)


APP_ICON_IMG = build_call_glyph(256)


def selected_text(widget):
    try:
        if isinstance(widget, ctk.CTkEntry):
            return widget.selection_get()
        if isinstance(widget, ctk.CTkTextbox):
            return widget.get("sel.first", "sel.last")
    except Exception:
        return ""
    return ""


def context_copy(widget):
    try:
        text = selected_text(widget)
        if not text and not isinstance(widget, (ctk.CTkEntry, ctk.CTkTextbox)):
            text = str(widget.cget("text") or "")
        if text:
            widget.clipboard_clear()
            widget.clipboard_append(text)
            widget.update()
        widget.winfo_toplevel().focus_set()
    except Exception:
        pass


def context_paste(widget):
    try:
        if not isinstance(widget, (ctk.CTkEntry, ctk.CTkTextbox)):
            return
        widget.insert("insert", widget.clipboard_get())
        widget.winfo_toplevel().focus_set()
    except Exception:
        pass


def context_select_all(widget):
    try:
        if isinstance(widget, ctk.CTkEntry):
            widget.select_range(0, "end")
        elif isinstance(widget, ctk.CTkTextbox):
            widget.tag_add("sel", "1.0", "end")
        widget.focus_set()
    except Exception:
        pass


def bind_context_menu(widget):
    def handler(event):
        menu = tk.Menu(
            widget,
            tearoff=False,
            bg=SURFACE_2,
            fg=TEXT,
            activebackground=BLUE_SOFT,
            activeforeground=TEXT,
            disabledforeground=MUTED,
            bd=0,
            relief="flat",
        )
        menu.add_command(label="Copy", command=lambda: context_copy(widget))
        if isinstance(widget, (ctk.CTkEntry, ctk.CTkTextbox)):
            menu.add_command(label="Paste", command=lambda: context_paste(widget))
            menu.add_command(label="Select All", command=lambda: context_select_all(widget))
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()
        return "break"

    widget.bind("<Button-3>", handler, add="+")


class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title(APP_TITLE)
        # Size to the screen: the old fixed 990x900 did not fit laptop screens (taskbar included).
        try:
            sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        except Exception:
            sw, sh = 1366, 768
        win_w = max(900, min(990, sw - 30))
        win_h = max(640, min(900, sh - 90))
        self.geometry(f"{win_w}x{win_h}+{max(0, (sw - win_w) // 2)}+{max(0, (sh - win_h) // 3)}")
        self.minsize(min(900, win_w), min(700, win_h))
        self.configure(fg_color=BG)
        self.resizable(True, True)

        # Window icon
        try:
            self._icon_photo = ImageTk.PhotoImage(APP_ICON_IMG)
            self.iconphoto(False, self._icon_photo)
        except Exception:
            self._icon_photo = None

        # ADB/device state
        self.adb_path = shutil.which("adb") or "adb"
        self.device_online = False
        self.root_ready = False
        self.device_serial = ""
        self.connected_devices = {}
        self.names_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "device_names.json")
        self.telegram_phone_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "telegram_clear_phone.json")
        self.device_names = self._load_device_names()
        self.telegram_clear_phone = self._load_telegram_clear_phone()
        self.selected_device_name = ""
        self._last_signature = None
        self._last_details_serial = ""
        self._last_details_time = 0.0
        self._monitor_stop = threading.Event()
        self.fake_call_active = False
        self.fake_call_serial = ""
        # Clear Telegram workflow state is tracked per ADB serial so multiple devices can run
        # independently and concurrently.
        self._clear_workflow_serials = set()
        self._clear_workflow_lock = threading.RLock()
        self._cancel_workflow = threading.Event()
        self._u2_devices = {}
        self._u2_warm_thread = None
        self._workflow_screen_cache = {}
        # Fresh UI hierarchy cache shared by adjacent Telegram detection helpers. Every tap
        # invalidates the cache, so a changed screen is never mistaken for the old one.
        self._workflow_xml_cache = {}

        # App state
        self.selected_pkg = DEFAULT_TELEGRAM_PACKAGE

        # UI variables
        self.phone_var = ctk.StringVar()
        self.target_pkg_var = ctk.StringVar(value=DEFAULT_TELEGRAM_PACKAGE)
        self.target_name_var = ctk.StringVar(value="Telegram Web")
        self.device_status_var = ctk.StringVar(value="Checking…")
        self.root_status_var = ctk.StringVar(value="Checking…")
        self.status_var = ctk.StringVar(value="Ready — connect an Android device")
        self.device_selector_var = ctk.StringVar(value="No device")
        self._closed = False
        self._logout_running = False

        # Thread-safe application log. Clear workflows can run concurrently on different
        # devices, so log messages are queued and flushed by Tk's main thread.
        self._log_queue = queue.Queue()
        self._log_history = deque(maxlen=1500)

        self._build_ui()
        self._refresh_action_state()
        self.after(50, self._flush_log_queue)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        threading.Thread(target=self._device_monitor_loop, daemon=True).start()

    def _set_target_app_state(self, installed):
        if installed:
            self.target_status_dot.configure(text_color=GREEN)
            self.target_status_name.configure(text="Telegram Web", text_color="#7CB7FF")
            self.target_status_title.configure(text="TARGET APPLICATION")
        else:
            self.target_status_dot.configure(text_color=RED)
            self.target_status_name.configure(text="NOT INSTALLED", text_color="#FF9B9B")
            self.target_status_title.configure(text="TARGET APPLICATION")

    def _build_ui(self):
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)

        shell = ctk.CTkFrame(self, fg_color=BG, corner_radius=0)
        shell.grid(row=0, column=0, sticky="nsew", padx=18, pady=(16, 4))
        shell.grid_columnconfigure(0, weight=1)
        shell.grid_rowconfigure(2, weight=1)

        self._build_header(shell)
        self._build_devices_panel(shell)
        self._build_main_content(shell)
        self._build_footer(shell)

    def _build_header(self, parent):
        header = ctk.CTkFrame(
            parent,
            fg_color=SURFACE,
            corner_radius=20,
            border_width=1,
            border_color=BORDER,
            height=88,
        )
        header.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        header.grid_propagate(False)
        header.grid_columnconfigure(1, weight=1)

        icon_box = ctk.CTkFrame(
            header,
            fg_color=BLUE_SOFT,
            corner_radius=15,
            width=56,
            height=56,
        )
        icon_box.grid(row=0, column=0, padx=(16, 13), pady=16)
        icon_box.grid_propagate(False)
        ctk.CTkLabel(
            icon_box,
            text="✦",
            font=ctk.CTkFont(size=29, weight="bold"),
            text_color="#8FC3FF",
        ).pack(expand=True)

        title_box = ctk.CTkFrame(header, fg_color="transparent")
        title_box.grid(row=0, column=1, sticky="w", pady=12)
        ctk.CTkLabel(
            title_box,
            text=APP_TITLE,
            font=ctk.CTkFont(size=23, weight="bold"),
            text_color=TEXT,
        ).pack(anchor="w")
        ctk.CTkLabel(
            title_box,
            text="ADB control dashboard  •  Telegram Web  •  Multi-device",
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color=MUTED,
        ).pack(anchor="w", pady=(2, 0))

        status_box = ctk.CTkFrame(
            header,
            fg_color=INPUT,
            corner_radius=16,
            border_width=1,
            border_color="#355675",
            width=270,
            height=64,
        )
        status_box.grid(row=0, column=2, padx=(10, 16), pady=(4, 16))
        status_box.grid_propagate(False)
        self.target_status_title = ctk.CTkLabel(
            status_box,
            text="TARGET APPLICATION",
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color="#9CB0C8",
        )
        self.target_status_title.pack(anchor="w", padx=14, pady=(8, 0))
        target_row = ctk.CTkFrame(status_box, fg_color="transparent")
        target_row.pack(fill="x", padx=14, pady=(1, 0))
        self.target_status_dot = ctk.CTkLabel(
            target_row,
            text="●",
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color=GREEN,
        )
        self.target_status_dot.pack(side="left", padx=(0, 7))
        self.target_status_name = ctk.CTkLabel(
            target_row,
            text="Telegram Web",
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color=TEXT,
        )
        self.target_status_name.pack(side="left")
        self.target_status_line = ctk.CTkFrame(
            status_box,
            fg_color=INPUT,
            height=1,
            corner_radius=1,
        )
        self.target_status_line.pack(fill="x", padx=14, pady=(6, 8))

    def _build_devices_panel(self, parent):
        panel = ctk.CTkFrame(
            parent,
            fg_color=SURFACE,
            corner_radius=18,
            border_width=1,
            border_color=BORDER,
            height=181
        )
        panel.grid(row=1, column=0, sticky="ew", pady=(0, 14))
        panel.grid_propagate(False)
        panel.grid_rowconfigure(1, weight=1)
        panel.grid_columnconfigure(0, weight=1)

        head = ctk.CTkFrame(panel, fg_color="transparent", height=48)
        head.grid(row=0, column=0, sticky="ew", padx=12, pady=(7, 0))
        head.grid_propagate(False)

        ctk.CTkLabel(
            head,
            text="CONNECTED DEVICES",
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color=TEXT_2,
        ).pack(side="left", pady=6)

        self.devices_count_lbl = ctk.CTkLabel(
            head,
            text="0 devices",
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color="#A9D2FF",
            fg_color="#12325A",
            corner_radius=8,
            padx=9,
            pady=3,
        )
        self.devices_count_lbl.pack(side="left", padx=(9, 0))

        self.device_manage_names_btn = ctk.CTkButton(
            head,
            text="✎  Manage Names",
            width=200,
            height=44,
            corner_radius=12,
            fg_color="#173A61",
            hover_color="#255781",
            font=ctk.CTkFont(size=17, weight="bold"),
            command=self._open_device_names_manager,
        )
        self.device_manage_names_btn.pack(side="right", padx=(8, 0), pady=3)

        self.device_refresh_btn = ctk.CTkButton(
            head,
            text="↻  Refresh",
            width=140,
            height=40,
            corner_radius=12,
            fg_color="#182A40",
            hover_color="#284566",
            font=ctk.CTkFont(size=17, weight="bold"),
            command=self._manual_device_refresh,
        )
        self.device_refresh_btn.pack(side="right", pady=3)

        self.devices_list = ctk.CTkFrame(
            panel,
            fg_color=INPUT,
            corner_radius=12,
            border_width=1,
            border_color=BORDER_SOFT,
            height=123,
        )
        self.devices_list.grid(row=1, column=0, sticky="ew", padx=11, pady=(0, 5))
        self.devices_list.grid_propagate(False)

        self.devices_canvas = tk.Canvas(
            self.devices_list,
            bg=INPUT,
            highlightthickness=0,
            bd=0,
            relief="flat",
            height=100,
        )
        self.devices_canvas.pack(side="top", fill="both", expand=True, padx=2, pady=(2, 0))
        self.devices_inner = ctk.CTkFrame(self.devices_canvas, fg_color="transparent", height=98)
        self.devices_window = self.devices_canvas.create_window(0, 0, window=self.devices_inner, anchor="nw")

        self.devices_scrollbar = ctk.CTkScrollbar(
            self.devices_list,
            orientation="horizontal",
            command=self.devices_canvas.xview,
            height=10,
        )
        self.devices_scrollbar.pack(side="bottom", fill="x", padx=7, pady=(0, 3))
        self.devices_canvas.configure(xscrollcommand=self.devices_scrollbar.set)

        self.devices_inner.bind("<Configure>", self._on_devices_inner_configure, add="+")
        self.devices_canvas.bind("<ButtonPress-1>", self._device_pan_start, add="+")
        self.devices_canvas.bind("<B1-Motion>", self._device_pan_move, add="+")
        self.devices_canvas.bind("<ButtonRelease-1>", self._device_pan_end, add="+")
        for seq in ("<MouseWheel>", "<Shift-MouseWheel>", "<Button-4>", "<Button-5>"):
            self.devices_canvas.bind(seq, self._device_mousewheel, add="+")
            self.devices_list.bind(seq, self._device_mousewheel, add="+")
            self.devices_inner.bind(seq, self._device_mousewheel, add="+")

        self.device_empty_lbl = ctk.CTkLabel(
            self.devices_inner,
            text="No Android device connected",
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color=MUTED,
        )
        self.device_empty_lbl.grid(row=0, column=0, padx=14, pady=20)

    def _build_main_content(self, parent):
        content = ctk.CTkFrame(parent, fg_color="transparent")
        content.grid(row=2, column=0, sticky="nsew", pady=(0, 18))
        content.grid_rowconfigure(0, weight=1)
        content.grid_columnconfigure(0, weight=7, uniform="main")
        content.grid_columnconfigure(1, weight=5, uniform="main")

        self._build_call_card(content)
        self._build_status_card(content)

    def _build_call_card(self, parent):
        card = ctk.CTkFrame(
            parent,
            fg_color=SURFACE,
            corner_radius=20,
            border_width=1,
            border_color=BORDER,
        )
        card.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        card.grid_columnconfigure(0, weight=1)

        hero = ctk.CTkFrame(card, fg_color="transparent")
        hero.grid(row=0, column=0, sticky="ew", padx=20, pady=(18, 0))
        hero.grid_columnconfigure(1, weight=1)

        hero_icon = ctk.CTkFrame(
            hero,
            fg_color=BLUE_SOFT,
            corner_radius=17,
            width=78,
            height=78,
        )
        hero_icon.grid(row=0, column=0, sticky="nw")
        hero_icon.grid_propagate(False)
        ctk.CTkLabel(
            hero_icon,
            text="☎",
            font=ctk.CTkFont(size=37, weight="bold"),
            text_color="#A7D0FF",
        ).pack(expand=True)

        title_wrap = ctk.CTkFrame(hero, fg_color="transparent")
        title_wrap.grid(row=0, column=1, sticky="nsew", padx=(14, 0))
        ctk.CTkLabel(
            title_wrap,
            text="Create a missed call",
            font=ctk.CTkFont(size=21, weight="bold"),
            text_color=TEXT,
        ).pack(anchor="w")
        ctk.CTkLabel(
            title_wrap,
            text="Insert a missed-call entry into the selected Android call log.",
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color=MUTED,
            justify="left",
            wraplength=500,
        ).pack(anchor="w", pady=(4, 0))
        self.call_state_badge = ctk.CTkLabel(
            title_wrap,
            text="DEVICE REQUIRED",
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color="#B5CBE7",
            fg_color="#1A2B42",
            corner_radius=8,
            padx=9,
            pady=4,
        )
        self.call_state_badge.pack(anchor="w", pady=(9, 0))

        divider = ctk.CTkFrame(card, fg_color=BORDER_SOFT, height=1)
        divider.grid(row=1, column=0, sticky="ew", padx=20, pady=(18, 15))

        ctk.CTkLabel(
            card,
            text="CALLER NUMBER",
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color=MUTED,
        ).grid(row=2, column=0, sticky="w", padx=20, pady=(0, 7))

        phone_area = ctk.CTkFrame(
            card,
            fg_color=INPUT,
            corner_radius=15,
            border_width=1,
            border_color="#2A4261",
            height=78,
        )
        phone_area.grid(row=3, column=0, sticky="ew", padx=20, pady=(0, 12))
        phone_area.grid_propagate(False)
        phone_area.grid_columnconfigure(1, weight=1)

        prefix = ctk.CTkFrame(phone_area, fg_color="transparent", width=48, height=56)
        prefix.grid(row=0, column=0, padx=(10, 5), pady=11)
        prefix.grid_propagate(False)
        ctk.CTkLabel(
            prefix,
            text="+",
            font=ctk.CTkFont(size=27, weight="bold"),
            text_color="#70B2FF",
        ).pack(expand=True)

        self.phone_entry = ctk.CTkEntry(
            phone_area,
            textvariable=self.phone_var,
            placeholder_text="Enter phone number",
            height=56,
            corner_radius=11,
            fg_color="#07101B",
            border_color="#344D6F",
            border_width=1,
            font=ctk.CTkFont(size=21, weight="bold"),
            text_color=TEXT,
            placeholder_text_color="#586A82",
        )
        self.phone_entry.grid(row=0, column=1, sticky="ew", padx=(0, 7), pady=11)
        self.phone_entry.bind("<KeyPress>", self._validate_phone_key, add="+")
        self.phone_entry.bind("<KeyRelease>", self._sanitize_phone_entry, add="+")
        self.phone_entry.bind("<Control-a>", lambda e: self._phone_select_all(), add="+")
        self.phone_var.trace_add("write", lambda *_: self._refresh_action_state())
        bind_context_menu(self.phone_entry)

        self.clear_phone_btn = ctk.CTkButton(
            phone_area,
            text="Clear",
            width=74,
            height=56,
            corner_radius=11,
            fg_color="#365A85",
            hover_color="#4B78AE",
            font=ctk.CTkFont(size=14, weight="bold"),
            command=self._clear_phone,
        )
        self.clear_phone_btn.grid(row=0, column=2, padx=(0, 10), pady=11)

        hint = ctk.CTkFrame(card, fg_color="transparent")
        hint.grid(row=4, column=0, sticky="ew", padx=20, pady=(0, 15))
        hint.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            hint,
            text="Digits only   Minimum 7 digits",
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color=SUBTLE,
        ).grid(row=0, column=0, sticky="w")
        self.number_counter = ctk.CTkLabel(
            hint,
            text="0 digits",
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color=MUTED,
        )
        self.number_counter.grid(row=0, column=1, sticky="e")

        action_row = ctk.CTkFrame(card, fg_color="transparent")
        action_row.grid(row=5, column=0, sticky="ew", padx=20, pady=(0, 9))
        action_row.grid_columnconfigure(0, weight=3, uniform="call_actions")
        action_row.grid_columnconfigure(1, weight=2, uniform="call_actions")

        self.btn_missed_call = ctk.CTkButton(
            action_row,
            text="☎   CREATE MISSED CALL",
            height=50,
            corner_radius=12,
            fg_color="#2563EB",
            hover_color="#3B82F6",
            font=ctk.CTkFont(size=18, weight="bold"),
            command=self.action_call,
        )
        self.btn_missed_call.grid(row=0, column=0, sticky="ew", padx=(0, 5))

        self.btn_real_call = ctk.CTkButton(
            action_row,
            text="☎   CALL",
            height=50,
            corner_radius=12,
            fg_color="#16A34A",
            hover_color="#22C55E",
            font=ctk.CTkFont(size=18, weight="bold"),
            command=self.action_fake_call,
        )
        self.btn_real_call.grid(row=0, column=1, sticky="ew", padx=(5, 0))

        # Mutually-exclusive service selectors below the Create Missed Call controls.
        service_row = ctk.CTkFrame(card, fg_color="transparent")
        service_row.grid(row=6, column=0, sticky="ew", padx=20, pady=(4, 10))
        service_row.grid_columnconfigure((0, 1, 2), weight=1, uniform="service_choices")

        self.callino_selected = False
        self.btn_callino = ctk.CTkButton(
            service_row,
            text="☐  کالینو",
            height=43,
            corner_radius=10,
            fg_color="#1B3552",
            hover_color="#284D73",
            text_color=TEXT,
            font=ctk.CTkFont(size=15, weight="bold"),
            command=self.action_select_callino,
        )
        self.btn_callino.grid(row=0, column=0, sticky="ew", padx=(0, 5))

        self.btn_service_2 = ctk.CTkButton(
            service_row, text="☐  نیو وان", height=43, corner_radius=10,
            fg_color="#1B3552", hover_color="#284D73", text_color=TEXT,
            font=ctk.CTkFont(size=15, weight="bold"),
            command=self.action_select_newone,
        )
        self.btn_service_2.grid(row=0, column=1, sticky="ew", padx=5)

        self.btn_service_3 = ctk.CTkButton(
            service_row, text="☐  TG Get", height=43, corner_radius=10,
            fg_color="#1B3552", hover_color="#284D73", text_color=TEXT,
            font=ctk.CTkFont(size=15, weight="bold"),
            command=self.action_select_tg_get,
        )
        self.btn_service_3.grid(row=0, column=2, sticky="ew", padx=(5, 0))

        ctk.CTkLabel(
            card,
            text="Missed Call writes to the call log. CALL uses the Android Emulator ADB console and the same number above.",
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color=SUBTLE,
            wraplength=500,
            justify="left",
        ).grid(row=7, column=0, sticky="w", padx=20, pady=(0, 18))

    def _build_status_card(self, parent):
        card = ctk.CTkFrame(
            parent,
            fg_color=SURFACE,
            corner_radius=20,
            border_width=1,
            border_color=BORDER,
        )
        card.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        card.grid_columnconfigure(0, weight=1)
        card.grid_rowconfigure(4, weight=1)

        ctk.CTkLabel(
            card,
            text="DEVICE STATUS",
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color=MUTED,
        ).grid(row=0, column=0, sticky="w", padx=18, pady=(18, 8))

        self.device_status_row = self._status_row(card, "ADB CONNECTION", self.device_status_var)
        self.device_status_row.grid(row=1, column=0, sticky="ew", padx=18, pady=(0, 8))

        self.root_status_row = self._status_row(card, "ROOT ACCESS", self.root_status_var)
        self.root_status_row.grid(row=2, column=0, sticky="ew", padx=18, pady=(0, 13))
        self.root_badge = self.root_status_row.badge
        self.root_dot = self.root_status_row.dot

        ctk.CTkLabel(
            card,
            text="DEVICE DETAILS",
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color=MUTED,
        ).grid(row=3, column=0, sticky="w", padx=18, pady=(0, 7))

        details_shell = ctk.CTkFrame(
            card,
            fg_color=INPUT,
            corner_radius=13,
            border_width=2,
            border_color="#304968",
        )
        details_shell.grid(row=4, column=0, sticky="nsew", padx=18, pady=(0, 12))
        details_shell.grid_rowconfigure(0, weight=1)
        details_shell.grid_columnconfigure(0, weight=1)

        self.device_details_box = ctk.CTkTextbox(
            details_shell,
            fg_color="transparent",
            border_width=0,
            text_color=TEXT_2,
            font=ctk.CTkFont(family="Consolas", size=16, weight="bold"),
            wrap="word",
        )
        self.device_details_box.grid(row=0, column=0, sticky="nsew", padx=9, pady=8)
        self.device_details_box.insert("1.0", "Waiting for device…")
        self.device_details_box.configure(state="disabled")
        bind_context_menu(self.device_details_box)

    def _status_row(self, parent, label, variable):
        row = ctk.CTkFrame(
            parent,
            fg_color=INPUT,
            corner_radius=11,
            border_width=1,
            border_color=BORDER_SOFT,
            height=42,
        )
        row.grid_propagate(False)
        row.grid_columnconfigure(1, weight=1)
        dot = ctk.CTkLabel(
            row,
            text="●",
            width=18,
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color=MUTED,
        )
        dot.grid(row=0, column=0, padx=(11, 6), pady=7)
        ctk.CTkLabel(
            row,
            text=label,
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color=TEXT,
        ).grid(row=0, column=1, sticky="w", pady=7)
        badge = ctk.CTkLabel(
            row,
            textvariable=variable,
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color=MUTED,
            fg_color="#172437",
            corner_radius=7,
            padx=9,
            pady=4,
        )
        badge.grid(row=0, column=2, padx=9, pady=5)
        row.dot = dot
        row.badge = badge
        return row

    def _build_footer(self, parent):
        footer = ctk.CTkFrame(
            parent,
            fg_color="#0C1727",
            corner_radius=17,
            border_width=1,
            border_color=BORDER,
            height=74,
        )
        footer.grid(row=3, column=0, sticky="ew")
        footer.grid_propagate(False)
        footer.grid_columnconfigure(0, weight=1, uniform="actions")
        footer.grid_columnconfigure(1, weight=1, uniform="actions")
        footer.grid_columnconfigure(2, weight=1, uniform="actions")

        self.btn_stop = ctk.CTkButton(
            footer, text="Force Stop & Open", height=44, corner_radius=10,
            fg_color="#DC2626", hover_color="#EF4444",
            font=ctk.CTkFont(size=16, weight="bold"), command=self.action_stop,
        )
        self.btn_stop.grid(row=0, column=0, sticky="ew", padx=(12, 5), pady=15)

        self.btn_clear = ctk.CTkButton(
            footer, text="Clear TG & Change IP", height=44, corner_radius=10,
            fg_color="#F59E0B", hover_color="#FBBF24", text_color="#16120A",
            font=ctk.CTkFont(size=15, weight="bold"), command=self.action_clear,
        )
        self.btn_clear.grid(row=0, column=1, sticky="ew", padx=5, pady=15)

        self.btn_logout = ctk.CTkButton(
            footer, text="Log Out", height=44, corner_radius=10,
            fg_color="#16A34A", hover_color="#15803D", text_color="#FFFFFF",
            font=ctk.CTkFont(size=16, weight="bold"), command=self.action_logout,
        )
        self.btn_logout.grid(row=0, column=2, sticky="ew", padx=(5, 12), pady=15)

        # Compact single-line status/copy bar. The actual log history remains in the background.
        log_panel = ctk.CTkFrame(
            self, fg_color=SURFACE, corner_radius=12, border_width=1, border_color=BORDER,
            height=46,
        )
        log_panel.grid(row=1, column=0, sticky="ew", padx=30, pady=(0, 6))
        log_panel.grid_propagate(False)
        log_panel.grid_columnconfigure(0, weight=1)

        self.status_bar = ctk.CTkLabel(
            log_panel, textvariable=self.status_var, anchor="w",
            font=ctk.CTkFont(size=14, weight="bold"), text_color=MUTED,
        )
        self.status_bar.grid(row=0, column=0, sticky="ew", padx=(14, 10), pady=5)

        self.btn_cancel = ctk.CTkButton(
            log_panel, text="Cancel", width=84, height=36, corner_radius=9,
            fg_color="#7F1D1D", hover_color="#B91C1C", state="disabled",
            font=ctk.CTkFont(size=14, weight="bold"), command=self._cancel_running_workflow,
        )
        self.btn_cancel.grid(row=0, column=1, padx=(0, 8), pady=5)

        self.btn_copy_logs = ctk.CTkButton(
            log_panel, text="Copy", width=84, height=36, corner_radius=9,
            fg_color="#2A4565", hover_color="#3A628E",
            font=ctk.CTkFont(size=14, weight="bold"), command=self._copy_logs,
        )
        self.btn_copy_logs.grid(row=0, column=2, padx=(0, 10), pady=5)

        # Hidden textbox retained only as a backend-compatible holder; users never see the log pane.
        self.log_box = ctk.CTkTextbox(
            log_panel, height=1, width=1,
            corner_radius=0, border_width=0,
            fg_color=SURFACE, text_color=SURFACE,
        )
        self.log_box.grid_remove()
        self.log_box.configure(state="disabled")

    def _cancel_running_workflow(self):
        """Stops the running Clear workflow at its next screen read (usually within a few seconds)."""
        self._cancel_workflow.set()
        self.btn_cancel.configure(state="disabled")
        self._set_status("Cancelling...", "info")

    def _copy_logs(self):
        try:
            text = "\n".join(getattr(self, "_log_history", []))
            if not text.strip():
                return
            self.clipboard_clear()
            self.clipboard_append(text)
            self.update()
            self.status_var.set("✓ Logs copied to clipboard")
        except Exception as exc:
            self.status_var.set(f"✕ Could not copy logs: {exc}")

    def _flush_log_queue(self):
        if getattr(self, "_closed", False):
            return
        new_lines = []
        try:
            while True:
                message = self._log_queue.get_nowait()
                self._log_history.append(message)
                new_lines.append(message)
        except queue.Empty:
            pass

        if new_lines:
            # Daily log file next to the program (logs/YYYY-MM-DD.log) so problems can be reviewed later.
            try:
                log_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs")
                os.makedirs(log_dir, exist_ok=True)
                with open(os.path.join(log_dir, time.strftime("%Y-%m-%d") + ".log"), "a", encoding="utf-8") as fh:
                    fh.write("\n".join(new_lines) + "\n")
            except Exception:
                pass
            # The log box is hidden: append only the new lines instead of re-rendering 1500 lines.
            if hasattr(self, "log_box"):
                try:
                    self.log_box.configure(state="normal")
                    self.log_box.insert("end", "\n".join(new_lines) + "\n")
                    self.log_box.configure(state="disabled")
                except Exception:
                    pass
        try:
            self.after(50, self._flush_log_queue)
        except Exception:
            pass

    # ========================================================
    # Phone input
    # ========================================================
    def _phone_select_all(self):
        self.phone_entry.select_range(0, "end")
        self.phone_entry.icursor("end")
        return "break"

    def _clear_phone(self):
        self.phone_var.set("")
        self.phone_entry.focus_set()
        self.phone_entry.icursor(0)
        self._log("Phone number cleared", "info")

    def _validate_phone_key(self, event):
        if event.keysym in {
            "BackSpace", "Delete", "Left", "Right", "Home", "End",
            "Tab", "Return", "Escape", "KP_Left", "KP_Right",
        }:
            return
        if event.state & 0x4 and event.keysym.lower() in {"a", "c", "v", "x"}:
            return
        if event.char and event.char.isdigit():
            return
        return "break"

    def _sanitize_phone_entry(self, _event=None):
        value = self.phone_var.get()
        digits = re.sub(r"\D", "", value)
        if digits != value:
            self.phone_var.set(digits)
        self._refresh_action_state()

    # ========================================================
    # UI state
    # ========================================================
    def _refresh_action_state(self):
        digits = re.sub(r"\D", "", self.phone_var.get())
        self.number_counter.configure(text=f"{len(digits)} digit" + ("s" if len(digits) != 1 else ""))

        root_ready = bool(self.device_online and self.root_ready)
        call_ready = bool(self.device_online and len(digits) >= 7)
        self.btn_missed_call.configure(state="normal" if root_ready and len(digits) >= 7 else "disabled")
        if self.fake_call_active:
            self.btn_real_call.configure(
                state="normal" if self.device_online and self.fake_call_serial == self.device_serial else "disabled"
            )
        else:
            self.btn_real_call.configure(state="normal" if call_ready else "disabled")

        self.btn_stop.configure(state="normal" if self.device_online else "disabled")
        self.btn_logout.configure(state="normal" if self.device_online and not self._logout_running else "disabled")
        with self._clear_workflow_lock:
            current_clear_running = bool(self.device_serial and self.device_serial in self._clear_workflow_serials)
        self.btn_cancel.configure(state="normal" if current_clear_running else "disabled")
        if current_clear_running:
            self.btn_clear.configure(state="disabled")
        else:
            # A different device may already be running its own workflow; the selected
            # device must still be able to start independently.
            self.btn_clear.configure(state="normal" if self.device_online else "disabled")
        self.device_manage_names_btn.configure(state="normal" if self.connected_devices else "disabled")

        if not self.device_online:
            self.call_state_badge.configure(
                text="DEVICE REQUIRED", text_color="#B5CBE7", fg_color="#1A2B42"
            )
        elif not self.root_ready:
            self.call_state_badge.configure(
                text="ROOT ACCESS REQUIRED", text_color="#FFD6D8", fg_color="#3A171B"
            )
        elif len(digits) < 7:
            self.call_state_badge.configure(
                text="ENTER A VALID NUMBER", text_color="#FFE8AE", fg_color="#3B2B0D"
            )
        else:
            self.call_state_badge.configure(
                text="READY TO CREATE", text_color="#B9F7CB", fg_color="#123823"
            )

    def _set_device_state(self, online, text):
        self.device_online = online
        self.device_status_var.set(text)
        color = GREEN if online else RED
        self.device_status_row.dot.configure(text_color=color)
        self.device_status_row.badge.configure(
            text_color=color,
            fg_color="#123521" if online else "#35161B",
        )
        self._refresh_action_state()

    def _set_root_state(self, granted, text):
        self.root_ready = granted
        self.root_status_var.set(text)
        color = GREEN if granted else RED
        self.root_dot.configure(text_color=color)
        self.root_badge.configure(
            text_color=color,
            fg_color="#123521" if granted else "#35161B",
        )
        self._refresh_action_state()

    def _set_device_details(self, details):
        labels = [
            ("Brand", "brand"),
            ("Manufacturer", "manufacturer"),
            ("Model", "model"),
            ("Device", "device"),
            ("Android", "android"),
            ("API", "api"),
            ("Serial", "serial"),
            ("ADB", "adb"),
            ("Root", "root"),
        ]
        content = "\n".join(f"{label:<14}: {details.get(key, 'Unknown')}" for label, key in labels)
        self.device_details_box.configure(state="normal")
        self.device_details_box.delete("1.0", "end")
        self.device_details_box.insert("1.0", content)
        self.device_details_box.configure(state="disabled")

    def _log(self, text, level="info"):
        # Include the ADB serial for concurrent Clear workflows. For UI-thread messages,
        # the currently selected device is used when available.
        stamp = time.strftime("%H:%M:%S")
        thread_name = threading.current_thread().name
        serial = ""
        if thread_name.startswith("ClearTelegram-"):
            serial = thread_name[len("ClearTelegram-"):].strip()
        if not serial:
            serial = getattr(self, "device_serial", "") or ""
        tag = f" [{serial}]" if serial else ""
        level_text = str(level or "info").upper()
        self._log_queue.put(f"[{stamp}] [{level_text}]{tag} {text}")

    def _set_status(self, text, level="info"):
        self.status_var.set(text)
        self._log(text, level)

    # ========================================================
    # Device selector
    # ========================================================
    def _load_device_names(self):
        try:
            if os.path.isfile(self.names_file):
                with open(self.names_file, "r", encoding="utf-8") as fh:
                    data = json.load(fh)
                if isinstance(data, dict):
                    return {str(k): str(v).strip() for k, v in data.items() if str(v).strip()}
        except Exception:
            pass
        return {}

    def _load_telegram_clear_phone(self):
        try:
            if os.path.isfile(self.telegram_phone_file):
                with open(self.telegram_phone_file, "r", encoding="utf-8") as fh:
                    data = json.load(fh)
                if isinstance(data, dict):
                    cc = re.sub(r"\D", "", str(data.get("country_code", "")))
                    phone = re.sub(r"\D", "", str(data.get("phone_number", "")))
                    return {"country_code": cc, "phone_number": phone, "auto_send": bool(data.get("auto_send", True))}
        except Exception:
            pass
        return {"country_code": "49", "phone_number": "", "auto_send": True}

    def _save_telegram_clear_phone(self, country_code, phone_number, auto_send=None):
        country_code = re.sub(r"\D", "", str(country_code or ""))
        phone_number = re.sub(r"\D", "", str(phone_number or ""))
        if auto_send is None:
            auto_send = bool(self.telegram_clear_phone.get("auto_send", True))
        auto_send = bool(auto_send)
        try:
            tmp = self.telegram_phone_file + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(
                    {"country_code": country_code, "phone_number": phone_number, "auto_send": auto_send},
                    fh,
                    ensure_ascii=False,
                    indent=2,
                )
            os.replace(tmp, self.telegram_phone_file)
            self.telegram_clear_phone = {
                "country_code": country_code,
                "phone_number": phone_number,
                "auto_send": auto_send,
            }
            return True
        except Exception:
            return False

    def _clear_saved_telegram_phone(self):
        self.telegram_clear_phone = {"country_code": "49", "phone_number": "", "auto_send": True}
        try:
            if os.path.isfile(self.telegram_phone_file):
                os.remove(self.telegram_phone_file)
        except Exception:
            return False
        return True

    def _telegram_digits_only_key(self, event):
        if event.keysym in {
            "BackSpace", "Delete", "Left", "Right", "Home", "End",
            "Tab", "Return", "Escape", "KP_Left", "KP_Right",
        }:
            return
        if event.state & 0x4 and event.keysym.lower() in {"a", "c", "v", "x"}:
            return
        if event.char and event.char.isdigit():
            return
        return "break"

    def _telegram_digits_only_paste(self, entry):
        try:
            value = re.sub(r"\D", "", entry.clipboard_get())
            entry.delete(0, "end")
            entry.insert(0, value)
        except Exception:
            pass
        return "break"

    def _save_device_names(self):
        try:
            folder = os.path.dirname(self.names_file)
            if folder:
                os.makedirs(folder, exist_ok=True)
            tmp = self.names_file + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(self.device_names, fh, ensure_ascii=False, indent=2)
            os.replace(tmp, self.names_file)
            return True
        except Exception:
            return False

    def _rename_device(self, serial, current_name):
        if not serial:
            return
        dialog = ctk.CTkInputDialog(
            title="Rename Device",
            text=f"Enter a custom name for {current_name}:"
        )
        try:
            dialog.entry.delete(0, "end")
            dialog.entry.insert(0, current_name)
        except Exception:
            pass
        new_name = dialog.get_input()
        if new_name is None:
            return
        new_name = new_name.strip()
        if not new_name:
            messagebox.showwarning("Invalid Name", "Device name cannot be empty.")
            return
        self.device_names[serial] = new_name
        if self._save_device_names():
            self._set_status(f"Renamed device to {new_name}", "ok")
        else:
            self._set_status("Name changed for this session, but could not be saved", "warn")
        self._update_device_selector(
            [(s, m) for s, m in self.connected_devices.items()],
            self.device_serial,
        )

    def _open_device_names_manager(self):
        if getattr(self, "_device_names_window", None) is not None:
            try:
                if self._device_names_window.winfo_exists():
                    self._device_names_window.focus_force()
                    self._device_names_window.lift()
                    return
            except Exception:
                pass

        win = ctk.CTkToplevel(self)
        self._device_names_window = win
        win.title("Manage Device Names")
        win.geometry("720x550")
        win.minsize(720, 550)
        win.resizable(False, False)
        win.configure(fg_color=BG)
        win.transient(self)
        win.grab_set()

        try:
            win.after(20, win.focus_force)
        except Exception:
            pass

        shell = ctk.CTkFrame(
            win, fg_color=SURFACE, corner_radius=20,
            border_width=1, border_color=BORDER
        )
        shell.pack(fill="both", expand=True, padx=14, pady=14)
        shell.grid_columnconfigure(0, weight=1)
        shell.grid_rowconfigure(2, weight=1)

        title_row = ctk.CTkFrame(shell, fg_color="transparent")
        title_row.grid(row=0, column=0, sticky="ew", padx=16, pady=(12, 1))
        ctk.CTkLabel(
            title_row, text="✎", width=32,
            font=ctk.CTkFont(size=20, weight="bold"),
            text_color="#8FC3FF", fg_color=BLUE_SOFT, corner_radius=10
        ).pack(side="left", padx=(0, 9))
        title_text = ctk.CTkFrame(title_row, fg_color="transparent")
        title_text.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(
            title_text, text="Manage Device Names", anchor="w",
            font=ctk.CTkFont(size=18, weight="bold"), text_color=TEXT
        ).pack(anchor="w")
        ctk.CTkLabel(
            title_text, text="Change the display name of your connected devices.   •   Edit & Save", anchor="w",
            font=ctk.CTkFont(size=14, weight="bold"), text_color=MUTED
        ).pack(anchor="w", pady=(2, 0))

        info = ctk.CTkLabel(
            shell,
            text="Names are saved automatically and stay linked to each device's ADB serial.",
            font=ctk.CTkFont(size=14, weight="bold"), text_color=SUBTLE, justify="left"
        )
        info.grid(row=1, column=0, sticky="w", padx=22, pady=(10, 10))

        list_frame = ctk.CTkScrollableFrame(
            shell, fg_color=INPUT, corner_radius=14,
            border_width=1, border_color=BORDER_SOFT,
            scrollbar_button_color="#284566",
            scrollbar_button_hover_color="#3B638C"
        )
        list_frame.grid(row=2, column=0, sticky="nsew", padx=14, pady=(0, 8))
        list_frame.grid_columnconfigure(0, weight=1)

        entries = {}
        connected = list(self.connected_devices.items())

        if not connected:
            ctk.CTkLabel(
                list_frame, text="No Android device is currently connected.",
                font=ctk.CTkFont(size=15, weight="bold"), text_color=MUTED
            ).grid(row=0, column=0, padx=20, pady=45)
        else:
            for row, (serial, model) in enumerate(connected):
                base = (model or serial).strip() or serial
                current = self.device_names.get(serial, base) or base

                card = ctk.CTkFrame(
                    list_frame, fg_color="#101D2F", corner_radius=12,
                    border_width=1, border_color=BORDER, height=92
                )
                card.grid(row=row, column=0, sticky="ew", padx=3, pady=4)
                card.grid_propagate(False)
                card.grid_columnconfigure(0, minsize=32, weight=0)
                card.grid_columnconfigure(1, minsize=250, weight=1)
                card.grid_columnconfigure(2, minsize=320, weight=0)
                card.grid_rowconfigure(0, weight=1)

                ctk.CTkLabel(
                    card, text="●", width=20,
                    font=ctk.CTkFont(size=12, weight="bold"), text_color=GREEN
                ).grid(row=0, column=0, padx=(8, 3), pady=4)

                name_info = ctk.CTkFrame(card, fg_color="transparent")
                name_info.grid(row=0, column=1, sticky="nsew", padx=(4, 8), pady=7)
                ctk.CTkLabel(
                    name_info, text=current, anchor="center", justify="center",
                    font=ctk.CTkFont(size=15, weight="bold"), text_color=TEXT
                ).pack(fill="x", expand=True, pady=(4, 0))
                ctk.CTkLabel(
                    name_info, text=f"ADB Emulator: {serial}", anchor="center", justify="center",
                    font=ctk.CTkFont(family="Consolas", size=14, weight="bold"), text_color=SUBTLE
                ).pack(fill="x", expand=True, pady=(0, 4))

                entry = ctk.CTkEntry(
                    card, width=320, height=38, corner_radius=9,
                    fg_color="#07101B", border_color="#4A6790", border_width=1,
                    font=ctk.CTkFont(size=14, weight="bold"), text_color=TEXT,
                    placeholder_text="Device name", placeholder_text_color="#7185A1", justify="center"
                )
                entry.insert(0, current)
                entry.grid(row=0, column=2, sticky="e", padx=(4, 12), pady=4)
                entries[serial] = (entry, current)

        footer = ctk.CTkFrame(shell, fg_color="transparent")
        footer.grid(row=3, column=0, sticky="ew", padx=14, pady=(0, 10))
        footer.grid_columnconfigure(0, weight=1)

        def close_window():
            try:
                win.grab_release()
            except Exception:
                pass
            try:
                win.destroy()
            except Exception:
                pass
            self._device_names_window = None

        def save_names():
            changed = False
            for serial, (entry, _old) in entries.items():
                new_name = entry.get().strip()
                if not new_name:
                    messagebox.showwarning(
                        "Invalid Name", "Device names cannot be empty.", parent=win
                    )
                    entry.focus_set()
                    return
                if self.device_names.get(serial) != new_name:
                    self.device_names[serial] = new_name
                    changed = True

            if self._save_device_names():
                self._update_device_selector(
                    [(s, m) for s, m in self.connected_devices.items()],
                    self.device_serial,
                )
                selected_name = self.device_names.get(self.device_serial, self.device_serial)
                self.selected_device_name = selected_name or ""
                self.device_selector_var.set(selected_name or "No device")
                self._set_status("Device names saved successfully", "ok")
                close_window()
            else:
                messagebox.showerror(
                    "Save Error",
                    "The names could not be saved to device_names.json.",
                    parent=win
                )

        ctk.CTkButton(
            footer, text="Cancel", width=125, height=44, corner_radius=11,
            fg_color="#182A40", hover_color="#284566",
            font=ctk.CTkFont(size=12, weight="bold"), command=close_window
        ).pack(side="right", padx=(8, 0))
        ctk.CTkButton(
            footer, text="✓  Save Names", width=190, height=44, corner_radius=11,
            fg_color=BLUE, hover_color=BLUE_HOVER,
            font=ctk.CTkFont(size=15, weight="bold"), command=save_names
        ).pack(side="right")

        win.protocol("WM_DELETE_WINDOW", close_window)
        win.bind("<Escape>", lambda _e: close_window())
        win.bind("<Control-s>", lambda _e: save_names())
        if entries:
            first_entry = next(iter(entries.values()))[0]
            win.after(80, first_entry.focus_set)

    def _on_devices_inner_configure(self, _event=None):
        self.devices_canvas.configure(scrollregion=self.devices_canvas.bbox("all"))

    def _device_point_inside(self, x_root, y_root):
        try:
            widget = self.winfo_containing(x_root, y_root)
            return widget is not None and (widget == self.devices_list or str(widget).startswith(str(self.devices_list)))
        except Exception:
            return False

    def _device_mousewheel(self, event):
        try:
            if not self._device_point_inside(event.x_root, event.y_root):
                return
            delta = getattr(event, "delta", 0)
            if event.num == 4:
                delta = 120
            elif event.num == 5:
                delta = -120
            if not delta:
                return
            units = -1 if delta > 0 else 1
            self.devices_canvas.xview_scroll(units, "units")
            return "break"
        except Exception:
            return

    def _device_canvas_coords(self, event):
        x = event.x_root - self.devices_canvas.winfo_rootx()
        y = event.y_root - self.devices_canvas.winfo_rooty()
        return self.devices_canvas.canvasx(x), self.devices_canvas.canvasy(y)

    def _device_pan_start(self, event):
        x, y = self._device_canvas_coords(event)
        self.devices_canvas.scan_mark(x, y)
        self._device_drag_active = True

    def _device_pan_move(self, event):
        if getattr(self, "_device_drag_active", False):
            x, y = self._device_canvas_coords(event)
            self.devices_canvas.scan_dragto(x, y, gain=1)
            return "break"

    def _device_pan_end(self, _event=None):
        self._device_drag_active = False

    def _bind_device_widget_scroll(self, widget, allow_drag=True):
        for seq in ("<MouseWheel>", "<Shift-MouseWheel>", "<Button-4>", "<Button-5>"):
            widget.bind(seq, self._device_mousewheel, add="+")
        if allow_drag:
            widget.bind("<ButtonPress-1>", self._device_pan_start, add="+")
            widget.bind("<B1-Motion>", self._device_pan_move, add="+")
            widget.bind("<ButtonRelease-1>", self._device_pan_end, add="+")

    def _manual_device_refresh(self):
        self._last_signature = None
        self._last_details_time = 0
        self._set_status("Refreshing connected devices…")

    def _update_device_selector(self, device_data, selected_serial):
        for widget in self.devices_inner.winfo_children():
            widget.destroy()

        count = len(device_data)
        self.devices_count_lbl.configure(text=f"{count} device" + ("s" if count != 1 else ""))

        if not device_data:
            self.device_empty_lbl = ctk.CTkLabel(
                self.devices_inner,
                text="No Android device connected",
                font=ctk.CTkFont(size=14, weight="bold"),
                text_color=MUTED,
            )
            self.device_empty_lbl.grid(row=0, column=0, padx=14, pady=20)
            self.devices_canvas.xview_moveto(0)
            return

        for col, (serial, model) in enumerate(device_data):
            base = (model or serial).strip() or serial
            display_name = self.device_names.get(serial, base) or base
            is_selected = serial == selected_serial
            name_font = ctk.CTkFont(size=16, weight="bold")
            try:
                text_width = int(name_font.measure(display_name))
            except Exception:
                text_width = max(70, len(display_name) * 9)
            card_width = max(150, min(360, text_width + 68))

            card = ctk.CTkFrame(
                self.devices_inner,
                fg_color="#183C66" if is_selected else "#101D2F",
                corner_radius=10,
                border_width=0,
                border_color="#4D9EFF" if is_selected else BORDER,
                width=card_width,
                height=82,
            )
            card.grid(row=0, column=col, padx=4, pady=8)
            card.grid_propagate(False)
            card.grid_columnconfigure(1, weight=1)
            card.grid_rowconfigure(0, weight=1)

            dot = ctk.CTkLabel(
                card, text="●", width=18,
                font=ctk.CTkFont(size=14, weight="bold"),
                text_color=GREEN,
            )
            dot.grid(row=0, column=0, padx=(9, 5), pady=0, sticky="ns")

            name = ctk.CTkLabel(
                card, text=display_name, anchor="center", justify="center",
                font=name_font,
                text_color=TEXT,
            )
            name.grid(row=0, column=1, sticky="nsew", padx=(1, 3), pady=0)

            check = ctk.CTkLabel(
                card, text="✓" if is_selected else "", width=22,
                font=ctk.CTkFont(size=16, weight="bold"),
                text_color="#83C1FF",
            )
            check.grid(row=0, column=2, padx=(2, 7), pady=0, sticky="ns")

            def select(_event=None, s=serial):
                self._on_device_serial_selected(s)

            for widget in (card, dot, name, check):
                widget.bind("<Button-1>", select, add="+")
                self._bind_device_widget_scroll(widget, allow_drag=True)
                if not is_selected:
                    widget.bind(
                        "<Enter>",
                        lambda _e, c=card: c.configure(fg_color=CARD_HOVER, border_color="#355D88"),
                        add="+",
                    )
                    widget.bind(
                        "<Leave>",
                        lambda _e, c=card: c.configure(fg_color="#101D2F", border_color=BORDER),
                        add="+",
                    )

        self.devices_inner.update_idletasks()
        self.devices_canvas.configure(scrollregion=self.devices_canvas.bbox("all"))

        selected_name = self.device_names.get(selected_serial, selected_serial)
        self.selected_device_name = selected_name or ""
        self.device_selector_var.set(selected_name or "No device")

    def _on_device_serial_selected(self, serial):
        if not serial or serial == self.device_serial:
            return

        self.device_serial = serial
        self.fake_call_active = False
        self.fake_call_serial = ""
        self.btn_real_call.configure(text="☎   CALL", fg_color="#16A34A", hover_color="#22C55E")
        self._last_details_time = 0
        self._last_details_serial = ""
        self._set_device_state(True, "Switching…")
        self._set_root_state(False, "Checking…")
        display_name = self.device_names.get(serial, serial)
        self._set_status(f"Switched to {display_name}")
        self._set_device_details({
            "brand": "…",
            "manufacturer": "…",
            "model": display_name,
            "device": "…",
            "android": "…",
            "api": "…",
            "serial": serial,
            "adb": "Online",
            "root": "Checking…",
        })
        self._update_device_selector(
            [(s, m) for s, m in self.connected_devices.items()],
            serial,
        )

    # ========================================================
    # Device monitoring
    # ========================================================
    def _check_target_app(self, serial):
        try:
            result = subprocess.run(
                [self.adb_path, "-s", serial, "shell", "pm", "path", self.target_pkg_var.get().strip() or DEFAULT_TELEGRAM_PACKAGE],
                capture_output=True,
                text=True,
                timeout=5,
                creationflags=safe_creationflags(),
            )
            installed = result.returncode == 0 and bool(result.stdout.strip()) and "package:" in result.stdout
        except Exception:
            installed = False
        self.after(0, lambda ok=installed: self._set_target_app_state(ok))
        return installed

    def _device_monitor_loop(self):
        while not self._closed and not self._monitor_stop.is_set():
            try:
                if not shutil.which("adb") and self.adb_path == "adb":
                    self.after(0, lambda: self._set_device_state(False, "ADB Missing"))
                    self.after(0, lambda: self._set_root_state(False, "Denied"))
                    self.after(0, lambda: self._set_target_app_state(False))
                    self.after(0, lambda: self._set_status("ADB was not found in PATH", "error"))
                    self._monitor_stop.wait(3)
                    continue

                result = subprocess.run(
                    [self.adb_path, "devices"],
                    capture_output=True,
                    text=True,
                    timeout=6,
                    creationflags=safe_creationflags(),
                )

                serials = []
                for line in result.stdout.splitlines():
                    parts = line.strip().split()
                    if len(parts) >= 2 and parts[1] == "device":
                        serials.append(parts[0])

                telegram_installed = False
                check_serial = self.device_serial if self.device_serial in serials else (serials[0] if serials else "")
                if check_serial:
                    try:
                        pkg_result = subprocess.run(
                            [self.adb_path, "-s", check_serial, "shell", "pm", "path", DEFAULT_TELEGRAM_PACKAGE],
                            capture_output=True, text=True, timeout=4, creationflags=safe_creationflags(),
                        )
                        telegram_installed = pkg_result.returncode == 0 and bool(pkg_result.stdout.strip())
                    except Exception:
                        telegram_installed = False
                else:
                    telegram_installed = False
                self.after(0, lambda installed=telegram_installed: self._set_target_app_state(installed))

                device_data = []
                for serial in serials:
                    try:
                        model_result = subprocess.run(
                            [self.adb_path, "-s", serial, "shell", "getprop", "ro.product.model"],
                            capture_output=True,
                            text=True,
                            timeout=4,
                            creationflags=safe_creationflags(),
                        )
                        model = model_result.stdout.strip() or serial
                    except Exception:
                        model = serial
                    device_data.append((serial, model))
                    self.device_names.setdefault(serial, model)

                signature = tuple(device_data)
                current_serial = self.device_serial if self.device_serial in serials else (serials[0] if serials else "")

                if signature != self._last_signature or current_serial != self.device_serial:
                    self._last_signature = signature
                    self.connected_devices = {serial: model for serial, model in device_data}
                    self.device_serial = current_serial
                    self._last_details_time = 0
                    self._last_details_serial = ""
                    self.after(0, lambda dd=device_data, cs=current_serial: self._update_device_selector(dd, cs))
                    if device_data:
                        chosen = self.device_names.get(current_serial, current_serial)
                        self.after(0, lambda n=chosen: self._set_status(f"Connected: {n}", "ok"))
                        self.after(0, lambda: self._set_device_state(True, "Online"))
                    else:
                        self.fake_call_active = False
                        self.fake_call_serial = ""
                        self.after(0, lambda: self.btn_real_call.configure(text="☎   CALL", fg_color="#16A34A", hover_color="#22C55E"))
                        self.after(0, lambda: self._set_device_state(False, "Offline"))
                        self.after(0, lambda: self._set_root_state(False, "Denied"))
                        self.after(0, lambda: self._set_target_app_state(False))
                        self.after(0, lambda: self._set_device_details({
                            "brand": "—", "manufacturer": "—", "model": "—", "device": "—",
                            "android": "—", "api": "—", "serial": "—", "adb": "Offline", "root": "Unavailable"
                        }))
                        self.after(0, lambda: self._set_status("No Android device connected", "warn"))

                if not current_serial:
                    self.after(0, lambda: self._set_target_app_state(False))
                    self._monitor_stop.wait(3)
                    continue

                self._check_target_app(current_serial)

                root_result = subprocess.run(
                    [self.adb_path, "-s", current_serial, "shell", "su", "-c", "id"],
                    capture_output=True,
                    text=True,
                    timeout=5,
                    creationflags=safe_creationflags(),
                )
                granted = root_result.returncode == 0 and "uid=0" in root_result.stdout
                self.after(0, lambda g=granted: self._set_root_state(g, "Granted" if g else "Denied"))
                self.after(0, lambda: self._set_device_state(True, "Online"))

                now = time.time()
                if current_serial != self._last_details_serial or now - self._last_details_time >= 8:
                    self._last_details_serial = current_serial
                    self._last_details_time = now
                    details = self._read_device_details(current_serial, granted)
                    self.after(0, lambda d=details: self._set_device_details(d))

            except Exception as exc:
                if not self._closed:
                    msg = str(exc)
                    self.after(0, lambda m=msg: self._set_status(f"ADB monitor error: {m}", "error"))

            self._monitor_stop.wait(3)

    def _read_device_details(self, serial, granted):
        def prop(name):
            try:
                result = subprocess.run(
                    [self.adb_path, "-s", serial, "shell", "getprop", name],
                    capture_output=True,
                    text=True,
                    timeout=4,
                    creationflags=safe_creationflags(),
                )
                return result.stdout.strip() or "Unknown"
            except Exception:
                return "Unknown"

        return {
            "brand": prop("ro.product.brand"),
            "manufacturer": prop("ro.product.manufacturer"),
            "model": prop("ro.product.model"),
            "device": prop("ro.product.device"),
            "android": prop("ro.build.version.release"),
            "api": prop("ro.build.version.sdk"),
            "serial": serial,
            "adb": "Online",
            "root": "Granted" if granted else "Denied",
        }

    # ========================================================
    # Android actions
    # ========================================================
    def _run_shell(self, command, success_message):
        if not self.device_serial:
            self._set_status("No device selected", "error")
            return
        serial = self.device_serial
        threading.Thread(
            target=self._run_shell_worker,
            args=(serial, command, success_message),
            daemon=True,
        ).start()

    def _run_shell_worker(self, serial, command, success_message):
        try:
            result = subprocess.run(
                [self.adb_path, "-s", serial, "shell", "su", "-c", command],
                capture_output=True,
                text=True,
                timeout=15,
                creationflags=safe_creationflags(),
            )
            if result.returncode == 0:
                self.after(0, lambda: self._set_status(f"✓ {success_message}", "ok"))
            else:
                error = (result.stderr or result.stdout).strip() or "Command failed"
                self.after(0, lambda e=error: self._set_status(f"✕ {e}", "error"))
        except Exception as exc:
            self.after(0, lambda e=str(exc): self._set_status(f"✕ {e}", "error"))

    def action_open(self):
        pkg = self.target_pkg_var.get().strip()
        if pkg:
            self._run_shell(
                f"monkey -p {pkg} -c android.intent.category.LAUNCHER 1",
                f"Opened {self.target_name_var.get()}",
            )

    def action_open_telegram(self):
        """Open Telegram Desktop on this Windows PC (not Telegram on the Android device)."""
        def worker():
            try:
                if os.name != "nt":
                    raise RuntimeError("Telegram Desktop launch is supported on Windows only")

                # Prefer the registered Telegram protocol; Windows routes it to Telegram Desktop.
                try:
                    os.startfile("tg://")
                    self.after(0, lambda: self._set_status("✓ Opening Telegram Desktop on Windows", "ok"))
                    return
                except Exception:
                    pass

                # Fallback for common per-user and machine-wide installation locations.
                candidates = [
                    os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Telegram Desktop", "Telegram.exe"),
                    os.path.join(os.environ.get("APPDATA", ""), "Telegram Desktop", "Telegram.exe"),
                    os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Telegram Desktop", "Telegram.exe"),
                    os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"), "Telegram Desktop", "Telegram.exe"),
                ]
                exe = next((path for path in candidates if path and os.path.isfile(path)), None)
                if exe:
                    subprocess.Popen([exe], creationflags=safe_creationflags())
                    self.after(0, lambda: self._set_status("✓ Opening Telegram Desktop on Windows", "ok"))
                    return

                raise RuntimeError("Telegram Desktop was not found. Install it or register the tg:// protocol.")
            except Exception as exc:
                self.after(0, lambda e=str(exc): self._set_status(f"✕ Could not open Telegram Desktop: {e}", "error"))

        threading.Thread(target=worker, daemon=True, name="OpenTelegramDesktop").start()

    def action_logout(self):
        """Start Telegram logout in a worker thread; existing actions remain independent."""
        serial = self.device_serial
        if not serial or not self.device_online:
            self._set_status("Connect an Android device before logging out", "error")
            return
        if self._logout_running:
            return
        self._logout_running = True
        self.btn_logout.configure(state="disabled")
        pkg = self.target_pkg_var.get().strip() or DEFAULT_TELEGRAM_PACKAGE
        threading.Thread(
            target=self._telegram_logout_worker,
            args=(serial, pkg),
            daemon=True,
            name=f"TelegramLogout-{serial}",
        ).start()

    def _telegram_logout_worker(self, serial, pkg):
        """Navigate Telegram's UI and perform its visible Log out confirmation."""
        try:
            self.after(0, lambda: self._set_status("Opening Telegram for logout...", "info"))

            # Do not wrap `monkey` in `sh -c`: on some ADB/su shell combinations,
            # the nested shell consumes the remaining tokens as positional arguments
            # and starts monkey with args: []. Pass each argument directly to adb.
            def logout_foreground():
                for tail in (("dumpsys", "window"), ("dumpsys", "activity", "activities")):
                    try:
                        probe = subprocess.run(
                            [self.adb_path, "-s", serial, "shell", *tail],
                            capture_output=True, text=True, encoding="utf-8", errors="replace",
                            timeout=4, creationflags=safe_creationflags(),
                        )
                        output = (probe.stdout or "") + "\n" + (probe.stderr or "")
                        low = output.lower()
                        # Prefer the focused-window lines where available; retain a
                        # package-presence fallback for Android ROMs with different formats.
                        focus_lines = "\n".join(
                            line for line in output.splitlines()
                            if "mcurrentfocus" in line.lower()
                            or "mfocusedapp" in line.lower()
                            or "topresumedactivity" in line.lower()
                        ).lower()
                        if pkg.lower() in (focus_lines or low):
                            return True
                    except Exception:
                        continue
                return False

            if not logout_foreground():
                launch = subprocess.run(
                    [self.adb_path, "-s", serial, "shell", "monkey", "-p", pkg,
                     "-c", "android.intent.category.LAUNCHER", "1"],
                    capture_output=True, text=True, encoding="utf-8", errors="replace",
                    timeout=12, creationflags=safe_creationflags(),
                )
                launch_detail = ((launch.stderr or "") + "\n" + (launch.stdout or "")).strip()
                if launch.returncode != 0 or "usage: monkey" in launch_detail.lower():
                    # Fallback launcher that does not rely on monkey's argument parser.
                    fallback = subprocess.run(
                        [self.adb_path, "-s", serial, "shell", "am", "start", "-a",
                         "android.intent.action.MAIN", "-c", "android.intent.category.LAUNCHER",
                         "-p", pkg],
                        capture_output=True, text=True, encoding="utf-8", errors="replace",
                        timeout=12, creationflags=safe_creationflags(),
                    )
                    fallback_detail = ((fallback.stderr or "") + "\n" + (fallback.stdout or "")).strip()
                    if fallback.returncode != 0 or "error" in fallback_detail.lower():
                        raise RuntimeError(
                            f"Could not open Telegram ({pkg}). monkey: {launch_detail or launch.returncode}; "
                            f"am start: {fallback_detail or fallback.returncode}"
                        )

                deadline = time.monotonic() + 15
                while time.monotonic() < deadline and not logout_foreground():
                    time.sleep(0.35)
                if not logout_foreground():
                    raise RuntimeError(f"Telegram launch was sent, but it did not become the foreground app ({pkg})")
                time.sleep(1.0)

            self.after(0, lambda: self._set_status("Opening Telegram Settings...", "info"))
            if not self._workflow_find_and_tap(
                serial,
                ["settings", "تنظیمات"],
                timeout=18,
                interval=0.20,
                exclude_markers=["settings search", "search settings"],
            ):
                current = self._workflow_dump_ui(serial, force=True)
                summary = " | ".join(
                    (n.attrib.get("text") or n.attrib.get("content-desc") or "").strip()
                    for n in ET.fromstring(current).iter("node")
                    if (n.attrib.get("text") or n.attrib.get("content-desc") or "").strip()
                )[:350] if current else "UI hierarchy unavailable"
                raise RuntimeError("Telegram Settings button was not found. Screen: " + summary)
            time.sleep(0.9)

            # Prefer the real accessible overflow/three-dot control. On builds that do
            # not expose its label, use the standard top-right toolbar position.
            overflow_clicked = self._workflow_find_and_tap(
                serial,
                ["more options", "overflow", "گزینه‌های بیشتر", "گزینه های بیشتر", "بیشتر"],
                timeout=3.5,
                interval=0.15,
            )
            if not overflow_clicked:
                width, height = self._workflow_screen_size(serial)
                fallback = (int(width * 0.955), int(height * 0.055))
                if not self._workflow_tap_point(serial, fallback):
                    raise RuntimeError("Telegram three-dot menu could not be opened")
                self._log(f"Logout: tapped top-right three-dot fallback at {fallback}", "warning")
            time.sleep(0.6)

            self.after(0, lambda: self._set_status("Selecting Telegram Log out...", "info"))
            menu_logout = self._workflow_find_and_tap(
                serial,
                ["log out", "logout", "خروج از حساب", "خروج"],
                timeout=8,
                interval=0.15,
                exclude_markers=["log out of other devices"],
            )
            if not menu_logout:
                raise RuntimeError("Log out was not found in Telegram's three-dot menu")
            self._log("Logout: selected Log out from the menu", "info")
            time.sleep(0.8)

            # Telegram normally shows one confirmation dialog. Some variants show
            # an additional confirmation; tap it only if a new visible Log out
            # action remains after the first confirmation.
            confirmation_screen_xml = self._workflow_dump_ui(serial, force=True)
            confirmation_clicked = self._workflow_find_and_tap(
                serial,
                ["log out", "logout", "خروج از حساب", "خروج"],
                timeout=7,
                interval=0.15,
                exclude_markers=["log out of other devices"],
            )
            if not confirmation_clicked:
                raise RuntimeError("Telegram logout confirmation button was not found")
            self._log("Logout: confirmed Log out", "info")
            time.sleep(1.0)

            # A few Telegram variants show a second, separate Log out confirmation.
            # Only tap it when the screen has actually changed and another visible
            # Log out control is still present; standard Telegram exits after step 2.
            after_first_confirm_xml = self._workflow_dump_ui(serial, force=True)
            screen_changed = bool(after_first_confirm_xml and after_first_confirm_xml != confirmation_screen_xml)
            if screen_changed:
                extra_logout_node = self._workflow_find_node(
                    serial,
                    ["log out", "logout", "خروج از حساب"],
                    timeout=1.2,
                    interval=0.15,
                )
                if extra_logout_node:
                    final_confirm = self._workflow_find_and_tap(
                        serial,
                        ["log out", "logout", "خروج از حساب"],
                        timeout=2.5,
                        interval=0.15,
                        exclude_markers=["log out of other devices"],
                    )
                    if not final_confirm:
                        raise RuntimeError("The additional Log out confirmation was visible but could not be clicked")
                    self._log("Logout: completed the additional Log out confirmation", "info")

            time.sleep(1.0)
            self.after(0, lambda: self._set_status("✓ Telegram logout action completed", "ok"))
        except Exception as exc:
            error_text = str(exc)
            self._log(f"Telegram logout failed: {error_text}", "error")
            self.after(0, lambda e=error_text: self._set_status(f"✕ Telegram logout failed: {e}", "error"))
        finally:
            self._logout_running = False
            try:
                self.after(0, self._refresh_action_state)
            except Exception:
                pass

    def action_open_nord(self):
        serial = self.device_serial
        if not serial or not self.device_online:
            return

        def worker():
            try:
                root_cmd = f"monkey -p {shlex.quote(NORDVPN_PACKAGE)} -c android.intent.category.LAUNCHER 1"
                result = subprocess.run(
                    [self.adb_path, "-s", serial, "shell", "su", "-c", root_cmd],
                    capture_output=True,
                    text=True,
                    timeout=15,
                    creationflags=safe_creationflags(),
                )
                if result.returncode == 0:
                    self.after(0, lambda: self._set_status(
                        f"✓ Opened Nord ({NORDVPN_PACKAGE})", "ok"
                    ))
                else:
                    error = (result.stderr or result.stdout).strip() or "Could not open Nord"
                    self.after(0, lambda e=error: self._set_status(f"✕ {e}", "error"))
            except Exception as exc:
                self.after(0, lambda e=str(exc): self._set_status(f"✕ {e}", "error"))

        threading.Thread(target=worker, daemon=True).start()

    def action_stop(self):
        pkg = self.target_pkg_var.get().strip()
        if not pkg or not self.device_serial:
            return
        serial = self.device_serial
        app_name = self.target_name_var.get().strip() or pkg
        threading.Thread(
            target=self._manual_force_stop_via_app_info,
            args=(serial, pkg, app_name),
            daemon=True,
        ).start()

    def _manual_force_stop_via_app_info(self, serial, pkg, app_name):
        try:
            start_cmd = (
                "am start -a android.settings.APPLICATION_DETAILS_SETTINGS "
                f"-d package:{shlex.quote(pkg)}"
            )
            start = subprocess.run(
                [self.adb_path, "-s", serial, "shell", "su", "-c", start_cmd],
                capture_output=True, text=True, timeout=10,
                creationflags=safe_creationflags(),
            )
            if start.returncode != 0:
                raise RuntimeError((start.stderr or start.stdout).strip() or "Could not open App Info")

            force_markers = {
                "force stop", "force-stop", "force_stop",
                "stop app", "توقف اجباری", "اجبار به توقف", "توقف اجباری برنامه",
            }
            confirm_markers = {
                "ok", "okay", "force stop", "stop app",
                "توقف اجباری", "اجبار به توقف", "باشه", "تایید", "تأیید",
            }

            def dump_ui():
                # Shared reader: uses uiautomator2 when active, otherwise the standard dump.
                return self._workflow_dump_ui(serial, force=True)

            def bounds_center(bounds):
                nums = [int(x) for x in re.findall(r"\d+", bounds or "")]
                if len(nums) != 4:
                    return None
                return (nums[0] + nums[2]) // 2, (nums[1] + nums[3]) // 2

            def tap_point(point):
                if not point:
                    return False
                x, y = point
                r = subprocess.run(
                    [self.adb_path, "-s", serial, "shell", "input", "tap", str(x), str(y)],
                    capture_output=True, text=True, timeout=5,
                    creationflags=safe_creationflags(),
                )
                return r.returncode == 0

            def find_and_tap(markers, prefer_clickable=True):
                xml = dump_ui()
                if not xml:
                    return False
                try:
                    root = ET.fromstring(xml)
                except ET.ParseError:
                    return False

                nodes = list(root.iter("node"))
                parent_map = {child: parent for parent in nodes for child in list(parent)}

                def node_score(node):
                    text = (node.attrib.get("text") or "").strip().lower()
                    desc = (node.attrib.get("content-desc") or "").strip().lower()
                    rid = (node.attrib.get("resource-id") or "").strip().lower()
                    hit = any(m in text for m in markers) or any(m in desc for m in markers)
                    if not hit:
                        return -1
                    score = 0
                    if any(m == text for m in markers) or any(m == desc for m in markers):
                        score += 100
                    if prefer_clickable and node.attrib.get("clickable", "false") == "true":
                        score += 40
                    if node.attrib.get("enabled", "true") == "true":
                        score += 20
                    if rid:
                        score += 1
                    return score

                candidates = sorted(
                    ((node_score(n), n) for n in nodes),
                    key=lambda pair: pair[0], reverse=True,
                )

                for score, node in candidates:
                    if score < 0:
                        break
                    point = bounds_center(node.attrib.get("bounds"))
                    if tap_point(point):
                        return True
                    cur = parent_map.get(node)
                    for _ in range(5):
                        if cur is None:
                            break
                        if (
                            cur.attrib.get("clickable", "false") == "true"
                            and cur.attrib.get("enabled", "true") == "true"
                        ):
                            if tap_point(bounds_center(cur.attrib.get("bounds"))):
                                return True
                        cur = parent_map.get(cur)
                return False

            clicked = False
            for _ in range(20):
                if find_and_tap(force_markers):
                    clicked = True
                    break
                time.sleep(0.2)
            if not clicked:
                raise RuntimeError("Could not tap the Force Stop button in Android App Info")

            confirmed = False
            for _ in range(15):
                if find_and_tap(confirm_markers, prefer_clickable=True):
                    confirmed = True
                    break
                time.sleep(0.2)
            if not confirmed:
                raise RuntimeError("Force Stop confirmation button was not found")

            time.sleep(1.2)
            open_cmd = f"monkey -p {shlex.quote(pkg)} -c android.intent.category.LAUNCHER 1"
            open_result = subprocess.run(
                [self.adb_path, "-s", serial, "shell", "su", "-c", open_cmd],
                capture_output=True, text=True, timeout=8,
                creationflags=safe_creationflags(),
            )
            if open_result.returncode != 0:
                error = (open_result.stderr or open_result.stdout).strip() or "Could not reopen Telegram"
                raise RuntimeError(f"Force Stop succeeded, but Open failed: {error}")

            self._red_button_complete_telegram_setup(serial)
            self.after(0, lambda: self._set_status(
                f"✓ Force stopped, opened, and completed Telegram setup for {app_name}", "ok"
            ))
        except Exception as exc:
            self.after(0, lambda e=str(exc): self._set_status(f"✕ {e}", "error"))

    def _red_button_complete_telegram_setup(self, serial):
        """Complete first-run name, information and permission screens for the red button only."""
        def shell(*args, timeout=8):
            result = subprocess.run(
                [self.adb_path, "-s", serial, "shell", *args],
                capture_output=True, text=True, timeout=timeout,
                creationflags=safe_creationflags(),
            )
            self._workflow_xml_cache.pop(serial, None)
            if result.returncode != 0:
                detail = (result.stderr or result.stdout).strip() or "ADB command failed"
                raise RuntimeError(f"ADB {' '.join(args)} failed: {detail}")
            return result

        def parse_nodes(xml):
            if not xml:
                return []
            try:
                return list(ET.fromstring(xml).iter("node"))
            except ET.ParseError:
                return []

        def editable_name_field(nodes):
            candidates = []
            for node in nodes:
                attrs = node.attrib
                cls = (attrs.get("class") or "").lower()
                rid = (attrs.get("resource-id") or "").lower()
                hint = (attrs.get("hint-text") or "").lower()
                label = " ".join((attrs.get("text") or "", attrs.get("content-desc") or "", rid, hint)).lower()
                is_editable = (
                    "edittext" in cls
                    or attrs.get("editable", "false").lower() == "true"
                    or "textinput" in cls
                )
                if not is_editable or attrs.get("enabled", "true") != "true":
                    continue
                if attrs.get("visible-to-user", "true") == "false":
                    continue
                if any(x in label for x in ("last name", "phone", "email", "password", "search")):
                    continue
                point = self._workflow_bounds_center(attrs.get("bounds"))
                if not point:
                    continue
                score = 10
                if any(x in label for x in ("first name", "firstname", "your name", "name")):
                    score += 100
                if attrs.get("focused", "false") == "true":
                    score += 5
                candidates.append((score, point))
            return max(candidates, key=lambda item: item[0])[1] if candidates else None

        def ui_summary(xml):
            vals = []
            for node in parse_nodes(xml):
                val = (node.attrib.get("text") or node.attrib.get("content-desc") or "").strip()
                if val and val not in vals:
                    vals.append(val)
                if len(vals) >= 12:
                    break
            return " | ".join(vals)[:450] or "UI text unavailable"

        # Wait until the first-launch name form is ready; do not tap a field before it is visible.
        deadline = time.monotonic() + 40
        field_bounds = None
        last_xml = ""
        while time.monotonic() < deadline:
            last_xml = self._workflow_dump_ui(serial, force=True)
            field_bounds = editable_name_field(parse_nodes(last_xml))
            if field_bounds:
                break
            time.sleep(0.35)
        if not field_bounds:
            # On some runs the name form has already been completed and the app is
            # waiting directly on its information/terms page or permission prompts.
            low = (last_xml or "").lower()
            info_markers = ("accept", "i agree", "agree", "پذیرفتن", "قبول", "موافقم")
            permission_markers = ("allow", "not now", "permission_allow_button", "don't allow", "deny")
            if any(marker in low for marker in info_markers):
                if not self._workflow_find_and_tap(
                    serial,
                    ["i accept", "accept", "i agree", "agree", "پذیرفتن", "قبول", "موافقم"],
                    timeout=8,
                    interval=0.2,
                ):
                    raise RuntimeError(
                        "Information page was detected, but its Accept button could not be clicked. Screen: "
                        + ui_summary(last_xml)
                    )
                time.sleep(1.0)
            elif not any(marker in low for marker in permission_markers):
                raise RuntimeError(
                    "Name field did not appear after opening the app. Current screen: " + ui_summary(last_xml)
                )
        else:
            if not self._workflow_tap_point(serial, field_bounds):
                raise RuntimeError("Could not focus the name field")
            time.sleep(0.45)  # let Android open the keyboard and assign focus

            # A short, readable, random four-letter name.
            names = ("Mira", "Lora", "Nora", "Liam", "Aria", "Milo", "Evan", "Iris", "Owen", "Zara")
            random_name = names[os.urandom(1)[0] % len(names)]

            # Clear any pre-filled value, then type. Keep this in one shell transaction.
            clear_keys = "; ".join(["input keyevent 67"] * 32)
            shell("sh", "-c", f"input keyevent 123; {clear_keys}", timeout=5)
            shell("input", "text", random_name, timeout=5)
            time.sleep(0.8)

            # Verify the field received the value when the UI exposes its text.
            typed_xml = self._workflow_dump_ui(serial, force=True)
            typed_nodes = parse_nodes(typed_xml)
            exposed_values = [
                (n.attrib.get("text") or "").strip()
                for n in typed_nodes
                if "edittext" in (n.attrib.get("class") or "").lower()
            ]
            if exposed_values and not any(v == random_name for v in exposed_values if v):
                raise RuntimeError(
                    f"Could not verify that the name '{random_name}' was entered. Field values: {exposed_values[:3]}"
                )

            # The user needs the actual Enter/Next key on the visible Android keyboard
            # tapped. ADB KEYCODE_ENTER can be ignored by some IMEs, so locate the IME
            # action key in the live hierarchy and tap its screen bounds instead.
            def tap_visible_keyboard_enter(press_number):
                width, height = self._workflow_screen_size(serial)
                action_labels = {
                    "enter", "next", "done", "go", "return", "send",
                    "بعدی", "انجام شد", "برو", "ارسال", "✓", "↵",
                }
                deadline = time.monotonic() + 4.0
                while time.monotonic() < deadline:
                    xml = self._workflow_dump_ui(serial, force=True)
                    candidates = []
                    for node in parse_nodes(xml):
                        attrs = node.attrib
                        text_value = (attrs.get("text") or "").strip().lower()
                        desc_value = (attrs.get("content-desc") or "").strip().lower()
                        rid_value = (attrs.get("resource-id") or "").strip().lower()
                        labels = {text_value, desc_value}
                        is_action = bool(labels & action_labels) or any(
                            token in rid_value for token in ("ime_action", "key_enter", "key_next", "key_done")
                        )
                        if not is_action:
                            continue
                        point = self._workflow_bounds_center(attrs.get("bounds"))
                        if not point:
                            continue
                        x, y = point
                        # IME action keys are on the lower-right part of the screen.
                        if y < height * 0.55 or x < width * 0.55:
                            continue
                        score = 0
                        package = (attrs.get("package") or "").lower()
                        cls = (attrs.get("class") or "").lower()
                        if any(token in package for token in ("inputmethod", "keyboard", "ime")):
                            score += 100
                        if any(token in cls for token in ("button", "imagebutton", "key")):
                            score += 30
                        if attrs.get("clickable", "false") == "true":
                            score += 20
                        if text_value in action_labels or desc_value in action_labels:
                            score += 10
                        candidates.append((score, point))
                    for _score, point in sorted(candidates, key=lambda item: item[0], reverse=True):
                        if self._workflow_tap_point(serial, point):
                            self._log(
                                f"Red button: tapped visible keyboard Enter/Next key ({press_number}/2) at {point}",
                                "info",
                            )
                            return True
                    time.sleep(0.15)

                # Some Android keyboards do not expose individual keys to UIAutomator.
                # In that case tap the standard lower-right IME action-key position.
                # The keyboard is known to be open because the name was just typed.
                fallback_point = (int(width * 0.92), int(height * 0.905))
                if self._workflow_tap_point(serial, fallback_point):
                    self._log(
                        f"Red button: tapped keyboard Enter/Next fallback ({press_number}/2) at {fallback_point}",
                        "warning",
                    )
                    return True
                return False

            # Press the keyboard's action key twice, independently, refreshing the
            # hierarchy after each tap because the first action may change the IME key.
            for press_number in (1, 2):
                if not tap_visible_keyboard_enter(press_number):
                    raise RuntimeError(
                        f"Could not tap the Android keyboard Enter/Next key ({press_number}/2). "
                        "The keyboard may not be visible or its action key could not be located."
                    )
                time.sleep(1.0)
                self._workflow_dump_ui(serial, force=True)

            # Wait for the information/terms page and accept only its explicit Accept/Agree action.
            accepted = False
            accept_deadline = time.monotonic() + 35
            while time.monotonic() < accept_deadline:
                xml = self._workflow_dump_ui(serial, force=True)
                low = (xml or "").lower()
                if any(token in low for token in ("accept", "i agree", "agree", "پذیرفتن", "قبول", "موافقم")):
                    accepted = self._workflow_find_and_tap(
                        serial,
                        ["i accept", "accept", "i agree", "agree", "پذیرفتن", "قبول", "موافقم"],
                        timeout=0.8,
                        interval=0.1,
                    )
                    if accepted:
                        break
                time.sleep(0.3)
            if not accepted:
                final_xml = self._workflow_dump_ui(serial, force=True)
                raise RuntimeError(
                    "The two Enter presses were sent, but the information-page Accept button was not detected. "
                    "Current screen: " + ui_summary(final_xml)
                )
            time.sleep(1.0)

        # First permission: allow notifications. This is a strict, separately checked action.
        allowed = self._workflow_find_and_tap(
            serial,
            ["permission_allow_button", "allow", "اجازه دادن"],
            timeout=22,
            interval=0.25,
            exclude_markers=["don't allow", "don’t allow", "not now", "deny", "رد", "فعلاً نه"],
        )
        if not allowed:
            current_xml = self._workflow_dump_ui(serial, force=True)
            low = (current_xml or "").lower()
            # If Android has already recorded the decision, no permission popup is expected again.
            if any(token in low for token in ("not now", "don't allow", "don’t allow", "deny")):
                raise RuntimeError("The first permission is still waiting; Allow was not clicked. Screen: " + ui_summary(current_xml))
            self._log("Red button: Allow prompt not shown (possibly already answered)", "warning")
        else:
            self._log("Red button: Allow clicked", "info")

        # Second permission: decline the lock-screen prompt using Not now / Deny.
        declined = self._workflow_find_and_tap(
            serial,
            ["not now", "don't allow", "don’t allow", "deny", "فعلاً نه", "اجازه نده"],
            timeout=18,
            interval=0.25,
        )
        if not declined:
            current_xml = self._workflow_dump_ui(serial, force=True)
            self._log(
                "Red button: second permission prompt not shown (possibly already answered). Screen: " + ui_summary(current_xml),
                "warning",
            )
        else:
            self._log("Red button: second permission declined", "info")

    def _confirm_clear_data(self, app_name, pkg):
        try:
            if self.device_serial:
                self._u2_prewarm(self.device_serial)   # hides the ~5 s service start while the number is typed
        except Exception:
            pass
        dialog = ctk.CTkToplevel(self)
        dialog.title("Clear TG & Change IP")
        dialog.geometry("600x515")
        dialog.minsize(600, 515)
        dialog.resizable(False, False)
        dialog.configure(fg_color="#0A1220")
        dialog.transient(self)
        dialog.grab_set()
        dialog.focus_force()
        dialog.protocol("WM_DELETE_WINDOW", dialog.destroy)
        dialog.grid_columnconfigure(0, weight=1)
        dialog.grid_rowconfigure(1, weight=1)

        header = ctk.CTkFrame(dialog, fg_color=SURFACE_2, corner_radius=0, height=70)
        header.grid(row=0, column=0, sticky="ew")
        header.grid_propagate(False)
        header.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(
            header,
            text="⚡",
            font=ctk.CTkFont(size=25, weight="bold"),
            text_color=AMBER,
        ).grid(row=0, column=0, padx=(22, 10), pady=18)
        ctk.CTkLabel(
            header,
            text="Clear TG & Change IP",
            font=ctk.CTkFont(size=19, weight="bold"),
            text_color=TEXT,
        ).grid(row=0, column=1, sticky="w", pady=18)

        body = ctk.CTkFrame(dialog, fg_color="transparent")
        body.grid(row=1, column=0, sticky="nsew", padx=25, pady=18)
        body.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            body,
            text="This will clear the Telegram app data and run the VPN → Telegram workflow for:",
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color=TEXT_2,
            justify="left",
            wraplength=545,
        ).grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(
            body,
            text=app_name,
            font=ctk.CTkFont(size=20, weight="bold"),
            text_color="#72B4FF",
        ).grid(row=1, column=0, sticky="w", pady=(5, 1))

        # Persistent Telegram number settings. Input is digits-only; the workflow adds +
        # before the saved country code when it reaches Telegram.
        number_card = ctk.CTkFrame(
            body,
            fg_color=INPUT,
            corner_radius=12,
            border_width=1,
            border_color=BORDER,
        )
        number_card.grid(row=2, column=0, sticky="ew", pady=(12, 0))
        number_card.grid_columnconfigure(1, weight=1)
        number_card.grid_columnconfigure(3, weight=3)

        ctk.CTkLabel(
            number_card,
            text="Telegram number",
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color=TEXT_2,
        ).grid(row=0, column=0, columnspan=4, sticky="w", padx=12, pady=(10, 7))

        ctk.CTkLabel(
            number_card,
            text="Country code",
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color=MUTED,
        ).grid(row=1, column=0, sticky="w", padx=(12, 6), pady=(0, 11))
        country_entry = ctk.CTkEntry(
            number_card,
            width=105,
            height=40,
            corner_radius=9,
            fg_color="#07101B",
            border_color="#3B5576",
            border_width=1,
            font=ctk.CTkFont(size=16, weight="bold"),
            justify="center",
            placeholder_text="49",
        )
        country_entry.grid(row=1, column=1, sticky="w", padx=(0, 10), pady=(0, 11))

        ctk.CTkLabel(
            number_card,
            text="Phone number",
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color=MUTED,
        ).grid(row=1, column=2, sticky="w", padx=(4, 6), pady=(0, 11))
        phone_entry = ctk.CTkEntry(
            number_card,
            height=40,
            corner_radius=9,
            fg_color="#07101B",
            border_color="#3B5576",
            border_width=1,
            font=ctk.CTkFont(size=16, weight="bold"),
            placeholder_text="Digits only",
        )
        phone_entry.grid(row=1, column=3, sticky="ew", padx=(0, 12), pady=(0, 11))

        saved_cc = re.sub(r"\D", "", str(self.telegram_clear_phone.get("country_code", "49"))) or "49"
        saved_phone = re.sub(r"\D", "", str(self.telegram_clear_phone.get("phone_number", "")))
        country_entry.insert(0, saved_cc)
        if saved_phone:
            phone_entry.insert(0, saved_phone)

        country_entry.bind("<KeyPress>", self._telegram_digits_only_key, add="+")
        phone_entry.bind("<KeyPress>", self._telegram_digits_only_key, add="+")
        country_entry.bind("<Control-v>", lambda _e, w=country_entry: self._telegram_digits_only_paste(w), add="+")
        phone_entry.bind("<Control-v>", lambda _e, w=phone_entry: self._telegram_digits_only_paste(w), add="+")

        saved_label = ctk.CTkLabel(
            number_card,
            text="Saved locally — survives closing and reopening the program",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=SUBTLE,
        )
        saved_label.grid(row=2, column=0, columnspan=4, sticky="w", padx=12, pady=(0, 8))

        auto_var = tk.BooleanVar(value=bool(self.telegram_clear_phone.get("auto_send", True)))
        auto_check = ctk.CTkCheckBox(
            number_card,
            text="Send the code automatically (turn off to continue by hand)",
            variable=auto_var,
            onvalue=True,
            offvalue=False,
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color=TEXT_2,
        )
        auto_check.grid(row=3, column=0, columnspan=4, sticky="w", padx=12, pady=(0, 12))

        warning = ctk.CTkFrame(
            body,
            fg_color="#2A210D",
            corner_radius=10,
            border_width=1,
            border_color="#5E4A17",
        )
        warning.grid(row=3, column=0, sticky="ew", pady=(12, 0))
        ctk.CTkLabel(
            warning,
            text="The Telegram phone fields will be cleared first, then the saved country code and number will be entered.",
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color="#F7E4B1",
            justify="left",
            wraplength=520,
        ).pack(anchor="w", padx=12, pady=9)

        result = {"ok": False}
        buttons = ctk.CTkFrame(body, fg_color="transparent")
        buttons.grid(row=4, column=0, sticky="e", pady=(14, 0))

        ctk.CTkButton(
            buttons,
            text="Cancel",
            width=175,
            height=42,
            corner_radius=10,
            fg_color="#29384E",
            hover_color="#3B4E68",
            font=ctk.CTkFont(size=16, weight="bold"),
            command=dialog.destroy,
        ).pack(side="left", padx=(0, 8))

        def yes():
            cc = re.sub(r"\D", "", country_entry.get())
            phone = re.sub(r"\D", "", phone_entry.get())
            if not cc:
                messagebox.showwarning("Country Code Required", "Enter the country code using digits only.", parent=dialog)
                country_entry.focus_set()
                return
            if not phone:
                messagebox.showwarning("Phone Number Required", "Enter the Telegram phone number using digits only.", parent=dialog)
                phone_entry.focus_set()
                return
            if not self._save_telegram_clear_phone(cc, phone, auto_send=bool(auto_var.get())):
                self._set_status("Could not save Telegram number", "error")
                messagebox.showerror("Save Error", "The Telegram number could not be saved.", parent=dialog)
                return
            self._set_status("Telegram number saved — starting Clear TG workflow", "info")
            result["ok"] = True
            dialog.destroy()

        ctk.CTkButton(
            buttons,
            text="Clear Data & Start",
            width=175,
            height=42,
            corner_radius=10,
            fg_color=AMBER,
            hover_color="#D97706",
            text_color="#111827",
            font=ctk.CTkFont(size=14, weight="bold"),
            command=yes,
        ).pack(side="left")

        self.update_idletasks()
        dialog.update_idletasks()
        x = self.winfo_rootx() + max(0, (self.winfo_width() - dialog.winfo_width()) // 2)
        y = self.winfo_rooty() + max(0, (self.winfo_height() - dialog.winfo_height()) // 2)
        dialog.geometry(f"+{x}+{y}")

        # Paste the number and press Enter: no mouse needed. Esc closes.
        dialog.bind("<Return>", lambda _e: yes())
        dialog.bind("<KP_Enter>", lambda _e: yes())
        dialog.bind("<Escape>", lambda _e: dialog.destroy())

        def _focus_phone():
            try:
                phone_entry.focus_set()
                phone_entry.select_range(0, "end")
            except Exception:
                pass
        dialog.after(250, _focus_phone)

        dialog.wait_window()
        return result["ok"]

    @staticmethod
    def _extract_ui_xml(raw):
        """Decode adb output as UTF-8 (not the Windows code page) and trim it to the XML document."""
        if not raw:
            return ""
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8", errors="replace")
        pos = raw.find("<?xml")
        if pos < 0:
            return ""
        raw = raw[pos:]
        end = raw.rfind(">")
        return raw[:end + 1] if end >= 0 else ""

    def _workflow_dump_ui(self, serial, force=False, max_age=None):
        """Return the current UI hierarchy.

        max_age lets a caller re-use a dump taken moments ago (every tap clears the cache, so a
        re-used dump can never pre-date an action we performed). Default stays 20 ms.
        The old code abandoned a dump after 2.5 s and immediately started a second full dump,
        which on a slow phone doubled the cost of every read and left the first dump running.
        """
        if self._cancel_workflow.is_set():
            raise RuntimeError("Cancelled by user")
        now = time.monotonic()
        cached = self._workflow_xml_cache.get(serial)
        limit = 0.020 if max_age is None else max_age
        if not force and cached and (now - cached[0]) <= limit:
            return cached[1]

        t0 = time.monotonic()
        xml = ""
        if USE_UIAUTOMATOR2 and not getattr(self, "_u2_disabled", False):
            xml = self._u2_dump(serial)
            if xml:
                self._workflow_xml_cache[serial] = (time.monotonic(), xml)
                return xml
            t0 = time.monotonic()
        mode = getattr(self, "_dump_mode", "tty")
        if mode == "tty":
            try:
                r = subprocess.run(
                    [self.adb_path, "-s", serial, "exec-out", "uiautomator", "dump", "--compressed", "/dev/tty"],
                    capture_output=True, timeout=8,
                    creationflags=safe_creationflags(),
                )
                xml = self._extract_ui_xml(r.stdout)
                if not xml:
                    self._dump_mode = "file"   # this device/ROM cannot dump to /dev/tty
            except subprocess.TimeoutExpired:
                self._log("[timing] UI dump timed out (8s)", "error")
                return ""
            except Exception:
                self._dump_mode = "file"

        if not xml and getattr(self, "_dump_mode", "tty") == "file":
            try:
                r = subprocess.run(
                    [self.adb_path, "-s", serial, "shell",
                     "uiautomator dump --compressed /sdcard/mcc_ui.xml >/dev/null 2>&1; cat /sdcard/mcc_ui.xml"],
                    capture_output=True, timeout=8,
                    creationflags=safe_creationflags(),
                )
                xml = self._extract_ui_xml(r.stdout)
            except Exception:
                xml = ""

        elapsed = time.monotonic() - t0
        if elapsed > 0.8:
            self._log(f"[timing] UI dump took {elapsed:.2f}s", "info")
        if xml:
            self._workflow_xml_cache[serial] = (time.monotonic(), xml)
        return xml

    def _u2_dump(self, serial):
        """Fast hierarchy read through uiautomator2 (persistent on-device service, ~0.3 s instead of ~3 s).
        Returns "" when unavailable; after repeated failure it disables itself and the standard adb dump runs."""
        warm = getattr(self, "_u2_warm_thread", None)
        if warm is not None and warm.is_alive() and warm is not threading.current_thread():
            warm.join(25)   # never run two UI services at once
        if getattr(self, "_u2_disabled", False):
            return ""
        for attempt in (1, 2):
            try:
                dev = self._u2_devices.get(serial)
                if dev is None:
                    import uiautomator2 as u2
                    dev = u2.connect(serial)
                    self._u2_devices[serial] = dev
                    self._log("[timing] uiautomator2 fast UI reader active", "info")
                raw = dev.dump_hierarchy(compressed=True)
                if not raw or "<" not in raw:
                    raise RuntimeError("empty hierarchy")
                root = ET.fromstring(raw)
                count = 0
                for el in root.iter():
                    if el is not root and ("bounds" in el.attrib or "class" in el.attrib):
                        el.tag = "node"      # some versions use the class name as the tag
                        count += 1
                if count == 0:
                    raise RuntimeError("no nodes in hierarchy")
                return '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' + ET.tostring(root, encoding="unicode")
            except ImportError:
                self._u2_disabled = True
                self._log("uiautomator2 not installed - using the standard UI reader (pip install uiautomator2 for ~3x speed)", "info")
                return ""
            except Exception as exc:
                self._u2_devices.pop(serial, None)      # reconnect once (the service may have idled out)
                if attempt == 1:
                    time.sleep(0.6)
                    continue
                self._u2_disabled = True
                self._log(f"uiautomator2 failed ({type(exc).__name__}: {exc}) - back to the standard UI reader", "error")
                # Release the device's single UiAutomation connection so `uiautomator dump` can work again.
                try:
                    self._workflow_shell(
                        serial, "am force-stop com.github.uiautomator.test; am force-stop com.github.uiautomator", timeout=4
                    )
                except Exception:
                    pass
        return ""

    def _u2_prewarm(self, serial):
        """Start the fast reader in the background while pm clear / Nord are busy."""
        if not USE_UIAUTOMATOR2 or getattr(self, "_u2_disabled", False) or serial in self._u2_devices:
            return
        warm = getattr(self, "_u2_warm_thread", None)
        if warm is not None and warm.is_alive():
            return
        t = threading.Thread(target=lambda: self._u2_dump(serial), daemon=True, name=f"U2Warm-{serial}")
        self._u2_warm_thread = t
        t.start()

    def _workflow_shell(self, serial, command, timeout=5):
        """Execute a non-root Android shell command without spawning a local shell."""
        try:
            return subprocess.run(
                [self.adb_path, "-s", serial, "shell", "sh", "-c", command],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                creationflags=safe_creationflags(),
            )
        except Exception as exc:
            self._log(f"ADB shell command failed: {exc}", "error")
            return None

    def _workflow_adb_root(self, serial, command, timeout=8):
        """Execute a root Android shell command; return CompletedProcess/raise on timeout."""
        try:
            result = subprocess.run(
                [self.adb_path, "-s", serial, "shell", "su", "-c", command],
                capture_output=True, text=True, timeout=timeout,
                creationflags=safe_creationflags(),
            )
        except subprocess.TimeoutExpired as exc:
            self._log(f"ADB root command timed out after {timeout}s: {command}", "error")
            raise RuntimeError(f"ADB root command timed out after {timeout}s") from exc
        except Exception as exc:
            self._log(f"ADB root command failed: {exc}", "error")
            raise RuntimeError(f"ADB root command failed: {exc}") from exc

        if result.returncode != 0:
            detail = (result.stderr or result.stdout or "").strip()
            self._log(f"ADB root command returned {result.returncode}: {detail or command}", "error")
            raise RuntimeError(detail or f"ADB root command returned {result.returncode}")
        return result

    def _workflow_screen_size(self, serial):
        cache = getattr(self, "_workflow_screen_cache", None)
        if not isinstance(cache, dict):
            cache = {}
            self._workflow_screen_cache = cache
        if serial in cache:
            return cache[serial]
        try:
            r = subprocess.run(
                [self.adb_path, "-s", serial, "shell", "wm", "size"],
                capture_output=True,
                text=True,
                timeout=2,
                creationflags=safe_creationflags(),
            )
            vals = re.findall(r"(\d+)x(\d+)", r.stdout or "")
            if vals:
                w, h = map(int, vals[-1])
                cache[serial] = (w, h)
                return w, h
        except Exception:
            pass
        cache[serial] = (1080, 1920)
        return cache[serial]

    def _workflow_tap_point(self, serial, point):
        if not point:
            return False
        x, y = map(int, point)
        try:
            r = subprocess.run(
                [self.adb_path, "-s", serial, "shell", "input", "tap", str(x), str(y)],
                capture_output=True,
                text=True,
                timeout=0.8,
                creationflags=safe_creationflags(),
            )
            # A tap changes the screen/focus state, so never reuse the pre-tap hierarchy.
            self._workflow_xml_cache.pop(serial, None)
            return r.returncode == 0
        except Exception:
            self._workflow_xml_cache.pop(serial, None)
            return False

    @staticmethod
    def _workflow_bounds_center(bounds):
        nums = [int(x) for x in re.findall(r"\d+", bounds or "")]
        if len(nums) != 4:
            return None
        x1, y1, x2, y2 = nums
        return (x1 + x2) // 2, (y1 + y2) // 2

    @staticmethod
    def _workflow_node_text(node):
        return " | ".join(
            (node.attrib.get(k) or "").strip().lower()
            for k in ("text", "content-desc", "resource-id", "hint-text")
            if (node.attrib.get(k) or "").strip()
        )

    def _workflow_foreground(self, serial):
        # Avoid the expensive full "dumpsys activity activities | grep ..." pipeline.
        # "cmd activity top" is a focused ActivityManager query and is substantially lighter
        # on recent Android/emulator builds.
        for command in (
            "dumpsys window | grep -E 'mCurrentFocus|mFocusedApp'",
            "cmd activity top",
            "dumpsys activity top",
        ):
            r = self._workflow_shell(serial, command, timeout=2)
            if r and r.returncode == 0 and r.stdout:
                return r.stdout.strip().lower()
        return ""

    def _workflow_wait_foreground(self, serial, pkg, timeout=3.5):
        pkg = (pkg or "").lower()
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if pkg and pkg in self._workflow_foreground(serial):
                return True
            time.sleep(0.08)
        return False

    def _workflow_find_node(self, serial, markers, timeout=2.5, interval=0.012):
        markers = [str(m).strip().lower() for m in markers if str(m).strip()]
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            xml = self._workflow_dump_ui(serial)
            if xml:
                try:
                    root = ET.fromstring(xml)
                    best = None
                    best_score = -1
                    for node in root.iter("node"):
                        text = (node.attrib.get("text") or "").strip().lower()
                        desc = (node.attrib.get("content-desc") or "").strip().lower()
                        rid = (node.attrib.get("resource-id") or "").strip().lower()
                        hay = " | ".join((text, desc, rid))
                        if not hay or not any(m in hay for m in markers):
                            continue
                        score = 0
                        for m in markers:
                            if text == m or desc == m or rid == m:
                                score = max(score, 800)
                            elif m in text or m in desc:
                                score = max(score, 650)
                            elif m in rid:
                                score = max(score, 600)
                        score += 100 if node.attrib.get("clickable", "false") == "true" else 0
                        score += 25 if node.attrib.get("enabled", "true") == "true" else 0
                        score += 20 if node.attrib.get("visible-to-user", "true") == "true" else 0
                        if score > best_score:
                            best_score = score
                            best = node.attrib.copy()
                    if best:
                        return best
                except ET.ParseError:
                    pass
            time.sleep(interval)
        return None

    def _workflow_find_and_tap(self, serial, markers, timeout=3.0, interval=0.010, exclude_markers=None, max_age=None, single_pass=False):
        markers = [str(m).strip().lower() for m in markers if str(m).strip()]
        excludes = [str(m).strip().lower() for m in (exclude_markers or []) if str(m).strip()]
        deadline = time.monotonic() + timeout
        first_pass = True
        while time.monotonic() < deadline:
            xml = self._workflow_dump_ui(serial, max_age=(max_age if first_pass else None))
            first_pass = False
            if xml:
                try:
                    root = ET.fromstring(xml)
                    nodes = list(root.iter("node"))
                    parent_map = {child: parent for parent in nodes for child in list(parent)}
                    candidates = []
                    for node in nodes:
                        text = (node.attrib.get("text") or "").strip().lower()
                        desc = (node.attrib.get("content-desc") or "").strip().lower()
                        rid = (node.attrib.get("resource-id") or "").strip().lower()
                        hay = " | ".join(v for v in (text, desc, rid) if v)
                        if not hay or (excludes and any(e in hay for e in excludes)):
                            continue
                        matched = False
                        score = 0
                        for m in markers:
                            if text == m or desc == m:
                                matched = True
                                score = max(score, 900)
                            elif m in text or m in desc:
                                matched = True
                                score = max(score, 750)
                            elif m in rid:
                                matched = True
                                score = max(score, 700)
                            elif m in hay:
                                matched = True
                                score = max(score, 650)
                        if not matched:
                            continue
                        if node.attrib.get("clickable", "false") == "true":
                            score += 120
                        if node.attrib.get("enabled", "true") == "true":
                            score += 30
                        point = self._workflow_bounds_center(node.attrib.get("bounds"))
                        if point:
                            candidates.append((score, point, node))

                    for _score, point, node in sorted(candidates, key=lambda x: x[0], reverse=True):
                        if self._workflow_tap_point(serial, point):
                            return True
                        cur = parent_map.get(node)
                        for _ in range(7):
                            if cur is None:
                                break
                            if cur.attrib.get("enabled", "true") == "true":
                                p = self._workflow_bounds_center(cur.attrib.get("bounds"))
                                if p and self._workflow_tap_point(serial, p):
                                    return True
                            cur = parent_map.get(cur)
                except ET.ParseError:
                    pass
            if single_pass:
                break
            time.sleep(interval)
        return False

    def _workflow_screencap(self, serial):
        try:
            r = subprocess.run(
                [self.adb_path, "-s", serial, "exec-out", "screencap", "-p"],
                capture_output=True,
                timeout=3,
                creationflags=safe_creationflags(),
            )
            if r.returncode != 0 or not r.stdout:
                return None
            return Image.open(BytesIO(r.stdout)).convert("RGB")
        except Exception:
            return None

    def _workflow_find_blue_button(self, serial, y_min=0.55, y_max=0.95, x_min=0.20, x_max=0.95):
        """Find a large Telegram/Nord blue action button without OCR/OpenCV."""
        img = self._workflow_screencap(serial)
        if img is None:
            return None
        # Downsample heavily for speed, then connected-component the likely blue pixels.
        w, h = img.size
        crop = img.crop((int(w * x_min), int(h * y_min), int(w * x_max), int(h * y_max)))
        scale = 6
        small = crop.resize((max(1, crop.width // scale), max(1, crop.height // scale)))
        sw, sh = small.size
        mask = [[False] * sw for _ in range(sh)]
        pix = small.load()
        for yy in range(sh):
            for xx in range(sw):
                r, g, b = pix[xx, yy]
                # Covers Telegram blue and Nord's primary action blue in light/dark themes.
                mask[yy][xx] = (b >= 125 and g >= 80 and b >= r * 1.28 and g >= r * 1.10)

        seen = [[False] * sw for _ in range(sh)]
        comps = []
        for yy in range(sh):
            for xx in range(sw):
                if not mask[yy][xx] or seen[yy][xx]:
                    continue
                q = deque([(xx, yy)])
                seen[yy][xx] = True
                x1 = x2 = xx
                y1 = y2 = yy
                area = 0
                while q:
                    cx, cy = q.popleft()
                    area += 1
                    x1 = min(x1, cx); x2 = max(x2, cx)
                    y1 = min(y1, cy); y2 = max(y2, cy)
                    for nx, ny in ((cx+1,cy),(cx-1,cy),(cx,cy+1),(cx,cy-1)):
                        if 0 <= nx < sw and 0 <= ny < sh and mask[ny][nx] and not seen[ny][nx]:
                            seen[ny][nx] = True
                            q.append((nx, ny))
                cw = x2 - x1 + 1
                ch = y2 - y1 + 1
                if area >= 35 and cw >= 12 and ch >= 3:
                    aspect = cw / max(ch, 1)
                    if 1.7 <= aspect <= 18:
                        comps.append((area, x1, y1, x2, y2))

        if not comps:
            return None
        # Prefer the largest horizontal button-like component; for Nord dialogs prefer
        # the rightmost candidate among similarly sized buttons.
        # Prefer components that look like a full-width button and are lower on the page.
        comps.sort(key=lambda c: (c[0] + c[4] * 2, c[4], c[1]), reverse=True)
        area, x1, y1, x2, y2 = comps[0]
        cx = int((x1 + x2 + 1) * scale / 2 + w * x_min)
        cy = int((y1 + y2 + 1) * scale / 2 + h * y_min)
        return cx, cy

    def _workflow_wait_node_any(self, serial, markers, timeout=4.0):
        return self._workflow_find_node(serial, markers, timeout=timeout, interval=0.010)

    def _workflow_tap_nord_reconnect_dialog(self, serial):
        """Click the Reconnect action from Nord's deep-link dialog."""
        # Exact accessibility label first. This is the safest path.
        if self._workflow_find_and_tap(
            serial,
            ["reconnect", "reconnect vpn", "reconnect to vpn"],
            timeout=2.0,
            interval=0.025,
            exclude_markers=["disconnect"],
            max_age=3.0,
        ):
            return True

        # If text is not exported by Compose, find the action-button area from the screenshot.
        point = self._workflow_find_blue_button(serial, y_min=0.48, y_max=0.86, x_min=0.30, x_max=0.96)
        if point:
            return self._workflow_tap_point(serial, point)

        # Final dialog geometry fallback for 9.13.2: right-hand positive button.
        w, h = self._workflow_screen_size(serial)
        for xr, yr in ((0.70, 0.67), (0.72, 0.64), (0.67, 0.70)):
            if self._workflow_tap_point(serial, (int(w * xr), int(h * yr))):
                return True
        return False

    def _workflow_nord_direct_reconnect(self, serial):
        """Use Nord's explicit DeepLinkConnectActivity and handle its confirmation/system dialogs."""
        cmd = (
            "am start --user 0 -W "
            "-n com.nordvpn.android/.deepLinks.DeepLinkConnectActivity "
            "-a android.intent.action.VIEW "
            "-c android.intent.category.BROWSABLE "
            "-d 'nordvpn://connect'"
        )
        r = self._workflow_shell(serial, cmd, timeout=5)
        if not r or r.returncode != 0:
            return False

        # Give the activity a short render window instead of a fixed one-second sleep.
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            xml = self._workflow_dump_ui(serial)
            if xml:
                try:
                    root = ET.fromstring(xml)
                    joined = " | ".join(self._workflow_node_text(n) for n in root.iter("node"))
                    low = joined.lower()

                    # Android's initial VPN permission dialog can appear here.
                    if any(k in low for k in ("connection request", "start a vpn connection", "vpn connection request")):
                        if self._workflow_find_and_tap(serial, ["ok", "allow", "continue"], timeout=0.45, interval=0.02):
                            time.sleep(0.12)
                            continue

                    # Nord confirmation. 'Connect' is included for a fully disconnected state;
                    # 'Reconnect' is used when an existing tunnel is being refreshed.
                    if any(k in low for k in ("nordvpn needs to reconnect", "reconnect", "connect to vpn")):
                        if self._workflow_tap_nord_reconnect_dialog(serial):
                            return True

                except ET.ParseError:
                    pass

            # If the dialog is not accessible, a blue action button in the dialog/main action
            # area can still be activated. This is intentionally bounded to the central/lower area.
            point = self._workflow_find_blue_button(serial, y_min=0.46, y_max=0.88, x_min=0.28, x_max=0.96)
            if point:
                self._workflow_tap_point(serial, point)
                return True

            # Nord may be already connected and the deeplink simply foregrounds the app.
            if self._check_nord_connected(serial, timeout=0.25, max_age=3.0):
                return True
            time.sleep(0.035)
        return False

    def _workflow_tap_nord_9132_legacy_once(self, serial):
        """One and only one overflow tap, after Nord has definitely rendered."""
        w, h = self._workflow_screen_size(serial)
        x = int(w * NORD_9132_MENU_POINT[0])
        y = int(h * NORD_9132_MENU_POINT[1])
        return self._workflow_tap_point(serial, (x, y))

    def _workflow_legacy_reconnect_after_menu(self, serial):
        """Legacy path: menu already open; locate/click Reconnect without reopening it."""
        # Accessibility first.
        if self._workflow_find_and_tap(
            serial, ["reconnect", "reconnect vpn"], timeout=1.7, interval=0.025,
            exclude_markers=["disconnect"],
        ):
            return True

        # Scan likely popup rows; each click is only attempted after the three-dot menu
        # has already been opened. No code in this function taps the three-dot control.
        w, h = self._workflow_screen_size(serial)
        bx = int(w * NORD_9132_RECONNECT_POINT[0])
        by = int(h * NORD_9132_RECONNECT_POINT[1])
        for dx, dy in ((0,0),(0,-26),(0,26),(0,-52),(0,52),(-28,0),(28,0)):
            if self._workflow_tap_point(serial, (bx + dx, by + dy)):
                time.sleep(0.10)
                # Do not undo a successful action by reopening the menu.
                if self._check_nord_connected(serial, timeout=0.8):
                    return True
                # A disappearing popup is also a positive signal; the caller performs
                # the strict VPN confirmation next.
                if not self._workflow_find_node(serial, ["reconnect"], timeout=0.10, interval=0.02):
                    return True
        return False

    def _check_nord_connected(self, serial, timeout=250, max_age=None):
        """Strict verification: Nord must expose Pause plus a connected/disconnect signal."""
        deadline = time.monotonic() + timeout
        first_pass = True
        last_joined = ""
        while time.monotonic() < deadline:
            xml = self._workflow_dump_ui(serial, max_age=(max_age if first_pass else None))
            first_pass = False
            if xml:
                try:
                    root = ET.fromstring(xml)
                    values = []
                    for node in root.iter("node"):
                        values.extend([
                            (node.attrib.get("text") or "").strip().lower(),
                            (node.attrib.get("content-desc") or "").strip().lower(),
                            (node.attrib.get("resource-id") or "").strip().lower(),
                        ])
                    joined = " | ".join(v for v in values if v)
                    last_joined = joined
                    has_pause = "pause" in joined or "توقف" in joined
                    has_connected = any(x in joined for x in (
                        "connected", "disconnect", "متصل", "قطع اتصال"
                    ))
                    if has_pause and has_connected:
                        return True
                except ET.ParseError:
                    pass
            time.sleep(0.055)
        if last_joined and timeout >= 5:
            # Shows what Nord was displaying (e.g. "Connecting...", an error) when the confirmation timed out.
            self._log("Nord screen when confirmation timed out: " + last_joined[:400], "error")
        return False

    def _workflow_telegram_welcome_present(self, serial):
        xml = self._workflow_dump_ui(serial)
        if not xml:
            return False
        try:
            root = ET.fromstring(xml)
            joined = " | ".join(self._workflow_node_text(n) for n in root.iter("node")).lower()
            return any(x in joined for x in (
                "start messaging", "start_messaging", "startmessaging",
                "شروع پیام", "welcome to telegram"
            ))
        except ET.ParseError:
            return False

    def _workflow_telegram_advanced(self, serial):
        xml = self._workflow_dump_ui(serial)
        if not xml:
            return False
        try:
            root = ET.fromstring(xml)
            joined = " | ".join(self._workflow_node_text(n) for n in root.iter("node")).lower()
            return any(x in joined for x in (
                "your phone", "phone number", "country", "continue",
                "allow", "verification", "next", "ادامه", "اجازه"
            ))
        except ET.ParseError:
            return False

    def _workflow_click_telegram_start(self, serial):
        """Click Start Messaging with minimal hierarchy reads and a visual fallback."""
        # Exact UI label/parent path. One successful tap invalidates the XML cache.
        if self._workflow_find_and_tap(
            serial,
            ["start messaging", "startmessaging", "start_messaging", "شروع پیام‌رسانی"],
            timeout=1,
            interval=0.010,
        ):
            # Verify using at most one fresh hierarchy per polling frame. The old implementation
            # performed two full dumps on every iteration (advanced + welcome), which was the
            # main source of perceived Telegram detection lag.
            deadline = time.monotonic() + 0.20
            while time.monotonic() < deadline:
                xml = self._workflow_dump_ui(serial)
                if xml:
                    low = xml.lower()
                    advanced = any(x in low for x in (
                        "your phone", "phone number", "country", "continue", "allow",
                        "verification", "next", "ادامه", "اجازه"
                    ))
                    welcome = any(x in low for x in (
                        "start messaging", "start_messaging", "startmessaging",
                        "شروع پیام", "welcome to telegram"
                    ))
                    if advanced or not welcome:
                        return True
                time.sleep(0.010)

        # UI hierarchy may expose the text but not a usable clickable surface. Use the existing
        # blue-button detector once instead of repeatedly screen-capturing and rescanning.
        point = self._workflow_find_blue_button(serial, y_min=0.62, y_max=0.96, x_min=0.08, x_max=0.96)
        if point:
            self._workflow_tap_point(serial, point)
            deadline = time.monotonic() + 0.25
            while time.monotonic() < deadline:
                xml = self._workflow_dump_ui(serial)
                if xml:
                    low = xml.lower()
                    if any(x in low for x in (
                        "your phone", "phone number", "country", "continue", "allow",
                        "verification", "next", "ادامه", "اجازه"
                    )) or not any(x in low for x in (
                        "start messaging", "start_messaging", "startmessaging",
                        "شروع پیام", "welcome to telegram"
                    )):
                        return True
                time.sleep(0.010)

        # Final fixed layout fallback. Coordinates are tried only if the semantic/visual paths failed.
        w, h = self._workflow_screen_size(serial)
        for yr in (0.86, 0.84, 0.88, 0.82):
            self._workflow_tap_point(serial, (w // 2, int(h * yr)))
            for _ in range(5):
                xml = self._workflow_dump_ui(serial)
                if xml:
                    low = xml.lower()
                    welcome = any(x in low for x in (
                        "start messaging", "start_messaging", "startmessaging",
                        "شروع پیام", "welcome to telegram"
                    ))
                    advanced = any(x in low for x in (
                        "your phone", "phone number", "country", "continue", "allow",
                        "verification", "next", "ادامه", "اجازه"
                    ))
                    if advanced or not welcome:
                        return True
                time.sleep(0.010)
        return False

    def _workflow_find_editable_node(self, serial, markers, timeout=1):
        markers = [str(m).strip().lower() for m in markers if str(m).strip()]
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            xml = self._workflow_dump_ui(serial)
            if xml:
                try:
                    root = ET.fromstring(xml)
                    best = None
                    best_score = -1
                    for node in root.iter("node"):
                        cls = node.attrib.get("class", "")
                        editable = node.attrib.get("editable", "false") == "true"
                        if "EditText" not in cls and not editable:
                            continue
                        text = (node.attrib.get("text") or "").strip().lower()
                        hint = (node.attrib.get("hint-text") or "").strip().lower()
                        desc = (node.attrib.get("content-desc") or "").strip().lower()
                        rid = (node.attrib.get("resource-id") or "").strip().lower()
                        hay = " | ".join((text, hint, desc, rid))
                        plus_value = bool(re.fullmatch(r"\+\d{1,4}", text))
                        if not (plus_value or any(m in hay for m in markers)):
                            continue
                        score = 0
                        if any(text == m or hint == m or desc == m or rid == m for m in markers):
                            score += 400
                        score += 80 if any(m in hint or m in rid for m in markers) else 0
                        score += 30 if node.attrib.get("focused", "false") == "true" else 0
                        score += 20 if node.attrib.get("enabled", "true") == "true" else 0
                        if score > best_score:
                            best_score = score
                            best = node.attrib.copy()
                    if best:
                        return best
                except ET.ParseError:
                    pass
            time.sleep(0.012)
        return None

    def _workflow_input_text_direct(self, serial, text, timeout=1):
        """Fast direct text injection; invalidate the UI cache immediately."""
        text = str(text)
        try:
            r = subprocess.run(
                [self.adb_path, "-s", serial, "shell", "input", "text", text],
                capture_output=True,
                text=True,
                timeout=timeout,
                creationflags=safe_creationflags(),
            )
            self._workflow_xml_cache.pop(serial, None)
            return bool(r and r.returncode == 0)
        except Exception as exc:
            self._workflow_xml_cache.pop(serial, None)
            self._log(f"ADB input text failed: {exc}", "error")
            return False

    def _workflow_input_keyevent_direct(self, serial, keycode, timeout=0.8):
        try:
            r = subprocess.run(
                [self.adb_path, "-s", serial, "shell", "input", "keyevent", str(keycode)],
                capture_output=True,
                text=True,
                timeout=timeout,
                creationflags=safe_creationflags(),
            )
            self._workflow_xml_cache.pop(serial, None)
            return bool(r and r.returncode == 0)
        except Exception as exc:
            self._workflow_xml_cache.pop(serial, None)
            self._log(f"ADB keyevent failed: {exc}", "error")
            return False

    def _workflow_input_end_and_text(self, serial, text, timeout=1):
        """One ADB round-trip for END + full text entry."""
        text = str(text)
        try:
            r = subprocess.run(
                [
                    self.adb_path, "-s", serial, "shell", "sh", "-c",
                    f"input keyevent 123; input text {shlex.quote(text)}",
                ],
                capture_output=True,
                text=True,
                timeout=timeout,
                creationflags=safe_creationflags(),
            )
            self._workflow_xml_cache.pop(serial, None)
            return bool(r and r.returncode == 0)
        except Exception as exc:
            self._workflow_xml_cache.pop(serial, None)
            self._log(f"ADB END+text failed: {exc}", "error")
            return False

    def _workflow_node_value_near(self, serial, original_node, expected_digits, timeout=0.5):
        """Verify the value in the same editable field, not just any EditText on screen."""
        expected_digits = re.sub(r"\D", "", str(expected_digits or ""))
        if not original_node:
            return False
        original_id = (original_node.get("resource-id") or "").strip().lower()
        original_center = self._workflow_bounds_center(original_node.get("bounds"))
        deadline = time.monotonic() + timeout
        first = True
        while time.monotonic() < deadline:
            xml = self._workflow_dump_ui(serial, force=first)
            first = False
            if xml:
                try:
                    root = ET.fromstring(xml)
                    for n in root.iter("node"):
                        cls = n.attrib.get("class", "")
                        editable = n.attrib.get("editable", "false") == "true"
                        if "EditText" not in cls and not editable:
                            continue
                        value = re.sub(r"\D", "", n.attrib.get("text", "") or "")
                        if value != expected_digits:
                            continue
                        rid = (n.attrib.get("resource-id") or "").strip().lower()
                        if original_id and rid and rid == original_id:
                            return True
                        center = self._workflow_bounds_center(n.attrib.get("bounds"))
                        if original_center and center:
                            dx = abs(center[0] - original_center[0])
                            dy = abs(center[1] - original_center[1])
                            if dx <= 180 and dy <= 140:
                                return True
                except ET.ParseError:
                    pass
            time.sleep(0.006)
        return False

    def _workflow_set_country_code_verified(self, serial, node, country_code, verify_timeout=0.45):
        """Enter the country code manually and verify the same field after focus is confirmed."""
        country_code = re.sub(r"\D", "", str(country_code or ""))
        if not country_code or not node:
            return False

        point = self._workflow_bounds_center(node.get("bounds"))
        if not point or not self._workflow_tap_point(serial, point):
            return False

        if not self._workflow_clear_field(serial, node, minimum_delete=max(8, len(country_code) + 4)):
            return False
        live = self._workflow_find_editable_node(
            serial,
            ["country code", "country", "code", "+" + country_code, country_code],
            timeout=0.45,
        ) or node
        p2 = self._workflow_bounds_center(live.get("bounds"))
        if not p2 or not self._workflow_tap_point(serial, p2):
            return False
        focused = self._workflow_wait_phone_focus(serial, live, timeout=0.35) or live

        # Keep the successful manual route; combine END + +<code> into one ADB round-trip.
        if not self._workflow_input_end_and_text(serial, "+" + country_code, timeout=1):
            return False
        if self._workflow_node_value_near(serial, focused, country_code, timeout=0.45):
            return True

        if not self._workflow_clear_field(serial, focused, minimum_delete=max(8, len(country_code) + 4)):
            return False
        if not self._workflow_input_end_and_text(serial, country_code, timeout=1):
            return False
        return self._workflow_node_value_near(serial, focused, country_code, timeout=0.45)

    def _workflow_set_digits_verified(self, serial, node, digits, minimum_delete=12, verify_timeout=1, clear_first=True):
        """Enter digits directly and verify the exact value in the same live field."""
        digits = re.sub(r"\D", "", str(digits or ""))
        if not digits or not node:
            return False

        point = self._workflow_bounds_center(node.get("bounds"))
        if not point or not self._workflow_tap_point(serial, point):
            return False
        if clear_first and not self._workflow_clear_field(serial, node, minimum_delete=minimum_delete):
            return False

        # Move the cursor to the end to ensure the EditText has accepted focus before injection.
        self._workflow_input_keyevent_direct(serial, 123)
        self._workflow_input_text_direct(serial, digits, timeout=1)
        if self._workflow_node_value_near(serial, node, digits, timeout=verify_timeout):
            return True

        # Specific recovery for the observed failure mode: "1523478" becoming "523478".
        # Put the missing first digit at HOME rather than sending the whole value again.
        current_expected_tail = digits[1:]
        if len(digits) > 1 and self._workflow_node_value_near(serial, node, current_expected_tail, timeout=0.35):
            self._workflow_input_keyevent_direct(serial, 122)  # HOME
            self._workflow_input_text_direct(serial, digits[0], timeout=1)
            if self._workflow_node_value_near(serial, node, digits, timeout=verify_timeout):
                return True

        # Controlled retry with a sentinel. If the IME drops the first injected character,
        # it drops only the sentinel and leaves the exact wanted value.
        if self._workflow_clear_field(serial, node, minimum_delete=minimum_delete):
            self._workflow_input_keyevent_direct(serial, 123)
            self._workflow_input_text_direct(serial, "0" + digits, timeout=1)
            if self._workflow_node_value_near(serial, node, digits, timeout=0.45):
                return True
            if self._workflow_node_value_near(serial, node, "0" + digits, timeout=0.35):
                self._workflow_input_keyevent_direct(serial, 122)
                self._workflow_input_keyevent_direct(serial, 67)
                if self._workflow_node_value_near(serial, node, digits, timeout=verify_timeout):
                    return True

        # Last-resort fallback: type character-by-character only after the fast paths fail.
        if self._workflow_clear_field(serial, node, minimum_delete=minimum_delete):
            self._workflow_input_keyevent_direct(serial, 123)
            for ch in digits:
                if not self._workflow_input_text_direct(serial, ch, timeout=1.0):
                    return False
            return self._workflow_node_value_near(serial, node, digits, timeout=verify_timeout)

        return False

    def _workflow_clear_field(self, serial, node, minimum_delete=12):
        """Fast clear: tap + END + backspaces in a single ADB round-trip."""
        if not node:
            return False
        point = self._workflow_bounds_center(node.get("bounds"))
        if not point:
            return False
        current_len = len(node.get("text", "") or "")
        delete_count = max(8, current_len + 2, minimum_delete)
        x, y = map(int, point)
        # Keep the operation in one ADB shell round-trip, but avoid the extra shell loop.
        backspaces = "input keyevent " + " ".join(["67"] * delete_count)
        r = self._workflow_shell(
            serial,
            f"input tap {x} {y}; input keyevent 123; {backspaces}",
            timeout=4.0,
        )
        self._workflow_xml_cache.pop(serial, None)
        return bool(r and r.returncode == 0)

    def _workflow_enter_plus49(self, serial, node):
        return self._workflow_set_country_code_verified(serial, node, "49", verify_timeout=1)

    def _workflow_find_node_attr(self, serial, predicate, timeout=1):
        """Find a UI node matching a predicate, returning a copy of its attributes."""
        deadline = time.monotonic() + timeout
        first = True
        while time.monotonic() < deadline:
            xml = self._workflow_dump_ui(serial, force=first)
            first = False
            if xml:
                try:
                    root = ET.fromstring(xml)
                    for node in root.iter("node"):
                        if predicate(node):
                            return node.attrib.copy()
                except ET.ParseError:
                    pass
            time.sleep(0.010)
        return None

    def _workflow_find_phone_field_live(self, serial, timeout=1):
        """Find Telegram's actual phone EditText and exclude country/code controls."""
        def pred(node):
            cls = node.attrib.get("class", "")
            editable = node.attrib.get("editable", "false") == "true"
            if "EditText" not in cls and not editable:
                return False
            text = (node.attrib.get("text") or "").strip().lower()
            hint = (node.attrib.get("hint-text") or "").strip().lower()
            desc = (node.attrib.get("content-desc") or "").strip().lower()
            rid = (node.attrib.get("resource-id") or "").strip().lower()
            hay = " | ".join((text, hint, desc, rid))
            if any(x in hay for x in ("country", "country code", "dial code", "prefix")):
                return False
            return any(x in hay for x in ("phone number", "phonenumber", "phone_number"))
        return self._workflow_find_node_attr(serial, pred, timeout=timeout)

    def _workflow_find_phone_and_code_fast(self, serial, timeout=0.9):
        """Single hierarchy read: locate Telegram phone and country-code EditTexts together."""
        deadline = time.monotonic() + timeout
        first = True
        while time.monotonic() < deadline:
            xml = self._workflow_dump_ui(serial, max_age=(1.5 if first else None))
            first = False
            if xml:
                try:
                    root = ET.fromstring(xml)
                    phone = None
                    phone_score = -1
                    code = None
                    code_score = -1
                    for node in root.iter("node"):
                        cls = node.attrib.get("class", "")
                        editable = node.attrib.get("editable", "false") == "true"
                        if "EditText" not in cls and not editable:
                            continue
                        text = (node.attrib.get("text") or "").strip().lower()
                        hint = (node.attrib.get("hint-text") or "").strip().lower()
                        desc = (node.attrib.get("content-desc") or "").strip().lower()
                        rid = (node.attrib.get("resource-id") or "").strip().lower()
                        hay = " | ".join((text, hint, desc, rid))

                        # Phone field: positively identify it, but explicitly reject country controls.
                        if not any(x in hay for x in ("country", "country code", "dial code", "prefix")) and any(
                            x in hay for x in ("phone number", "phonenumber", "phone_number")
                        ):
                            score = 0
                            score += 500 if "phone number" in hint or "phone_number" in rid else 0
                            score += 100 if node.attrib.get("enabled", "true") == "true" else 0
                            score += 50 if node.attrib.get("focused", "false") == "true" else 0
                            if score > phone_score:
                                phone_score = score
                                phone = node.attrib.copy()
                            continue

                        # Country-code field: favor exact country/code semantics and a +NN value.
                        is_code = any(x in hay for x in ("country code", "dial code", "prefix"))
                        is_country = "country" in hay and "phone number" not in hay
                        plus_value = bool(re.fullmatch(r"\+\d{1,4}", text))
                        if is_code or is_country or plus_value:
                            score = 0
                            score += 700 if is_code else 0
                            score += 450 if plus_value else 0
                            score += 250 if is_country else 0
                            score += 80 if node.attrib.get("focused", "false") == "true" else 0
                            score += 50 if node.attrib.get("enabled", "true") == "true" else 0
                            if score > code_score:
                                code_score = score
                                code = node.attrib.copy()

                    if phone and code:
                        return phone, code
                except ET.ParseError:
                    pass
            time.sleep(0.008)
        return None, None

    def _workflow_fast_manual_phone_entry(self, serial, country_code, phone_number):
        """Ultra-fast Telegram phone entry: one hierarchy read + one ADB shell transaction + one verify read.
        Falls back to the existing verified path when the fast transaction is not accepted."""
        country_code = re.sub(r"\D", "", str(country_code or ""))
        phone_number = re.sub(r"\D", "", str(phone_number or ""))
        if not country_code or not phone_number:
            return False

        phone_node, code_node = self._workflow_find_phone_and_code_fast(serial, timeout=0.9)
        if not phone_node or not code_node:
            return False

        phone_point = self._workflow_bounds_center(phone_node.get("bounds"))
        code_point = self._workflow_bounds_center(code_node.get("bounds"))
        if not phone_point or not code_point:
            return False

        phone_len = len(re.sub(r"\D", "", phone_node.get("text", "") or ""))
        code_len = len(re.sub(r"\D", "", code_node.get("text", "") or ""))
        phone_delete = max(8, phone_len + 2)
        code_delete = max(8, code_len + 4)
        px, py = map(int, phone_point)
        cx, cy = map(int, code_point)

        # Everything in one Android shell session. Tiny sleeps only give the UI a chance to
        # commit focus after each tap; no Python/ADB round-trip occurs between stages.
        # One `input keyevent` process takes many keys; N separate processes cost ~150 ms each.
        phone_backspaces = "input keyevent " + " ".join(["67"] * phone_delete)
        code_backspaces = "input keyevent " + " ".join(["67"] * code_delete)
        command = (
            f"input tap {px} {py}; input keyevent 123; {phone_backspaces}; "
            f"sleep 0.018; input tap {cx} {cy}; input keyevent 123; {code_backspaces}; "
            f"sleep 0.018; input text {shlex.quote('+' + country_code)}; "
            f"sleep 0.030; input tap {px} {py}; sleep 0.035; input keyevent 123; "
            f"input text {shlex.quote(phone_number)}"
        )
        r = self._workflow_shell(serial, command, timeout=5)
        self._workflow_xml_cache.pop(serial, None)
        if not r or r.returncode != 0:
            return False

        # One fresh hierarchy read verifies both fields together.
        xml = self._workflow_dump_ui(serial, force=True)
        if not xml:
            return False
        try:
            root = ET.fromstring(xml)
            wanted_cc = country_code
            wanted_phone = phone_number
            cc_ok = False
            phone_ok = False
            for n in root.iter("node"):
                cls = n.attrib.get("class", "")
                editable = n.attrib.get("editable", "false") == "true"
                if "EditText" not in cls and not editable:
                    continue
                val = re.sub(r"\D", "", n.attrib.get("text", "") or "")
                rid = (n.attrib.get("resource-id") or "").strip().lower()
                center = self._workflow_bounds_center(n.attrib.get("bounds"))
                if self._workflow_same_ui_field(n, code_node, rid, center) and val == wanted_cc:
                    cc_ok = True
                if self._workflow_same_ui_field(n, phone_node, rid, center) and val == wanted_phone:
                    phone_ok = True
            return cc_ok and phone_ok
        except ET.ParseError:
            return False

    @staticmethod
    def _workflow_same_ui_field(node, original, rid, center):
        original_id = (original.get("resource-id") or "").strip().lower()
        original_center = App._workflow_bounds_center(original.get("bounds"))
        if original_id and rid and original_id == rid:
            return True
        if original_center and center:
            return abs(center[0] - original_center[0]) <= 180 and abs(center[1] - original_center[1]) <= 140
        return False

    def _workflow_wait_phone_focus(self, serial, node, timeout=0.35):
        """Wait until Telegram reports the phone EditText itself as focused."""
        rid = (node.get("resource-id") or "").strip().lower()
        center0 = self._workflow_bounds_center(node.get("bounds"))
        deadline = time.monotonic() + timeout
        first = True
        while time.monotonic() < deadline:
            xml = self._workflow_dump_ui(serial, force=first)
            first = False
            if xml:
                try:
                    root = ET.fromstring(xml)
                    for n in root.iter("node"):
                        cls = n.attrib.get("class", "")
                        editable = n.attrib.get("editable", "false") == "true"
                        if "EditText" not in cls and not editable:
                            continue
                        if n.attrib.get("focused", "false") != "true":
                            continue
                        nrid = (n.attrib.get("resource-id") or "").strip().lower()
                        if rid and nrid == rid:
                            return n.attrib.copy()
                        c = self._workflow_bounds_center(n.attrib.get("bounds"))
                        if center0 and c and abs(c[0]-center0[0]) <= 220 and abs(c[1]-center0[1]) <= 180:
                            return n.attrib.copy()
                except ET.ParseError:
                    pass
            time.sleep(0.010)
        return None

    def _workflow_type_phone_after_clear(self, serial, digits):
        """Type the complete subscriber number after the initial phone clear, without clearing again."""
        digits = re.sub(r"\D", "", str(digits or ""))
        if not digits:
            return False

        live = self._workflow_find_phone_field_live(serial, timeout=1)
        if not live:
            return False
        point = self._workflow_bounds_center(live.get("bounds"))
        if not point or not self._workflow_tap_point(serial, point):
            return False
        live = self._workflow_wait_phone_focus(serial, live, timeout=0.35) or live

        # IMPORTANT: no second clear here. Send the whole saved number in one operation.
        if not self._workflow_input_end_and_text(serial, digits, timeout=1):
            return False
        if self._workflow_node_value_near(serial, live, digits, timeout=0.45):
            return True

        # Recovery for the exact observed failure mode: first digit missing from the phone field.
        current = None
        xml = self._workflow_dump_ui(serial, force=True)
        if xml:
            try:
                root = ET.fromstring(xml)
                for n in root.iter("node"):
                    cls = n.attrib.get("class", "")
                    editable = n.attrib.get("editable", "false") == "true"
                    if "EditText" not in cls and not editable:
                        continue
                    val = re.sub(r"\D", "", n.attrib.get("text", "") or "")
                    if len(digits) > 1 and val == digits[1:]:
                        current = n.attrib.copy()
                        break
            except ET.ParseError:
                pass
        if current:
            cp = self._workflow_bounds_center(current.get("bounds"))
            if cp:
                self._workflow_tap_point(serial, cp)
                self._workflow_wait_phone_focus(serial, current, timeout=0.30)
                self._workflow_input_keyevent_direct(serial, 122)  # HOME
                if self._workflow_input_text_direct(serial, digits[0], timeout=0.65):
                    return self._workflow_node_value_near(serial, current, digits, timeout=0.55)
        return False

    def _workflow_save_debug(self, serial, tag="workflow"):
        """Disabled: errors do not create screenshots or files."""
        return
        try:
            stamp = time.strftime("%Y%m%d_%H%M%S")
            folder = os.path.dirname(os.path.abspath(__file__))
            xml = self._workflow_dump_ui(serial)
            if xml:
                open(os.path.join(folder, f"{tag}_{stamp}.xml"), "w", encoding="utf-8").write(xml)
            img = self._workflow_screencap(serial)
            if img is not None:
                img.save(os.path.join(folder, f"{tag}_{stamp}.png"))
        except Exception:
            pass

    def action_clear(self):
        self._set_status("Clear TG & Change IP dialog opened", "info")
        pkg = self.target_pkg_var.get().strip() or DEFAULT_TELEGRAM_PACKAGE
        app_name = self.target_name_var.get().strip() or "Telegram Web"
        if not self.device_serial:
            self._set_status("No device selected", "error")
            return

        if self._confirm_clear_data(app_name, pkg):
            serial = self.device_serial
            if not serial:
                self._set_status("No device selected", "error")
                return
            with self._clear_workflow_lock:
                if serial in self._clear_workflow_serials:
                    self._set_status("Clear Telegram Data is already running on this device", "warn")
                    return
                self._clear_workflow_serials.add(serial)
            self._refresh_action_state()
            threading.Thread(
                target=self._run_clear_workflow,
                args=(serial, pkg),
                daemon=True,
                name=f"ClearTelegram-{serial}",
            ).start()

    def _workflow_launch_app(self, serial, pkg):
        """Launch via am start with a cached launcher component; falls back to the original monkey call."""
        cache = getattr(self, "_launch_component_cache", None)
        if cache is None:
            cache = self._launch_component_cache = {}
        comp = cache.get(pkg)
        if not comp:
            r = self._workflow_shell(
                serial,
                f"cmd package resolve-activity --brief -c android.intent.category.LAUNCHER {shlex.quote(pkg)}",
                timeout=4,
            )
            if r and r.returncode == 0:
                for line in reversed((r.stdout or "").strip().splitlines()):
                    line = line.strip()
                    if "/" in line and " " not in line:
                        comp = line
                        cache[pkg] = comp
                        break
        if comp:
            r = self._workflow_shell(
                serial,
                "am start -a android.intent.action.MAIN -c android.intent.category.LAUNCHER "
                f"-n {shlex.quote(comp)}",
                timeout=5,
            )
            if r is not None and r.returncode == 0 and "error" not in (r.stdout or "").lower():
                return
        self._workflow_adb_root(
            serial, f"monkey -p {shlex.quote(pkg)} -c android.intent.category.LAUNCHER 1", timeout=5
        )

    def _workflow_vpn_info(self, serial, max_seconds=6.0):
        """(country_code, public_ip) of the phone as the internet sees it, or ('', '') if unavailable.
        Independent of Nord's screen layout. Tries wget, toybox wget, then a raw HTTP request via nc."""
        inner_cmds = (
            "wget -q -O - -T 4 'http://ip-api.com/line/?fields=countryCode,query' 2>/dev/null",
            "toybox wget -q -O - -T 4 'http://ip-api.com/line/?fields=countryCode,query' 2>/dev/null",
            "printf 'GET /line/?fields=countryCode,query HTTP/1.0\\r\\nHost: ip-api.com\\r\\n\\r\\n' | nc -w 4 ip-api.com 80 2>/dev/null",
        )
        order = list(range(len(inner_cmds)))
        known = getattr(self, "_geo_cmd_index", None)
        if known is not None:
            order = [known] + [i for i in order if i != known]
        deadline = time.monotonic() + max_seconds
        while time.monotonic() < deadline:
            for idx in order:
                if self._cancel_workflow.is_set():
                    raise RuntimeError("Cancelled by user")
                if time.monotonic() >= deadline:
                    break
                t0 = time.monotonic()
                # shlex.quote keeps pipes/quotes inside ONE remote `sh -c` argument.
                r = self._workflow_shell(serial, shlex.quote(inner_cmds[idx]), timeout=7)
                out = (r.stdout or "") if r else ""
                code = ip = ""
                for line in out.replace("\r", "").splitlines():
                    line = line.strip()
                    if not code and re.fullmatch(r"[A-Z]{2}", line):
                        code = line
                    elif not ip and (
                        re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", line)
                        or (line.count(":") >= 2 and re.fullmatch(r"[0-9a-fA-F:]+", line))
                    ):
                        ip = line
                if code:
                    self._geo_cmd_index = idx
                    self._log(f"[timing] country lookup (method {idx}): {time.monotonic()-t0:.1f}s", "info")
                    return code, ip
            time.sleep(0.4)
        return "", ""

    def _workflow_wait_vpn_ready(self, serial, old_ip, max_seconds=25.0):
        """Wait until the phone's public IP is no longer the pre-reconnect one.
        Nord's screen can still show the OLD 'Connected + Pause' for a moment after Reconnect is pressed,
        so the screen alone is not proof that the new tunnel is up. Returns (country, ip, ip_changed)."""
        deadline = time.monotonic() + max_seconds
        last = ("", "")
        while time.monotonic() < deadline:
            if self._cancel_workflow.is_set():
                raise RuntimeError("Cancelled by user")
            code, ip = self._workflow_vpn_info(serial, max_seconds=6.0)
            if code:
                last = (code, ip)
                if not old_ip or not ip or ip != old_ip:
                    return code, ip, True
            time.sleep(0.5)
        return last[0], last[1], False

    def _workflow_handle_permission_prompts(self, serial, generic_markers, calm=1.4, max_seconds=15.0):
        """Telegram asks for call permissions as soon as its phone screen appears: first its own
        'Continue' prompt, then one or two Android 'Allow' dialogs. They arrive with a delay (the old
        0.45 s window only worked because screen reads were slow), so keep going until nothing new has
        appeared for `calm` seconds."""
        deny = ["don't allow", "don\u2019t allow", "dont allow", "deny", "اجازه نده"]
        system_markers = (
            "permission_allow_button", "permission_deny_button", "grant_dialog", "permission_message",
            "phone call logs", "call logs", "manage phone calls", "make and manage",
        )
        last_activity = time.monotonic()
        deadline = last_activity + max_seconds
        first = True
        while time.monotonic() < deadline:
            xml = self._workflow_dump_ui(serial, max_age=(3.0 if first else None))
            first = False
            low = (xml or "").lower()
            acted = False
            if low:
                if "receive calls" in low or "read the call log" in low:
                    acted = self._workflow_find_and_tap(
                        serial, ["continue", "ادامه"], timeout=0.5, interval=0.02, max_age=3.0, single_pass=True
                    )
                    if acted:
                        self._log("Telegram call-permission prompt: Continue", "info")
                elif any(m in low for m in system_markers):
                    acted = self._workflow_find_and_tap(
                        serial, ["permission_allow_button", "allow", "اجازه دادن"],
                        timeout=0.5, interval=0.02, exclude_markers=deny, max_age=3.0, single_pass=True,
                    )
                    if acted:
                        self._log("Android permission dialog: Allow", "info")
                else:
                    acted = self._workflow_find_and_tap(
                        serial, generic_markers, timeout=0.5, interval=0.02,
                        exclude_markers=deny, max_age=3.0, single_pass=True,
                    )
            if acted:
                last_activity = time.monotonic()
                time.sleep(0.15)
                continue
            if time.monotonic() - last_activity >= calm:
                return
            time.sleep(0.12)

    def _workflow_send_telegram_code(self, serial, timeout=25.0):
        """Press Telegram's Next/Done (round button), accept 'Is this the correct number?' and any call
        permission prompt that shows up, and confirm that the code screen opened. True = code requested."""
        sent_markers = (
            "we've sent", "we\u2019ve sent", "we have sent", "sent an sms", "sent you", "enter code",
            "didn't get the code", "didn\u2019t get the code", "resend", "کد را وارد", "ارسال شد",
        )
        phone_screen_markers = ("your phone", "confirm your country code", "phone number")
        # Wording that exists ONLY on the phone-number screen (the code screen also says "your phone").
        phone_only_markers = ("confirm your country code", "enter your phone number")
        error_markers = ("too many attempts", "flood", "banned", "invalid phone", "phone number is invalid")
        deny = ["don't allow", "don\u2019t allow", "dont allow", "deny", "اجازه نده"]
        system_markers = (
            "permission_allow_button", "permission_deny_button", "grant_dialog", "permission_message",
            "phone call logs", "call logs", "manage phone calls", "make and manage",
        )
        fab_markers = ["done", "next", "send code", "انجام شد", "بعدی"]

        def press_next(max_age):
            if self._workflow_find_and_tap(
                serial, fab_markers, timeout=0.5, interval=0.02, max_age=max_age, single_pass=True
            ):
                return True
            # Round button not exposed by the UI tree: the keyboard action key does the same thing.
            self._workflow_shell(serial, "input keyevent 66", timeout=3)
            self._workflow_xml_cache.pop(serial, None)
            return False

        press_next(5.0)
        t_pressed = time.monotonic()
        retried = False
        deadline = t_pressed + timeout
        while time.monotonic() < deadline:
            xml = self._workflow_dump_ui(serial, force=True)
            low = (xml or "").lower()
            if low:
                if any(m in low for m in error_markers):
                    self._log("Telegram refused the number / rate-limit message detected", "error")
                    return False
                if any(m in low for m in sent_markers):
                    return True
                no_dialog = not (
                    "receive calls" in low or "read the call log" in low or "correct number" in low
                    or "is this the correct" in low or any(m in low for m in system_markers)
                )
                if (
                    no_dialog and len(low) > 300 and time.monotonic() - t_pressed > 1.2
                    and not any(m in low for m in phone_only_markers)
                ):
                    return True     # the phone-number screen is gone: the next screen (code / call) is open
                if "receive calls" in low or "read the call log" in low:
                    if self._workflow_find_and_tap(serial, ["continue", "ادامه"], timeout=0.5, interval=0.02, max_age=3.0, single_pass=True):
                        self._log("Telegram call-permission prompt: Continue", "info")
                        continue
                elif any(m in low for m in system_markers):
                    if self._workflow_find_and_tap(
                        serial, ["permission_allow_button", "allow", "اجازه دادن"],
                        timeout=0.5, interval=0.02, exclude_markers=deny, max_age=3.0, single_pass=True,
                    ):
                        self._log("Android permission dialog: Allow", "info")
                        continue
                elif "correct number" in low or "is this the correct" in low:
                    if self._workflow_find_and_tap(serial, ["yes", "بله"], timeout=0.5, interval=0.02, max_age=3.0, single_pass=True):
                        self._log("Telegram: confirmed the number (Yes)", "info")
                        continue
                elif (
                    any(m in low for m in phone_screen_markers)
                    and not retried and time.monotonic() - t_pressed > 4.0
                ):
                    retried = True      # nothing happened for 4 s: press once more
                    press_next(None)
            time.sleep(0.15)
        return False

    def _notify_finished(self, ok=True):
        """Short non-blocking beep when the workflow ends (rising = success, low = problem)."""
        if not NOTIFY_SOUND:
            return

        def _beep():
            try:
                import winsound
                if ok:
                    winsound.Beep(1000, 110)
                    winsound.Beep(1450, 160)
                else:
                    winsound.Beep(450, 350)
            except Exception:
                pass

        threading.Thread(target=_beep, daemon=True, name="NotifyBeep").start()

    def _run_clear_workflow(self, serial, pkg):
        _t0 = time.monotonic()
        mark = lambda label: self._log(f"[timing] {label}: {time.monotonic()-_t0:.1f}s", "info")
        self._cancel_workflow.clear()
        self._u2_prewarm(serial)
        try:
            if isinstance(getattr(self, "_workflow_screen_cache", None), dict):
                self._workflow_screen_cache.pop(serial, None)

            # Step 1: clear Telegram and immediately move to the VPN stage.
            self._set_status("Clearing Telegram application data...", "info")
            self._workflow_adb_root(serial, f"pm clear {shlex.quote(pkg)}", timeout=8)

            mark("pm clear done")
            old_ip = ""
            if NORD_REQUIRED_COUNTRY:
                _old_country, old_ip = self._workflow_vpn_info(serial, max_seconds=3.0)
            # Step 2: Nord reconnect. First try the explicit Connect activity so there is
            # no timing race around the three-dot menu. Only if that fails do we open Nord
            # and click the three dots ONCE.
            self._set_status("Starting NordVPN Reconnect...", "info")
            reconnect_started = self._workflow_nord_direct_reconnect(serial)

            if not reconnect_started:
                self._set_status("Opening NordVPN — one menu click...", "info")
                self._workflow_launch_app(serial, NORDVPN_PACKAGE)
                # Wait for actual Nord content (the old foreground probe cost ~5 s and its result was unused).
                self._workflow_wait_node_any(serial, ["pause", "connected", "disconnect", "connect"], timeout=6.0)
                if not self._workflow_tap_nord_9132_legacy_once(serial):
                    raise RuntimeError("Could not click the NordVPN three-dot menu")
                time.sleep(0.22)
                if not self._legacy_reconnect_after_menu(serial):
                    raise RuntimeError("NordVPN Reconnect was not found after opening the menu")

            # Step 3: strict VPN confirmation. This is required before Telegram opens.
            self._set_status("Confirming NordVPN Connected + Pause...", "info")
            if not self._check_nord_connected(serial, timeout=25):
                raise RuntimeError("VPN was not confirmed: both Connected/Disconnect state and Pause were not detected")

            mark("VPN confirmed")
            t_confirmed = time.monotonic()
            # Required timing from the user's workflow: at least one second after confirmation.
            self._set_status("✓ NordVPN Connected + Pause confirmed — checking the new IP...", "ok")

            # The screen can still show the OLD Connected state right after Reconnect, so wait for a NEW public IP
            # and make sure it exits in the required country BEFORE Telegram sees the network.
            vpn_note = "verified"
            if NORD_REQUIRED_COUNTRY:
                self._set_status(f"Waiting for the new VPN IP ({NORD_REQUIRED_COUNTRY})...", "info")
                country, new_ip, ip_changed = self._workflow_wait_vpn_ready(serial, old_ip)
                mark(f"VPN {country or 'unknown'}, " + (
                    "old IP unknown" if not old_ip else ("new IP" if ip_changed else "IP unchanged")))
                if ENFORCE_REQUIRED_COUNTRY and country and country != NORD_REQUIRED_COUNTRY:
                    raise RuntimeError(
                        f"VPN is connected to {country}, not {NORD_REQUIRED_COUNTRY} - Telegram was NOT opened"
                    )
                if not country:
                    self._log("VPN country could not be verified from the phone - continuing without the check", "error")
                    vpn_note = "not country-verified"
                elif not old_ip:
                    vpn_note = f"{country} (previous IP unknown - change not verified)"
                elif not ip_changed:
                    self._log("VPN IP did not change after Reconnect (same exit IP as before)", "error")
                    vpn_note = f"{country} (IP unchanged!)"
                else:
                    vpn_note = f"{country}, new IP"

            remaining = 1.0 - (time.monotonic() - t_confirmed)
            if remaining > 0:
                time.sleep(remaining)

            # Step 4: Telegram launch and foreground synchronization.
            self._set_status("Launching Telegram Web...", "info")
            self._workflow_launch_app(serial, pkg)

            self._set_status("Opening Telegram welcome screen...", "info")
            self._workflow_wait_node_any(
                serial,
                ["start messaging", "startmessaging", "start_messaging", "welcome to telegram"],
                timeout=6.0,
            )

            # Step 5: Start Messaging MUST succeed; otherwise stop instead of falsely reporting success.
            self._set_status("Clicking Telegram Start Messaging...", "info")
            if not self._workflow_click_telegram_start(serial):
                raise RuntimeError("Telegram Start Messaging could not be clicked")

            mark("Start Messaging clicked")
            # Step 6: Continue / Allow immediately as they appear.
            continue_markers = ["continue", "allow", "next", "ادامه", "اجازه دادن", "مجاز است"]
            self._workflow_handle_permission_prompts(serial, continue_markers)

            # Step 7: Telegram phone screen. MANUAL FLOW ONLY:
            # 1) clear the phone field once;
            # 2) manually type +<country_code> in the country-code field;
            # 3) re-find the phone field, confirm focus, and type the full subscriber number.
            # Never open/select a country from Telegram's country list.
            self._set_status("Clearing phone fields...", "info")

            saved_cc = re.sub(r"\D", "", str(self.telegram_clear_phone.get("country_code", "")))
            saved_phone = re.sub(r"\D", "", str(self.telegram_clear_phone.get("phone_number", "")))
            if not saved_cc or not saved_phone:
                raise RuntimeError("Saved Telegram country code/phone number is missing")

            # FAST PATH: one hierarchy read + one shell transaction + one verification read.
            # The order is exactly the proven manual flow: clear previous phone -> +CC -> phone.
            if not self._workflow_fast_manual_phone_entry(serial, saved_cc, saved_phone):
                # SAFETY FALLBACK: preserve the previously working v29 verified/manual route.
                phone_node = self._workflow_find_phone_field_live(serial, timeout=1.2)
                if not phone_node:
                    raise RuntimeError("Phone-number field not found")

                if not self._workflow_clear_field(
                    serial, phone_node, minimum_delete=max(8, len(saved_phone) + 2)
                ):
                    raise RuntimeError("Could not clear the phone-number field")

                self._set_status(f"Entering country code +{saved_cc}...", "info")
                code_node = self._workflow_find_editable_node(
                    serial,
                    ["country code", "country", "code", "+" + saved_cc, saved_cc],
                    timeout=1,
                )
                if not code_node:
                    raise RuntimeError("Country-code field not found")
                if not self._workflow_set_country_code_verified(
                    serial, code_node, saved_cc, verify_timeout=0.45
                ):
                    raise RuntimeError(f"Could not reliably enter +{saved_cc}")

                self._set_status(f"Entering phone number {saved_phone}...", "info")
                if not self._workflow_type_phone_after_clear(serial, saved_phone):
                    raise RuntimeError("Could not reliably enter the saved phone number")

            if self.telegram_clear_phone.get("auto_send", True):
                mark("phone entered")
                self._set_status("Requesting the Telegram code...", "info")
                code_requested = self._workflow_send_telegram_code(serial)
                mark("code requested (TOTAL)" if code_requested else "code request NOT confirmed")
                if code_requested:
                    self._set_status(
                        f"✓ Complete in {time.monotonic()-_t0:.0f}s: VPN {vpn_note}, +{saved_cc} {saved_phone} entered and the code was requested.",
                        "ok",
                    )
                    self._notify_finished(True)
                else:
                    self._set_status(
                        f"⚠ +{saved_cc} {saved_phone} entered, but the code screen was not confirmed — check the phone and press Next yourself if needed.",
                        "error",
                    )
                    self._notify_finished(False)
            else:
                mark("phone entered (TOTAL)")
                self._set_status(
                    f"✓ Complete in {time.monotonic()-_t0:.0f}s: VPN {vpn_note}, Telegram Start Messaging clicked, phone cleared once, +{saved_cc} {saved_phone} entered manually — continue by hand.",
                    "ok",
                )
                self._notify_finished(True)

        except Exception as exc:
            # Do not create debug files or screenshots on workflow errors.
            # Keep only the visible error message.
            self._set_status(f"✕ Workflow stopped safely: {type(exc).__name__}: {exc}", "error")
            if "Cancelled by user" not in str(exc):
                self._notify_finished(False)
        finally:
            self._cancel_workflow.clear()
            with self._clear_workflow_lock:
                self._clear_workflow_serials.discard(serial)
            self.after(0, self._refresh_action_state)

    def _legacy_reconnect_after_menu(self, serial):
        # Compatibility alias kept separate so no older caller silently changes behavior.
        return self._legacy_reconnect_after_menu_impl(serial)

    def _legacy_reconnect_after_menu_impl(self, serial):
        return self._workflow_legacy_reconnect_after_menu(serial)

    def action_select_callino(self):
        """Open the Callino bot, choose Send Account, and type the saved phone number."""
        self.callino_selected = True
        self.btn_callino.configure(
            text="☑  کالینو", fg_color="#14532D", hover_color="#166534"
        )
        self.btn_service_2.configure(
            text="☐  نیو وان", state="normal",
            fg_color="#1B3552", hover_color="#284D73",
        )
        self.btn_service_3.configure(text="☐  TG Get", state="normal", fg_color="#1B3552", hover_color="#284D73")

        # Read the same number saved by Clear TG & Change IP.
        saved = self.telegram_clear_phone or self._load_telegram_clear_phone()
        cc = re.sub(r"\D", "", str(saved.get("country_code", "")))
        phone = re.sub(r"\D", "", str(saved.get("phone_number", "")))
        full_number = f"+{cc}{phone}" if cc and phone else ""
        if not full_number:
            self._set_status("✕ ابتدا شماره را در بخش Clear TG & Change IP ذخیره کن", "error")
            return

        def worker():
            try:
                reader_serial, notification_baseline = self._prepare_tg_code_reader("کالینو")
                if os.name != "nt":
                    raise RuntimeError("این عملیات فقط در Telegram Desktop ویندوز پشتیبانی می‌شود")

                user32 = ctypes.windll.user32
                SW_RESTORE = 9
                target = {"hwnd": None, "fallback": None}
                os.startfile("tg://resolve?domain=OzvaccBot")
                time.sleep(1.5)

                EnumWindows = user32.EnumWindows
                EnumWindows.argtypes = [
                    ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p),
                    ctypes.c_void_p,
                ]
                EnumWindows.restype = ctypes.c_bool
                GetWindowTextLengthW = user32.GetWindowTextLengthW
                GetWindowTextW = user32.GetWindowTextW
                IsWindowVisible = user32.IsWindowVisible

                @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
                def enum_cb(hwnd, _lparam):
                    if not IsWindowVisible(hwnd):
                        return True
                    length = GetWindowTextLengthW(hwnd)
                    if length <= 0:
                        return True
                    buf = ctypes.create_unicode_buffer(length + 1)
                    GetWindowTextW(hwnd, buf, length + 1)
                    title = buf.value.lower()
                    if "ozvaccbot" in title or "دریافت اکانت" in title or "received" in title:
                        target["hwnd"] = hwnd
                        return False
                    if "telegram" in title:
                        target["fallback"] = hwnd
                    return True

                for _ in range(20):
                    EnumWindows(enum_cb, 0)
                    if target["hwnd"]:
                        break
                    time.sleep(0.5)

                hwnd = target["hwnd"] or target["fallback"]
                if not hwnd:
                    raise RuntimeError("پنجره Telegram Desktop پیدا نشد")

                # Keep Telegram windowed, as requested.
                user32.ShowWindow(hwnd, SW_RESTORE)
                user32.BringWindowToTop(hwnd)
                user32.SetForegroundWindow(hwnd)
                time.sleep(1.0)

                # Click the bot's green reply-keyboard button.
                rect = ctypes.wintypes.RECT()
                if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                    raise RuntimeError("ابعاد پنجره تلگرام خوانده نشد")
                width = rect.right - rect.left
                height = rect.bottom - rect.top
                if width < 300 or height < 400:
                    raise RuntimeError("اندازه پنجره تلگرام برای کلیک خودکار مناسب نیست")
                user32.SetCursorPos(rect.left + int(width * 0.50), rect.top + int(height * 0.80))
                time.sleep(0.15)
                user32.mouse_event(0x0002, 0, 0, 0, 0)
                user32.mouse_event(0x0004, 0, 0, 0, 0)

                # Allow the bot's phone-number prompt to arrive before typing.
                time.sleep(5.0)
                user32.SetForegroundWindow(hwnd)
                time.sleep(0.25)

                # Use the Telegram CLIENT area instead of an estimated outer-window
                # percentage. Click well inside the message composer, not at the bottom edge.
                client = ctypes.wintypes.RECT()
                if not user32.GetClientRect(hwnd, ctypes.byref(client)):
                    raise RuntimeError("ابعاد داخلی پنجره تلگرام خوانده نشد")
                client_width = client.right - client.left
                client_height = client.bottom - client.top
                if client_width < 300 or client_height < 300:
                    raise RuntimeError("ابعاد داخلی پنجره تلگرام نامعتبر است")
                point = ctypes.wintypes.POINT()
                point.x = int(client_width * 0.55)
                point.y = client_height - 38
                if not user32.ClientToScreen(hwnd, ctypes.byref(point)):
                    raise RuntimeError("مختصات کادر پیام تلگرام محاسبه نشد")
                user32.SetCursorPos(point.x, point.y)
                time.sleep(0.12)
                user32.mouse_event(0x0002, 0, 0, 0, 0)
                user32.mouse_event(0x0004, 0, 0, 0, 0)
                time.sleep(0.35)

                # Send actual Unicode keyboard input. This avoids relying on clipboard
                # ownership/paste timing, which can fail even when the click succeeds.
                class KEYBDINPUT(ctypes.Structure):
                    _fields_ = [
                        ("wVk", ctypes.wintypes.WORD),
                        ("wScan", ctypes.wintypes.WORD),
                        ("dwFlags", ctypes.wintypes.DWORD),
                        ("time", ctypes.wintypes.DWORD),
                        ("dwExtraInfo", ctypes.c_size_t),
                    ]

                class MOUSEINPUT(ctypes.Structure):
                    _fields_ = [
                        ("dx", ctypes.wintypes.LONG),
                        ("dy", ctypes.wintypes.LONG),
                        ("mouseData", ctypes.wintypes.DWORD),
                        ("dwFlags", ctypes.wintypes.DWORD),
                        ("time", ctypes.wintypes.DWORD),
                        ("dwExtraInfo", ctypes.c_size_t),
                    ]

                class HARDWAREINPUT(ctypes.Structure):
                    _fields_ = [
                        ("uMsg", ctypes.wintypes.DWORD),
                        ("wParamL", ctypes.wintypes.WORD),
                        ("wParamH", ctypes.wintypes.WORD),
                    ]

                class INPUT_UNION(ctypes.Union):
                    _fields_ = [
                        ("ki", KEYBDINPUT),
                        ("mi", MOUSEINPUT),
                        ("hi", HARDWAREINPUT),
                    ]

                class INPUT(ctypes.Structure):
                    _anonymous_ = ("data",)
                    _fields_ = [
                        ("type", ctypes.wintypes.DWORD),
                        ("data", INPUT_UNION),
                    ]

                INPUT_KEYBOARD = 1
                KEYEVENTF_KEYUP = 0x0002
                KEYEVENTF_UNICODE = 0x0004
                SendInput = user32.SendInput
                SendInput.argtypes = [ctypes.wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
                SendInput.restype = ctypes.wintypes.UINT

                sent_chars = 0
                for char in full_number:
                    down = INPUT()
                    down.type = INPUT_KEYBOARD
                    down.ki = KEYBDINPUT(0, ord(char), KEYEVENTF_UNICODE, 0, 0)
                    up = INPUT()
                    up.type = INPUT_KEYBOARD
                    up.ki = KEYBDINPUT(0, ord(char), KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, 0, 0)
                    pair = (INPUT * 2)(down, up)
                    sent = SendInput(2, pair, ctypes.sizeof(INPUT))
                    if sent != 2:
                        raise RuntimeError(f"ارسال صفحه‌کلیدی شماره در کاراکتر {sent_chars + 1} متوقف شد")
                    sent_chars += 1
                    time.sleep(0.025)

                # Give Telegram time to render the typed number, then press Enter.
                time.sleep(0.6)
                enter_pair = (INPUT * 2)()
                enter_pair[0].type = INPUT_KEYBOARD
                enter_pair[0].ki = KEYBDINPUT(0x0D, 0, 0, 0, 0)
                enter_pair[1].type = INPUT_KEYBOARD
                enter_pair[1].ki = KEYBDINPUT(0x0D, 0, KEYEVENTF_KEYUP, 0, 0)
                if SendInput(2, enter_pair, ctypes.sizeof(INPUT)) != 2:
                    raise RuntimeError("فشردن Enter به تلگرام ارسال نشد")

                self._log("کالینو: شماره برای ربات ارسال شد؛ اکنون منتظر کد تأیید روی موبایل هستم.", "ok")
                if reader_serial:
                    self.after(0, lambda: self._set_status("کالینو — منتظر خواندن کد از موبایل...", "info"))
                    self._tg_get_wait_for_code(
                        reader_serial, timeout_seconds=150,
                        notification_baseline=notification_baseline,
                        service_name="کالینو",
                    )
                else:
                    self.after(0, lambda n=full_number: self._set_status(
                        f"✓ شماره {n} ارسال شد؛ برای خواندن کد، موبایل باید با ADB متصل باشد.", "warn"
                    ))
            except Exception as exc:
                self.after(0, lambda e=str(exc): self._set_status(
                    f"✕ اجرای کالینو ناموفق بود: {e}", "error"
                ))

        threading.Thread(target=worker, daemon=True).start()


    def _tg_get_adb_output(self, serial, args, timeout=12):
        """Run one ADB command for the TG Get OTP reader and return decoded output."""
        command = [self.adb_path, "-s", serial, *args]
        try:
            result = subprocess.run(
                command, capture_output=True, timeout=timeout,
                creationflags=safe_creationflags(),
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f"مهلت اجرای ADB تمام شد: {' '.join(args[:3])}") from exc
        except Exception as exc:
            raise RuntimeError(f"اجرای ADB ناموفق بود: {exc}") from exc
        stdout = result.stdout.decode("utf-8", errors="replace") if isinstance(result.stdout, bytes) else (result.stdout or "")
        stderr = result.stderr.decode("utf-8", errors="replace") if isinstance(result.stderr, bytes) else (result.stderr or "")
        return result.returncode, stdout, stderr

    @staticmethod
    def _tg_get_normalize_digits(value):
        return str(value or "").translate(str.maketrans(
            "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"
        ))

    @classmethod
    def _tg_get_codes_in_text(cls, value):
        """Extract only a 5/6-digit number close to an explicit login-code phrase."""
        value = cls._tg_get_normalize_digits(value)
        context_re = re.compile(
            r"(?i)(?:login|verification|verify|sign[ -]?in|one[- ]time|otp|code|کد|ورود|تأیید|تایید)"
        )
        contexts = list(context_re.finditer(value))
        numbers = list(re.finditer(r"(?<!\d)(\d{5,6})(?!\d)", value))
        if not contexts or not numbers:
            return []

        # A number elsewhere in a notification (timestamp, device id, etc.) must not
        # be accepted just because the word "code" appears somewhere in the record.
        ranked = []
        for number in numbers:
            distance = min(
                min(abs(number.start() - ctx.end()), abs(number.end() - ctx.start()))
                for ctx in contexts
            )
            if distance <= 72:
                ranked.append((distance, number.start(), number.group(1)))
        if not ranked:
            return []

        ranked.sort(key=lambda item: (item[0], item[1]))
        best_distance = ranked[0][0]
        best_codes = []
        for distance, _position, code in ranked:
            if distance != best_distance:
                break
            if code not in best_codes:
                best_codes.append(code)
        # If two different numbers are equally close to the code phrase, do not guess.
        return best_codes if len(best_codes) == 1 else []

    @staticmethod
    def _tg_get_notification_records(dump):
        markers = list(re.finditer(r"NotificationRecord\s*[({]", dump or ""))
        if markers:
            records = []
            for index, marker in enumerate(markers):
                stop = markers[index + 1].start() if index + 1 < len(markers) else len(dump)
                records.append(dump[marker.start():stop])
            return records

        # Fallback for Android/OEM builds that omit NotificationRecord labels.
        package_re = re.compile(r"org\.telegram\.messenger(?:\.web)?(?=$|[\s,)}])", re.IGNORECASE)
        records = []
        for hit in package_re.finditer(dump or ""):
            left, right = max(0, hit.start() - 1800), min(len(dump), hit.end() + 4000)
            records.append(dump[left:right])
        return records

    @staticmethod
    def _tg_get_notification_body_fields(record):
        """Read only message-bearing Android notification extras, never the whole dump record."""
        fields = []
        body_re = re.compile(
            r"(?i)^\s*(?:android\.)?(?:text|bigText|tickerText)\s*=\s*(.*)$"
        )
        for line in (record or "").splitlines():
            match = body_re.match(line)
            if not match:
                continue
            value = match.group(1).strip()
            value = re.sub(r"(?i)^(?:String|CharSequence)\s*[({]\s*", "", value)
            value = value.rstrip(" )]}\t")
            if value and value not in fields:
                fields.append(value)

        # Some Android versions print extras inline instead of one item per line.
        if not fields:
            inline_re = re.compile(
                r"(?i)(?:android\.)?(?:text|bigText|tickerText)\s*=\s*(?:String\s*[({]\s*)?([^\n]*?)(?=\s*,\s*android\.|\s*\)\s*(?:,|$)|$)"
            )
            for match in inline_re.finditer(record or ""):
                value = match.group(1).strip().rstrip(" )]}\t")
                if value and value not in fields:
                    fields.append(value)
        return fields

    @staticmethod
    def _tg_get_notification_post_time(record):
        """Return Android notification postTime as an epoch value when exposed by dumpsys."""
        match = re.search(r"\bpostTime\s*=\s*(\d{10,16})", record or "", re.IGNORECASE)
        if not match:
            return None
        try:
            value = int(match.group(1))
            # Android dumpsys normally reports milliseconds; tolerate seconds too.
            return value / 1000.0 if value > 10_000_000_000 else float(value)
        except (TypeError, ValueError):
            return None

    def _tg_get_notification_fingerprint(self, record):
        key_match = re.search(r"\bkey\s*=\s*([^\s,})]+)", record or "", re.IGNORECASE)
        post_time = self._tg_get_notification_post_time(record)
        bodies = tuple(self._tg_get_notification_body_fields(record))
        if post_time is not None:
            return (key_match.group(1) if key_match else "", post_time, bodies)
        # Exact-record fallback for Android builds that do not print postTime.
        return (key_match.group(1) if key_match else "", bodies, (record or "").strip())

    def _tg_get_capture_notification_baseline(self, serial):
        """Snapshot existing Telegram notifications before sending the TG Get request."""
        rc, dump, err = self._tg_get_adb_output(
            serial, ["shell", "dumpsys", "notification", "--noredact"], timeout=18
        )
        if not dump.strip():
            detail = (err or f"کد خروجی ADB: {rc}").strip()
            raise RuntimeError("امکان ثبت اعلان‌های قبلی وجود ندارد؛ " + detail[:220])

        package_re = re.compile(r"org\.telegram\.messenger(?:\.web)?(?=$|[\s,)}])", re.IGNORECASE)
        title_re = re.compile(
            r"(?:android\.title\s*=\s*(?:String\s*[({]\s*)?Telegram(?:\s*[)}])?|\btitle\s*=\s*Telegram)",
            re.IGNORECASE,
        )
        baseline = set()
        for record in self._tg_get_notification_records(dump):
            if package_re.search(record) and title_re.search(record):
                baseline.add(self._tg_get_notification_fingerprint(record))
        return baseline

    def _prepare_tg_code_reader(self, service_name, debug_logger=None):
        """Validate the connected ADB device and snapshot old Telegram notifications."""
        def report(message, level="info"):
            line = f"{service_name}: {message}"
            self._log(line, level)
            if debug_logger is not None:
                method = getattr(debug_logger, {"ok": "info", "warn": "warning", "error": "error"}.get(level, "info"), None)
                if method:
                    method(line)

        serial = (getattr(self, "device_serial", "") or "").strip()
        if not serial:
            report("موبایل ADB متصل نیست؛ ادامهٔ کار ربات انجام می‌شود اما خواندن کد فعال نخواهد شد.", "warn")
            return None, None

        try:
            rc, state_out, state_err = self._tg_get_adb_output(serial, ["get-state"], timeout=6)
            if rc != 0 or state_out.strip().lower() != "device":
                raise RuntimeError((state_err or state_out or f"ADB exit={rc}").strip()[:180])
        except Exception as exc:
            report(f"اتصال ADB برای خواندن کد آماده نیست؛ ادامهٔ ربات بدون خواندن خودکار کد. جزئیات: {exc}", "warn")
            return None, None

        report(f"اتصال ADB به موبایل تأیید شد ({serial}).", "ok")
        try:
            baseline = self._tg_get_capture_notification_baseline(serial)
            report(f"وضعیت {len(baseline)} اعلان قبلی Telegram ثبت شد؛ اعلان قدیمی به‌عنوان کد جدید پذیرفته نمی‌شود.", "info")
        except Exception as exc:
            baseline = None
            report(f"ثبت اعلان‌های قبلی ناموفق بود؛ اعلان‌ها برای استخراج کد استفاده نمی‌شوند و فقط صفحهٔ باز تلگرام بررسی می‌شود. جزئیات: {exc}", "warn")
        return serial, baseline

    def _tg_get_read_notification_code(self, serial, notification_baseline=None):
        """Read a NEW Telegram login-code notification, excluding records already present."""
        if notification_baseline is None:
            # Without a pre-request snapshot, an old notification could be mistaken for
            # the code for this request. Fail closed and let the live-chat reader try.
            return None

        rc, dump, err = self._tg_get_adb_output(
            serial, ["shell", "dumpsys", "notification", "--noredact"], timeout=18
        )
        if not dump.strip():
            detail = (err or f"کد خروجی ADB: {rc}").strip()
            raise RuntimeError("خروجی اعلان‌های اندروید خالی است؛ " + detail[:220])

        package_re = re.compile(r"org\.telegram\.messenger(?:\.web)?(?=$|[\s,)}])", re.IGNORECASE)
        title_re = re.compile(
            r"(?:android\.title\s*=\s*(?:String\s*[({]\s*)?Telegram(?:\s*[)}])?|\btitle\s*=\s*Telegram)",
            re.IGNORECASE,
        )
        candidates = []
        for index, record in enumerate(self._tg_get_notification_records(dump)):
            if not package_re.search(record) or not title_re.search(record):
                continue
            fingerprint = self._tg_get_notification_fingerprint(record)
            if fingerprint in notification_baseline:
                continue

            # Crucially, inspect only android.text / bigText / tickerText fields.
            # Notification metadata elsewhere in the record may contain unrelated numbers.
            body_codes = []
            for body in self._tg_get_notification_body_fields(record):
                for code in self._tg_get_codes_in_text(body):
                    if code not in body_codes:
                        body_codes.append(code)
            if body_codes:
                candidates.append((self._tg_get_notification_post_time(record), index, body_codes))

        if not candidates:
            return None

        # When Android exposes postTime, choose only the newest newly-posted notification.
        timed = [item for item in candidates if item[0] is not None]
        if timed:
            newest_time = max(item[0] for item in timed)
            latest_codes = []
            for post_time, _index, codes in timed:
                if post_time == newest_time:
                    for code in codes:
                        if code not in latest_codes:
                            latest_codes.append(code)
            return latest_codes[0] if len(latest_codes) == 1 else None

        # If postTime is unavailable, accept only when all new matching records agree.
        unique_codes = []
        for _post_time, _index, codes in candidates:
            for code in codes:
                if code not in unique_codes:
                    unique_codes.append(code)
        return unique_codes[0] if len(unique_codes) == 1 else None

    def _tg_get_read_screen_code(self, serial):
        """Read the visible Telegram chat through UIAutomator; user opens the official chat."""
        rc, raw, err = self._tg_get_adb_output(
            serial, ["exec-out", "uiautomator", "dump", "--compressed", "/dev/tty"], timeout=14
        )
        xml_text = self._extract_ui_xml(raw)
        if not xml_text:
            command = "uiautomator dump --compressed /sdcard/tg_get_ui.xml >/dev/null 2>&1; cat /sdcard/tg_get_ui.xml"
            rc, raw, err = self._tg_get_adb_output(
                serial, ["shell", "sh", "-c", command], timeout=16
            )
            xml_text = self._extract_ui_xml(raw)
        if not xml_text:
            return None
        try:
            root = ET.fromstring(xml_text)
        except ET.ParseError:
            return None

        values = []
        for node in root.iter():
            for attr in ("text", "content-desc"):
                value = (node.attrib.get(attr) or "").strip()
                if value and value not in values:
                    values.append(value)
        if not any(value.casefold() == "telegram" for value in values):
            return None
        codes = self._tg_get_codes_in_text("\n".join(values))
        return codes[0] if len(codes) == 1 else None

    def _tg_get_wait_for_code(self, serial, timeout_seconds=150, notification_baseline=None,
                              service_name="TG Get", debug_logger=None):
        """Poll new Telegram login-code notifications, then the visible Telegram chat."""
        def report(message, level="info"):
            line = f"{service_name}: {message}"
            self._log(line, level)
            if debug_logger is not None:
                method = getattr(debug_logger, {"ok": "info", "warn": "warning", "error": "error"}.get(level, "info"), None)
                if method:
                    method(line)

        report("خواندن کد از موبایل با ADB شروع شد؛ ابتدا فقط اعلان‌های جدید تلگرام بررسی می‌شوند.", "info")
        report("اگر کد در اعلان پیدا نشد، چت رسمی Telegram را روی موبایل باز نگه دار تا متن صفحه هم بررسی شود.", "info")
        started = time.monotonic()
        deadline = started + timeout_seconds
        next_screen_read = started
        next_progress_log = started + 20
        notification_error_logged = False
        screen_error_logged = False

        while time.monotonic() < deadline:
            if notification_baseline is not None:
                try:
                    code = self._tg_get_read_notification_code(serial, notification_baseline)
                    if code:
                        report(f"کد تأیید از اعلان جدید تلگرام خوانده شد: {code}", "ok")
                        self.after(0, lambda c=code, label=service_name: self._set_status(f"✓ {label} — کد تأیید: {c}", "ok"))
                        return code
                except Exception as exc:
                    if not notification_error_logged:
                        report(f"خواندن اعلان با خطا مواجه شد: {exc}", "warn")
                        notification_error_logged = True

            now = time.monotonic()
            if now >= next_screen_read:
                try:
                    code = self._tg_get_read_screen_code(serial)
                    if code:
                        report(f"کد تأیید از صفحهٔ باز Telegram خوانده شد: {code}", "ok")
                        self.after(0, lambda c=code, label=service_name: self._set_status(f"✓ {label} — کد تأیید: {c}", "ok"))
                        return code
                except Exception as exc:
                    if not screen_error_logged:
                        report(f"خواندن صفحهٔ موبایل ممکن نشد: {exc}", "warn")
                        screen_error_logged = True
                next_screen_read = time.monotonic() + 7

            now = time.monotonic()
            if now >= next_progress_log:
                elapsed = int(now - started)
                report(f"اعلان‌های جدید و صفحهٔ تلگرام بررسی شدند؛ هنوز کدی پیدا نشده است ({elapsed} ثانیه).", "info")
                next_progress_log = now + 20
            time.sleep(1.5)

        report(f"تا {timeout_seconds} ثانیه کد جدیدی از اعلان یا چت Telegram پیدا نشد.", "error")
        self.after(0, lambda label=service_name: self._set_status(f"✕ {label} — کد جدید تلگرام در زمان انتظار پیدا نشد؛ لاگ را بررسی کن", "error"))
        return None

    def _tg_get_send_code_to_bot(self, code, hwnd=None, service_name="TG Get"):
        """Focus Telegram Desktop's TG Get chat, put the received code in the message field, and press Enter."""
        code_text = str(code or "").strip()
        if not code_text:
            return False
        if os.name != "nt":
            raise RuntimeError("این عملیات فقط در Telegram Desktop ویندوز پشتیبانی می‌شود")

        user32 = ctypes.windll.user32
        SW_RESTORE = 9

        target_hwnd = hwnd
        if not target_hwnd or not user32.IsWindow(target_hwnd):
            target = {"hwnd": None, "fallback": None}
            EnumWindows = user32.EnumWindows
            EnumWindows.argtypes = [
                ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p),
                ctypes.c_void_p,
            ]
            EnumWindows.restype = ctypes.c_bool
            GetWindowTextLengthW = user32.GetWindowTextLengthW
            GetWindowTextW = user32.GetWindowTextW
            IsWindowVisible = user32.IsWindowVisible

            @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
            def enum_cb(h, _lparam):
                if not IsWindowVisible(h):
                    return True
                length = GetWindowTextLengthW(h)
                if length <= 0:
                    return True
                buf = ctypes.create_unicode_buffer(length + 1)
                GetWindowTextW(h, buf, length + 1)
                title = buf.value.lower()
                if "tg_get2_bot" in title or "tg get" in title:
                    target["hwnd"] = h
                    return False
                if "telegram" in title:
                    target["fallback"] = h
                return True

            for _ in range(10):
                EnumWindows(enum_cb, 0)
                if target["hwnd"]:
                    break
                time.sleep(0.3)
            target_hwnd = target["hwnd"] or target["fallback"]

        if not target_hwnd:
            raise RuntimeError("پنجره Telegram Desktop برای ارسال کد پیدا نشد")

        user32.ShowWindow(target_hwnd, SW_RESTORE)
        user32.BringWindowToTop(target_hwnd)
        user32.SetForegroundWindow(target_hwnd)
        time.sleep(0.35)

        client = ctypes.wintypes.RECT()
        if not user32.GetClientRect(target_hwnd, ctypes.byref(client)):
            raise RuntimeError("ابعاد داخلی پنجره تلگرام خوانده نشد")
        client_width = client.right - client.left
        client_height = client.bottom - client.top
        if client_width < 300 or client_height < 300:
            raise RuntimeError("ابعاد داخلی پنجره تلگرام نامعتبر است")

        point = ctypes.wintypes.POINT()
        point.x = int(client_width * 0.55)
        point.y = client_height - 38
        if not user32.ClientToScreen(target_hwnd, ctypes.byref(point)):
            raise RuntimeError("مختصات کادر پیام تلگرام محاسبه نشد")

        user32.SetCursorPos(point.x, point.y)
        time.sleep(0.12)
        user32.mouse_event(0x0002, 0, 0, 0, 0)
        user32.mouse_event(0x0004, 0, 0, 0, 0)
        time.sleep(0.30)

        class KEYBDINPUT(ctypes.Structure):
            _fields_ = [
                ("wVk", ctypes.wintypes.WORD),
                ("wScan", ctypes.wintypes.WORD),
                ("dwFlags", ctypes.wintypes.DWORD),
                ("time", ctypes.wintypes.DWORD),
                ("dwExtraInfo", ctypes.c_size_t),
            ]

        class MOUSEINPUT(ctypes.Structure):
            _fields_ = [
                ("dx", ctypes.wintypes.LONG),
                ("dy", ctypes.wintypes.LONG),
                ("mouseData", ctypes.wintypes.DWORD),
                ("dwFlags", ctypes.wintypes.DWORD),
                ("time", ctypes.wintypes.DWORD),
                ("dwExtraInfo", ctypes.c_size_t),
            ]

        class HARDWAREINPUT(ctypes.Structure):
            _fields_ = [
                ("uMsg", ctypes.wintypes.DWORD),
                ("wParamL", ctypes.wintypes.WORD),
                ("wParamH", ctypes.wintypes.WORD),
            ]

        class INPUT_UNION(ctypes.Union):
            _fields_ = [
                ("ki", KEYBDINPUT),
                ("mi", MOUSEINPUT),
                ("hi", HARDWAREINPUT),
            ]

        class INPUT(ctypes.Structure):
            _anonymous_ = ("data",)
            _fields_ = [
                ("type", ctypes.wintypes.DWORD),
                ("data", INPUT_UNION),
            ]

        INPUT_KEYBOARD = 1
        KEYEVENTF_KEYUP = 0x0002
        KEYEVENTF_UNICODE = 0x0004
        SendInput = user32.SendInput
        SendInput.argtypes = [ctypes.c_uint, ctypes.POINTER(INPUT), ctypes.c_int]
        SendInput.restype = ctypes.c_uint

        sent_chars = 0
        for char in code_text:
            down = INPUT()
            down.type = INPUT_KEYBOARD
            down.ki = KEYBDINPUT(0, ord(char), KEYEVENTF_UNICODE, 0, 0)
            up = INPUT()
            up.type = INPUT_KEYBOARD
            up.ki = KEYBDINPUT(0, ord(char), KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, 0, 0)
            pair = (INPUT * 2)(down, up)
            if SendInput(2, pair, ctypes.sizeof(INPUT)) != 2:
                raise RuntimeError(f"ارسال صفحه‌کلیدی کد در کاراکتر {sent_chars + 1} متوقف شد")
            sent_chars += 1
            time.sleep(0.025)

        time.sleep(0.4)
        enter_pair = (INPUT * 2)()
        enter_pair[0].type = INPUT_KEYBOARD
        enter_pair[0].ki = KEYBDINPUT(0x0D, 0, 0, 0, 0)
        enter_pair[1].type = INPUT_KEYBOARD
        enter_pair[1].ki = KEYBDINPUT(0x0D, 0, KEYEVENTF_KEYUP, 0, 0)
        if SendInput(2, enter_pair, ctypes.sizeof(INPUT)) != 2:
            raise RuntimeError("فشردن Enter برای ارسال کد به تلگرام ناموفق بود")

        self._log(f"{service_name}: کد {code_text} در فیلد پیام قرار گرفت و Enter زده شد.", "ok")
        self.after(0, lambda c=code_text, label=service_name: self._set_status(
            f"✓ {label} — کد {c} ارسال شد", "ok"
        ))
        return True

    def action_select_tg_get(self):
        """Open TG Get bot, send the saved phone number, then read the OTP from the connected phone."""
        self.callino_selected = False
        self.btn_callino.configure(
            text="☐  کالینو", fg_color="#14532D", hover_color="#166534"
        )
        self.btn_service_2.configure(
            text="☐  نیو وان", state="normal",
            fg_color="#1B3552", hover_color="#284D73",
        )
        self.btn_service_3.configure(text="☐  TG Get", state="normal", fg_color="#1B3552", hover_color="#284D73")

        # Read the same number saved by Clear TG & Change IP.
        saved = self.telegram_clear_phone or self._load_telegram_clear_phone()
        cc = re.sub(r"\D", "", str(saved.get("country_code", "")))
        phone = re.sub(r"\D", "", str(saved.get("phone_number", "")))
        full_number = f"+{cc}{phone}" if cc and phone else ""
        if not full_number:
            self._set_status("✕ ابتدا شماره را در بخش Clear TG & Change IP ذخیره کن", "error")
            return

        serial = (getattr(self, "device_serial", "") or "").strip()
        if not serial:
            self._set_status("✕ برای خواندن کد، ابتدا موبایل را با ADB متصل کن", "error")
            return
        if getattr(self, "_tg_get_running", False):
            self._log("TG Get: عملیات قبلی هنوز منتظر کد است؛ اجرای تکراری نادیده گرفته شد.", "warn")
            return
        self._tg_get_running = True
        self._log(f"TG Get: شروع درخواست روی موبایل متصل ({serial})", "info")

        def worker():
            try:
                reader_serial, notification_baseline = self._prepare_tg_code_reader("TG Get")
                if reader_serial != serial:
                    raise RuntimeError("اتصال موبایل ADB برای TG Get آماده نیست؛ عملیات متوقف شد.")
                if os.name != "nt":
                    raise RuntimeError("این عملیات فقط در Telegram Desktop ویندوز پشتیبانی می‌شود")

                user32 = ctypes.windll.user32
                SW_RESTORE = 9
                target = {"hwnd": None, "fallback": None}
                os.startfile("tg://resolve?domain=tg_get2_bot")
                time.sleep(1.5)

                EnumWindows = user32.EnumWindows
                EnumWindows.argtypes = [
                    ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p),
                    ctypes.c_void_p,
                ]
                EnumWindows.restype = ctypes.c_bool
                GetWindowTextLengthW = user32.GetWindowTextLengthW
                GetWindowTextW = user32.GetWindowTextW
                IsWindowVisible = user32.IsWindowVisible

                @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
                def enum_cb(hwnd, _lparam):
                    if not IsWindowVisible(hwnd):
                        return True
                    length = GetWindowTextLengthW(hwnd)
                    if length <= 0:
                        return True
                    buf = ctypes.create_unicode_buffer(length + 1)
                    GetWindowTextW(hwnd, buf, length + 1)
                    title = buf.value.lower()
                    if "tg_get2_bot" in title or "tg get" in title or "telegram" in title:
                        target["hwnd"] = hwnd
                        return False
                    if "telegram" in title:
                        target["fallback"] = hwnd
                    return True

                for _ in range(20):
                    EnumWindows(enum_cb, 0)
                    if target["hwnd"]:
                        break
                    time.sleep(0.5)

                hwnd = target["hwnd"] or target["fallback"]
                if not hwnd:
                    raise RuntimeError("پنجره Telegram Desktop پیدا نشد")

                # Keep Telegram windowed, as requested.
                user32.ShowWindow(hwnd, SW_RESTORE)
                user32.BringWindowToTop(hwnd)
                user32.SetForegroundWindow(hwnd)
                time.sleep(1.0)

                # TG Get accepts the phone number directly; no reply-keyboard button is needed.
                time.sleep(1.5)
                user32.SetForegroundWindow(hwnd)
                time.sleep(0.25)

                # Use the Telegram CLIENT area instead of an estimated outer-window
                # percentage. Click well inside the message composer, not at the bottom edge.
                client = ctypes.wintypes.RECT()
                if not user32.GetClientRect(hwnd, ctypes.byref(client)):
                    raise RuntimeError("ابعاد داخلی پنجره تلگرام خوانده نشد")
                client_width = client.right - client.left
                client_height = client.bottom - client.top
                if client_width < 300 or client_height < 300:
                    raise RuntimeError("ابعاد داخلی پنجره تلگرام نامعتبر است")
                point = ctypes.wintypes.POINT()
                point.x = int(client_width * 0.55)
                point.y = client_height - 38
                if not user32.ClientToScreen(hwnd, ctypes.byref(point)):
                    raise RuntimeError("مختصات کادر پیام تلگرام محاسبه نشد")
                user32.SetCursorPos(point.x, point.y)
                time.sleep(0.12)
                user32.mouse_event(0x0002, 0, 0, 0, 0)
                user32.mouse_event(0x0004, 0, 0, 0, 0)
                time.sleep(0.35)

                # Send actual Unicode keyboard input. This avoids relying on clipboard
                # ownership/paste timing, which can fail even when the click succeeds.
                class KEYBDINPUT(ctypes.Structure):
                    _fields_ = [
                        ("wVk", ctypes.wintypes.WORD),
                        ("wScan", ctypes.wintypes.WORD),
                        ("dwFlags", ctypes.wintypes.DWORD),
                        ("time", ctypes.wintypes.DWORD),
                        ("dwExtraInfo", ctypes.c_size_t),
                    ]

                class MOUSEINPUT(ctypes.Structure):
                    _fields_ = [
                        ("dx", ctypes.wintypes.LONG),
                        ("dy", ctypes.wintypes.LONG),
                        ("mouseData", ctypes.wintypes.DWORD),
                        ("dwFlags", ctypes.wintypes.DWORD),
                        ("time", ctypes.wintypes.DWORD),
                        ("dwExtraInfo", ctypes.c_size_t),
                    ]

                class HARDWAREINPUT(ctypes.Structure):
                    _fields_ = [
                        ("uMsg", ctypes.wintypes.DWORD),
                        ("wParamL", ctypes.wintypes.WORD),
                        ("wParamH", ctypes.wintypes.WORD),
                    ]

                class INPUT_UNION(ctypes.Union):
                    _fields_ = [
                        ("ki", KEYBDINPUT),
                        ("mi", MOUSEINPUT),
                        ("hi", HARDWAREINPUT),
                    ]

                class INPUT(ctypes.Structure):
                    _anonymous_ = ("data",)
                    _fields_ = [
                        ("type", ctypes.wintypes.DWORD),
                        ("data", INPUT_UNION),
                    ]

                INPUT_KEYBOARD = 1
                KEYEVENTF_KEYUP = 0x0002
                KEYEVENTF_UNICODE = 0x0004
                SendInput = user32.SendInput
                SendInput.argtypes = [ctypes.wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
                SendInput.restype = ctypes.wintypes.UINT

                sent_chars = 0
                for char in full_number:
                    down = INPUT()
                    down.type = INPUT_KEYBOARD
                    down.ki = KEYBDINPUT(0, ord(char), KEYEVENTF_UNICODE, 0, 0)
                    up = INPUT()
                    up.type = INPUT_KEYBOARD
                    up.ki = KEYBDINPUT(0, ord(char), KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, 0, 0)
                    pair = (INPUT * 2)(down, up)
                    sent = SendInput(2, pair, ctypes.sizeof(INPUT))
                    if sent != 2:
                        raise RuntimeError(f"ارسال صفحه‌کلیدی شماره در کاراکتر {sent_chars + 1} متوقف شد")
                    sent_chars += 1
                    time.sleep(0.025)

                # Give Telegram time to render the typed number, then press Enter.
                time.sleep(0.6)
                enter_pair = (INPUT * 2)()
                enter_pair[0].type = INPUT_KEYBOARD
                enter_pair[0].ki = KEYBDINPUT(0x0D, 0, 0, 0, 0)
                enter_pair[1].type = INPUT_KEYBOARD
                enter_pair[1].ki = KEYBDINPUT(0x0D, 0, KEYEVENTF_KEYUP, 0, 0)
                if SendInput(2, enter_pair, ctypes.sizeof(INPUT)) != 2:
                    raise RuntimeError("فشردن Enter به تلگرام ارسال نشد")

                self._log("TG Get: شماره برای ربات ارسال شد؛ اکنون منتظر کد تأیید روی موبایل هستم.", "ok")
                self.after(0, lambda: self._set_status("TG Get — منتظر خواندن کد از موبایل...", "info"))
                code = self._tg_get_wait_for_code(
                    serial, timeout_seconds=150, notification_baseline=notification_baseline
                )
                if code:
                    self._tg_get_send_code_to_bot(code, hwnd=hwnd, service_name="TG Get")
            except Exception as exc:
                self._log(f"TG Get: عملیات متوقف شد: {exc}", "error")
                self.after(0, lambda e=str(exc): self._set_status(
                    f"✕ اجرای TG Get ناموفق بود: {e}", "error"
                ))
            finally:
                self.after(0, lambda: setattr(self, "_tg_get_running", False))

        threading.Thread(target=worker, daemon=True, name=f"TGGet-{serial}").start()



    def action_select_newone(self):
        """Open NewOne Mini App; log every step and stop safely if focus is uncertain."""
        self.callino_selected = False
        self.btn_callino.configure(
            text="☐  کالینو", fg_color="#1B3552", hover_color="#284D73"
        )
        self.btn_service_2.configure(
            text="☑  نیو وان", fg_color="#14532D", hover_color="#166534",
            state="normal",
        )
        self.btn_service_3.configure(text="☐  TG Get", state="normal", fg_color="#1B3552", hover_color="#284D73")

        logger = _newone_debug_logger()
        log_path = getattr(logger, "_newone_log_path", "(مسیر لاگ در دسترس نیست)")
        logger.info("\n========== NEWONE RUN START ==========")
        logger.info("App file=%s | Python=%s | OS=%s", os.path.abspath(__file__), os.sys.version.split()[0], os.name)

        saved = self.telegram_clear_phone or self._load_telegram_clear_phone()
        cc = re.sub(r"\D", "", str(saved.get("country_code", "")))
        phone = re.sub(r"\D", "", str(saved.get("phone_number", "")))
        full_number = f"+{cc}{phone}" if cc and phone else ""
        # Do not write the phone number itself to the log.
        logger.info("Saved phone available=%s | digit_count=%s", bool(full_number), len(cc + phone))
        if not full_number:
            logger.error("Stopped before launch: no saved phone number")
            self._set_status("✕ ابتدا شماره را در بخش Clear TG & Change IP ذخیره کن", "error")
            return

        def worker():
            try:
                logger.info("Stage 1: worker started")
                reader_serial, notification_baseline = self._prepare_tg_code_reader("نیو وان", logger)
                if os.name != "nt":
                    raise RuntimeError("این عملیات فقط در Telegram Desktop ویندوز پشتیبانی می‌شود")

                user32 = ctypes.windll.user32
                SW_RESTORE = 9
                enum_type = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
                EnumWindows = user32.EnumWindows
                EnumWindows.argtypes = [enum_type, ctypes.c_void_p]
                EnumWindows.restype = ctypes.c_bool
                GetWindowThreadProcessId = user32.GetWindowThreadProcessId

                def list_windows(stage="snapshot"):
                    found = []
                    @enum_type
                    def cb(hwnd, _):
                        if user32.IsWindow(hwnd):
                            length = user32.GetWindowTextLengthW(hwnd)
                            buf = ctypes.create_unicode_buffer(length + 1)
                            if length:
                                user32.GetWindowTextW(hwnd, buf, length + 1)
                            rect = ctypes.wintypes.RECT()
                            if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                                pid = ctypes.wintypes.DWORD()
                                GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                                cls = ctypes.create_unicode_buffer(256)
                                try:
                                    user32.GetClassNameW(hwnd, cls, 256)
                                except Exception:
                                    pass
                                title = buf.value
                                # Keep potentially sensitive unrelated window captions out of the log.
                                safe_title = title if any(k in title.lower() for k in
                                    ("telegram", "newone", "virtual_nuumberr_bot", "نیووان", "mini app")) else ("<redacted>" if title else "")
                                found.append({
                                    "hwnd": int(hwnd), "pid": pid.value,
                                    "visible": bool(user32.IsWindowVisible(hwnd)),
                                    "title": title,
                                    "class_name": cls.value,
                                    "width": rect.right - rect.left,
                                    "height": rect.bottom - rect.top,
                                    "left": rect.left, "top": rect.top,
                                    "safe_title": safe_title,
                                })
                        return True
                    EnumWindows(cb, 0)
                    fg = int(user32.GetForegroundWindow() or 0)
                    logger.info("Windows snapshot [%s]: foreground_hwnd=%s count=%d", stage, fg, len(found))
                    for w in found:
                        if w["visible"]:
                            logger.info("  hwnd=%s pid=%s size=%sx%s pos=%s,%s class=%r title=%r%s",
                                w["hwnd"], w["pid"], w["width"], w["height"], w["left"], w["top"],
                                w["class_name"], w["safe_title"], " [FOREGROUND]" if w["hwnd"] == fg else "")
                    return found

                def activate(hwnd, label):
                    logger.info("Activating %s hwnd=%s current_foreground=%s", label, int(hwnd), int(user32.GetForegroundWindow() or 0))
                    user32.ShowWindow(hwnd, SW_RESTORE)
                    user32.BringWindowToTop(hwnd)
                    ok = bool(user32.SetForegroundWindow(hwnd))
                    time.sleep(0.45)
                    fg = int(user32.GetForegroundWindow() or 0)
                    logger.info("Activate result %s: SetForegroundWindow=%s foreground=%s", label, ok, fg)
                    if fg != int(hwnd):
                        raise RuntimeError(f"پنجرهٔ {label} در پیش‌زمینه قرار نگرفت؛ برای جلوگیری از تایپ در پنجرهٔ اشتباه متوقف شد")

                def click_client(hwnd, rx, ry, label, pause=0.5):
                    activate(hwnd, label)
                    rect = ctypes.wintypes.RECT()
                    if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
                        raise RuntimeError(f"ابعاد داخلی پنجرهٔ {label} خوانده نشد")
                    width, height = rect.right - rect.left, rect.bottom - rect.top
                    if width < 300 or height < 300:
                        raise RuntimeError(f"اندازهٔ پنجرهٔ {label} برای کلیک معتبر نیست: {width}x{height}")
                    pt = ctypes.wintypes.POINT(int(width * rx), int(height * ry))
                    if not user32.ClientToScreen(hwnd, ctypes.byref(pt)):
                        raise RuntimeError(f"مختصات کلیک پنجرهٔ {label} محاسبه نشد")
                    logger.info("Click [%s]: hwnd=%s client_ratio=(%.3f,%.3f) client_size=%sx%s screen=(%s,%s)",
                        label, int(hwnd), rx, ry, width, height, pt.x, pt.y)
                    user32.SetCursorPos(pt.x, pt.y)
                    time.sleep(0.15)
                    user32.mouse_event(0x0002, 0, 0, 0, 0)
                    user32.mouse_event(0x0004, 0, 0, 0, 0)
                    time.sleep(pause)
                    logger.info("Click completed [%s]; foreground=%s", label, int(user32.GetForegroundWindow() or 0))

                logger.info("Stage 2: launching bot URI")
                os.startfile("tg://resolve?domain=Virtual_Nuumberr_bot")
                time.sleep(2.5)
                all_before = list_windows("after URI, before Launch prompt")

                # Look for a Telegram top-level chat window that actually carries the bot.
                telegram_windows = [w for w in all_before if w["visible"] and
                    ("telegram" in w["title"].lower() or "virtual_nuumberr_bot" in w["title"].lower()
                     or "newone receiver" in w["title"].lower() or "نیووان" in w["title"].lower())]
                logger.info("Telegram-like windows=%d", len(telegram_windows))
                if not telegram_windows:
                    raise RuntimeError("پنجرهٔ گفت‌وگوی تلگرام پیدا نشد")
                chat = next((w for w in telegram_windows if "virtual_nuumberr_bot" in w["title"].lower()), telegram_windows[0])
                chat_hwnd, telegram_pid = chat["hwnd"], chat["pid"]
                logger.info("Selected chat hwnd=%s pid=%s title=%r class=%r", chat_hwnd, telegram_pid, chat["safe_title"], chat["class_name"])

                before_handles = {w["hwnd"] for w in all_before if w["visible"]}
                # IMPORTANT: Launch is intentionally manual. The user should click Launch.
                click_client(chat_hwnd, 0.50, 0.82, "Telegram chat open Mini App prompt", 1.0)
                self.after(0, lambda: self._set_status(
                    "نیو وان: پنجرهٔ تأیید Launch را باز کن و خودت روی Launch بزن؛ لاگ‌گیری فعال است.", "info"
                ))
                logger.info("Stage 3: waiting up to 60 seconds for Launch acceptance / Mini App window")

                mini = None
                deadline = time.time() + 60.0
                poll = 0
                while time.time() < deadline:
                    poll += 1
                    current = list_windows(f"Mini App wait poll {poll}")
                    # Log both same-process and cross-process new candidates. Different Chromium/WebView
                    # builds can host a Mini App in a separate process.
                    candidates = [w for w in current if w["visible"] and w["hwnd"] not in before_handles
                        and w["width"] >= 300 and w["height"] >= 300]
                    telegram_candidates = [w for w in candidates if w["pid"] == telegram_pid]
                    logger.info("Poll %d: newly-visible windows=%d, same-telegram-pid=%d", poll, len(candidates), len(telegram_candidates))
                    for w in candidates:
                        logger.info("  NEW candidate hwnd=%s pid=%s size=%sx%s class=%r title=%r", w["hwnd"], w["pid"], w["width"], w["height"], w["class_name"], w["safe_title"])
                    if telegram_candidates:
                        # Preserve the prior policy: prefer identified NewOne title, then largest window.
                        telegram_candidates.sort(key=lambda w: (
                            "newone" in w["title"].lower() or "نیووان" in w["title"].lower(),
                            w["width"] * w["height"]), reverse=True)
                        mini = telegram_candidates[0]
                        logger.info("Selected new Mini App candidate hwnd=%s pid=%s size=%sx%s class=%r title=%r",
                            mini["hwnd"], mini["pid"], mini["width"], mini["height"], mini["class_name"], mini["safe_title"])
                        break
                    time.sleep(1.0)

                if mini is None:
                    raise RuntimeError("پنجرهٔ Mini App پیدا نشد. لاگ شامل فهرست پنجره‌هاست؛ فایل newone_debug.log را ارسال کن.")

                mini_hwnd = mini["hwnd"]
                activate(mini_hwnd, "Mini App")
                list_windows("immediately after Mini App activate")

                def require_mini_focus(stage):
                    fg = int(user32.GetForegroundWindow() or 0)
                    logger.info("Focus check [%s]: mini_hwnd=%s foreground=%s", stage, int(mini_hwnd), fg)
                    if fg != int(mini_hwnd):
                        raise RuntimeError(f"Mini App هنگام {stage} از پیش‌زمینه خارج شد؛ عملیات برای جلوگیری از کلیک/تایپ اشتباه متوقف شد")

                # These actions remain deliberately separate and are all logged.
                click_client(mini_hwnd, 0.50, 0.80, "Mini App Sell account", 2.0)
                require_mini_focus("بعد از Sell account")
                list_windows("after Sell account click")
                click_client(mini_hwnd, 0.50, 0.22, "Mini App phone field", 0.6)
                require_mini_focus("قبل از ورود شماره")

                class KEYBDINPUT(ctypes.Structure):
                    _fields_ = [("wVk", ctypes.wintypes.WORD), ("wScan", ctypes.wintypes.WORD),
                                ("dwFlags", ctypes.wintypes.DWORD), ("time", ctypes.wintypes.DWORD),
                                ("dwExtraInfo", ctypes.c_size_t)]
                class MOUSEINPUT(ctypes.Structure):
                    _fields_ = [("dx", ctypes.wintypes.LONG), ("dy", ctypes.wintypes.LONG),
                                ("mouseData", ctypes.wintypes.DWORD), ("dwFlags", ctypes.wintypes.DWORD),
                                ("time", ctypes.wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]
                class HARDWAREINPUT(ctypes.Structure):
                    _fields_ = [("uMsg", ctypes.wintypes.DWORD), ("wParamL", ctypes.wintypes.WORD),
                                ("wParamH", ctypes.wintypes.WORD)]
                class INPUT_UNION(ctypes.Union):
                    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("hi", HARDWAREINPUT)]
                class INPUT(ctypes.Structure):
                    _anonymous_ = ("data",)
                    _fields_ = [("type", ctypes.wintypes.DWORD), ("data", INPUT_UNION)]

                SendInput = user32.SendInput
                SendInput.argtypes = [ctypes.wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
                SendInput.restype = ctypes.wintypes.UINT
                logger.info("Stage 4: typing phone into Mini App field; chars=%d (contents intentionally omitted)", len(full_number))
                for i, char in enumerate(full_number):
                    require_mini_focus(f"تایپ شماره، کاراکتر {i + 1}")
                    down, up = INPUT(), INPUT()
                    down.type = up.type = 1
                    down.ki = KEYBDINPUT(0, ord(char), 0x0004, 0, 0)
                    up.ki = KEYBDINPUT(0, ord(char), 0x0004 | 0x0002, 0, 0)
                    pair = (INPUT * 2)(down, up)
                    sent = SendInput(2, pair, ctypes.sizeof(INPUT))
                    if sent != 2:
                        raise RuntimeError(f"ورود شماره در کاراکتر {i + 1} متوقف شد (SendInput={sent})")
                    if i == 0 or i == len(full_number) - 1:
                        logger.info("Keyboard input accepted at character index=%d", i + 1)
                    time.sleep(0.035)

                time.sleep(0.7)
                require_mini_focus("قبل از کلیک Next")
                click_client(mini_hwnd, 0.50, 0.86, "Mini App Next", 1.5)
                list_windows("after Next click")
                logger.info("Stage 5: phone number entered and Next tapped; starting mobile Telegram code reader")
                if reader_serial:
                    self._log("نیو وان: شماره در Mini App وارد شد و Next زده شد؛ اکنون منتظر کد تلگرام روی موبایل هستم.", "ok")
                    self.after(0, lambda: self._set_status("نیو وان — منتظر خواندن کد از موبایل...", "info"))
                    self._tg_get_wait_for_code(
                        reader_serial, timeout_seconds=150,
                        notification_baseline=notification_baseline,
                        service_name="نیو وان", debug_logger=logger,
                    )
                else:
                    logger.warning("ADB reader unavailable; NewOne finished at the manual verification-code step")
                    self.after(0, lambda: self._set_status(
                        f"✓ نیو وان: شماره وارد شد و Next زده شد؛ برای خواندن کد، موبایل را با ADB وصل کن. لاگ: {log_path}", "warn"
                    ))
            except Exception as exc:
                logger.exception("NEWONE FAILED: %s", str(exc))
                logger.error("Failure log saved to: %s", log_path)
                self.after(0, lambda e=str(exc), lp=log_path: self._set_status(
                    f"✕ اجرای نیو وان متوقف شد: {e} | لاگ: {lp}", "error"
                ))
            finally:
                logger.info("========== NEWONE RUN END ==========\n")

        threading.Thread(target=worker, daemon=True, name="NewOneAutomation").start()

    def action_call(self):
        digits = re.sub(r"\D", "", self.phone_var.get())
        if not digits or len(digits) < 7:
            self._set_status("Invalid phone number", "error")
            return
        if not self.device_serial or not self.root_ready:
            self._set_status("Root access required for creating missed call entry", "error")
            return

        serial = self.device_serial

        def worker():
            try:
                now_ms = int(time.time() * 1000)
                cmd = (
                    f"content insert --uri content://call_log/calls "
                    f"--bind number:s:'+{digits}' "
                    f"--bind date:l:{now_ms} "
                    f"--bind duration:i:0 "
                    f"--bind type:i:3 "
                    f"--bind new:i:1"
                )
                self._workflow_adb_root(serial, cmd)
                self.after(0, lambda: self._set_status(f"✓ Missed call entry added for +{digits}", "ok"))
            except Exception as exc:
                self.after(0, lambda e=str(exc): self._set_status(f"✕ Failed to add call log: {e}", "error"))

        threading.Thread(target=worker, daemon=True).start()

    def action_fake_call(self):
        digits = re.sub(r"\D", "", self.phone_var.get())
        if not digits or len(digits) < 7:
            self._set_status("Invalid phone number", "error")
            return
        if not self.device_serial:
            self._set_status("No device selected", "error")
            return

        serial = self.device_serial
        if not self.fake_call_active:
            def worker_start():
                try:
                    subprocess.run(
                        [self.adb_path, "-s", serial, "emu", "gsm", "call", f"+{digits}"],
                        capture_output=True, text=True, timeout=8,
                        creationflags=safe_creationflags()
                    )
                    self.fake_call_active = True
                    self.fake_call_serial = serial
                    self.after(0, lambda: self.btn_real_call.configure(
                        text="☎   CANCEL CALL", fg_color=RED, hover_color=RED_DARK
                    ))
                    self.after(0, lambda: self._set_status(f"✓ Incoming call simulated from +{digits}", "ok"))
                except Exception as exc:
                    self.after(0, lambda e=str(exc): self._set_status(f"✕ Call simulation error: {e}", "error"))

            threading.Thread(target=worker_start, daemon=True).start()
        else:
            def worker_cancel():
                try:
                    subprocess.run(
                        [self.adb_path, "-s", serial, "emu", "gsm", "cancel", f"+{digits}"],
                        capture_output=True, text=True, timeout=8,
                        creationflags=safe_creationflags()
                    )
                    self.fake_call_active = False
                    self.fake_call_serial = ""
                    self.after(0, lambda: self.btn_real_call.configure(
                        text="☎   CALL", fg_color="#16A34A", hover_color="#22C55E"
                    ))
                    self.after(0, lambda: self._set_status("✓ Simulated call ended", "ok"))
                except Exception as exc:
                    self.after(0, lambda e=str(exc): self._set_status(f"✕ Cancel call error: {e}", "error"))

            threading.Thread(target=worker_cancel, daemon=True).start()

    def _on_close(self):
        self._closed = True
        self._monitor_stop.set()
        try:
            self.destroy()
        except Exception:
            pass


if __name__ == "__main__":
    app = App()
    app.mainloop()