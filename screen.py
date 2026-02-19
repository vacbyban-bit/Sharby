"""
Sharby - Screen information and edge detection.

Detects when the mouse cursor reaches the screen edge, triggering
control transfer to the other PC.
"""

import ctypes
import ctypes.wintypes as wintypes
import logging
from enum import Enum
from dataclasses import dataclass
from typing import Optional

logger = logging.getLogger("sharby.screen")

user32 = ctypes.windll.user32

# Enable DPI awareness so GetSystemMetrics returns real pixels
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)  # PROCESS_PER_MONITOR_DPI_AWARE
except Exception:
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass

# System metrics
SM_CXSCREEN = 0
SM_CYSCREEN = 1
SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79


class Edge(str, Enum):
    LEFT = "left"
    RIGHT = "right"
    TOP = "top"
    BOTTOM = "bottom"


@dataclass
class ScreenInfo:
    """Information about the local screen."""
    width: int
    height: int
    virtual_x: int
    virtual_y: int
    virtual_width: int
    virtual_height: int

    def to_dict(self) -> dict:
        return {
            "width": self.width,
            "height": self.height,
            "virtual_x": self.virtual_x,
            "virtual_y": self.virtual_y,
            "virtual_width": self.virtual_width,
            "virtual_height": self.virtual_height,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "ScreenInfo":
        return cls(**d)


def get_screen_info() -> ScreenInfo:
    """Get information about the primary screen and virtual desktop."""
    return ScreenInfo(
        width=user32.GetSystemMetrics(SM_CXSCREEN),
        height=user32.GetSystemMetrics(SM_CYSCREEN),
        virtual_x=user32.GetSystemMetrics(SM_XVIRTUALSCREEN),
        virtual_y=user32.GetSystemMetrics(SM_YVIRTUALSCREEN),
        virtual_width=user32.GetSystemMetrics(SM_CXVIRTUALSCREEN),
        virtual_height=user32.GetSystemMetrics(SM_CYVIRTUALSCREEN),
    )


class EdgeDetector:
    """
    Detects when the mouse cursor is at a screen edge.

    The 'hot zone' is a strip of pixels at the configured edge.
    When the cursor enters that zone for a sustained period (dwell time),
    a transfer is triggered.
    """

    def __init__(self, edge: Edge, hot_zone_size: int = 2, dwell_ms: int = 0):
        """
        Args:
            edge: Which screen edge triggers transfer to the other PC.
            hot_zone_size: Width of the hot zone in pixels from the edge.
            dwell_ms: How long the cursor must stay in the zone (0 = instant).
        """
        self.edge = edge
        self.hot_zone_size = hot_zone_size
        self.dwell_ms = dwell_ms
        self._screen = get_screen_info()
        self._in_zone_since: Optional[float] = None

    def refresh_screen(self):
        """Re-read screen info (call after resolution change)."""
        self._screen = get_screen_info()

    @property
    def screen(self) -> ScreenInfo:
        return self._screen

    def check_position(self, x: int, y: int) -> bool:
        """
        Check if the cursor position is at the hot edge.
        Returns True if a control transfer should be triggered.
        """
        in_zone = self._is_in_hot_zone(x, y)

        if not in_zone:
            self._in_zone_since = None
            return False

        if self.dwell_ms == 0:
            return True

        import time
        now = time.time() * 1000
        if self._in_zone_since is None:
            self._in_zone_since = now
            return False

        return (now - self._in_zone_since) >= self.dwell_ms

    def _is_in_hot_zone(self, x: int, y: int) -> bool:
        """Check if the cursor is within the hot zone at the configured edge."""
        w = self._screen.width
        h = self._screen.height
        zone = self.hot_zone_size

        if self.edge == Edge.LEFT:
            return x <= zone
        elif self.edge == Edge.RIGHT:
            return x >= w - 1 - zone
        elif self.edge == Edge.TOP:
            return y <= zone
        elif self.edge == Edge.BOTTOM:
            return y >= h - 1 - zone

        return False

    def get_entry_position(self, x: int, y: int, remote_screen: ScreenInfo) -> tuple[int, int]:
        """
        Calculate where the cursor should appear on the remote screen
        when transferring control.

        Maps the position proportionally along the shared edge.
        """
        w = self._screen.width
        h = self._screen.height
        rw = remote_screen.width
        rh = remote_screen.height

        if self.edge == Edge.RIGHT:
            # Cursor leaves our right edge -> enters remote's left edge
            new_x = 0
            new_y = int(y / h * rh)
        elif self.edge == Edge.LEFT:
            # Cursor leaves our left edge -> enters remote's right edge
            new_x = rw - 1
            new_y = int(y / h * rh)
        elif self.edge == Edge.BOTTOM:
            # Cursor leaves our bottom -> enters remote's top
            new_x = int(x / w * rw)
            new_y = 0
        elif self.edge == Edge.TOP:
            # Cursor leaves our top -> enters remote's bottom
            new_x = int(x / w * rw)
            new_y = rh - 1
        else:
            new_x, new_y = 0, 0

        return (new_x, new_y)

    @staticmethod
    def opposite_edge(edge: Edge) -> Edge:
        """Get the opposite edge (for determining where cursor enters the remote screen)."""
        opposites = {
            Edge.LEFT: Edge.RIGHT,
            Edge.RIGHT: Edge.LEFT,
            Edge.TOP: Edge.BOTTOM,
            Edge.BOTTOM: Edge.TOP,
        }
        return opposites[edge]
