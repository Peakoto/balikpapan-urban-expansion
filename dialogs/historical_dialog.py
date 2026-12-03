from qgis.gui import QgsMapLayerComboBox
from qgis.core import Qgis
from qgis.PyQt.QtCore import QRectF, Qt
from qgis.PyQt.QtGui import QColor, QPainter
from qgis.PyQt.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..analysis.historical import (
    compute_historical,
    export_csv,
    find_ghsl_layers,
    style_historical_layers,
)


class BarChart(QWidget):
    """Tiny bar chart drawn with QPainter (no matplotlib dependency)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._data = []
        self.setMinimumHeight(200)

    def set_data(self, data):
        self._data = data
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self._data:
            painter.drawText(
                self.rect(), Qt.AlignmentFlag.AlignCenter,
                "Run the analysis to see the chart",
            )
            return

        plot = self.rect().adjusted(10, 26, -10, -26)
        vmax = max(v for _, v in self._data) or 1
        slot = plot.width() / len(self._data)
        bar_w = slot * 0.6
        center = Qt.AlignmentFlag.AlignCenter

        for i, (label, value) in enumerate(self._data):
            h = plot.height() * value / vmax
            x = plot.left() + i * slot + (slot - bar_w) / 2
            y = plot.bottom() - h
            painter.fillRect(QRectF(x, y, bar_w, h), QColor("#c2410c"))
            painter.drawText(QRectF(x - 15, y - 18, bar_w + 30, 16), center, f"{value:.1f}")
            painter.drawText(QRectF(x - 15, plot.bottom() + 4, bar_w + 30, 16), center, str(label))
        painter.drawLine(plot.bottomLeft(), plot.bottomRight())


class HistoricalDialog(QDialog):

    HEADERS = ["Year", "Built-up (km²)", "Change (km²)", "Change (%)", "Share of area (%)"]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Historical Built-up Development")
        self.setMinimumSize(560, 560)
        self.results = []

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Built-up surface per GHSL epoch, 2000–2025."))

        # Optional boundary
        row = QHBoxLayout()
        row.addWidget(QLabel("Boundary (optional):"))
        self.boundary_combo = QgsMapLayerComboBox()
        self.boundary_combo.setFilters(Qgis.LayerFilter.PolygonLayer)
        self.boundary_combo.setAllowEmptyLayer(True)
        self.boundary_combo.setCurrentIndex(0)
        row.addWidget(self.boundary_combo, 1)
        layout.addLayout(row)

        self.run_button = QPushButton("Run analysis")
        layout.addWidget(self.run_button)

        self.table = QTableWidget(0, len(self.HEADERS))
        self.table.setHorizontalHeaderLabels(self.HEADERS)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self.table)

        self.chart = BarChart()
        layout.addWidget(self.chart)

        buttons = QHBoxLayout()
        self.style_button = QPushButton("Apply shared style to rasters")
        self.export_button = QPushButton("Export CSV")
        self.close_button = QPushButton("Close")
        for b in (self.style_button, self.export_button, self.close_button):
            buttons.addWidget(b)
        layout.addLayout(buttons)

        self.export_button.setEnabled(False)
        self.run_button.clicked.connect(self.run_analysis)
        self.style_button.clicked.connect(self.apply_style)
        self.export_button.clicked.connect(self.export)
        self.close_button.clicked.connect(self.reject)

    # ---- actions -------------------------------------------------------
    def run_analysis(self):
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            layers = find_ghsl_layers()
            self.results = compute_historical(layers, self.boundary_combo.currentLayer())
        except Exception as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.critical(self, "Historical analysis failed", str(e))
            return
        QApplication.restoreOverrideCursor()
        self._show_results()

    def _show_results(self):
        def fmt(v, nd=2):
            return "–" if v is None else f"{v:,.{nd}f}"

        self.table.setRowCount(len(self.results))
        for i, r in enumerate(self.results):
            values = [str(r.year), fmt(r.builtup_km2), fmt(r.change_km2),
                      fmt(r.change_pct, 1), fmt(r.share_pct, 1)]
            for j, text in enumerate(values):
                item = QTableWidgetItem(text)
                if j:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(i, j, item)
        self.chart.set_data([(r.year, r.builtup_km2) for r in self.results])
        self.export_button.setEnabled(bool(self.results))

    def apply_style(self):
        try:
            style_historical_layers(find_ghsl_layers())
        except Exception as e:
            QMessageBox.critical(self, "Styling failed", str(e))

    def export(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Export results", "Balikpapan_builtup_history.csv", "CSV (*.csv)"
        )
        if path:
            export_csv(self.results, path)
