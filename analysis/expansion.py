"""Urban expansion detection: difference between two GHSL built-up rasters."""
from qgis.analysis import QgsRasterCalculator, QgsRasterCalculatorEntry
from qgis.core import QgsProject


def _entry(ref, layer):
    entry = QgsRasterCalculatorEntry()
    entry.ref = ref
    entry.raster = layer
    entry.bandNumber = 1
    return entry


def calculate_expansion(raster_2000, raster_2025, output_path):
    """Write (raster_2025 - raster_2000) to output_path and return the path.

    The first argument is the earlier raster, the second the later one
    (the names are historical; any two epochs work). The output uses the
    later raster's extent, size and CRS, so it works whether the rasters are
    in metres or degrees.
    """
    for layer in (raster_2000, raster_2025):
        if layer is None or not layer.isValid():
            raise ValueError("Invalid input raster layer")

    if raster_2000.crs() != raster_2025.crs():
        raise ValueError("Input rasters must use the same CRS")

    entries = [_entry("later@1", raster_2025), _entry("earlier@1", raster_2000)]

    calc = QgsRasterCalculator(
        '"later@1" - "earlier@1"',
        output_path,
        "GTiff",
        raster_2025.extent(),
        raster_2025.crs(),
        raster_2025.width(),
        raster_2025.height(),
        entries,
        QgsProject.instance().transformContext(),
    )

    status = calc.processCalculation()
    if status != QgsRasterCalculator.Result.Success:
        raise RuntimeError(
            "Raster calculation failed: " + (calc.lastError() or f"code {status}")
        )
    return output_path
