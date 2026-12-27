# -*- mode: python ; coding: utf-8 -*-
# Single-file windowed Strictor.exe: desktop UI + embedded installer/uninstaller + background agent.
# The neutral-named watchdog (RuntimeHost.exe) must be built first with runtimehost.spec;
# it is bundled as a data file and extracted next to Strictor.exe at runtime.

a = Analysis(
    ['strictor_entry.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('assets', 'assets'),
        ('strictor/gui/web', 'strictor/gui/web'),
        ('build/watchdog/RuntimeHost.exe', 'runtimehost'),
    ],
    hiddenimports=['webview', 'pystray', 'PIL', 'tkinter', 'psutil', 'strictor.media_win', 'comtypes', 'comtypes.client', 'pycaw', 'pycaw.utils', 'pycaw.api.endpointvolume', 'pycaw.api.audiopolicy', 'pycaw.constants'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='Strictor',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='strictor/gui/web/img/icon.ico',
)
