"""主窗口(UI v2 全面重构版):分区卡片、高对比配色、空状态引导、宽行高预览。"""
from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Optional

from PyQt6.QtCore import Qt, QEvent, QObject, QUrl
from PyQt6.QtGui import QPixmap, QFont, QColor, QIcon, QDesktopServices
from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
    QLabel, QLineEdit, QPushButton, QComboBox, QCheckBox, QProgressBar,
    QTableWidget, QTableWidgetItem, QHeaderView, QTextEdit, QMessageBox,
    QFileDialog, QAbstractItemView, QGroupBox, QFrame, QSplitter,
    QSizePolicy, QTabWidget,
)

from config import AppConfig, config_path, DEFAULT_BASE_URL

from core import file_collector, ollama_client
from core.renamer import RenameCandidate
from core.workers import CollectWorker, AnalyzeWorker, RenameWorker


# ──────────────────────────────────────────────────────
# 全局 QSS:采用现代卡片 + 高对比配色方案
# 主色:靛蓝 #4F46E5  强动作:翠绿 #10B981  危险:柔红 #EF4444
# 卡片灰: #F1F5F9  分隔线: #CBD5E1  文字: #0F172A
# ──────────────────────────────────────────────────────
STYLE_QSS = """
/* === 主背景:浅灰白,严禁黑色 === */
QMainWindow {
    background: #F8FAFC;
    color: #0F172A;
}
QWidget {
    color: #0F172A;
    font-size: 10.5pt;
}

/* === 通用 Label(深色文字,保证可见) === */
QLabel {
    color: #0F172A;
    padding: 0;
}
QLabel[role="sectionTitle"] {
    font-weight: 700;
    font-size: 11pt;
    color: #1E293B;
}

/* === 分组卡片(替代透明布局,营造层级感)—— 紧凑化 padding/margin === */
QGroupBox {
    background: #FFFFFF;
    border: 1px solid #D8DFEA;
    border-radius: 10px;
    margin-top: 10px;
    padding-top: 16px;
    padding-left: 12px;
    padding-right: 12px;
    padding-bottom: 8px;
}
QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 16px;
    padding: 0 8px;
    background: #F1F5F9;
    border: 1px solid #D8DFEA;
    border-radius: 6px;
    color: #1E293B;
    font-weight: 700;
}

/* === 输入控件 === */
QLineEdit, QComboBox {
    background: #FFFFFF;
    border: 1px solid #B8C3D2;
    border-radius: 6px;
    padding: 6px 10px;
    selection-background-color: #4F46E5;
    selection-color: white;
    min-height: 22px;
    color: #0F172A;
}
QLineEdit:focus, QComboBox:focus {
    border: 1px solid #4F46E5;
    background: #FFFFFF;
}
QLineEdit[compact="true"], QComboBox[compact="true"] {
    padding: 4px 10px;
}
QPushButton[compact="true"] {
    min-height: 18px; padding: 6px 12px;
}
QLineEdit:disabled, QComboBox:disabled {
    background: #F1F5F9;
    color: #64748B;
}
QComboBox QAbstractItemView {
    background: white;
    border: 1px solid #CBD5E1;
    selection-background-color: #4F46E5;
    selection-color: white;
    outline: 0;
}

/* === Checkbox === */
QCheckBox {
    color: #0F172A;
    spacing: 6px;
}
QCheckBox::indicator {
    width: 17px;
    height: 17px;
    border-radius: 4px;
    border: 1px solid #94A3B8;
    background: white;
}
QCheckBox::indicator:checked {
    background: #4F46E5;
    border: 1px solid #4F46E5;
    image: none;
}

/* === 基础按钮 === */
QPushButton {
    background: #E2E8F0;
    color: #0F172A;
    border: 1px solid #CBD5E1;
    border-radius: 6px;
    padding: 7px 16px;
    font-weight: 600;
    min-height: 18px;
}
QPushButton:hover {
    background: #CBD5E1;
}
QPushButton:pressed {
    background: #94A3B8;
    color: white;
}
QPushButton:disabled {
    background: #F1F5F9;
    color: #94A3B8;
    border-color: #E2E8F0;
}

/* —— 主要按钮(靛蓝) —— */
QPushButton[role="primary"] {
    background: #4F46E5;
    color: white;
    border: 1px solid #4338CA;
}
QPushButton[role="primary"]:hover { background: #4338CA; }
QPushButton[role="primary"]:disabled {
    background: #C7D2FE; color: white; border-color: #C7D2FE;
}

/* —— 强动作按钮(翠绿,核心动作) —— */
QPushButton[role="primary-success"] {
    background: #059669;
    color: white;
    border: 1px solid #047857;
}
QPushButton[role="primary-success"]:hover { background: #047857; }
QPushButton[role="primary-success"]:disabled {
    background: #6EE7B7; color: white; border-color: #6EE7B7;
}

/* —— 次要按钮(浅紫蓝,归集类) —— */
QPushButton[role="secondary"] {
    background: #EFF6FF;
    color: #1D4ED8;
    border: 1px solid #BFDBFE;
}
QPushButton[role="secondary"]:hover { background: #BFDBFE; }
QPushButton[role="secondary"]:disabled {
    background: rgba(148, 163, 184, 0.18); color: #94A3B8;
    border-color: rgba(148, 163, 184, 0.35); opacity: 0.6;
}

/* —— 警告/取消(柔红) —— */
QPushButton[role="danger"] {
    background: #FEE2E2;
    color: #B91C1C;
    border: 1px solid #FECACA;
}
QPushButton[role="danger"]:hover { background: #FECACA; }
QPushButton[role="danger"]:disabled {
    background: #F1F5F9; color: #94A3B8; border-color: #E2E8F0;
}

/* === 进度条 === */
QProgressBar {
    background: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-radius: 6px;
    text-align: center;
    height: 20px;
    color: #334155;
    font-weight: 600;
}
QProgressBar::chunk {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 #6366F1, stop:1 #10B981);
    border-radius: 5px;
}

/* === 表格 === */
QTableWidget {
    background: #FFFFFF;
    alternate-background-color: #F8FAFC;
    gridline-color: #E2E8F0;
    border: 1px solid #CBD5E1;
    border-radius: 8px;
    selection-background-color: #EEF2FF;
    selection-color: #0F172A;
}
QTableWidget::item {
    padding: 4px 8px;
    border: none;
    color: #0F172A;
}
QTableWidget::item:selected {
    background: #EEF2FF;
    color: #0F172A;
}
QHeaderView::section {
    background: #E2E8F0;
    color: #0F172A;
    padding: 8px 10px;
    border: none;
    border-right: 1px solid #CBD5E1;
    border-bottom: 2px solid #CBD5E1;
    font-weight: 700;
    qproperty-alignment: AlignCenter;
}
QHeaderView::section:last { border-right: none; }
QTableCornerButton::section {
    background: #E2E8F0; border: none;
    border-bottom: 2px solid #CBD5E1;
}
QScrollBar:vertical {
    background: #F1F5F9;
    width: 12px;
    margin: 0;
}
QScrollBar::handle:vertical {
    background: #94A3B8;
    border-radius: 6px;
    min-height: 30px;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }

/* === 日志框(深色控制台,高对比) === */
QTextEdit#logConsole {
    background: #0F172A;
    color: #E2E8F0;
    font-family: "Consolas", "JetBrains Mono", "Courier New", monospace;
    border: 1px solid #1E293B;
    border-radius: 8px;
    padding: 8px 12px;
    selection-background-color: #4F46E5;
    selection-color: white;
}
QLabel[role="logTag"] {
    background: #0F172A;
    color: #A5F3FC;
    padding: 4px 10px;
    border-radius: 6px;
    font-weight: 700;
}

/* === 空状态覆盖层 === */
QLabel[role="emptyState"] {
    color: #94A3B8;
    background: rgba(255, 255, 255, 220);
    border: 2px dashed #CBD5E1;
    border-radius: 10px;
    padding: 40px 30px;
    font-size: 11pt;
    qproperty-alignment: AlignCenter;
}

/* === 状态文字 === */
QLabel[role="statusLabel"] {
    color: #1E293B;
    font-weight: 600;
}
"""


# 黑暗主题 QSS:深底 #0f172a~#1e293b + 高对比浅字
DARK_QSS = """
QMainWindow { background: #0f172a; color: #f8fafc; }
QWidget { color: #e2e8f0; font-size: 10.5pt; }
QLabel { color: #f1f5f9; padding: 0; }
QLabel[role="sectionTitle"] { color: #f8fafc; font-weight: 700; font-size: 11pt; }

QGroupBox {
    background: #1e293b; border: 1px solid #334155; border-radius: 10px;
    margin-top: 10px; padding-top: 16px; padding-left: 12px;
    padding-right: 12px; padding-bottom: 8px;
}
QGroupBox::title {
    subcontrol-origin: margin; subcontrol-position: top left; left: 16px;
    padding: 0 8px; background: #334155; border: 1px solid #334155;
    border-radius: 6px; color: #f8fafc; font-weight: 700;
}

QLineEdit, QComboBox {
    background: #0f172a; border: 1px solid #475569; border-radius: 6px;
    padding: 6px 10px; selection-background-color: #6366f1;
    selection-color: white; min-height: 22px; color: #e2e8f0;
}
QLineEdit:focus, QComboBox:focus { border: 1px solid #6366f1; background: #0f172a; }
QLineEdit[compact="true"], QComboBox[compact="true"] {
    padding: 4px 10px;
}
QPushButton[compact="true"] {
    min-height: 18px; padding: 6px 12px;
}
QLineEdit:disabled, QComboBox:disabled { background: #1e293b; color: #94a3b8; }
QComboBox QAbstractItemView {
    background: #0f172a; border: 1px solid #475569;
    selection-background-color: #6366f1; selection-color: white;
    color: #e2e8f0; outline: 0;
}

QCheckBox { color: #e2e8f0; spacing: 6px; }
QCheckBox::indicator {
    width: 17px; height: 17px; border-radius: 4px;
    border: 1px solid #64748b; background: #0f172a;
}
QCheckBox::indicator:checked { background: #6366f1; border: 1px solid #6366f1; }

QPushButton {
    background: #334155; color: #e2e8f0; border: 1px solid #475569;
    border-radius: 6px; padding: 7px 16px; font-weight: 600; min-height: 18px;
}
QPushButton:hover { background: #475569; }
QPushButton:pressed { background: #64748b; color: white; }
QPushButton:disabled { background: #1e293b; color: #64748b; border-color: #334155; }

QPushButton[role="primary"] { background: #6366f1; color: white; border: 1px solid #818cf8; }
QPushButton[role="primary"]:hover { background: #4f46e5; }
QPushButton[role="primary"]:disabled { background: #4338ca; color: #a5b4fc; border-color: #4338ca; }

QPushButton[role="primary-success"] { background: #059669; color: white; border: 1px solid #10b981; }
QPushButton[role="primary-success"]:hover { background: #047857; }
QPushButton[role="primary-success"]:disabled { background: #065f46; color: #6ee7b7; border-color: #065f46; }

QPushButton[role="secondary"] { background: #1e3a5f; color: #93c5fd; border: 1px solid #33598f; }
QPushButton[role="secondary"]:hover { background: #33598f; }
QPushButton[role="secondary"]:disabled {
    background: rgba(100, 116, 139, 0.22); color: #64748b;
    border-color: rgba(100, 116, 139, 0.4); opacity: 0.6;
}

QPushButton[role="danger"] { background: #4d1d1d; color: #fca5a5; border: 1px solid #7f2626; }
QPushButton[role="danger"]:hover { background: #6b2323; }
QPushButton[role="danger"]:disabled { background: #1e293b; color: #64748b; border-color: #334155; }

QProgressBar {
    background: #0f172a; border: 1px solid #475569; border-radius: 6px;
    text-align: center; height: 20px; color: #cbd5e1; font-weight: 600;
}
QProgressBar::chunk {
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #6366f1, stop:1 #10b981);
    border-radius: 5px;
}

QTableWidget {
    background: #0f172a; alternate-background-color: #1e293b;
    gridline-color: #334155; border: 1px solid #475569; border-radius: 8px;
    selection-background-color: #274b77; selection-color: #e2e8f0;
}
QTableWidget::item { padding: 4px 8px; border: none; color: #e2e8f0; }
QTableWidget::item:selected { background: #274b77; color: #f8fafc; }
QHeaderView::section {
    background: #334155; color: #e2e8f0; padding: 8px 10px; border: none;
    border-right: 1px solid #1e293b; border-bottom: 2px solid #1e293b;
    font-weight: 700; qproperty-alignment: AlignCenter;
}
QHeaderView::section:last { border-right: none; }
QTableCornerButton::section { background: #334155; border: none; border-bottom: 2px solid #1e293b; }
QScrollBar:vertical { background: #1e293b; width: 12px; margin: 0; }
QScrollBar::handle:vertical { background: #475569; border-radius: 6px; min-height: 30px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }

QTextEdit#logConsole {
    background: #05070d; color: #e2e8f0;
    font-family: "Consolas","JetBrains Mono","Courier New",monospace;
    border: 1px solid #1e293b; border-radius: 8px; padding: 8px 12px;
    selection-background-color: #6366f1; selection-color: white;
}
QLabel[role="logTag"] { background: #05070d; color: #67e8f9; padding: 4px 10px; border-radius: 6px; font-weight: 700; }

QLabel[role="emptyState"] {
    color: #94a3b8; background: rgba(15,23,42,220);
    border: 2px dashed #334155; border-radius: 10px;
    padding: 40px 30px; font-size: 11pt; qproperty-alignment: AlignCenter;
}
QLabel[role="statusLabel"] { color: #e2e8f0; font-weight: 600; }
"""

# 主题模式映射
THEME_MODES = {
    "light": "☀️ 浅色模式",
    "dark": "🌙 黑暗模式",
    "system": "💻 跟随系统",
}



class _TableEmptyStateOverlay(QLabel):
    """表格无数据时的覆盖引导层(随表格尺寸变化自动居中)。"""

    def __init__(self, parent: QTableWidget):
        super().__init__(parent.viewport())
        self.setObjectName("emptyStateOverlay")
        self.setProperty("role", "emptyState")
        self.setText(
            "📭 暂无预览结果\n\n"
            "请先选择文件夹,并点击【🤖 开始 AI 分析】\n"
            "分析完成后,可在此预览 / 编辑 AI 生成的文件名"
        )
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        # 安装事件过滤器,跟随 viewport 尺寸变化
        parent.viewport().installEventFilter(self)
        self._relocate()

    def _relocate(self):
        vp = self.parent()
        if not isinstance(vp, QWidget):
            return
        w = min(vp.width(), 600)
        h = min(vp.height(), 220)
        x = (vp.width() - w) // 2
        y = (vp.height() - h) // 2
        self.setGeometry(x, y, w, h)

    def eventFilter(self, obj: QObject, event: QEvent):
        if obj is self.parent() and event.type() == QEvent.Type.Resize:
            self._relocate()
        return super().eventFilter(obj, event)

    def setVisible(self, visible: bool):  # type: ignore[override]
        super().setVisible(visible)
        if visible:
            self._relocate()


# ──────────────────────────────────────────────────────
# 主窗口
# ──────────────────────────────────────────────────────
class MainWindow(QMainWindow):
    COL_CHECK, COL_OLD, COL_NEW, COL_TYPE, COL_THUMB, COL_STATUS = range(6)

    def __init__(self):
        super().__init__()
        self.setWindowTitle("AI 文件智能重命名 · 本地 Ollama 驱动")
        self.resize(1280, 800)
        self.setMinimumSize(1000, 660)

        self.cfg = AppConfig.load(config_path())
        # 默认值兜底(兼容性:老配置里可能为 None/空)
        if not self.cfg.frames or self.cfg.frames < 1:
            self.cfg.frames = 3
        if not self.cfg.chars or self.cfg.chars < 5:
            self.cfg.chars = 20
        if not self.cfg.language:
            self.cfg.language = "中文"
        if not getattr(self.cfg, "theme", None):
            self.cfg.theme = "light"
        self.theme = self.cfg.theme

        self.current_dir: Optional[Path] = None
        self.candidates: list[RenameCandidate] = []
        self._job_files: list[Path] = []
        self._job_done = 0
        self._job_total = 0
        self._pending_resume: list[Path] = []
        self._collect_worker: Optional[CollectWorker] = None
        self._analyze_worker: Optional[AnalyzeWorker] = None
        self._rename_worker: Optional[RenameWorker] = None

        self._build_ui()
        self.setStyleSheet(STYLE_QSS)
        self._apply_theme(self.theme)
        self._apply_initial_state()

    # =================================================================
    # UI 构建
    # =================================================================
    def _build_ui(self):
        # 禁用全局 QScrollArea:整个主窗口保持固定布局,绝不包进滚动区。
        central = QWidget()
        self.setCentralWidget(central)

        root = QVBoxLayout(central)
        root.setContentsMargins(12, 12, 12, 10)
        root.setSpacing(8)   # 卡片间紧凑间距

        # ── 顶部 Header 栏:应用名 + 主题模式切换 ──
        header = QWidget()
        header.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        h_lay = QHBoxLayout(header)
        h_lay.setContentsMargins(2, 0, 2, 0)
        h_lay.setSpacing(8)
        app_title = QLabel("🎨  AI 文件智能重命名")
        app_title.setStyleSheet("font-size:13pt; font-weight:800;")
        h_lay.addWidget(app_title)
        h_lay.addStretch(1)
        h_lay.addWidget(QLabel("主题:"))
        self.theme_combo = QComboBox()
        for _k, _lbl in THEME_MODES.items():
            self.theme_combo.addItem(_lbl)
        self.theme_combo.setCurrentIndex(
            list(THEME_MODES.keys()).index(self.theme or "light")
        )
        self.theme_combo.currentIndexChanged.connect(self.on_theme_changed)
        self.theme_combo.setMinimumWidth(132)   # 容纳 ☀️ 浅色模式 完整文案
        h_lay.addWidget(self.theme_combo)
        root.addWidget(header, 0)

        # ── 上半部分:逐行垂直堆叠(独占一行、横向撑满),高度全部 Fixed ──
        dir_group = self._build_dir_group()
        dir_group.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        root.addWidget(dir_group, 0)

        cfg_group = self._build_cfg_group()
        cfg_group.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        root.addWidget(cfg_group, 0)

        action_group = self._build_action_group()
        action_group.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        root.addWidget(action_group, 0)

        progress_group = self._build_progress_group()
        progress_group.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        root.addWidget(progress_group, 0)

        # ── 下半部分:左右双栏 QSplitter(主拉伸区) ──
        #   左:AI 重命名预览(约 70%)  右:日志控制台(约 30%)  高度与左侧表格完全等高
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setHandleWidth(5)
        # 拖动条:明显的浅灰小立柱
        self.splitter.setStyleSheet("""
            QSplitter::handle:horizontal {
                background: #CBD5E1;
                width: 5px;
                margin: 4px 2px;
                border-radius: 3px;
            }
            QSplitter::handle:horizontal:hover {
                background: #94A3B8;
            }
        """)

        table_box = self._build_table_panel()
        table_box.setMinimumWidth(600)
        self.splitter.addWidget(table_box)

        right_tabs = QTabWidget()
        right_tabs.setMinimumWidth(300)
        right_tabs.setDocumentMode(True)
        right_tabs.addTab(self._build_log_panel(), "📝  日志控制台")
        right_tabs.addTab(self._build_support_panel(), "🤝  协助支持")
        self.splitter.addWidget(right_tabs)
        self._right_tabs = right_tabs

        # 初始宽度比例 70:30
        self.splitter.setStretchFactor(0, 7)
        self.splitter.setStretchFactor(1, 3)
        self.splitter.setSizes([700, 300])   # 设定初始 70:30 比例
        root.addWidget(self.splitter, 1)

    # --- 1) 目录选择 ---
    def _build_dir_group(self) -> QGroupBox:
        gb = QGroupBox("📁 目标目录")
        lay = QHBoxLayout(gb)
        lay.setContentsMargins(14, 18, 14, 10)
        lay.setSpacing(10)

        lbl = QLabel("文件夹路径:")
        lbl.setStyleSheet("font-weight: 600;")
        lbl.setFixedWidth(84)
        lay.addWidget(lbl)

        self.dir_edit = QLineEdit()
        self.dir_edit.setPlaceholderText("可直接粘贴 / 输入目录路径,或点击右侧按钮选择 (Ctrl+V)")
        self.dir_edit.setReadOnly(False)
        self.dir_edit.setMinimumHeight(34)
        self.dir_edit.setClearButtonEnabled(True)
        self.dir_edit.editingFinished.connect(self.on_path_entered)
        lay.addWidget(self.dir_edit, 1)

        self.btn_pick = QPushButton("📂  选择目录")
        self.btn_pick.setProperty("role", "primary")
        self.btn_pick.setMinimumHeight(34)
        self.btn_pick.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_pick.clicked.connect(self.on_pick_dir)
        lay.addWidget(self.btn_pick)
        return gb

    # --- 2) Ollama / 生成参数(2 行紧凑布局 + 可折叠) ---
    def _build_cfg_group(self) -> QGroupBox:
        gb = QGroupBox("⚙️  模型与生成参数")
        # 可折叠:点击标题前的复选框收起/展开,收起后高度归零,把空间让给预览表
        gb.setCheckable(True)
        gb.setChecked(True)
        gb.setToolTip("点击标题左侧方框可收起/展开本卡片,把空间让给下方预览表")
        gb.toggled.connect(self._on_cfg_group_toggled)

        # 紧凑布局:外边距 + 垂直间距都压缩
        self.cfg_grid = QGridLayout(gb)
        self.cfg_grid.setContentsMargins(4, 6, 4, 6)
        self.cfg_grid.setHorizontalSpacing(8)
        self.cfg_grid.setVerticalSpacing(4)
        self.cfg_grid.setColumnStretch(1, 4)   # 模型下拉最宽
        self.cfg_grid.setColumnStretch(3, 2)

        # 第一行:地址 | 模型 | 检测 | 抽帧数 | 输出语言 | 最大字符
        self.cfg_grid.addWidget(self._mk_label("Ollama 地址:"), 0, 0)
        self.url_edit = QLineEdit(self.cfg.base_url or DEFAULT_BASE_URL)
        self.url_edit.setPlaceholderText("http://localhost:11434")
        self.url_edit.setFixedHeight(32)
        self.url_edit.setProperty("compact", "true")
        self.url_edit.editingFinished.connect(self.on_url_changed)
        self.cfg_grid.addWidget(self.url_edit, 0, 1)

        self.cfg_grid.addWidget(self._mk_label("模型:"), 0, 2)
        self.model_combo = QComboBox()
        self.model_combo.setEditable(True)
        self.model_combo.setMinimumWidth(140)   # 确保模型全名完整显示
        self.model_combo.setFixedHeight(32)
        self.model_combo.setProperty("compact", "true")
        self.model_combo.lineEdit().setPlaceholderText("请先点击「检测」")
        self.cfg_grid.addWidget(self.model_combo, 0, 3)

        self.btn_detect = QPushButton("🔎  检测")
        self.btn_detect.setProperty("role", "secondary")
        self.btn_detect.setFixedHeight(32)
        self.btn_detect.setProperty("compact", "true")
        self.btn_detect.clicked.connect(self.on_detect_models)
        self.cfg_grid.addWidget(self.btn_detect, 0, 4)

        self.cfg_grid.addWidget(self._mk_label("抽帧数:"), 0, 5)
        self.frames_edit = QLineEdit(str(self.cfg.frames or 3))
        self.frames_edit.setPlaceholderText("默认 3")
        self.frames_edit.setFixedWidth(70)
        self.frames_edit.setFixedHeight(32)
        self.frames_edit.setProperty("compact", "true")
        self.cfg_grid.addWidget(self.frames_edit, 0, 6)

        self.cfg_grid.addWidget(self._mk_label("语言:"), 0, 7)
        self.lang_edit = QLineEdit(self.cfg.language or "中文")
        self.lang_edit.setPlaceholderText("默认 中文")
        self.lang_edit.setFixedWidth(90)
        self.lang_edit.setFixedHeight(32)
        self.lang_edit.setProperty("compact", "true")
        self.cfg_grid.addWidget(self.lang_edit, 0, 8)

        self.cfg_grid.addWidget(self._mk_label("最大字符:"), 0, 9)
        self.chars_edit = QLineEdit(str(self.cfg.chars or 20))
        self.chars_edit.setPlaceholderText("默认 20")
        self.chars_edit.setFixedWidth(70)
        self.chars_edit.setFixedHeight(32)
        self.chars_edit.setProperty("compact", "true")
        self.cfg_grid.addWidget(self.chars_edit, 0, 10)

        # 第二行:自定义提示词(单行,不高)
        self.cfg_grid.addWidget(self._mk_label("自定义提示词:"), 1, 0)
        self.prompt_edit = QLineEdit(self.cfg.custom_prompt or "")
        self.prompt_edit.setPlaceholderText(
            "默认提示词:请分析图片/视频画面,用简短的中文短语描述其核心主体与动作(最多 20 字)..."
        )
        self.prompt_edit.setFixedHeight(32)
        self.prompt_edit.setProperty("compact", "true")
        self.cfg_grid.addWidget(self.prompt_edit, 1, 1, 1, 10)
        return gb

    def _on_cfg_group_toggled(self, checked: bool):
        """收起/展开模型参数卡片:收起时隐藏所有内部控件,高度归零让位给预览表。"""
        if not hasattr(self, "cfg_grid"):
            return
        for i in range(self.cfg_grid.count()):
            item = self.cfg_grid.itemAt(i)
            w = item.widget()
            if w is not None:
                w.setVisible(checked)

    # --- 3) 操作按钮组 ---
    def _build_action_group(self) -> QGroupBox:
        gb = QGroupBox("🛠  操作面板")
        lay = QHBoxLayout(gb)
        lay.setContentsMargins(14, 20, 14, 12)
        lay.setSpacing(10)

        # -- 归集区(次要) --
        self.btn_collect_video = QPushButton("📁  递归归集视频")
        self.btn_collect_video.setProperty("role", "secondary")
        self.btn_collect_video.setMinimumHeight(34)
        self.btn_collect_video.clicked.connect(lambda: self.on_collect("video"))
        self.btn_collect_image = QPushButton("🖼  递归归集图片")
        self.btn_collect_image.setProperty("role", "secondary")
        self.btn_collect_image.setMinimumHeight(34)
        self.btn_collect_image.clicked.connect(lambda: self.on_collect("image"))
        lay.addWidget(self.btn_collect_video)
        lay.addWidget(self.btn_collect_image)

        lay.addWidget(self._divider())

        # -- 扫描类型 --
        self.chk_video = QCheckBox("扫描视频")
        self.chk_video.setChecked(True)
        self.chk_image = QCheckBox("扫描图片")
        self.chk_image.setChecked(True)
        lay.addWidget(self.chk_video)
        lay.addWidget(self.chk_image)

        lay.addStretch(1)

        # -- 核心动作(放大 + 强强调) --
        self.btn_scan = QPushButton("🤖  开始 AI 分析")
        self.btn_scan.setProperty("role", "primary-success")
        self.btn_scan.setMinimumHeight(38)
        self.btn_scan.setMinimumWidth(190)
        self.btn_scan.setCursor(Qt.CursorShape.PointingHandCursor)
        font = self.btn_scan.font()
        font.setPointSize(font.pointSize() + 1)
        font.setBold(True)
        self.btn_scan.setFont(font)
        self.btn_scan.clicked.connect(self.on_analyze)
        lay.addWidget(self.btn_scan)

        # -- 暂停/恢复 + 导入任务(中断恢复) --
        self.btn_pause = QPushButton("⏸  暂停分析")
        self.btn_pause.setProperty("role", "secondary")
        self.btn_pause.setMinimumHeight(34)
        self.btn_pause.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_pause.setEnabled(False)
        self.btn_pause.clicked.connect(self.on_toggle_pause)
        lay.addWidget(self.btn_pause)
        self.btn_import_task = QPushButton("📂  导入任务")
        self.btn_import_task.setProperty("role", "secondary")
        self.btn_import_task.setMinimumHeight(34)
        self.btn_import_task.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_import_task.clicked.connect(self.on_import_task)
        lay.addWidget(self.btn_import_task)

        # -- 取消(柔红) --
        self.btn_cancel = QPushButton("⏹  取消操作")
        self.btn_cancel.setProperty("role", "danger")
        self.btn_cancel.setMinimumHeight(34)
        self.btn_cancel.setEnabled(False)
        self.btn_cancel.clicked.connect(self.on_cancel)
        lay.addWidget(self.btn_cancel)
        return gb

    # --- 4) 进度 ---
    def _build_progress_group(self) -> QWidget:
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(4, 2, 4, 2)
        lay.setSpacing(4)
        self.status_label = QLabel("✅ 就绪。请选择目标目录后开始。")
        self.status_label.setProperty("role", "statusLabel")
        lay.addWidget(self.status_label)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        lay.addWidget(self.progress)
        return box

    def _build_table_panel(self) -> QWidget:
        box = QGroupBox("📋  AI 重命名预览")
        lay = QVBoxLayout(box)
        lay.setContentsMargins(14, 20, 14, 12)
        lay.setSpacing(10)

        bar = QHBoxLayout()
        hint = QLabel("提示: 双击【建议新文件名】列可手动编辑,勾选后点击右侧按钮应用")
        hint.setStyleSheet("color:#64748B;")
        bar.addWidget(hint)
        bar.addStretch(1)

        self.btn_select_all = QPushButton("☑  全选")
        self.btn_select_all.setProperty("role", "secondary")
        self.btn_select_all.clicked.connect(lambda: self._set_all_checked(True))
        self.btn_select_none = QPushButton("▢  全不选")
        self.btn_select_none.setProperty("role", "secondary")
        self.btn_select_none.clicked.connect(lambda: self._set_all_checked(False))
        self.btn_apply = QPushButton("✅  一键应用修改")
        self.btn_apply.setProperty("role", "primary-success")
        self.btn_apply.setMinimumHeight(34)
        self.btn_apply.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_apply.clicked.connect(self.on_apply_rename)

        bar.addWidget(self.btn_select_all)
        bar.addWidget(self.btn_select_none)
        bar.addWidget(self.btn_apply)
        lay.addLayout(bar)

        self.table = QTableWidget(0, 6)
        self.table.setObjectName("resultTable")
        self.table.setHorizontalHeaderLabels(
            ["应用", "原文件名", "建议新文件名 (可编辑)", "类型", "缩略图", "状态"]
        )
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked
            | QAbstractItemView.EditTrigger.SelectedClicked
            | QAbstractItemView.EditTrigger.EditKeyPressed
        )
        self.table.setAlternatingRowColors(True)
        # 显式设置垂直滚动条策略:数据超出可视区时右侧强制滚动,避免错位/消失
        self.table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        # 数据行高 60px,与 52x52 缩略图匹配,让大文件名清晰展示
        self.table.verticalHeader().setDefaultSectionSize(60)
        self.table.setMinimumHeight(350)
        self.table.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )

        header = self.table.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignCenter)
        # 表头高度固定 38px,保证中文不会被截断
        header.setMinimumSectionSize(0)
        header.setFixedHeight(38)
        header.setDefaultSectionSize(80)  # 防止列缩得太小
        # 列宽策略: 原/新文件名 Stretch 平分,其他按内容;给 CHECK/STATUS 最小宽度保证居中完整
        header.setSectionResizeMode(self.COL_CHECK, QHeaderView.ResizeMode.Fixed)
        header.resizeSection(self.COL_CHECK, 64)
        header.setSectionResizeMode(self.COL_OLD, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(self.COL_NEW, QHeaderView.ResizeMode.Stretch)
        header.setStretchLastSection(False)
        header.setSectionResizeMode(self.COL_TYPE, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(self.COL_THUMB, QHeaderView.ResizeMode.Fixed)
        header.resizeSection(self.COL_THUMB, 88)
        header.setSectionResizeMode(self.COL_STATUS, QHeaderView.ResizeMode.Fixed)
        header.resizeSection(self.COL_STATUS, 84)

        lay.addWidget(self.table, 1)

        # 空状态覆盖层
        self._empty_overlay = _TableEmptyStateOverlay(self.table)
        return box

    def _build_log_panel(self) -> QWidget:
        box = QWidget()
        box.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        lay = QVBoxLayout(box)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(8)

        # 日志控件行:标签 + 清空日志 + 自动滚动开关
        top = QHBoxLayout()
        tag = QLabel("CONSOLE")
        tag.setProperty("role", "logTag")
        top.addWidget(tag)
        top.addStretch(1)
        self.btn_clear_log = QPushButton("🗑  清空")
        self.btn_clear_log.clicked.connect(lambda: self.log_view.clear())
        top.addWidget(self.btn_clear_log)
        self.chk_auto_scroll = QCheckBox("自动滚动")
        self.chk_auto_scroll.setChecked(True)
        self.chk_auto_scroll.setCursor(Qt.CursorShape.PointingHandCursor)
        top.addWidget(self.chk_auto_scroll)
        lay.addLayout(top)

        self.log_view = QTextEdit()
        self.log_view.setObjectName("logConsole")
        self.log_view.setReadOnly(True)
        lay.addWidget(self.log_view, 1)
        return box

    # ─── 协助支持 Tab(感谢致辞 + 推荐开源项目卡片) ───
    def _build_support_panel(self) -> QWidget:
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(14)

        head = QLabel("💛  感谢各界支持")
        head.setStyleSheet("font-size:14pt; font-weight:800;")
        lay.addWidget(head)

        thanks = QLabel(
            "由衷感谢开源社区以及每一位为本项目提供使用反馈、Bug 报告与功能建议的用户。\n\n"
            "是你们的支持,让这个本地 Ollama 驱动的文件智能重命名工具不断完善。\n\n"
            "如果你喜欢本项目,欢迎 Star 支持;遇到问题请在 Issues 反馈,我们共同成长。"
        )
        thanks.setWordWrap(True)
        thanks.setStyleSheet("font-size:11pt; line-height:1.7;")
        lay.addWidget(thanks)

        lay.addSpacing(4)

        card = QGroupBox("✨  推荐开源项目")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(14, 22, 14, 14)
        cl.setSpacing(8)
        cl.addWidget(QLabel("📦  x-spider-master-2026"))

        link = QLabel()
        link.setTextFormat(Qt.TextFormat.RichText)
        link.setTextInteractionFlags(Qt.TextInteractionFlag.LinksAccessibleByMouse)
        link.setOpenExternalLinks(True)
        link.setText(
            '<a href="https://github.com/xxxx/x-spider-master-2026" '
            'style="color:#3B82F6; font-weight:700;">github.com/xxxx/x-spider-master-2026</a>'
        )
        cl.addWidget(link)

        intro = QLabel(
            "x-spider-master-2026 是一款高效、强大的自动化数据抓取与多媒体资源采集工具,"
            "专为海量资源离线整理与自动化流水线设计。"
        )
        intro.setWordWrap(True)
        intro.setStyleSheet("font-size:10.5pt; line-height:1.6;")
        cl.addWidget(intro)
        lay.addWidget(card)
        lay.addStretch(1)
        return box

    # ── 小工具 ──
    @staticmethod
    def _mk_label(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet(
            "font-weight: 600;"
            "min-width: 96px; padding: 0 2px;"
        )
        lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        return lbl

    @staticmethod
    def _divider() -> QFrame:
        fr = QFrame()
        fr.setFrameShape(QFrame.Shape.VLine)
        fr.setStyleSheet("color: #CBD5E1; margin: 0 10px;")
        fr.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Expanding)
        return fr

    # =================================================================
    # 主题切换
    # =================================================================
    def _system_dark_mode(self) -> bool:
        try:
            import winreg
            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
            )
            val, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return val == 0
        except Exception:
            return False

    def _apply_theme(self, mode: Optional[str] = None):
        if mode is None:
            mode = getattr(self, "theme", "light")
        force_dark = False
        if mode == "dark":
            force_dark = True
        elif mode == "system":
            force_dark = self._system_dark_mode()
        self.setStyleSheet(DARK_QSS if force_dark else STYLE_QSS)
        # 主题切换提示不写入日志控制台(主题下拉框位于顶部 Header 右上角)

    def on_theme_changed(self, index: int):
        mode = list(THEME_MODES.keys())[index]
        self.theme = mode
        self.cfg.theme = mode
        try:
            self.cfg.save(config_path())
        except Exception:
            pass
        self._apply_theme(mode)

    # =================================================================
    # 初始状态 / 配置持久化
    # =================================================================
    def _apply_initial_state(self):
        # 启动时先给模型 combo 回填上次记录的模型
        if self.cfg.model:
            if self.model_combo.findText(self.cfg.model) < 0:
                self.model_combo.addItem(self.cfg.model)
            self.model_combo.setCurrentText(self.cfg.model)

        # 尝试 Ollama 连接与列模型
        try:
            if ollama_client.check_connection(self.cfg.base_url, timeout=5.0):
                self.log(f"✅ 已连接 Ollama: {self.cfg.base_url}")
                self._refresh_models(silent=True)
            else:
                self.log(
                    f"⚠️  无法连接 Ollama ({self.cfg.base_url}),"
                    "请确认服务已启动,或修改地址后回车重试"
                )
        except Exception as e:
            self.log(f"⚠️  Ollama 连接检查失败: {e}")

    def _sync_cfg_from_ui(self):
        try:
            self.cfg.base_url = self.url_edit.text().strip() or DEFAULT_BASE_URL
            self.cfg.model = self.model_combo.currentText().strip() or self.cfg.model
            try:
                self.cfg.frames = max(1, int(self.frames_edit.text() or "3"))
            except ValueError:
                self.cfg.frames = 3
            try:
                self.cfg.chars = max(5, int(self.chars_edit.text() or "20"))
            except ValueError:
                self.cfg.chars = 20
            self.cfg.language = self.lang_edit.text().strip() or "中文"
            self.cfg.custom_prompt = self.prompt_edit.text().strip()
            self.cfg.save(config_path())
        except Exception as e:
            self.log(f"⚠️  配置保存失败: {e}")

    # =================================================================
    # 目录选择 / 模型检测
    # =================================================================
    def on_pick_dir(self):
        # 双保险:Worker 运行时禁止改路径(按钮在 _set_busy 中也已禁用)
        if self._running_worker():
            QMessageBox.information(self, "进行中", "当前有任务在运行,请先等待或取消后再选择目录")
            return
        # 关键:getExistingDirectory 的 directory 参数必须为 str,严禁传 WindowsPath
        start = (
            str(self.current_dir)
            if self.current_dir
            else (self.cfg.last_dir or str(Path.home()))
        )
        d = QFileDialog.getExistingDirectory(self, "选择目标文件夹", start)
        if not d:
            return
        self.current_dir = Path(d)
        self.dir_edit.setText(str(self.current_dir))
        self.cfg.last_dir = str(self.current_dir)
        self.cfg.save(config_path())
        self.log(f"📁 已选择目录: {self.current_dir}")

    def on_path_entered(self):
        """手动粘贴/输入路径后自动触发文件扫描。"""
        if self._running_worker():
            self.log("⚠️ 任务运行中,路径切换将在任务结束后生效")
            return
        text = self.dir_edit.text().strip().strip('"')
        if not text:
            return
        p = Path(text)
        if not p.exists() or not p.is_dir():
            self.log(f"⚠️ 路径不存在或不是文件夹: {text}")
            return
        was_changed = self.current_dir != p
        self.current_dir = p
        self.cfg.last_dir = str(p)
        self.cfg.save(config_path())
        self.log(f"📁 已设置目录: {p}")
        if was_changed:
            self._auto_scan()

    def _auto_scan(self):
        """自动扫描当前目录下匹配的文件并提示数量(不自动跑 AI)。"""
        if not self.current_dir:
            return
        try:
            files = file_collector.scan_files(
                self.current_dir,
                want_video=self.chk_video.isChecked(),
                want_image=self.chk_image.isChecked(),
            )
        except Exception as e:
            self.log(f"⚠️ 扫描失败: {e}")
            return
        if files:
            self.log(f"🔍 已自动扫描到 {len(files)} 个文件,点击【🤖 开始 AI 分析】即可生成文件名")
        else:
            self.log("📭 所选目录下暂未发现匹配的视频/图片文件")

    def on_url_changed(self):
        self.cfg.base_url = self.url_edit.text().strip() or DEFAULT_BASE_URL
        self.cfg.save(config_path())
        self._refresh_models()

    def on_detect_models(self):
        self._refresh_models()

    def _refresh_models(self, silent: bool = False):
        url = self.url_edit.text().strip() or DEFAULT_BASE_URL
        try:
            models = ollama_client.list_models(url)
        except Exception as e:
            if not silent:
                QMessageBox.warning(self, "检测失败", str(e))
            self.log(f"❌ 模型检测失败: {e}")
            return
        if not models:
            if not silent:
                QMessageBox.information(
                    self, "无可用模型",
                    "Ollama 已连接,但本地未安装任何模型。\n"
                    "请先执行: ollama pull llava  或  ollama pull qwen2-vl",
                )
            self.log("ℹ️  Ollama 在线,但暂无可用模型")
            return
        cur = self.model_combo.currentText().strip()
        self.model_combo.blockSignals(True)
        self.model_combo.clear()
        self.model_combo.addItems(models)
        self.model_combo.blockSignals(False)
        preferred = [cur] if cur else [
            "llava", "llama3.2-vision", "qwen2.5vl", "qwen2-vl",
            "qwen-vl", "minicpm-v", "moondream",
        ]
        chosen = ollama_client.select_preferred_model(models, preferred) or models[0]
        self.model_combo.setCurrentText(chosen)
        self.cfg.model = chosen
        self._sync_cfg_from_ui()
        self.log(f"🔎 检测到 {len(models)} 个模型,已选: {chosen}")

    # =================================================================
    # 归集 / 分析 / 应用重命名
    # =================================================================
    def on_collect(self, mode: str):
        if not self._require_dir():
            return
        if self._running_worker():
            QMessageBox.information(self, "进行中", "当前已有任务在运行,请先等待或取消")
            return
        self._set_busy(True, "归集" + ("视频" if mode == "video" else "图片"))
        self.progress.setValue(0)
        self._collect_worker = CollectWorker(self.current_dir, mode)
        self._collect_worker.progress.connect(self._on_progress)
        self._collect_worker.log.connect(self.log)
        self._collect_worker.finished_ok.connect(self._on_collect_done)
        self._collect_worker.finished.connect(self._on_worker_thread_finished)
        self._collect_worker.start()

    def _on_collect_done(self, result):
        n = len(result.moved) if hasattr(result, "moved") else 0
        skip = len(result.skipped) if hasattr(result, "skipped") else 0
        fail = len(result.failed) if hasattr(result, "failed") else 0
        self.status_label.setText(
            f"✅ 归集完成: 移动 {n} 个, 跳过 {skip} 个, 失败 {fail} 个"
        )

    def on_analyze(self):
        if not self._require_dir():
            return
        if not (self.chk_video.isChecked() or self.chk_image.isChecked()):
            QMessageBox.warning(self, "提示", "请至少勾选一种扫描类型(视频 / 图片)")
            return
        if self._running_worker():
            QMessageBox.information(self, "进行中", "当前已有任务在运行,请先等待或取消")
            return
        self._sync_cfg_from_ui()
        if self._pending_resume:
            files = [f for f in self._pending_resume if f.exists()]
            self._pending_resume = []
            if files:
                self.log(f"🔁 断点续传: 继续分析 {len(files)} 个待处理文件")
        else:
            files = file_collector.scan_files(
                self.current_dir,
                want_video=self.chk_video.isChecked(),
                want_image=self.chk_image.isChecked(),
            )
        if not files:
            QMessageBox.information(self, "无文件", "所选目录下没有匹配的文件")
            return
        self.log(f"🔍 扫描到 {len(files)} 个待分析文件")
        # 清空表格
        self.table.setRowCount(0)
        self.candidates.clear()
        self._pending_resume = []
        self._job_files = list(files)
        self._job_done = 0
        self._job_total = len(files)
        self._empty_overlay.setVisible(False)  # 开始分析时先隐藏空状态

        self._set_busy(True, "AI 分析")
        self.progress.setValue(0)
        self._analyze_worker = AnalyzeWorker(files, self.cfg, self.current_dir)
        self._analyze_worker.progress.connect(self._on_progress)
        self._analyze_worker.log.connect(self.log)
        self._analyze_worker.candidate_ready.connect(self._on_candidate_ready)
        self._analyze_worker.finished_ok.connect(self._on_analyze_done)
        self._analyze_worker.finished.connect(self._on_worker_thread_finished)
        self._analyze_worker.start()

    def _on_candidate_ready(self, cand: RenameCandidate):
        row = self.table.rowCount()
        self.table.insertRow(row)
        self.candidates.append(cand)
        # 行高与缩略图(52x52)自适应
        self.table.setRowHeight(row, 60)

        # 复选框
        chk = QTableWidgetItem()
        if cand.status == "ok":
            chk.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            chk.setCheckState(Qt.CheckState.Checked)
        else:
            chk.setFlags(Qt.ItemFlag.ItemIsEnabled)  # 禁用勾选
            chk.setCheckState(Qt.CheckState.Unchecked)
        chk.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        self.table.setItem(row, self.COL_CHECK, chk)

        # 原文件名
        old_item = QTableWidgetItem(cand.rel_path)
        old_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
        old_item.setToolTip(cand.rel_path)
        old_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignVCenter)
        self.table.setItem(row, self.COL_OLD, old_item)

        # 新文件名(可编辑)
        new_item = QTableWidgetItem(cand.new_full_name)
        if cand.status != "ok":
            new_item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            new_item.setForeground(QColor("#64748B"))
        else:
            new_item.setForeground(QColor("#1D4ED8"))
        new_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignVCenter)
        self.table.setItem(row, self.COL_NEW, new_item)

        # 类型
        type_item = QTableWidgetItem(
            "🎬 视频" if cand.kind == "video" else "🖼 图片" if cand.kind == "image" else cand.kind
        )
        type_item.setFlags(Qt.ItemFlag.ItemIsEnabled)
        type_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        self.table.setItem(row, self.COL_TYPE, type_item)

        # 缩略图
        thumb_item = QTableWidgetItem()
        thumb_item.setFlags(Qt.ItemFlag.ItemIsEnabled)
        self.table.setItem(row, self.COL_THUMB, thumb_item)
        self._load_thumbnail(row, cand.thumbnail)

        # 状态
        status_text = {"ok": "✓ 就绪", "skipped": "⏭ 跳过", "error": "❌ 失败"}.get(
            cand.status, cand.status
        )
        status_item = QTableWidgetItem(status_text)
        status_item.setFlags(Qt.ItemFlag.ItemIsEnabled)
        status_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        if cand.status == "error":
            status_item.setForeground(QColor("#B91C1C"))
            status_item.setToolTip(cand.error)
        elif cand.status == "ok":
            status_item.setForeground(QColor("#047857"))
        else:
            status_item.setForeground(QColor("#64748B"))
        self.table.setItem(row, self.COL_STATUS, status_item)

        self.table.scrollToBottom()

    def _load_thumbnail(self, row: int, path: Optional[Path]):
        # 固定 52x52,与 60px 行高匹配,避免缩略图撑破行高/挤压表格
        lbl = QLabel()
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setFixedSize(52, 52)
        if path and Path(path).exists():
            try:
                pix = QPixmap(str(path))
                if not pix.isNull():
                    lbl.setPixmap(
                        pix.scaled(
                            52, 52,
                            Qt.AspectRatioMode.KeepAspectRatio,
                            Qt.TransformationMode.SmoothTransformation,
                        )
                    )
            except Exception:
                pass
        if not lbl.pixmap():
            lbl.setText("—")
            lbl.setStyleSheet(
                "color:#94A3B8; background:#F8FAFC;"
                "border:1px dashed #CBD5E1; border-radius:6px;"
            )
        self.table.setCellWidget(row, self.COL_THUMB, lbl)

    def _on_analyze_done(self, candidates: list[RenameCandidate]):
        total = len(candidates)
        ok = sum(1 for c in candidates if c.status == "ok")
        self.status_label.setText(
            f"✅ AI 分析完成: 共 {total} 项,可用 {ok} 项 — 勾选后点击「一键应用修改」"
        )
        self.log(f"✅ 分析完成: {total} 项 (可用 {ok} / 跳过或失败 {total - ok})")
        # 空时显示引导层
        self._empty_overlay.setVisible(self.table.rowCount() == 0)

    def on_apply_rename(self):
        tasks: list[tuple[Path, str]] = []
        for row in range(self.table.rowCount()):
            chk = self.table.item(row, self.COL_CHECK)
            if chk is None or chk.checkState() != Qt.CheckState.Checked:
                continue
            new_full = self.table.item(row, self.COL_NEW).text().strip()
            if not new_full:
                continue
            stem = new_full
            cand = self.candidates[row] if row < len(self.candidates) else None
            if cand and cand.ext:
                if stem.lower().endswith(cand.ext.lower()):
                    stem = stem[: -len(cand.ext)]
            if "." in stem:
                base, _, ext_part = stem.rpartition(".")
                if 0 < len(ext_part) <= 5 and not ext_part.startswith(" "):
                    stem = base
            if cand:
                tasks.append((cand.file_path, stem))
        if not tasks:
            QMessageBox.information(self, "无操作", "没有勾选任何待应用项")
            return
        ret = QMessageBox.question(
            self, "二次确认 · 重命名",
            f"将对 {len(tasks)} 个文件执行重命名,操作不可撤销,是否继续?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
        )
        if ret != QMessageBox.StandardButton.Yes:
            return
        self._set_busy(True, "重命名")
        self.progress.setValue(0)
        self._rename_worker = RenameWorker(tasks)
        self._rename_worker.progress.connect(self._on_progress)
        self._rename_worker.log.connect(self.log)
        self._rename_worker.finished_ok.connect(self._on_rename_done)
        self._rename_worker.finished.connect(self._on_worker_thread_finished)
        self._rename_worker.start()

    def _on_rename_done(self, results: list):
        ok = sum(1 for r in results if r[2])
        fail = len(results) - ok
        self.status_label.setText(f"✅ 重命名完成: 成功 {ok} / 失败 {fail}")
        QMessageBox.information(
            self, "重命名完成",
            f"成功: {ok} 个\n失败: {fail} 个\n详细信息请查看下方日志区",
        )

    # =================================================================
    # 暂停/恢复 + 任务持久化(中断恢复)
    # =================================================================
    def on_toggle_pause(self):
        if self.btn_pause.text().startswith("⏸"):
            self._pause_job()
        else:
            self._resume_job()

    def _pause_job(self):
        worker = self._analyze_worker or self._rename_worker or self._collect_worker
        if worker and worker.isRunning():
            worker.request_pause()
        self.btn_pause.setText("▶️  恢复分析")
        self.btn_pause.setProperty("role", "primary")
        self.btn_pause.style().unpolish(self.btn_pause)
        self.btn_pause.style().polish(self.btn_pause)
        self.status_label.setText("⏸  已暂停,正在处理当前单项...")
        self.log("⏸ 已请求暂停,将完成当前单项后保存任务状态")
        if self._analyze_worker and self._analyze_worker.isRunning():
            threading.Timer(0.8, self._save_task_progress).start()

    def _resume_job(self):
        worker = self._analyze_worker or self._rename_worker or self._collect_worker
        if worker and worker.isRunning():
            worker.request_resume()
        self.btn_pause.setText("⏸  暂停分析")
        self.btn_pause.setProperty("role", "secondary")
        self.btn_pause.style().unpolish(self.btn_pause)
        self.btn_pause.style().polish(self.btn_pause)
        self.status_label.setText("▶️  已恢复")
        self.log("▶️ 已恢复分析")

    def _candidate_to_dict(self, c: RenameCandidate) -> dict:
        return {
            "file_path": str(c.file_path),
            "rel_path": c.rel_path,
            "ext": c.ext,
            "kind": c.kind,
            "suggested_name": c.suggested_name,
            "new_full_name": c.new_full_name,
            "thumbnail": str(c.thumbnail) if c.thumbnail else None,
            "status": c.status,
            "error": c.error,
        }

    def _save_task_progress(self):
        """把当前进度/待处理列表/已生成映射保存为 task_progress.json。"""
        try:
            done_paths = {str(c.file_path) for c in self.candidates}
            pending = [str(f) for f in self._job_files if str(f) not in done_paths]
            payload = {
                "app": "AI-Renamer",
                "version": "1.1",
                "dir": str(self.current_dir) if self.current_dir else "",
                "done": self._job_done,
                "total": self._job_total,
                "cfg": {
                    "base_url": self.cfg.base_url,
                    "model": self.cfg.model,
                    "frames": self.cfg.frames,
                    "chars": self.cfg.chars,
                    "language": self.cfg.language,
                },
                "candidates": [self._candidate_to_dict(c) for c in self.candidates],
                "pending": pending,
            }
            out = Path("task_progress.json")
            out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            self.log(f"💾 任务状态已保存: {out.resolve()} ({len(self.candidates)} 条映射, {len(pending)} 个待处理)")
        except Exception as e:
            self.log(f"⚠️ 任务保存失败: {e}")

    def _dict_to_candidate(self, d: dict) -> RenameCandidate:
        return RenameCandidate(
            file_path=Path(d.get("file_path") or ""),
            rel_path=d.get("rel_path") or "",
            ext=d.get("ext") or "",
            kind=d.get("kind") or "unknown",
            suggested_name=d.get("suggested_name") or "",
            new_full_name=d.get("new_full_name") or "",
            thumbnail=Path(d["thumbnail"]) if d.get("thumbnail") else None,
            status=d.get("status") or "error",
            error=d.get("error") or "",
        )

    def on_import_task(self):
        if self._running_worker():
            QMessageBox.information(self, "进行中", "当前有任务在运行,请先暂停/取消后再导入")
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "导入任务状态", "task_progress.json", "任务文件 (*.json)"
        )
        if not path:
            return
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except Exception as e:
            QMessageBox.warning(self, "导入失败", f"无法解析任务文件: {e}")
            return
        self.candidates = [self._dict_to_candidate(c) for c in data.get("candidates", [])]
        self._rebuild_table_from_candidates()
        if data.get("dir"):
            p = Path(data["dir"])
            if p.exists():
                self.current_dir = p
                self.dir_edit.setText(str(p))
                self.cfg.last_dir = str(p)
                self.cfg.save(config_path())
        self._pending_resume = [Path(f) for f in data.get("pending", [])]
        n_pending = len(self._pending_resume)
        self.log(f"📂 已导入任务: {len(self.candidates)} 条映射, {n_pending} 个待处理")
        self.status_label.setText(f"📂 已导入任务: {len(self.candidates)} 条, 待处理 {n_pending} 个")

    def _rebuild_table_from_candidates(self):
        self.table.setRowCount(0)
        self._empty_overlay.setVisible(len(self.candidates) == 0)
        for cand in self.candidates:
            self._on_candidate_ready(cand)

    # =================================================================
    # 取消 / 进度 / 其它通用方法
    # =================================================================
    def on_cancel(self):
        cancelled = False
        for w in (self._collect_worker, self._analyze_worker, self._rename_worker):
            if w and w.isRunning():
                w.requestInterruption()
                self.log(f"⏹ 已请求取消: {w.__class__.__name__}")
                cancelled = True
        self.btn_pause.setText("⏸  暂停分析")
        self.btn_pause.setProperty("role", "secondary")
        if not cancelled:
            self.log("ℹ️  当前无运行中的任务")

    def _running_worker(self) -> bool:
        return any(
            w is not None and w.isRunning()
            for w in (self._collect_worker, self._analyze_worker, self._rename_worker)
        )

    def _on_progress(self, done: int, total: int, name: str):
        if total <= 0:
            self.progress.setValue(0)
            self.status_label.setText(name)
            return
        pct = int(done * 100 / total)
        self.progress.setValue(pct)
        self._job_done = done
        self.status_label.setText(f"⏳  ({done}/{total})  {name}")

    def _on_worker_thread_finished(self):
        self._set_busy(False)
        self.btn_pause.setText("⏸  暂停分析")
        self.btn_pause.setProperty("role", "secondary")

    def _set_all_checked(self, checked: bool):
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        for row in range(self.table.rowCount()):
            item = self.table.item(row, self.COL_CHECK)
            if item and (item.flags() & Qt.ItemFlag.ItemIsUserCheckable):
                item.setCheckState(state)

    def _set_busy(self, busy: bool, action: str = ""):
        # 功能按钮:忙碌期全部禁用
        for btn in (
            self.btn_collect_video, self.btn_collect_image,
            self.btn_scan, self.btn_apply, self.btn_pick, self.btn_detect,
            self.btn_select_all, self.btn_select_none, self.btn_import_task,
        ):
            btn.setEnabled(not busy)
        self.btn_cancel.setEnabled(busy)
        self.btn_pause.setEnabled(busy)
        # 状态锁:Worker 运行时禁止改路径/配置输入框,防止中途切换路径导致指针崩溃
        for wdg in (
            self.dir_edit, self.url_edit, self.model_combo,
            self.frames_edit, self.lang_edit, self.chars_edit, self.prompt_edit,
        ):
            wdg.setEnabled(not busy)
        if busy:
            self.status_label.setText(f"⏳  正在 {action} ...")
            self.progress.setEnabled(True)

    def handle_unhandled_exception(self, traceback_text: str):
        """供 main.py 的 sys.excepthook 调用:写日志 + 弹错,杜绝静默闪退。"""
        self.log(f"🔴 未处理的异常:\n{traceback_text}")
        # 用 QMessageBox + RichText,把 Traceback 渲染成"深底浅字",保证清晰可读
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Critical)
        box.setWindowTitle("未处理的异常")
        box.setStyleSheet(
            "QMessageBox{background:#0f172a;} "
            "QMessageBox QLabel{color:#f8fafc;} "
            "QPushButton{color:#0f172a;} "
            "QMessageBox QLabel#qt_msgbox_informativelabel{background:transparent;}"
        )
        snippet = _qt_esc(traceback_text[:2000])
        box.setInformativeText(
            f"<pre style='background:#1e293b;color:#f8fafc;padding:10px;"
            f"border-radius:8px;font-family:Consolas,monospace;"
            f"font-size:9.5pt;'>{snippet}</pre>"
        )
        box.setTextFormat(Qt.TextFormat.RichText)
        box.addButton(QMessageBox.StandardButton.Ok)
        box.exec()

    def _require_dir(self) -> bool:
        if not self.current_dir or not self.current_dir.exists():
            QMessageBox.warning(self, "未选择目录", "请先点击顶部【选择目录】选择目标文件夹")
            return False
        return True

    def log(self, msg: str):
        # PyQt6 QTextEdit 无 appendHtml,改用 insertHtml + append(空行)
        # 失败日志格式化: "❌ 文件名: 原因" → "❌ 文件名 失败: 原因"
        if "❌" in msg and "失败" not in msg and ": " in msg:
            head, _, tail = msg.partition(": ")
            if head.strip() and tail.strip():
                msg = f"{head} 失败: {tail}"
        # 严格控制控制台为单行:任何跨行内容(如 Traceback)一律只取首行
        msg = msg.strip()
        if "\n" in msg:
            msg = msg.split("\n", 1)[0]
        prefix = msg[:4] if len(msg) >= 4 else msg
        if prefix.startswith("✅") or prefix.startswith("⚪"):
            colored = f"<span style='color:#86EFAC;'>{_qt_esc(msg)}</span>"
        elif prefix.startswith("⚠️") or prefix.startswith("ℹ️"):
            colored = f"<span style='color:#FDE68A;'>{_qt_esc(msg)}</span>"
        elif prefix.startswith("❌") or prefix.startswith("🔴"):
            colored = f"<span style='color:#FCA5A5;'>{_qt_esc(msg)}</span>"
        elif prefix.startswith("📁") or prefix.startswith("🔎") or prefix.startswith("🤖"):
            colored = f"<span style='color:#93C5FD;'>{_qt_esc(msg)}</span>"
        else:
            colored = f"<span style='color:#E2E8F0;'>{_qt_esc(msg)}</span>"
        # 内容已转义,现把文本换行转为 HTML 换行,保证 traceback 多行可读
        colored = colored.replace("\n", "<br/>")
        html = f"<div style='font-size:10pt; line-height:1.4;'>{colored}</div>"
        # 把光标移到末尾,插入 HTML 并换行
        cursor = self.log_view.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        cursor.insertHtml(html)
        cursor.insertBlock()
        self.log_view.setTextCursor(cursor)
        if getattr(self, "chk_auto_scroll", None) is None or self.chk_auto_scroll.isChecked():
            self.log_view.ensureCursorVisible()

    def closeEvent(self, e):
        for w in (self._collect_worker, self._analyze_worker, self._rename_worker):
            if w and w.isRunning():
                w.requestInterruption()
                w.wait(2000)
        self._sync_cfg_from_ui()
        super().closeEvent(e)


def _qt_esc(s: str) -> str:
    return (
        s.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )
