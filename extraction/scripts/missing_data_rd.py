"""
Check Radiocarbon Date resources for missing data and enrich the
result with Recorder names.

The script:
1. Finds the latest Radiocarbon Date main and groups export files.
2. Identifies Radiocarbon Date resources with missing required fields.
3. Collects Recorder values from both the main and groups exports.
4. Converts Recorder resource IDs to Person/Organization names.
5. Writes the final report to a CSV file.

Input files:
- MAPHSA_Radiocarbon_Date_Resource_Model*.csv
- MAPHSA_Radiocarbon_Date_Resource_Model*_groups*.csv
- MAPHSA_Person_Organization_Resource_Model*.csv

Output:
- missing_data_rd.csv
"""

import pandas as pd
import json
import re
import glob
import os


# FILE NAMES
export_dir = "/home/arches-admin/extraction/export"

output_file = os.path.join(
    export_dir,
    "missing_data_rd.csv"
)


# FIND LATEST EXPORT CSV
def latest_export_csv(model_glob, groups=False):
    """
    Find the most recently modified export CSV.

    For groups=True, only *_groups files are selected.
    For groups=False, *_groups and *_relations files are excluded.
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
            and "_relations" not in os.path.basename(f)
        ]

    if not files:
        raise FileNotFoundError(
            f"No export file found matching '{model_glob}' "
            f"in {export_dir}"
        )

    return files[-1]


# FIND LATEST FILES
main_file = latest_export_csv(
    "MAPHSA_Radiocarbon_Date_Resource_Model*.csv"
)

groups_file = latest_export_csv(
    "MAPHSA_Radiocarbon_Date_Resource_Model*_groups*.csv",
    groups=True
)

person_org_file = latest_export_csv(
    "MAPHSA_Person_Organization_Resource_Model*.csv"
)

print("Main CSV       :", main_file)
print("Groups CSV     :", groups_file)
print("Person/Org CSV :", person_org_file)


# HELPER FUNCTIONS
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

    # First try proper JSON parsing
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

    # Regex fallback
    if not resource_ids:
        matches = re.findall(
            r'"resourceId"\s*:\s*"([^"]+)"',
            value
        )
        resource_ids.extend(matches)

    # Remove duplicates while preserving order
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

    # Try to extract UUIDs from Recorder JSON
    recorder_ids = extract_all_resource_ids(value)

    # If already combined: UUID1; UUID2; UUID3
    if not recorder_ids:
        recorder_ids = [
            x.strip()
            for x in str(value).split(";")
            if x.strip()
        ]

    # Replace UUIDs with names
    names = []

    for recorder_id in recorder_ids:
        recorder_id = recorder_id.strip()
        name = name_map.get(recorder_id)

        if name and name not in names:
            names.append(name)

        elif not name and recorder_id not in names:
            # Keep UUID if no matching Name (en) exists
            names.append(recorder_id)

    return "; ".join(names)


# READ EXPORT FILES
print("\nReading export files...")

main_df = read_csv_safe(main_file)
groups_df = read_csv_safe(groups_file)
person_org_df = read_csv_safe(person_org_file)

print(f"Main file rows    : {len(main_df):,}")
print(f"Groups file rows  : {len(groups_df):,}")
print(f"Person/Org rows   : {len(person_org_df):,}")


# CLEAN COLUMN NAMES
main_df.columns = main_df.columns.str.strip()
groups_df.columns = groups_df.columns.str.strip()
person_org_df.columns = person_org_df.columns.str.strip()


# CHECK REQUIRED COLUMNS
required_main_columns = [
    "ResourceID",
    "Laboratory Number (en)",
    "Conventional Radiocarbon Age",
    "Standard Deviation",
    "Material Dated (en)",
    "Radiocarbon Date Information Source",
    "Radiocarbon Date Recorder"
]

for column in required_main_columns:
    if column not in main_df.columns:
        raise ValueError(
            f"Column '{column}' not found "
            f"in Radiocarbon Date main resource model CSV"
        )

required_groups_columns = [
    "ResourceID",
    "Radiocarbon Date Recorder"
]

for column in required_groups_columns:
    if column not in groups_df.columns:
        raise ValueError(
            f"Column '{column}' not found "
            f"in Radiocarbon Date groups CSV"
        )

required_person_org_columns = [
    "ResourceID",
    "Name (en)"
]

for column in required_person_org_columns:
    if column not in person_org_df.columns:
        raise ValueError(
            f"Column '{column}' not found "
            f"in Person/Organization resource model CSV"
        )


# NORMALIZE ResourceID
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


# STEP 1 - CHECK RADIOCARBON DATE MISSING DATA
print("\nChecking Radiocarbon Date missing data...")

res = {}

for _, row in main_df.iterrows():
    resource_id = row["ResourceID"]

    if not resource_id:
        continue

    if resource_id not in res:
        res[resource_id] = {}

    value = row["Laboratory Number (en)"]
    if not is_empty(value):
        res[resource_id]["Laboratory Number"] = value

    value = row["Conventional Radiocarbon Age"]
    if not is_empty(value):
        res[resource_id]["Conventional Radiocarbon Age"] = value

    value = row["Standard Deviation"]
    if not is_empty(value):
        res[resource_id]["Standard Deviation"] = value

    value = row["Material Dated (en)"]
    if not is_empty(value):
        res[resource_id]["Material Dated"] = value

    value = row["Radiocarbon Date Information Source"]
    if not is_empty(value):
        res[resource_id][
            "Radiocarbon Date Information Source"
        ] = value

    value = row["Radiocarbon Date Recorder"]
    if not is_empty(value):
        res[resource_id][
            "Radiocarbon Date Recorder"
        ] = value


# CREATE MISSING DATA LIST
sites_to_check = {}

for resource_id, values in res.items():
    missing = []

    if not values.get("Laboratory Number"):
        missing.append("Missing Laboratory Number")

    if not values.get("Conventional Radiocarbon Age"):
        missing.append(
            "Missing Conventional Radiocarbon Age"
        )

    if not values.get("Standard Deviation"):
        missing.append("Missing Standard Deviation")

    if not values.get("Material Dated"):
        missing.append("Missing Material Dated")

    if not values.get(
        "Radiocarbon Date Information Source"
    ):
        missing.append(
            "Missing Radiocarbon Date Information Source"
        )

    if not values.get("Radiocarbon Date Recorder"):
        missing.append(
            "Missing radiocarbon date recorder"
        )

    if missing:
        sites_to_check[resource_id] = missing


print(
    f"ResourceIDs with missing data: "
    f"{len(sites_to_check):,}"
)


# CREATE MISSING DATA DATAFRAME

missing_rows = []

# Define all possible missing-data categories
# and their corresponding output column names.

missing_categories = [
    (
        "Missing Laboratory Number",
        "Laboratory Number"
    ),
    (
        "Missing Conventional Radiocarbon Age",
        "Conventional Radiocarbon Age"
    ),
    (
        "Missing Standard Deviation",
        "Standard Deviation"
    ),
    (
        "Missing Material Dated",
        "Material Dated"
    ),
    (
        "Missing Radiocarbon Date Information Source",
        "Radiocarbon Date Information Source"
    ),
    (
        "Missing radiocarbon date recorder",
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
        columns=["ResourceID"]
        + [column_name for _, column_name in missing_categories]
    )


# STEP 2 - CREATE PERSON / ORGANIZATION NAME MAP
print(
    "\nCreating Person/Organization Name map..."
)

person_org_name_map = {}

for _, row in person_org_df.iterrows():
    resource_id = str(
        row["ResourceID"]
    ).strip()

    name = str(
        row["Name (en)"]
    ).strip()

    if resource_id and not is_empty(name):
        if resource_id not in person_org_name_map:
            person_org_name_map[resource_id] = name

print(
    f"Person/Organization names loaded: "
    f"{len(person_org_name_map):,}"
)


# STEP 3 - CREATE RECORDER MAP FROM MAIN FILE
print(
    "\nProcessing Recorder values from main file..."
)

main_recorder_map = {}

for resource_id, group in main_df.groupby(
    "ResourceID",
    sort=False
):
    values = group[
        "Radiocarbon Date Recorder"
    ].tolist()

    combined = combine_values(values)

    if combined:
        main_recorder_map[
            resource_id
        ] = combined


# STEP 4 - CREATE RECORDER MAP FROM GROUPS FILE
print(
    "Processing Recorder values from groups file..."
)

groups_recorder_map = {}

for resource_id, group in groups_df.groupby(
    "ResourceID",
    sort=False
):
    values = group[
        "Radiocarbon Date Recorder"
    ].tolist()

    combined = combine_values(values)

    if combined:
        groups_recorder_map[
            resource_id
        ] = combined


# STEP 5 - COMBINE RECORDER VALUES FROM MAIN + GROUPS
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
        recorder_map[resource_id] = combined


# STEP 6 - REPLACE RECORDER UUIDS WITH NAMES
print(
    "\nReplacing Recorder UUIDs "
    "with Name (en)..."
)

recorder_name_map = {}

for resource_id, recorder_value in (
    recorder_map.items()
):
    recorder_name_map[
        resource_id
    ] = replace_recorder_uuids_with_names(
        recorder_value,
        person_org_name_map
    )

recorder_map = recorder_name_map


# STEP 7 - ADD RECORDER TO MISSING DATA
print("\nMatching ResourceIDs...")

missing_df[
    "Radiocarbon Date Recorder"
] = (
    missing_df["ResourceID"]
    .map(recorder_map)
    .fillna("")
)


# MOVE RECORDER COLUMN AFTER ResourceID
columns = missing_df.columns.tolist()

columns.remove(
    "Radiocarbon Date Recorder"
)

resource_index = (
    columns.index("ResourceID") + 1
)

columns.insert(
    resource_index,
    "Radiocarbon Date Recorder"
)

missing_df = missing_df[columns]


# Keep all values unchanged.
# Only rename the second column and the last column.

columns = missing_df.columns.tolist()

columns[1] = "Recorder"
columns[-1] = "Radiocarbon Date Recorder"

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


# SUMMARY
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

print("\nRecorder values were collected from:")
print("  1. Main Resource Model CSV")
print("  2. Groups CSV")

print(
    "\nIf a ResourceID has multiple Recorder IDs, "
    "ALL of them are kept in the same cell separated by ';'."
)

print("\nFinished successfully.")