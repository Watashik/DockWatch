# Сборка DockWatch.exe (один файл, без установки Python у пользователя): powershell -File packaging/windows/build-exe.ps1
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..\..")
python -m pip install --upgrade pip pyside6 pyinstaller pillow | Out-Null
# иконка .ico из svg
python -c "import os; os.environ['QT_QPA_PLATFORM']='offscreen'; from PySide6.QtGui import QGuiApplication, QImage, QPainter; from PySide6.QtSvg import QSvgRenderer; from PySide6.QtCore import Qt; app=QGuiApplication([]); r=QSvgRenderer('data/dockwatch.svg'); i=QImage(256,256,QImage.Format_ARGB32); i.fill(Qt.transparent); p=QPainter(i); r.render(p); p.end(); i.save('dockwatch-256.png')"
python -c "from PIL import Image; Image.open('dockwatch-256.png').save('dockwatch.ico', sizes=[(16,16),(32,32),(48,48),(64,64),(128,128),(256,256)])"
pyinstaller --noconfirm --onefile --windowed --name DockWatch --icon dockwatch.ico `
  --add-data "profiles;profiles" --add-data "data;data" dockwatch.py
Write-Host "dist\DockWatch.exe"
