"""Production WSGI entry point for Gunicorn / AWS EC2."""

from app import create_app

application = create_app()
app = application
