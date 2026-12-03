"""Historical built-up development (GHSL, 2000-2025).

Pure analysis logic: no dialogs here. Reads the six layers
GHSL_Balikpapan_<year> from the QGIS project, totals the built-up surface
per year, and works out the change between epochs.

GHSL built-up surface cells hold built-up area in m2, so summing cell
values gives total built-up area regardless of the raster's cell size.
"""
import csv
from dataclasses import dataclass
from typing import Optional

import processing
from qgis.core import (
    Qgis,
    QgsColorRampShader,
    QgsDistanceArea,
    QgsGradientColorRamp,
    QgsProject,
    QgsRasterLayer,
    QgsRasterShader,
    QgsSingleBandPseudoColorRenderer,
    QgsVectorLayer,
)
from qgis.PyQt.QtGui import QColor

YEARS = (2000, 2005, 2010, 2015, 2020, 2025)
LAYER_TEMPLATE = "GHSL_Balikpapan_{year}"
M2_PER_KM2 = 1_000_000.0


@dataclass
class YearResult:
    year: int
    builtup_km2: float
    change_km2: Optional[float] = None   # vs previous epoch
    change_pct: Optional[float] = None   # vs previous epoch
    share_pct: Optional[float] = None    # of boundary area (only if a boundary is given)


def find_ghsl_layers(project=None, years=YEARS):
    """Return {year: QgsRasterLayer}; raise ValueError listing any missing layers."""
    project = project or QgsProject.instance()
    layers, missing = {}, []
    for year in years:
        name = LAYER_TEMPLATE.format(year=year)
        found = [
            lyr for lyr in project.mapLayersByName(name)
            if isinstance(lyr, QgsRasterLayer) and lyr.isValid()
        ]
        if found:
            layers[year] = found[0]
        else:
            missing.append(name)
    if missing:
        raise ValueError("Missing raster layer(s): " + ", ".join(missing))
    return layers


def _layer_from_result(value):
    """processing.run returns a layer object or a layer id/path depending on version."""
    if isinstance(value, QgsVectorLayer):
        return value
    layer = QgsProject.instance().mapLayer(value)
    return layer if layer else QgsVectorLayer(value, "zonal", "ogr")


def raster_max(raster):
    result = processing.run(
        "native:rasterlayerstatistics", {"INPUT": raster, "BAND": 1}
    )
    return float(result["MAX"])


def builtup_sum_m2(raster, boundary=None):
    """Total built-up surface (m2): whole raster, or inside the boundary polygon(s)."""
    if boundary is None:
        result = processing.run(
            "native:rasterlayerstatistics", {"INPUT": raster, "BAND": 1}
        )
        return float(result["SUM"])

    result = processing.run(
        "native:zonalstatisticsfb",
        {
            "INPUT": boundary,
            "INPUT_RASTER": raster,
            "RASTER_BAND": 1,
            "COLUMN_PREFIX": "bu_",
            "STATISTICS": [1],  # 1 = sum
            "OUTPUT": "TEMPORARY_OUTPUT",
        },
    )
    out = _layer_from_result(result["OUTPUT"])
    return sum((f["bu_sum"] or 0) for f in out.getFeatures())


def boundary_area_km2(boundary):
    """Ellipsoidal area of all polygons in the boundary layer, in km2."""
    project = QgsProject.instance()
    calc = QgsDistanceArea()
    calc.setSourceCrs(boundary.crs(), project.transformContext())
    calc.setEllipsoid(project.ellipsoid())
    total_m2 = sum(
        calc.measureArea(f.geometry()) for f in boundary.getFeatures()
    )
    return calc.convertAreaMeasurement(
        total_m2, Qgis.AreaUnit.SquareKilometers
    )


def compute_historical(layers, boundary=None):
    """Build one YearResult per epoch, in year order."""
    area_km2 = boundary_area_km2(boundary) if boundary is not None else None
    results = []
    previous = None
    for year in sorted(layers):
        km2 = builtup_sum_m2(layers[year], boundary) / M2_PER_KM2
        row = YearResult(year=year, builtup_km2=km2)
        if previous is not None:
            row.change_km2 = km2 - previous
            row.change_pct = (row.change_km2 / previous * 100) if previous else None
        if area_km2:
            row.share_pct = km2 / area_km2 * 100
        results.append(row)
        previous = km2
    return results


def export_csv(results, path):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(
            ["year", "builtup_km2", "change_km2", "change_pct", "share_pct"]
        )
        for r in results:
            writer.writerow([
                r.year,
                round(r.builtup_km2, 4),
                "" if r.change_km2 is None else round(r.change_km2, 4),
                "" if r.change_pct is None else round(r.change_pct, 2),
                "" if r.share_pct is None else round(r.share_pct, 2),
            ])


def style_historical_layers(layers):
    """Give every epoch the same colour ramp and the same min/max, so the
    six maps can be compared by eye."""
    vmax = max(raster_max(lyr) for lyr in layers.values())
    if vmax <= 0:
        raise ValueError("Rasters contain no built-up values to style.")

    for lyr in layers.values():
        ramp = QgsGradientColorRamp(
            QColor(254, 224, 210, 0), QColor(127, 39, 4)
        )
        fn = QgsColorRampShader(0, vmax, ramp)
        fn.setColorRampType(Qgis.ShaderInterpolationMethod.Linear)
        fn.classifyColorRamp(5)

        shader = QgsRasterShader()
        shader.setRasterShaderFunction(fn)

        renderer = QgsSingleBandPseudoColorRenderer(lyr.dataProvider(), 1, shader)
        renderer.setClassificationMin(0)
        renderer.setClassificationMax(vmax)
        lyr.setRenderer(renderer)
        lyr.triggerRepaint()
