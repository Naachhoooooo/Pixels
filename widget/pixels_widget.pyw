#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project Pixels — Desktop Widget (Integrated)

Windows 11 Graphite Studio widget integrating:
- Live Organize Queue count (D:\\RClone - Active\\Personal\\Organize)
- Live Open Anomalies count (reports\\Anomaly Report - Findings.csv)
- Background execution of engine/run.py and replicator/run.py (--local-sync --apply --fast)
- Windows Taskbar icon progress bar (ITaskbarList3) + native tray notifications
- Quick launch for Sorting.cmd, Anomaly Report - Dashboard.html, and reports\\
"""

import ctypes
import csv
import os
import re
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QObject, QPoint, QProcess, QProcessEnvironment, QRect, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QMenu,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

WIDGET_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = WIDGET_DIR.parent
ENGINE_SCRIPT = PROJECT_ROOT / "engine" / "run.py"
REPLICATOR_SCRIPT = PROJECT_ROOT / "replicator" / "run.py"
SORTING_CMD = PROJECT_ROOT / "Sorting.cmd"
WORKFLOW_CMD = PROJECT_ROOT / "Workflow.cmd"
REPORTS_DIR = PROJECT_ROOT / "reports"
ANOMALY_CSV = REPORTS_DIR / "Anomaly Report - Findings.csv"
DASHBOARD_HTML = REPORTS_DIR / "Anomaly Report - Dashboard.html"
ORGANIZE_DIR = Path(r"D:\RClone - Active\Personal\Organize")
LOGO_PNG = PROJECT_ROOT / "logo" / "white background removed.png"
ICON_PATH = WIDGET_DIR / "pixels_widget.ico"

APP_USER_MODEL_ID = "ProjectPixels.Widget.App"


def _set_windows_app_id(app_id: str = APP_USER_MODEL_ID) -> None:
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
        except Exception:
            pass


def _build_pixels_icon(size: int = 64) -> QIcon:
    """Build crisp transparent multi-size widget icon from the white pixel 'p' monogram."""
    if LOGO_PNG.is_file():
        try:
            from PIL import Image

            with Image.open(LOGO_PNG) as im:
                im = im.convert("RGBA")
                bbox = im.getbbox()
                if bbox:
                    im = im.crop(bbox)
                p_w = max(1, int(round(im.width * (62.0 / 313.0))))
                p_glyph = im.crop((0, 0, p_w, im.height))
                p_bbox = p_glyph.getbbox()
                if p_bbox:
                    p_glyph = p_glyph.crop(p_bbox)
                side = max(p_glyph.width, p_glyph.height)
                pad = max(2, int(side * 0.08))
                canvas_size = side + pad * 2
                square = Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
                offset = ((canvas_size - p_glyph.width) // 2, (canvas_size - p_glyph.height) // 2)
                square.paste(p_glyph, offset, p_glyph)
                square.save(
                    ICON_PATH,
                    format="ICO",
                    sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
                )
            return QIcon(str(ICON_PATH))
        except Exception:
            pass

    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    p = QPainter(pixmap)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    path = QPainterPath()
    path.addRoundedRect(2, 2, size - 4, size - 4, size * 0.22, size * 0.22)
    p.fillPath(path, QColor("#1C1C1F"))

    p.setPen(QPen(QColor("#3F3F46"), 2))
    p.drawPath(path)

    p.setPen(QPen(QColor("#F4F4F5"), max(2, size // 16)))
    p.setFont(QFont("Segoe UI", int(size * 0.44), QFont.Weight.Bold))
    p.drawText(QRect(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, "P")
    p.end()

    if not ICON_PATH.exists():
        try:
            pixmap.save(str(ICON_PATH), "ICO")
        except Exception:
            pass

    return QIcon(pixmap)


# ── Windows Taskbar Progress (ITaskbarList3 via ctypes) ──────────────────
class _TaskbarProgress:
    TBPF_NOPROGRESS = 0x0
    TBPF_INDETERMINATE = 0x1
    TBPF_NORMAL = 0x2
    TBPF_ERROR = 0x4
    TBPF_PAUSED = 0x8

    def __init__(self, hwnd: int) -> None:
        self._hwnd = hwnd
        self._ptr = None
        self._vtbl = None
        if sys.platform != "win32" or not hwnd:
            return
        try:
            ole32 = ctypes.windll.ole32
            ole32.CoInitialize(None)

            class GUID(ctypes.Structure):
                _fields_ = [
                    ("Data1", ctypes.c_uint32),
                    ("Data2", ctypes.c_uint16),
                    ("Data3", ctypes.c_uint16),
                    ("Data4", ctypes.c_ubyte * 8),
                ]

            clsid = GUID(0x56FDF344, 0xFD6D, 0x11D0, (0x95, 0x8A, 0x00, 0x60, 0x97, 0xC9, 0xA0, 0x90))
            iid = GUID(0xEA1AFB91, 0x9E28, 0x4B86, (0x90, 0xE9, 0x9E, 0x9F, 0x8A, 0x5E, 0xEF, 0xAF))
            ptr = ctypes.c_void_p()
            hr = ole32.CoCreateInstance(
                ctypes.byref(clsid), None, 1 | 4, ctypes.byref(iid), ctypes.byref(ptr)
            )
            if hr == 0 and ptr.value:
                self._ptr = ptr
                vtbl_ptr = ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
                self._vtbl = vtbl_ptr
                # HrInit is index 3
                hr_init = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p)(vtbl_ptr[3])
                hr_init(ptr)
        except Exception:
            self._ptr = None

    def set_progress(self, completed: int, total: int = 100) -> None:
        if not self._ptr or not self._vtbl:
            return
        try:
            fn = ctypes.WINFUNCTYPE(
                ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint64, ctypes.c_uint64
            )(self._vtbl[9])
            fn(self._ptr, ctypes.c_void_p(self._hwnd), completed, total)
        except Exception:
            pass

    def set_state(self, state: int) -> None:
        if not self._ptr or not self._vtbl:
            return
        try:
            fn = ctypes.WINFUNCTYPE(
                ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int
            )(self._vtbl[10])
            fn(self._ptr, ctypes.c_void_p(self._hwnd), state)
        except Exception:
            pass


# ── Background Counter Worker ────────────────────────────────────────────
class _MetricsWorker(QObject):
    finished = Signal(int, int)  # organize_count, anomaly_count

    def run(self) -> None:
        org_count = self._count_organize_files()
        anom_count = self._count_anomalies()
        self.finished.emit(org_count, anom_count)

    @staticmethod
    def _count_organize_files() -> int:
        if not ORGANIZE_DIR.is_dir():
            return 0
        total = 0
        stack = [str(ORGANIZE_DIR)]
        while stack:
            curr = stack.pop()
            try:
                with os.scandir(curr) as it:
                    for entry in it:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(entry.path)
                        elif entry.is_file(follow_symlinks=False):
                            if not entry.name.startswith(".") and entry.name.lower() != "thumbs.db":
                                total += 1
            except OSError:
                continue
        return total

    @staticmethod
    def _count_anomalies() -> int:
        csv_path = ANOMALY_CSV
        if not csv_path.is_file():
            for legacy in ("Anomaly Report.csv", "anomaly report.csv"):
                cand = REPORTS_DIR / legacy
                if cand.is_file():
                    csv_path = cand
                    break
        if not csv_path.is_file():
            return 0
        try:
            with open(csv_path, "r", encoding="utf-8", errors="replace", newline="") as f:
                reader = csv.reader(f)
                next(reader, None)  # skip header
                return sum(1 for row in reader if row)
        except OSError:
            return 0


class PixelsWidget(QWidget):
    def __init__(self, app_icon: QIcon) -> None:
        super().__init__()
        self._app_icon = app_icon
        self._drag_offset: QPoint | None = None
        self._active_mode = ""
        self._last_error_line = ""
        self._organize_count = 0
        self._anomaly_count = 0
        self._metrics_thread: QThread | None = None
        self._taskbar: _TaskbarProgress | None = None

        self._proc = QProcess(self)
        self._proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self._proc.readyReadStandardOutput.connect(self._on_proc_output)
        self._proc.finished.connect(self._on_proc_finished)

        self._refresh_timer = QTimer(self)
        self._refresh_timer.timeout.connect(self.refresh_metrics)
        self._refresh_timer.start(30_000)

        self._setup_window()
        self._build_ui()
        self._setup_tray()
        self._position_near_taskbar()
        self.refresh_metrics()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._taskbar is None:
            self._taskbar = _TaskbarProgress(int(self.winId()))

    def _setup_window(self) -> None:
        self.setWindowTitle("Project Pixels")
        self.setWindowIcon(self._app_icon)
        self.setFixedWidth(388)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Window
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 14, 14, 14)

        shell = QFrame()
        shell.setObjectName("Shell")
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(28)
        shadow.setOffset(0, 8)
        shadow.setColor(QColor(0, 0, 0, 170))
        shell.setGraphicsEffect(shadow)

        root = QVBoxLayout(shell)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        body = QVBoxLayout()
        body.setContentsMargins(20, 16, 20, 16)
        body.setSpacing(16)

        # 1. Minimal Header
        header = QHBoxLayout()
        header.setSpacing(8)

        self._status_dot = QLabel("●")
        self._status_dot.setObjectName("DotIdle")

        title = QLabel("Project Pixels")
        title.setObjectName("Title")

        self._state_text = QLabel("Ready")
        self._state_text.setObjectName("StateText")

        btn_refresh = QPushButton("↻")
        btn_refresh.setObjectName("WinBtn")
        btn_refresh.setFixedSize(26, 24)
        btn_refresh.setToolTip("Refresh counters")
        btn_refresh.clicked.connect(self.refresh_metrics)

        btn_min = QPushButton("—")
        btn_min.setObjectName("WinBtn")
        btn_min.setFixedSize(26, 24)
        btn_min.setToolTip("Minimize to taskbar")
        btn_min.clicked.connect(self.showMinimized)

        btn_hide = QPushButton("×")
        btn_hide.setObjectName("WinBtnClose")
        btn_hide.setFixedSize(26, 24)
        btn_hide.setToolTip("Hide to system tray")
        btn_hide.clicked.connect(self.hide)

        header.addWidget(self._status_dot)
        header.addWidget(title)
        header.addWidget(self._state_text)
        header.addStretch(1)
        header.addWidget(btn_refresh)
        header.addWidget(btn_min)
        header.addWidget(btn_hide)
        body.addLayout(header)

        # 2. Split Metric Strip
        metrics_strip = QFrame()
        metrics_strip.setObjectName("MetricsStrip")
        m_layout = QHBoxLayout(metrics_strip)
        m_layout.setContentsMargins(14, 12, 14, 12)
        m_layout.setSpacing(14)

        left_col, self._org_val_lbl = self._make_metric_col("Organize Queue", "—", "files left", "#F4F4F5")
        v_div = QFrame()
        v_div.setObjectName("VDivider")
        v_div.setFixedWidth(1)
        right_col, self._anom_val_lbl = self._make_metric_col("Open Anomalies", "—", "to triage", "#FB923C")

        m_layout.addLayout(left_col, 1)
        m_layout.addWidget(v_div)
        m_layout.addLayout(right_col, 1)
        body.addWidget(metrics_strip)

        # 3. Action Buttons
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)

        self._btn_engine = QPushButton("▶  Run Engine")
        self._btn_engine.setObjectName("PrimaryBtn")
        self._btn_engine.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_engine.clicked.connect(self.run_engine)

        self._btn_replicator = QPushButton("⇄  Run Replicator")
        self._btn_replicator.setObjectName("SecondaryBtn")
        self._btn_replicator.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_replicator.clicked.connect(self.run_replicator)

        self._btn_stop = QPushButton("■")
        self._btn_stop.setObjectName("StopBtn")
        self._btn_stop.setFixedSize(36, 36)
        self._btn_stop.setToolTip("Stop current run")
        self._btn_stop.setEnabled(False)
        self._btn_stop.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_stop.clicked.connect(self.stop_active_process)

        btn_row.addWidget(self._btn_engine, 1)
        btn_row.addWidget(self._btn_replicator, 1)
        btn_row.addWidget(self._btn_stop)
        body.addLayout(btn_row)

        # 4. Borderless Progress Track
        prog_col = QVBoxLayout()
        prog_col.setSpacing(6)

        prog_top = QHBoxLayout()
        self._stage_label = QLabel("Idle")
        self._stage_label.setObjectName("StageText")
        self._stage_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self._pct_label = QLabel("0%")
        self._pct_label.setObjectName("PctText")
        prog_top.addWidget(self._stage_label)
        prog_top.addWidget(self._pct_label)

        self._progress_bar = QProgressBar()
        self._progress_bar.setRange(0, 100)
        self._progress_bar.setValue(0)
        self._progress_bar.setTextVisible(False)
        self._progress_bar.setFixedHeight(4)

        self._detail_label = QLabel("Ready • Engine & Replicator idle")
        self._detail_label.setObjectName("DetailText")

        prog_col.addLayout(prog_top)
        prog_col.addWidget(self._progress_bar)
        prog_col.addWidget(self._detail_label)
        body.addLayout(prog_col)

        root.addLayout(body)

        # 5. Edge-to-Edge Footer Bar
        footer = QFrame()
        footer.setObjectName("Footer")
        f_layout = QHBoxLayout(footer)
        f_layout.setContentsMargins(0, 0, 0, 0)
        f_layout.setSpacing(0)

        btn_sort = QPushButton("Sorting")
        btn_sort.setObjectName("FooterBtnLeft")
        btn_sort.setFixedHeight(38)
        btn_sort.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        btn_sort.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_sort.clicked.connect(self.launch_sorting)

        btn_workflow = QPushButton("Workflow")
        btn_workflow.setObjectName("FooterBtnMid")
        btn_workflow.setFixedHeight(38)
        btn_workflow.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        btn_workflow.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_workflow.clicked.connect(self.launch_workflow)

        btn_dash = QPushButton("Dashboard")
        btn_dash.setObjectName("FooterBtnMid")
        btn_dash.setFixedHeight(38)
        btn_dash.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        btn_dash.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_dash.clicked.connect(self.open_dashboard)

        btn_rep = QPushButton("Reports")
        btn_rep.setObjectName("FooterBtnRight")
        btn_rep.setFixedHeight(38)
        btn_rep.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        btn_rep.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_rep.clicked.connect(self.open_reports)

        f_layout.addWidget(btn_sort, 1)
        f_layout.addWidget(btn_workflow, 1)
        f_layout.addWidget(btn_dash, 1)
        f_layout.addWidget(btn_rep, 1)

        root.addWidget(footer)
        outer.addWidget(shell)

        self.setStyleSheet(
            """
            #Shell {
                background-color: #141416;
                border: 1px solid #2A2A2E;
                border-radius: 12px;
            }
            #DotIdle { color: #52525B; font-size: 10px; }
            #DotRunning { color: #34D399; font-size: 10px; }
            #DotDone { color: #10B981; font-size: 10px; }
            #DotError { color: #EF4444; font-size: 10px; }
            #Title {
                color: #F4F4F5;
                font-family: "Segoe UI";
                font-size: 13px;
                font-weight: 600;
            }
            #StateText {
                color: #71717A;
                font-family: "Segoe UI";
                font-size: 11px;
            }
            #WinBtn, #WinBtnClose {
                background: transparent;
                color: #71717A;
                border: none;
                border-radius: 5px;
                font-family: "Segoe UI";
                font-size: 13px;
            }
            #WinBtn:hover { background-color: #27272A; color: #F4F4F5; }
            #WinBtnClose:hover { background-color: #3F1D22; color: #FCA5A5; }
            #MetricsStrip {
                background-color: #1C1C1F;
                border: 1px solid #27272B;
                border-radius: 9px;
            }
            #VDivider { background-color: #27272B; }
            #MetricLabel {
                color: #A1A1AA;
                font-family: "Segoe UI";
                font-size: 11px;
            }
            #MetricSub {
                color: #63636B;
                font-family: "Segoe UI";
                font-size: 11px;
                padding-bottom: 2px;
            }
            #PrimaryBtn {
                background-color: #F4F4F5;
                color: #141416;
                border: none;
                border-radius: 8px;
                height: 36px;
                font-family: "Segoe UI";
                font-size: 12px;
                font-weight: 600;
            }
            #PrimaryBtn:hover { background-color: #FFFFFF; }
            #PrimaryBtn:disabled { background-color: #27272A; color: #52525B; }
            #SecondaryBtn {
                background-color: #222226;
                color: #E4E4E7;
                border: 1px solid #303036;
                border-radius: 8px;
                height: 36px;
                font-family: "Segoe UI";
                font-size: 12px;
                font-weight: 600;
            }
            #SecondaryBtn:hover { background-color: #2A2A2F; border-color: #3F3F46; }
            #SecondaryBtn:disabled { color: #52525B; border-color: #232327; }
            #StopBtn {
                background-color: #222226;
                color: #A1A1AA;
                border: 1px solid #303036;
                border-radius: 8px;
                font-size: 11px;
            }
            #StopBtn:hover { background-color: #3F1D22; color: #FCA5A5; border-color: #7F1D1D; }
            #StopBtn:disabled { background-color: #1A1A1D; color: #3F3F46; border-color: #232327; }
            #StageText {
                color: #E4E4E7;
                font-family: "Segoe UI";
                font-size: 11px;
                font-weight: 600;
            }
            #PctText {
                color: #A1A1AA;
                font-family: "Segoe UI";
                font-size: 11px;
                font-weight: 600;
            }
            #DetailText {
                color: #71717A;
                font-family: "Segoe UI";
                font-size: 10px;
            }
            QProgressBar {
                background-color: #27272A;
                border: none;
                border-radius: 2px;
            }
            QProgressBar::chunk {
                background-color: #34D399;
                border-radius: 2px;
            }
            #Footer {
                background-color: #18181B;
                border-top: 1px solid #26262A;
                border-bottom-left-radius: 12px;
                border-bottom-right-radius: 12px;
            }
            #FooterBtnLeft, #FooterBtnMid, #FooterBtnRight {
                background: transparent;
                color: #A1A1AA;
                border: none;
                border-radius: 0px;
                font-family: "Segoe UI";
                font-size: 11px;
                font-weight: 600;
            }
            #FooterBtnLeft {
                border-right: 1px solid #26262A;
                border-bottom-left-radius: 11px;
            }
            #FooterBtnMid {
                border-right: 1px solid #26262A;
            }
            #FooterBtnRight {
                border-bottom-right-radius: 11px;
            }
            #FooterBtnLeft:hover, #FooterBtnMid:hover, #FooterBtnRight:hover {
                background-color: #27272A;
                color: #F4F4F5;
            }
            """
        )

    def _make_metric_col(self, label: str, value: str, sub: str, accent: str) -> tuple[QVBoxLayout, QLabel]:
        col = QVBoxLayout()
        col.setSpacing(2)

        lbl = QLabel(label)
        lbl.setObjectName("MetricLabel")

        row = QHBoxLayout()
        row.setSpacing(6)
        val = QLabel(value)
        val.setStyleSheet(
            f'color: {accent}; font-family: "Segoe UI"; font-size: 22px; font-weight: 700;'
        )
        sub_lbl = QLabel(sub)
        sub_lbl.setObjectName("MetricSub")
        sub_lbl.setAlignment(Qt.AlignmentFlag.AlignBottom)

        row.addWidget(val)
        row.addWidget(sub_lbl)
        row.addStretch(1)

        col.addWidget(lbl)
        col.addLayout(row)
        return col, val

    def _set_status_dot(self, state_text: str, dot_obj_name: str) -> None:
        self._state_text.setText(state_text)
        self._status_dot.setObjectName(dot_obj_name)
        self._status_dot.style().unpolish(self._status_dot)
        self._status_dot.style().polish(self._status_dot)

    def _setup_tray(self) -> None:
        self._tray = QSystemTrayIcon(self._app_icon, self)
        self._tray.setToolTip("Project Pixels")
        self._tray.activated.connect(self._on_tray_activated)
        self._tray.messageClicked.connect(self.open_dashboard)

        menu = QMenu()
        act_toggle = QAction("Show / Hide Widget", self)
        act_toggle.triggered.connect(self._toggle_visibility)
        act_engine = QAction("Run Engine", self)
        act_engine.triggered.connect(self.run_engine)
        act_rep = QAction("Run Replicator", self)
        act_rep.triggered.connect(self.run_replicator)
        act_sort = QAction("Sorting", self)
        act_sort.triggered.connect(self.launch_sorting)
        act_workflow = QAction("Workflow", self)
        act_workflow.triggered.connect(self.launch_workflow)
        act_dash = QAction("Open Dashboard", self)
        act_dash.triggered.connect(self.open_dashboard)
        act_quit = QAction("Quit", self)
        act_quit.triggered.connect(self._quit_app)

        menu.addAction(act_toggle)
        menu.addSeparator()
        menu.addAction(act_engine)
        menu.addAction(act_rep)
        menu.addAction(act_sort)
        menu.addAction(act_workflow)
        menu.addAction(act_dash)
        menu.addSeparator()
        menu.addAction(act_quit)
        self._tray.setContextMenu(menu)
        self._tray.show()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self._toggle_visibility()

    def _toggle_visibility(self) -> None:
        if self.isVisible() and not self.isMinimized():
            self.hide()
        else:
            self.showNormal()
            self.activateWindow()

    def _position_near_taskbar(self) -> None:
        self.adjustSize()
        screen = QApplication.primaryScreen().availableGeometry()
        x = screen.right() - self.width() - 12
        y = screen.bottom() - self.height() - 12
        self.move(x, y)

    # ── Live Metrics ─────────────────────────────────────────────────────
    def refresh_metrics(self) -> None:
        if self._metrics_thread is not None and self._metrics_thread.isRunning():
            return
        thread = QThread(self)
        worker = _MetricsWorker()
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.finished.connect(self._on_metrics_ready)
        worker.finished.connect(thread.quit)
        worker.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        thread.finished.connect(self._clear_metrics_thread)
        self._metrics_thread = thread
        self._metrics_worker = worker
        thread.start()

    def _clear_metrics_thread(self) -> None:
        self._metrics_thread = None

    def _on_metrics_ready(self, org_count: int, anom_count: int) -> None:
        self._organize_count = org_count
        self._anomaly_count = anom_count
        self._org_val_lbl.setText(f"{org_count:,}")
        self._anom_val_lbl.setText(f"{anom_count:,}")
        self._tray.setToolTip(
            f"Project Pixels • {org_count:,} in Organize • {anom_count:,} anomalies"
        )

    # ── Pipeline Execution ───────────────────────────────────────────────
    def _python_exe(self) -> str:
        exe = Path(sys.executable)
        if exe.name.lower() == "pythonw.exe":
            py = exe.with_name("python.exe")
            if py.exists():
                return str(py)
        return str(exe)

    def _start_process(self, mode: str, working_dir: Path, args: list[str]) -> None:
        if self._proc.state() != QProcess.ProcessState.NotRunning:
            return
        self._active_mode = mode
        self._last_error_line = ""
        self._btn_engine.setEnabled(False)
        self._btn_replicator.setEnabled(False)
        self._btn_stop.setEnabled(True)
        self._set_status_dot(f"Running {mode}", "DotRunning")

        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONUNBUFFERED", "1")
        env.insert("PYTHONIOENCODING", "utf-8")
        self._proc.setProcessEnvironment(env)
        self._proc.setWorkingDirectory(str(working_dir))

        if mode == "Engine":
            self._progress_bar.setRange(0, 100)
            self._set_progress(5, "Starting Engine...", "Initializing pipeline...")
        else:
            self._progress_bar.setRange(0, 0)  # indeterminate until percentage seen
            self._pct_label.setText("...")
            self._stage_label.setText("Running Replicator...")
            self._detail_label.setText("python run.py --local-sync --apply --fast")
            if self._taskbar:
                self._taskbar.set_state(_TaskbarProgress.TBPF_INDETERMINATE)

        self._proc.start(self._python_exe(), ["-u", *args])

    def run_engine(self) -> None:
        self._start_process("Engine", ENGINE_SCRIPT.parent, [str(ENGINE_SCRIPT)])

    def run_replicator(self) -> None:
        rep_dir = str(REPLICATOR_SCRIPT.parent)
        cmd_text = "python run.py --local-sync --fast"
        ps_script = (
            f'$dir = "{rep_dir}"; '
            '$ws = New-Object -ComObject WScript.Shell; '
            'if (Get-Command wt.exe -ErrorAction SilentlyContinue) { '
            'Start-Process wt.exe -ArgumentList @("-w", "new", "--title", "Replicator", "-d", $dir, "powershell.exe", "-NoExit"); '
            '} else { '
            'Start-Process powershell.exe -WorkingDirectory $dir -ArgumentList @("-NoExit"); '
            '} '
            'Start-Sleep -Milliseconds 800; '
            f'$ws.SendKeys("{cmd_text}")'
        )
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-Command", ps_script],
            creationflags=creationflags,
        )
        self._detail_label.setText("Opened Replicator terminal (edit & press Enter)")

    def stop_active_process(self) -> None:
        if self._proc.state() == QProcess.ProcessState.NotRunning:
            return
        self._stage_label.setText(f"Stopping {self._active_mode}...")
        self._proc.terminate()
        QTimer.singleShot(2000, self._kill_if_still_running)

    def _kill_if_still_running(self) -> None:
        if self._proc.state() != QProcess.ProcessState.NotRunning:
            self._proc.kill()

    def _set_progress(self, pct: int, stage: str, detail: str | None = None) -> None:
        if self._progress_bar.maximum() == 0:
            self._progress_bar.setRange(0, 100)
        self._progress_bar.setValue(pct)
        self._pct_label.setText(f"{pct}%")
        self._stage_label.setText(stage)
        if detail is not None:
            self._detail_label.setText(detail[:78] + ("…" if len(detail) > 78 else ""))
        if self._taskbar:
            self._taskbar.set_state(_TaskbarProgress.TBPF_NORMAL)
            self._taskbar.set_progress(pct, 100)

    def _on_proc_output(self) -> None:
        raw = bytes(self._proc.readAllStandardOutput()).decode("utf-8", errors="replace")
        for line in raw.splitlines():
            clean = re.sub(r"\x1b\[[0-9;]*m", "", line).strip()
            if not clean:
                continue
            if any(k in clean.lower() for k in ("error", "traceback", "failed", "exception")):
                self._last_error_line = clean

            if self._active_mode == "Engine":
                self._parse_engine_line(clean)
            else:
                self._parse_replicator_line(clean)

    def _parse_engine_line(self, line: str) -> None:
        if "Step 1/4" in line:
            self._set_progress(10, "Step 1/4 • Media Metadata Extraction", line)
        elif "Extracted metadata across" in line:
            self._set_progress(25, "Step 1/4 • Metadata Extracted", line)
        elif "Step 2/4" in line:
            self._set_progress(35, "Step 2/4 • Anomaly Detection (E1–E7)", line)
        elif line.startswith("• E") or "anomalies – total:" in line or "anomalies - total:" in line:
            m = re.search(r"E(\d)", line)
            pct = 38 + (int(m.group(1)) * 4) if m else self._progress_bar.value()
            self._set_progress(min(pct, 68), "Step 2/4 • Anomaly Detection (E1–E7)", line)
        elif "Evaluated 7 anomaly engines" in line:
            self._set_progress(72, "Step 2/4 • Anomalies Evaluated", line)
        elif "Step 3/4" in line:
            self._set_progress(76, "Step 3/4 • Folder Verification", line)
        elif "Cryptographically hashed" in line:
            self._set_progress(86, "Step 3/4 • Folders Verified", line)
        elif "Step 4/4" in line:
            self._set_progress(90, "Step 4/4 • Building Dashboard", line)
        elif "All pipeline operations finalized" in line:
            self._set_progress(100, "Engine Complete", line)
        else:
            self._detail_label.setText(line[:78] + ("…" if len(line) > 78 else ""))

    def _parse_replicator_line(self, line: str) -> None:
        m = re.search(r"\b(\d{1,3})%", line)
        if m:
            pct = max(0, min(100, int(m.group(1))))
            self._set_progress(pct, "Replicator • Syncing", line)
        else:
            self._detail_label.setText(line[:78] + ("…" if len(line) > 78 else ""))

    def _on_proc_finished(self, exit_code: int, exit_status: QProcess.ExitStatus) -> None:
        self._btn_engine.setEnabled(True)
        self._btn_replicator.setEnabled(True)
        self._btn_stop.setEnabled(False)
        self._progress_bar.setRange(0, 100)

        if exit_status == QProcess.ExitStatus.NormalExit and exit_code == 0:
            self._set_progress(100, f"{self._active_mode} complete", "Refreshing live counters...")
            self._set_status_dot("Done", "DotDone")
            self.refresh_metrics()
            QTimer.singleShot(400, self._notify_success)
        else:
            self._set_status_dot("Error", "DotError")
            self._stage_label.setText(f"{self._active_mode} exited (code {exit_code})")
            if self._last_error_line:
                self._detail_label.setText(self._last_error_line[:78])
            if self._taskbar:
                self._taskbar.set_state(_TaskbarProgress.TBPF_ERROR)
            self._notify(
                f"Project Pixels — {self._active_mode} Failed",
                self._last_error_line or f"Exited with code {exit_code}",
            )

        QTimer.singleShot(3000, self._clear_taskbar_progress)

    def _notify_success(self) -> None:
        self._notify(
            f"Project Pixels — {self._active_mode} Complete",
            f"{self._organize_count:,} in Organize • {self._anomaly_count:,} anomalies open",
        )

    def _clear_taskbar_progress(self) -> None:
        if self._taskbar and self._proc.state() == QProcess.ProcessState.NotRunning:
            self._taskbar.set_state(_TaskbarProgress.TBPF_NOPROGRESS)

    # ── Quick Tools ──────────────────────────────────────────────────────
    def _launch_cmd(self, cmd_path: Path) -> None:
        if not cmd_path.is_file():
            self._detail_label.setText(f"Missing: {cmd_path}")
            return
        subprocess.Popen(["cmd.exe", "/c", str(cmd_path)], cwd=str(PROJECT_ROOT))
        self._detail_label.setText(f"Launched {cmd_path.name}")

    def launch_sorting(self) -> None:
        self._launch_cmd(SORTING_CMD)

    def launch_workflow(self) -> None:
        self._launch_cmd(WORKFLOW_CMD)

    def open_dashboard(self) -> None:
        target = DASHBOARD_HTML
        if not target.is_file():
            for legacy in ("Anomaly Report.html", "anomaly report.html"):
                cand = REPORTS_DIR / legacy
                if cand.is_file():
                    target = cand
                    break
        if target.is_file():
            os.startfile(str(target))
            self._detail_label.setText(f"Opened {target.name}")
        else:
            self._detail_label.setText("Dashboard HTML not found in reports/")

    def open_reports(self) -> None:
        if REPORTS_DIR.is_dir():
            os.startfile(str(REPORTS_DIR))
            self._detail_label.setText("Opened reports folder")

    def _notify(self, title: str, message: str) -> None:
        if QSystemTrayIcon.supportsMessages():
            self._tray.showMessage(title, message, self._app_icon, 4500)

    def _quit_app(self) -> None:
        if self._proc.state() != QProcess.ProcessState.NotRunning:
            self._proc.kill()
        QApplication.quit()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()

    def mouseReleaseEvent(self, event) -> None:
        self._drag_offset = None
        super().mouseReleaseEvent(event)


def main() -> None:
    _set_windows_app_id()
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    icon = _build_pixels_icon()
    widget = PixelsWidget(icon)
    widget.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
