import os
from urllib.parse import quote_plus

SECRET_KEY = os.environ['SUPERSET_SECRET_KEY']
SQLALCHEMY_DATABASE_URI = (
    f"postgresql+psycopg2://{quote_plus(os.environ['POSTGRES_USER'])}:"
    f"{quote_plus(os.environ['POSTGRES_PASSWORD'])}@postgres:5432/superset"
)
WTF_CSRF_ENABLED = True
TALISMAN_ENABLED = False
LOAD_EXAMPLES = False
SQLLAB_TIMEOUT = 120
SUPERSET_WEBSERVER_TIMEOUT = 120
CACHE_CONFIG = {'CACHE_TYPE': 'SimpleCache', 'CACHE_DEFAULT_TIMEOUT': 1}
DATA_CACHE_CONFIG = {'CACHE_TYPE': 'SimpleCache', 'CACHE_DEFAULT_TIMEOUT': 1}
FEATURE_FLAGS = {'ENABLE_TEMPLATE_PROCESSING': False}
