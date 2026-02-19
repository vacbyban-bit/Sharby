"""
Sharby - Main controller and state machine.

Orchestrates input capture, injection, network communication,
screen edge detection, and clipboard sync. Manages the "who has
control" state between server and client.
"""

import queue
import subprocess
import threading
import time
import logging
from enum import Enum
from typing import Optional

from protocol import Server, Client, Event, EventType, DEFAULT_PORT, Connection
from input_handler import InputCapturer, InputInjector, get_cursor_pos, clip_cursor
from screen import EdgeDetector, Edge, ScreenInfo, get_screen_info
from clipboard import ClipboardMonitor

logger = logging.getLogger("sharby.controller")


class Role(str, Enum):
    SERVER = "server"
    CLIENT = "client"


class ControlState(str, Enum):
    LOCAL = "local"     # This PC has mouse/keyboard control
    REMOTE = "remote"   # The other PC has control (we receive events)


class SharbyController:
    """
    The brain of Sharby. Runs on both PCs.

    - **Server** PC: The one with the physical mouse & keyboard plugged in.
      It captures input and either uses it locally or sends it to the client.
    - **Client** PC: Receives injected input when the server transfers control.

    State machine:
        LOCAL  -> (mouse hits edge) -> send CONTROL_TRANSFER -> REMOTE
        REMOTE -> (receive CONTROL_RETURN or hotkey) -> LOCAL
    """

    def __init__(
        self,
        role: Role,
        remote_host: str = "",
        port: int = DEFAULT_PORT,
        edge: Edge = Edge.RIGHT,
        on_state_change: Optional[callable] = None,
        on_connection_change: Optional[callable] = None,
    ):
        self.role = role
        self.remote_host = remote_host
        self.port = port
        self.edge = edge
        self.on_state_change = on_state_change
        self.on_connection_change = on_connection_change

        self.state = ControlState.LOCAL
        self._running = False
        self._connected = False

        # Components
        self._capturer = InputCapturer()
        self._injector = InputInjector()
        self._screen_info = get_screen_info()
        self._remote_screen_info: Optional[ScreenInfo] = None
        self._edge_detector = EdgeDetector(edge=edge, hot_zone_size=2)
        self._clipboard = ClipboardMonitor(on_change=self._on_clipboard_change)

        # Network
        self._server: Optional[Server] = None
        self._client: Optional[Client] = None

        # Scroll Lock VK code for manual toggle
        self._toggle_vk = 0x91  # VK_SCROLL

        # Throttle mouse move events
        self._last_mouse_send = 0.0
        self._mouse_send_interval = 0.002  # ~500 Hz max

        # Async send queue — decouples hook callbacks from network I/O
        self._send_queue: queue.Queue = queue.Queue()
        self._sender_thread: Optional[threading.Thread] = None

        # Cursor parking center for REMOTE mode
        self._park_center_x = 0
        self._park_center_y = 0

    @property
    def connected(self) -> bool:
        return self._connected

    def start(self):
        """Start the controller."""
        self._running = True

        # Set up input callbacks
        self._capturer.on_mouse_move = self._on_mouse_move
        self._capturer.on_mouse_click = self._on_mouse_click
        self._capturer.on_mouse_scroll = self._on_mouse_scroll
        self._capturer.on_key_event = self._on_key_event

        # Start input capture (always running, but blocking is toggled)
        try:
            self._capturer.start()
        except Exception as e:
            logger.error("Failed to start input capturer: %s", e)
            raise RuntimeError(f"Input hooks failed: {e}") from e

        # Start clipboard monitor
        try:
            self._clipboard.start()
        except Exception as e:
            logger.warning("Clipboard monitor failed to start: %s", e)
            # Non-fatal — continue without clipboard sync

        # Start network
        if self.role == Role.SERVER:
            self._start_server()
        else:
            self._start_client()

        # Start async sender thread (drains _send_queue → network)
        self._sender_thread = threading.Thread(
            target=self._sender_loop, daemon=True, name="sharby-sender"
        )
        self._sender_thread.start()

        logger.info(f"Sharby started as {self.role.value}, edge={self.edge.value}")

    def stop(self):
        """Stop the controller."""
        self._running = False

        # Stop sender thread
        self._send_queue.put(None)  # Sentinel to unblock get()
        if self._sender_thread:
            self._sender_thread.join(timeout=2.0)

        try:
            self._capturer.blocking = False
            self._capturer.stop()
        except Exception as e:
            logger.error("Error stopping input capturer: %s", e)
        try:
            self._clipboard.stop()
        except Exception as e:
            logger.error("Error stopping clipboard: %s", e)
        try:
            clip_cursor(None)  # Release cursor constraint
        except Exception:
            pass

        try:
            if self._server:
                self._server.stop()
        except Exception as e:
            logger.error("Error stopping server: %s", e)
        try:
            if self._client:
                self._client.disconnect()
        except Exception as e:
            logger.error("Error disconnecting client: %s", e)

        logger.info("Sharby stopped")

    # ─── Network Setup ──────────────────────────────────────────────────────

    def _ensure_firewall_rule(self):
        """Add a Windows Firewall rule to allow inbound TCP on our port."""
        rule_name = f"Sharby TCP {self.port}"
        try:
            # Check if rule already exists
            check = subprocess.run(
                ["netsh", "advfirewall", "firewall", "show", "rule", f"name={rule_name}"],
                capture_output=True, text=True, timeout=5,
            )
            if check.returncode == 0 and rule_name in check.stdout:
                logger.info("Firewall rule already exists")
                return
            # Create the rule
            subprocess.run(
                [
                    "netsh", "advfirewall", "firewall", "add", "rule",
                    f"name={rule_name}", "dir=in", "action=allow",
                    "protocol=TCP", f"localport={self.port}",
                    "profile=any",
                ],
                capture_output=True, text=True, timeout=5,
            )
            logger.info(f"Firewall rule added for port {self.port}")
        except Exception as e:
            logger.warning(f"Could not add firewall rule: {e} — "
                           "you may need to allow port %d manually", self.port)

    def _start_server(self):
        """Start as server (the PC with the physical mouse/keyboard)."""
        self._ensure_firewall_rule()
        self._server = Server(
            port=self.port,
            on_connect=self._on_peer_connect,
            on_event=self._on_network_event,
            on_disconnect=self._on_peer_disconnect,
        )
        self._server.start()

    def _start_client(self):
        """Start as client (the PC that receives remote input)."""
        self._client = Client(
            host=self.remote_host,
            port=self.port,
            on_connect=self._on_peer_connect,
            on_event=self._on_network_event,
            on_disconnect=self._on_peer_disconnect,
        )

        # Try connecting in a thread so we don't block
        def connect_loop():
            while self._running and not self._connected:
                logger.info(f"Connecting to {self.remote_host}:{self.port}...")
                if self._client.connect():
                    break
                time.sleep(3.0)

        threading.Thread(target=connect_loop, daemon=True, name="sharby-connect").start()

    # ─── Network Callbacks ──────────────────────────────────────────────────

    def _on_peer_connect(self, conn: Connection):
        """Called when a peer connects."""
        self._connected = True
        logger.info(f"Peer connected: {conn.address}")

        # Send our screen info
        self._send_event(Event(
            type=EventType.SCREEN_INFO,
            data=self._screen_info.to_dict()
        ))

        if self.on_connection_change:
            self.on_connection_change(True)

    def _on_peer_disconnect(self, conn: Connection):
        """Called when the peer disconnects."""
        self._connected = False
        logger.info("Peer disconnected")

        # Return to local control
        if self.state == ControlState.REMOTE:
            self._switch_to_local()

        if self.on_connection_change:
            self.on_connection_change(False)

    def _on_network_event(self, event: Event, conn: Connection):
        """Handle an event received from the network."""
        try:
            if event.type == EventType.SCREEN_INFO:
                self._remote_screen_info = ScreenInfo.from_dict(event.data)
                logger.info(f"Remote screen: {self._remote_screen_info.width}x{self._remote_screen_info.height}")

            elif event.type == EventType.CONTROL_TRANSFER:
                # The other PC is transferring control to us
                x = event.data.get("x", 0)
                y = event.data.get("y", 0)
                self._receive_control(x, y)

            elif event.type == EventType.CONTROL_RETURN:
                # The other PC is returning control to us
                self._switch_to_local()

            elif event.type == EventType.MOUSE_MOVE:
                if self.state == ControlState.REMOTE or self.role == Role.CLIENT:
                    self._injector.move_mouse(event.data["x"], event.data["y"])

            elif event.type == EventType.MOUSE_CLICK:
                if self.state == ControlState.REMOTE or self.role == Role.CLIENT:
                    self._injector.click_mouse(
                        event.data["button"],
                        event.data["action"],
                        event.data.get("x_button", 0),
                    )

            elif event.type == EventType.MOUSE_SCROLL:
                if self.state == ControlState.REMOTE or self.role == Role.CLIENT:
                    self._injector.scroll_mouse(
                        event.data["delta"],
                        event.data.get("horizontal", False),
                    )

            elif event.type == EventType.KEY_DOWN or event.type == EventType.KEY_UP:
                if self.state == ControlState.REMOTE or self.role == Role.CLIENT:
                    self._injector.key_event(
                        vk_code=event.data["vk_code"],
                        scan_code=event.data["scan_code"],
                        is_down=(event.type == EventType.KEY_DOWN),
                        is_extended=event.data.get("is_extended", False),
                    )

            elif event.type == EventType.CLIPBOARD_SYNC:
                text = event.data.get("text", "")
                if text:
                    self._clipboard.set_text(text)

            elif event.type == EventType.HEARTBEAT:
                self._send_event(Event(type=EventType.HEARTBEAT_ACK, data={}))

            elif event.type in (EventType.HELLO, EventType.HELLO_ACK, EventType.HEARTBEAT_ACK):
                pass  # Handled at protocol level

        except Exception:
            logger.error(f"Error handling event {event.type}", exc_info=True)

    # ─── Async Send Queue ───────────────────────────────────────────────────

    def _sender_loop(self):
        """Background thread that drains _send_queue and sends over TCP.
        This decouples the Win32 hook callbacks from network I/O so the
        hooks return instantly and Windows doesn't remove them."""
        while self._running:
            try:
                event = self._send_queue.get(timeout=0.05)
                if event is None:
                    break
                self._send_event(event)
            except queue.Empty:
                continue

    def _queue_event(self, event: Event):
        """Queue an event for async sending (non-blocking, safe from hooks)."""
        try:
            self._send_queue.put_nowait(event)
        except queue.Full:
            pass  # Shouldn't happen with unbounded queue

    # ─── Input Callbacks (from local hooks) ─────────────────────────────────
    # IMPORTANT: These run inside the Win32 low-level hook procedure.
    # They MUST return as fast as possible (<1 ms). Never do network I/O here.
    # Use _queue_event() to send events asynchronously.

    def _on_mouse_move(self, x: int, y: int):
        """Called when the local mouse moves (inside hook — must be fast)."""
        if self.state == ControlState.LOCAL and self._connected:
            # Check if cursor hit the edge
            if self._edge_detector.check_position(x, y) and self._remote_screen_info:
                self._transfer_control(x, y)
                return

        if self.state == ControlState.REMOTE and self._remote_screen_info:
            # Delta from park center (cursor is re-centered each frame)
            dx = x - self._park_center_x
            dy = y - self._park_center_y

            if dx == 0 and dy == 0:
                return

            # Warp cursor back to center (SetCursorPos sets LLMHF_INJECTED,
            # so the generated event is skipped by our hook)
            self._injector.move_mouse(self._park_center_x, self._park_center_y)

            # Accumulate delta on the virtual remote cursor position
            if not hasattr(self, '_remote_cursor_x'):
                self._remote_cursor_x = self._remote_screen_info.width // 2
                self._remote_cursor_y = self._remote_screen_info.height // 2

            raw_x = self._remote_cursor_x + dx
            raw_y = self._remote_cursor_y + dy

            self._remote_cursor_x = max(0, min(
                self._remote_screen_info.width - 1, raw_x
            ))
            self._remote_cursor_y = max(0, min(
                self._remote_screen_info.height - 1, raw_y
            ))

            # Check if the remote cursor hit the opposite edge → return control
            hit_return_edge = False
            if self.edge == Edge.RIGHT and raw_x <= 0:
                hit_return_edge = True
            elif self.edge == Edge.LEFT and raw_x >= self._remote_screen_info.width - 1:
                hit_return_edge = True
            elif self.edge == Edge.BOTTOM and raw_y <= 0:
                hit_return_edge = True
            elif self.edge == Edge.TOP and raw_y >= self._remote_screen_info.height - 1:
                hit_return_edge = True

            if hit_return_edge:
                self._return_control()
                return

            # Throttle + async queue (no TCP inside hook!)
            now = time.time()
            if now - self._last_mouse_send >= self._mouse_send_interval:
                self._last_mouse_send = now
                self._queue_event(Event(
                    type=EventType.MOUSE_MOVE,
                    data={"x": self._remote_cursor_x, "y": self._remote_cursor_y}
                ))

    def _on_mouse_click(self, x: int, y: int, button: str, action: str, x_button: int):
        """Called when a local mouse button is clicked (inside hook)."""
        if self.state == ControlState.REMOTE:
            self._queue_event(Event(
                type=EventType.MOUSE_CLICK,
                data={"button": button, "action": action, "x_button": x_button}
            ))

    def _on_mouse_scroll(self, x: int, y: int, delta: int, horizontal: bool):
        """Called when the local mouse wheel scrolls (inside hook)."""
        if self.state == ControlState.REMOTE:
            self._queue_event(Event(
                type=EventType.MOUSE_SCROLL,
                data={"delta": delta, "horizontal": horizontal}
            ))

    def _on_key_event(self, vk_code: int, scan_code: int, is_down: bool, is_extended: bool):
        """Called when a local key is pressed/released (inside hook)."""
        # Check for toggle hotkey (Scroll Lock)
        if vk_code == self._toggle_vk and is_down:
            if self.state == ControlState.REMOTE:
                self._return_control()
            return

        if self.state == ControlState.REMOTE:
            event_type = EventType.KEY_DOWN if is_down else EventType.KEY_UP
            self._queue_event(Event(
                type=event_type,
                data={
                    "vk_code": vk_code,
                    "scan_code": scan_code,
                    "is_extended": is_extended,
                }
            ))

    def _on_clipboard_change(self, text: str):
        """Called when the local clipboard changes."""
        if self._connected:
            self._send_event(Event(
                type=EventType.CLIPBOARD_SYNC,
                data={"text": text}
            ))

    # ─── Control Transfer ───────────────────────────────────────────────────

    def _transfer_control(self, x: int, y: int):
        """Transfer control from this PC to the remote PC."""
        logger.info(f"Transferring control to remote (edge hit at {x},{y})")

        # Calculate where cursor should appear on remote
        entry_x, entry_y = self._edge_detector.get_entry_position(
            x, y, self._remote_screen_info
        )

        # Tell remote to take control
        self._send_event(Event(
            type=EventType.CONTROL_TRANSFER,
            data={"x": entry_x, "y": entry_y}
        ))

        # Reset remote cursor tracking so delta calculation starts fresh
        self._reset_remote_cursor_tracking()

        # Switch to remote state — start blocking and forwarding input
        self.state = ControlState.REMOTE
        self._capturer.blocking = True

        # Park cursor at screen center — gives maximum delta range in
        # all directions.  We re-center on every mouse move so the cursor
        # stays frozen here.
        self._park_center_x = self._screen_info.width // 2
        self._park_center_y = self._screen_info.height // 2
        self._injector.move_mouse(self._park_center_x, self._park_center_y)

        # Release modifier keys locally so they don't get stuck
        self._injector.release_all_keys()

        if self.on_state_change:
            self.on_state_change(self.state)

        logger.info("Control transferred to remote")

    def _receive_control(self, x: int, y: int):
        """Receive control from the remote PC — cursor appears here."""
        logger.info(f"Receiving control from remote at ({x},{y})")

        # Move cursor to the specified entry point
        self._injector.move_mouse(x, y)

        self.state = ControlState.LOCAL
        self._capturer.blocking = False
        clip_cursor(None)

        if self.on_state_change:
            self.on_state_change(self.state)

    def _return_control(self):
        """Return control back to the local PC (triggered by hotkey or edge)."""
        logger.info("Returning control to local")

        self._send_event(Event(
            type=EventType.CONTROL_RETURN,
            data={}
        ))

        self._switch_to_local()

    def _switch_to_local(self):
        """Switch back to local control."""
        self.state = ControlState.LOCAL
        self._capturer.blocking = False
        clip_cursor(None)

        # Move cursor to center of our screen
        cx = self._screen_info.width // 2
        cy = self._screen_info.height // 2
        self._injector.move_mouse(cx, cy)

        if self.on_state_change:
            self.on_state_change(self.state)

        logger.info("Control is now local")

    # _park_cursor is no longer needed — we re-center the cursor at
    # screen center on every mouse move in REMOTE mode instead of
    # constraining it with ClipCursor.  This avoids losing mouse deltas
    # when the cursor hits the clip boundary.

    def _reset_remote_cursor_tracking(self):
        """Reset the remote cursor tracking (called on control transfer)."""
        if hasattr(self, "_remote_cursor_x"):
            del self._remote_cursor_x
            del self._remote_cursor_y

    # ─── Helpers ────────────────────────────────────────────────────────────

    def _send_event(self, event: Event) -> bool:
        """Send an event to the peer."""
        if self._server:
            return self._server.send(event)
        elif self._client:
            return self._client.send(event)
        return False
