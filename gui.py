"""
Sharby - Premium GUI.

Fully custom-drawn dark UI with glassmorphism-style cards, animated monitor
visualisation, live activity log, gradient accents, smooth hover transitions,
and a tabbed layout for clean information hierarchy.
"""

import tkinter as tk
from tkinter import messagebox
import math
import os
import socket
import subprocess
import sys
import threading
import time as _time
import logging
from datetime import datetime

from controller import SharbyController, Role, ControlState
from screen import Edge
from protocol import DEFAULT_PORT
import self_installer

logger = logging.getLogger("sharby.gui")

# Catch unhandled exceptions in background threads
def _thread_except_hook(args):
    logger.error("Thread %s crashed: %s", args.thread, args.exc_value,
                 exc_info=(args.exc_type, args.exc_value, args.exc_traceback))
threading.excepthook = _thread_except_hook

# ─── Palette ────────────────────────────────────────────────────────────────────

C = {
    # backgrounds
    "bg":       "#0f0f17",
    "bg2":      "#151520",
    "card":     "#1a1a28",
    "card_hi":  "#1f1f30",
    "border":   "#2a2a3d",
    "input":    "#12121c",
    # text
    "text":     "#e2e2f0",
    "text2":    "#a0a0bc",
    "text3":    "#6e6e88",
    "dim":      "#4a4a60",
    # accents
    "blue":     "#6c8cff",
    "blue2":    "#8aa4ff",
    "blue_dim": "#3a4a80",
    "cyan":     "#56d4e0",
    "green":    "#6edca0",
    "green2":   "#52c488",
    "yellow":   "#f0d070",
    "orange":   "#e8a050",
    "red":      "#f06070",
    "red2":     "#d04858",
    "purple":   "#b080f0",
    "pink":     "#f080c0",
}

FONT = "Segoe UI"
MONO = "Consolas"


def get_local_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


# ─── Reusable Widgets ──────────────────────────────────────────────────────────

class HoverButton(tk.Canvas):
    """Flat button with smooth color transition on hover."""

    def __init__(self, parent, text="", icon="", width=200, height=42,
                 bg=C["blue"], fg="#fff", hover_bg=None, font_size=11,
                 command=None, **kw):
        super().__init__(parent, **kw)
        self.configure(width=width, height=height, bg=C["card"],
                       highlightthickness=0, cursor="hand2")
        self._tw = width
        self._th = height
        self._text = f"{icon}  {text}" if icon else text
        self._bg = bg
        self._fg = fg
        self._hover_bg = hover_bg or self._lighten(bg, 25)
        self._current_bg = bg
        self._fs = font_size
        self._cmd = command
        self._ready = False
        self.bind("<Map>", self._on_map)
        self.bind("<Enter>", lambda e: self._animate_to(self._hover_bg))
        self.bind("<Leave>", lambda e: self._animate_to(self._bg))
        self.bind("<ButtonRelease-1>", lambda e: self._cmd() if self._cmd else None)

    def _on_map(self, e=None):
        if not self._ready:
            self._ready = True
            self._draw()

    def set_style(self, bg=None, text=None, icon=None):
        if bg:
            self._bg = bg
            self._hover_bg = self._lighten(bg, 25)
            self._current_bg = bg
        if text is not None:
            self._text = f"{icon}  {text}" if icon else text
        self._draw()

    def _animate_to(self, target):
        self._current_bg = target
        self._draw()

    def _draw(self):
        if not self._ready:
            return
        self.delete("all")
        # rounded rect
        self._round_rect(2, 2, self._tw - 2, self._th - 2, 8,
                         fill=self._current_bg, outline="")
        self.create_text(self._tw // 2, self._th // 2, text=self._text,
                         font=(FONT, self._fs, "bold"), fill=self._fg)

    def _round_rect(self, x1, y1, x2, y2, r, **kw):
        pts = [x1+r,y1, x2-r,y1, x2,y1, x2,y1+r, x2,y2-r, x2,y2,
               x2-r,y2, x1+r,y2, x1,y2, x1,y2-r, x1,y1+r, x1,y1]
        self.create_polygon(pts, smooth=True, **kw)

    @staticmethod
    def _lighten(hex_color, amount):
        r, g, b = int(hex_color[1:3],16), int(hex_color[3:5],16), int(hex_color[5:7],16)
        r = min(255, r + amount)
        g = min(255, g + amount)
        b = min(255, b + amount)
        return f"#{r:02x}{g:02x}{b:02x}"


class GlassCard(tk.Frame):
    """Card with subtle border, optional icon+title header."""

    def __init__(self, parent, title="", icon="", **kw):
        super().__init__(parent, bg=C["card"], padx=18, pady=14,
                         highlightbackground=C["border"], highlightthickness=1,
                         **kw)
        if title:
            hdr = tk.Frame(self, bg=C["card"])
            hdr.pack(fill=tk.X, pady=(0, 10))
            label_text = f"{icon}  {title}" if icon else title
            tk.Label(hdr, text=label_text, font=(FONT, 10, "bold"),
                     bg=C["card"], fg=C["text2"]).pack(side=tk.LEFT)
            # thin accent line
            tk.Frame(hdr, height=1, bg=C["border"]).pack(fill=tk.X, side=tk.BOTTOM)


class MonitorWidget(tk.Canvas):
    """Animated dual-monitor visualisation showing connection & control state."""

    WIDTH = 440
    HEIGHT = 160

    def __init__(self, parent, **kw):
        super().__init__(parent, **kw)
        self.configure(width=self.WIDTH, height=self.HEIGHT,
                       bg=C["bg"], highlightthickness=0)
        self._edge = "right"
        self._active = False
        self._local = True
        self._phase = 0.0
        self._anim = False
        self._ready = False
        self._particles = []
        self.bind("<Map>", self._on_map)

    def _on_map(self, e=None):
        if not self._ready:
            self._ready = True
            self.draw()

    def set_edge(self, e):
        self._edge = e
        self.draw()

    def set_active(self, a):
        self._active = a
        if a and not self._anim:
            self._anim = True
            self._particles = [{"t": i * 0.25, "speed": 0.012 + i * 0.003}
                               for i in range(4)]
            self._tick()
        elif not a:
            self._anim = False
            self._particles = []
        self.draw()

    def set_control(self, local):
        self._local = local
        self.draw()

    def _tick(self):
        if not self._anim:
            return
        self._phase = (self._phase + 0.06) % (2 * math.pi)
        for p in self._particles:
            p["t"] = (p["t"] + p["speed"]) % 1.0
        self.draw()
        self.after(33, self._tick)  # ~30 fps

    def draw(self):
        if not self._ready:
            return
        self.delete("all")

        W, H = self.WIDTH, self.HEIGHT
        cx, cy = W // 2, H // 2 - 2
        mw, mh = 140, 90
        gap = 34

        # compute positions
        if self._edge in ("right", "left"):
            ax, bx = cx - mw - gap // 2, cx + gap // 2
            ay = by = cy - mh // 2
            if self._edge == "left":
                ax, bx = bx, ax
        else:
            ax = bx = cx - mw // 2
            ay, by = cy - mh - gap // 2, cy + gap // 2
            if self._edge == "top":
                ay, by = by, ay

        # connection beam + particles
        if self._active:
            self._draw_beam(ax, ay, bx, by, mw, mh)

        # monitors
        a_on = self._local and self._active
        b_on = (not self._local) and self._active
        self._draw_screen(ax, ay, mw, mh, "THIS PC", a_on, C["green"], C["green2"])
        self._draw_screen(bx, by, mw, mh, "OTHER PC", b_on, C["blue"], C["blue2"])

    def _draw_beam(self, ax, ay, bx, by, mw, mh):
        """Glowing connection beam with travelling particles."""
        horizontal = self._edge in ("left", "right")

        if horizontal:
            if self._edge == "right":
                x1, x2 = ax + mw + 4, bx - 4
            else:
                x1, x2 = bx + mw + 4, ax - 4
            y = ay + mh // 2

            # glow line
            glow = 0.35 + 0.15 * math.sin(self._phase)
            # outer glow
            self.create_line(x1, y, x2, y, fill=C["blue_dim"], width=6)
            # core
            self.create_line(x1, y, x2, y, fill=C["blue"], width=2)

            # particles
            for p in self._particles:
                px = x1 + (x2 - x1) * p["t"]
                sz = 3 + math.sin(p["t"] * math.pi) * 2
                self.create_oval(px - sz, y - sz, px + sz, y + sz,
                                 fill=C["cyan"], outline="")
        else:
            if self._edge == "bottom":
                y1, y2 = ay + mh + 4, by - 4
            else:
                y1, y2 = by + mh + 4, ay - 4
            x = ax + mw // 2

            self.create_line(x, y1, x, y2, fill=C["blue_dim"], width=6)
            self.create_line(x, y1, x, y2, fill=C["blue"], width=2)

            for p in self._particles:
                py = y1 + (y2 - y1) * p["t"]
                sz = 3 + math.sin(p["t"] * math.pi) * 2
                self.create_oval(x - sz, py - sz, x + sz, py + sz,
                                 fill=C["cyan"], outline="")

    def _draw_screen(self, x, y, w, h, label, active, color, color2):
        """Draw one monitor with glow effect when active."""
        # outer glow when active
        if active:
            for i in range(3):
                d = (3 - i) * 2
                a = 0.15 + i * 0.05
                self.create_rectangle(x - d, y - d, x + w + d, y + h + d,
                                      fill="", outline=color, width=1)

        # bezel
        bezel = color if active else C["border"]
        self.create_rectangle(x - 2, y - 2, x + w + 2, y + h + 2,
                              fill=bezel, outline="")

        # screen surface
        screen_bg = "#141420" if not active else "#181828"
        self.create_rectangle(x, y, x + w, y + h, fill=screen_bg, outline="")

        # scanline effect on active screen
        if active:
            for sy in range(y + 2, y + h - 2, 4):
                self.create_line(x + 2, sy, x + w - 2, sy,
                                 fill=color, width=1, stipple="gray12")

        # label
        self.create_text(x + w // 2, y + h // 2 - 8, text=label,
                         font=(FONT, 9, "bold"),
                         fill=C["text"] if active else C["dim"])

        # cursor on active
        if active:
            cx_, cy_ = x + w // 2 + 20, y + h // 2 + 8
            # cursor shadow
            pts_s = [cx_+1, cy_+1, cx_+1, cy_+14, cx_+5, cy_+11,
                     cx_+9, cy_+16, cx_+11, cy_+15, cx_+7, cy_+10, cx_+11, cy_+10]
            self.create_polygon(pts_s, fill="#000", outline="")
            # cursor
            pts = [cx_, cy_, cx_, cy_+13, cx_+4, cy_+10,
                   cx_+8, cy_+15, cx_+10, cy_+14, cx_+6, cy_+9, cx_+10, cy_+9]
            self.create_polygon(pts, fill="#fff", outline="")

        # control indicator dot
        if active:
            dot_x = x + w // 2
            dot_y = y + h - 8
            self.create_oval(dot_x - 3, dot_y - 3, dot_x + 3, dot_y + 3,
                             fill=color, outline="")

        # stand
        sw, bw = 28, 44
        self.create_rectangle(x + w//2 - sw//2, y+h, x + w//2 + sw//2, y+h+5,
                              fill=C["border"], outline="")
        self.create_rectangle(x + w//2 - bw//2, y+h+5, x + w//2 + bw//2, y+h+9,
                              fill=C["border"], outline="")


class EdgePicker(tk.Frame):
    """Visual directional edge picker."""

    def __init__(self, parent, variable, on_change=None, **kw):
        super().__init__(parent, bg=C["card"], **kw)
        self.var = variable
        self.on_change = on_change
        self._btns = {}

        g = tk.Frame(self, bg=C["card"])
        g.pack()

        data = [("top","Top",0,1), ("left","Left",1,0),
                ("right","Right",1,2), ("bottom","Bottom",2,1)]

        for key, label, r, col in data:
            arrows = {"top":"▲","left":"◄","right":"►","bottom":"▼"}
            txt = f"{arrows[key]} {label}"
            b = tk.Button(g, text=txt, font=(FONT, 8), width=8,
                          bg=C["border"], fg=C["text2"],
                          activebackground=C["blue"], activeforeground="#fff",
                          relief=tk.FLAT, cursor="hand2",
                          command=lambda k=key: self._pick(k))
            b.grid(row=r, column=col, padx=2, pady=2)
            self._btns[key] = b

        # center display
        mid = tk.Frame(g, bg=C["input"], width=60, height=40)
        mid.grid(row=1, column=1, padx=4, pady=4)
        mid.grid_propagate(False)
        tk.Label(mid, text="🖥", font=(FONT, 13), bg=C["input"],
                 fg=C["dim"]).place(relx=.5, rely=.5, anchor="center")

        self._update()

    def _pick(self, key):
        self.var.set(key)
        self._update()
        if self.on_change:
            self.on_change()

    def _update(self):
        sel = self.var.get()
        for k, b in self._btns.items():
            if k == sel:
                b.configure(bg=C["blue"], fg="#fff")
            else:
                b.configure(bg=C["border"], fg=C["text2"])


class ActivityLog(tk.Frame):
    """Scrollable activity log with timestamped, color-coded entries."""

    MAX_ENTRIES = 50

    def __init__(self, parent, **kw):
        super().__init__(parent, bg=C["card"], **kw)

        self._text = tk.Text(
            self, font=(MONO, 9), bg=C["input"], fg=C["text3"],
            relief=tk.FLAT, height=5, wrap=tk.WORD, state=tk.DISABLED,
            highlightthickness=1, highlightbackground=C["border"],
            highlightcolor=C["border"], insertbackground=C["text"],
            selectbackground=C["blue_dim"], padx=8, pady=6)
        self._text.pack(fill=tk.BOTH, expand=True)

        # color tags
        self._text.tag_configure("time", foreground=C["dim"])
        self._text.tag_configure("info", foreground=C["text2"])
        self._text.tag_configure("success", foreground=C["green"])
        self._text.tag_configure("warning", foreground=C["yellow"])
        self._text.tag_configure("error", foreground=C["red"])
        self._text.tag_configure("accent", foreground=C["cyan"])

        self._count = 0

    def log(self, message, level="info"):
        self._text.configure(state=tk.NORMAL)
        ts = datetime.now().strftime("%H:%M:%S")
        self._text.insert(tk.END, f" {ts} ", "time")
        self._text.insert(tk.END, f" {message}\n", level)
        self._count += 1

        # trim old entries
        if self._count > self.MAX_ENTRIES:
            self._text.delete("1.0", "2.0")
            self._count -= 1

        self._text.see(tk.END)
        self._text.configure(state=tk.DISABLED)


class StatusBar(tk.Frame):
    """Horizontal status bar with animated dot + text."""

    def __init__(self, parent, **kw):
        super().__init__(parent, bg=C["card"], **kw)

        self._dot_canvas = tk.Canvas(self, width=16, height=16,
                                     bg=C["card"], highlightthickness=0)
        self._dot_canvas.pack(side=tk.LEFT, padx=(0, 8))

        self._label = tk.Label(self, text="Not running", font=(FONT, 12, "bold"),
                               bg=C["card"], fg=C["dim"])
        self._label.pack(side=tk.LEFT)

        self._sub = tk.Label(self, text="", font=(FONT, 9),
                             bg=C["card"], fg=C["text3"])
        self._sub.pack(side=tk.RIGHT, padx=(8, 0))

        self._dot_color = C["dim"]
        self._pulse = False
        self._phase = 0.0
        self._draw_dot()

    def set(self, text, color, pulse=False, sub=""):
        self._label.configure(text=text, fg=color)
        self._dot_color = color
        self._sub.configure(text=sub)
        if pulse and not self._pulse:
            self._pulse = True
            self._pulse_tick()
        elif not pulse:
            self._pulse = False
        self._draw_dot()

    def _pulse_tick(self):
        if not self._pulse:
            return
        self._phase = (self._phase + 0.1) % (2 * math.pi)
        self._draw_dot()
        self.after(50, self._pulse_tick)

    def _draw_dot(self):
        c = self._dot_canvas
        c.delete("all")
        cx, cy = 8, 8
        r = 4
        if self._pulse:
            gr = r + 2 + math.sin(self._phase) * 3
            c.create_oval(cx-gr, cy-gr, cx+gr, cy+gr,
                          fill="", outline=self._dot_color, width=1)
        c.create_oval(cx-r, cy-r, cx+r, cy+r,
                      fill=self._dot_color, outline="")


# ─── Main GUI ──────────────────────────────────────────────────────────────────

class SharbyGUI:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("Sharby")
        self.root.geometry("520x820")
        self.root.resizable(False, False)
        self.root.configure(bg=C["bg"])
        self.root.option_add("*TCombobox*Listbox.background", C["input"])
        self.root.option_add("*TCombobox*Listbox.foreground", C["text"])

        # Catch tkinter callback errors
        self.root.report_callback_exception = self._on_tk_error

        self.controller = None
        self._running = False
        self._build()

    def _on_tk_error(self, exc_type, exc_value, exc_tb):
        import traceback
        msg = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        logger.error("Tkinter callback error:\n%s", msg)
        try:
            self.activity.log(f"Error: {exc_value}", "error")
        except Exception:
            pass

    def _build(self):
        # scrollable main frame
        outer = tk.Frame(self.root, bg=C["bg"])
        outer.pack(fill=tk.BOTH, expand=True)

        canvas = tk.Canvas(outer, bg=C["bg"], highlightthickness=0)
        scrollbar = tk.Scrollbar(outer, orient=tk.VERTICAL, command=canvas.yview,
                                 bg=C["bg"], troughcolor=C["bg2"],
                                 activebackground=C["border"])
        canvas.configure(yscrollcommand=scrollbar.set)

        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        main = tk.Frame(canvas, bg=C["bg"], padx=24, pady=18)
        canvas_window = canvas.create_window((0, 0), window=main, anchor=tk.NW)

        def _on_frame_configure(e):
            canvas.configure(scrollregion=canvas.bbox("all"))

        def _on_canvas_configure(e):
            canvas.itemconfigure(canvas_window, width=e.width)

        main.bind("<Configure>", _on_frame_configure)
        canvas.bind("<Configure>", _on_canvas_configure)

        # mouse wheel scrolling
        def _on_mousewheel(e):
            canvas.yview_scroll(int(-1 * (e.delta / 120)), "units")
        canvas.bind_all("<MouseWheel>", _on_mousewheel)

        # ── Header ───────────────────────────────────────────────
        hdr = tk.Frame(main, bg=C["bg"])
        hdr.pack(fill=tk.X, pady=(0, 6))

        left = tk.Frame(hdr, bg=C["bg"])
        left.pack(side=tk.LEFT)
        tk.Label(left, text="Sharby", font=(FONT, 26, "bold"),
                 bg=C["bg"], fg=C["blue"]).pack(anchor=tk.W)
        tk.Label(left, text="Seamless mouse & keyboard sharing",
                 font=(FONT, 10), bg=C["bg"], fg=C["text3"]).pack(anchor=tk.W)

        # IP badge
        ip_badge = tk.Frame(hdr, bg=C["card"], padx=14, pady=8,
                            highlightbackground=C["border"], highlightthickness=1)
        ip_badge.pack(side=tk.RIGHT, anchor=tk.NE, pady=(6, 0))
        tk.Label(ip_badge, text="YOUR IP", font=(FONT, 7, "bold"),
                 bg=C["card"], fg=C["dim"]).pack()
        local_ip = get_local_ip()
        tk.Label(ip_badge, text=local_ip, font=(MONO, 12, "bold"),
                 bg=C["card"], fg=C["cyan"]).pack()

        # ── Monitor Visualisation ────────────────────────────────
        viz_frame = tk.Frame(main, bg=C["bg2"], padx=2, pady=2,
                             highlightbackground=C["border"], highlightthickness=1)
        viz_frame.pack(fill=tk.X, pady=(8, 10))
        self.monitors = MonitorWidget(viz_frame)
        self.monitors.configure(bg=C["bg2"])
        self.monitors.pack(fill=tk.X)

        # ── Role Card ────────────────────────────────────────────
        rc = GlassCard(main, title="ROLE", icon="👤")
        rc.pack(fill=tk.X, pady=(0, 6))

        self.role_var = tk.StringVar(value="server")

        btn_row = tk.Frame(rc, bg=C["card"])
        btn_row.pack(fill=tk.X)

        self.srv_btn = HoverButton(
            btn_row, text="Server", icon="🖥", width=215, height=44,
            bg=C["blue"], command=lambda: self._set_role("server"))
        self.srv_btn.pack(side=tk.LEFT, padx=(0, 4))

        self.cli_btn = HoverButton(
            btn_row, text="Client", icon="📡", width=215, height=44,
            bg=C["border"], fg=C["text2"],
            command=lambda: self._set_role("client"))
        self.cli_btn.pack(side=tk.LEFT, padx=(4, 0))

        self.role_hint = tk.Label(
            rc, text="  This PC has the physical mouse & keyboard",
            font=(FONT, 8), bg=C["card"], fg=C["text3"], anchor=tk.W)
        self.role_hint.pack(fill=tk.X, pady=(8, 0))

        # ── Server Address Card (hidden by default) ──────────────
        self.addr_card = GlassCard(main, title="SERVER ADDRESS", icon="🌐")
        self.ip_entry = tk.Entry(
            self.addr_card, font=(MONO, 13), bg=C["input"], fg=C["text"],
            insertbackground=C["cyan"], relief=tk.FLAT,
            highlightthickness=2, highlightcolor=C["blue"],
            highlightbackground=C["border"])
        self.ip_entry.pack(fill=tk.X, ipady=10)
        self.ip_entry.insert(0, "192.168.1.")
        tk.Label(self.addr_card, text="  Enter the IP address shown on the server PC",
                 font=(FONT, 8), bg=C["card"], fg=C["text3"]).pack(anchor=tk.W, pady=(6, 0))

        # ── Layout Card ──────────────────────────────────────────
        lc = GlassCard(main, title="LAYOUT", icon="🖥")
        lc.pack(fill=tk.X, pady=(6, 6))

        layout_row = tk.Frame(lc, bg=C["card"])
        layout_row.pack(fill=tk.X)

        edge_col = tk.Frame(layout_row, bg=C["card"])
        edge_col.pack(side=tk.LEFT, padx=(0, 24))
        tk.Label(edge_col, text="Other PC position:", font=(FONT, 9),
                 bg=C["card"], fg=C["text2"]).pack(anchor=tk.W, pady=(0, 6))
        self.edge_var = tk.StringVar(value="right")
        EdgePicker(edge_col, self.edge_var, on_change=self._on_edge).pack()

        port_col = tk.Frame(layout_row, bg=C["card"])
        port_col.pack(side=tk.RIGHT, anchor=tk.NE)
        tk.Label(port_col, text="Port", font=(FONT, 9),
                 bg=C["card"], fg=C["text2"]).pack(anchor=tk.W, pady=(0, 6))
        self.port_entry = tk.Entry(
            port_col, font=(MONO, 12), width=7, bg=C["input"], fg=C["text"],
            insertbackground=C["cyan"], relief=tk.FLAT,
            highlightthickness=2, highlightcolor=C["blue"],
            highlightbackground=C["border"])
        self.port_entry.pack(ipady=6)
        self.port_entry.insert(0, str(DEFAULT_PORT))

        # ── Start Button ─────────────────────────────────────────
        self.start_btn = HoverButton(
            main, text="Start Sharby", icon="▶", width=472, height=52,
            bg=C["blue"], font_size=14, command=self._toggle)
        self.start_btn.pack(fill=tk.X, pady=(10, 10))

        # ── Status Card ──────────────────────────────────────────
        sc = GlassCard(main, title="STATUS", icon="📊")
        sc.pack(fill=tk.X, pady=(0, 6))

        self.status_bar = StatusBar(sc)
        self.status_bar.pack(fill=tk.X, pady=(0, 6))

        self.ctrl_lbl = tk.Label(sc, text="", font=(FONT, 10),
                                 bg=C["card"], fg=C["text3"], anchor=tk.W)
        self.ctrl_lbl.pack(fill=tk.X, pady=(2, 0))

        # ── Activity Log Card ────────────────────────────────────
        log_card = GlassCard(main, title="ACTIVITY", icon="📋")
        log_card.pack(fill=tk.X, pady=(0, 6))

        self.activity = ActivityLog(log_card)
        self.activity.pack(fill=tk.BOTH, expand=True)
        self.activity.log("Sharby initialized", "info")
        self.activity.log(f"Local IP: {local_ip}", "accent")

        # ── Install Card ──────────────────────────────
        self._install_card = GlassCard(main, title="SETUP", icon="📦")
        self._install_card.pack(fill=tk.X, pady=(0, 6))
        self._build_install_card()

        # ── Footer ───────────────────────────────────────────────
        foot = tk.Frame(main, bg=C["bg"])
        foot.pack(fill=tk.X, pady=(6, 0))
        tk.Label(foot, text="Scroll Lock", font=(MONO, 8, "bold"),
                 bg=C["bg"], fg=C["dim"]).pack(side=tk.LEFT)
        tk.Label(foot, text="  manually toggle control between PCs",
                 font=(FONT, 8), bg=C["bg"], fg=C["text3"]).pack(side=tk.LEFT)

    # ─── Role ───────────────────────────────────────────────────────────────

    def _set_role(self, role):
        self.role_var.set(role)
        if role == "server":
            self.srv_btn.set_style(bg=C["blue"])
            self.cli_btn.set_style(bg=C["border"])
            self.role_hint.configure(text="  This PC has the physical mouse & keyboard")
            self.addr_card.pack_forget()
            self.activity.log("Role: Server", "info")
        else:
            self.srv_btn.set_style(bg=C["border"])
            self.cli_btn.set_style(bg=C["blue"])
            self.role_hint.configure(text="  This PC receives input from the server")
            siblings = list(self.addr_card.master.winfo_children())
            role_idx = next((i for i, w in enumerate(siblings)
                             if isinstance(w, GlassCard) and w != self.addr_card), 3)
            self.addr_card.pack(fill=tk.X, pady=(0, 6), after=siblings[role_idx])
            self.activity.log("Role: Client", "info")

    def _on_edge(self):
        self.monitors.set_edge(self.edge_var.get())
        self.activity.log(f"Edge set to: {self.edge_var.get()}", "info")

    # ─── Start / Stop ───────────────────────────────────────────────────────

    def _toggle(self):
        if self._running:
            self._stop()
        else:
            self._start()

    def _start(self):
        role = Role.SERVER if self.role_var.get() == "server" else Role.CLIENT
        edge = Edge(self.edge_var.get())
        host = self.ip_entry.get().strip() if role == Role.CLIENT else ""

        try:
            port = int(self.port_entry.get().strip())
        except ValueError:
            messagebox.showerror("Invalid Port", "Enter a valid port number.")
            return

        if role == Role.CLIENT and not host:
            messagebox.showerror("Missing IP", "Enter the server's IP address.")
            return

        try:
            self.controller = SharbyController(
                role=role, remote_host=host, port=port, edge=edge,
                on_state_change=self._on_state,
                on_connection_change=self._on_conn)
            self.controller.start()
            self._running = True

            self.start_btn.set_style(bg=C["red"], text="Stop Sharby", icon="■")

            if role == Role.SERVER:
                self.status_bar.set("Waiting for client...", C["yellow"], pulse=True)
                self.activity.log(f"Server started on port {port}", "success")
                self.activity.log("Waiting for client connection...", "warning")
            else:
                self.status_bar.set("Connecting...", C["yellow"], pulse=True)
                self.activity.log(f"Connecting to {host}:{port}...", "warning")

            self.monitors.set_active(True)

        except OSError as e:
            msg = str(e)
            if "10048" in msg or "address already in use" in msg.lower():
                messagebox.showerror("Port In Use",
                    f"Port {port} is already in use.\n"
                    "Close any previous Sharby instance or use a different port.")
            else:
                messagebox.showerror("Network Error", f"Failed to start:\n{e}")
            self.activity.log(f"Start failed: {e}", "error")
        except Exception as e:
            messagebox.showerror("Error", f"Failed to start:\n{e}")
            logger.exception("Failed to start Sharby")
            self.activity.log(f"Start failed: {e}", "error")

    def _stop(self):
        try:
            if self.controller:
                self.controller.stop()
                self.controller = None
        except Exception as e:
            logger.error("Error stopping controller: %s", e)
        self._running = False

        self.start_btn.set_style(bg=C["blue"], text="Start Sharby", icon="▶")
        self.status_bar.set("Not running", C["dim"], pulse=False)
        self.ctrl_lbl.configure(text="")
        self.monitors.set_active(False)
        self.monitors.set_control(True)
        self.activity.log("Sharby stopped", "info")

    # ─── Callbacks ──────────────────────────────────────────────────────────

    def _on_state(self, state):
        self.root.after(0, self._show_control, state)

    def _on_conn(self, connected):
        if connected:
            self.root.after(0, self._set_connected)
        else:
            self.root.after(0, self._set_disconnected)

    def _set_connected(self):
        self.status_bar.set("Connected", C["green"], pulse=True, sub="Link active")
        self.activity.log("Peer connected!", "success")

    def _set_disconnected(self):
        self.status_bar.set("Disconnected", C["red"], pulse=False)
        self.ctrl_lbl.configure(text="")
        self.monitors.set_control(True)
        self.activity.log("Peer disconnected", "error")

    def _show_control(self, state):
        if state == ControlState.LOCAL:
            self.ctrl_lbl.configure(
                text="  🖱  Mouse & keyboard active on THIS PC", fg=C["green"])
            self.monitors.set_control(True)
            self.activity.log("Control: THIS PC", "success")
        else:
            self.ctrl_lbl.configure(
                text="  📡  Mouse & keyboard active on REMOTE PC", fg=C["blue"])
            self.monitors.set_control(False)
            self.activity.log("Control: REMOTE PC", "accent")

    # ─── Install / Uninstall ────────────────────────────────────────────────

    def _build_install_card(self):
        """Build the content of the install/uninstall card."""
        card = self._install_card

        # Clear old content (keep header)
        for w in card.winfo_children():
            if isinstance(w, tk.Frame) and w.winfo_children():
                first = w.winfo_children()[0]
                if isinstance(first, tk.Label):
                    continue  # keep the header
            if not isinstance(w, tk.Frame) or not any(
                isinstance(c, tk.Label) and "SETUP" in str(c.cget("text"))
                for c in (w.winfo_children() if isinstance(w, tk.Frame) else [])
            ):
                pass  # we'll rebuild below

        # Determine state
        installed = self_installer.is_installed()
        from_install = self_installer.is_running_from_install_dir()
        frozen = self_installer.is_frozen()

        # Info row
        info = tk.Frame(card, bg=C["card"])
        info.pack(fill=tk.X, pady=(0, 8))

        if not frozen:
            # Dev mode
            tk.Label(info, text="Running in development mode",
                     font=(FONT, 9), bg=C["card"], fg=C["text3"]).pack(anchor=tk.W)
            tk.Label(info, text="Install option available in built .exe only",
                     font=(FONT, 8), bg=C["card"], fg=C["dim"]).pack(anchor=tk.W)
            return

        if installed and from_install:
            # Running installed
            install_dir = self_installer.get_install_dir()
            tk.Label(info, text="✓  Installed",
                     font=(FONT, 10, "bold"), bg=C["card"],
                     fg=C["green"]).pack(side=tk.LEFT)
            tk.Label(info, text=f"  {install_dir}",
                     font=(FONT, 8), bg=C["card"],
                     fg=C["text3"]).pack(side=tk.LEFT)

            btn_row = tk.Frame(card, bg=C["card"])
            btn_row.pack(fill=tk.X)
            HoverButton(
                btn_row, text="Uninstall", icon="🗑", width=200, height=38,
                bg=C["red"], font_size=10,
                command=self._do_uninstall).pack(side=tk.LEFT)

        elif installed:
            # Installed but running portable copy
            tk.Label(info, text="Installed (running portable copy)",
                     font=(FONT, 9), bg=C["card"],
                     fg=C["yellow"]).pack(anchor=tk.W)

            btn_row = tk.Frame(card, bg=C["card"])
            btn_row.pack(fill=tk.X)
            HoverButton(
                btn_row, text="Open Installed", icon="📂", width=200, height=38,
                bg=C["blue"], font_size=10,
                command=self._open_installed).pack(side=tk.LEFT, padx=(0, 6))
            HoverButton(
                btn_row, text="Uninstall", icon="🗑", width=200, height=38,
                bg=C["red"], font_size=10,
                command=self._do_uninstall).pack(side=tk.LEFT)

        else:
            # Not installed — portable mode
            tk.Label(info, text="Running in portable mode",
                     font=(FONT, 10), bg=C["card"],
                     fg=C["text2"]).pack(anchor=tk.W)
            tk.Label(info, text="Install Sharby for shortcuts, auto-start & firewall setup",
                     font=(FONT, 8), bg=C["card"],
                     fg=C["text3"]).pack(anchor=tk.W, pady=(2, 0))

            # Options
            self._opt_startup = tk.BooleanVar(value=True)
            self._opt_desktop = tk.BooleanVar(value=True)
            self._opt_firewall = tk.BooleanVar(value=True)

            opts = tk.Frame(card, bg=C["card"])
            opts.pack(fill=tk.X, pady=(4, 8))

            for var, text in [
                (self._opt_desktop, "Create desktop shortcut"),
                (self._opt_startup, "Start with Windows"),
                (self._opt_firewall, "Add firewall exception"),
            ]:
                tk.Checkbutton(
                    opts, text=text, variable=var,
                    font=(FONT, 9), bg=C["card"], fg=C["text2"],
                    selectcolor=C["input"], activebackground=C["card"],
                    activeforeground=C["text"],
                    cursor="hand2").pack(anchor=tk.W, pady=1)

            btn_row = tk.Frame(card, bg=C["card"])
            btn_row.pack(fill=tk.X)
            self._install_btn = HoverButton(
                btn_row, text="Install Sharby", icon="📦", width=435, height=44,
                bg=C["green2"], font_size=12,
                command=self._do_install)
            self._install_btn.pack(fill=tk.X)

    def _do_install(self):
        """Run the self-installer."""
        # Disable button to prevent double-clicks
        if hasattr(self, '_installing') and self._installing:
            return
        self._installing = True
        self._install_btn.set_style(bg=C["dim"], text="Installing...", icon="⏳")
        self._install_btn.configure(cursor="wait")
        self._install_btn.unbind("<ButtonRelease-1>")
        self.activity.log("Installing Sharby...", "warning")

        def on_progress(step, total, desc):
            self.root.after(0, lambda: self.activity.log(f"  [{step}/{total}] {desc}", "info"))

        def run():
            ok, msg = self_installer.install(
                add_startup=self._opt_startup.get(),
                add_desktop=self._opt_desktop.get(),
                add_firewall=self._opt_firewall.get(),
                progress_cb=on_progress,
            )
            self.root.after(0, lambda: self._install_done(ok, msg))

        threading.Thread(target=run, daemon=True, name="sharby-install").start()

    def _install_done(self, ok, msg):
        self._installing = False
        if ok:
            self.activity.log(f"✓ {msg}", "success")
            messagebox.showinfo("Installed",
                f"Sharby has been installed!\n\n{msg}\n\n"
                "You can now close this portable copy.\n"
                "Use the Start Menu or Desktop shortcut to launch Sharby.")
            # Refresh the install card
            for w in list(self._install_card.winfo_children()):
                w.destroy()
            # Rebuild header
            hdr = tk.Frame(self._install_card, bg=C["card"])
            hdr.pack(fill=tk.X, pady=(0, 10))
            tk.Label(hdr, text="📦  SETUP", font=(FONT, 10, "bold"),
                     bg=C["card"], fg=C["text2"]).pack(side=tk.LEFT)
            tk.Frame(hdr, height=1, bg=C["border"]).pack(fill=tk.X, side=tk.BOTTOM)
            self._build_install_card()
        else:
            self.activity.log(f"✗ {msg}", "error")
            messagebox.showerror("Install Failed", msg)
            # Re-enable the button so user can retry
            if hasattr(self, '_install_btn') and self._install_btn.winfo_exists():
                self._install_btn.set_style(bg=C["green2"], text="Install Sharby", icon="📦")
                self._install_btn.configure(cursor="hand2")
                self._install_btn.bind("<ButtonRelease-1>",
                                       lambda e: self._do_install())

    def _do_uninstall(self):
        """Uninstall Sharby."""
        if not messagebox.askyesno("Uninstall Sharby",
                                   "Remove Sharby from this computer?\n\n"
                                   "This will remove shortcuts, firewall rules,\n"
                                   "and the auto-start entry."):
            return

        self.activity.log("Uninstalling Sharby...", "warning")

        def on_progress(step, total, desc):
            self.root.after(0, lambda: self.activity.log(f"  [{step}/{total}] {desc}", "info"))

        ok, msg = self_installer.uninstall(progress_cb=on_progress)
        if ok:
            self.activity.log(f"✓ {msg}", "success")
            messagebox.showinfo("Uninstalled", msg + "\n\nThe application will now close.")
            self._close()
        else:
            self.activity.log(f"✗ {msg}", "error")
            messagebox.showerror("Uninstall Failed", msg)

    def _open_installed(self):
        """Launch the installed copy."""
        exe = os.path.join(self_installer.get_install_dir(),
                           self_installer.APP_EXE)
        if os.path.isfile(exe):
            subprocess.Popen(f'"{exe}"', shell=True)
            self.activity.log("Launched installed copy", "success")
        else:
            messagebox.showerror("Not Found", f"Could not find:\n{exe}")

    # ─── Lifecycle ──────────────────────────────────────────────────────────

    def run(self):
        self.root.protocol("WM_DELETE_WINDOW", self._close)
        self.root.mainloop()

    def _close(self):
        if self._running:
            self._stop()
        self.root.destroy()
