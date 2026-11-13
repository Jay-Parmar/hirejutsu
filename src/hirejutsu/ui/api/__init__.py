"""The app's API, a module for each screen. Any module in this package that adds routes is picked up."""

import importlib
import pkgutil

from ..routes import ROUTES, Routes


def routes() -> Routes:
    """The app's routes, once every module here has added its own."""
    for module in pkgutil.iter_modules(__path__):
        importlib.import_module(f"{__name__}.{module.name}")
    return ROUTES
