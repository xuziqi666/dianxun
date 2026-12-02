import ctypes
from ctypes import wintypes

from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QPainter, QPen
from PySide6.QtWidgets import QApplication, QWidget


def physical_geometry(screen):
    # QScreen positions are logical; Win32 monitor origins remain physical on
    # mixed-DPI desktops. Match by device name instead of scaling the origin.
    try:
        import win32api
        for monitor, _, rect in win32api.EnumDisplayMonitors():
            if win32api.GetMonitorInfo(monitor)["Device"].lower() == screen.name().lower():
                left, top, right, bottom = rect
                return QRect(left, top, right - left, bottom - top)
    except ImportError:
        pass
    geometry = screen.geometry()
    ratio = screen.devicePixelRatio()
    return QRect(geometry.x(), geometry.y(), round(geometry.width() * ratio), round(geometry.height() * ratio))


def logical_to_physical(pos):
    screen = QApplication.screenAt(pos) or QApplication.primaryScreen()
    if not screen:
        return pos
    geometry = screen.geometry()
    physical = physical_geometry(screen)
    ratio = screen.devicePixelRatio()
    return QPoint(physical.x() + round((pos.x() - geometry.x()) * ratio),
                  physical.y() + round((pos.y() - geometry.y()) * ratio))


def physical_to_logical(x, y):
    for screen in QApplication.screens():
        geometry = screen.geometry()
        ratio = screen.devicePixelRatio()
        physical = physical_geometry(screen)
        if physical.contains(QPoint(x, y)):
            return QPoint(geometry.x() + round((x - physical.x()) / ratio),
                          geometry.y() + round((y - physical.y()) / ratio))
    return QPoint(x, y)


def desktop_geometry():
    screens = QApplication.screens()
    geometry = screens[0].geometry()
    for screen in screens[1:]:
        geometry = geometry.united(screen.geometry())
    return geometry


def get_pixel_rgb(x, y):
    """Return (r, g, b) at physical screen coordinates (x, y), or None on failure."""
    try:
        user32 = ctypes.windll.user32
        gdi32 = ctypes.windll.gdi32
        hdc = user32.GetDC(0)
        if not hdc:
            return None
        try:
            color = gdi32.GetPixel(hdc, int(x), int(y))
            if color == 0xFFFFFFFF or color < 0:
                return None
            return (color & 0xFF, (color >> 8) & 0xFF, (color >> 16) & 0xFF)
        finally:
            user32.ReleaseDC(0, hdc)
    except Exception:
        screen = QApplication.primaryScreen()
        if not screen:
            return None
        logical = physical_to_logical(int(x), int(y))
        pixmap = screen.grabWindow(0, logical.x(), logical.y(), 1, 1)
        if pixmap.isNull():
            return None
        c = pixmap.toImage().pixelColor(0, 0)
        return (c.red(), c.green(), c.blue())


def rgb_to_hex(rgb):
    if not rgb or len(rgb) != 3:
        return "#000000"
    return f"#{int(rgb[0]):02X}{int(rgb[1]):02X}{int(rgb[2]):02X}"


class PickPointOverlay(QWidget):
    pointPicked = Signal(int, int)
    finished = Signal()

    def __init__(self, stream_mode=False, message=None):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.stream_mode = stream_mode
        self.message = message or "单击添加目标位置 · Esc 取消"
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.CrossCursor)
        self.setGeometry(desktop_geometry())

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(19, 37, 23, 60))
        painter.setPen(QColor("#ffffff"))
        painter.setFont(QApplication.font())
        painter.fillRect(0, 0, self.width(), 48, QColor(26, 58, 37, 230))
        painter.drawText(QRect(0, 0, self.width(), 48), Qt.AlignCenter, self.message)

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        pos = logical_to_physical(event.globalPosition().toPoint())
        self.pointPicked.emit(pos.x(), pos.y())
        if not self.stream_mode:
            self.close()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(event)

    def closeEvent(self, event):
        self.finished.emit()
        event.accept()


class PickColorOverlay(PickPointOverlay):
    """Pick a screen pixel coordinate together with its underlying RGB hex color."""
    colorPicked = Signal(int, int, str)

    def __init__(self, message=None):
        super().__init__(stream_mode=False, message=message or "单击屏幕采样像素位置与颜色 · Esc 取消")

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        pos = logical_to_physical(event.globalPosition().toPoint())
        # Hide overlay first so GetPixel reads the real underlying window pixel.
        self.hide()
        QApplication.processEvents()
        rgb = get_pixel_rgb(pos.x(), pos.y())
        color_hex = rgb_to_hex(rgb) if rgb else "#000000"
        self.colorPicked.emit(pos.x(), pos.y(), color_hex)
        self.close()


class PickWindowOverlay(PickPointOverlay):
    """Pick an underlying target window to bind relative profile coordinates."""
    windowPicked = Signal(dict)

    def __init__(self, message=None):
        super().__init__(stream_mode=False, message=message or "单击要绑定的目标窗口 · Esc 取消")

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        pos = logical_to_physical(event.globalPosition().toPoint())
        self.hide()
        QApplication.processEvents()
        from Util.WindowTarget import window_at_point
        info = window_at_point(pos.x(), pos.y())
        if info:
            self.windowPicked.emit(info)
        self.close()


class PointMarkerOverlay(QWidget):
    def __init__(self, points, coord_mapper=None):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.points = points
        self.coord_mapper = coord_mapper
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setGeometry(desktop_geometry())

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        for index, point in enumerate(self.points, 1):
            if (getattr(point, "action_kind", "click") or "click") not in ("click", "wheel"):
                continue
            if self.coord_mapper and self.coord_mapper.requires_window:
                mapped = self.coord_mapper.to_screen(point.x, point.y)
                if mapped is None:
                    continue
                sx, sy = mapped
            else:
                sx, sy = point.x, point.y
            pos = physical_to_logical(sx, sy) - self.geometry().topLeft()
            painter.setBrush(QColor("#23734d" if point.enabled else "#83917c"))
            painter.setPen(QPen(QColor("#ffffff"), 2))
            painter.drawEllipse(pos, 13, 13)
            painter.drawText(QRect(pos.x() - 13, pos.y() - 13, 26, 26), Qt.AlignCenter, str(index))
