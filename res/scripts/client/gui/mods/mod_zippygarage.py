# -*- coding: utf-8 -*-
"""ZippyGarage, by Anymn. Makes the garage interface faster.

The client imports every mod_*.pyc in this folder and calls init() and fini().
Each part lives in its own module and is loaded separately here, so a part that
no longer fits the client leaves the other parts and the game alone.
"""
import importlib
import logging
from gui.mods.zippygarage import VERSION

_logger = logging.getLogger('ZippyGarage')
_PARTS = ('garage_return', 'menu_fade', 'vehicle_keep')
_loaded = []


def init():
    for name in _PARTS:
        try:
            part = importlib.import_module('gui.mods.zippygarage.' + name)
            if part.init():
                _loaded.append(part)
        except Exception:
            _logger.exception('%s could not be loaded, that part of the game is unchanged', name)
    _logger.info('version %s by Anymn loaded, %d of %d parts active', VERSION, len(_loaded), len(_PARTS))


def fini():
    while _loaded:
        part = _loaded.pop()
        try:
            part.fini()
        except Exception:
            _logger.exception('error while stopping %s', part.__name__)
