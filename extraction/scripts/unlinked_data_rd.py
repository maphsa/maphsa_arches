"""
Identify Radiocarbon Date resources that are not linked to
any Heritage Location resource.

The script:
1. Finds the latest Radiocarbon Date, Heritage Location,
   and Person/Organization export files.
2. Collects all Radiocarbon Date ResourceIDs referenced by
   Heritage Location Radiocarbon Dates.
3. Identifies Radiocarbon Date resources that are not referenced
   by any Heritage Location resource.
4. Converts Recorder resource IDs to Person/Organization names.
5. Moves the existing Recorder column immediately after ResourceID.
6. Writes the complete unlinked Radiocarbon Date records
   to a CSV file.

Input files:
- MAPHSA_Radiocarbon_Date_Resource_Model*.csv
- MAPHSA_Heritage_Location_Resource_Model*.csv
- MAPHSA_Person_Organization_Resource_Model*.csv

Output:
- unlinked_data_rd.csv
"""

import pandas as pd
import glob
import os
import json


# EXPORT DIRECTORY

export_dir = "/home/arches-admin/extraction/export"


# FIND LATEST RADIOCARBON DATE EXPORT CSV

radiocarbon_files = sorted(
    glob.glob(
        os.path.join(
            export_dir,
            "MAPHSA_Radiocarbon_Date_Resource_Model*.csv"
        )
    ),
    key=os.path.getmtime
)

# Exclude groups files
radiocarbon_files = [
    f for f in radiocarbon_files
    if "_groups" not in os.path.basename(f)
]

if not radiocarbon_files:
    raise FileNotFoundError(
        "Radiocarbon Date Resource Model CSV was not found."
    )

radiocarbon_csv = radiocarbon_files[-1]


# FIND LATEST HERITAGE LOCATION EXPORT CSV

hl_files = sorted(
    glob.glob(
        os.path.join(
            export_dir,
            "MAPHSA_Heritage_Location_Resource_Model*.csv"
        )
    ),
    key=os.path.getmtime
)

# Exclude groups files
hl_files = [
    f for f in hl_files
    if "_groups" not in os.path.basename(f)
]

if not hl_files:
    raise FileNotFoundError(
        "Heritage Location Resource Model CSV was not found."
    )

hl_csv = hl_files[-1]


# FIND LATEST PERSON/ORGANIZATION EXPORT CSV

person_org_files = sorted(
    glob.glob(
        os.path.join(
            export_dir,
            "MAPHSA_Person_Organization_Resource_Model*.csv"
        )
    ),
    key=os.path.getmtime
)

# Exclude groups files
person_org_files = [
    f for f in person_org_files
    if "_groups" not in os.path.basename(f)
]

if not person_org_files:
    raise FileNotFoundError(
        "Person/Organization Resource Model CSV was not found."
    )

person_org_csv = person_org_files[-1]


print()
print("Radiocarbon Date CSV       :", radiocarbon_csv)
print("Heritage Location CSV      :", hl_csv)
print("Person/Organization CSV    :", person_org_csv)


# READ EXPORT FILES

radiocarbon_df = pd.read_csv(
    radiocarbon_csv,
    dtype=str,
    keep_default_na=False,
    low_memory=False,
    encoding="utf-8-sig"
)

hl_df = pd.read_csv(
    hl_csv,
    dtype=str,
    keep_default_na=False,
    low_memory=False,
    encoding="utf-8-sig"
)

person_org_df = pd.read_csv(
    person_org_csv,
    dtype=str,
    keep_default_na=False,
    low_memory=False,
    encoding="utf-8-sig"
)


# CLEAN COLUMN NAMES

radiocarbon_df.columns = radiocarbon_df.columns.str.strip()
hl_df.columns = hl_df.columns.str.strip()
person_org_df.columns = person_org_df.columns.str.strip()


# CHECK REQUIRED COLUMNS

required_info_columns = [
    "ResourceID",
    "Radiocarbon Date Recorder"
]

for column in required_info_columns:

    if column not in radiocarbon_df.columns:
        raise ValueError(
            f"Column '{column}' was not found in Radiocarbon Date CSV."
        )


if "Radiocarbon Dates" not in hl_df.columns:

    raise ValueError(
        "Column 'Radiocarbon Dates' "
        "was not found in Heritage Location CSV."
    )


if "ResourceID" not in person_org_df.columns:

    raise ValueError(
        "Column 'ResourceID' was not found in "
        "Person/Organization CSV."
    )


if "Name (en)" not in person_org_df.columns:

    raise ValueError(
        "Column 'Name (en)' was not found in "
        "Person/Organization CSV."
    )


# COLLECT RADIOCARBON DATE IDS FROM HERITAGE LOCATION

all_linked_radiocarbon_date_ids = set()

invalid_json_count = 0
empty_radiocarbon_count = 0


for value in hl_df["Radiocarbon Dates"]:

    if value is None:

        empty_radiocarbon_count += 1
        continue

    value = str(value).strip()

    if not value:

        empty_radiocarbon_count += 1
        continue

    # Parse JSON
    try:

        links = json.loads(value)

    except (json.JSONDecodeError, TypeError):

        invalid_json_count += 1
        continue

    # Check the expected JSON list structure
    if not isinstance(links, list):
        continue

    # Extract all referenced resourceIds
    for item in links:

        if not isinstance(item, dict):
            continue

        resource_id = item.get("resourceId")

        if resource_id:

            resource_id = str(resource_id).strip()

            if resource_id:
                all_linked_radiocarbon_date_ids.add(resource_id)


print()
print("Radiocarbon Dates")

print(
    "Unique Radiocarbon Date ResourceIDs referenced by HL:",
    len(all_linked_radiocarbon_date_ids)
)

print(
    "Empty Radiocarbon Dates values:",
    empty_radiocarbon_count
)

print(
    "Invalid JSON values:",
    invalid_json_count
)


# CREATE PERSON/ORGANIZATION NAME MAP

person_org_name_map = {}


for _, row in person_org_df.iterrows():

    resource_id = row["ResourceID"]

    if resource_id is None:
        continue

    resource_id = str(resource_id).strip()

    if not resource_id:
        continue

    name = row["Name (en)"]

    if name is None:
        continue

    name = str(name).strip()

    if not name:
        continue

    person_org_name_map[resource_id] = name


print()
print("Person / Organization")

print(
    "Person/Organization names loaded:",
    len(person_org_name_map)
)


# IDENTIFY UNLINKED RADIOCARBON DATE RESOURCES

# Compare every Radiocarbon Date ResourceID against the complete
# set of IDs collected from the entire Heritage Location CSV.

unlinked_rows = []

linked_count = 0
unlinked_count = 0
empty_resource_id_count = 0


for _, row in radiocarbon_df.iterrows():

    info_resource_id = row["ResourceID"]

    if info_resource_id is None:

        empty_resource_id_count += 1
        continue

    info_resource_id = str(info_resource_id).strip()

    if not info_resource_id:

        empty_resource_id_count += 1
        continue

    # Check whether the Radiocarbon Date is referenced by HL
    if info_resource_id in all_linked_radiocarbon_date_ids:

        linked_count += 1

    else:

        # Keep the complete original Radiocarbon Date row
        unlinked_count += 1
        unlinked_rows.append(row)


# CREATE OUTPUT DATAFRAME

if unlinked_rows:

    output_df = pd.DataFrame(
        unlinked_rows,
        columns=radiocarbon_df.columns
    )

else:

    output_df = pd.DataFrame(
        columns=radiocarbon_df.columns
    )


print()
print("Radiocarbon Dates Link Check")

print(
    "Total Radiocarbon Date Resources:",
    len(radiocarbon_df)
)

print(
    "Linked Radiocarbon Date Resources:",
    linked_count
)

print(
    "Unlinked Radiocarbon Date Resources:",
    unlinked_count
)

print(
    "Empty ResourceIDs:",
    empty_resource_id_count
)


# HELPER FUNCTION TO CONVERT RECORDER UUIDS TO NAMES

def recorder_json_to_names(value):
    """
    Convert Recorder resourceIds to Person/Organization names.

    Keeps the original value if the JSON is invalid.
    Keeps resourceIds when no matching name is found.
    """

    if value is None:
        return value

    value = str(value).strip()

    if not value:
        return value

    # Parse Recorder JSON
    try:

        data = json.loads(value)

    except (json.JSONDecodeError, TypeError):

        # Keep the original value if JSON is invalid
        return value

    recorder_ids = []

    # Extract Recorder resourceIds
    if isinstance(data, list):

        for item in data:

            if not isinstance(item, dict):
                continue

            resource_id = item.get("resourceId")

            if resource_id:

                resource_id = str(resource_id).strip()

                if resource_id:
                    recorder_ids.append(resource_id)

    # Convert resourceIds to Person/Organization names
    recorder_names = []

    for resource_id in recorder_ids:

        name = person_org_name_map.get(resource_id)

        if name:

            recorder_names.append(name)

        else:

            # Keep the UUID if no matching name is found
            recorder_names.append(resource_id)

    # Remove duplicates while preserving order
    unique_names = []

    for name in recorder_names:

        if name not in unique_names:
            unique_names.append(name)

    return "; ".join(unique_names)


# CONVERT RECORDER UUIDS TO PERSON/ORGANIZATION NAMES

if "Radiocarbon Date Recorder" not in output_df.columns:

    raise ValueError(
        "Column 'Radiocarbon Date Recorder' "
        "was not found in Radiocarbon Date CSV."
    )


output_df["Radiocarbon Date Recorder"] = (
    output_df["Radiocarbon Date Recorder"]
    .apply(recorder_json_to_names)
)


# MOVE RECORDER COLUMN AFTER ResourceID

# Use the existing Recorder column without creating a new one.

columns = output_df.columns.tolist()

columns.remove("Radiocarbon Date Recorder")

resource_id_index = columns.index("ResourceID")

columns.insert(
    resource_id_index + 1,
    "Radiocarbon Date Recorder"
)

output_df = output_df[columns]


# SAVE OUTPUT

output_file = os.path.join(
    export_dir,
    "unlinked_data_rd.csv"
)


output_df.to_csv(
    output_file,
    index=False,
    encoding="utf-8-sig"
)


# SUMMARY

print()
print("FINISHED")

print(
    "Total Radiocarbon Date Resources:",
    len(radiocarbon_df)
)

print(
    "Linked Radiocarbon Date Resources:",
    linked_count
)

print(
    "Unlinked Radiocarbon Date Resources:",
    unlinked_count
)

print(
    "Output rows:",
    len(output_df)
)

print()
print("Output file:")
print(output_file)

print(
    "\nRadiocarbon Date Recorder was converted "
    "from JSON ResourceIDs to Person/Organization "
    "Name (en)."
)

print(
    "The existing Recorder column was used; "
    "no new Recorder column was created."
)