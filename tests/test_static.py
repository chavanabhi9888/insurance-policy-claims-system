"""Static files must change address when they change, because Nginx lets browsers keep them for days."""

import re

from django.contrib.staticfiles.storage import staticfiles_storage
from django.core.management import call_command

from config.settings import base


def test_static_urls_carry_a_content_hash(settings, tmp_path):
    settings.STATIC_ROOT = tmp_path
    settings.STORAGES = getattr(base, "STORAGES", settings.STORAGES)
    call_command("collectstatic", interactive=False, verbosity=0)
    for name in ("web/app.css", "web/app.js"):
        assert re.search(r"/static/web/app\.[0-9a-f]{12}\.(css|js)$", staticfiles_storage.url(name))
