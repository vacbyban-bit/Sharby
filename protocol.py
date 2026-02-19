"""
Sharby - Network protocol for mouse/keyboard sharing across PCs.

Handles TCP communication between server and client, serializing
input events and control messages.
"""

import json
import socket
import struct
import threading
import time
import logging
from enum import Enum
from dataclasses import dataclass, asdict
from typing import Callable, Optional

logger = logging.getLogger("sharby.protocol")

DEFAULT_PORT = 24800
HEADER_SIZE = 4  # 4-byte length prefix
HEARTBEAT_INTERVAL = 2.0
HEARTBEAT_TIMEOUT = 6.0


class EventType(str, Enum):
    # Mouse events
    MOUSE_MOVE = "mouse_move"
    MOUSE_CLICK = "mouse_click"
    MOUSE_SCROLL = "mouse_scroll"

    # Keyboard events
    KEY_DOWN = "key_down"
    KEY_UP = "key_up"

    # Control events
    CONTROL_TRANSFER = "control_transfer"
    CONTROL_RETURN = "control_return"
    SCREEN_INFO = "screen_info"
    CLIPBOARD_SYNC = "clipboard_sync"

    # Connection events
    HEARTBEAT = "heartbeat"
    HEARTBEAT_ACK = "heartbeat_ack"
    HELLO = "hello"
    HELLO_ACK = "hello_ack"


@dataclass
class Event:
    type: EventType
    data: dict
    timestamp: float = 0.0

    def __post_init__(self):
        if self.timestamp == 0.0:
            self.timestamp = time.time()

    def serialize(self) -> bytes:
        """Serialize event to bytes with length prefix."""
        payload = json.dumps({
            "type": self.type.value if isinstance(self.type, EventType) else self.type,
            "data": self.data,
            "timestamp": self.timestamp,
        }).encode("utf-8")
        return struct.pack("!I", len(payload)) + payload

    @classmethod
    def deserialize(cls, data: bytes) -> "Event":
        """Deserialize bytes to Event."""
        obj = json.loads(data.decode("utf-8"))
        return cls(
            type=EventType(obj["type"]),
            data=obj["data"],
            timestamp=obj["timestamp"],
        )


class Connection:
    """Manages a TCP connection to a peer, handling send/receive with framing."""

    def __init__(self, sock: socket.socket, address: tuple):
        self.sock = sock
        self.address = address
        self._lock = threading.Lock()
        self._alive = True
        self._recv_buffer = b""
        self.last_heartbeat = time.time()

    @property
    def alive(self) -> bool:
        return self._alive

    def send_event(self, event: Event) -> bool:
        """Send an event to the peer. Returns True on success."""
        if not self._alive:
            return False
        try:
            with self._lock:
                self.sock.sendall(event.serialize())
            return True
        except (OSError, ConnectionError) as e:
            logger.warning(f"Send failed to {self.address}: {e}")
            self._alive = False
            return False

    def receive_event(self, timeout: float = 0.1) -> Optional[Event]:
        """Receive a single event from the peer. Returns None on timeout or error."""
        if not self._alive:
            return None
        try:
            self.sock.settimeout(timeout)
            # Read until we have at least the header
            while len(self._recv_buffer) < HEADER_SIZE:
                chunk = self.sock.recv(4096)
                if not chunk:
                    self._alive = False
                    return None
                self._recv_buffer += chunk

            # Parse length
            msg_len = struct.unpack("!I", self._recv_buffer[:HEADER_SIZE])[0]

            # Read until we have the full message
            while len(self._recv_buffer) < HEADER_SIZE + msg_len:
                chunk = self.sock.recv(4096)
                if not chunk:
                    self._alive = False
                    return None
                self._recv_buffer += chunk

            # Extract message
            msg_data = self._recv_buffer[HEADER_SIZE:HEADER_SIZE + msg_len]
            self._recv_buffer = self._recv_buffer[HEADER_SIZE + msg_len:]

            event = Event.deserialize(msg_data)
            if event.type == EventType.HEARTBEAT:
                self.last_heartbeat = time.time()
            return event

        except socket.timeout:
            return None
        except (OSError, ConnectionError, json.JSONDecodeError) as e:
            logger.warning(f"Receive failed from {self.address}: {e}")
            self._alive = False
            return None

    def close(self):
        """Close the connection."""
        self._alive = False
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass


class Server:
    """TCP server that accepts a single client connection."""

    def __init__(self, port: int = DEFAULT_PORT, on_connect: Optional[Callable] = None,
                 on_event: Optional[Callable] = None, on_disconnect: Optional[Callable] = None):
        self.port = port
        self.on_connect = on_connect
        self.on_event = on_event
        self.on_disconnect = on_disconnect
        self._server_sock: Optional[socket.socket] = None
        self._connection: Optional[Connection] = None
        self._running = False
        self._threads: list[threading.Thread] = []

    @property
    def connection(self) -> Optional[Connection]:
        return self._connection

    def start(self):
        """Start listening for connections."""
        self._server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._server_sock.settimeout(1.0)
        self._server_sock.bind(("0.0.0.0", self.port))
        self._server_sock.listen(1)
        self._running = True

        t = threading.Thread(target=self._accept_loop, daemon=True, name="sharby-accept")
        t.start()
        self._threads.append(t)
        logger.info(f"Server listening on port {self.port}")

    def _accept_loop(self):
        """Accept incoming connections."""
        while self._running:
            try:
                client_sock, addr = self._server_sock.accept()
                client_sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                logger.info(f"Client connected from {addr}")

                # Close any existing connection
                if self._connection:
                    self._connection.close()

                self._connection = Connection(client_sock, addr)

                # Send hello
                self._connection.send_event(Event(
                    type=EventType.HELLO_ACK,
                    data={"version": "1.0"}
                ))

                if self.on_connect:
                    self.on_connect(self._connection)

                # Start receive loop
                t = threading.Thread(target=self._receive_loop, daemon=True, name="sharby-recv")
                t.start()
                self._threads.append(t)

                # Start heartbeat loop
                t2 = threading.Thread(target=self._heartbeat_loop, daemon=True, name="sharby-hb")
                t2.start()
                self._threads.append(t2)

            except socket.timeout:
                continue
            except OSError:
                if self._running:
                    logger.error("Accept error", exc_info=True)
                break

    def _receive_loop(self):
        """Receive events from the client."""
        conn = self._connection
        while self._running and conn and conn.alive:
            event = conn.receive_event(timeout=0.05)
            if event and self.on_event:
                self.on_event(event, conn)

        if self.on_disconnect and conn:
            self.on_disconnect(conn)

    def _heartbeat_loop(self):
        """Send periodic heartbeats."""
        conn = self._connection
        while self._running and conn and conn.alive:
            conn.send_event(Event(type=EventType.HEARTBEAT, data={}))
            time.sleep(HEARTBEAT_INTERVAL)

    def send(self, event: Event) -> bool:
        """Send an event to the connected client."""
        if self._connection and self._connection.alive:
            return self._connection.send_event(event)
        return False

    def stop(self):
        """Stop the server."""
        self._running = False
        if self._connection:
            self._connection.close()
        if self._server_sock:
            try:
                self._server_sock.close()
            except OSError:
                pass
        logger.info("Server stopped")


class Client:
    """TCP client that connects to a server."""

    def __init__(self, host: str, port: int = DEFAULT_PORT,
                 on_connect: Optional[Callable] = None,
                 on_event: Optional[Callable] = None,
                 on_disconnect: Optional[Callable] = None):
        self.host = host
        self.port = port
        self.on_connect = on_connect
        self.on_event = on_event
        self.on_disconnect = on_disconnect
        self._connection: Optional[Connection] = None
        self._running = False
        self._threads: list[threading.Thread] = []

    @property
    def connection(self) -> Optional[Connection]:
        return self._connection

    def connect(self) -> bool:
        """Connect to the server."""
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            sock.settimeout(5.0)
            sock.connect((self.host, self.port))
            self._connection = Connection(sock, (self.host, self.port))
            self._running = True

            # Send hello
            self._connection.send_event(Event(
                type=EventType.HELLO,
                data={"version": "1.0"}
            ))

            if self.on_connect:
                self.on_connect(self._connection)

            # Start receive loop
            t = threading.Thread(target=self._receive_loop, daemon=True, name="sharby-client-recv")
            t.start()
            self._threads.append(t)

            # Start heartbeat loop
            t2 = threading.Thread(target=self._heartbeat_loop, daemon=True, name="sharby-client-hb")
            t2.start()
            self._threads.append(t2)

            logger.info(f"Connected to server at {self.host}:{self.port}")
            return True

        except (OSError, ConnectionError) as e:
            logger.error(f"Failed to connect to {self.host}:{self.port}: {e}")
            return False

    def _receive_loop(self):
        """Receive events from the server."""
        conn = self._connection
        while self._running and conn and conn.alive:
            event = conn.receive_event(timeout=0.05)
            if event and self.on_event:
                self.on_event(event, conn)

        if self.on_disconnect and conn:
            self.on_disconnect(conn)

    def _heartbeat_loop(self):
        """Send periodic heartbeats."""
        conn = self._connection
        while self._running and conn and conn.alive:
            conn.send_event(Event(type=EventType.HEARTBEAT, data={}))
            time.sleep(HEARTBEAT_INTERVAL)

    def send(self, event: Event) -> bool:
        """Send an event to the server."""
        if self._connection and self._connection.alive:
            return self._connection.send_event(event)
        return False

    def disconnect(self):
        """Disconnect from the server."""
        self._running = False
        if self._connection:
            self._connection.close()
        logger.info("Disconnected from server")
