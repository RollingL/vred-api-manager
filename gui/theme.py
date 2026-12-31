"""Colors, type and small controls shared by every page. Studio grey, petrol paint, DIN numerals."""
from PySide6.QtCore import QAbstractListModel, QModelIndex, QPointF, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QGuiApplication, QPainter, QPalette, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QHBoxLayout, QLabel, QListView, QPushButton, QStyle,
    QStyledItemDelegate, QTextBrowser, QWidget,
)

LIGHT = dict(studio="#e3e8e7", paper="#f9fbfa", field="#ffffff", line="#c5cfcc", ink="#16211f", graphite="#52615e",
             petrol="#0b5a62", on_petrol="#ffffff", petrol_hover="#0f6d76", tint="#d0e3e3", code="#ebf0ef",
             amber="#855000", amber_tint="#f4e6cc", red="#a5382a", red_tint="#f6dcd7", green="#24673a", green_tint="#d5e9da")
DARK = dict(studio="#1a2120", paper="#222a29", field="#2b3534", line="#3e4b49", ink="#e4ebe9", graphite="#a0aeab",
            petrol="#74c9cb", on_petrol="#0f2224", petrol_hover="#8ed8d9", tint="#2a4648", code="#1a2221",
            amber="#e6ad5e", amber_tint="#443723", red="#f09483", red_tint="#4a2d28", green="#8acb9b", green_tint="#263f2e")
DIN = '"DIN Alternate","Bahnschrift","Avenir Next",sans-serif'
MONO = '"Menlo","Consolas","DejaVu Sans Mono",monospace'
colors = dict(LIGHT)

STYLE = """
QWidget {color:@ink; font-size:14px; background:transparent}
QMainWindow, #studio, QDialog {background:@studio}
QToolTip {background:@field; color:@ink; border:1px solid @line; padding:4px}
#paper {background:@paper; border:0}
#rule {background:@line}
#graphite {color:@graphite; font-size:13px}
#heading {font-size:17px; font-weight:600}
#numeral {font-family:@DIN; font-size:28px}
#offer {font-family:@DIN; font-size:19px}
#tag {color:@petrol; background:@tint; border-radius:4px; padding:2px 8px; font-size:12px}
#notice {background:@tint; border:0}
#notice[tone="bad"] {background:@red_tint}
#notice[tone="bad"] QLabel {color:@red}
#snippet {background:@code; border-radius:6px; padding:14px; font-family:@MONO; font-size:12px}
QLineEdit {background:@field; border:1px solid @line; border-radius:7px; padding:7px 11px; min-height:20px;
           selection-background-color:@petrol; selection-color:@on_petrol}
QLineEdit:focus {border:1px solid @petrol}
QLineEdit#search {font-size:16px; padding:9px 12px}
QComboBox {padding:7px 30px 7px 12px; min-height:20px}
QComboBox QLineEdit {border:0; padding:0; background:transparent}
QComboBox QAbstractItemView {background:@field; border:1px solid @line; outline:0; padding:4px;
                             selection-background-color:@tint; selection-color:@ink}
QPushButton {background:@field; border:1px solid @line; border-radius:7px; padding:7px 14px}
QPushButton:hover {border-color:@petrol}
QPushButton:pressed {background:@tint}
QPushButton:focus {border-color:@petrol}
QPushButton:disabled {color:@graphite; background:transparent; border-color:@line}
QPushButton#action {background:@petrol; border-color:@petrol; color:@on_petrol; font-weight:600}
QPushButton#action:hover, QPushButton#action:focus {background:@petrol_hover}
QPushButton#action:disabled {background:@line; border-color:@line; color:@graphite}
QPushButton#quiet {background:transparent; border-color:transparent; color:@petrol; padding:7px 9px}
QPushButton#quiet:hover, QPushButton#quiet:focus {background:@tint}
QPushButton#quiet:disabled {color:@graphite}
QPushButton#tab {background:transparent; border:0; border-bottom:3px solid transparent; border-radius:0;
                 color:@graphite; font-size:15px; padding:14px 4px 11px 4px; margin-right:18px}
QPushButton#tab:hover {color:@ink}
QPushButton#tab:focus {color:@petrol}
QPushButton#tab:checked {color:@ink; font-weight:600; border-bottom-color:@petrol}
QPushButton#chip {background:transparent; border:1px solid transparent; border-radius:6px; color:@graphite; padding:4px 9px; font-size:13px}
QPushButton#chip:hover, QPushButton#chip:focus {border-color:@line; color:@ink}
QPushButton#chip:checked {background:@tint; color:@ink; font-weight:600}
QListView {border:0; outline:0; background:transparent}
QTextBrowser {border:0; background:@paper; selection-background-color:@petrol; selection-color:@on_petrol}
QSplitter::handle {background:@line}
QCheckBox {spacing:9px; padding:3px 0}
QCheckBox::indicator {width:17px; height:17px; image:none; border:0; background:transparent}
QProgressBar {background:transparent; border:0; max-height:3px; min-height:3px}
QProgressBar::chunk {background:@petrol}
QScrollArea {border:0}
QScrollBar:vertical {background:transparent; width:11px; margin:0; border:0}
QScrollBar:horizontal {background:transparent; height:11px; margin:0; border:0}
QScrollBar::handle {background:@line; border-radius:3px; margin:2px 4px 2px 1px; min-height:36px; min-width:36px}
QScrollBar::handle:horizontal {margin:1px 2px 4px 2px}
QScrollBar::handle:hover {background:@graphite}
QScrollBar::add-line, QScrollBar::sub-line {width:0; height:0; border:0}
QScrollBar::add-page, QScrollBar::sub-page {background:transparent}
"""


def apply(app, dark):
    colors.update(DARK if dark else LIGHT)
    style = STYLE.replace("@DIN", DIN).replace("@MONO", MONO)
    for name in sorted(colors, key=len, reverse=True):
        style = style.replace("@" + name, colors[name])
    palette = QPalette()
    for role, name in ((QPalette.Window, "studio"), (QPalette.Base, "field"), (QPalette.Text, "ink"),
                       (QPalette.WindowText, "ink"), (QPalette.ButtonText, "ink"), (QPalette.Button, "field"),
                       (QPalette.PlaceholderText, "graphite"), (QPalette.Link, "petrol"),
                       (QPalette.Highlight, "petrol"), (QPalette.HighlightedText, "on_petrol")):
        palette.setColor(role, QColor(colors[name]))
    app.setPalette(palette)
    app.setStyleSheet(style)


def logo(size):
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size / 100, size / 100)
    p.setPen(Qt.NoPen)
    ground = QColor(LIGHT["petrol"])
    p.setBrush(ground)
    p.drawRoundedRect(5, 5, 90, 90, 21, 21)
    for y, color in ((62, "#5fa9ad"), (49, "#a9d6d6"), (36, "#ffffff")):
        p.setBrush(QColor(color))
        p.drawPolygon(QPolygonF([QPointF(18, y), QPointF(50, y-16), QPointF(82, y), QPointF(50, y+16)]))
        if y != 36:
            p.setBrush(ground)
            p.drawPolygon(QPolygonF([QPointF(18, y-6), QPointF(50, y-23), QPointF(82, y-6), QPointF(50, y+10)]))
    p.end()
    return pix


def label(text, name="graphite", wrap=False):
    widget = QLabel(text)
    widget.setTextFormat(Qt.PlainText)
    widget.setObjectName(name)
    widget.setWordWrap(wrap)
    return widget


def button(text, callback, name="", tip=""):
    widget = QPushButton(text)
    widget.setObjectName(name)
    widget.setToolTip(tip)
    widget.clicked.connect(lambda: callback())
    widget.setCursor(Qt.PointingHandCursor)
    return widget


def row(layout, *widgets, spacing=8):
    """Add a horizontal row. None is a stretch, a number is a fixed gap."""
    box = QHBoxLayout()
    box.setSpacing(spacing)
    for w in widgets:
        if w is None:
            box.addStretch()
        elif isinstance(w, int):
            box.addSpacing(w)
        else:
            box.addWidget(w, 0, Qt.AlignVCenter if w.objectName() == "tag" else Qt.Alignment())
    layout.addLayout(box)
    return box


def rule(vertical=False):
    widget = QWidget()
    widget.setObjectName("rule")
    widget.setAttribute(Qt.WA_StyledBackground)
    (widget.setFixedWidth if vertical else widget.setFixedHeight)(1)
    return widget


def copy(widget, text):
    """Copy text, and say so on the button that was pressed."""
    QGuiApplication.clipboard().setText(text)
    if widget.text() != "已复制":
        before = widget.text()
        widget.setMinimumWidth(widget.width())
        widget.setText("已复制")
        QTimer.singleShot(1400, widget, lambda: widget.setText(before))


class Picker(QComboBox):
    """A combo box without the raised frame that Fusion paints around styled ones."""
    def __init__(self, numerals=False):
        super().__init__()
        self.numerals = numerals
        self.setCursor(Qt.PointingHandCursor)
        self.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        if numerals:
            self.setStyleSheet("QComboBox {font-family:%s; font-size:18px}" % DIN)

    def wheelEvent(self, event):
        event.ignore()  # Scrolling past a control must not change it.

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        active = self.hasFocus() or self.underMouse()
        p.setPen(QColor(colors["petrol" if active and self.isEnabled() else "line"]))
        p.setBrush(QColor(colors["field"] if self.isEnabled() else Qt.transparent))
        p.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1).toRectF().translated(.5, .5), 7, 7)
        p.setPen(QPen(QColor(colors["graphite"]), 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        x, y = self.width()-17, self.height()/2-2
        p.drawPolyline([QPointF(x-4, y), QPointF(x, y+4), QPointF(x+4, y)])
        if not self.isEditable():
            p.setPen(QColor(colors["ink" if self.isEnabled() else "graphite"]))
            p.setFont(self.font())
            area = self.rect().adjusted(12, 0, -30, 0)
            p.drawText(area, Qt.AlignVCenter | Qt.AlignLeft, p.fontMetrics().elidedText(self.currentText(), Qt.ElideRight, area.width()))


class Check(QCheckBox):
    """A check box whose empty state stays visible on every background."""
    def __init__(self, text):
        super().__init__(text)
        self.setCursor(Qt.PointingHandCursor)

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on, usable = self.isChecked(), self.isEnabled()
        box = QRect(0, (self.height()-17)//2, 17, 17).toRectF().adjusted(.5, .5, -.5, -.5)
        edge = "petrol" if usable and (on or self.hasFocus() or self.underMouse()) else "graphite"
        p.setPen(QColor(colors[edge]))
        p.setBrush(QColor(colors[edge if on else "field"]))
        p.drawRoundedRect(box, 4, 4)
        if on:
            p.setPen(QPen(QColor(colors["on_petrol"]), 1.9, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            x, y = box.left(), box.top()
            p.drawPolyline([QPointF(x+4, y+8.3), QPointF(x+7, y+11.2), QPointF(x+12, y+5)])


class Segments(QWidget):
    """One choice out of a few, always visible."""
    changed = Signal(str)

    def __init__(self, choices):
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)
        self.group = QButtonGroup(self)
        self.buttons = {}
        for key, text in choices:
            chip = button(text, lambda k=key: self.changed.emit(k), "chip")
            chip.setCheckable(True)
            self.group.addButton(chip)
            self.buttons[key] = chip
            layout.addWidget(chip)
        layout.addStretch()
        self.select(choices[0][0])

    @property
    def value(self):
        return next(k for k, b in self.buttons.items() if b.isChecked())

    def select(self, key):
        self.buttons[key].setChecked(True)


class Rows(QAbstractListModel):
    """Rows are (title, second line, tag, tone, data)."""
    def __init__(self):
        super().__init__()
        self.rows = []

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def data(self, index, role=Qt.DisplayRole):
        if index.isValid():
            title, detail, tag, tone, data = self.rows[index.row()]
            if role == Qt.UserRole:
                return self.rows[index.row()]
            if role in (Qt.DisplayRole, Qt.AccessibleTextRole):
                return "，".join(s for s in (title, tag, detail) if s)
        return None

    def replace(self, rows):
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()


class RowPainter(QStyledItemDelegate):
    def sizeHint(self, option, index):
        return QSize(100, 54)

    def paint(self, p, option, index):
        title, detail, tag, tone, _ = index.data(Qt.UserRole)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        area = option.rect.adjusted(8, 1, -8, -1)
        if option.state & (QStyle.State_Selected | QStyle.State_MouseOver):
            p.setPen(Qt.NoPen)
            fill = QColor(colors["tint"])
            if not option.state & QStyle.State_Selected:
                fill.setAlpha(90)
            p.setBrush(fill)
            p.drawRoundedRect(area, 6, 6)
        area = area.adjusted(12, 7, -12, -6)
        small, large = QFont(option.font), QFont(option.font)
        small.setPixelSize(12)
        large.setPixelSize(14)
        large.setWeight(QFont.Medium)
        width = QFontMetrics(small).horizontalAdvance(tag)
        p.setFont(small)
        p.setPen(QColor(colors[tone or "graphite"]))
        p.drawText(QRect(area.right()-width, area.top(), width+1, 20), Qt.AlignVCenter | Qt.AlignRight, tag)
        p.setPen(QColor(colors["graphite"]))
        p.drawText(QRect(area.left(), area.top()+21, area.width(), 18), Qt.AlignVCenter,
                   QFontMetrics(small).elidedText(detail, Qt.ElideRight, area.width()))
        p.setFont(large)
        p.setPen(QColor(colors["ink"]))
        space = area.width()-width-10
        p.drawText(QRect(area.left(), area.top(), space, 20), Qt.AlignVCenter,
                   QFontMetrics(large).elidedText(title, Qt.ElideMiddle, space))
        p.restore()


class Results(QListView):
    chosen = Signal(object)

    def __init__(self):
        super().__init__()
        self.rows = Rows()
        self.setModel(self.rows)
        self.setItemDelegate(RowPainter(self))
        self.setUniformItemSizes(True)
        self.setMouseTracking(True)
        self.setVerticalScrollMode(QListView.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.selectionModel().currentChanged.connect(self.announce)

    def announce(self, index, previous=None):
        if index.isValid():
            self.chosen.emit(index.data(Qt.UserRole)[-1])

    def fill(self, rows):
        self.rows.replace(rows)
        self.scrollToTop()

    def move(self, step):
        count = self.rows.rowCount()
        if count:
            now = self.currentIndex().row()
            self.setCurrentIndex(self.rows.index(max(0, min(count-1, now+step)) if now >= 0 else 0))

    def mark(self, data):
        """Select a row without announcing it, or clear the selection when it is not listed."""
        self.selectionModel().blockSignals(True)
        at = next((i for i, r in enumerate(self.rows.rows) if r[-1] is data), -1)
        self.setCurrentIndex(self.rows.index(at) if at >= 0 else QModelIndex())
        self.selectionModel().blockSignals(False)
        if at >= 0:
            self.scrollTo(self.rows.index(at))
        self.viewport().update()


class Reader(QTextBrowser):
    """Shows documentation written by gui.render. Every link is handled by the page."""
    def __init__(self):
        super().__init__()
        self.setOpenLinks(False)
        self.setOpenExternalLinks(False)
        self.setFrameShape(QTextBrowser.NoFrame)
        self.document().setDocumentMargin(30)

    def loadResource(self, kind, url):
        return None  # Documentation never loads files or pictures.

    def show_html(self, html, keep=False):
        at = self.verticalScrollBar().value()
        self.setHtml(html)
        self.verticalScrollBar().setValue(at if keep else 0)
