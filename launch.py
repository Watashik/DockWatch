#!/usr/bin/env python3
"""Точка входа DockWatch. Программа грузится через import, а не запуском dockwatch.py напрямую: Python тогда берёт
готовый байткод из __pycache__ (не разбирает 9600 строк при каждом старте), и после запуска в памяти не остаются
~35 МБ от разбора главного файла — процесс в трее занимает почти вдвое меньше."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import dockwatch  # noqa: E402

dockwatch.main()
