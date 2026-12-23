from django.core.cache import cache

from modora.celery import app


@app.task
def read_runtime_probe(key):
    if not key.startswith("runtime:probe:"):
        raise ValueError("Invalid probe key")
    return cache.get(key)
