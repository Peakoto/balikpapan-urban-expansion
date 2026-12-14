# Balikpapan-Urban-Expansion-QGIS-Plugin
A QGIS plugin to see the urban expansion in Balikpapan, East Kalimantan between the year 2000 to 2025

# PLUGINS
1. Plugin Features
1. Historical Built-up Development
Displays historical built-up development in Balikpapan using GHSL raster datasets from 2000, 2005, 2010, 2015, 2020, and 2025. This feature allows users to observe how built-up areas have changed over time and identify periods of significant urban development.

2. Urban Expansion Detection
Identifies changes in built-up areas between consecutive GHSL periods by comparing raster datasets. It highlights areas where built-up development has increased or decreased, helping users identify the spatial distribution and direction of urban expansion.

3. Infrastructure Distribution
Displays the distribution of infrastructure across Balikpapan using OpenStreetMap (OSM) datasets, including roads, railways, buildings, transport facilities, and points of interest (POIs). This provides geographical context for understanding the relationship between existing infrastructure and urban development.

4. Land-use Distribution
Visualizes land-use categories across Balikpapan using OpenStreetMap land-use data. This helps users understand the distribution of different land-use types and examine how urban development is situated within the city's broader land-use pattern.

Demand is a weighted mix of new built-up (growth between the two years), built-up density, and non-residential built-up. Your GHSL files have a second band, built_surface_nres, and the plugin uses it for the third factor.

Gap is a weighted mix of distance to the nearest road, bus stop or terminal, and school, clinic or hospital, all from your OSM layers.

Priority = Demand × Gap, rescaled to 0–100.

The output is a GeoTIFF on the same 100 m grid as GHSL, styled yellow (0) to dark red (100). Cells with no built-up, or inside protected areas or water, stay transparent.

# How to setup the python codes:

1. Open the active profile folder: In QGIS, click Settings > User Profiles > Open Active Profile Folder in the top menu bar.

2. Navigate to plugins: Once File Explorer opens your profile folder (usually named default), double-click the python folder, then open the plugins folder.

3. %APPDATA%\QGIS\QGIS3\profiles\default\python\plugins\ <- that is the place where you fork the github repository


# The files needed to run the plugin:

1. download the zip file at https://drive.google.com/file/d/1gTgCZHBFkLLGCOI9LCWzNKZh92LQvbEZ/view?usp=sharing

2. open "Balikpapan urban expansion.gpkg"

3. Click Plugins > Balikpapan Urban Analysis 

4. It should show 4 features that were added for this plugin

