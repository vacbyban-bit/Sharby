"""
Sharby — React GUI powered by pywebview.

Replaces the old tkinter GUI with a React frontend served through
pywebview (native window with embedded Edge WebView2 / MSHTML).
No more tkinter threading crashes.
"""

import logging
import os
import socket
import subprocess
import sys
import threading

# Lazy import to avoid PyInstaller bytecode scanning issues
webview = None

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


def _get_local_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def _get_frontend_path() -> str:
    """Locate the built React frontend."""
    if getattr(sys, 'frozen', False):
        # PyInstaller bundle — frontend is in _MEIPASS/frontend
        base = sys._MEIPASS
        dist_path = os.path.join(base, "frontend")
        index = os.path.join(dist_path, "index.html")
        if os.path.isfile(index):
            return index
    
    # Development — use the built dist folder
    base = os.path.dirname(os.path.abspath(__file__))
    
    dist_path = os.path.join(base, "frontend", "dist")
    index = os.path.join(dist_path, "index.html")
    if os.path.isfile(index):
        return index
    
    raise FileNotFoundError(
        f"React frontend not found.\n"
        f"Run 'npm run build' in the frontend/ directory first."
    )


class SharbyAPI:
    """
    Python API exposed to the React frontend via pywebview's JS bridge.
    
    All public methods are callable from JavaScript as:
        window.pywebview.api.method_name(args)
    """

    def __init__(self):
        self.controller = None
        self._running = False
        self._connected = False
        self._control_local = True
        self._window = None

    def set_window(self, window):
        self._window = window

    # ─── Info ──────────────────────────────────────────────────

    def get_local_ip(self):
        return _get_local_ip()

    def get_state(self):
        """Poll current state (called periodically by React)."""
        return {
            "running": self._running,
            "connected": self._connected,
            "control_local": self._control_local,
        }

    # ─── Start / Stop ─────────────────────────────────────────

    def start(self, role_str, edge_str, host, port):
        """Start Sharby."""
        try:
            logger.info("start() called: role=%s edge=%s host=%s port=%s",
                        role_str, edge_str, host, port)
            import sys; sys.stdout.flush(); sys.stderr.flush()

            role = Role.SERVER if role_str == "server" else Role.CLIENT
            edge = Edge(edge_str)
            port = int(port)

            if role == Role.CLIENT and not host:
                return {"ok": False, "error": "Enter the server's IP address"}

            logger.info("Creating SharbyController...")
            self.controller = SharbyController(
                role=role,
                remote_host=host,
                port=port,
                edge=edge,
                on_state_change=self._on_state_change,
                on_connection_change=self._on_connection_change,
            )
            logger.info("Calling controller.start()...")
            sys.stdout.flush(); sys.stderr.flush()
            self.controller.start()
            logger.info("controller.start() returned OK")
            sys.stdout.flush(); sys.stderr.flush()
            self._running = True
            return {"ok": True}

        except OSError as e:
            msg = str(e)
            logger.exception("OSError in start(): %s", msg)
            if "10048" in msg or "address already in use" in msg.lower():
                return {"ok": False, "error": f"Port {port} is already in use"}
            return {"ok": False, "error": str(e)}
        except Exception as e:
            logger.exception("Failed to start Sharby: %s", e)
            return {"ok": False, "error": str(e)}

    def stop(self):
        """Stop Sharby."""
        try:
            if self.controller:
                self.controller.stop()
                self.controller = None
        except Exception as e:
            logger.error("Error stopping controller: %s", e)
        self._running = False
        self._connected = False
        self._control_local = True
        return {"ok": True}

    # ─── Callbacks from controller ────────────────────────────

    def _on_state_change(self, state):
        self._control_local = (state == ControlState.LOCAL)

    def _on_connection_change(self, connected):
        self._connected = connected

    # ─── Install / Uninstall ──────────────────────────────────

    def get_install_state(self):
        """Get current installation state."""
        return {
            "frozen": self_installer.is_frozen(),
            "installed": self_installer.is_installed(),
            "from_install": self_installer.is_running_from_install_dir(),
            "install_dir": self_installer.get_install_dir(),
        }

    def install(self, add_desktop, add_startup, add_firewall):
        """Run self-installer."""
        try:
            ok, msg = self_installer.install(
                add_startup=add_startup,
                add_desktop=add_desktop,
                add_firewall=add_firewall,
            )
            return {"ok": ok, "msg": msg}
        except Exception as e:
            logger.exception("Install failed")
            return {"ok": False, "msg": str(e)}

    def uninstall(self):
        """Run self-uninstaller."""
        try:
            ok, msg = self_installer.uninstall()
            return {"ok": ok, "msg": msg}
        except Exception as e:
            logger.exception("Uninstall failed")
            return {"ok": False, "msg": str(e)}

    def open_installed(self):
        """Launch the installed copy."""
        exe = os.path.join(
            self_installer.get_install_dir(),
            self_installer.APP_EXE,
        )
        if os.path.isfile(exe):
            subprocess.Popen(f'"{exe}"', shell=True)
            return {"ok": True}
        return {"ok": False, "msg": f"Not found: {exe}"}


class SharbyGUI:
    """Launch the React-based GUI via pywebview."""

    def __init__(self):
        self.api = SharbyAPI()

    def run(self):
        global webview

        # Force pythonnet to use .NET Framework (netfx) which is available
        # on all Windows PCs, instead of coreclr which needs .NET 5+/6+.
        # Set env var BEFORE any import touches pythonnet.
        os.environ['PYTHONNET_RUNTIME'] = 'netfx'

        try:
            import pythonnet
            if not pythonnet._LOADED:
                pythonnet.load('netfx')
                logger.info("pythonnet loaded with netfx runtime")
            else:
                logger.info("pythonnet already loaded, runtime: %s", pythonnet._RUNTIME)
        except Exception as e:
            logger.error("pythonnet netfx preload failed: %s", e, exc_info=True)
            # Try coreclr as fallback
            try:
                import pythonnet as pn
                if not pn._LOADED:
                    pn.load('coreclr')
                    logger.info("pythonnet fallback to coreclr")
            except Exception as e2:
                logger.error("pythonnet coreclr also failed: %s", e2)

        import importlib
        webview = importlib.import_module('webview')

        frontend = _get_frontend_path()
        logger.info("Loading frontend from: %s", frontend)

        window = webview.create_window(
            title="Sharby",
            url=frontend,
            js_api=self.api,
            width=540,
            height=860,
            resizable=True,
            min_size=(480, 600),
            background_color="#0f0f17",
        )
        self.api.set_window(window)

        # Force Edge Chromium (WebView2) backend.
        # Falls back gracefully — if WebView2 isn't installed, pywebview
        # will show an error dialog prompting the user to install it.
        try:
            webview.start(
                gui='edgechromium',
                debug=not getattr(sys, 'frozen', False),
            )
        except Exception as e:
            logger.error("edgechromium backend failed: %s", e)
            # Retry without forcing backend (allows mshtml fallback)
            webview.start(debug=not getattr(sys, 'frozen', False))

        # Cleanup on close
        if self.api._running:
            self.api.stop()
