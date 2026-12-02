import processing

def calculate_expansion(
    raster_2000,
    raster_2025,
    output_path
):
    # Validate input layers
    if not raster_2000.isValid() or not raster_2025.isValid():
        raise ValueError("Invalid input raster layer")

    # Check CRS compatibility
    if raster_2000.crs() != raster_2025.crs():
        raise ValueError("Input rasters must use the same CRS")

    # Check pixel size
    if raster_2000.rasterUnitsPerPixelX() != raster_2025.rasterUnitsPerPixelX():
        raise ValueError("Input rasters must have compatible pixel sizes")

    # Calculate difference between 2025 and 2000
    expression = (
        f'"{raster_2025.name()}@1" - '
        f'"{raster_2000.name()}@1"'
    )

    result = processing.run(
        "qgis:rastercalculator",
        {
            "EXPRESSION": expression,
            "LAYERS": [
                raster_2000,
                raster_2025
            ],
            "CELLSIZE": 100,
            "EXTENT": raster_2025.extent(),
            "CRS": raster_2025.crs(),
            "OUTPUT": output_path
        }
    )

    return result["OUTPUT"]
