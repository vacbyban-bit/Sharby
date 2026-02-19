# Sharby — Share Mouse & Keyboard Across PCs

Sharby lets you seamlessly move your mouse cursor (and keyboard) between separate PCs on the same network, just like a multi-monitor setup.

## Features

- **Seamless mouse movement** across PC screens
- **Keyboard sharing** — type on whichever PC has focus
- **Clipboard sharing** — copy on one PC, paste on the other
- **Simple GUI** for configuration
- **Edge detection** — mouse crosses to the other PC when it hits the screen edge

## Requirements

- Python 3.9+
- Windows (both PCs)
- Both PCs on the same local network

## Quick Start

```bash
pip install -r requirements.txt
python main.py
```

1. Run Sharby on **both** PCs
2. On the **server** PC (the one with the physical mouse/keyboard): select "Server" mode and start
3. On the **client** PC: enter the server's IP address, select "Client" mode, and connect
4. Move your mouse to the edge of the server's screen — it will appear on the client PC!

## How It Works

- The **server** PC captures mouse/keyboard input and monitors the screen edge
- When the cursor hits the configured edge, control transfers to the **client** PC
- Input events are sent over TCP to the client, which injects them
- Moving back to the opposite edge on the client returns control to the server

## Configuration

- **Position**: Where the client PC is relative to the server (left/right/above/below)
- **Port**: Network port (default: 24800)
- **Switch key**: Hotkey to manually toggle control (default: Scroll Lock)
