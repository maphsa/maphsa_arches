#!/bin/bash

# MAPHSA Arches data quality and enrichment process.
# The script exports resource data, checks for missing fields, identifies
# unlinked resources, filters recently updated resources, enriches the data,
# imports the enriched file, and fills empty Recorder values.

# Arches server used for the API token and edit history.
ARCHES_URL="https://maphsa.upf.edu"
# Credentials live in credentials.env, next to this script (not in Git).
CREDENTIALS="$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/credentials.env"
[ -f "$CREDENTIALS" ] || { echo "ERROR: $CREDENTIALS not found (see credentials.env.example)"; exit 1; }
source "$CREDENTIALS"
ARCHES_URL="${ARCHES_URL%/}"
export ARCHES_URL

LOGFILE="/home/arches-admin/extraction/logs/extraction.log"
exec > >(tee -a "$LOGFILE") 2>&1

cd /home/arches-admin/extraction/export || exit 1

# Remove previous export files.
rm -f *.csv *.relations

# Remove history files older than 30 days.
find /home/arches-admin/extraction/logs -maxdepth 1 -name "history_*.json" -mtime +30 -delete

# Activate the Python environment.
source /home/arches-admin/ENV/bin/activate
cd /home/arches-admin/maphsa_arches || exit 1

# Fill empty recorders in place (runs last, including on early exits)
fill_recorders() {
    cd /home/arches-admin/maphsa_arches || exit 1
    python3 manage.py shell < /home/arches-admin/extraction/scripts/fill_recorders_24h.py
}

# 1- Export resource csv files.

# Heritage Location Resource Model.
python3 manage.py packages \
    -o export_business_data \
    -d /home/arches-admin/extraction/export/ \
    -f csv \
    -c /home/arches-admin/extraction/export/MAPHSA_Heritage_Location_Resource_Model_v2.mapping \
    -g 207a123b-2fdd-4693-9b7e-46c3ee17f80b

# Information Resource Model.
python3 manage.py packages \
    -o export_business_data \
    -d /home/arches-admin/extraction/export/ \
    -f csv \
    -c /home/arches-admin/extraction/export/MAPHSA_Information_Resource_Model_v2.mapping \
    -g ba5def39-b71f-4dbc-a2ab-78e52ad5e840

# Person/Organization Resource Model.
python3 manage.py packages \
    -o export_business_data \
    -d /home/arches-admin/extraction/export/ \
    -f csv \
    -c /home/arches-admin/extraction/export/MAPHSA_Person_Organization_Resource_Model_v2.mapping \
    -g d62102fa-b12e-44c6-a8d9-09e88e864c96

# Radiocarbon Date Resource Model.
python3 manage.py packages \
    -o export_business_data \
    -d /home/arches-admin/extraction/export/ \
    -f csv \
    -c /home/arches-admin/extraction/export/MAPHSA_Radiocarbon_Date_Resource_Model_v2.mapping \
    -g f9183658-af67-46bb-85ef-f56d9ba1dcbb
    
# 2. Check missing values and unlinked Information and Radiocarbon Date resources.

# 2a. Find missing values.

python3 /home/arches-admin/extraction/scripts/missing_data_hl.py

python3 /home/arches-admin/extraction/scripts/missing_data_i.py

python3 /home/arches-admin/extraction/scripts/missing_data_po.py

python3 /home/arches-admin/extraction/scripts/missing_data_rd.py

# 2b. Find unlinked Information Resource and Radiocarbon Date resources.
python3 /home/arches-admin/extraction/scripts/unlinked_data_i.py
python3 /home/arches-admin/extraction/scripts/unlinked_data_rd.py

# 3. Get an Arches access token and keep only recently updated resources.

TOKEN_RESPONSE=$(curl -s -X POST "$ARCHES_URL/o/token/" \
  --data-urlencode "username=$ARCHES_USERNAME" \
  --data-urlencode "password=$ARCHES_PASSWORD" \
  --data-urlencode "grant_type=password" \
  --data-urlencode "client_id=$ARCHES_CLIENT_ID")
TOKEN=$(echo "$TOKEN_RESPONSE" \
  | python3 -c "import sys, json; print(json.load(sys.stdin).get('access_token', ''))" 2>/dev/null)

if [ -z "$TOKEN" ]; then
    echo "ERROR: could not get an access token from $ARCHES_URL/o/token/"
    echo "Response: $TOKEN_RESPONSE"
    fill_recorders
    exit 1
fi

export ARCHES_TOKEN="$TOKEN"

python3 /home/arches-admin/extraction/scripts/filter_edits_24h.py
FILTER_STATUS=$?

# filter_edits_24h.py exits with 2 when there is nothing to import
if [ $FILTER_STATUS -eq 2 ]; then
    echo "No updated resources found."
    fill_recorders
    exit 0
elif [ $FILTER_STATUS -ne 0 ]; then
    echo "ERROR: filter_edits_24h.py failed (exit code $FILTER_STATUS), see the traceback above."
    fill_recorders
    exit 1
fi

# 4. Extract vocabulary and geographic information.

python3 /home/arches-admin/extraction/scripts/fill_automated_data_24h.py

# 5- Finding the latest enriched file

LATEST_ENRICHED=$(ls -t /home/arches-admin/extraction/export/filtered/*_last24h_enriched.csv 2>/dev/null | head -n 1)

if [ -z "$LATEST_ENRICHED" ]; then
    echo "No enriched file found."
    fill_recorders
    exit 1
fi

echo "Importing: $LATEST_ENRICHED"

# 6- Import the enriched file. 

python3 manage.py packages \
    -o import_business_data \
    -s "$LATEST_ENRICHED" \
    -c /home/arches-admin/extraction/export/MAPHSA_Heritage_Location_Resource_Model_v2.mapping \
    -ow overwrite
    
# Move processed filtered files to the backup directory.    
mv /home/arches-admin/extraction/export/filtered/* /home/arches-admin/extraction/export/files_backup/

# Remove backup files older than 180 days.
find /home/arches-admin/extraction/export/files_backup -type f -mtime +180 -delete

# 7. Fill empty Recorder values.
fill_recorders
