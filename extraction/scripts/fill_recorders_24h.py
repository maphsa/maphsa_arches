"""
Fill empty Recorder fields on resources edited in the last 24 hours.

For Heritage Location, Information Resource, and Radiocarbon Date resources
edited by a real user within the specified time window, the script fills an
empty Recorder node with the Person/Organization resource corresponding to
the most recent non-admin editor.

Resources edited only by the admin are left unchanged.

Tiles are updated through Arches' Tile model, so validation, indexing, and
edit logging are handled by Arches. Completely empty Heritage Location resources are deleted before
Recorder enrichment. No resources are re-imported.

Edits are saved without an associated user, as with the nightly CSV import,
so they are ignored by the next run of filter_edits_24h.py.

Configuration:
- HOURS: Number of hours to look back (default: 24).
- DRY_RUN: If enabled, reports the changes without saving them.

Run from the Arches project (Arches 7.6.5):

    cd /home/arches-admin/maphsa_arches

    # Default: check the last 24 hours
    python3 manage.py shell < /home/arches-admin/extraction/scripts/fill_recorders_24h.py

    # Dry run: report changes without saving
    DRY_RUN=1 python3 manage.py shell < /home/arches-admin/extraction/scripts/fill_recorders_24h.py

    # Check the last 48 hours
    HOURS=48 python3 manage.py shell < /home/arches-admin/extraction/scripts/fill_recorders_24h.py
"""

import os
import uuid

from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from arches.app.models import models
from arches.app.models.tile import Tile


# CONFIGURATION

DRY_RUN = os.environ.get("DRY_RUN", "0") not in ("", "0", "false", "False")
HOURS = float(os.environ.get("HOURS", "24"))


# PERSON/ORGANIZATION RESOURCE IDS

RAFAEL_LOPES = "62acb625-1b45-4707-a8d8-40db1555bab0"
RODRIGO_OLIVEIRA = "3d9c1fe6-7975-456d-afe4-f699a0c6f8f0"
JONAS_GREGORIO = "a261e703-ba01-40e1-8a83-e38ed9ac25b6"
SEBASTIAN_FAJARDO = "f2c49758-f366-4b11-8f7b-5c97bd9dcfc4"
JUAN_VARGAS = "b28e7402-29c5-4fc1-96cb-0446125320d1"

PERSON_ORGANIZATION_GRAPH_ID = "d62102fa-b12e-44c6-a8d9-09e88e864c96"


# USER MAPPING

ADMIN_USER_ID = "1"

# Arches user ID (auth_user.id) -> Person/Organization resource ID
USER_TO_PERSON = {
    "3": RAFAEL_LOPES,
    "4": RODRIGO_OLIVEIRA,
    "5": JONAS_GREGORIO,
    "6": SEBASTIAN_FAJARDO,
    "8": JUAN_VARGAS,
}


# RESOURCE MODEL CONFIGURATION

MODELS = [
    {
        "name": "Heritage Location",
        "graph_id": "207a123b-2fdd-4693-9b7e-46c3ee17f80b",
        "recorder_alias": "heritage_location_recorder",
    },
    {
        "name": "Information Resource",
        "graph_id": "ba5def39-b71f-4dbc-a2ab-78e52ad5e840",
        "recorder_alias": "information_resource_recorder",
    },
    {
        "name": "Radiocarbon Date",
        "graph_id": "f9183658-af67-46bb-85ef-f56d9ba1dcbb",
        "recorder_alias": "radiocarbon_date_recorder",
    },
]


# EDIT LOG FILTERING

NO_USER = ("", "None", "null")


def real_user_edits():
    return (
        models.EditLog.objects
        .exclude(userid__isnull=True)
        .exclude(userid__in=NO_USER)
    )


# FIND MOST RECENT EDITOR

def last_editor(resourceid):
    """Return the most recent non-admin editor, or admin if only admin edited the resource."""

    userids = (
        real_user_edits()
        .filter(resourceinstanceid=resourceid)
        .order_by("-timestamp")
        .values_list("userid", flat=True)
    )

    seen_admin = False

    for userid in userids:
        if str(userid) == ADMIN_USER_ID:
            seen_admin = True
        else:
            return str(userid)

    return ADMIN_USER_ID if seen_admin else None


# RECORDER TILE HELPERS

def is_empty(value):
    return value in (None, "", [], {})

def is_empty_field_value(value):
    """
    Check whether a field contains an actual value.

    Handles empty strings, None, empty lists/dictionaries,
    and multilingual Arches values.
    """

    if value is None:
        return True

    if isinstance(value, str):
        return not value.strip()

    if isinstance(value, (list, tuple)):
        return all(is_empty_field_value(v) for v in value)

    if isinstance(value, dict):

        # Multilingual Arches value
        if "value" in value:
            return is_empty_field_value(value["value"])

        # Resource-instance relationship values
        relationship_keys = ("resourceId", "resourceXresourceId")

        if any(key in value for key in relationship_keys):
            return all(
                is_empty_field_value(value.get(key))
                for key in relationship_keys
            )

        # Ignore metadata that does not represent actual data
        ignored_keys = {
            "direction",
            "ontologyProperty",
            "inverseOntologyProperty",
        }

        return all(
            is_empty_field_value(v)
            for k, v in value.items()
            if k not in ignored_keys
        )

    return False

def remove_empty_hl_resources(resourceids):
    """
    Delete Heritage Location resources whose Tile data
    contains no actual field values.

    In DRY_RUN mode, only report the resources that
    would be deleted.
    """
    empty_resource_ids = set()
    deleted_count = 0
    error_count = 0

    for resourceid in sorted(resourceids):

        resource = models.ResourceInstance.objects.filter(
            pk=resourceid,
            graph_id=MODELS[0]["graph_id"]
        ).first()

        if resource is None:
            continue

        tiles = models.TileModel.objects.filter(
            resourceinstance_id=resourceid
        )

        has_data = False

        for tile in tiles:

            tile_data = tile.data or {}

            if not is_empty_field_value(tile_data):
                has_data = True
                break

        # Keep resources containing at least one actual value
        if has_data:
            continue
        
        empty_resource_ids.add(str(resourceid))
        # Report empty resources
        if DRY_RUN:
            print(
                f"[Heritage Location] WOULD DELETE empty resource: "
                f"{resourceid}"
            )
            deleted_count += 1
            continue

        # Delete completely empty resources
        try:
            with transaction.atomic():
                resource.delete()

            print(
                f"[Heritage Location] DELETED empty resource: "
                f"{resourceid}"
            )

            deleted_count += 1

        except Exception as e:
            print(
                f"[Heritage Location] ERROR deleting {resourceid}: {e!r}"
            )
            error_count += 1

    print(
        f"[Heritage Location] Empty resources: "
        f"{len(empty_resource_ids)}; "
        f"deletion errors: {error_count}"
    )

    return empty_resource_ids, error_count

def recorder_tiles(resourceid, node):
    return list(
        models.TileModel.objects.filter(
            resourceinstance_id=resourceid,
            nodegroup_id=node.nodegroup_id
        ).order_by("sortorder")
    )


def set_recorder(resourceid, node, person_id, transaction_id):
    value = [
        {
            "resourceId": person_id,
            "ontologyProperty": "",
            "inverseOntologyProperty": "",
            "resourceXresourceId": "",
        }
    ]

    nodeid = str(node.nodeid)
    existing = recorder_tiles(resourceid, node)

    if existing:
        # Reuse the existing tile for the Recorder nodegroup
        tile = Tile.objects.get(pk=existing[0].tileid)

    else:
        parent = None
        parent_nodegroup_id = node.nodegroup.parentnodegroup_id

        if parent_nodegroup_id:
            parent_model = (
                models.TileModel.objects.filter(
                    resourceinstance_id=resourceid,
                    nodegroup_id=parent_nodegroup_id
                )
                .order_by("sortorder")
                .first()
            )

            if parent_model:
                parent = Tile.objects.get(pk=parent_model.tileid)

            else:
                parent = Tile.get_blank_tile_from_nodegroup_id(
                    parent_nodegroup_id,
                    resourceid=resourceid
                )
                parent.save(transaction_id=transaction_id)

        tile = Tile.get_blank_tile_from_nodegroup_id(
            node.nodegroup_id,
            resourceid=resourceid,
            parenttile=parent
        )

    tile.data[nodeid] = value
    tile.save(transaction_id=transaction_id)


# PROCESS RESOURCE MODEL

def process_model(cfg, since, transaction_id, summary):

    name = cfg["name"]

    node = (
        models.Node.objects.select_related("nodegroup")
        .filter(
            graph_id=cfg["graph_id"],
            alias=cfg["recorder_alias"]
        )
        .first()
    )

    if node is None:
        print(
            f"[{name}] ERROR: node '{cfg['recorder_alias']}' "
            f"not found in graph {cfg['graph_id']}, skipping model"
        )
        summary.append((name, "model skipped: recorder node not found"))
        return

    # Find resources edited within the specified time window
    edited = set(
        real_user_edits()
        .filter(
            resourceclassid=cfg["graph_id"],
            timestamp__gte=since
        )
        .values_list("resourceinstanceid", flat=True)
    )

    # Remove completely empty Heritage Location resources
    if name == "Heritage Location":

        empty_resource_ids, cleanup_errors = remove_empty_hl_resources(
            edited
        )

        # Exclude empty resources from Recorder processing
        edited -= empty_resource_ids

        if cleanup_errors:
            print(
                f"[Heritage Location] WARNING: "
                f"{cleanup_errors} resources could not be deleted "
                f"and will be excluded from Recorder processing."
            )
    # Exclude resources that have been deleted
    existing = set(
        str(r)
        for r in models.ResourceInstance.objects.filter(
            pk__in=list(edited),
            graph_id=cfg["graph_id"]
        ).values_list("resourceinstanceid", flat=True)
    )

    print(
        f"[{name}] {len(existing)} resources edited by a user "
        f"since {since:%Y-%m-%d %H:%M %Z}"
    )

    counts = {
        "filled": 0,
        "already filled": 0,
        "skipped": 0,
        "errors": 0
    }

    for resourceid in sorted(existing):

        nodeid = str(node.nodeid)

        # Skip resources with an existing Recorder value
        if any(
            not is_empty((t.data or {}).get(nodeid))
            for t in recorder_tiles(resourceid, node)
        ):
            counts["already filled"] += 1
            continue

        # Identify the most recent non-admin editor
        userid = last_editor(resourceid)

        if userid == ADMIN_USER_ID:
            person_id, reason = None, "only edited by admin"

        elif userid in USER_TO_PERSON:
            person_id, reason = USER_TO_PERSON[userid], f"user {userid}"

        else:
            person_id, reason = None, f"user {userid} not mapped"

        if person_id is None:
            print(f"[{name}] SKIP {resourceid}: {reason}")
            counts["skipped"] += 1
            continue

        # Report the proposed change without saving it
        if DRY_RUN:
            print(f"[{name}] WOULD SET {resourceid} -> {person_id} ({reason})")
            counts["filled"] += 1
            continue

        # Update the Recorder tile
        try:
            with transaction.atomic():
                set_recorder(resourceid, node, person_id, transaction_id)

            print(f"[{name}] SET {resourceid} -> {person_id} ({reason})")
            counts["filled"] += 1

        except Exception as e:
            print(f"[{name}] ERROR {resourceid}: {e!r}")
            counts["errors"] += 1

    summary.append((name, counts))


# MAIN EXECUTION

def main():

    since = timezone.now() - timedelta(hours=HOURS)
    transaction_id = uuid.uuid4()

    print(
        f"fill_recorders: window={HOURS}h "
        f"dry_run={DRY_RUN} transaction_id={transaction_id}"
    )

    # Verify that all mapped Person/Organization resources exist
    people = set(USER_TO_PERSON.values())

    found = set(
        str(r)
        for r in models.ResourceInstance.objects.filter(
            pk__in=list(people),
            graph_id=PERSON_ORGANIZATION_GRAPH_ID
        ).values_list("resourceinstanceid", flat=True)
    )

    if found != people:
        print(
            f"ERROR: Person/Organization resources not found: "
            f"{sorted(people - found)}; aborting"
        )
        return

    # Process all configured resource models
    summary = []

    for cfg in MODELS:
        process_model(cfg, since, transaction_id, summary)

    # Print execution summary
    print("fill_recorders summary:")

    for name, counts in summary:
        print(f"  {name}: {counts}")


main()