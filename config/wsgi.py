"""
WSGI config for config project.

It exposes the WSGI callable as a module-level variable named ``application``
(and ``app`` for Vercel's Python WSGI runtime), wrapped with WhiteNoise so
static assets and public cover/avatar media always serve with HTTP 200 while
keeping protected PDF files in ``media/books/`` private behind Django auth.
"""

import os
from pathlib import Path

from django.core.wsgi import get_wsgi_application
from whitenoise import WhiteNoise

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

BASE_DIR = Path(__file__).resolve().parent.parent

application = get_wsgi_application()

staticfiles_dir = BASE_DIR / "staticfiles"
static_dir = BASE_DIR / "static"
covers_dir = BASE_DIR / "media" / "covers"
avatars_dir = BASE_DIR / "media" / "avatars"

application = WhiteNoise(
    application,
    root=str(staticfiles_dir) if staticfiles_dir.is_dir() else None,
    prefix="static/",
)
if static_dir.is_dir():
    application.add_files(str(static_dir), prefix="static/")
if covers_dir.is_dir():
    application.add_files(str(covers_dir), prefix="static/media_bundle/covers/")
if avatars_dir.is_dir():
    application.add_files(str(avatars_dir), prefix="static/media_bundle/avatars/")

app = application
