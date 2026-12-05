"""Compatibility facade for existing credit endpoints."""
from .runtime import tasks
jobs=tasks.jobs
view=tasks.view
lookup=tasks.lookup
finish=tasks.finish
def start(owner):
    return tasks.start(owner,"credit")
