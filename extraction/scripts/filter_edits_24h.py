"""
Export Heritage Location resources updated within the last 24 hours.

The script:
1. Retrieves the latest History pagination information from Arches.
2. Starts reading from the latest History page and moves backwards through
   previous pages until it reaches events older than the configured time window.
3. Collects all History events within the specified time window.
4. Identifies the latest Create or Update event for each resource.
5. Keeps resources whose latest event was performed by a non-admin user.
6. Finds the latest Heritage Location main and groups export files.
7. Filters both exports to include only the identified resources.
8. Combines the filtered records and writes the final CSV file.

History pagination:
- The script starts from the latest History page.
- It reads previous pages sequentially until the newest event on a page
  is older than the configured time window.
- This ensures that events from multiple History pages are considered,
  not only those on the latest page.

Configuration:
- HOURS_TO_CHECK: Number of hours to look back (default: 24).
- NO_UPDATES_EXIT_CODE: Exit code returned when no resources are found.

Input files:
- MAPHSA_Heritage_Location_Resource_Model*.csv (from the export directory).
- MAPHSA_Heritage_Location_Resource_Model*_groups*.csv (from the export directory).
- Arches History API.

Output:
- MAPHSA_Heritage_Location_Resource_Model*_last24h.csv (saved in the filtered/export directory)
"""

import requests
import json
import pandas as pd
import glob
import os
import sys

from datetime import datetime, timezone, timedelta


# CONFIGURATION

HOURS_TO_CHECK = 24

# data_extraction_control_pipeline.sh treats this exit code as a successful run with no updates
NO_UPDATES_EXIT_CODE = 2

LOGS_DIR = "/home/arches-admin/extraction/logs"

ARCHES_URL = os.environ.get(
    "ARCHES_URL",
    "https://maphsa.upf.edu"
).rstrip("/")

print("Arches server:", ARCHES_URL)

HISTORY_URL = f"{ARCHES_URL}/history/"

headers = {
    "Authorization": f"Bearer {os.environ['ARCHES_TOKEN']}"
}


# RETRIEVE HISTORY PAGINATION INFORMATION

history_check_time = datetime.now(timezone.utc)
cutoff_time = history_check_time - timedelta(hours=HOURS_TO_CHECK)

response = requests.get(HISTORY_URL, headers=headers)
response.raise_for_status()

history_data = response.json()

# Save the initial History response containing pagination information
with open(os.path.join(LOGS_DIR, "history.json"), "w") as f:
    json.dump(history_data, f)

# Get the ID of the latest History page
latest_history_page_id = int(
    history_data["last"]["id"].rstrip("/").split("/")[-1]
)

print("Latest History page:", latest_history_page_id)
print("Checking events since:", cutoff_time.isoformat())


# COLLECT HISTORY EVENTS WITHIN THE TIME WINDOW

history_items = []

history_page_id = latest_history_page_id

while history_page_id >= 0:

    page_url = f"{ARCHES_URL}/history/{history_page_id}"

    print(f"\nReading History page: {history_page_id}")

    page_response = requests.get(
        page_url,
        headers=headers
    )
    page_response.raise_for_status()

    page_data = page_response.json()
    page_items = page_data.get("orderedItems", [])

    if not page_items:
        print("No events on this page. Stopping.")
        break

    # Parse event timestamps on the current page
    page_events = []

    for item in page_items:
        timestamp_str = item.get("endTime")

        if not timestamp_str:
            continue

        event_datetime = datetime.fromisoformat(
            timestamp_str.replace("Z", "+00:00")
        )

        page_events.append((item, event_datetime))

    if not page_events:
        print("No valid timestamps on this page.")
        history_page_id -= 1
        continue

    # Find the newest event on the current page
    newest_event_time = max(
        event_datetime
        for _, event_datetime in page_events
    )

    print("Newest event:", newest_event_time.isoformat())

    # Stop when the newest event on this page is older than the cutoff
    if newest_event_time < cutoff_time:
        print("Reached events older than the configured time window. Stopping.")
        break

    # Keep events within the configured time window
    for item, event_datetime in page_events:
        if cutoff_time <= event_datetime <= history_check_time:
            history_items.append(item)

    # Move to the previous History page
    history_page_id -= 1

print(
    "\nTotal events within the time window:",
    len(history_items)
)


# IDENTIFY THE LATEST EVENT FOR EACH RESOURCE

latest_resource_events = {}

for item in history_items:

    resource_id = item["object"]["id"].split("/")[-1]

    timestamp_str = item["endTime"]

    event_datetime = datetime.fromisoformat(
        timestamp_str.replace("Z", "+00:00")
    )

    if (
        resource_id not in latest_resource_events
        or event_datetime > latest_resource_events[resource_id]["datetime"]
    ):
        latest_resource_events[resource_id] = {
            "item": item,
            "datetime": event_datetime,
            "type": item["type"],
            "actor": item["actor"].get("tag")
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

print("Number of events:", len(history_items))

for item in history_items:
    print(item["endTime"], item["type"])


# EXTRACT RESOURCE IDS

updated_resource_ids = []

for resource_id, event_data in latest_resource_events.items():

    event_datetime = event_data["datetime"]

    if history_check_time - event_datetime < timedelta(hours=HOURS_TO_CHECK):
        updated_resource_ids.append(resource_id)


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
