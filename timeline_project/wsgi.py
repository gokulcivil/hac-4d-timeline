import os
from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "timeline_project.settings")

application = get_wsgi_application()
# Vercel @vercel/python looks for `app` in wsgi.py
app = application
