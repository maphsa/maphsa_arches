# MAPHSA Arches

The Arches project behind the MAPHSA database (Mapping the Archaeological Pre-Columbian Heritage of South America), live at [maphsa.upf.edu](https://maphsa.upf.edu). [Arches](https://www.archesproject.org) is an open-source, web-based geospatial platform for cultural heritage inventory and management.

This repository holds everything needed to install MAPHSA, except its records:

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
| Redis | for Celery background tasks |

You also need GDAL and Git. See the [Arches 7.6 requirements](https://arches.readthedocs.io/en/7.6/installing/requirements-and-dependencies/) for how to install them.

## Installation

1. Create and activate a Python environment:

   ```
   python3 -m venv ENV
   source ENV/bin/activate
   python -m pip install --upgrade pip
   ```

2. Get the code and install Arches 7.6.5 with it:

   ```
   git clone https://github.com/maphsa/maphsa_arches.git
   cd maphsa_arches
   pip install -e .
   ```

3. Create `maphsa_arches/settings_local.py` with your own values. Never commit this file. `settings.py` has no secret key or database password; it loads them from this file:

   ```python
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
           "OPTIONS": {"sslmode": "require"},
       }
   }
   ALLOWED_HOSTS = ["your.domain", "localhost"]
   CSRF_TRUSTED_ORIGINS = ["https://your.domain"]
   ARCHES_NAMESPACE_FOR_DATA_EXPORT = "https://your.domain/"
   ```

   To generate a secret key: `python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"`. MAPHSA's database requires SSL. If yours does not, for example on a local test install, use `"OPTIONS": {}`.

4. Install the frontend dependencies, from the folder that contains `package.json`:

   ```
   npm install
   ```

5. Start Elasticsearch, then create the database. This deletes any existing database with the same name:

   ```
   python manage.py setup_db
   ```

6. Load the MAPHSA data model. This loads the system settings, ontology, thesauri, collections and resource models from `pkg/`, in the right order:

   ```
   python manage.py packages -o load_package -s pkg
   ```

7. Build the frontend and start Arches. For a test install:

   ```
   npm run build_development
   python manage.py runserver
   ```

   Then open `http://localhost:8000`.

8. Log in as `admin` with the password `admin`, which Arches creates by default, and change that password before making the site public.

9. Add your own Mapbox key, which the background maps need. Create an account at [mapbox.com](https://www.mapbox.com), then in Arches open **System Settings** and paste your public token (it starts with `pk.`) into **MapBox API Key**.

## Production

For a public server, keep `DEBUG = False` (the default in `settings.py`) and build the frontend with:

```
python manage.py build_production
```

This runs the production build and `collectstatic`.

Do not use `runserver` on a public server. MAPHSA runs these services together on one machine:

```mermaid
flowchart TD
    A["User's browser"] --> B[Nginx]
    B --> C[Arches, served by Gunicorn]
    C --> D[Celery]
    C --> E[(PostgreSQL + PostGIS)]
    C --> F[(Elasticsearch)]
```

- **Nginx** receives the web traffic, passes it to Gunicorn and serves the static files (`/static/`) from `maphsa_arches/staticfiles/`.
- **Gunicorn** runs the Arches application (`maphsa_arches.wsgi:application`). Install it in the Arches environment with `pip install gunicorn`, and register it as a system service so that it starts with the server.
- **Celery** runs long tasks in the background, such as bulk imports and exports. It needs Redis. Start it with `python manage.py celery start`.
- **PostgreSQL** stores all the data, including geometries.
- **Elasticsearch** keeps a copy of the data for searching. It can be rebuilt from the database at any time with `python manage.py es reindex_database`.

The [Arches production guide](https://arches.readthedocs.io/en/7.6/deployment/arches-in-production/) covers the setup in detail.

To keep the database checked and enriched, set up the [daily data quality and enrichment](#daily-data-quality-and-enrichment) process on the same server.

## What this repository does not include

These steps give you an empty MAPHSA: the same code, data model and enrichment process, without any records. Not included:

- Site records and other resources, which are not public.
- User accounts and permissions.
- MAPHSA's Mapbox key. Use your own (step 9 of the installation).
- Extra map layers, which are stored in the database. Arches' default layers are used instead.
- Uploaded files.
- Secrets and server-specific settings (`settings_local.py`), and the web server, SSL and Celery configuration.

## Daily data quality and enrichment

`extraction/data_extraction_control_pipeline.sh` keeps the database checked and enriched. Each run:

1. Exports the four resource models to CSV, using the `.mapping` files in `extraction/export/`.
2. Writes reports of missing fields and of unlinked Information Resource and Radiocarbon Date records (`missing_data_*.csv` and `unlinked_data_*.csv` in `extraction/export/`).
3. Keeps the Heritage Locations edited in the last 24 hours, using the Arches edit history.
4. Enriches them with the spatial datasets below and imports them back into Arches.
5. Fills empty Recorder fields with the person who last edited the record.

### Where and when it runs

The process runs on the Arches server itself, as the user that owns the Arches project. It calls Arches' `manage.py` and reads the Arches database directly, so it cannot run from another computer.

It must run every 24 hours, because each run only picks up the edits made in the previous 24 hours. If a run is skipped, the edits from that day are not enriched. MAPHSA runs it every night with cron. To schedule it, for example every day at 00:30, add this line to the crontab of the user that owns the Arches project:

```
30 0 * * * /home/arches-admin/extraction/data_extraction_control_pipeline.sh
```

Heritage Locations whose last edit was made by the `admin` user are not enriched. To test the process, edit a Heritage Location with another user account. To enrich the ones edited by `admin` too, comment out this line (add a `#` at the start) in `extraction/scripts/filter_edits_24h.py`:

```python
and event_data["actor"] != "admin"
```

The Recorder field is never filled from `admin` edits, even with that line commented out.

Each run appends its output to `extraction/logs/extraction.log`. Enriched files are moved to `extraction/export/files_backup/` and deleted after 180 days.

### Setting it up

1. Copy the `extraction/` folder to the server, to `/home/arches-admin/extraction`.
2. Create the folders the process writes to. Git cannot store empty folders, so they are not in this repository:
   `mkdir -p /home/arches-admin/extraction/logs /home/arches-admin/extraction/export/filtered /home/arches-admin/extraction/export/files_backup`
3. Install the Python dependencies in the Arches environment:
   `source /home/arches-admin/ENV/bin/activate && pip install -r /home/arches-admin/extraction/scripts/requirements.txt`
4. Copy `credentials.env.example` to `credentials.env` and fill in an Arches user and the client ID of an OAuth application registered in Arches.
5. Download the [spatial datasets](#spatial-datasets).
6. Make the script executable (`chmod +x data_extraction_control_pipeline.sh`) and add it to cron.

The scripts are written for the MAPHSA server, so adapt these before running them elsewhere:

- Paths: the Arches project is in `/home/arches-admin/maphsa_arches`, its Python environment in `/home/arches-admin/ENV`, the `extraction/` folder in `/home/arches-admin/extraction` and the spatial datasets in `/data/Datasets`.
- Server address: `ARCHES_URL` in `data_extraction_control_pipeline.sh`.
- Recorders: `fill_recorders_24h.py` and `missing_data_po.py` map MAPHSA's Arches user IDs to their Person/Organization records (`USER_TO_PERSON`). Replace them with your own users.

### Spatial datasets

Step 4 of the process fills these Heritage Location fields from each site's coordinates. The datasets are too large to include here. Download them from their providers, prepare them as described in the notes below, and save them in `/data/Datasets` with these file names. Copy `enrichment_lookup_tables.xlsx` and `MAPHSA_Grid.gpkg` from `extraction/datasets/` in this repository into the same folder, because the script reads them from there too.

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
| MAPHSA Grid Square | MAPHSA's own grid, included in this repository | `MAPHSA_Grid.gpkg` |

Notes:

- Land Cover combines both sources so that every South American country is covered. MapBiomas does not cover the Guianas, so ESA WorldCover is used there. Paraguay uses 2023 because MapBiomas Paraguay has no 2024 map yet, and 2021 is the latest ESA WorldCover map. Raster classes are converted to MAPHSA terms with the `MapBiomas` and `ESA-Guianas` sheets of `enrichment_lookup_tables.xlsx`.
- Soils use HWSD v2.0 as downloaded from the FAO Soils Portal before version 2.2 replaced it. WRB codes are converted to names with the `HWSD` sheet of `enrichment_lookup_tables.xlsx`. Version 2.2 revises the classifications, so check that sheet before switching.
- The waterways layer keeps only named OpenStreetMap lines tagged as river, stream or tidal channel (388,027 features). Each site gets the nearest one. OpenStreetMap data is © OpenStreetMap contributors, under the ODbL.

How each file was prepared:

- MapBiomas: one map per country, as downloaded, with no clipping or merging.
- ESA WorldCover: one map per country, cut to that country's area.
- SRTM: 1 arc-second tiles merged into one rectangle (110° W to 28° W, 56° S to 21° N) and resampled to 3 arc-seconds.
- GADM: only the 13 South American countries are kept. Boundaries are unchanged.
- HWSD: cut to the rectangle that contains the GADM file, so it also covers Central America, the Caribbean and the Falklands.
- GMSA: as downloaded. The map already covers only South America.
- OpenStreetMap: the Geofabrik South America extract (which includes the Falklands), filtered as described above.
- SDG 6 Basin Map: the South American basins, which reach into Panama and include the Falklands.

None of the layers was cut with the GADM country outlines. All sites are in South America, so the extra areas don't affect the results.

## License

The code is released under the [GNU AGPL v3](LICENSE). The MAPHSA data model in `pkg/` (thesauri, collections and resource models) and the files in `extraction/datasets/` are released under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); please credit the MAPHSA project. The ontology files, the spatial datasets and the images in `maphsa_arches/media/img/` (logos, icons and photograph) are not covered by these licenses and keep their own terms.
