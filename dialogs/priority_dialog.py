import os
import shutil
import tempfile

from qgis.core import QgsProject, QgsRasterLayer
from qgis.PyQt.QtCore import Qt, QTimer
from qgis.PyQt.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..analysis.priority import (
    COMPONENT_LABELS,
    PRESETS,
    PriorityParams,
    available_ghsl_layers,
    compute_priority,
    explain_top_class,
    prepare_scores,
    style_priority_layer,
    summarise_classes,
    write_raster,
)

CUSTOM = "Custom"
DEMAND_SLIDERS = (
    ("w_expansion", "New built-up (expansion)"),
    ("w_density", "Built-up density"),
    ("w_nonres", "Non-residential built-up"),
)
GAP_SLIDERS = (
    ("w_road", "Distance to road"),
    ("w_transit", "Distance to bus stop / station"),
    ("w_service", "Distance to school / clinic / hospital"),
)


class PriorityDialog(QDialog):
    CLASS_HEADERS = ["Priority class", "Cells", "Area (km²)"]
    DRIVER_HEADERS = ["Factor", "Average in top cells (0–1)"]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Infrastructure Investment Priority Map")
        self.setMinimumSize(560, 600)
        self.resize(600, 780)

        self.last_layer = None
        self._context = None        # cached distance rasters (slow part)
        self._preview_id = None     # id of the live preview layer
        self._preview_dir = None    # temp folder holding preview rasters
        self._preview_count = 0
        self._loading = False       # True while a preset is being applied
        self.sliders = {}
        self.value_labels = {}

        outer = QVBoxLayout(self)

        # Everything that can get long sits inside a scroll area.
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        layout = QVBoxLayout(content)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)

        intro = QLabel(
            "Pick two GHSL years. Cells with growing, dense built-up surface "
            "and poor access to roads, bus stops and services score highest "
            "(red). Low priority is yellow."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        # ---- 1. years ------------------------------------------------
        years_group = QGroupBox("1. GHSL years")
        years_form = QFormLayout(years_group)
        self.year_a = QComboBox()
        self.year_b = QComboBox()
        years_form.addRow("Earlier year:", self.year_a)
        years_form.addRow("Later year:", self.year_b)
        layout.addWidget(years_group)

        # ---- 2. presets + weights --------------------------------------
        weights_group = QGroupBox("2. Weights")
        weights_form = QFormLayout(weights_group)

        self.preset = QComboBox()
        for name in PRESETS:
            self.preset.addItem(name)
        self.preset.addItem(CUSTOM)
        weights_form.addRow("Preset:", self.preset)

        self.preset_hint = QLabel("")
        self.preset_hint.setWordWrap(True)
        weights_form.addRow(self.preset_hint)

        weights_form.addRow(QLabel("<b>Demand</b> (where growth and people are)"))
        for key, label in DEMAND_SLIDERS:
            weights_form.addRow(label + ":", self._make_slider(key))

        weights_form.addRow(QLabel("<b>Access gap</b> (farther = higher priority)"))
        for key, label in GAP_SLIDERS:
            weights_form.addRow(label + ":", self._make_slider(key))

        weights_form.addRow(QLabel("<b>Balance</b>"))
        weights_form.addRow(
            "Access gap ◄ ► Demand:", self._make_slider("emphasis")
        )
        layout.addWidget(weights_group)

        # ---- 3. options ------------------------------------------------
        options_group = QGroupBox("3. Options")
        options_form = QFormLayout(options_group)
        self.smoothing = QComboBox()
        for label, cells in (("None", 1), ("3 × 3 cells", 3), ("5 × 5 cells", 5)):
            self.smoothing.addItem(label, cells)
        self.smoothing.setCurrentIndex(1)
        self.min_builtup = QDoubleSpinBox()
        self.min_builtup.setRange(0, 10000)
        self.min_builtup.setDecimals(0)
        self.min_builtup.setSingleStep(100)
        self.min_builtup.setValue(500)
        self.min_builtup.setSuffix(" m² per cell")
        self.exclude = QCheckBox("Leave out protected areas and water")
        self.exclude.setChecked(True)
        self.components = QCheckBox(
            "Save component rasters (shows why a cell is red)"
        )
        self.components.setChecked(True)
        options_form.addRow("Smoothing window:", self.smoothing)
        options_form.addRow("Minimum built-up to score:", self.min_builtup)
        options_form.addRow(self.exclude)
        options_form.addRow(self.components)
        layout.addWidget(options_group)

        # ---- results -----------------------------------------------------
        results_group = QGroupBox("Results")
        results_layout = QVBoxLayout(results_group)
        self.class_table = self._make_table(self.CLASS_HEADERS, 4)
        results_layout.addWidget(self.class_table)
        results_layout.addWidget(QLabel("What pushes the top-priority cells to red:"))
        self.driver_table = self._make_table(self.DRIVER_HEADERS, 6)
        results_layout.addWidget(self.driver_table)
        layout.addWidget(results_group)
        layout.addStretch()

        # ---- bottom bar (always visible) -----------------------------------
        self.live_check = QCheckBox("Update the preview while I change the weights")
        self.live_check.setChecked(True)
        outer.addWidget(self.live_check)

        out_row = QHBoxLayout()
        self.output_edit = QLineEdit()
        self.output_edit.setPlaceholderText("Output GeoTIFF for 'Save map'…")
        self.browse_button = QPushButton("Browse…")
        self.browse_button.setAutoDefault(False)
        out_row.addWidget(self.output_edit)
        out_row.addWidget(self.browse_button)
        outer.addLayout(out_row)

        buttons = QHBoxLayout()
        self.preview_button = QPushButton("Preview map")
        self.save_button = QPushButton("Save map")
        self.close_button = QPushButton("Close")
        for b in (self.preview_button, self.save_button, self.close_button):
            b.setAutoDefault(False)
            buttons.addWidget(b)
        outer.addLayout(buttons)

        self.status_label = QLabel("Ready.")
        self.status_label.setWordWrap(True)
        outer.addWidget(self.status_label)

        # ---- wiring ----------------------------------------------------------
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(350)    # wait until the slider stops moving
        self._timer.timeout.connect(self._auto_preview)

        self.preset.currentIndexChanged.connect(self._on_preset_changed)
        self.browse_button.clicked.connect(self.browse)
        self.preview_button.clicked.connect(lambda: self.update_preview(True))
        self.save_button.clicked.connect(self.save_map)
        self.close_button.clicked.connect(self.reject)
        self.finished.connect(self._cleanup)
        self.smoothing.currentIndexChanged.connect(self._schedule_preview_arg)
        self.min_builtup.valueChanged.connect(self._schedule_preview_arg)
        self.exclude.toggled.connect(self._schedule_preview_arg)
        self.year_a.currentIndexChanged.connect(self._schedule_preview_arg)
        self.year_b.currentIndexChanged.connect(self._schedule_preview_arg)

        self._apply_values(PRESETS["Balanced"])
        self._update_hint()

    # ------------------------------------------------------------------
    # widget builders
    # ------------------------------------------------------------------
    def _make_slider(self, key):
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(0, 100)
        slider.setSingleStep(5)
        slider.setPageStep(10)
        label = QLabel("0")
        label.setMinimumWidth(30)
        label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.sliders[key] = slider
        self.value_labels[key] = label
        slider.valueChanged.connect(self._on_slider_changed)

        row = QWidget()
        box = QHBoxLayout(row)
        box.setContentsMargins(0, 0, 0, 0)
        box.addWidget(slider, 1)
        box.addWidget(label)
        return row

    @staticmethod
    def _make_table(headers, rows):
        table = QTableWidget(rows, len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.verticalHeader().setVisible(False)
        table.setMaximumHeight(34 + 26 * rows)
        return table

    # ------------------------------------------------------------------
    # presets and sliders
    # ------------------------------------------------------------------
    def _apply_values(self, values):
        self._loading = True
        try:
            for key, value in values.items():
                self.sliders[key].setValue(int(value))
            self._refresh_value_labels()
        finally:
            self._loading = False

    def _refresh_value_labels(self):
        for key, slider in self.sliders.items():
            self.value_labels[key].setText(str(slider.value()))

    def _on_preset_changed(self, index):
        name = self.preset.itemText(index)
        if name in PRESETS:
            self._apply_values(PRESETS[name])
            self._schedule_preview()
        self._update_hint()

    def _on_slider_changed(self, _value):
        self._refresh_value_labels()
        if self._loading:
            return
        if self.preset.currentText() != CUSTOM:     # user moved a slider
            self.preset.blockSignals(True)
            self.preset.setCurrentIndex(self.preset.findText(CUSTOM))
            self.preset.blockSignals(False)
            self._update_hint()
        self._schedule_preview()

    def _update_hint(self):
        hints = {
            "Balanced": "Growth, density and access gaps count about equally.",
            "Growth-driven": "Favours places growing fastest, even if already "
                             "reasonably served.",
            "Access-equity-driven": "Favours dense areas with the weakest access "
                                    "to roads, transit and services.",
            CUSTOM: "Your own weights. Values are relative, so only the "
                    "balance between sliders matters.",
        }
        self.preset_hint.setText(hints.get(self.preset.currentText(), ""))

    # ------------------------------------------------------------------
    # year lists
    # ------------------------------------------------------------------
    def showEvent(self, event):
        super().showEvent(event)
        self.refresh_years()

    def refresh_years(self):
        years = list(available_ghsl_layers().keys())
        old_a, old_b = self.year_a.currentData(), self.year_b.currentData()
        for box in (self.year_a, self.year_b):
            box.blockSignals(True)
            box.clear()
            for y in years:
                box.addItem(str(y), y)
            box.blockSignals(False)
        if len(years) >= 2:
            self._select(self.year_a, old_a if old_a in years else years[0])
            self._select(self.year_b, old_b if old_b in years else years[-1])
            self.preview_button.setEnabled(True)
            self.save_button.setEnabled(True)
            if self._context is None:
                self.status_label.setText(
                    "Click 'Preview map' once to prepare the data. After that "
                    "the map updates as you change presets and sliders."
                )
        else:
            self.preview_button.setEnabled(False)
            self.save_button.setEnabled(False)
            self.status_label.setText(
                "Load at least two layers named GHSL_Balikpapan_<year>."
            )

    @staticmethod
    def _select(box, value):
        index = box.findData(value)
        if index >= 0:
            box.setCurrentIndex(index)

    # ------------------------------------------------------------------
    # parameters
    # ------------------------------------------------------------------
    def _params(self):
        weights = {key: s.value() for key, s in self.sliders.items()}
        return PriorityParams(
            year_a=self.year_a.currentData(),
            year_b=self.year_b.currentData(),
            window=self.smoothing.currentData(),
            min_builtup_m2=self.min_builtup.value(),
            exclude_protected_water=self.exclude.isChecked(),
            save_components=self.components.isChecked(),
            **weights,
        )

    def _progress(self, message):
        self.status_label.setText(message)
        QApplication.processEvents()

    # ------------------------------------------------------------------
    # live preview
    # ------------------------------------------------------------------
    def _schedule_preview_arg(self, *_):
        self._schedule_preview()

    def _schedule_preview(self):
        """Re-score shortly after the last change - only once the slow data
        has been prepared by the first 'Preview map' click."""
        if self._context is not None and self.live_check.isChecked():
            self._timer.start()

    def _auto_preview(self):
        self.update_preview(interactive=False)

    def _report(self, message, interactive, title="Priority map"):
        self.status_label.setText(message)
        if interactive:
            QMessageBox.warning(self, title, message)

    def update_preview(self, interactive=True):
        params = self._params()
        if params.year_a is None or params.year_b is None:
            self._report("Load at least two GHSL layers first.", interactive)
            return
        if params.year_a >= params.year_b:
            self._report("The earlier year must be before the later year.", interactive)
            return

        first_time = self._context is None
        if first_time:
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        self.preview_button.setEnabled(False)
        try:
            bundle = prepare_scores(
                params,
                context=self._context,
                progress=self._progress if first_time else None,
            )
            self._context = bundle.context

            if self._preview_dir is None:
                self._preview_dir = tempfile.mkdtemp(prefix="bua_preview_")
            self._preview_count += 1
            path = os.path.join(self._preview_dir, f"preview_{self._preview_count}.tif")
            write_raster(path, bundle.score, bundle.template)
            self._show_preview_layer(path, params)

            self._show_classes(summarise_classes(bundle.score, bundle.context.cell_m))
            self._show_drivers(explain_top_class(bundle.score, bundle.components))
            text = f"Preview: {self.preset.currentText()} weights."
            if bundle.notes:
                text += "\n" + "\n".join("• " + n for n in bundle.notes)
            self.status_label.setText(text)
        except Exception as e:
            self._report(str(e), interactive, "Preview failed")
        finally:
            if first_time:
                QApplication.restoreOverrideCursor()
            self.preview_button.setEnabled(True)

    def _preview_layer(self):
        if self._preview_id is None:
            return None
        return QgsProject.instance().mapLayer(self._preview_id)

    def _show_preview_layer(self, path, params):
        name = f"Priority preview {params.year_a}-{params.year_b} (live)"
        layer = self._preview_layer()
        if layer is not None:
            old_path = layer.source()
            layer.setDataSource(path, name, "gdal")
            if not layer.isValid():
                raise RuntimeError("Could not refresh the preview layer.")
            try:
                os.remove(old_path.split("|")[0])
            except OSError:
                pass
        else:
            layer = QgsRasterLayer(path, name)
            if not layer.isValid():
                raise RuntimeError("Could not load the preview raster.")
            QgsProject.instance().addMapLayer(layer)
            self._preview_id = layer.id()
        style_priority_layer(layer)
        layer.triggerRepaint()

    def _remove_preview(self):
        if self._preview_layer() is not None:
            QgsProject.instance().removeMapLayer(self._preview_id)
        self._preview_id = None

    def _cleanup(self, *_):
        """Dialog closed: drop the live preview and its temporary files."""
        self._timer.stop()
        self._remove_preview()
        if self._preview_dir:
            shutil.rmtree(self._preview_dir, ignore_errors=True)
            self._preview_dir = None
        self._context = None

    # ------------------------------------------------------------------
    # saving
    # ------------------------------------------------------------------
    def browse(self):
        a, b = self.year_a.currentData(), self.year_b.currentData()
        default = f"Balikpapan_Investment_Priority_{a}_{b}.tif"
        path, _ = QFileDialog.getSaveFileName(
            self, "Save priority raster", default, "GeoTIFF (*.tif)"
        )
        if path:
            if not path.lower().endswith(".tif"):
                path += ".tif"
            self.output_edit.setText(path)

    def save_map(self):
        params = self._params()
        if params.year_a is None or params.year_b is None:
            self._report("Load at least two GHSL layers first.", True)
            return
        if params.year_a >= params.year_b:
            self._report("The earlier year must be before the later year.", True)
            return
        if not self.output_edit.text().strip():
            self.browse()
            if not self.output_edit.text().strip():
                return
        output_path = self.output_edit.text().strip()

        self._timer.stop()
        self.last_layer = None
        self.save_button.setEnabled(False)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            result = compute_priority(
                params, output_path, progress=self._progress, context=self._context
            )
        except Exception as e:
            QApplication.restoreOverrideCursor()
            self.save_button.setEnabled(True)
            self.status_label.setText("Failed.")
            QMessageBox.critical(self, "Priority map failed", str(e))
            return
        QApplication.restoreOverrideCursor()
        self.save_button.setEnabled(True)
        self._context = result.context

        try:
            self._remove_preview()      # the saved map replaces the preview
            self._add_result_layers(result, params)
        except Exception as e:
            self.status_label.setText("Raster written, but it could not be displayed.")
            QMessageBox.critical(
                self, "Priority map",
                f"The raster was saved to:\n{result.output_path}\n\n"
                f"but showing it in QGIS failed:\n{e}",
            )
            return

        self._show_classes(result.classes)
        self._show_drivers(result.drivers)
        message = f"Saved: {result.output_path}"
        if result.component_paths:
            message += f"\n{len(result.component_paths)} component rasters saved beside it."
        if result.notes:
            message += "\n" + "\n".join("• " + n for n in result.notes)
        self.status_label.setText(message)

    def _add_result_layers(self, result, params):
        project = QgsProject.instance()
        root = project.layerTreeRoot()

        # Component rasters go in their own group (hidden until ticked).
        if result.component_paths:
            group_name = f"Priority components {params.year_a}-{params.year_b}"
            old = root.findGroup(group_name)
            if old is not None:
                project.removeMapLayers([t.layerId() for t in old.findLayers()])
                root.removeChildNode(old)
            group = root.insertGroup(0, group_name)
            for key, path in result.component_paths.items():
                comp = QgsRasterLayer(path, COMPONENT_LABELS.get(key, key))
                if comp.isValid():
                    style_priority_layer(comp, vmax=1.0)
                    project.addMapLayer(comp, False)
                    group.addLayer(comp)
            group.setExpanded(False)
            group.setItemVisibilityChecked(False)

        title = (
            f"Investment Priority {params.year_a}-{params.year_b} "
            f"({self.preset.currentText()})"
        )
        layer = QgsRasterLayer(result.output_path, title)
        if not layer.isValid():
            raise RuntimeError("Could not load the output raster.")
        style_priority_layer(layer)
        project.addMapLayer(layer)      # added on top, above the group
        self.last_layer = layer

    # ------------------------------------------------------------------
    # result tables
    # ------------------------------------------------------------------
    @staticmethod
    def _fill(table, rows):
        table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            for j, text in enumerate(row):
                item = QTableWidgetItem(text)
                if j:
                    item.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    )
                table.setItem(i, j, item)

    def _show_classes(self, rows):
        self._fill(
            self.class_table,
            [(label, f"{cells:,}", f"{km2:,.2f}") for label, cells, km2 in rows],
        )

    def _show_drivers(self, rows):
        self._fill(self.driver_table, [(name, f"{value:.2f}") for name, value in rows])
