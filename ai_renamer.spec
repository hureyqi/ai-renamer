# -*- mode: python ; coding: utf-8 -*-
"""AI-Renamer 便携版打包配置(PyInstaller spec)。

方案:
  - onefile=False(onedir 单文件夹):exe 精简、ffmpeg 作为资源放 _internal,启动快、绿色便携
  - console=False(--noconsole):隐藏后台 CMD 窗口
  - datas: 将项目根 ffmpeg/ 目录(含 ffmpeg.exe / ffprobe.exe)打入包内,
    运行时经 resource.get_resource_path('ffmpeg','ffmpeg.exe') 定位,不依赖系统 ffmpeg。
"""
import sys
from PyInstaller.utils.hooks import collect_data_files, collect_submodules


block_cipher = None

datas = []
binaries = []

# 将本地 ffmpeg/ 目录(ffmpeg.exe + ffprobe.exe)作为数据打入包,放到 'ffmpeg' 子路径
datas += [('ffmpeg', 'ffmpeg')]

hiddenimports = []
hiddenimports += collect_submodules('ui')
hiddenimports += collect_submodules('core')


a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter', 'matplotlib', 'pandas', 'numpy', 'PIL'],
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
    exclude_binaries=True,          # onedir 模式
    name='AI-Renamer',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,                      # 不启用 upx,避免杀软误报
    console=False,                  # --noconsole: 隐藏后台黑色窗口
    icon=[],                        # 无自定义图标,使用 PyInstaller 默认
    version='AI-Renamer-version.txt',   # 程序元信息,降低杀软误报
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='AI-Renamer',
)