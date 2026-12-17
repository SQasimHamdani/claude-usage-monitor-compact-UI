# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller spec file for Usage Monitor for Claude on macOS.

Build (on a Mac):
  pyinstaller usage_monitor_for_claude_macos.spec
"""

import os
import re

with open(os.path.join(SPECPATH, 'usage_monitor_for_claude', '__init__.py'), encoding='utf-8') as source:
    VERSION = re.search(r"__version__ = '([^']+)'", source.read()).group(1)

a = Analysis(
    ['usage_monitor_for_claude/__main__.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('locale/*.json', 'locale'),
        ('usage_monitor_for_claude/popup/popup.html', 'usage_monitor_for_claude/popup'),
        ('usage_monitor_for_claude/popup/popup.css', 'usage_monitor_for_claude/popup'),
        ('usage_monitor_for_claude/popup/popup.js', 'usage_monitor_for_claude/popup'),
    ],
    hiddenimports=[
        'usage_monitor_for_claude.platforms.macos',
        'usage_monitor_for_claude.platforms.instance_linux',
        'usage_monitor_for_claude.platforms.popup_macos',
        'usage_monitor_for_claude.platforms.accounts_linux',
        'usage_monitor_for_claude.platforms.channel_linux',
        'pystray._darwin',
        'webview',
        'webview.platforms.cocoa',
        'Quartz',
        'bottle',
    ],
    excludes=[
        'usage_monitor_for_claude.platforms.win32',
        'usage_monitor_for_claude.platforms.instance_win32',
        'usage_monitor_for_claude.platforms.popup_win32',
        'usage_monitor_for_claude.platforms.accounts_win32',
        'usage_monitor_for_claude.platforms.channel_win32',
        'gi', 'unittest', 'test', 'tkinter', '_tkinter',
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='UsageMonitorForClaude',
    console=False,
    upx=False,
    target_arch=None,  # the architecture of the building Mac
)

collected = COLLECT(exe, a.binaries, a.datas, name='UsageMonitorForClaude', upx=False)

app = BUNDLE(
    collected,
    name='UsageMonitorForClaude.app',
    icon='usage_monitor_for_claude.ico',
    bundle_identifier='com.sqasimhamdani.usage-monitor-for-claude',
    version=VERSION,
    info_plist={
        # Menu bar app without a Dock icon.
        'LSUIElement': True,
        'NSHighResolutionCapable': True,
    },
)
