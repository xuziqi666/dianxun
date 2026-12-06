"""点巡工作台的 Qt widgets（Apple HIG 桌面仪器风格重构版）；状态统一保存在 UIFunc。"""
from pathlib import Path
import sys

from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, QSignalBlocker, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QAbstractItemView, QAbstractSpinBox, QApplication, QCheckBox, QComboBox,
    QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel, QLineEdit,
    QListView, QListWidget, QMenu, QPushButton, QScrollArea, QSizePolicy,
    QSpinBox, QSplitter, QStackedWidget, QStyle, QStyledItemDelegate,
    QVBoxLayout, QWidget,
)

from Util.Keys import canonical_combo, format_key_combo, normalize_key_combo
from Util.MultiClickClass import describe_point_action
from Util.Profiles import ACTION_KIND_LABELS, BUTTON_LABELS, CLICK_LABELS, MODE_LABELS
from Util.WindowTarget import COORD_MODE_LABELS


ICONS = {
    "logo": '<path d="M5 4v16M5 7h8a5 5 0 0 1 0 10h-2M9 12h9m-3-3 3 3-3 3"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "target": '<circle cx="12" cy="12" r="7"/><circle cx="12" cy="12" r="2"/><path d="M12 2v4m0 12v4M2 12h4m12 0h4"/>',
    "play": '<path d="m8.5 5.5 10.5 6.5-10.5 6.5Z"/>',
    "pause": '<path d="M8.5 5.5v13M15.5 5.5v13"/>',
    "stop": '<rect x="6" y="6" width="12" height="12" rx="2"/>',
    "check": '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
    "copy": '<rect x="8.5" y="8.5" width="11" height="11" rx="2"/><path d="M15 8.5V5.5a1.5 1.5 0 0 0-1.5-1.5h-8A1.5 1.5 0 0 0 4 5.5v8A1.5 1.5 0 0 0 5.5 15h3"/>',
    "layers": '<path d="m12 4 8 4.5-8 4.5-8-4.5Z"/><path d="m4 12.5 8 4.5 8-4.5"/><path d="m4 16.5 8 4.5 8-4.5"/>',
    "import": '<path d="M12 4v11m0 0-4-4m4 4 4-4"/><path d="M4.5 16.5v2a1.5 1.5 0 0 0 1.5 1.5h12a1.5 1.5 0 0 0 1.5-1.5v-2"/>',
    "export": '<path d="M12 15V4m0 0-4 4m4-4 4 4"/><path d="M4.5 16.5v2a1.5 1.5 0 0 0 1.5 1.5h12a1.5 1.5 0 0 0 1.5-1.5v-2"/>',
    "key": '<rect x="3" y="6" width="18" height="12" rx="2.5"/><path d="M7 10h.1m4 0h.1m4 0h.1M7 14h10"/>',
    "help": '<circle cx="12" cy="12" r="9"/><path d="M9.2 9.2a2.8 2.8 0 0 1 5.6 0c0 1.8-2.8 1.9-2.8 4.3m0 3.2h.01"/>',
    "mouse": '<rect x="6.5" y="2.5" width="11" height="19" rx="5.5"/><path d="M12 4v5.5"/>',
    "window": '<rect x="3" y="5" width="18" height="14" rx="2.5"/><path d="M3 9.5h18m-6 4h3.5"/>',
    "float": '<rect x="3" y="5" width="18" height="14" rx="2.5"/><rect x="11" y="11" width="7.5" height="5.5" rx="1.2"/>',
    "sidebar": '<rect x="3" y="4.5" width="18" height="15" rx="2.5"/><path d="M9 4.5v15"/>',
    "inspector": '<rect x="3" y="4.5" width="18" height="15" rx="2.5"/><path d="M15 4.5v15"/>',
    "settings": '<path d="M4 7.5h16M4 16.5h16"/><circle cx="9" cy="7.5" r="2.6" fill="#ffffff"/><circle cx="15" cy="16.5" r="2.6" fill="#ffffff"/>',
    "rules": '<path d="M4 7h9m4 0h3M4 12h3m4 0h9M4 17h11m4 0h1"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="12" r="2"/><circle cx="17" cy="17" r="2"/>',
    "undo": '<path d="m8 5-4.5 4.5L8 14M3.5 9.5H14a5.5 5.5 0 0 1 0 11"/>',
    "up": '<path d="m6 14.5 6-6 6 6"/>',
    "down": '<path d="m6 9.5 6 6 6-6"/>',
    "dots": '<circle cx="5.5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="18.5" cy="12" r="1"/>',
    "log": '<rect x="4.5" y="3.5" width="15" height="17" rx="2.2"/><path d="M8 8.5h8M8 12.2h8M8 15.9h5"/>',
}

_QT_KEY_NAMES = {
    Qt.Key_Return: "enter", Qt.Key_Enter: "enter", Qt.Key_Escape: "esc",
    Qt.Key_Space: "space", Qt.Key_Tab: "tab", Qt.Key_Backspace: "backspace",
    Qt.Key_Delete: "delete", Qt.Key_Insert: "insert", Qt.Key_Home: "home",
    Qt.Key_End: "end", Qt.Key_PageUp: "pageup", Qt.Key_PageDown: "pagedown",
    Qt.Key_Up: "up", Qt.Key_Down: "down", Qt.Key_Left: "left", Qt.Key_Right: "right",
    Qt.Key_CapsLock: "capslock", Qt.Key_Print: "printscreen", Qt.Key_Pause: "pause",
    Qt.Key_NumLock: "numlock", Qt.Key_Menu: "apps",
    Qt.Key_Minus: "-", Qt.Key_Equal: "=", Qt.Key_Comma: ",", Qt.Key_Period: ".",
    Qt.Key_Slash: "/", Qt.Key_Semicolon: ";", Qt.Key_Apostrophe: "'",
    Qt.Key_BracketLeft: "[", Qt.Key_BracketRight: "]", Qt.Key_Backslash: "\\",
    Qt.Key_QuoteLeft: "`",
}
for _i in range(1, 25):
    _QT_KEY_NAMES[getattr(Qt, f"Key_F{_i}")] = f"f{_i}"
for _ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789":
    _QT_KEY_NAMES[getattr(Qt, f"Key_{_ch}")] = _ch.lower()

_QT_MODIFIER_KEYS = {Qt.Key_Control, Qt.Key_Shift, Qt.Key_Alt, Qt.Key_Meta, Qt.Key_AltGr}


def qt_key_event_to_combo(event) -> str:
    """Convert a QKeyEvent into a canonical combo string (e.g. 'ctrl+shift+1'), or '' if modifier-only."""
    key = event.key()
    if key in _QT_MODIFIER_KEYS or key == Qt.Key_unknown:
        return ""
    name = _QT_KEY_NAMES.get(key)
    if not name:
        return ""
    mods = event.modifiers()
    parts = []
    if mods & Qt.ControlModifier:
        parts.append("ctrl")
    if mods & Qt.AltModifier:
        parts.append("alt")
    if mods & Qt.ShiftModifier:
        parts.append("shift")
    if mods & Qt.MetaModifier:
        parts.append("win")
    parts.append(name)
    return canonical_combo("+".join(parts))


def icon(name, color="#4A515B"):
    glyph = ICONS.get(name, ICONS["copy"])
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" '
           f'viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="1.65" '
           f'stroke-linecap="round" stroke-linejoin="round">{glyph}</svg>')
    pixmap = QPixmap(48, 48)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    QSvgRenderer(svg.encode()).render(painter)
    painter.end()
    pixmap.setDevicePixelRatio(2)
    return QIcon(pixmap)


def color_swatch_icon(hex_color: str, size: int = 14) -> QIcon:
    pixmap = QPixmap(size * 2, size * 2)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(QPen(QColor("#B7BEC8"), 2))
    painter.setBrush(QColor(hex_color if QColor.isValidColorName(hex_color) else "#ffffff"))
    painter.drawRoundedRect(2, 2, size * 2 - 4, size * 2 - 4, 5, 5)
    painter.end()
    pixmap.setDevicePixelRatio(2)
    return QIcon(pixmap)


def label(text, name="", parent=None):
    widget = QLabel(text, parent)
    widget.setTextFormat(Qt.PlainText)
    widget.setObjectName(name)
    return widget


def button(text="", symbol=None, name="", tooltip=None, icon_color=None):
    widget = QPushButton(text)
    widget.setObjectName(name)
    widget.setCursor(Qt.PointingHandCursor)
    if symbol:
        if icon_color is None:
            if name in ("primaryButton", "hudPrimary"):
                icon_color = "#FFFFFF"
            elif name == "secondaryAccentButton":
                icon_color = "#004FA3"
            elif name == "updatePill":
                icon_color = "#0051A8"
            elif name == "dangerButton":
                icon_color = "#C62828"
            elif name == "hudDanger":
                icon_color = "#FF8A80"
            elif name == "hudGhost":
                icon_color = "#E5E9F0"
            else:
                icon_color = "#4A515B"
        widget.setIcon(icon(symbol, icon_color))
        widget.setIconSize(QSize(15, 15))
    if tooltip:
        widget.setToolTip(tooltip)
    return widget


def field(title, control):
    container = QWidget()
    container.setObjectName("fieldContainer")
    layout = QVBoxLayout(container)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(4)
    layout.addWidget(label(title, "fieldLabel"))
    layout.addWidget(control)
    return container


def _inspector_card(title=None):
    card = QFrame()
    card.setObjectName("inspectorCard")
    layout = QVBoxLayout(card)
    layout.setContentsMargins(11, 8, 11, 9)
    layout.setSpacing(6)
    if title:
        layout.addWidget(label(title, "cardHeading"))
    return card, layout


def _toolbar_divider():
    sep = QFrame()
    sep.setObjectName("toolbarDivider")
    sep.setFixedSize(1, 22)
    return sep


class AppleComboItemDelegate(QStyledItemDelegate):
    """macOS Pop-Up Menu item renderer: rounded cobalt highlight pill + leading checkmark, zero Fusion border."""

    def __init__(self, combo: QComboBox, dark: bool = False, parent=None):
        super().__init__(parent)
        self._combo = combo
        self._dark = dark

    def sizeHint(self, option, index):
        text = str(index.data(Qt.DisplayRole) or "")
        fm = option.fontMetrics
        width = int(fm.horizontalAdvance(text) * 1.08) + 50
        return QSize(max(width, 124), 32)

    def paint(self, painter: QPainter, option, index):
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)

        rect = QRectF(option.rect).adjusted(1.5, 1.5, -1.5, -1.5)
        enabled = bool(option.state & QStyle.State_Enabled)
        active = enabled and bool(option.state & (QStyle.State_MouseOver | QStyle.State_Selected))
        is_current = index.row() == self._combo.currentIndex()

        if active:
            fill = QColor("#0A6EE1") if self._dark else QColor("#0066CC")
            painter.setPen(Qt.NoPen)
            painter.setBrush(fill)
            painter.drawRoundedRect(rect, 6.0, 6.0)

        # Leading checkmark on currently active option (Apple HIG Menus › Toggled items)
        if is_current:
            if active:
                check_color = QColor("#FFFFFF")
            elif not enabled:
                check_color = QColor("#6E7787") if self._dark else QColor("#9AA2AE")
            else:
                check_color = QColor("#5AC8FA") if self._dark else QColor("#0066CC")
            pen = QPen(check_color, 1.75, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
            painter.setPen(pen)
            cx = rect.left() + 9.0
            cy = rect.center().y()
            path = QPainterPath()
            path.moveTo(cx, cy + 0.5)
            path.lineTo(cx + 3.4, cy + 3.8)
            path.lineTo(cx + 9.4, cy - 3.6)
            painter.drawPath(path)

        text = str(index.data(Qt.DisplayRole) or "")
        if active:
            text_color = QColor("#FFFFFF")
        elif not enabled:
            text_color = QColor("#6E7787") if self._dark else QColor("#8C94A0")
        else:
            text_color = QColor("#F3F5F8") if self._dark else QColor("#1D1D1F")

        font = QFont(option.font)
        if active or is_current:
            font.setWeight(QFont.DemiBold)
        painter.setFont(font)
        painter.setPen(text_color)

        text_rect = rect.adjusted(26.0, 0.0, -10.0, 0.0)
        elided = painter.fontMetrics().elidedText(text, Qt.ElideRight, int(text_rect.width()))
        painter.drawText(text_rect, Qt.AlignVCenter | Qt.AlignLeft | Qt.TextSingleLine, elided)
        painter.restore()


class _ComboPopupContainerFilter(QObject):
    """Keeps Windows QComboBox popup frameless, translucent, shadowed, and sized cleanly on every open."""

    def __init__(self, combo: QComboBox, view: QListView, dark: bool = False):
        super().__init__(combo)
        self._combo = combo
        self._view = view
        self._dark = dark
        self._shadow_installed = False

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Show:
            watched.setObjectName("appleComboContainer")
            watched.setWindowFlags(
                Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint
            )
            watched.setAttribute(Qt.WA_TranslucentBackground, True)
            watched.setStyleSheet("QFrame#appleComboContainer { background: transparent; border: 0; }")
            lay = watched.layout()
            if lay is not None:
                lay.setContentsMargins(10, 6, 10, 14)
                lay.setSpacing(0)
            if not self._shadow_installed:
                shadow = QGraphicsDropShadowEffect(self._view)
                shadow.setBlurRadius(22)
                shadow.setOffset(0, 6)
                shadow.setColor(QColor(0, 0, 0, 125) if self._dark else QColor(15, 23, 42, 46))
                self._view.setGraphicsEffect(shadow)
                self._shadow_installed = True

            # Compute generous width/height so zero text is ever elided or scrolled off
            bold_font = QFont(self._view.font())
            bold_font.setWeight(QFont.DemiBold)
            from PySide6.QtGui import QFontMetrics
            fm = QFontMetrics(bold_font)
            max_text = 0
            count = self._combo.count()
            for i in range(count):
                max_text = max(max_text, fm.horizontalAdvance(self._combo.itemText(i)))
            target_w = max(self._combo.width() + 20, max_text + 54, 132)
            max_vis = max(1, self._combo.maxVisibleItems())
            visible_rows = min(max(count, 1), max_vis)
            needs_scroll = count > max_vis
            self._view.setVerticalScrollBarPolicy(
                Qt.ScrollBarAsNeeded if needs_scroll else Qt.ScrollBarAlwaysOff
            )
            target_h = visible_rows * 32 + 12
            self._view.setFixedSize(target_w, target_h)
            if not needs_scroll:
                self._view.scrollToTop()
                from PySide6.QtCore import QTimer
                QTimer.singleShot(0, self._view.scrollToTop)
            watched.setFixedSize(target_w + 20, target_h + 20)

            # Align cleanly below the combobox (accounting for 10px transparent shadow margin)
            below = self._combo.mapToGlobal(QPointF(0, self._combo.height()).toPoint())
            x = below.x() - 10
            y = below.y() - 2
            screen = QApplication.screenAt(below) or QApplication.primaryScreen()
            if screen is not None:
                avail = screen.availableGeometry()
                if y + watched.height() > avail.bottom():
                    above = self._combo.mapToGlobal(QPointF(0, 0).toPoint())
                    y = max(avail.top(), above.y() - watched.height() + 6)
                x = max(avail.left(), min(x, avail.right() - watched.width()))
            watched.move(x, y)
        return False


def style_apple_combobox(combo: QComboBox, dark: bool = None):
    """Apply genuine Apple macOS Pop-Up menu rendering to any QComboBox (no black corners, no Fusion outline)."""
    if not isinstance(combo, QComboBox) or combo.property("_appleComboStyled"):
        return
    if dark is None:
        dark = combo.objectName() == "hudCombo"
    combo.setProperty("_appleComboStyled", True)
    view = QListView(combo)
    view.setObjectName("appleComboViewDark" if dark else "appleComboView")
    view.setFrameShape(QFrame.NoFrame)
    view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    view.setMouseTracking(True)
    view.setSpacing(0)
    view.setUniformItemSizes(True)
    view.setItemDelegate(AppleComboItemDelegate(combo, dark=dark, parent=view))
    if dark:
        view.setStyleSheet(
            "QListView#appleComboViewDark {"
            " background-color: #232832; color: #F3F5F8;"
            " border: 1px solid #3E4656; border-radius: 10px; padding: 5px; outline: 0; }"
            "QListView#appleComboViewDark::viewport { background: transparent; }"
        )
    else:
        view.setStyleSheet(
            "QListView#appleComboView {"
            " background-color: #FFFFFF; color: #1D1D1F;"
            " border: 1px solid #CFD5DF; border-radius: 10px; padding: 5px; outline: 0; }"
            "QListView#appleComboView::viewport { background: transparent; }"
        )
    combo.setView(view)

    container = view.window()
    if container is not None and container is not combo and container is not view:
        container.setObjectName("appleComboContainer")
        container.setWindowFlags(Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        container.setAttribute(Qt.WA_TranslucentBackground, True)
        container.setStyleSheet("QFrame#appleComboContainer { background: transparent; border: 0; }")
        lay = container.layout()
        if lay is not None:
            lay.setContentsMargins(10, 6, 10, 14)
            lay.setSpacing(0)
        flt = _ComboPopupContainerFilter(combo, view, dark=dark)
        container.installEventFilter(flt)
        combo._apple_popup_filter = flt


def style_apple_menu(menu: QMenu):
    """Make QMenu rounded corners clean and transparent on Windows (zero black corners)."""
    if not isinstance(menu, QMenu) or menu.property("_appleMenuStyled"):
        return
    menu.setProperty("_appleMenuStyled", True)
    menu.setWindowFlags(menu.windowFlags() | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
    menu.setAttribute(Qt.WA_TranslucentBackground, True)


class _ApplePopupPolisher(QObject):
    """Application-level event filter ensuring every QComboBox & QMenu gets Apple popup styling automatically."""

    def eventFilter(self, obj, event):
        etype = event.type()
        if etype in (QEvent.Polish, QEvent.Show):
            if isinstance(obj, QComboBox):
                style_apple_combobox(obj)
            elif isinstance(obj, QMenu):
                style_apple_menu(obj)
        return False


def install_apple_popups(root=None):
    """Install global Apple popup polisher on QApplication and immediately style existing widgets."""
    app = QApplication.instance()
    if app is not None and not getattr(app, "_apple_popup_polisher", None):
        polisher = _ApplePopupPolisher(app)
        app.installEventFilter(polisher)
        app._apple_popup_polisher = polisher
    if root is not None:
        for combo in root.findChildren(QComboBox):
            style_apple_combobox(combo)
        for menu in root.findChildren(QMenu):
            style_apple_menu(menu)


class KeyCaptureEdit(QLineEdit):
    """Read-only-style key capture box: focus and press any key combo; Esc cancels, Backspace clears."""
    comboCaptured = Signal(str)

    def __init__(self, placeholder="点击后按按键组合", allow_clear=True, parent=None):
        super().__init__(parent)
        self._combo = ""
        self._capturing = False
        self._allow_clear = allow_clear
        self.setReadOnly(True)
        self.setPlaceholderText(placeholder)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("点击此输入框后直接按下键盘按键或组合键；Esc 取消，Backspace 清除")

    def combo(self) -> str:
        return self._combo

    def set_combo(self, value: str):
        self._combo = canonical_combo(value or "")
        self._capturing = False
        self.setText(format_key_combo(self._combo))

    def mousePressEvent(self, event):
        super().mousePressEvent(event)
        self._capturing = True
        self.setPlaceholderText("请按下按键组合… (Esc 取消)")
        self.setText("")

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        if self._capturing:
            self._capturing = False
            self.setText(format_key_combo(self._combo))

    def keyPressEvent(self, event):
        if not self._capturing:
            return
        if event.key() == Qt.Key_Escape and not event.modifiers():
            self._capturing = False
            self.setText(format_key_combo(self._combo))
            self.clearFocus()
            return
        if self._allow_clear and event.key() == Qt.Key_Backspace and not event.modifiers():
            self._combo = ""
            self._capturing = False
            self.setText("")
            self.comboCaptured.emit("")
            self.clearFocus()
            return
        combo = qt_key_event_to_combo(event)
        if not combo:
            return
        try:
            combo = normalize_key_combo(combo)
        except ValueError:
            return
        self._combo = combo
        self._capturing = False
        self.setText(format_key_combo(combo))
        self.comboCaptured.emit(combo)
        self.clearFocus()


class DraggablePointList(QListWidget):
    """QListWidget supporting drag-and-drop reordering while preserving custom row widgets."""
    orderChanged = Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QAbstractItemView.InternalMove)
        self.setDefaultDropAction(Qt.MoveAction)

    def dropEvent(self, event):
        super().dropEvent(event)
        order = [self.item(i).data(Qt.UserRole) for i in range(self.count())]
        if all(isinstance(idx, int) for idx in order):
            self.orderChanged.emit(order)


class PointRow(QWidget):
    selected = Signal(int)
    enabledChanged = Signal(int, bool)
    testRequested = Signal(int)

    def __init__(self, index, point, coord_mode="screen", parent=None):
        super().__init__(parent)
        self.index = index
        self.setObjectName("pointRow")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 9, 8, 9)
        layout.setSpacing(10)

        order = label(f"{index + 1:02d}", "pointOrder")
        order.setFixedWidth(22)
        order.setAlignment(Qt.AlignCenter)

        self.enabled_check = QCheckBox()
        self.enabled_check.setAccessibleName(f"启用 {point.name}")
        self.enabled_check.setChecked(point.enabled)
        self.enabled_check.setFixedWidth(22)
        self.enabled_check.clicked.connect(lambda value: self.enabledChanged.emit(index, value))

        identity = QVBoxLayout()
        identity.setSpacing(3)
        name_row = QHBoxLayout()
        name_row.setContentsMargins(0, 0, 0, 0)
        name_row.setSpacing(6)
        name = label(point.name, "pointName")
        name.setMinimumWidth(50)
        name.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        name.setToolTip(point.name)
        self.active_badge = label("▶ 执行中", "runningBadge")
        self.active_badge.hide()
        name_row.addWidget(name, 1)
        name_row.addWidget(self.active_badge)

        kind = getattr(point, "action_kind", "click") or "click"
        if kind in ("click", "wheel"):
            prefix = "相对 " if coord_mode != "screen" else ""
            coords_text = f"{prefix}{point.x}, {point.y}"
            if getattr(point, "jitter_px", 0):
                coords_text += f"  ±{point.jitter_px}px"
        elif kind == "key":
            coords_text = f"按键  {format_key_combo(point.key_combo) or '未设置'}"
        elif kind == "text":
            raw = (point.text_value or "").replace("\n", " ")
            coords_text = f"文本  {raw[:18] + ('…' if len(raw) > 18 else '')}" if raw else "文本  空"
        else:
            coords_text = f"脚本  {point.script_name or '未选择'}"
        coords = label(coords_text, "pointCoordinates")
        identity.addLayout(name_row)
        identity.addWidget(coords)

        action_text = describe_point_action(point)
        action = label(action_text, "pointAction")
        action.setFixedWidth(120)
        action.setFixedHeight(26)
        action.setAlignment(Qt.AlignCenter)
        action.setToolTip(action_text)

        low = point.interval_min_ms or point.interval_ms
        high = point.interval_max_ms or point.interval_ms
        interval_text = f"{low} ms" if low == high else f"{low / 1000:g}–{high / 1000:g} s"
        interval = label(interval_text, "pointInterval")
        interval.setFixedWidth(82)
        interval.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        extra_tip = f" · 按下 {point.hold_ms} ms" if getattr(point, "hold_ms", 0) else ""
        interval.setToolTip(f"间隔 {low}～{high} 毫秒{extra_tip}")

        self.test_button = button("", "play", "iconButton", f"测试 {point.name}")
        self.test_button.setFixedSize(28, 28)
        self.test_button.setAccessibleName(f"测试 {point.name}")
        self.test_button.clicked.connect(lambda: self.testRequested.emit(index))

        layout.addWidget(order)
        layout.addWidget(self.enabled_check)
        layout.addLayout(identity, 1)
        layout.addWidget(action)
        layout.addWidget(interval)
        layout.addWidget(self.test_button)
        for child in (order, name, self.active_badge, coords, action, interval):
            child.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setProperty("pointEnabled", point.enabled)
        self.setProperty("runningActive", False)

    def mousePressEvent(self, event):
        self.selected.emit(self.index)
        super().mousePressEvent(event)

    def set_locked(self, locked):
        self.enabled_check.setEnabled(not locked)
        self.test_button.setEnabled(not locked)

    def set_running_active(self, active: bool):
        if bool(self.property("runningActive")) == bool(active):
            return
        self.setProperty("runningActive", bool(active))
        self.active_badge.setVisible(bool(active))
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()


class TargetPreview(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.point = None
        self.coord_mapper = None
        self.setFixedHeight(56)

    def set_point(self, point, coord_mapper=None):
        self.point = point
        self.coord_mapper = coord_mapper
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor("#DFE3EA"), 1))
        painter.setBrush(QColor("#F3F5F8"))
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.drawRoundedRect(rect, 8, 8)
        screens = QApplication.screens()
        if not screens:
            return
        bounds = screens[0].geometry()
        for screen in screens[1:]:
            bounds = bounds.united(screen.geometry())
        scale = min((rect.width() - 28) / bounds.width(), (rect.height() - 18) / bounds.height())
        origin = QPointF(rect.center().x() - bounds.width() * scale / 2,
                         rect.center().y() - bounds.height() * scale / 2)
        for screen in screens:
            geo = screen.geometry()
            monitor = QRectF(origin.x() + (geo.x() - bounds.x()) * scale,
                             origin.y() + (geo.y() - bounds.y()) * scale,
                             geo.width() * scale, geo.height() * scale)
            painter.setPen(QPen(QColor("#CFD5DF"), 1))
            painter.setBrush(QColor("#FFFFFF"))
            painter.drawRoundedRect(monitor, 4, 4)
        if self.point and (getattr(self.point, "action_kind", "click") or "click") in ("click", "wheel"):
            from Util.Screen import physical_to_logical
            if self.coord_mapper and self.coord_mapper.requires_window:
                mapped = self.coord_mapper.to_screen(self.point.x, self.point.y)
                if mapped is None:
                    return
                px, py = mapped
            else:
                px, py = self.point.x, self.point.y
            logical = physical_to_logical(px, py)
            x = origin.x() + (logical.x() - bounds.x()) * scale
            y = origin.y() + (logical.y() - bounds.y()) * scale
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(0, 102, 204, 34))
            painter.drawEllipse(QPointF(x, y), 9.5, 9.5)
            painter.setPen(QPen(QColor("#0066CC"), 1.4))
            painter.setBrush(QColor(0, 102, 204, 52))
            painter.drawEllipse(QPointF(x, y), 5.5, 5.5)
            painter.drawLine(QPointF(x - 10, y), QPointF(x + 10, y))
            painter.drawLine(QPointF(x, y - 10), QPointF(x, y + 10))


class FloatingControlWindow(QWidget):
    """Liquid-Glass inspired dark translucent floating control capsule."""

    def __init__(self, owner):
        super().__init__(None, Qt.Tool | Qt.WindowStaysOnTopHint | Qt.FramelessWindowHint)
        self.owner = owner
        self.drag_offset = None
        self.setWindowTitle("点巡 · 悬浮控制")
        self.setObjectName("floatingWindow")
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setStyleSheet(WORKBENCH_STYLE)
        self.setFixedSize(824, 60)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 9, 12, 9)
        layout.setSpacing(9)

        self.status_dot = label("●", "floatDot")
        self.status_dot.setFixedWidth(14)
        self.status_dot.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.status_dot)

        self.profile_combo = QComboBox()
        self.profile_combo.setObjectName("hudCombo")
        self.profile_combo.setMinimumWidth(98)
        self.profile_combo.setMaximumWidth(130)
        self.profile_combo.setToolTip("快速切换连点方案")
        self.profile_combo.activated.connect(self._on_profile_selected)
        layout.addWidget(self.profile_combo)

        self.var_combo = QComboBox()
        self.var_combo.setObjectName("hudCombo")
        self.var_combo.setMinimumWidth(92)
        self.var_combo.setMaximumWidth(124)
        self.var_combo.setToolTip("快速切换场景变量（运行中可实时热切换方案）")
        self.var_combo.activated.connect(self._on_var_selected)
        self.var_combo.hide()
        layout.addWidget(self.var_combo)

        sep = QFrame()
        sep.setObjectName("hudDivider")
        sep.setFixedSize(1, 24)
        layout.addWidget(sep)

        copy_layout = QVBoxLayout()
        copy_layout.setContentsMargins(0, 0, 0, 0)
        copy_layout.setSpacing(1)
        self.status_label = label("准备就绪", "hudTitle")
        self.status_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.detail_label = label("", "hudDetail")
        self.detail_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        copy_layout.addWidget(self.status_label)
        copy_layout.addWidget(self.detail_label)
        layout.addLayout(copy_layout, 1)

        self.stop_button = button("停止", "stop", "hudDanger")
        self.start_button = button("开始", "play", "hudPrimary")
        self.start_button.setMinimumWidth(112)
        self.expand_button = button("工作台", "window", "hudGhost")
        layout.addWidget(self.stop_button)
        layout.addWidget(self.start_button)
        layout.addWidget(self.expand_button)

        self.start_button.clicked.connect(owner.toggle_multiclick_start)
        self.stop_button.clicked.connect(owner.stop_multiclick)
        self.expand_button.clicked.connect(owner.restore_workbench)
        self._quick_var_name = ""
        install_apple_popups(self)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        outer = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        path = QPainterPath()
        path.addRoundedRect(outer, 16, 16)
        # Translucent dark obsidian capsule approximating Liquid Glass functional layer
        painter.fillPath(path, QColor(28, 32, 40, 244))
        # Subtle outer hairline rim + top specular edge highlight
        painter.setPen(QPen(QColor(255, 255, 255, 36), 1.0))
        painter.drawPath(path)
        inner_top = QRectF(outer.left() + 14, outer.top() + 1.0, outer.width() - 28, 1.0)
        painter.setPen(QPen(QColor(255, 255, 255, 58), 1.0))
        painter.drawLine(inner_top.topLeft(), inner_top.topRight())

    def _on_profile_selected(self, index):
        name = self.profile_combo.itemData(index)
        if name:
            self.owner.load_selected_multiclick_profile(name)

    def _on_var_selected(self, index):
        value = self.var_combo.itemData(index)
        if self._quick_var_name and value is not None:
            self.owner.set_scene_variable(self._quick_var_name, value)

    def sync(self):
        blocker = QSignalBlocker(self.profile_combo)
        names = list(self.owner.multiclick_profiles.keys())
        existing = [self.profile_combo.itemData(i) for i in range(self.profile_combo.count())]
        if existing != names:
            self.profile_combo.clear()
            for name in names:
                self.profile_combo.addItem(name, name)
        active = getattr(self.owner, "running_profile_name", "") or self.owner.active_profile_name
        idx = self.profile_combo.findData(active)
        if idx >= 0:
            self.profile_combo.setCurrentIndex(idx)
        del blocker
        self.profile_combo.setEnabled(self.owner.profile_list_widget.isEnabled())

        var_name, presets = self.owner.primary_quick_variable()
        self._quick_var_name = var_name
        if var_name and presets:
            var_blocker = QSignalBlocker(self.var_combo)
            items = [(f"{var_name}: {v}", v) for v in presets]
            cur_items = [(self.var_combo.itemText(i), self.var_combo.itemData(i)) for i in range(self.var_combo.count())]
            if cur_items != items:
                self.var_combo.clear()
                for text, val in items:
                    self.var_combo.addItem(text, val)
            cur_val = self.owner.scene_variables.get(var_name, "")
            v_idx = self.var_combo.findData(cur_val)
            if v_idx >= 0:
                self.var_combo.setCurrentIndex(v_idx)
            del var_blocker
            self.var_combo.setToolTip(f"快捷切换变量「{var_name}」（运行中实时生效）")
            self.var_combo.show()
        else:
            self.var_combo.hide()

        self.status_dot.setText(self.owner.runtime_dot.text())
        state_name = str(self.owner.status_capsule.property("statusState") or "ready")
        dot_color = {
            "error": "#FF6961",
            "running": "#32D74B",
            "paused": "#FFD60A",
        }.get(state_name, "#5AC8FA")
        self.status_dot.setStyleSheet(f"color: {dot_color}; background: transparent;")

        self.status_label.setText(self.owner.runtime_title.text())
        self.status_label.setToolTip(self.owner.runtime_title.text())
        self.detail_label.setText(self.owner.runtime_detail.text())
        self.detail_label.setToolTip(self.owner.runtime_detail.text())
        self.start_button.setText(self.owner.bt_multiclick_start.text())
        self.start_button.setIcon(self.owner.bt_multiclick_start.icon())
        self.start_button.setEnabled(self.owner.bt_multiclick_start.isEnabled())
        self.stop_button.setEnabled(self.owner.bt_multiclick_stop.isEnabled())

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event):
        if self.drag_offset is not None and event.buttons() & Qt.LeftButton:
            self.move(event.globalPosition().toPoint() - self.drag_offset)

    def mouseReleaseEvent(self, event):
        self.drag_offset = None

    def closeEvent(self, event):
        if not self.owner.closing:
            event.ignore()
            self.owner.restore_workbench()
        else:
            event.accept()


def build_workbench(owner):
    owner.resize(1240, 790)
    owner.setMinimumSize(1020, 680)
    owner.setStyleSheet(WORKBENCH_STYLE)
    owner.centralwidget = QWidget(owner)
    owner.setCentralWidget(owner.centralwidget)

    root = QVBoxLayout(owner.centralwidget)
    root.setContentsMargins(0, 0, 0, 0)
    root.setSpacing(0)

    # --- Unified Top Toolbar (Apple macOS Toolbar Pattern) ---
    # Leading: Sidebar toggle + Active Profile Title + Save status + Profile Menu
    # Center:  Live Telemetry Status Capsule (never lost at window bottom!)
    # Trailing: Update pill + Log + Float + Inspector toggle | Stop + Primary Start
    header = QFrame()
    header.setObjectName("appHeader")
    header.setFixedHeight(58)
    header_layout = QHBoxLayout(header)
    header_layout.setContentsMargins(12, 7, 14, 7)
    header_layout.setSpacing(8)

    owner.bt_toggle_sidebar = button("", "sidebar", "toolbarIcon", "显示 / 隐藏侧边栏 (Ctrl+Alt+S)")
    owner.bt_toggle_sidebar.setFixedSize(32, 32)
    owner.bt_toggle_sidebar.setCheckable(True)
    owner.bt_toggle_sidebar.setChecked(True)
    header_layout.addWidget(owner.bt_toggle_sidebar)

    title_group = QVBoxLayout()
    title_group.setContentsMargins(2, 0, 0, 0)
    title_group.setSpacing(1)
    title_row = QHBoxLayout()
    title_row.setContentsMargins(0, 0, 0, 0)
    title_row.setSpacing(6)
    owner.workbench_task_title = label("默认方案", "taskTitle")
    owner.workbench_task_title.setMaximumWidth(210)
    owner.title_label = owner.workbench_task_title
    owner.save_status_label = label("✓ 已保存", "saveStatus")
    title_row.addWidget(owner.workbench_task_title)
    title_row.addWidget(owner.save_status_label)
    owner.breadcrumb_label = label("自动点击", "breadcrumb")
    owner.subtitle_label = owner.breadcrumb_label
    title_group.addLayout(title_row)
    title_group.addWidget(owner.breadcrumb_label)
    header_layout.addLayout(title_group)

    owner.bt_profile_more = button("", "dots", "toolbarIcon", "方案操作（复制、重命名、导出、删除）")
    owner.bt_profile_more.setFixedSize(30, 30)
    header_layout.addWidget(owner.bt_profile_more)

    header_layout.addStretch(1)

    # Center Signature Element: Live Telemetry Status Capsule
    owner.status_capsule = QFrame()
    owner.status_capsule.setObjectName("statusCapsule")
    owner.status_capsule.setProperty("statusState", "ready")
    owner.status_capsule.setFixedHeight(42)
    owner.status_capsule.setMinimumWidth(250)
    owner.status_capsule.setMaximumWidth(400)
    capsule_layout = QHBoxLayout(owner.status_capsule)
    capsule_layout.setContentsMargins(12, 4, 14, 4)
    capsule_layout.setSpacing(9)
    owner.runtime_dot = label("●", "runtimeDot")
    owner.runtime_dot.setFixedWidth(14)
    owner.runtime_dot.setAlignment(Qt.AlignCenter)
    capsule_layout.addWidget(owner.runtime_dot)
    runtime_copy = QVBoxLayout()
    runtime_copy.setContentsMargins(0, 0, 0, 0)
    runtime_copy.setSpacing(1)
    owner.runtime_title = label("等待添加点位", "runtimeTitle")
    owner.runtime_title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    owner.tnumrd = owner.runtime_title
    owner.runtime_detail = label("添加并启用一个点位后即可开始", "runtimeDetail")
    owner.runtime_detail.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    runtime_copy.addWidget(owner.runtime_title)
    runtime_copy.addWidget(owner.runtime_detail)
    capsule_layout.addLayout(runtime_copy, 1)
    header_layout.addWidget(owner.status_capsule, 2)

    header_layout.addStretch(1)

    # Trailing Utility + Primary Transport Controls
    owner.bt_update_notice = button("发现新版本", "up", "updatePill", "点击查看新版本详情并前往下载")
    owner.bt_update_notice.hide()
    owner.bt_workbench_log = button("记录", "log", "toolbarButton", "查看运行记录")
    owner.bt_workbench_float = button("悬浮", "float", "toolbarButton", "切换至悬浮控制胶囊")
    owner.bt_toggle_inspector = button("", "inspector", "toolbarIcon", "显示 / 隐藏右侧检查器 (Ctrl+Alt+I)")
    owner.bt_toggle_inspector.setFixedSize(32, 32)
    owner.bt_toggle_inspector.setCheckable(True)
    owner.bt_toggle_inspector.setChecked(True)

    owner.bt_multiclick_stop = button("停止  F8", "stop", "dangerButton")
    owner.bt_multiclick_start = button("开始运行  F7", "play", "primaryButton")
    owner.bt_multiclick_start.setMinimumWidth(124)

    header_layout.addWidget(owner.bt_update_notice)
    header_layout.addWidget(owner.bt_workbench_log)
    header_layout.addWidget(owner.bt_workbench_float)
    header_layout.addWidget(owner.bt_toggle_inspector)
    header_layout.addWidget(_toolbar_divider())
    header_layout.addWidget(owner.bt_multiclick_stop)
    header_layout.addWidget(owner.bt_multiclick_start)
    root.addWidget(header)

    # --- Main Stacked Pages (Workbench / Script Recorder) ---
    owner.pages = QStackedWidget()
    owner.click_tab = QWidget()
    owner.script_tab = QWidget()
    owner.pages.addWidget(owner.click_tab)
    owner.pages.addWidget(owner.script_tab)
    root.addWidget(owner.pages, 1)

    body = QHBoxLayout(owner.click_tab)
    body.setContentsMargins(0, 0, 0, 0)
    body.setSpacing(0)

    owner.workbench_splitter = QSplitter(Qt.Horizontal)
    owner.workbench_splitter.setObjectName("workbenchSplitter")
    owner.workbench_splitter.setHandleWidth(1)
    owner.workbench_splitter.setChildrenCollapsible(False)
    body.addWidget(owner.workbench_splitter)

    # --- Pane 1: Collapsible Sidebar (macOS Source List, top-aligned per HIG) ---
    sidebar = QFrame()
    sidebar.setObjectName("profileSidebar")
    sidebar.setMinimumWidth(196)
    sidebar.setMaximumWidth(280)
    owner.sidebar_frame = sidebar
    side = QVBoxLayout(sidebar)
    side.setContentsMargins(12, 14, 12, 14)
    side.setSpacing(8)

    heading = QHBoxLayout()
    heading.setContentsMargins(4, 0, 0, 0)
    heading.addWidget(label("方案", "sideSectionTitle"))
    heading.addStretch()
    owner.bt_profile_new = button("", "plus", "iconButton", "新建方案")
    owner.bt_profile_new.setFixedSize(26, 26)
    heading.addWidget(owner.bt_profile_new)
    side.addLayout(heading)

    owner.profile_list_widget = QListWidget()
    owner.profile_list_widget.setObjectName("profileList")
    owner.profile_list_widget.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    owner.profile_list_widget.setSpacing(2)
    side.addWidget(owner.profile_list_widget)

    # Contextual guidance or quick scene variable card (upper-middle, never bottom-trapped)
    owner.side_guide_box = QFrame()
    owner.side_guide_box.setObjectName("sideSceneCard")
    guide_layout = QVBoxLayout(owner.side_guide_box)
    guide_layout.setContentsMargins(11, 10, 11, 10)
    guide_layout.setSpacing(4)
    guide_layout.addWidget(label("从一个点位开始", "sideHeading"))
    guide_note = label("添加坐标或动作，设好节奏后点击右上角运行。", "sideNote")
    guide_note.setWordWrap(True)
    guide_layout.addWidget(guide_note)
    side.addWidget(owner.side_guide_box)

    owner.side_scene_card = QFrame()
    owner.side_scene_card.setObjectName("sideSceneCard")
    scene_layout = QVBoxLayout(owner.side_scene_card)
    scene_layout.setContentsMargins(11, 10, 11, 10)
    scene_layout.setSpacing(6)
    owner.side_scene_title = label("快捷场景变量", "sideHeading")
    owner.side_scene_summary = label("", "sideNote")
    owner.side_scene_summary.setWordWrap(True)
    owner.side_var_key = QComboBox()
    owner.side_var_key.setObjectName("sidebarCombo")
    owner.side_var_val = QComboBox()
    owner.side_var_val.setObjectName("sidebarCombo")
    owner.side_var_val.setEditable(True)
    owner.side_var_val.setToolTip("直接选择预设值或回车输入新值（运行中可实时切换）")
    scene_layout.addWidget(owner.side_scene_title)
    scene_layout.addWidget(owner.side_var_key)
    scene_layout.addWidget(owner.side_var_val)
    scene_layout.addWidget(owner.side_scene_summary)
    owner.side_scene_card.hide()
    side.addWidget(owner.side_scene_card)

    side_sep = QFrame()
    side_sep.setObjectName("sideDivider")
    side_sep.setFixedHeight(1)
    side.addSpacing(4)
    side.addWidget(side_sep)
    side.addSpacing(2)

    tools_heading = QHBoxLayout()
    tools_heading.setContentsMargins(4, 0, 0, 0)
    tools_heading.addWidget(label("工作区与工具", "sideSectionTitle"))
    tools_heading.addStretch()
    side.addLayout(tools_heading)

    owner.bt_scene_rules = button("变量与切换规则", "rules", "sideButton")
    owner.bt_script_page = button("脚本录制与运行", "mouse", "sideButton")
    owner.bt_settings = button("运行与快捷键设置", "key", "sideButton")
    owner.bt_help = button("使用说明", "help", "sideButton")
    for item in (owner.bt_scene_rules, owner.bt_script_page, owner.bt_settings):
        side.addWidget(item)

    io_row = QHBoxLayout()
    io_row.setContentsMargins(0, 2, 0, 0)
    io_row.setSpacing(6)
    owner.bt_profile_import = button("导入", "import", "sideCompactButton", "从 JSON5 文件导入方案")
    owner.bt_workbench_export = button("导出", "export", "sideCompactButton", "将当前方案导出为 JSON5")
    io_row.addWidget(owner.bt_profile_import, 1)
    io_row.addWidget(owner.bt_workbench_export, 1)
    side.addLayout(io_row)
    side.addWidget(owner.bt_help)

    # Stretch at bottom so critical controls never sit near the window's bottom edge (HIG Sidebars)
    side.addStretch(1)
    owner.workbench_splitter.addWidget(sidebar)

    # --- Pane 2: Action Sequence Canvas ---
    editor = QWidget()
    editor.setObjectName("editorCanvas")
    editor.setMinimumWidth(470)
    owner.editor_frame = editor
    edit = QVBoxLayout(editor)
    edit.setContentsMargins(20, 14, 20, 12)
    edit.setSpacing(10)

    # Inline Canvas Action Strip (subordinate to toolbar's single primary Run button)
    toolbar = QHBoxLayout()
    toolbar.setSpacing(8)
    owner.bt_multiclick_pick = button("添加点位  F4", "plus", "secondaryAccentButton")
    owner.bt_multiclick_mark = button("预览点位", "target")
    owner.bt_point_more = button("更多动作", "dots", tooltip="添加键盘/滚轮/文本/脚本或批量修改")
    owner.bt_undo = button("撤销", "undo", "ghostButton", "撤销编辑 · Ctrl+Z")
    toolbar.addWidget(owner.bt_multiclick_pick)
    toolbar.addWidget(owner.bt_multiclick_mark)
    toolbar.addWidget(owner.bt_point_more)
    toolbar.addStretch()
    toolbar.addWidget(owner.bt_undo)
    edit.addLayout(toolbar)

    # Grouped Execution Options Pill Bar
    options = QFrame()
    options.setObjectName("runOptions")
    options_outer = QVBoxLayout(options)
    options_outer.setContentsMargins(12, 8, 10, 8)
    options_outer.setSpacing(6)

    options_layout = QHBoxLayout()
    options_layout.setContentsMargins(0, 0, 0, 0)
    options_layout.setSpacing(5)
    owner.choice_multiclick_mode = QComboBox()
    owner.choice_multiclick_mode.setObjectName("plainCombo")
    owner.choice_multiclick_mode.setSizeAdjustPolicy(QComboBox.AdjustToContents)
    for value, title in MODE_LABELS.items():
        owner.choice_multiclick_mode.addItem(title, value)
    owner.choice_run_limit = QComboBox()
    owner.choice_run_limit.setObjectName("plainCombo")
    owner.choice_run_limit.setSizeAdjustPolicy(QComboBox.AdjustToContents)
    for text, value in (("手动停止", "none"), ("完成轮数", "rounds"),
                        ("点击次数", "clicks"), ("运行时长", "duration"), ("组合条件", "custom")):
        owner.choice_run_limit.addItem(text, value)
    owner.spin_run_limit = QSpinBox()
    owner.spin_run_limit.setObjectName("compactSpin")
    owner.spin_run_limit.setRange(1, 9999999)
    owner.spin_run_limit.setButtonSymbols(QAbstractSpinBox.NoButtons)
    owner.spin_run_limit.setMaximumWidth(68)
    owner.choice_coord_mode = QComboBox()
    owner.choice_coord_mode.setObjectName("plainCombo")
    owner.choice_coord_mode.setSizeAdjustPolicy(QComboBox.AdjustToContents)
    for value, text in COORD_MODE_LABELS.items():
        owner.choice_coord_mode.addItem(text, value)
    owner.choice_coord_mode.setToolTip("选择绝对屏幕坐标，或绑定目标窗口使用相对/等比坐标")
    owner.check_auto_switch = QCheckBox("按规则切换")
    owner.check_auto_switch.setToolTip("启用后，运行时会根据变量、前台窗口、时段或像素颜色自动切换方案")
    owner.bt_run_options = button("", "settings", "iconButton", "打开运行设置")
    owner.bt_run_options.setFixedSize(28, 28)

    options_layout.addWidget(label("执行", "optionLabel"))
    options_layout.addWidget(owner.choice_multiclick_mode)
    options_layout.addSpacing(4)
    options_layout.addWidget(label("结束", "optionLabel"))
    options_layout.addWidget(owner.choice_run_limit)
    options_layout.addWidget(owner.spin_run_limit)
    options_layout.addSpacing(4)
    options_layout.addWidget(label("坐标", "optionLabel"))
    options_layout.addWidget(owner.choice_coord_mode)
    options_layout.addStretch()
    options_layout.addWidget(owner.check_auto_switch)
    options_layout.addWidget(owner.bt_run_options)
    options_outer.addLayout(options_layout)

    # Contextual bound-window row (visible when coord_mode != "screen")
    owner.window_bind_bar = QWidget()
    owner.window_bind_bar.setObjectName("windowBindBar")
    wb_layout = QHBoxLayout(owner.window_bind_bar)
    wb_layout.setContentsMargins(0, 4, 0, 0)
    wb_layout.setSpacing(8)
    owner.window_bind_label = label("未绑定目标窗口", "smallNote")
    owner.window_bind_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    owner.bt_pick_window = button("拾取目标窗口", "window")
    owner.bt_pick_window.setMaximumHeight(28)
    wb_layout.addWidget(label("目标窗口", "optionLabel"))
    wb_layout.addWidget(owner.window_bind_label, 1)
    wb_layout.addWidget(owner.bt_pick_window)
    owner.window_bind_bar.hide()
    options_outer.addWidget(owner.window_bind_bar)
    edit.addWidget(options)

    # Action Sequence Header
    list_head = QHBoxLayout()
    list_head.setContentsMargins(10, 2, 42, 0)
    list_head.setSpacing(10)
    owner.workbench_point_count = label("点位 / 动作", "listColumnHeader")
    list_head.addWidget(owner.workbench_point_count, 1)
    action_head = label("动作", "listColumnHeader")
    action_head.setFixedWidth(120)
    action_head.setAlignment(Qt.AlignCenter)
    interval_head = label("间隔", "listColumnHeader")
    interval_head.setFixedWidth(82)
    interval_head.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
    list_head.addWidget(action_head)
    list_head.addWidget(interval_head)
    edit.addLayout(list_head)

    owner.point_stack = QStackedWidget()
    owner.point_list_widget = DraggablePointList()
    owner.point_list_widget.setObjectName("pointList")
    owner.point_list_widget.setSpacing(4)
    owner.point_list_widget.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

    owner.empty_page = QWidget()
    empty_layout = QVBoxLayout(owner.empty_page)
    empty_layout.setSpacing(8)
    empty_layout.addStretch()
    empty_symbol = label("")
    empty_symbol.setPixmap(icon("target", "#0066CC").pixmap(44, 44))
    empty_symbol.setAlignment(Qt.AlignCenter)
    empty_layout.addWidget(empty_symbol)
    empty_layout.addWidget(label("添加第一个自动化动作", "emptyTitle"), 0, Qt.AlignCenter)
    empty_layout.addWidget(label("在屏幕上拾取点击位置，或从“更多动作”添加键盘、滚轮与文本。", "mutedText"), 0, Qt.AlignCenter)
    owner.bt_empty_add = button("添加点位", "plus", "secondaryAccentButton")
    empty_layout.addSpacing(4)
    empty_layout.addWidget(owner.bt_empty_add, 0, Qt.AlignCenter)
    empty_layout.addStretch(2)
    owner.point_stack.addWidget(owner.point_list_widget)
    owner.point_stack.addWidget(owner.empty_page)
    edit.addWidget(owner.point_stack, 1)

    edit.addWidget(label("选中行即可在右侧检查器编辑 · 拖拽行调整顺序 · Delete 删除选中项", "listFootnote"))
    owner.workbench_splitter.addWidget(editor)

    # --- Pane 3: Collapsible Grouped Inspector (macOS Inspector Cards) ---
    owner.inspector_scroll = QScrollArea()
    owner.inspector_scroll.setObjectName("inspectorScroll")
    owner.inspector_scroll.setWidgetResizable(True)
    owner.inspector_scroll.setFrameShape(QFrame.NoFrame)
    owner.inspector_scroll.setMinimumWidth(292)
    owner.inspector_scroll.setMaximumWidth(380)

    inspector = QWidget()
    inspector.setObjectName("inspector")
    inspect = QVBoxLayout(inspector)
    inspect.setContentsMargins(12, 10, 12, 10)
    inspect.setSpacing(7)

    inspector_heading = QHBoxLayout()
    inspector_heading.setContentsMargins(2, 0, 2, 0)
    inspector_heading.addWidget(label("检查器", "inspectorTitle"))
    inspector_heading.addStretch()
    owner.inspector_badge = label("—", "pointBadge")
    inspector_heading.addWidget(owner.inspector_badge)
    inspect.addLayout(inspector_heading)

    # Card 1: Action & Target
    card_action, ca = _inspector_card("动作与目标")
    owner.edit_point_name = QLineEdit()
    owner.edit_point_name.setMaxLength(60)
    owner.choice_point_action_kind = QComboBox()
    for value, text in ACTION_KIND_LABELS.items():
        owner.choice_point_action_kind.addItem(text, value)
    name_kind_row = QHBoxLayout()
    name_kind_row.setSpacing(8)
    name_kind_row.addWidget(field("名称", owner.edit_point_name), 3)
    name_kind_row.addWidget(field("动作类型", owner.choice_point_action_kind), 2)
    ca.addLayout(name_kind_row)

    owner.spin_point_x = QSpinBox()
    owner.spin_point_y = QSpinBox()
    for spin in (owner.spin_point_x, owner.spin_point_y):
        spin.setRange(-100000, 100000)
        spin.setButtonSymbols(QAbstractSpinBox.NoButtons)
    owner.bt_repick_point = button("", "target", "iconButton", "在屏幕上重新拾取此点位坐标")
    owner.bt_repick_point.setFixedSize(32, 32)
    owner.group_coords = QWidget()
    owner.group_coords.setObjectName("fieldContainer")
    coord_pair = QHBoxLayout(owner.group_coords)
    coord_pair.setContentsMargins(0, 0, 0, 0)
    coord_pair.setSpacing(8)
    coord_pair.addWidget(field("X 坐标", owner.spin_point_x), 1)
    coord_pair.addWidget(field("Y 坐标", owner.spin_point_y), 1)
    coord_pair.addWidget(owner.bt_repick_point, 0, Qt.AlignBottom)
    ca.addWidget(owner.group_coords)

    owner.choice_point_button = QComboBox()
    owner.choice_point_type = QComboBox()
    for value, text in BUTTON_LABELS.items():
        owner.choice_point_button.addItem(text, value)
    for value, text in CLICK_LABELS.items():
        owner.choice_point_type.addItem(text, value)
    owner.group_click = QWidget()
    owner.group_click.setObjectName("fieldContainer")
    click_pair = QHBoxLayout(owner.group_click)
    click_pair.setContentsMargins(0, 0, 0, 0)
    click_pair.setSpacing(8)
    click_pair.addWidget(field("鼠标按键", owner.choice_point_button), 1)
    click_pair.addWidget(field("点击类型", owner.choice_point_type), 1)
    ca.addWidget(owner.group_click)

    owner.edit_point_key = KeyCaptureEdit("点击后按下按键或组合键")
    owner.group_key = field("按键组合（点击录入）", owner.edit_point_key)
    owner.group_key.hide()
    ca.addWidget(owner.group_key)

    owner.choice_wheel_dir = QComboBox()
    owner.choice_wheel_dir.addItem("向下滚动", -1)
    owner.choice_wheel_dir.addItem("向上滚动", 1)
    owner.spin_wheel_steps = QSpinBox()
    owner.spin_wheel_steps.setRange(1, 50)
    owner.spin_wheel_steps.setSuffix(" 格")
    owner.spin_wheel_steps.setButtonSymbols(QAbstractSpinBox.NoButtons)
    owner.group_wheel = QWidget()
    owner.group_wheel.setObjectName("fieldContainer")
    wheel_pair = QHBoxLayout(owner.group_wheel)
    wheel_pair.setContentsMargins(0, 0, 0, 0)
    wheel_pair.setSpacing(8)
    wheel_pair.addWidget(field("滚轮方向", owner.choice_wheel_dir), 1)
    wheel_pair.addWidget(field("滚动步数", owner.spin_wheel_steps), 1)
    owner.group_wheel.hide()
    ca.addWidget(owner.group_wheel)

    owner.edit_point_text = QLineEdit()
    owner.edit_point_text.setPlaceholderText("输入要自动键入的文字内容")
    owner.group_text = field("输入文本（不覆盖剪贴板）", owner.edit_point_text)
    owner.group_text.hide()
    ca.addWidget(owner.group_text)

    owner.choice_point_script = QComboBox()
    owner.group_script = field("执行录制脚本", owner.choice_point_script)
    owner.group_script.hide()
    ca.addWidget(owner.group_script)
    inspect.addWidget(card_action)

    # Card 2: Timing & Humanization
    card_timing, ct = _inspector_card("节奏与拟真")
    owner.spin_point_min = QSpinBox()
    owner.spin_point_max = QSpinBox()
    for spin in (owner.spin_point_min, owner.spin_point_max):
        spin.setRange(1, 999999)
        spin.setSuffix(" ms")
        spin.setButtonSymbols(QAbstractSpinBox.NoButtons)
    interval_pair = QHBoxLayout()
    interval_pair.setSpacing(8)
    interval_pair.addWidget(field("最小间隔", owner.spin_point_min), 1)
    interval_pair.addWidget(field("最大间隔", owner.spin_point_max), 1)
    ct.addLayout(interval_pair)

    owner.spin_point_jitter = QSpinBox()
    owner.spin_point_jitter.setRange(0, 500)
    owner.spin_point_jitter.setSuffix(" px")
    owner.spin_point_jitter.setButtonSymbols(QAbstractSpinBox.NoButtons)
    owner.spin_point_jitter.setToolTip("每次点击在坐标 ±N 像素内随机抖动，0 表示精确点击")
    owner.spin_point_hold = QSpinBox()
    owner.spin_point_hold.setRange(0, 10000)
    owner.spin_point_hold.setSuffix(" ms")
    owner.spin_point_hold.setButtonSymbols(QAbstractSpinBox.NoButtons)
    owner.spin_point_hold.setToolTip("按下保持时间，0 表示按下后立即抬起")
    owner.group_humanize = QWidget()
    owner.group_humanize.setObjectName("fieldContainer")
    hum_pair = QHBoxLayout(owner.group_humanize)
    hum_pair.setContentsMargins(0, 0, 0, 0)
    hum_pair.setSpacing(8)
    owner.field_point_jitter = field("随机偏移", owner.spin_point_jitter)
    owner.field_point_hold = field("按下时长", owner.spin_point_hold)
    hum_pair.addWidget(owner.field_point_jitter, 1)
    hum_pair.addWidget(owner.field_point_hold, 1)
    ct.addWidget(owner.group_humanize)

    interval_note = label("相同则固定间隔，不同则随机等待。", "smallNote")
    interval_note.setWordWrap(True)
    ct.addWidget(interval_note)
    inspect.addWidget(card_timing)

    # Card 3: Target Preview Map
    owner.group_preview, cp = _inspector_card("屏幕位置示意")
    owner.target_preview = TargetPreview()
    cp.addWidget(owner.target_preview)
    inspect.addWidget(owner.group_preview)

    # Inspector Row Operations (uniform sizing per HIG Buttons › Style)
    owner.bt_inspector_test = button("测试此动作", "target")
    inspect.addWidget(owner.bt_inspector_test)

    row_move = QHBoxLayout()
    row_move.setSpacing(8)
    owner.bt_point_up = button("上移", "up")
    owner.bt_point_down = button("下移", "down")
    row_move.addWidget(owner.bt_point_up, 1)
    row_move.addWidget(owner.bt_point_down, 1)
    inspect.addLayout(row_move)

    row_edit = QHBoxLayout()
    row_edit.setSpacing(8)
    owner.bt_point_copy = button("复制", "copy")
    owner.bt_point_delete = button("删除点位", name="dangerButton")
    row_edit.addWidget(owner.bt_point_copy, 1)
    row_edit.addWidget(owner.bt_point_delete, 1)
    inspect.addLayout(row_edit)

    inspect.addStretch(1)
    owner.inspector_scroll.setWidget(inspector)
    owner.workbench_splitter.addWidget(owner.inspector_scroll)

    owner.workbench_splitter.setStretchFactor(0, 0)
    owner.workbench_splitter.setStretchFactor(1, 1)
    owner.workbench_splitter.setStretchFactor(2, 0)
    owner.workbench_splitter.setSizes([226, 696, 318])
    install_apple_popups(owner)


WORKBENCH_STYLE = """
/* === Apple HIG Calibrated Instrument Tokens ===
 * Canvas: #FFFFFF | Sidebar: #F3F4F6 | Inspector: #F6F7F9 | Toolbar: #F8F9FB
 * Ink: #1D1D1F (16.8:1) | Secondary: #4A515B (8.0:1) | Caption: #59616D (6.3:1)
 * Accent: #0066CC (5.57:1 w/ white) | Active: #146C38 | Destructive: #C62828 (5.62:1)
 */
QMainWindow, QDialog, QWidget {
    background: #FFFFFF;
    color: #1D1D1F;
    font-family: "Microsoft YaHei UI", "Segoe UI";
    font-size: 13px;
}
QLabel { background: transparent; border: 0; }
QWidget#fieldContainer, QWidget#windowBindBar { background: transparent; }

/* Native Menu Bar (macOS-clean minimal top menu) */
QMenuBar {
    background: #F8F9FB;
    color: #1D1D1F;
    border-bottom: 1px solid #E6E8EE;
    padding: 2px 8px;
    font-size: 12.5px;
}
QMenuBar::item {
    background: transparent;
    padding: 4px 10px;
    border-radius: 5px;
}
QMenuBar::item:selected, QMenuBar::item:pressed {
    background: #E5E9F0;
    color: #1D1D1F;
}
QMenu {
    background: #FFFFFF;
    color: #1D1D1F;
    border: 1px solid #D3D8E2;
    border-radius: 10px;
    padding: 6px;
    font-size: 13px;
}
QMenu::item {
    padding: 6px 26px 6px 12px;
    border-radius: 6px;
    margin: 1px 0;
}
QMenu::item:selected {
    background: #0066CC;
    color: #FFFFFF;
}
QMenu::item:disabled {
    color: #8C94A0;
}
QMenu::separator {
    height: 1px;
    background: #E6E8EE;
    margin: 5px 10px;
}

/* Unified Top Toolbar */
QFrame#appHeader {
    background: #F8F9FB;
    border-bottom: 1px solid #E2E5EC;
}
QFrame#toolbarDivider { background: #D8DCE3; }

QLabel#taskTitle {
    font-size: 16px;
    font-weight: 600;
    color: #1D1D1F;
}
QLabel#saveStatus {
    color: #59616D;
    font-size: 11.5px;
}
QLabel#breadcrumb {
    color: #59616D;
    font-size: 11.5px;
}

/* Signature Center Telemetry Capsule */
QFrame#statusCapsule {
    background: #FFFFFF;
    border: 1px solid #DCE0E8;
    border-radius: 10px;
}
QFrame#statusCapsule[statusState="running"] {
    background: #EEF9F2;
    border-color: #A7DCBA;
}
QFrame#statusCapsule[statusState="paused"] {
    background: #FFF9EC;
    border-color: #EBD197;
}
QFrame#statusCapsule[statusState="error"] {
    background: #FEF2F2;
    border-color: #F2B8B5;
}
QLabel#runtimeDot {
    color: #157A3D;
    font-size: 12px;
    font-weight: 700;
}
QLabel#runtimeTitle {
    font-size: 12.5px;
    font-weight: 600;
    color: #1D1D1F;
}
QLabel#runtimeDetail {
    font-size: 11.5px;
    color: #59616D;
}

/* Split View Thin Divider */
QSplitter#workbenchSplitter::handle {
    background: #E2E5EC;
}
QSplitter#workbenchSplitter::handle:hover {
    background: #B9C2D0;
}

/* Typography Hierarchy (Zero sub-11.5px micro-text) */
QLabel#sideSectionTitle, QLabel#cardHeading, QLabel#listColumnHeader {
    color: #59616D;
    font-size: 11.5px;
    font-weight: 600;
}
QLabel#fieldLabel, QLabel#optionLabel {
    color: #4A515B;
    font-size: 11.5px;
    font-weight: 500;
}
QLabel#mutedText {
    color: #4A515B;
    font-size: 12.5px;
}
QLabel#smallNote, QLabel#listFootnote, QLabel#sideNote {
    color: #59616D;
    font-size: 11.5px;
}
QLabel#sideHeading {
    color: #1D1D1F;
    font-size: 12.5px;
    font-weight: 600;
}
QLabel#inspectorTitle {
    font-size: 14px;
    font-weight: 600;
    color: #1D1D1F;
}
QLabel#pointBadge {
    color: #004A99;
    background: #E6F0FC;
    border: 1px solid #C8DDF8;
    border-radius: 6px;
    padding: 2px 8px;
    font-family: "Cascadia Mono", "Consolas", "Microsoft YaHei UI";
    font-size: 11.5px;
    font-weight: 600;
}
QLabel#sectionLabel {
    color: #4A515B;
    font-size: 12px;
    font-weight: 600;
    padding-top: 8px;
    border-top: 1px solid #E5E8EE;
}
QLabel#emptyTitle {
    font-size: 16px;
    font-weight: 600;
    color: #1D1D1F;
    padding-top: 6px;
}
QLabel#errorMessage {
    color: #B71C1C;
    background: #FEF2F2;
    border: 1px solid #F2B8B5;
    border-radius: 8px;
    padding: 8px 12px;
    font-size: 12.5px;
}

/* Sidebar Surface */
QFrame#profileSidebar {
    background: #F3F4F6;
}
QFrame#sideDivider {
    background: #E0E3EA;
}
QFrame#sideSceneCard {
    background: #FFFFFF;
    border: 1px solid #E2E5EC;
    border-radius: 10px;
}
QComboBox#sidebarCombo {
    background: #F7F8FA;
    border: 1px solid #D5DAE2;
    border-radius: 6px;
    min-height: 28px;
    padding: 0 8px;
    color: #1D1D1F;
    font-size: 12.5px;
}
QComboBox#sidebarCombo:focus {
    border: 1.5px solid #0066CC;
    background: #FFFFFF;
}

QListWidget {
    border: 0;
    outline: 0;
    background: transparent;
}
QListWidget#profileList::item {
    color: #1D1D1F;
    min-height: 30px;
    padding: 5px 8px;
    border-radius: 7px;
    font-size: 12.5px;
}
QListWidget#profileList::item:hover {
    background: #E7EBF1;
}
QListWidget#profileList::item:selected {
    background: #DCEBFF;
    color: #004A99;
    font-weight: 600;
}

/* Center Action Canvas & Execution Strip */
QWidget#editorCanvas {
    background: #FFFFFF;
}
QFrame#runOptions {
    background: #F6F7F9;
    border: 1px solid #E5E8EE;
    border-radius: 10px;
}
QFrame#runOptions QSpinBox#compactSpin {
    background: #FFFFFF;
    border: 1px solid #D1D5DD;
    border-radius: 6px;
    min-height: 26px;
    padding: 0 7px;
    font-family: "Cascadia Mono", "Consolas", "Microsoft YaHei UI";
    font-size: 12.5px;
}

/* Point Sequence Rows */
QListWidget#pointList::item {
    color: #1D1D1F;
    background: #FFFFFF;
    border: 1px solid #EAECEF;
    border-radius: 9px;
    padding: 1px 2px;
}
QListWidget#pointList::item:hover {
    background: #F7F9FC;
    border-color: #D2D9E3;
}
QListWidget#pointList::item:selected {
    background: #EBF4FF;
    border-color: #84B8F4;
    color: #1D1D1F;
}
QWidget#pointRow {
    background: transparent;
    border-radius: 8px;
}
QLabel#pointOrder {
    color: #59616D;
    font-family: "Cascadia Mono", "Consolas", "Microsoft YaHei UI";
    font-size: 12px;
    font-weight: 600;
}
QLabel#pointName {
    font-size: 13.5px;
    font-weight: 600;
    color: #1D1D1F;
}
QLabel#pointCoordinates {
    color: #59616D;
    font-family: "Cascadia Mono", "Consolas", "Microsoft YaHei UI";
    font-size: 11.5px;
}
QLabel#pointAction {
    color: #374151;
    background: #EEF1F5;
    border: 1px solid #E2E6EC;
    border-radius: 6px;
    padding: 2px 6px;
    font-size: 11.5px;
    font-weight: 500;
}
QLabel#pointInterval {
    color: #1D1D1F;
    font-family: "Cascadia Mono", "Consolas", "Microsoft YaHei UI";
    font-size: 12.5px;
    font-weight: 500;
}
QLabel#runningBadge {
    color: #146C38;
    background: #DDF4E5;
    border: 1px solid #9BD6B0;
    border-radius: 5px;
    padding: 1px 6px;
    font-size: 11px;
    font-weight: 600;
}
QWidget#pointRow[pointEnabled="false"] QLabel {
    color: #707884;
}
QWidget#pointRow[pointEnabled="false"] QLabel#pointAction {
    background: #F3F4F6;
    color: #707884;
}
QWidget#pointRow[runningActive="true"] {
    background: #E9F7EE;
    border-left: 3px solid #146C38;
}
QWidget#pointRow[runningActive="true"] QLabel#pointName {
    color: #146C38;
}

/* Inspector Grouped Cards */
QScrollArea#inspectorScroll, QWidget#inspector {
    background: #F6F7F9;
}
QFrame#inspectorCard {
    background: #FFFFFF;
    border: 1px solid #E5E8EE;
    border-radius: 10px;
}
QFrame#inspectorCard QLineEdit,
QFrame#inspectorCard QComboBox,
QFrame#inspectorCard QSpinBox,
QFrame#inspectorCard QDoubleSpinBox {
    background: #FFFFFF;
    min-height: 28px;
}
QWidget#inspector QPushButton {
    min-height: 28px;
}

/* Dialog Inset Inspector Frame (SceneRulesDialog) */
QFrame#inspector {
    background: #F7F8FA;
    border: 1px solid #E2E5EC;
    border-radius: 10px;
}
QFrame#inspector QLineEdit,
QFrame#inspector QComboBox,
QFrame#inspector QSpinBox,
QFrame#inspector QDoubleSpinBox {
    background: #FFFFFF;
}
QFrame#inspector QListWidget {
    background: #FFFFFF;
    border: 1px solid #DCE0E8;
    border-radius: 8px;
    padding: 4px;
}

/* Push Buttons & Roles */
QPushButton {
    min-height: 30px;
    border: 1px solid #D1D5DD;
    border-radius: 7px;
    padding: 0 12px;
    background: #FFFFFF;
    color: #1D1D1F;
    font-size: 12.5px;
    font-weight: 500;
}
QPushButton:hover {
    background: #F3F5F8;
    border-color: #B4BCC8;
}
QPushButton:pressed {
    background: #E7EBF1;
}
QPushButton:focus {
    border: 1.5px solid #0066CC;
}
QPushButton:disabled {
    color: #8C94A0;
    border-color: #E5E8EE;
    background: #F6F7F9;
}

/* Single Primary Action Role (Cobalt Accent, 5.57:1 contrast) */
QPushButton#primaryButton {
    background: #0066CC;
    border: 1px solid #0066CC;
    color: #FFFFFF;
    font-weight: 600;
}
QPushButton#primaryButton:hover {
    background: #0055B3;
    border-color: #0055B3;
}
QPushButton#primaryButton:pressed {
    background: #004499;
}
QPushButton#primaryButton:disabled {
    background: #A9C6E8;
    border-color: #A9C6E8;
    color: #FFFFFF;
}

/* Subordinate Accent Action (Canvas Add Button) */
QPushButton#secondaryAccentButton {
    background: #EDF5FF;
    border: 1px solid #B8D6F8;
    color: #004FA3;
    font-weight: 600;
}
QPushButton#secondaryAccentButton:hover {
    background: #DCEBFF;
    border-color: #8DBDF5;
}
QPushButton#secondaryAccentButton:pressed {
    background: #CCE2FC;
}
QPushButton#secondaryAccentButton:disabled {
    background: #F4F6F9;
    border-color: #E2E5EC;
    color: #8C94A0;
}

/* Update Notice Pill */
QPushButton#updatePill {
    background: #E8F2FF;
    border: 1px solid #A8CCF7;
    color: #0051A8;
    font-weight: 600;
    padding: 0 10px;
}
QPushButton#updatePill:hover {
    background: #D9EAFF;
}

/* Destructive Role */
QPushButton#dangerButton {
    color: #C62828;
    background: #FFFFFF;
    border: 1px solid #ECCACA;
}
QPushButton#dangerButton:hover {
    background: #FEF2F2;
    border-color: #E0A3A3;
    color: #B71C1C;
}
QPushButton#dangerButton:disabled {
    color: #9AA2AE;
    border-color: #E5E8EE;
    background: #F8F9FB;
}
QPushButton#dangerLink {
    color: #C62828;
    border-color: transparent;
    background: transparent;
}
QPushButton#dangerLink:hover {
    background: #FEF2F2;
}

/* Toolbar, Sidebar & Ghost Buttons */
QPushButton#toolbarButton, QPushButton#toolbarIcon, QPushButton#ghostButton, QPushButton#iconButton {
    border: 1px solid transparent;
    background: transparent;
    color: #374151;
}
QPushButton#toolbarButton {
    padding: 0 9px;
    min-height: 30px;
}
QPushButton#toolbarIcon, QPushButton#iconButton {
    min-height: 24px;
    padding: 0;
    border-radius: 7px;
}
QPushButton#toolbarIcon:checked {
    background: #E6EAF0;
}
QPushButton#toolbarButton:hover, QPushButton#toolbarIcon:hover, QPushButton#ghostButton:hover, QPushButton#iconButton:hover {
    background: #E8ECF2;
}
QPushButton#sideButton {
    border: 1px solid transparent;
    background: transparent;
    text-align: left;
    padding: 0 10px;
    min-height: 32px;
    border-radius: 7px;
    font-size: 12.5px;
    font-weight: 500;
    color: #2C333D;
}
QPushButton#sideButton:hover {
    background: #E6EAF0;
}
QPushButton#sideCompactButton {
    background: #FFFFFF;
    border: 1px solid #D9DDE5;
    border-radius: 7px;
    min-height: 30px;
    padding: 0 8px;
    font-size: 12px;
    color: #2C333D;
}
QPushButton#sideCompactButton:hover {
    background: #ECEFF4;
    border-color: #C0C7D4;
}
QPushButton::menu-indicator { image: none; width: 0; }

/* Inputs & Pickers */
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    min-height: 30px;
    padding: 0 9px;
    border: 1px solid #D1D5DD;
    border-radius: 7px;
    background: #FFFFFF;
    color: #1D1D1F;
    font-size: 12.5px;
}
QSpinBox, QDoubleSpinBox {
    font-family: "Cascadia Mono", "Consolas", "Microsoft YaHei UI";
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {
    border: 1.5px solid #0066CC;
}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {
    color: #8C94A0;
    background: #F4F5F8;
    border-color: #E5E8EE;
}
QComboBox#plainCombo {
    border: 1px solid #D6DBE4;
    border-bottom-color: #C4CBD6;
    background: #FFFFFF;
    border-radius: 7px;
    min-height: 27px;
    padding: 0 8px;
    font-size: 12.5px;
    color: #1D1D1F;
}
QComboBox#plainCombo:hover {
    background: #FAFBFC;
    border-color: #B4BCC8;
}
QComboBox::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: top right;
    border: 0;
    width: 21px;
    border-top-right-radius: 6px;
    border-bottom-right-radius: 6px;
}
QComboBox::down-arrow { image: url(__UPDOWN_ICON__); width: 13px; height: 13px; }
QListView#appleComboView {
    background: #FFFFFF;
    color: #1D1D1F;
    border: 1px solid #D3D8E2;
    border-radius: 10px;
    padding: 5px;
    outline: 0;
}
QListView#appleComboViewDark {
    background: #232832;
    color: #F3F5F8;
    border: 1px solid #3D4554;
    border-radius: 10px;
    padding: 5px;
    outline: 0;
}

/* macOS Segmented Tab Bar */
QTabWidget::pane {
    border: 1px solid #E2E5EC;
    border-radius: 10px;
    background: #FFFFFF;
    top: -1px;
}
QTabBar {
    background: #ECEFF4;
    border-radius: 8px;
    padding: 3px;
}
QTabBar::tab {
    padding: 6px 18px;
    border: 1px solid transparent;
    border-radius: 6px;
    color: #4A515B;
    background: transparent;
    margin-right: 2px;
    font-size: 12.5px;
    font-weight: 500;
}
QTabBar::tab:hover {
    color: #1D1D1F;
}
QTabBar::tab:selected {
    background: #FFFFFF;
    border-color: #D5DAE2;
    color: #1D1D1F;
    font-weight: 600;
}

/* Tables & Headers */
QTableWidget {
    border: 1px solid #E2E5EC;
    border-radius: 8px;
    gridline-color: #ECEFF4;
    background: #FFFFFF;
    selection-background-color: #DCEBFF;
    selection-color: #004A99;
    font-size: 12.5px;
}
QHeaderView::section {
    background: #F6F7F9;
    color: #4A515B;
    border: 0;
    border-bottom: 1px solid #E2E5EC;
    padding: 7px 10px;
    font-size: 12px;
    font-weight: 600;
}

/* Checkboxes (14x14 rounded macOS style) */
QCheckBox {
    background: transparent;
    spacing: 7px;
    color: #1D1D1F;
    font-size: 12.5px;
}
QCheckBox::indicator {
    width: 14px;
    height: 14px;
    border: 1.5px solid #B5BDC9;
    border-radius: 4px;
    background: #FFFFFF;
}
QCheckBox::indicator:hover {
    border-color: #0066CC;
}
QCheckBox::indicator:checked {
    background: #0066CC;
    border-color: #0066CC;
    image: url(__CHECK_ICON__);
}
QCheckBox::indicator:disabled {
    border-color: #D9DDE5;
    background: #F1F3F6;
}
QCheckBox::indicator:checked:disabled {
    background: #9AC1EA;
    border-color: #9AC1EA;
}

QPlainTextEdit, QTextEdit {
    border: 1px solid #DCE0E8;
    border-radius: 8px;
    padding: 8px;
    background: #FFFFFF;
    color: #1D1D1F;
    selection-background-color: #CBE1FA;
    font-family: "Cascadia Mono", "Consolas", "Microsoft YaHei UI";
    font-size: 12px;
}
QScrollBar:vertical { background: transparent; width: 7px; margin: 2px 0; }
QScrollBar::handle:vertical { background: #CFD5DF; border-radius: 3px; min-height: 26px; }
QScrollBar::handle:vertical:hover { background: #AEB7C5; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QToolTip {
    color: #FFFFFF;
    background: #1F242D;
    border: 1px solid #353C49;
    border-radius: 6px;
    padding: 5px 8px;
    font-size: 12px;
}

/* === Liquid-Glass Floating Control Capsule (Dark Frosted HUD) === */
QWidget#floatingWindow { background: transparent; }
QLabel#floatDot { font-size: 13px; font-weight: 700; color: #5AC8FA; }
QLabel#hudTitle { font-size: 13px; font-weight: 600; color: #FFFFFF; }
QLabel#hudDetail { font-size: 11.5px; color: #C5CDD8; }
QFrame#hudDivider { background: #373E4B; }
QComboBox#hudCombo {
    background: #2A303B;
    border: 1px solid #404856;
    border-radius: 8px;
    color: #FFFFFF;
    min-height: 30px;
    padding: 0 9px;
    font-size: 12.5px;
    font-weight: 500;
}
QComboBox#hudCombo:hover {
    background: #333A47;
    border-color: #556072;
}
QComboBox#hudCombo::down-arrow { image: url(__UPDOWN_LIGHT_ICON__); width: 13px; height: 13px; }
QPushButton#hudPrimary {
    background: #0A6EE1;
    border: 1px solid #2A86EE;
    border-radius: 9px;
    color: #FFFFFF;
    min-height: 32px;
    padding: 0 12px;
    font-weight: 600;
}
QPushButton#hudPrimary:hover { background: #147BF0; }
QPushButton#hudPrimary:disabled { background: #364B66; border-color: #3D5472; color: #9BB0C9; }
QPushButton#hudDanger {
    background: #2A2F38;
    border: 1px solid #593A3A;
    border-radius: 9px;
    color: #FF8A80;
    min-height: 32px;
    padding: 0 10px;
    font-weight: 500;
}
QPushButton#hudDanger:hover { background: #3D272B; border-color: #824B4B; }
QPushButton#hudDanger:disabled { background: #242933; border-color: #343B47; color: #6E7787; }
QPushButton#hudGhost {
    background: #2A303B;
    border: 1px solid #3D4554;
    border-radius: 9px;
    color: #E5E9F0;
    min-height: 32px;
    padding: 0 10px;
    font-weight: 500;
}
QPushButton#hudGhost:hover { background: #353C49; border-color: #525C6E; }
"""

_icon_root = Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / "assets" / "workbench"
WORKBENCH_STYLE = WORKBENCH_STYLE.replace("__CHECK_ICON__", (_icon_root / "check.svg").as_posix())
WORKBENCH_STYLE = WORKBENCH_STYLE.replace("__DOWN_ICON__", (_icon_root / "chevron-down.svg").as_posix())
WORKBENCH_STYLE = WORKBENCH_STYLE.replace("__DOWN_LIGHT_ICON__", (_icon_root / "chevron-down-light.svg").as_posix())
WORKBENCH_STYLE = WORKBENCH_STYLE.replace("__UPDOWN_ICON__", (_icon_root / "chevron-up-down.svg").as_posix())
WORKBENCH_STYLE = WORKBENCH_STYLE.replace("__UPDOWN_LIGHT_ICON__", (_icon_root / "chevron-up-down-light.svg").as_posix())
