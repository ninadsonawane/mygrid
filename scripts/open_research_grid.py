"""Run this file in VeraGrid's Scripting tab, where `app` is provided.

Choose a prepared .veragrid file in the file dialog. The comparison lives at
http://127.0.0.1:8000/research.
"""
from PySide6.QtWidgets import QFileDialog

path, _ = QFileDialog.getOpenFileName(app, 'Open mygrid research network', '', 'VeraGrid (*.veragrid)')
if path:
    app.open_file_now(path)
