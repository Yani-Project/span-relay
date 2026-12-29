# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all

datas = [
    ('codex_model_manager/static', 'codex_model_manager/static'),
    ('codex_model_manager/workbuddy_bridge', 'codex_model_manager/workbuddy_bridge'),
]
binaries = []
hiddenimports = ['webview.platforms.cocoa']
tmp_ret = collect_all('webview')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]


a = Analysis(
    ['span_relay_mac.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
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
    [],
    exclude_binaries=True,
    name='Span Relay',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['packaging/SpanRelay.icns'],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='Span Relay',
)
app = BUNDLE(
    coll,
    name='Span Relay.app',
    icon='packaging/SpanRelay.icns',
    bundle_identifier='com.spanrelay.desktop',
    info_plist={
        'CFBundleShortVersionString': '0.17.10',
        'CFBundleVersion': '0.17.10',
        'LSMinimumSystemVersion': '11.0',
        'LSApplicationCategoryType': 'public.app-category.developer-tools',
        'NSPrincipalClass': 'NSApplication',
        'NSHighResolutionCapable': True,
        'CFBundleDevelopmentRegion': 'zh_CN',
    },
)
