"""
Check Heritage Location resources for missing data and enrich the
result with Recorder names and MAPHSA Grid Square information.

The script:
1. Finds the latest Heritage Location main and groups export files.
2. Identifies Heritage Location resources with missing required fields.
3. Collects Recorder values from both the main and groups exports.
4. Converts Recorder resource IDs to Person/Organization names.
5. Adds the MAPHSA Grid Square to the missing-data report.
6. Writes the final report to a CSV file.

Input files:
- MAPHSA_Heritage_Location_Resource_Model*.csv
- MAPHSA_Heritage_Location_Resource_Model*_groups*.csv
- MAPHSA_Person_Organization_Resource_Model*.csv

Output:
- missing_data_hl.csv
"""

import pandas as pd
import json
import re
import glob
import os


# Export directory and output file.

export_dir = "/home/arches-admin/extraction/export"

output_file = os.path.join(
    export_dir,
    "missing_data_hl.csv"
)


# Find the latest export file.

def latest_export_csv(model_glob, groups=False):
    """
    Find the most recently modified export CSV.

    For groups=True, only *_groups files are selected.
    For groups=False, *_groups files are excluded.
    """

    files = sorted(
        glob.glob(os.path.join(export_dir, model_glob)),
        key=os.path.getmtime
    )

    if groups:
        files = [
            f for f in files
            if "_groups" in os.path.basename(f)
        ]
    else:
        files = [
            f for f in files
            if "_groups" not in os.path.basename(f)
        ]

    if not files:
        raise FileNotFoundError(
            f"No export file found matching '{model_glob}' "
            f"in {export_dir}"
        )

    return files[-1]


# Find the latest export files.

main_file = latest_export_csv(
    "MAPHSA_Heritage_Location_Resource_Model*.csv"
)

groups_file = latest_export_csv(
    "MAPHSA_Heritage_Location_Resource_Model*_groups*.csv",
    groups=True
)

person_org_file = latest_export_csv(
    "MAPHSA_Person_Organization_Resource_Model*.csv"
)


print("Main CSV       :", main_file)
print("Groups CSV     :", groups_file)
print("Person/Org CSV :", person_org_file)


# Read the export files.

def read_csv_safe(filename):
    """
    Read CSV while preserving values as strings.
    """

    try:
        return pd.read_csv(
            filename,
            dtype=str,
            keep_default_na=False,
            encoding="utf-8-sig",
            low_memory=False
        )

    except UnicodeDecodeError:
        return pd.read_csv(
            filename,
            dtype=str,
            keep_default_na=False,
            encoding="utf-8",
            low_memory=False
        )


def is_empty(value):
    """
    Check whether a value should be considered empty.
    """

    if value is None:
        return True

    value = str(value).strip()

    return value == "" or value.lower() in [
        "nan",
        "none",
        "<br>"
    ]


def extract_all_resource_ids(value):
    """
    Extract ALL resourceId values from a Recorder field.

    Works with proper JSON and also uses regex as fallback.
    """

    if is_empty(value):
        return []

    value = str(value).strip()

    resource_ids = []

    # Try proper JSON parsing first.

    try:

        data = json.loads(value)

        def recursive_extract(obj):

            if isinstance(obj, dict):

                if "resourceId" in obj:

                    rid = obj["resourceId"]

                    if rid and str(rid).strip():
                        resource_ids.append(
                            str(rid).strip()
                        )

                for v in obj.values():
                    recursive_extract(v)

            elif isinstance(obj, list):

                for item in obj:
                    recursive_extract(item)

        recursive_extract(data)

    except Exception:
        pass

    # Use regex as a fallback if JSON parsing did not
    # return any ResourceIDs.

    if not resource_ids:

        matches = re.findall(
            r'"resourceId"\s*:\s*"([^"]+)"',
            value
        )

        resource_ids.extend(matches)

    # Remove duplicates while preserving order.

    unique_ids = []

    for rid in resource_ids:

        rid = rid.strip()

        if rid and rid not in unique_ids:
            unique_ids.append(rid)

    return unique_ids


def combine_values(values):
    """
    Combine multiple values into one cell.

    Removes duplicates while preserving order.

    Recorder JSON values are converted to their resourceIds.
    """

    result = []

    for value in values:

        if is_empty(value):
            continue

        ids = extract_all_resource_ids(value)

        if ids:

            for rid in ids:

                if rid not in result:
                    result.append(rid)

        else:

            value = str(value).strip()

            if value and value not in result:
                result.append(value)

    return "; ".join(result)


def replace_recorder_uuids_with_names(value, name_map):
    """
    Replace Recorder ResourceIDs with Name (en)
    from the Person/Organization resource model.
    """

    if is_empty(value):
        return ""

    # Extract Recorder ResourceIDs from JSON.

    recorder_ids = extract_all_resource_ids(value)

    # If the value is already a semicolon-separated list,
    # use the individual ResourceIDs directly.

    if not recorder_ids:

        recorder_ids = [
            x.strip()
            for x in str(value).split(";")
            if x.strip()
        ]

    # Replace Recorder ResourceIDs with names.

    names = []

    for recorder_id in recorder_ids:

        recorder_id = recorder_id.strip()

        name = name_map.get(recorder_id)

        if name and name not in names:

            names.append(name)

        elif not name and recorder_id not in names:

            # Keep the ResourceID if no matching Name (en) exists.
            names.append(recorder_id)

    return "; ".join(names)


# Read the export files.

print("\nReading export files...")

main_df = read_csv_safe(main_file)

groups_df = read_csv_safe(groups_file)

person_org_df = read_csv_safe(person_org_file)


print(f"Main file rows    : {len(main_df):,}")
print(f"Groups file rows  : {len(groups_df):,}")
print(f"Person/Org rows   : {len(person_org_df):,}")


# Clean column names.

main_df.columns = main_df.columns.str.strip()

groups_df.columns = groups_df.columns.str.strip()

person_org_df.columns = person_org_df.columns.str.strip()


# Check required columns.

required_main_columns = [
    "ResourceID",
    "Heritage Location Information Source",
    "Heritage Location Name (en)",
    "Heritage Location Name Type",
    "Heritage Location Recorder",
    "Heritage Location Composition",
    "Previous Research Activities",
    "Heritage Location Certainty",
    "Spatial Coordinates",
    "MAPHSA Grid Square",
    "Heritage Location Type",
    "Heritage Location Type 2",
    "Geometry Extent",
    "Geometry Extent Certainty",
    "Dimension",
    "Measurement Value",
    "Measurement Unit",
    "Measurement Type"
]

for column in required_main_columns:

    if column not in main_df.columns:

        raise ValueError(
            f"Column '{column}' not found in main resource model CSV"
        )


required_groups_columns = [
    "ResourceID",
    "Heritage Location Recorder"
]

for column in required_groups_columns:

    if column not in groups_df.columns:

        raise ValueError(
            f"Column '{column}' not found in groups CSV"
        )


required_person_org_columns = [
    "ResourceID",
    "Name (en)"
]

for column in required_person_org_columns:

    if column not in person_org_df.columns:

        raise ValueError(
            f"Column '{column}' not found in "
            f"Person/Organization resource model CSV"
        )


# Normalize ResourceID values.

main_df["ResourceID"] = (
    main_df["ResourceID"]
    .astype(str)
    .str.strip()
)

groups_df["ResourceID"] = (
    groups_df["ResourceID"]
    .astype(str)
    .str.strip()
)

person_org_df["ResourceID"] = (
    person_org_df["ResourceID"]
    .astype(str)
    .str.strip()
)


# Check Heritage Location resources for missing data.

print("\nChecking Heritage Location missing data...")


res = {}


for _, row in main_df.iterrows():

    resource_id = row["ResourceID"]

    if not resource_id:
        continue

    if resource_id not in res:
        res[resource_id] = {}

    # Heritage Location Information Source.

    value = row["Heritage Location Information Source"]

    if not is_empty(value):

        res[resource_id][
            "Heritage Location Information Source"
        ] = value

    # Heritage Location Name.

    value = row["Heritage Location Name (en)"]

    if not is_empty(value):

        res[resource_id][
            "Heritage Location Name"
        ] = value

    # Heritage Location Name Type.

    value = row["Heritage Location Name Type"]

    if not is_empty(value):

        res[resource_id][
            "Heritage Location Name Type"
        ] = value

    # Heritage Location Recorder.

    value = row["Heritage Location Recorder"]

    if not is_empty(value):

        res[resource_id][
            "Heritage Location Recorder"
        ] = value

    # Heritage Location Composition.

    value = row["Heritage Location Composition"]

    if not is_empty(value):

        res[resource_id][
            "Heritage Location Composition"
        ] = value

    # Previous Research Activities.

    value = row["Previous Research Activities"]

    if not is_empty(value):

        res[resource_id][
            "Previous Research Activities"
        ] = value

    # Heritage Location Certainty.

    value = row["Heritage Location Certainty"]

    if not is_empty(value):

        res[resource_id][
            "Heritage Location Certainty"
        ] = value

    # Spatial Coordinates.

    value = row["Spatial Coordinates"]

    if not is_empty(value):

        res[resource_id][
            "Spatial Coordinates"
        ] = value

    # Heritage Location Type.

    value = row["Heritage Location Type"]

    if not is_empty(value):

        res[resource_id][
            "Heritage Location Type"
        ] = value

    # Heritage Location Type 2.

    value = row["Heritage Location Type 2"]

    if not is_empty(value):

        res[resource_id][
            "Heritage Location Type 2"
        ] = value

    # Geometry Extent.

    value = row["Geometry Extent"]

    if not is_empty(value):

        res[resource_id][
            "Geometry Extent"
        ] = value

    # Geometry Extent Certainty.

    value = row["Geometry Extent Certainty"]

    if not is_empty(value):

        res[resource_id][
            "Geometry Extent Certainty"
        ] = value

    # Dimension.

    value = row["Dimension"]

    if not is_empty(value):

        res[resource_id][
            "Dimension"
        ] = value

    # Measurement Value.

    value = row["Measurement Value"]

    if not is_empty(value):

        res[resource_id][
            "Measurement Value"
        ] = value

    # Measurement Unit.

    value = row["Measurement Unit"]

    if not is_empty(value):

        res[resource_id][
            "Measurement Unit"
        ] = value

    # Measurement Type.

    value = row["Measurement Type"]

    if not is_empty(value):

        res[resource_id][
            "Measurement Type"
        ] = value


# Create the missing-data list.

sites_to_check = {}


for resource_id, values in res.items():

    missing = []

    if not values.get(
        "Heritage Location Information Source"
    ):
        missing.append(
            "Missing information source"
        )

    if not values.get(
        "Heritage Location Name"
    ):
        missing.append(
            "Missing heritage location name"
        )

    if not values.get(
        "Heritage Location Name Type"
    ):
        missing.append(
            "Missing heritage location name type"
        )

    if not values.get(
        "Heritage Location Recorder"
    ):
        missing.append(
            "Missing heritage location recorder"
        )

    if not values.get(
        "Heritage Location Composition"
    ):
        missing.append(
            "Missing heritage location composition"
        )

    if not values.get(
        "Previous Research Activities"
    ):
        missing.append(
            "Missing previous research activities"
        )

    if not values.get(
        "Heritage Location Certainty"
    ):
        missing.append(
            "Missing heritage location certainty"
        )

    if not values.get(
        "Spatial Coordinates"
    ):
        missing.append(
            "Missing spatial coordinates"
        )
    # Heritage Location Type 2 requires Heritage Location Type.

    if values.get(
        "Heritage Location Type 2"
    ) and not values.get(
        "Heritage Location Type"
    ):

        missing.append(
            "Missing heritage location type "
        )
    
    # Geometry Extent requires Geometry Extent Certainty.

    if values.get(
        "Geometry Extent"
    ) and not values.get(
        "Geometry Extent Certainty"
    ):

        missing.append(
            "Missing geometry extent certainty "
        )
    
    # Dimension requires Measurement Value, Measurement Unit, and Measurement Type.

    if values.get("Dimension"):

        if not values.get("Measurement Value"):

            missing.append(
                "Missing measurement value "
            )

        if not values.get("Measurement Unit"):

            missing.append(
                "Missing measurement unit "
            )

        if not values.get("Measurement Type"):

            missing.append(
                "Missing measurement type "
            )

    if missing:

        sites_to_check[resource_id] = missing


print(
    f"ResourceIDs with missing data: "
    f"{len(sites_to_check):,}"
)


# Create the missing-data DataFrame.

missing_rows = []


# Define all possible missing-data categories
# and their corresponding output column names.

missing_categories = [
    (
        "Missing heritage location name",
        "Heritage Location Name"
    ),
    (
        "Missing heritage location name type",
        "Heritage Location Name Type"
    ),
    (
        "Missing heritage location composition",
        "Heritage Location Composition"
    ),
    (
        "Missing heritage location type ",
        "Heritage Location Type"
    ),
    (
        "Missing previous research activities",
        "Previous Research Activities"
    ),
    (
        "Missing spatial coordinates",
        "Spatial Coordinates"
    ),
    (
        "Missing heritage location certainty",
        "Heritage Location Certainty"
    ),
    (
        "Missing geometry extent certainty ",
        "Geometry Extent Certainty"
    ),
    (
        "Missing measurement value ",
        "Measurement Value"
    ),
    (
        "Missing measurement unit ",
        "Measurement Unit "        
    ),
    (
        "Missing measurement type ",
        "Measurement Type ",
    ),
    (
        "Missing information source",
        "Heritage Location Information Source"
    ),
    (
        "Missing heritage location recorder",
        "Recorder"
    )
]


for resource_id, missing_values in sites_to_check.items():

    row = {
        "ResourceID": resource_id
    }

    # Mark each missing-data category with MISSING.

    for internal_name, column_name in missing_categories:

        if internal_name in missing_values:

            row[column_name] = "MISSING"

        else:

            row[column_name] = ""

    missing_rows.append(row)

if missing_rows:

    missing_df = pd.DataFrame(missing_rows)

else:

    missing_df = pd.DataFrame(
        columns=[
            "ResourceID"
        ]
        + [
            column_name
            for _, column_name in missing_categories
        ]
    )


# Create the Person/Organization ResourceID -> Name (en) map.

print("\nCreating Person/Organization Name map...")


person_org_name_map = {}


for _, row in person_org_df.iterrows():

    resource_id = str(
        row["ResourceID"]
    ).strip()

    name = str(
        row["Name (en)"]
    ).strip()

    if (
        resource_id
        and not is_empty(name)
    ):

        if resource_id not in person_org_name_map:

            person_org_name_map[
                resource_id
            ] = name


print(
    f"Person/Organization names loaded: "
    f"{len(person_org_name_map):,}"
)


# Collect Recorder values from the main export.

print("\nProcessing Recorder values from main file...")


main_recorder_map = {}


for resource_id, group in main_df.groupby(
    "ResourceID",
    sort=False
):

    values = group[
        "Heritage Location Recorder"
    ].tolist()

    combined = combine_values(values)

    if combined:

        main_recorder_map[
            resource_id
        ] = combined


# Create the MAPHSA Grid Square map.

print("Processing MAPHSA Grid Square values...")


grid_map = {}


for resource_id, group in main_df.groupby(
    "ResourceID",
    sort=False
):

    values = group[
        "MAPHSA Grid Square"
    ].tolist()

    cleaned_values = []

    for value in values:

        if not is_empty(value):

            value = str(value).strip()

            if value not in cleaned_values:

                cleaned_values.append(value)

    if cleaned_values:

        grid_map[
            resource_id
        ] = "; ".join(cleaned_values)


# Collect Recorder values from the groups export.

print("Processing Recorder values from groups file...")


groups_recorder_map = {}


for resource_id, group in groups_df.groupby(
    "ResourceID",
    sort=False
):

    values = group[
        "Heritage Location Recorder"
    ].tolist()

    combined = combine_values(values)

    if combined:

        groups_recorder_map[
            resource_id
        ] = combined


# Combine Recorder values from the main and groups exports.

print(
    "Combining Recorder values from "
    "main and groups files..."
)


all_resource_ids = (
    set(main_recorder_map)
    | set(groups_recorder_map)
)


recorder_map = {}


for resource_id in all_resource_ids:

    values = []

    if resource_id in main_recorder_map:

        values.append(
            main_recorder_map[resource_id]
        )

    if resource_id in groups_recorder_map:

        values.append(
            groups_recorder_map[resource_id]
        )

    combined = combine_values(values)

    if combined:

        recorder_map[
            resource_id
        ] = combined


# Replace Recorder ResourceIDs with Person/Organization names.

print(
    "\nReplacing Recorder UUIDs "
    "with Name (en)..."
)


recorder_name_map = {}


for resource_id, recorder_value in recorder_map.items():

    recorder_name_map[
        resource_id
    ] = replace_recorder_uuids_with_names(
        recorder_value,
        person_org_name_map
    )


recorder_map = recorder_name_map


# Add Recorder and Grid Square values to the missing-data report.

print("\nMatching ResourceIDs...")


missing_df[
    "Heritage Location Recorder"
] = (
    missing_df["ResourceID"]
    .map(recorder_map)
    .fillna("")
)


missing_df[
    "MAPHSA Grid Square"
] = (
    missing_df["ResourceID"]
    .map(grid_map)
    .fillna("")
)


# Move the new columns after ResourceID.

columns = missing_df.columns.tolist()


columns.remove(
    "Heritage Location Recorder"
)

columns.remove(
    "MAPHSA Grid Square"
)


resource_index = (
    columns.index("ResourceID") + 1
)


columns.insert(
    resource_index,
    "Heritage Location Recorder"
)

columns.insert(
    resource_index + 1,
    "MAPHSA Grid Square"
)


missing_df = missing_df[columns]

# Keep all values unchanged.
# Only rename the second column and the last column.

columns = missing_df.columns.tolist()

columns[1] = "Recorder"
columns[-1] = "Heritage Location Recorder"

missing_df.columns = columns

# Remove columns that contain no data and no MISSING values.

columns_to_keep = ["ResourceID"]

for column in missing_df.columns:

    if column == "ResourceID":
        continue

    values = (
        missing_df[column]
        .astype(str)
        .str.strip()
    )

    has_data = values.ne("").any()
    has_missing = values.eq("MISSING").any()

    if has_data or has_missing:
        columns_to_keep.append(column)

removed_columns = [
    column
    for column in missing_df.columns
    if column not in columns_to_keep
]

missing_df = missing_df[columns_to_keep]


print("\nRemoved completely empty columns:")

if removed_columns:

    for column in removed_columns:
        print(f"  - {column}")

else:

    print("  None")


# Save the final output.

missing_df.to_csv(
    output_file,
    index=False,
    encoding="utf-8-sig"
)


# Print the final summary.

unique_missing_ids = (
    missing_df["ResourceID"]
    .nunique()
)


matched_recorder = (
    missing_df[
        "Recorder"
    ]
    .astype(str)
    .str.strip()
    .ne("")
    .sum()
)


matched_grid = (
    missing_df[
        "MAPHSA Grid Square"
    ]
    .astype(str)
    .str.strip()
    .ne("")
    .sum()
)


print("\n" + "=" * 60)
print("DONE")
print("=" * 60)


print("\nOutput file:")
print(f"  {output_file}")


print("\nRows in output:")
print(f"  {len(missing_df):,}")

print("\nUnique ResourceIDs:")
print(f"  {unique_missing_ids:,}")

print("\nRows with Recorder:")
print(f"  {matched_recorder:,}")


print("\nRows with MAPHSA Grid Square:")
print(f"  {matched_grid:,}")


print("\nRecorder values were collected from:")
print("  1. Main Resource Model CSV")
print("  2. Groups CSV")


print("\nIf a ResourceID has multiple Recorder IDs,")
print("ALL of them are kept in the same cell separated by ';'.")


print("\nFinished successfully.")