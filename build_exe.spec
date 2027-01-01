# -*- mode: python ; coding: utf-8 -*-

block_cipher = None

added_files = [
    ('icon.ico', '.'),
    ('resources', 'resources'),
    # Run by third_party/denoise/python, so they must be real files.
    ('core/mic_cleaner_process.py', 'core'),
    ('core/phone_cleaner_process.py', 'core'),
    # Qt Quick UI (loaded from gui/qt/qml next to gui/qt/app.py).
    ('gui/qt/qml', 'gui/qt/qml'),
    # LGPLv3 (and the GPLv3 it refers to) for the bundled Qt / PySide6 libraries.
    ('licenses', 'licenses'),
]

# Ensure external dependencies that might have hidden imports are included
hidden_imports = [
    'pytchat',
    'TikTokLive',
    'edge_tts',
    'deep_translator',
    'pygame',
    'gtts',
    'psutil',
    # Qt Quick UI (default) ...
    'PySide6.QtCore',
    'PySide6.QtGui',
    'PySide6.QtWidgets',
    'PySide6.QtQml',
    'PySide6.QtQuick',
    'PySide6.QtQuickControls2',
    # ... and the CustomTkinter UI kept as a rollback (--legacy-ui).
    'customtkinter',
    'pystray',
    'PIL'
]

# PySide6 ships every Qt module. Only Core/Gui/Widgets (tray menu), Qml,
# Quick (which also needs QtOpenGL), QuickControls2 (Basic style), Layouts,
# Shapes and Dialogs are used;
# everything below is left out of the build (WebEngine alone is ~190 MB).
qt_excludes = [
    'PySide6.' + name for name in (
        'Qt3DAnimation', 'Qt3DCore', 'Qt3DExtras', 'Qt3DInput', 'Qt3DLogic', 'Qt3DRender', 'QtAxContainer',
        'QtBluetooth', 'QtCharts', 'QtConcurrent', 'QtDBus', 'QtDataVisualization', 'QtDesigner', 'QtGraphs',
        'QtGraphsWidgets', 'QtHelp', 'QtHttpServer', 'QtLocation', 'QtMultimedia', 'QtMultimediaWidgets',
        'QtNetworkAuth', 'QtNfc', 'QtOpenGLWidgets', 'QtPdf', 'QtPdfWidgets', 'QtPositioning',
        'QtPrintSupport', 'QtQuick3D', 'QtQuickTest', 'QtQuickWidgets', 'QtRemoteObjects', 'QtScxml',
        'QtSensors', 'QtSerialBus', 'QtSerialPort', 'QtSpatialAudio', 'QtSql', 'QtStateMachine', 'QtSvg',
        'QtSvgWidgets', 'QtTest', 'QtTextToSpeech', 'QtUiTools', 'QtWebChannel', 'QtWebEngineCore',
        'QtWebEngineQuick', 'QtWebEngineWidgets', 'QtWebSockets', 'QtWebView', 'QtXml',
    )
]

# QML modules / DLL name fragments that are not used by gui/qt/qml.
_unused_qt = (
    'qt3d', 'qt63d', 'quick3d', 'webengine', 'webview', 'webchannel', 'websockets', 'charts', 'datavisualization',
    'graphs', 'location', 'positioning', 'multimedia', 'spatialaudio', 'sensors', 'scxml', 'statemachine',
    'remoteobjects', 'virtualkeyboard', 'texttospeech', 'qt5compat', 'pdf', 'quicktest', 'qt6test', 'qttest',
    'designer', 'help', 'httpserver', 'bluetooth', 'nfc', 'serialbus', 'serialport', 'sql', 'quicktimeline',
    'quickparticles', 'particles', 'labs', 'avcodec', 'avformat', 'avutil', 'swresample', 'swscale',
    'opengl32sw', 'qmlcompiler', 'shadertools', 'quickvectorimage', 'quickeffects',
    'controls2material', 'controls2universal', 'controls2imagine', 'controls2fusion', 'controls2fluentwinui3',
    'controls/material', 'controls/universal', 'controls/imagine', 'controls/fusion', 'controls/fluentwinui3',
    'controls/ios', 'controls/macos', 'qtquick/scene3d', 'qtquick/scene2d', 'qtquick/timeline',
    'qtquick/particles', 'qtquick/effects', 'qtquick/vectorimage', 'qtquick/nativestyle', 'qtquick/pdf',
)


def _keep_qt(entry):
    dest = entry[0].replace('\\', '/').lower()
    if 'pyside6' not in dest:
        return True
    return not any(part in dest for part in _unused_qt)


a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[],
    datas=added_files,
    hiddenimports=hidden_imports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=qt_excludes,
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
a.binaries = [entry for entry in a.binaries if _keep_qt(entry)]
a.datas = [entry for entry in a.datas if _keep_qt(entry)]

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='StreamerSuite',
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
    version='version_info.txt',
    codesign_identity=None,
    entitlements_file=None,
    # Start as a normal user; the app asks for admin rights only when a
    # feature needs them (core/elevation.py).
    uac_admin=False,
    icon='icon.ico',
    contents_directory='parts',
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='StreamerSuite',
)
