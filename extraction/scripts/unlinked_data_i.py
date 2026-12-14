"""
Identify Information Resource resources that are not linked to
any Heritage Location or Radiocarbon Date resource.

The script:
1. Finds the latest Information Resource, Heritage Location,
   Radiocarbon Date, and Person/Organization export files.
2. Collects Information Resource IDs referenced by Heritage
   Location Information Source.
3. Collects Information Resource IDs referenced by Radiocarbon
   Date Information Source.
4. Combines both sets of linked Information Resource IDs.
5. Identifies Information Resources that are not linked to
   either Heritage Location or Radiocarbon Date.
6. Converts Recorder resource IDs to Person/Organization names.
7. Moves the existing Recorder column immediately after ResourceID.
8. Writes the complete unlinked Information Resource records
   to a CSV file.

Input files:
- MAPHSA_Information_Resource_Model*.csv
- MAPHSA_Heritage_Location_Resource_Model*.csv
- MAPHSA_Radiocarbon_Date_Resource_Model*.csv
- MAPHSA_Person_Organization_Resource_Model*.csv

Output:
- unlinked_data_i.csv
"""

import pandas as pd
import glob
import os
import json


# EXPORT DIRECTORY

export_dir = "/home/arches-admin/extraction/export"


# FIND LATEST INFORMATION RESOURCE EXPORT CSV

info_files = sorted(
    glob.glob(
        os.path.join(
            export_dir,
            "MAPHSA_Information_Resource_Model*.csv"
        )
    ),
    key=os.path.getmtime
)

# Exclude groups files
info_files = [
    f for f in info_files
    if "_groups" not in os.path.basename(f)
]

if not info_files:
    raise FileNotFoundError(
        "Information Resource Model CSV was not found."
    )

info_csv = info_files[-1]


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
print("Information CSV       :", info_csv)
print("Heritage Location CSV :", hl_csv)
print("Radiocarbon Date CSV  :", radiocarbon_csv)
print("Person/Organization   :", person_org_csv)


# READ EXPORT FILES

info_df = pd.read_csv(
    info_csv,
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

radiocarbon_df = pd.read_csv(
    radiocarbon_csv,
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

info_df.columns = info_df.columns.str.strip()
hl_df.columns = hl_df.columns.str.strip()
radiocarbon_df.columns = radiocarbon_df.columns.str.strip()
person_org_df.columns = person_org_df.columns.str.strip()


# CHECK REQUIRED COLUMNS

required_info_columns = [
    "ResourceID",
    "Information Resource Recorder"
]

for column in required_info_columns:

    if column not in info_df.columns:
        raise ValueError(
            f"Column '{column}' was not found in Information CSV."
        )


if "Heritage Location Information Source" not in hl_df.columns:

    raise ValueError(
        "Column 'Heritage Location Information Source' "
        "was not found in Heritage Location CSV."
    )


if "Radiocarbon Date Information Source" not in radiocarbon_df.columns:

    raise ValueError(
        "Column 'Radiocarbon Date Information Source' "
        "was not found in Radiocarbon Date CSV."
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


# HELPER FUNCTIONS

def extract_resource_ids(value):
    """
    Extract all resourceIds from a JSON value.

    Returns unique resourceIds while preserving their original order.
    """

    if value is None:
        return []

    value = str(value).strip()

    if not value:
        return []

    resource_ids = []

    try:

        data = json.loads(value)

    except (json.JSONDecodeError, TypeError):

        return []

    # Check the expected JSON list structure
    if not isinstance(data, list):
        return []

    for item in data:

        if not isinstance(item, dict):
            continue

        resource_id = item.get("resourceId")

        if resource_id:

            resource_id = str(resource_id).strip()

            if resource_id:
                resource_ids.append(resource_id)

    # Remove duplicates while preserving order
    unique_ids = []

    for resource_id in resource_ids:

        if resource_id not in unique_ids:
            unique_ids.append(resource_id)

    return unique_ids


# COLLECT INFORMATION RESOURCE IDS FROM HERITAGE LOCATION

hl_linked_information_ids = set()

hl_invalid_json_count = 0
hl_empty_source_count = 0


for value in hl_df["Heritage Location Information Source"]:

    if value is None:

        hl_empty_source_count += 1
        continue

    value = str(value).strip()

    if not value:

        hl_empty_source_count += 1
        continue

    try:

        links = json.loads(value)

    except (json.JSONDecodeError, TypeError):

        hl_invalid_json_count += 1
        continue

    if not isinstance(links, list):
        continue

    for item in links:

        if not isinstance(item, dict):
            continue

        resource_id = item.get("resourceId")

        if resource_id:

            resource_id = str(resource_id).strip()

            if resource_id:
                hl_linked_information_ids.add(resource_id)


print()
print("Heritage Location Information Source")

print(
    "Unique Information ResourceIDs referenced by HL:",
    len(hl_linked_information_ids)
)

print(
    "Empty HL Information Source values:",
    hl_empty_source_count
)

print(
    "Invalid HL JSON values:",
    hl_invalid_json_count
)


# COLLECT INFORMATION RESOURCE IDS FROM RADIOCARBON DATE

radiocarbon_linked_information_ids = set()

radiocarbon_invalid_json_count = 0
radiocarbon_empty_source_count = 0


for value in radiocarbon_df[
    "Radiocarbon Date Information Source"
]:

    if value is None:

        radiocarbon_empty_source_count += 1
        continue

    value = str(value).strip()

    if not value:

        radiocarbon_empty_source_count += 1
        continue

    try:

        links = json.loads(value)

    except (json.JSONDecodeError, TypeError):

        radiocarbon_invalid_json_count += 1
        continue

    if not isinstance(links, list):
        continue

    for item in links:

        if not isinstance(item, dict):
            continue

        resource_id = item.get("resourceId")

        if resource_id:

            resource_id = str(resource_id).strip()

            if resource_id:
                radiocarbon_linked_information_ids.add(
                    resource_id
                )


print()
print("Radiocarbon Date Information Source")

print(
    "Unique Information ResourceIDs referenced by "
    "Radiocarbon Date:",
    len(radiocarbon_linked_information_ids)
)

print(
    "Empty Radiocarbon Information Source values:",
    radiocarbon_empty_source_count
)

print(
    "Invalid Radiocarbon JSON values:",
    radiocarbon_invalid_json_count
)


# COMBINE INFORMATION RESOURCE LINKED IDS

# An Information Resource is considered linked if its ResourceID
# exists in either Heritage Location or Radiocarbon Date.

all_linked_information_ids = (
    hl_linked_information_ids
    | radiocarbon_linked_information_ids
)


print()
print("Combined Information Resource Links")

print(
    "Information ResourceIDs linked by HL:",
    len(hl_linked_information_ids)
)

print(
    "Information ResourceIDs linked by Radiocarbon:",
    len(radiocarbon_linked_information_ids)
)

print(
    "Information ResourceIDs linked by EITHER:",
    len(all_linked_information_ids)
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


# IDENTIFY UNLINKED INFORMATION RESOURCES

# An Information Resource is considered unlinked only if its
# ResourceID does not appear in either Heritage Location
# or Radiocarbon Date Information Source.

unlinked_rows = []

linked_count = 0
unlinked_count = 0
empty_resource_id_count = 0

linked_by_hl_count = 0
linked_by_radiocarbon_count = 0
linked_by_both_count = 0


for _, row in info_df.iterrows():

    info_resource_id = row["ResourceID"]

    if info_resource_id is None:

        empty_resource_id_count += 1
        continue

    info_resource_id = str(info_resource_id).strip()

    if not info_resource_id:

        empty_resource_id_count += 1
        continue

    in_hl = (
        info_resource_id
        in hl_linked_information_ids
    )

    in_radiocarbon = (
        info_resource_id
        in radiocarbon_linked_information_ids
    )

    # Linked by both Heritage Location and Radiocarbon Date
    if in_hl and in_radiocarbon:

        linked_count += 1
        linked_by_both_count += 1

    # Linked only by Heritage Location
    elif in_hl:

        linked_count += 1
        linked_by_hl_count += 1

    # Linked only by Radiocarbon Date
    elif in_radiocarbon:

        linked_count += 1
        linked_by_radiocarbon_count += 1

    # Not linked by either resource model
    else:

        unlinked_count += 1

        # Keep the complete original Information Resource row
        unlinked_rows.append(row)


# CREATE OUTPUT DATAFRAME

if unlinked_rows:

    output_df = pd.DataFrame(
        unlinked_rows,
        columns=info_df.columns
    )

else:

    output_df = pd.DataFrame(
        columns=info_df.columns
    )


print()
print("Information Resource Link Check")

print(
    "Total Information Resources:",
    len(info_df)
)

print(
    "Linked Information Resources:",
    linked_count
)

print(
    "  Linked by HL only:",
    linked_by_hl_count
)

print(
    "  Linked by Radiocarbon only:",
    linked_by_radiocarbon_count
)

print(
    "  Linked by BOTH:",
    linked_by_both_count
)

print(
    "Unlinked Information Resources:",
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

if "Information Resource Recorder" not in output_df.columns:

    raise ValueError(
        "Column 'Information Resource Recorder' "
        "was not found in Information CSV."
    )


output_df["Information Resource Recorder"] = (
    output_df["Information Resource Recorder"]
    .apply(recorder_json_to_names)
)


# MOVE RECORDER COLUMN AFTER ResourceID

# Use the existing Recorder column without creating a new one.

columns = output_df.columns.tolist()

columns.remove("Information Resource Recorder")

resource_id_index = columns.index("ResourceID")

columns.insert(
    resource_id_index + 1,
    "Information Resource Recorder"
)

output_df = output_df[columns]


# SAVE OUTPUT

output_file = os.path.join(
    export_dir,
    "unlinked_data_i.csv"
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
    "Total Information Resources:",
    len(info_df)
)

print(
    "Linked Information Resources:",
    linked_count
)

print(
    "Unlinked Information Resources:",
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
    "\nInformation Resource Recorder was converted "
    "from JSON ResourceIDs to Person/Organization "
    "Name (en)."
)

print(
    "The existing Recorder column was used; "
    "no new Recorder column was created."
)