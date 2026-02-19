"""
Sharby Build Script
===================
Builds a production-ready Windows executable and (optionally) an installer.

Usage:
    python build.py            Build .exe only (dist/Sharby/)
    python build.py --installer  Build .exe + Inno Setup installer
    python build.py --clean      Remove build artifacts first
"""

import subprocess
import shutil
import sys
import os

ROOT = os.path.dirname(os.path.abspath(__file__))
DIST = os.path.join(ROOT, "dist")
BUILD = os.path.join(ROOT, "build")
INSTALLER_OUT = os.path.join(ROOT, "installer_output")


def clean():
    """Remove previous build artifacts."""
    for d in [DIST, BUILD, INSTALLER_OUT]:
        if os.path.isdir(d):
            print(f"  Removing {d}")
            shutil.rmtree(d)
    for f in ["file_version_info.txt"]:
        p = os.path.join(ROOT, f)
        if os.path.isfile(p):
            os.remove(p)
    print("  Clean done.\n")


def generate_version_info():
    """Write file_version_info.txt for PyInstaller."""
    print("[1/4] Generating version info...")
    subprocess.check_call(
        [sys.executable, os.path.join(ROOT, "version_info.py")],
        cwd=ROOT,
    )


def build_frontend():
    """Build the React frontend with Vite."""
    print("[2/4] Building React frontend...")
    frontend_dir = os.path.join(ROOT, "frontend")
    if not os.path.isdir(frontend_dir):
        print("  *** frontend/ directory not found! ***")
        sys.exit(1)

    # Check if node_modules exists
    if not os.path.isdir(os.path.join(frontend_dir, "node_modules")):
        print("  Installing npm dependencies...")
        subprocess.check_call(["npm", "install"], cwd=frontend_dir, shell=True)

    result = subprocess.run(["npm", "run", "build"], cwd=frontend_dir, shell=True)
    if result.returncode != 0:
        print("  *** React build failed! ***")
        sys.exit(1)

    dist_index = os.path.join(frontend_dir, "dist", "index.html")
    if os.path.isfile(dist_index):
        print("  React frontend built successfully.")
    else:
        print(f"  *** Expected {dist_index} not found! ***")
        sys.exit(1)


def build_exe():
    """Run PyInstaller to produce dist/Sharby/."""
    print("[3/4] Building executable with PyInstaller...")
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm",
        "--clean",
        os.path.join(ROOT, "sharby.spec"),
    ]
    result = subprocess.run(cmd, cwd=ROOT)
    if result.returncode != 0:
        print("\n*** PyInstaller failed! ***")
        sys.exit(1)

    exe_path = os.path.join(DIST, "Sharby", "Sharby.exe")
    if os.path.isfile(exe_path):
        size_mb = os.path.getsize(exe_path) / (1024 * 1024)
        print(f"\n  Sharby.exe built: {exe_path} ({size_mb:.1f} MB)")
    else:
        print(f"\n*** Expected {exe_path} not found! ***")
        sys.exit(1)


def build_installer():
    """Run Inno Setup to produce SharbySetup.exe."""
    print("[4/4] Building installer with Inno Setup...")

    # Try standard Inno Setup install locations
    iscc_candidates = [
        r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
        r"C:\Program Files\Inno Setup 6\ISCC.exe",
        r"C:\Program Files (x86)\Inno Setup 5\ISCC.exe",
    ]

    iscc = None
    for path in iscc_candidates:
        if os.path.isfile(path):
            iscc = path
            break

    # Also check PATH
    if iscc is None:
        iscc = shutil.which("ISCC") or shutil.which("iscc")

    if iscc is None:
        print("\n  Inno Setup not found. Skipping installer creation.")
        print("  Install Inno Setup 6 from: https://jrsoftware.org/isdl.php")
        print(f"\n  You can still distribute the folder: {os.path.join(DIST, 'Sharby')}")
        print("  Or run ISCC.exe installer.iss manually after installing Inno Setup.")
        return False

    iss_path = os.path.join(ROOT, "installer.iss")
    result = subprocess.run([iscc, iss_path], cwd=ROOT)
    if result.returncode != 0:
        print("\n*** Inno Setup compilation failed! ***")
        return False

    setup_exe = os.path.join(INSTALLER_OUT, "SharbySetup.exe")
    if os.path.isfile(setup_exe):
        size_mb = os.path.getsize(setup_exe) / (1024 * 1024)
        print(f"\n  Installer built: {setup_exe} ({size_mb:.1f} MB)")
    return True


def main():
    args = sys.argv[1:]

    print("=" * 50)
    print("  Sharby Production Build")
    print("=" * 50)
    print()

    if "--clean" in args:
        clean()

    generate_version_info()
    build_frontend()
    build_exe()

    if "--installer" in args:
        build_installer()
    else:
        print("\n  Tip: Run 'python build.py --installer' to also create")
        print("  a Windows installer (requires Inno Setup 6).")

    print()
    print("=" * 50)
    print("  Build complete!")
    print(f"  Portable: {os.path.join(DIST, 'Sharby', 'Sharby.exe')}")
    if "--installer" in args:
        print(f"  Installer: {os.path.join(INSTALLER_OUT, 'SharbySetup.exe')}")
    print("=" * 50)


if __name__ == "__main__":
    main()
