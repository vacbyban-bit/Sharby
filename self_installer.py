"""
Sharby Self-Installer.

AnyDesk-style: runs portable by default, offers in-app "Install" button
that copies itself to Program Files, creates shortcuts, firewall rules,
startup entry, and an uninstaller.
"""

import ctypes
import logging
import os
import shutil
import subprocess
import sys
import winreg

logger = logging.getLogger("sharby.installer")

APP_NAME = "Sharby"
APP_EXE = "Sharby.exe"
PUBLISHER = "Sharby"
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Sharby"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
PORT = 24800


def is_frozen() -> bool:
    """Running as a PyInstaller bundle?"""
    return getattr(sys, "frozen", False)


def get_exe_path() -> str:
    """Full path to the running executable (or script dir for dev)."""
    if is_frozen():
        return sys.executable
    return os.path.abspath(sys.argv[0])


def get_portable_dir() -> str:
    """Directory the portable exe is running from."""
    return os.path.dirname(get_exe_path())


def get_install_dir() -> str:
    """Target install directory: %LOCALAPPDATA%\\Sharby (no admin needed)."""
    base = os.environ.get("LOCALAPPDATA", os.path.expanduser("~"))
    return os.path.join(base, APP_NAME)


def is_installed() -> bool:
    """Check if Sharby is installed (registry key exists)."""
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY)
        winreg.CloseKey(key)
        return True
    except FileNotFoundError:
        return False


def is_running_from_install_dir() -> bool:
    """Check if the current exe is in the install directory."""
    if not is_frozen():
        return False
    install = os.path.normcase(os.path.normpath(get_install_dir()))
    current = os.path.normcase(os.path.normpath(get_portable_dir()))
    return current == install


def _is_admin() -> bool:
    try:
        return ctypes.windll.shell32.IsUserAnAdmin()
    except Exception:
        return False


def _create_shortcut(shortcut_path: str, target: str, icon: str = "",
                     description: str = ""):
    """Create a .lnk shortcut using PowerShell (no COM dependency)."""
    ps_script = f"""
$WshShell = New-Object -ComObject WScript.Shell
$Shortcut = $WshShell.CreateShortcut("{shortcut_path}")
$Shortcut.TargetPath = "{target}"
$Shortcut.WorkingDirectory = "{os.path.dirname(target)}"
$Shortcut.Description = "{description}"
if ("{icon}") {{ $Shortcut.IconLocation = "{icon}" }}
$Shortcut.Save()
"""
    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
         "-Command", ps_script],
        capture_output=True, timeout=15
    )


def _add_firewall_rule():
    """Add Windows Firewall exception for Sharby."""
    exe = os.path.join(get_install_dir(), APP_EXE)
    cmds = [
        f'netsh advfirewall firewall delete rule name="{APP_NAME}" >nul 2>&1',
        f'netsh advfirewall firewall add rule name="{APP_NAME}" '
        f'dir=in action=allow protocol=TCP localport={PORT} program="{exe}"',
        f'netsh advfirewall firewall add rule name="{APP_NAME} UDP" '
        f'dir=in action=allow protocol=UDP localport={PORT} program="{exe}"',
    ]
    for cmd in cmds:
        subprocess.run(cmd, shell=True, capture_output=True)


def _remove_firewall_rule():
    """Remove firewall exceptions."""
    cmds = [
        f'netsh advfirewall firewall delete rule name="{APP_NAME}"',
        f'netsh advfirewall firewall delete rule name="{APP_NAME} UDP"',
    ]
    for cmd in cmds:
        subprocess.run(cmd, shell=True, capture_output=True)


def install(add_startup=True, add_desktop=True, add_firewall=True,
            progress_cb=None) -> tuple[bool, str]:
    """
    Install Sharby to LocalAppData.

    Returns (success, message).
    ``progress_cb(step, total, description)`` is called for UI feedback.
    """
    def progress(step, desc):
        if progress_cb:
            progress_cb(step, 6, desc)
        logger.info("Install [%d/6]: %s", step, desc)

    if not is_frozen():
        return False, "Install is only available from the built .exe"

    install_dir = get_install_dir()
    source_dir = get_portable_dir()
    target_exe = os.path.join(install_dir, APP_EXE)

    try:
        # ── Step 1: Copy files ───────────────────────────────
        progress(1, "Copying files...")

        if os.path.normcase(source_dir) == os.path.normcase(install_dir):
            # Already running from install dir — just update registry
            pass
        else:
            if os.path.isdir(install_dir):
                # Kill any running instance first
                subprocess.run(
                    f'taskkill /F /IM {APP_EXE}',
                    shell=True, capture_output=True
                )
                import time
                time.sleep(0.5)
                shutil.rmtree(install_dir, ignore_errors=True)

            shutil.copytree(source_dir, install_dir, dirs_exist_ok=True)

        # ── Step 2: Start Menu shortcut ──────────────────────
        progress(2, "Creating Start Menu shortcut...")
        start_menu = os.path.join(
            os.environ.get("APPDATA", ""), "Microsoft", "Windows",
            "Start Menu", "Programs"
        )
        os.makedirs(start_menu, exist_ok=True)
        _create_shortcut(
            os.path.join(start_menu, f"{APP_NAME}.lnk"),
            target_exe,
            icon=target_exe,
            description="Sharby — Mouse & Keyboard Sharing"
        )

        # ── Step 3: Desktop shortcut ─────────────────────────
        progress(3, "Creating Desktop shortcut..." if add_desktop
                 else "Skipping Desktop shortcut")
        if add_desktop:
            desktop = os.path.join(os.environ.get("USERPROFILE", ""),
                                   "Desktop")
            _create_shortcut(
                os.path.join(desktop, f"{APP_NAME}.lnk"),
                target_exe,
                icon=target_exe,
                description="Sharby — Mouse & Keyboard Sharing"
            )

        # ── Step 4: Startup entry ────────────────────────────
        progress(4, "Setting auto-start..." if add_startup
                 else "Skipping auto-start")
        if add_startup:
            key = winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY)
            winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ,
                              f'"{target_exe}"')
            winreg.CloseKey(key)

        # ── Step 5: Firewall rule ────────────────────────────
        progress(5, "Adding firewall rule..." if add_firewall
                 else "Skipping firewall rule")
        if add_firewall:
            _add_firewall_rule()

        # ── Step 6: Uninstall registry ───────────────────────
        progress(6, "Writing uninstall info...")
        uninstall_cmd = f'"{target_exe}" --uninstall'
        key = winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY)
        entries = {
            "DisplayName": APP_NAME,
            "DisplayIcon": target_exe,
            "Publisher": PUBLISHER,
            "DisplayVersion": "1.0.0",
            "UninstallString": uninstall_cmd,
            "InstallLocation": install_dir,
            "NoModify": 1,
            "NoRepair": 1,
        }
        for name, value in entries.items():
            vtype = winreg.REG_SZ if isinstance(value, str) else winreg.REG_DWORD
            winreg.SetValueEx(key, name, 0, vtype, value)
        winreg.CloseKey(key)

        return True, f"Installed to {install_dir}"

    except PermissionError as e:
        return False, f"Permission denied: {e}"
    except Exception as e:
        logger.exception("Install failed")
        return False, f"Install failed: {e}"


def uninstall(progress_cb=None) -> tuple[bool, str]:
    """Uninstall Sharby."""
    def progress(step, desc):
        if progress_cb:
            progress_cb(step, 5, desc)
        logger.info("Uninstall [%d/5]: %s", step, desc)

    install_dir = get_install_dir()

    try:
        # Step 1: Remove startup entry
        progress(1, "Removing auto-start...")
        try:
            key = winreg.OpenKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY,
                                   access=winreg.KEY_SET_VALUE)
            winreg.DeleteValue(key, APP_NAME)
            winreg.CloseKey(key)
        except FileNotFoundError:
            pass

        # Step 2: Remove Start Menu shortcut
        progress(2, "Removing shortcuts...")
        start_menu = os.path.join(
            os.environ.get("APPDATA", ""), "Microsoft", "Windows",
            "Start Menu", "Programs"
        )
        lnk = os.path.join(start_menu, f"{APP_NAME}.lnk")
        if os.path.isfile(lnk):
            os.remove(lnk)

        # Desktop shortcut
        desktop_lnk = os.path.join(
            os.environ.get("USERPROFILE", ""), "Desktop",
            f"{APP_NAME}.lnk")
        if os.path.isfile(desktop_lnk):
            os.remove(desktop_lnk)

        # Step 3: Remove firewall rules
        progress(3, "Removing firewall rules...")
        _remove_firewall_rule()

        # Step 4: Remove uninstall registry
        progress(4, "Removing registry entries...")
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY)
        except FileNotFoundError:
            pass

        # Step 5: Schedule file removal (can't delete ourselves)
        progress(5, "Scheduling file cleanup...")
        # Use cmd to wait and delete after we exit
        bat = os.path.join(os.environ.get("TEMP", "."), "sharby_cleanup.bat")

        with open(bat, "w") as f:
            f.write(f'@echo off\n')
            f.write(f'timeout /t 3 /nobreak >nul\n')
            f.write(f'rmdir /s /q "{install_dir}"\n')
            f.write(f'del /f /q "%~f0"\n')

        subprocess.Popen(
            f'cmd /c "{bat}"',
            shell=True,
            creationflags=subprocess.CREATE_NO_WINDOW
        )

        return True, "Sharby has been uninstalled"

    except Exception as e:
        logger.exception("Uninstall failed")
        return False, f"Uninstall failed: {e}"
