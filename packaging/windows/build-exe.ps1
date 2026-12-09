# Сборка DockWatch для Windows: папка dist\DockWatch\ с DockWatch.exe (+ архив DockWatch-windows.zip).
# Папка, а не один exe: однофайловый exe при каждом запуске распаковывает ~50 МБ во временную папку (и антивирус их
# проверяет) — запуск занимал много секунд. powershell -File packaging/windows/build-exe.ps1
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..\..")
python -m pip install --upgrade pip pyside6 pyinstaller pillow | Out-Null
python -c "import os; os.environ['QT_QPA_PLATFORM']='offscreen'; from PySide6.QtGui import QGuiApplication, QImage, QPainter; from PySide6.QtSvg import QSvgRenderer; from PySide6.QtCore import Qt; app=QGuiApplication([]); r=QSvgRenderer('data/dockwatch.svg'); i=QImage(256,256,QImage.Format_ARGB32); i.fill(Qt.transparent); p=QPainter(i); r.render(p); p.end(); i.save('dockwatch-256.png')"
python -c "from PIL import Image; Image.open('dockwatch-256.png').save('dockwatch.ico', sizes=[(16,16),(32,32),(48,48),(64,64),(128,128),(256,256)])"
$excl = "PySide6.QtWebEngineCore","PySide6.QtWebEngineWidgets","PySide6.QtQml","PySide6.QtQuick","PySide6.Qt3DCore","PySide6.QtMultimedia","PySide6.QtCharts","PySide6.QtDataVisualization","PySide6.QtPdf","PySide6.QtSql","PySide6.QtTest","PySide6.QtBluetooth","PySide6.QtPositioning","PySide6.QtSensors","PySide6.QtSerialPort","PySide6.QtDesigner","PySide6.QtHelp","PySide6.QtOpenGL","tkinter","unittest"
$args_ = @("--noconfirm", "--onedir", "--windowed", "--name", "DockWatch", "--icon", "dockwatch.ico",
           "--add-data", "profiles;profiles", "--add-data", "data;data", "--add-data", "CHANGELOG.md;.")
foreach ($m in $excl) { $args_ += @("--exclude-module", $m) }
pyinstaller @args_ dockwatch.py
Compress-Archive -Path dist\DockWatch -DestinationPath DockWatch-windows.zip -Force
Write-Host "dist\DockWatch\DockWatch.exe, DockWatch-windows.zip"
