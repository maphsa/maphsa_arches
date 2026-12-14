# MAPHSA Arches

The Arches project behind the MAPHSA database (Mapping the Archaeological Pre-Columbian Heritage of South America), live at [maphsa.upf.edu](https://maphsa.upf.edu). [Arches](https://www.archesproject.org) is an open-source, web-based geospatial platform for cultural heritage inventory and management.

This repository holds the project code: settings, templates, home page and frontend build. The MAPHSA data model (ontology, thesauri, collections, resource models) and the nightly enrichment pipeline are in [maphsa_arches_data](https://github.com/maphsa/maphsa_arches_data).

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

6. Load the MAPHSA data model: ontology, thesauri, collections and resource models, in that order. The steps are in [maphsa_arches_data](https://github.com/maphsa/maphsa_arches_data#loading-into-arches).

7. Build the frontend and start Arches. For a test install:

   ```
   npm run build_development
   python manage.py runserver
   ```

   Then open `http://localhost:8000`.

## Production

For a public server, keep `DEBUG = False` (the default in `settings.py`) and build the frontend with:

```
python manage.py build_production
```

This runs the production build and `collectstatic`. Then serve Arches with Apache or Nginx, and run Celery with Redis for background tasks such as large exports. The [Arches production guide](https://arches.readthedocs.io/en/7.6/deployment/arches-in-production/) covers each step.

To keep the database checked and enriched, schedule the nightly pipeline from [maphsa_arches_data](https://github.com/maphsa/maphsa_arches_data#extraction-pipeline) with cron on the same server.

## What this repository does not include

These steps give you an empty MAPHSA: the same code, data model and pipeline, without any records. Not included:

- Site records and other resources, which are not public.
- User accounts and permissions.
- System settings stored in the database, such as map layers and basemaps.
- Uploaded files.
- Secrets and server-specific settings (`settings_local.py`), and the web server, SSL and Celery configuration.

## License

[GNU AGPL v3](LICENSE).
