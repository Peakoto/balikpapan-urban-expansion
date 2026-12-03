
import processing
import math

from qgis.core import QgsProject


def calculate_expansion(
    raster_2000,
    raster_2025,
    output_path
):
    """
    Calculate urban expansion by subtracting the earlier
    GHSL built-up surface from the later GHSL built-up surface.

    Parameters:
        raster_2000: GHSL raster for the earlier year.
        raster_2025: GHSL raster for the later year.
        output_path: Destination path for the output GeoTIFF.

    Returns:
        Path to the generated raster.
    """

    # 1. Validate input raster layers
    if not raster_2000.isValid():
        raise ValueError("The 2000 raster layer is invalid.")

    if not raster_2025.isValid():
        raise ValueError("The 2025 raster layer is invalid.")

    # 2. Check CRS compatibility
    if raster_2000.crs() != raster_2025.crs():
        raise ValueError(
            "Input rasters must use the same CRS."
        )

    # 3. Check that both rasters have Band 1
    if raster_2000.bandCount() < 1 or raster_2025.bandCount() < 1:
        raise ValueError(
            "Both input rasters must contain Band 1."
        )

    # 4. Check pixel size compatibility
    pixel_x_2000 = abs(raster_2000.rasterUnitsPerPixelX())
    pixel_y_2000 = abs(raster_2000.rasterUnitsPerPixelY())

    pixel_x_2025 = abs(raster_2025.rasterUnitsPerPixelX())
    pixel_y_2025 = abs(raster_2025.rasterUnitsPerPixelY())

    if not (
        math.isclose(pixel_x_2000, pixel_x_2025, rel_tol=1e-6)
        and math.isclose(pixel_y_2000, pixel_y_2025, rel_tol=1e-6)
        and math.isclose(pixel_x_2025, pixel_y_2025, rel_tol=1e-6)
    ):
        raise ValueError(
            "Input rasters must have compatible square pixel sizes."
        )

    # 5. Check that the rasters overlap
    if not raster_2000.extent().intersects(raster_2025.extent()):
        raise ValueError(
            "The input rasters do not overlap."
        )

    # 6. Create raster calculator expression
    # Band 1 = built_surface

    expression = (
        f'"{raster_2025.name()}@1" - '
        f'"{raster_2000.name()}@1"'
    )

    # 7. Execute raster calculation
    result = processing.run(
        "qgis:rastercalculator",
        {
            "EXPRESSION": expression,

            "LAYERS": [
                raster_2000,
                raster_2025
            ],

            "CELLSIZE": pixel_x_2025,

            "EXTENT": raster_2025.extent(),

            "CRS": raster_2025.crs(),

            "OUTPUT": output_path
        }
    )

    # 8. Return generated raster path
    return result["OUTPUT"]
