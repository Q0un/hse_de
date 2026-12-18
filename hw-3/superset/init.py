import os
import subprocess
import psycopg2
from superset.app import create_app
from superset import security_manager

connection = psycopg2.connect(host='postgres', dbname='postgres',
    user=os.environ['POSTGRES_USER'], password=os.environ['POSTGRES_PASSWORD'])
connection.autocommit = True
with connection.cursor() as cursor:
    cursor.execute("SELECT 1 FROM pg_database WHERE datname = 'superset'")
    if cursor.fetchone() is None:
        cursor.execute('CREATE DATABASE superset')
connection.close()
subprocess.run(['superset', 'db', 'upgrade'], check=True)
subprocess.run(['superset', 'init'], check=True)
app = create_app()
with app.app_context():
    username = os.environ['SUPERSET_ADMIN_USERNAME']
    if not security_manager.find_user(username=username):
        user = security_manager.add_user(username=username, first_name='DE', last_name='Student',
            email='student@example.org', role=security_manager.find_role('Admin'),
            password=os.environ['SUPERSET_ADMIN_PASSWORD'])
        if not user:
            raise RuntimeError('Cannot create Superset user')
