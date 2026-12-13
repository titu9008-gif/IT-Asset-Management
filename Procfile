web: python database/import_once.py && python manage.py migrate --noinput && python database/create_admin.py && python manage.py collectstatic --noinput && gunicorn config.wsgi --bind 0.0.0.0:$PORT
