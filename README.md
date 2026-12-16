# MAPHSA Arches

This repository contains the Arches project of the MAPHSA database (Mapping the Archaeological Pre-Columbian Heritage of South America), available at [maphsa.upf.edu](https://maphsa.upf.edu). [Arches](https://www.archesproject.org) is an open-source, web-based geospatial platform for cultural heritage inventory and management.

It includes everything needed to install MAPHSA, except its records:

- `maphsa_arches/`: the Arches project code (settings, templates, home page, frontend)
- `pkg/`: the MAPHSA data model as an Arches package: CIDOC CRM 6.2 and extensions, thesauri, collections, system settings and the four resource models (Heritage Location, Information Resource, Person/Organization, Radiocarbon Date)
- `extraction/`: the daily data quality and enrichment process
- `extraction/datasets/`: the lookup tables and the MAPHSA grid used by that process

## Requirements

MAPHSA runs on Ubuntu 22.04 with these versions:

| Software | Version |
| --- | --- |
| Arches | 7.6.5 |
| Python | 3.10.12 |
| PostgreSQL / PostGIS | 14.25 / 3.5.2 |
| Elasticsearch | 8.17.1 |
| Node.js / npm | 18.20.5 / 10.8.2 |
| Redis | for background tasks, such as bulk uploads |

On Ubuntu 22.04, this installs everything except Elasticsearch and Node.js:

```
sudo apt update
sudo apt install git build-essential python3-dev python3-venv libpq-dev libgdal-dev libxml2-dev libproj-dev postgresql-14 postgresql-14-postgis-3 redis-server
```

Install [Elasticsearch 8](https://www.elastic.co/guide/en/elasticsearch/reference/8.17/deb.html) and [Node.js 18](https://github.com/nodesource/distributions) from their own pages. The [Arches 7.6 requirements](https://arches.readthedocs.io/en/7.6/installing/requirements-and-dependencies/) give more detail, also for other systems.

### Prepare the database

Choose a password for the `postgres` user, and create the template database that Arches copies:

```
sudo -u postgres psql -c "ALTER USER postgres PASSWORD 'your database password';"
sudo -u postgres createdb -E UTF8 -T template0 template_postgis
sudo -u postgres psql -d template_postgis -c "CREATE EXTENSION postgis;"
```

### Prepare Elasticsearch

Elasticsearch 8 enables a password and HTTPS by default, but the MAPHSA settings use neither. For a test installation, open `/etc/elasticsearch/elasticsearch.yml` and change these two values to `false`:

```yaml
xpack.security.enabled: false

xpack.security.http.ssl:
  enabled: false
```

Restart Elasticsearch and check that it responds:

```
sudo systemctl restart elasticsearch
curl http://localhost:9200
```

Without a password, anyone who can reach port 9200 can read and delete the search data, so this port must not be accessible from other computers. To keep the password, leave the file unchanged and add this to `settings_local.py` in step 3:

```python
ELASTICSEARCH_HOSTS = [{"scheme": "https", "host": "localhost", "port": 9200}]
ELASTICSEARCH_CONNECTION_OPTIONS = {
    "request_timeout": 300,
    "verify_certs": False,
    "basic_auth": ("elastic", "your Elasticsearch password"),
}
```

## Installation

Run all the commands in the same terminal. After step 2, run them from the `maphsa_arches` folder that contains `manage.py`.

1. Create and activate a Python environment:

   ```
   python3 -m venv ENV
   source ENV/bin/activate
   python -m pip install --upgrade pip
   ```

2. Get the code and install it. This also installs Arches 7.6.5:

   ```
   git clone https://github.com/maphsa/maphsa_arches.git
   cd maphsa_arches
   pip install -e .
   ```

3. Create the file that will contain your passwords. The general configuration is in `maphsa_arches/settings.py`, which is included in this repository. Your passwords and the values specific to your computer go in a separate file, `maphsa_arches/settings_local.py`, so that they are never published. Arches reads both files. Create `settings_local.py` next to `settings.py` with this content and your own values:

   ```python
   DEBUG = True  # for test installations only: delete this line on a public server
   SECRET_KEY = "a long random string"
   DATABASES = {
       "default": {
           "ENGINE": "django.contrib.gis.db.backends.postgis",
           "HOST": "localhost",
           "PORT": "5432",
           "NAME": "maphsa_arches",
           "USER": "postgres",
           "PASSWORD": "your database password",
           "POSTGIS_TEMPLATE": "template_postgis",
       }
   }
   ALLOWED_HOSTS = ["localhost"]
   ```

   To generate the secret key:

   ```
   python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
   ```

4. Install the frontend dependencies:

   ```
   npm install
   ```

5. Create the database. This deletes any existing database called `maphsa_arches`. Answer `y` when asked for confirmation:

   ```
   python manage.py setup_db
   ```

6. Load the MAPHSA data model: system settings, ontology, thesauri, collections and resource models. Answer `y` if asked whether to overwrite the current system settings:

   ```
   python manage.py packages -o load_package -s pkg
   ```

7. Build the frontend and start Arches:

   ```
   npm run build_development
   python manage.py runserver
   ```

   Open `http://localhost:8000` to see the MAPHSA home page.

8. Log in as `admin` with the password `admin`, which Arches creates by default. Change that password before making the site public.

9. Add your own Mapbox key, which is required for the background maps. Create an account at [mapbox.com](https://www.mapbox.com), open System Settings in Arches and paste your public token (it starts with `pk.`) into the MapBox API Key field.

Bulk uploads also require Celery, which runs tasks in the background. Start it in a second terminal, from the same folder and with the same environment active:

```
python manage.py celery start
```

## Production

`runserver` (step 7) is only for testing: it is not secure or fast enough for a public website. To make the site public:

1. In `settings_local.py`, delete the `DEBUG = True` line and add your own address:

   ```python
   ALLOWED_HOSTS = ["your.domain", "localhost"]
   CSRF_TRUSTED_ORIGINS = ["https://your.domain"]
   ARCHES_NAMESPACE_FOR_DATA_EXPORT = "https://your.domain/"
   ```

2. Build the frontend for production. This also collects the static files:

   ```
   python manage.py build_production
   ```

3. Set up the services below. MAPHSA runs them together on one machine:

```mermaid
flowchart TD
    A["User's browser"] --> B[Nginx]
    B --> C[Arches, served by Gunicorn]
    C --> D[Celery]
    C --> E[(PostgreSQL + PostGIS)]
    C --> F[(Elasticsearch)]
```

- Nginx receives the web traffic, passes it to Gunicorn and serves the static files (`/static/`) from `maphsa_arches/staticfiles/`.
- Gunicorn runs the Arches application (`maphsa_arches.wsgi:application`). Install it in the Arches environment with `pip install gunicorn`, and register it as a system service so that it starts with the server.
- Celery runs long tasks in the background, such as bulk imports and exports. It needs Redis. Start it with `python manage.py celery start`.
- PostgreSQL stores all the data, including geometries.
- Elasticsearch keeps a copy of the data for searching. It can be rebuilt from the database at any time with `python manage.py es reindex_database`.

The [Arches production guide](https://arches.readthedocs.io/en/7.6/deployment/arches-in-production/) covers the setup in detail.

To keep the database checked and enriched, set up the [daily data quality and enrichment](#daily-data-quality-and-enrichment) process on the same server.

## What this repository does not include

The installation creates an empty MAPHSA database, with the same data model but without records. This repository does not include:

- Site records and other resources, which are not public.
- User accounts and permissions.
- The Mapbox key of MAPHSA. Use your own (step 9 of the installation).
- Extra map layers, which are stored in the database. The default Arches layers are used instead.
- Uploaded files.
- Passwords and secret keys. Add your own in `settings_local.py` (step 3 of the installation).
- The web server, SSL and Celery configuration.

## Daily data quality and enrichment

`extraction/data_extraction_control_pipeline.sh` keeps the database checked and enriched. Each run:

1. Exports the four resource models to CSV, using the `.mapping` files in `extraction/export/`.
2. Writes reports of missing fields and of unlinked Information Resource and Radiocarbon Date records (`missing_data_*.csv` and `unlinked_data_*.csv` in `extraction/export/`).
3. Keeps the Heritage Locations edited in the last 24 hours, using the Arches edit history.
4. Enriches them with the spatial datasets below and imports them back into Arches.
5. Checks the records edited in the last 24 hours: deletes Heritage Locations that are completely empty, and fills empty Recorder fields with the person who last edited the record.

### Where and when it runs

The process runs on the Arches server itself, as the user that owns the Arches project. It uses the `manage.py` file of the project and reads the Arches database directly, so it cannot run from another computer.

It must run every 24 hours, because each run only processes the edits made in the previous 24 hours. If a run is skipped, the edits from that day are not enriched. MAPHSA runs it every night with cron. To schedule it, for example every day at 00:30, add this line to the crontab of the user that owns the Arches project:

```
30 0 * * * /home/arches-admin/extraction/data_extraction_control_pipeline.sh
```

Heritage Locations whose last edit was made by the `admin` user are not enriched. To test the process, use another user account. To include the edits made by `admin`, comment out this line (add a `#` at the start) in `extraction/scripts/filter_edits_24h.py`:

```python
and event_data["actor"] != "admin"
```

The Recorder field is never filled from `admin` edits, even with that line commented out.

Each run appends its output to `extraction/logs/extraction.log`. Enriched files are moved to `extraction/export/files_backup/` and deleted after 180 days.

### Setting it up

1. Copy the `extraction/` folder to the server, to `/home/arches-admin/extraction`.
2. Create the output folders, which are not included in this repository:
   `mkdir -p /home/arches-admin/extraction/logs /home/arches-admin/extraction/export/filtered /home/arches-admin/extraction/export/files_backup`
3. Install the Python dependencies in the Arches environment:
   `source /home/arches-admin/ENV/bin/activate && pip install -r /home/arches-admin/extraction/scripts/requirements.txt`
4. Download the [spatial datasets](#spatial-datasets).
5. Adapt the scripts to your server, as described below.
6. Make the main script executable:
   `chmod +x /home/arches-admin/extraction/data_extraction_control_pipeline.sh`
7. Edit a Heritage Location, run the main script manually and check that the record was filled. Errors are recorded in `extraction/logs/extraction.log`.
8. Add the script to cron, as shown above.

The scripts are configured for the MAPHSA server. Change the following values if your server is different:

- Paths: the Arches project is in `/home/arches-admin/maphsa_arches`, its Python environment in `/home/arches-admin/ENV`, the `extraction/` folder in `/home/arches-admin/extraction` and the spatial datasets in `/data/Datasets`.
- Recorders: `fill_recorders_24h.py` and `missing_data_po.py` link the Arches user IDs of the MAPHSA team to their Person/Organization records (`USER_TO_PERSON`). Replace them with your own users.

### Spatial datasets

Step 4 of the process fills these Heritage Location fields from the coordinates of each site. The datasets are too large to include in this repository. Download them from their providers, prepare them as described in the notes below, and save them in `/data/Datasets` with these file names. Copy `enrichment_lookup_tables.xlsx` and `MAPHSA_Grid.gpkg` from `extraction/datasets/` in this repository into the same folder.

| Fields filled | Dataset | File |
| --- | --- | --- |
| Land Cover | [MapBiomas](https://brasil.mapbiomas.org/iniciativas-e-produtos/) national initiatives: Argentina, Bolivia, Brazil, Chile, Colombia, Ecuador, Peru, Uruguay and Venezuela 2024; Paraguay 2023 | `MapBiomas_<Country>_<Year>.tif` |
| Land Cover | [ESA WorldCover 10 m 2021 v200](https://zenodo.org/records/7254221): Guyana, Suriname and French Guiana | `ESA_WorldCover_<Country>_2021.tif` |
| Elevation | NASA SRTM GL1 v003 (`SRTMGL1_003`), from [NASA Earthdata Search](https://search.earthdata.nasa.gov/), resampled from 1 to 3 arc-seconds (about 90 m) | `SRTMGL1_003_South_America.tif` |
| Country Name, Administrative Division Name and Type | [GADM](https://gadm.org/formats.html), 13 South American countries | `GADM_South_America.gpkg` |
| Soil Classification | [Harmonized World Soil Database v2.0](https://doi.org/10.4060/cc3823en) (FAO and IIASA; [current HWSD page](https://www.fao.org/land-water/resources/tools/databases/hwsd/en)) | `HWSD2_South_America.gpkg` |
| Bedrock Geology | [Geological Map of South America 2019](https://www2.sgc.gov.co/MGC/Paginas/gmsa5M2019.aspx) (CGMW, [DOI](https://doi.org/10.32685/10.143.2019.929)), chronostratigraphic units | `GMSA_Chronostratigraphic_Units.gpkg` |
| Waterway Name and Type | [OpenStreetMap](https://www.openstreetmap.org) waterways from the [Geofabrik South America extract](https://download.geofabrik.de/south-america.html), edited (see below) | `OSM_Hydrology_South_America_Waterways.gpkg` |
| Drainage Basin Name, Drainage Sub-basin Name | [SDG 6 Basin Map](https://www.fao.org/agroinformatics/training-and-resources/data-sets/data-set-detail/hydrological-basins-new-release/en) (FAO, 2025): 25 major basins and 1,361 sub-basins | `SDG6_Basin_Map_South_America.gpkg` |
| MAPHSA Grid Square | MAPHSA grid, included in this repository | `MAPHSA_Grid.gpkg` |

Notes:

- Land Cover combines both sources so that every South American country is covered. MapBiomas does not cover the Guianas, so ESA WorldCover is used there. Paraguay uses 2023 because MapBiomas Paraguay has no 2024 map yet, and 2021 is the latest ESA WorldCover map. Raster classes are converted to MAPHSA terms with the `MapBiomas` and `ESA-Guianas` sheets of `enrichment_lookup_tables.xlsx`.
- Soils use HWSD v2.0 as downloaded from the FAO Soils Portal before version 2.2 replaced it. WRB codes are converted to names with the `HWSD` sheet of `enrichment_lookup_tables.xlsx`. Version 2.2 revises the classifications, so check that sheet before switching.
- The waterways layer keeps only named OpenStreetMap lines tagged as river, stream or tidal channel (388,027 features). Each site gets the nearest one. OpenStreetMap data is © OpenStreetMap contributors, under the ODbL.

How each file was prepared:

- MapBiomas: one map per country, as downloaded, with no clipping or merging.
- ESA WorldCover: one map per country, clipped to the area of that country.
- SRTM: 1 arc-second tiles merged into one rectangle (110° W to 28° W, 56° S to 21° N) and resampled to 3 arc-seconds.
- GADM: only the 13 South American countries are kept. Boundaries are unchanged.
- HWSD: clipped to the rectangle that contains the GADM file, so it also covers Central America, the Caribbean and the Falklands.
- GMSA: as downloaded. This map covers only South America.
- OpenStreetMap: the Geofabrik South America extract (which includes the Falklands), filtered as described above.
- SDG 6 Basin Map: the South American basins, which reach into Panama and include the Falklands.

## License

The code is released under the [GNU AGPL v3](LICENSE). The MAPHSA data model in `pkg/` (thesauri, collections and resource models) and the files in `extraction/datasets/` are released under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); please credit the MAPHSA project. The ontology files, the spatial datasets and the images in `maphsa_arches/media/img/` (logos, icons and photograph) are not covered by these licenses and keep their own terms.
