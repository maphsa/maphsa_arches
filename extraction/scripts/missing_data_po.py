"""
Check Person/Organization resources for missing data and create
a structured CSV report with column headers.

The script:
1. Finds the latest Person/Organization main and groups export files.
2. Identifies Person/Organization resources with missing required fields.
3. Combines data from both the main and groups exports.
4. Creates a structured missing-data report.
5. Checks the Arches EditLog to identify the most recent non-admin editor
   for resources with missing data and maps that user to the corresponding
   Person/Organization Name (en) as the Recorder.
6. Writes the final report to a CSV file.

Input files:
- MAPHSA_Person_Organization_Resource_Model*.csv
- MAPHSA_Person_Organization_Resource_Model*_groups*.csv
- Arches EditLog (read-only, accessed through the Django database)

Output:
- missing_data_po.csv
"""

import pandas as pd
import glob
import os
import sys
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "maphsa_arches.settings")

# Add the Arches project directory to Python path
sys.path.insert(0,"/home/arches-admin/maphsa_arches")

import django
django.setup()
from arches.app.models import models


# FILE NAMES
export_dir = "/home/arches-admin/extraction/export"

output_file = os.path.join(
    export_dir,
    "missing_data_po.csv"
)

# PERSON/ORGANIZATION RECORDER MAPPING
RAFAEL_LOPES = "62acb625-1b45-4707-a8d8-40db1555bab0"
RODRIGO_OLIVEIRA = "3d9c1fe6-7975-456d-afe4-f699a0c6f8f0"
JONAS_GREGORIO = "a261e703-ba01-40e1-8a83-e38ed9ac25b6"
SEBASTIAN_FAJARDO = "f2c49758-f366-4b11-8f7b-5c97bd9dcfc4"
JUAN_VARGAS = "b28e7402-29c5-4fc1-96cb-0446125320d1"

ADMIN_USER_ID = "1"

USER_TO_PERSON = {
    "3": RAFAEL_LOPES,
    "4": RODRIGO_OLIVEIRA,
    "5": JONAS_GREGORIO,
    "6": SEBASTIAN_FAJARDO,
    "8": JUAN_VARGAS,
}

PERSON_ORGANIZATION_GRAPH_ID = "d62102fa-b12e-44c6-a8d9-09e88e864c96"

NO_USER = ("", "None", "null")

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
    "MAPHSA_Person_Organization_Resource_Model*.csv"
)

groups_file = latest_export_csv(
    "MAPHSA_Person_Organization_Resource_Model*_groups*.csv",
    groups=True
)

print("Main CSV   :", main_file)
print("Groups CSV :", groups_file)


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


def real_user_edits():
    """
    Return edit-log entries that have a real user ID.
    """
    return (
        models.EditLog.objects
        .exclude(userid__isnull=True)
        .exclude(userid__in=NO_USER)
    )


def last_editor(resourceid):
    """
    Find the most recent non-admin editor of the resource.

    If the resource was only edited by admin, return admin.
    """
    userids = (
        real_user_edits()
        .filter(resourceinstanceid=resourceid)
        .order_by("-timestamp")
        .values_list("userid", flat=True)
    )

    print(f"\nHistory for {resourceid}:")

    seen_admin = False

    for userid in userids:
        if str(userid) == ADMIN_USER_ID:
            seen_admin = True
        else:
            return str(userid)

    return ADMIN_USER_ID if seen_admin else None


def recorder_for_resource(resourceid):
    """
    Find the Person/Organization Recorder name corresponding to the
    most recent non-admin editor of this resource.
    """
    userid = last_editor(resourceid)

    if userid not in USER_TO_PERSON:
        return ""

    recorder_resource_id = USER_TO_PERSON[userid]

    return res.get(
        recorder_resource_id,
        {}
    ).get("Name", "")


# READ EXPORT FILES
print("\nReading export files...")

main_df = read_csv_safe(main_file)
groups_df = read_csv_safe(groups_file)

print(f"Main file rows   : {len(main_df):,}")
print(f"Groups file rows : {len(groups_df):,}")


# CLEAN COLUMN NAMES
main_df.columns = main_df.columns.str.strip()
groups_df.columns = groups_df.columns.str.strip()


# CHECK REQUIRED COLUMNS
required_main_columns = [
    "ResourceID",
    "Person or Organization Category",
    "Actor Role Type",
    "Name (en)",
    "Contact Information (en)"
]

for column in required_main_columns:
    if column not in main_df.columns:
        raise ValueError(
            f"Column '{column}' not found "
            f"in Person/Organization main resource model CSV"
        )


required_groups_columns = [
    "ResourceID",
    "Person or Organization Category",
    "Actor Role Type",
    "Name (en)",
    "Contact Information (en)"
]

for column in required_groups_columns:
    if column not in groups_df.columns:
        raise ValueError(
            f"Column '{column}' not found "
            f"in Person/Organization groups CSV"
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


# COMBINE MAIN AND GROUPS DATA
frames = []

if not main_df.empty:
    frames.append(main_df)

if not groups_df.empty:
    frames.append(groups_df)

if frames:
    combined_df = pd.concat(
        frames,
        ignore_index=True
    )
else:
    combined_df = pd.DataFrame(
        columns=required_main_columns
    )


# STEP 1 - CHECK PERSON/ORGANIZATION MISSING DATA
print("\nChecking Person/Organization missing data...")

res = {}

for _, row in combined_df.iterrows():

    resource_id = row["ResourceID"]

    if not resource_id:
        continue

    if resource_id not in res:
        res[resource_id] = {}

    value = row[
        "Person or Organization Category"
    ]

    if not is_empty(value):
        res[resource_id][
            "Person or Organization Category"
        ] = value

    value = row["Actor Role Type"]

    if not is_empty(value):
        res[resource_id][
            "Actor Role Type"
        ] = value

    value = row["Name (en)"]

    if not is_empty(value):
        res[resource_id]["Name"] = value

    value = row["Contact Information (en)"]

    if not is_empty(value):
        res[resource_id][
            "Contact Information"
        ] = value


# CREATE MISSING DATA LIST
sites_to_check = {}

for resource_id, values in res.items():

    missing = []

    if not values.get(
        "Person or Organization Category"
    ):
        missing.append(
            "Missing Person or Organization Category"
        )

    if not values.get("Actor Role Type"):
        missing.append(
            "Missing Actor Role Type"
        )

    if not values.get("Name"):
        missing.append(
            "Missing Name"
        )

    if not values.get("Contact Information"):
        missing.append(
            "Missing Contact Information"
        )

    if missing:
        sites_to_check[
            resource_id
        ] = missing


print(
    f"ResourceIDs with missing data: "
    f"{len(sites_to_check):,}"
)


# CREATE MISSING DATA DATAFRAME
missing_rows = []

missing_categories = [
    (
        "Missing Person or Organization Category",
        "Person or Organization Category"
    ),
    (
        "Missing Actor Role Type",
        "Actor Role Type"
    ),
    (
        "Missing Name",
        "Name"
    ),
    (
        "Missing Contact Information",
        "Contact Information"
    )
]


for resource_id, missing_values in sites_to_check.items():

    row = {
        "ResourceID": resource_id
    }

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


# ADD PERSON/ORGANIZATION RECORDER
print("\nFinding Person/Organization Recorder from Arches history...")

missing_df["Recorder"] = ""

for index, row in missing_df.iterrows():

    resource_id = row["ResourceID"]

    recorder_name = recorder_for_resource(resource_id)

    missing_df.at[
        index,
        "Recorder"
    ] = recorder_name

    if recorder_name:
        print(
            f"  {resource_id} -> {recorder_name}"
        )
    else:
        print(
            f"  {resource_id} -> no mapped recorder"
        )


# MOVE RECORDER TO THE SECOND COLUMN
columns = missing_df.columns.tolist()

columns.remove("Recorder")
columns.insert(1, "Recorder")

missing_df = missing_df[columns]

# REMOVE COLUMNS THAT CONTAIN NO DATA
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


# SAVE FINAL OUTPUT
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

print("\n" + "=" * 60)
print("DONE")
print("=" * 60)

print("\nOutput file:")
print(f"  {output_file}")

print("\nRows in output:")
print(f"  {len(missing_df):,}")

print("\nUnique ResourceIDs:")
print(f"  {unique_missing_ids:,}")

print("\nData was checked from:")
print("  1. Main Resource Model CSV")
print("  2. Groups CSV")
print("  3. Arches EditLog history for missing ResourceIDs only")

print("\nFinished successfully.")