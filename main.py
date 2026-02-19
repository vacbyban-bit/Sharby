"""
Sharby — Share your mouse & keyboard across PCs.

Entry point. Launch with:
    python main.py          # GUI mode (default)
    python main.py --server # Headless server mode
    python main.py --client <IP>  # Headless client mode
"""

import argparse
import logging
import os
import signal
import sys
import time

from controller import SharbyController, Role, ControlState
from screen import Edge
from protocol import DEFAULT_PORT


def setup_logging(verbose: bool = False):
    """Configure logging. When running as frozen .exe, also log to file."""
    level = logging.DEBUG if verbose else logging.INFO
    handlers = [logging.StreamHandler()]

    # When packaged as windowless .exe, stderr may be None
    if getattr(sys, 'frozen', False) or sys.stderr is None:
        log_dir = os.path.join(os.environ.get('APPDATA', '.'), 'Sharby')
        os.makedirs(log_dir, exist_ok=True)
        log_path = os.path.join(log_dir, 'sharby.log')
        handlers.append(logging.FileHandler(log_path, encoding='utf-8'))

    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
        datefmt="%H:%M:%S",
        handlers=handlers,
    )


def run_gui():
    """Launch the GUI (React + pywebview)."""
    from gui_react import SharbyGUI
    try:
        app = SharbyGUI()
        app.run()
    except Exception as e:
        logging.exception("GUI crashed: %s", e)
        raise


def run_headless(role: Role, host: str, port: int, edge: Edge):
    """Run in headless (CLI) mode."""
    print(f"Sharby — {role.value} mode")
    print(f"Edge: {edge.value} | Port: {port}")
    if role == Role.CLIENT:
        print(f"Connecting to: {host}")
    print("Press Ctrl+C to stop\n")

    def on_state_change(state: ControlState):
        if state == ControlState.LOCAL:
            print(">> Control: THIS PC")
        else:
            print(">> Control: REMOTE PC")

    def on_connection_change(connected: bool):
        if connected:
            print(">> Connected!")
        else:
            print(">> Disconnected")

    controller = SharbyController(
        role=role,
        remote_host=host,
        port=port,
        edge=edge,
        on_state_change=on_state_change,
        on_connection_change=on_connection_change,
    )

    # Handle Ctrl+C gracefully
    def signal_handler(sig, frame):
        print("\nStopping Sharby...")
        controller.stop()
        sys.exit(0)

    signal.signal(signal.SIGINT, signal_handler)

    controller.start()

    # Keep running
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        controller.stop()


def main():
    parser = argparse.ArgumentParser(
        description="Sharby — Share mouse & keyboard across PCs"
    )
    parser.add_argument(
        "--server", action="store_true",
        help="Run as server (headless mode)"
    )
    parser.add_argument(
        "--client", type=str, metavar="IP",
        help="Run as client connecting to server IP (headless mode)"
    )
    parser.add_argument(
        "--port", type=int, default=DEFAULT_PORT,
        help=f"Network port (default: {DEFAULT_PORT})"
    )
    parser.add_argument(
        "--edge", type=str, default="right",
        choices=["left", "right", "top", "bottom"],
        help="Which edge of your screen the other PC is on (default: right)"
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true",
        help="Enable verbose logging"
    )
    parser.add_argument(
        "--uninstall", action="store_true",
        help="Uninstall Sharby (remove shortcuts, registry, firewall rules)"
    )

    args = parser.parse_args()
    setup_logging(args.verbose)

    if args.uninstall:
        from self_installer import uninstall
        ok, msg = uninstall()
        print(msg)
        sys.exit(0 if ok else 1)
    elif args.server:
        run_headless(Role.SERVER, "", args.port, Edge(args.edge))
    elif args.client:
        run_headless(Role.CLIENT, args.client, args.port, Edge(args.edge))
    else:
        run_gui()


if __name__ == "__main__":
    main()
