"""Entry point for production servers: gunicorn wsgi:app"""
from app import create_app

app = application = create_app()
