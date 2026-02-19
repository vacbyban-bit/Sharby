"""
Sharby - Clipboard synchronization across PCs.

Monitors the local clipboard and syncs changes to the connected peer.
"""

import ctypes
import ctypes.wintypes as wintypes
import threading
import time
import logging
from typing import Callable, Optional

logger = logging.getLogger("sharby.clipboard")

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

# Clipboard formats
CF_TEXT = 1
CF_UNICODETEXT = 13

# Window messages
WM_CLIPBOARDUPDATE = 0x031D
WM_DESTROY = 0x0002
WM_QUIT = 0x0012


class ClipboardMonitor:
    """
    Monitors the Windows clipboard for changes and notifies via callback.
    Also provides methods to get/set clipboard content.
    """

    def __init__(self, on_change: Optional[Callable[[str], None]] = None):
        self.on_change = on_change
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._hwnd = None
        self._last_content: Optional[str] = None
        self._ignore_next = False  # Flag to ignore changes we made ourselves

    def start(self):
        """Start monitoring clipboard changes."""
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._monitor_thread, daemon=True, name="sharby-clipboard")
        self._thread.start()
        logger.info("Clipboard monitor started")

    def stop(self):
        """Stop monitoring clipboard changes."""
        self._running = False
        if self._hwnd:
            user32.PostMessageW(self._hwnd, WM_DESTROY, 0, 0)
        if self._thread:
            self._thread.join(timeout=3.0)
        logger.info("Clipboard monitor stopped")

    def _monitor_thread(self):
        """Polling-based clipboard monitor (simpler and more reliable than listener window)."""
        self._last_content = self.get_text()

        while self._running:
            try:
                current = self.get_text()
                if current != self._last_content and current is not None:
                    self._last_content = current
                    if not self._ignore_next and self.on_change:
                        self.on_change(current)
                    self._ignore_next = False
            except Exception:
                logger.error("Error checking clipboard", exc_info=True)

            time.sleep(0.5)  # Check every 500ms

    @staticmethod
    def get_text() -> Optional[str]:
        """Get the current clipboard text content."""
        # Check if Unicode text is available before opening
        if not ctypes.windll.user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
            return None
        if not ctypes.windll.user32.OpenClipboard(0):
            return None
        try:
            handle = ctypes.windll.user32.GetClipboardData(CF_UNICODETEXT)
            if not handle:
                return None

            # Use a local lock function reference to avoid restype conflicts
            _GlobalLock = ctypes.windll.kernel32.GlobalLock
            _GlobalLock.argtypes = [ctypes.c_void_p]
            _GlobalLock.restype = ctypes.c_wchar_p

            text = _GlobalLock(handle)
            kernel32.GlobalUnlock(handle)

            # c_wchar_p returns None if the pointer is NULL, or a str otherwise
            return text if text else None
        except Exception:
            logger.debug("Failed to read clipboard text", exc_info=True)
            return None
        finally:
            ctypes.windll.user32.CloseClipboard()

    def set_text(self, text: str):
        """Set text to the clipboard, marking it so we don't echo it back."""
        self._ignore_next = True
        self._last_content = text

        if not ctypes.windll.user32.OpenClipboard(0):
            logger.warning("Failed to open clipboard for writing")
            return
        try:
            ctypes.windll.user32.EmptyClipboard()

            # Encode to UTF-16LE with null terminator
            encoded = text.encode("utf-16-le") + b"\x00\x00"
            h_mem = kernel32.GlobalAlloc(0x0042, len(encoded))  # GMEM_MOVEABLE | GMEM_ZEROINIT
            if not h_mem:
                return

            kernel32.GlobalLock.restype = ctypes.c_void_p
            ptr = kernel32.GlobalLock(h_mem)
            if ptr:
                ctypes.memmove(ptr, encoded, len(encoded))
                kernel32.GlobalUnlock(h_mem)
                ctypes.windll.user32.SetClipboardData(CF_UNICODETEXT, h_mem)
            else:
                kernel32.GlobalFree(h_mem)
        finally:
            ctypes.windll.user32.CloseClipboard()

        logger.debug("Clipboard text set from remote")
