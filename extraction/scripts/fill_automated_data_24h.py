"""
Enrich the latest 24-hour filtered export with spatial and environmental data.

The script:
1. Finds and reads the latest filtered CSV file.
2. Normalizes Geometry Extent geometries.
3. Extracts geographic coordinates from Spatial Coordinates.
4. Enriches the coordinates with grid, soil, geology, elevation,
   waterways, country, drainage basin, and land-cover information.
5. Extracts administrative division names and types.
6. Normalizes protection dates using EDTF.
7. Combines the enriched data with the original export.
8. Writes the final enriched CSV file.

Input files:
- MAPHSA_Heritage_Location_Resource_Model*_last24h.csv (from the filtered/export directory).
- Spatial datasets and raster files from the /data/Datasets directory.
- enrichment_lookup_tables.xlsx

Output:
- MAPHSA_Heritage_Location_Resource_Model*_last24h_enriched.csv (saved in the filtered/export directory).
"""

import geopandas as gpd
import pandas as pd
import rasterio
import numpy as np
import shapely
import glob
import os
import re

from edtf import parse_edtf
from shapely.geometry import (
    GeometryCollection,
    Polygon,
    MultiPolygon,
    LineString,
    MultiLineString,
    Point,
    MultiPoint,
)
from shapely import wkt


# CONFIGURATION

BASE_DIR = "/home/arches-admin/extraction"
DATASET_DIR = "/data/Datasets"

filtered_dir = f"{BASE_DIR}/export/filtered"


# FIND LATEST FILTERED EXPORT CSV

last24h_files = sorted(
    glob.glob(os.path.join(filtered_dir, "*_last24h.csv")),
    key=os.path.getmtime
)

if not last24h_files:
    raise FileNotFoundError(
        f"No *_last24h.csv files found in {filtered_dir}"
    )

last24h_csv = last24h_files[-1]

print(f"Reading file:\n{last24h_csv}")

sheet = pd.read_csv(last24h_csv, low_memory=False)


# NORMALIZE GEOMETRY EXTENT

for i, row in sheet.iterrows():

    geom_ext = row["Geometry Extent"]

    if not pd.isna(geom_ext):

        geom_ext = re.sub(r'\bZ\b', '', geom_ext)
        geom_ext = re.sub(
            r'(-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\s+'
            r'(-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\s+'
            r'(-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)',
            r'\1 \2',
            geom_ext
        )

        geom = wkt.loads(geom_ext)

        features = []

        for g in geom.geoms:

            if isinstance(g, (MultiPolygon, MultiLineString, MultiPoint)):
                features.extend(list(g.geoms))
            else:
                features.append(g)

        if features:
            geom_ext = GeometryCollection(features).wkt

        sheet.at[i, "Geometry Extent"] = geom_ext


# EXTRACT SPATIAL COORDINATES

coords = sheet[["ResourceID", "Spatial Coordinates"]].dropna()
coords = coords.drop_duplicates(
    subset=["ResourceID"],
    keep="first"
).reset_index(drop=True)


def get_coords(x):
    if "POINT" not in x and "POLYGON" in x:
        polygon = shapely.from_wkt(x)
        centroid = polygon.centroid
        xy = centroid.coords[0]
    else:
        xy = x.split("POINT (")[1].split(")")[0].split(" ")

    return float(xy[0]), float(xy[1])


coord_df = []

for i in range(len(coords)):
    try:
        lon, lat = get_coords(coords.iloc[i]["Spatial Coordinates"])

        coord_df.append({
            "ResourceID": coords.iloc[i]["ResourceID"],
            "Longitude": lon,
            "Latitude": lat
        })

    except Exception as e:
        print("Error at index:", i)
        print("ResourceID:", coords.iloc[i]["ResourceID"])
        print("Value:", coords.iloc[i]["Spatial Coordinates"])
        print("Error:", e)
        continue

coord_df = pd.DataFrame(coord_df)

if coord_df.empty:
    print("No valid coordinates found.")
    exit()


# RASTER VALUE EXTRACTION

def extract_tif_values(df, tif_path):
    with rasterio.open(tif_path) as src:
        coords = list(zip(df["Longitude"], df["Latitude"]))
        values = [val[0] for val in src.sample(coords)]

    return values


# LOAD SPATIAL DATASETS

grid = gpd.read_file(f"{DATASET_DIR}/MAPHSA_Grid.gpkg")
soils = gpd.read_file(f"{DATASET_DIR}/HWSD2_South_America.gpkg")
geo = gpd.read_file(f"{DATASET_DIR}/GMSA_Chronostratigraphic_Units.gpkg")
rivers = gpd.read_file(f"{DATASET_DIR}/OSM_Hydrology_South_America_Waterways.gpkg")
gadm = gpd.read_file(f"{DATASET_DIR}/GADM_South_America.gpkg")
basins = gpd.read_file(f"{DATASET_DIR}/SDG6_Basin_Map_South_America.gpkg")


# LOAD VOCABULARIES

mapbiomas_df = pd.read_excel(
    f"{DATASET_DIR}/enrichment_lookup_tables.xlsx",
    sheet_name="MapBiomas"
)

esa_df = pd.read_excel(
    f"{DATASET_DIR}/enrichment_lookup_tables.xlsx",
    sheet_name="ESA-Guianas"
)

ESA_COUNTRIES = ["Guyana", "Suriname", "French Guiana"]

# MapBiomas: (Country, Pixel ID) -> Land Cover Class
mapbiomas_dict = {
    (row["Country"], row["Pixel ID"]): row["New Land Cover Class"]
    for _, row in mapbiomas_df.iterrows()
}

# ESA: Pixel ID -> Land Cover Class
esa_dict = {
    row["Pixel ID"]: row["New Land Cover Class"]
    for _, row in esa_df.iterrows()
}

soil_df = pd.read_excel(
    f"{DATASET_DIR}/enrichment_lookup_tables.xlsx",
    sheet_name="HWSD"
)

soil_df.columns = soil_df.columns.str.strip()

soil_dict = {
    row["WRB 2022 Code"]: row["WRB 2022 Name"]
    for _, row in soil_df.iterrows()
}


# ENRICH SPATIAL DATA

def extract_data(df, grid):

    # Create point geometries
    gdf = gpd.GeoDataFrame(
        df,
        geometry=gpd.points_from_xy(df["Longitude"], df["Latitude"]),
        crs=grid.crs
    )

    # Grid
    joined = gpd.sjoin(
        gdf,
        grid[["GridID", "geometry"]],
        predicate="within"
    )
    joined = joined.drop(columns=["index_right"])

    # Soil
    joined = gpd.sjoin(
        joined,
        soils[["HWSD2_SMU_WRB4", "geometry"]],
        predicate="within",
        how="left"
    )
    joined = joined.drop(columns=["index_right"])

    # Bedrock geology
    joined = gpd.sjoin(
        joined,
        geo[["Rock_type", "Type", "geometry"]],
        predicate="within",
        how="left"
    )
    joined = joined.drop(columns=["index_right"])

    joined["Bedrock Geology"] = (
        joined["Rock_type"].fillna("") + ">" +
        joined["Type"].fillna("")
    ).replace(">", None)

    joined = joined.drop(columns=["Rock_type", "Type"])

    joined = joined.rename(columns={
        "HWSD2_SMU_WRB4": "Soil Classification",
        "GridID": "MAPHSA Grid Square"
    })

    joined["Soil Classification"] = joined["Soil Classification"].map(soil_dict)

    # Elevation
    elevation_values = extract_tif_values(
        joined,
        f"{DATASET_DIR}/SRTMGL1_003_South_America.tif"
    )

    joined["Elevation"] = list(map(int, elevation_values))

    # Waterways
    joined = gpd.sjoin_nearest(
        joined,
        rivers[["geometry", "name", "waterway"]],
        how="left"
    )

    joined = joined.rename(columns={
        "name": "Waterway Name",
        "waterway": "Waterway Type"
    })

    joined["Waterway Type"] = joined["Waterway Type"].map({
        "river": "River",
        "stream": "Stream",
        "tidal_channel": "Tidal Channel"
    })
    joined = joined.drop(columns=["index_right"])

    # Country
    joined = gpd.sjoin_nearest(
        joined,
        gadm[["NAME_0", "geometry"]],
        how="left"
    )

    joined = joined.rename(columns={"NAME_0": "Country Name"})
    joined = joined.drop(columns=["index_right"])

    # Drainage basin
    joined = gpd.sjoin(
        joined,
        basins[["MAJ_NAME", "SUB_NAME", "geometry"]],
        predicate="within",
        how="left"
    )

    joined = joined.rename(columns={
        "MAJ_NAME": "Drainage Basin Name",
        "SUB_NAME": "Drainage Sub-basin Name"
    })

    joined = joined.drop(columns=["index_right"])

    # Land cover
    land_cover_values = [np.nan] * len(joined)

    lc_values_br = extract_tif_values(
        joined,
        f"{DATASET_DIR}/MapBiomas_Brazil_2024.tif"
    )

    lc_values_co = extract_tif_values(
        joined,
        f"{DATASET_DIR}/MapBiomas_Colombia_2024.tif"
    )

    lc_values_ar = extract_tif_values(
        joined,
        f"{DATASET_DIR}/MapBiomas_Argentina_2024.tif"
    )

    lc_values_ch = extract_tif_values(
        joined,
        f"{DATASET_DIR}/MapBiomas_Chile_2024.tif"
    )

    lc_values_ur = extract_tif_values(
        joined,
        f"{DATASET_DIR}/MapBiomas_Uruguay_2024.tif"
    )

    lc_values_pa = extract_tif_values(
        joined,
        f"{DATASET_DIR}/MapBiomas_Paraguay_2023.tif"
    )

    lc_values_bo = extract_tif_values(
        joined,
        f"{DATASET_DIR}/MapBiomas_Bolivia_2024.tif"
    )

    lc_values_pe = extract_tif_values(
        joined,
        f"{DATASET_DIR}/MapBiomas_Peru_2024.tif"
    )

    lc_values_ec = extract_tif_values(
        joined,
        f"{DATASET_DIR}/MapBiomas_Ecuador_2024.tif"
    )

    lc_values_ve = extract_tif_values(
        joined,
        f"{DATASET_DIR}/MapBiomas_Venezuela_2024.tif"
    )

    lc_values_gu = extract_tif_values(
        joined,
        f"{DATASET_DIR}/ESA_WorldCover_Guyana_2021.tif"
    )

    lc_values_fg = extract_tif_values(
        joined,
        f"{DATASET_DIR}/ESA_WorldCover_French_Guiana_2021.tif"
    )

    lc_values_su = extract_tif_values(
        joined,
        f"{DATASET_DIR}/ESA_WorldCover_Suriname_2021.tif"
    )

    # Assign valid land-cover pixel IDs
    for i in range(len(joined)):
        if lc_values_br[i] > 0:
            land_cover_values[i] = lc_values_br[i]
        if lc_values_co[i] > 0:
            land_cover_values[i] = lc_values_co[i]
        if lc_values_ar[i] > 0:
            land_cover_values[i] = lc_values_ar[i]
        if lc_values_ch[i] > 0:
            land_cover_values[i] = lc_values_ch[i]
        if lc_values_ur[i] > 0:
            land_cover_values[i] = lc_values_ur[i]
        if lc_values_pa[i] > 0:
            land_cover_values[i] = lc_values_pa[i]
        if lc_values_bo[i] > 0:
            land_cover_values[i] = lc_values_bo[i]
        if lc_values_pe[i] > 0:
            land_cover_values[i] = lc_values_pe[i]
        if lc_values_ec[i] > 0:
            land_cover_values[i] = lc_values_ec[i]
        if lc_values_ve[i] > 0:
            land_cover_values[i] = lc_values_ve[i]
        if lc_values_gu[i] > 0:
            land_cover_values[i] = lc_values_gu[i]
        if lc_values_fg[i] > 0:
            land_cover_values[i] = lc_values_fg[i]
        if lc_values_su[i] > 0:
            land_cover_values[i] = lc_values_su[i]

    # Map pixel IDs to land-cover classes
    land_cover_class_values = []

    for i in range(len(joined)):
        pixel_id = land_cover_values[i]
        country = joined.iloc[i]["Country Name"]

        if pd.isna(pixel_id):
            land_cover_class_values.append(None)
            continue

        # ESA countries
        if country in ESA_COUNTRIES:
            lc_class = esa_dict.get(pixel_id, None)

        # MapBiomas countries
        else:
            lc_class = mapbiomas_dict.get((country, pixel_id), None)

        land_cover_class_values.append(lc_class)

    joined["Land Cover"] = land_cover_class_values

    # Administrative divisions
    cols = [
        col for col in gadm.columns
        if col.startswith("NAME_") or col.startswith("ENGTYPE_")
    ]

    cols.append("geometry")

    adm = gpd.sjoin(
        joined,
        gadm[cols],
        predicate="within",
        how="left"
    )

    levels = sorted([
        int(col.split("_")[1])
        for col in gadm.columns
        if col.startswith("NAME_") and col != "NAME_0"
    ])

    new_rows = []

    for idx, row in adm.iterrows():
        first = True

        for level in levels:
            name_col = f"NAME_{level}"
            type_col = f"ENGTYPE_{level}"

            if (
                name_col in row
                and pd.notna(row[name_col])
                and str(row[name_col]).strip() != ""
            ):

                new_row = {
                    "ResourceID": row["ResourceID"],
                    "Administrative Division Name": row[name_col],
                    "Administrative Division Type": row[type_col]
                }

                if first:
                    joined.at[idx, "Administrative Division Name"] = row[name_col]
                    joined.at[idx, "Administrative Division Type"] = row[type_col]
                    first = False
                else:
                    new_rows.append(new_row)

    joined = joined.drop(columns=["geometry", "Longitude", "Latitude"])

    new_df = pd.DataFrame(new_rows)
    joined = pd.concat([joined, new_df], ignore_index=True)

    # Sort and remove duplicate administrative divisions
    joined = joined.sort_values(
        by=["ResourceID", "MAPHSA Grid Square"]
    ).reset_index(drop=True)

    joined = joined.drop_duplicates(
        subset=[
            "ResourceID",
            "Administrative Division Name",
            "Administrative Division Type"
        ]
    )

    return joined


# ENRICH AND COMBINE DATA

new_data = extract_data(coord_df, grid)

final_data = pd.concat(
    [sheet, new_data],
    ignore_index=True
).sort_values(by="ResourceID").reset_index(drop=True)


# NORMALIZE PROTECTION DATES

for i, row in final_data.iterrows():

    pfd = row["Protection from Date"]

    if not pd.isna(pfd):
        try:
            final_data.at[i, "Protection from Date"] = str(parse_edtf(str(pfd)))
        except:
            final_data.at[i, "Protection from Date"] = ""

    ptd = row["Protection to Date"]

    if not pd.isna(ptd):
        try:
            final_data.at[i, "Protection to Date"] = str(parse_edtf(str(ptd)))
        except:
            final_data.at[i, "Protection to Date"] = ""


# EXPORT ENRICHED DATA

base_name = os.path.splitext(
    os.path.basename(last24h_csv)
)[0]

final_data.to_csv(
    f"{BASE_DIR}/export/filtered/{base_name}_enriched.csv",
    index=False
)
