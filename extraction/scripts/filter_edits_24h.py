"""
Export Heritage Location resources updated within the last 24 hours.

The script:
1. Reads all edits within the time window from the Arches edit log.
2. Identifies the latest Create or Update event for each resource.
3. Keeps resources whose latest event was performed by a non-admin user.
4. Finds the latest Heritage Location main and groups export files.
5. Filters both exports to include only the identified resources.
6. Combines the filtered records and writes the final CSV file.

Edits are read directly from the database, not from the paginated History API.
A bulk upload gives all its records the same timestamp, and the API orders its
pages only by timestamp, so records could be lost between pages.

Configuration:
- HOURS_TO_CHECK: Number of hours to look back (default: 24).
- NO_UPDATES_EXIT_CODE: Exit code returned when no resources are found.

Input files:
- MAPHSA_Heritage_Location_Resource_Model*.csv (from the export directory).
- MAPHSA_Heritage_Location_Resource_Model*_groups*.csv (from the export directory).
- Arches edit log (database).

Output:
- MAPHSA_Heritage_Location_Resource_Model*_last24h.csv (saved in the filtered/export directory)
"""

import glob
import os
import sys

from datetime import timedelta

import django
import pandas as pd


# LOAD THE ARCHES PROJECT

PROJECT_DIR = "/home/arches-admin/maphsa_arches"

sys.path.insert(0, PROJECT_DIR)
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "maphsa_arches.settings")
django.setup()

from django.utils import timezone

from arches.app.models import models
from arches.app.models.system_settings import settings


# CONFIGURATION

HOURS_TO_CHECK = 24

# data_extraction_control_pipeline.sh treats this exit code as a successful run with no updates
NO_UPDATES_EXIT_CODE = 2

# Edit types in the Arches edit log that count as creating or updating a resource
EVENT_TYPES = {
    "create": "Create",
    "tile create": "Update",
    "tile edit": "Update",
    "tile delete": "Update",
}


# READ EDITS WITHIN THE TIME WINDOW

history_check_time = timezone.now()
cutoff_time = history_check_time - timedelta(hours=HOURS_TO_CHECK)

print("Checking events since:", cutoff_time.isoformat())

history_items = list(
    models.EditLog.objects
    .filter(timestamp__gte=cutoff_time, timestamp__lte=history_check_time)
    .exclude(resourceclassid=settings.SYSTEM_SETTINGS_RESOURCE_MODEL_ID)
    .exclude(note="resource creation")
    .order_by("timestamp", "editlogid")
    .values("resourceinstanceid", "edittype", "timestamp", "user_username")
)

print("Total events within the time window:", len(history_items))


# IDENTIFY THE LATEST EVENT FOR EACH RESOURCE

latest_resource_events = {}

for item in history_items:

    resource_id = item["resourceinstanceid"]
    event_datetime = item["timestamp"]
    username = item["user_username"]

    if (
        resource_id not in latest_resource_events
        or event_datetime > latest_resource_events[resource_id]["datetime"]
    ):
        latest_resource_events[resource_id] = {
            "datetime": event_datetime,
            "type": EVENT_TYPES.get(item["edittype"]),
            "actor": None if username == "null" else username
        }


# FILTER CREATE AND UPDATE EVENTS BY NON-ADMIN USERS

latest_resource_events = {
    resource_id: event_data
    for resource_id, event_data in latest_resource_events.items()
    if (
        event_data["type"] in ["Update", "Create"]
        and event_data["actor"] is not None
        and event_data["actor"] != "admin"
    )
}

print(f"Total latest events: {len(latest_resource_events)}")

if not latest_resource_events:
    print("No updated resources found.")
    sys.exit(NO_UPDATES_EXIT_CODE)


# REPORT LATEST EVENTS

print("Latest events:")

for resource_id, event_data in latest_resource_events.items():
    print(
        resource_id,
        event_data["type"],
        event_data["actor"],
        event_data["datetime"]
    )


# EXTRACT RESOURCE IDS

updated_resource_ids = list(latest_resource_events)


# COLUMNS TO INCLUDE IN THE OUTPUT

KEEP_COLUMNS = [
    "ResourceID",
    "Heritage Location Name (en)",
    "Heritage Location Name Type",
    "Disturbance Cause",
    "Disturbance Effect",
    "Heritage Location Function",
    "Heritage Location Type",
    "Heritage Location Type 2",
    "Cultural Affiliation",
    "Artefact Category",
    "Geometry Extent Certainty",
    "Previous Research Activities",
    "Heritage Location Composition",
    "Heritage Location Provider (en)",
    "Shape",
    "Heritage Location Certainty",
    "Topography",
    "Heritage Location Information Source",
    "Heritage Location Recorder",
    "Spatial Coordinates",
    "Dimension",
    "Measurement Value",
    "Measurement Type",
    "Geometry Extent",
    "Damage",
    "Heritage Location General Description (en)",
    "Measurement Unit",
    "Level of Protection",
    "Land Ownership Type",
    "Threat Type",
    "Protection from Date",
    "Orientation",
    "Radiocarbon Dates",
    "Protection to Date"
]


# FIND LATEST HERITAGE LOCATION EXPORT FILES

export_dir = "/home/arches-admin/extraction/export"
export_dir_output = "/home/arches-admin/extraction/export/filtered"

main_files = sorted(
    glob.glob(
        os.path.join(
            export_dir,
            "MAPHSA_Heritage_Location_Resource_Model*.csv"
        )
    ),
    key=os.path.getmtime
)

# Exclude groups and missing-data exports
main_files = [
    f for f in main_files
    if "_groups" not in os.path.basename(f)
    and "_missing_data" not in os.path.basename(f)
]

group_files = sorted(
    glob.glob(
        os.path.join(
            export_dir,
            "MAPHSA_Heritage_Location_Resource_Model*_groups*.csv"
        )
    ),
    key=os.path.getmtime
)

if not main_files or not group_files:
    raise FileNotFoundError("Export files were not found.")

main_csv = main_files[-1]
group_csv = group_files[-1]

print("Main CSV :", main_csv)
print("Group CSV:", group_csv)


# READ EXPORT FILES

main_df = pd.read_csv(main_csv, low_memory=False)
groups_df = pd.read_csv(group_csv, low_memory=False)


# PREPARE OUTPUT FILE

base_name = os.path.splitext(
    os.path.basename(main_csv)
)[0]

output_csv = os.path.join(
    export_dir_output,
    f"{base_name}_last24h.csv"
)


# FILTER EXPORTS BY RESOURCE ID

main_df = main_df[
    main_df["ResourceID"].isin(updated_resource_ids)
]

groups_df = groups_df[
    groups_df["ResourceID"].isin(updated_resource_ids)
]


# COMBINE MAIN AND GROUP RECORDS

filtered_frames = []

for resource_id in updated_resource_ids:

    main_resource = main_df[
        main_df["ResourceID"] == resource_id
    ]

    group_resource = groups_df[
        groups_df["ResourceID"] == resource_id
    ]

    if not main_resource.empty:
        filtered_frames.append(main_resource)

    if not group_resource.empty:
        filtered_frames.append(group_resource)


if not filtered_frames:
    print("No updated resources found.")
    sys.exit(NO_UPDATES_EXIT_CODE)

final_df = pd.concat(
    filtered_frames,
    ignore_index=True
)


# SELECT OUTPUT COLUMNS

output_columns = [
    column
    for column in KEEP_COLUMNS
    if column in final_df.columns
]

final_df = final_df[output_columns]

if final_df.empty:
    print("The DataFrame has no rows.")
    sys.exit(NO_UPDATES_EXIT_CODE)


# EXPORT FILTERED DATA

final_df.to_csv(output_csv, index=False)

print(f"Saved filtered file:\n{output_csv}")
