# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller spec file for Sharby.

Builds a single-folder distribution (--onedir) which starts faster
than --onefile and is easier to debug.  The Inno Setup script then
wraps it into a proper installer.
"""

import os, sys, dis
from PyInstaller.utils.hooks import collect_all

block_cipher = None
ROOT = os.path.dirname(os.path.abspath(SPEC))

# ── Fix Python 3.10 bytecode scanning crash ────────────────────────
# Python 3.10's dis._get_const_info raises IndexError on bytecode
# produced by some packages (pythonnet, clr_loader, bottle).
# Patch the low-level _get_const_info to handle out-of-bounds gracefully.
_orig_get_const_info = dis._get_const_info

def _safe_get_const_info(const_index, const_list):
    try:
        return _orig_get_const_info(const_index, const_list)
    except (IndexError, KeyError):
        return const_index, repr(const_index)

dis._get_const_info = _safe_get_const_info

# ── Collect webview and all its dependencies ───────────────────────
wv_datas, wv_bins, wv_hidden = collect_all('webview')
pn_datas, pn_bins, pn_hidden = collect_all('pythonnet')
cl_datas, cl_bins, cl_hidden = collect_all('clr_loader')

a = Analysis(
    [os.path.join(ROOT, 'main.py')],
    pathex=[ROOT],
    binaries=wv_bins + pn_bins + cl_bins,
    datas=[
        (os.path.join(ROOT, 'sharby.ico'), '.'),
        (os.path.join(ROOT, 'frontend', 'dist'), 'frontend'),
    ] + wv_datas + pn_datas + cl_datas,
    hiddenimports=[
        # ── Sharby's own modules ──
        'controller',
        'protocol',
        'input_handler',
        'screen',
        'clipboard',
        'gui_react',
        'self_installer',
        # ── webview deps (collect_all finds most, but ensure these) ──
        'bottle',
        'proxy_tools',
        'cffi',
        '_cffi_backend',
        'clr_loader',
        'pythonnet',
    ] + wv_hidden + pn_hidden + cl_hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # Strip unnecessary stdlib / third-party modules
        'unittest', 'test', 'xmlrpc', 'pydoc', 'doctest',
        'ftplib', 'imaplib', 'smtplib', 'nntplib', 'poplib',
        'mailbox',
        'tkinter', 'tkinter.test', 'tkinter.tix',
        'PIL',
        'numpy', 'pandas', 'matplotlib',
        '_pytest', 'pytest',
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='Sharby',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,          # No console window
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=os.path.join(ROOT, 'sharby.ico'),
    version=os.path.join(ROOT, 'file_version_info.txt'),
    uac_admin=True,         # Request admin for input hooks
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='Sharby',
)
