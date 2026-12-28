# -*- coding: utf-8 -*-
"""Menu fade: shows the service record at once, without its fade-ins.

The service record has two kinds of tabs, each with its own fade-in:

* Summary and Achievements are an HTML page that fades in over 500 ms. One extra
  rule in AchievementsMainView.css switches that off. The package puts that file
  in front of the game's own copy, see build.py. No Python is involved.
* Statistics, Vehicles, Awards and Hall of Fame are Flash. When a tab becomes
  active, Flash starts a 1000 ms tween from the current opacity (0) to 1. The
  tab tells Python it is active before that tween starts, so this module sets the
  opacity to 1 at that moment. The tween still runs, but from 1 to 1.

Patched: ProfileSection.setActive. The original still runs first.
"""
import logging
from gui.Scaleform.daapi.view.lobby.profile.ProfileSection import ProfileSection

_logger = logging.getLogger('ZippyGarage.MenuFade')
_enabled = False
_original = None


def _setActive(self, value):
    global _enabled
    _original(self, value)
    if not value or not _enabled:
        return
    try:
        if self._isDAAPIInited():
            self.flashObject.alpha = 1.0
    except Exception:
        _enabled = False
        _logger.exception('Flash tabs use their normal fade until the next game start')


def init():
    global _enabled, _original
    try:
        _original = ProfileSection.__dict__['setActive']
        getattr(ProfileSection, '_isDAAPIInited')
        ProfileSection.setActive = _setActive
        _enabled = True
        _logger.info('loaded')
    except Exception:
        _logger.exception('NOT loaded, Flash tabs keep their normal fade')
    return _enabled


def fini():
    global _enabled
    _enabled = False
    # Leave the hook alone if another mod has wrapped it since. It then only
    # passes calls through.
    if ProfileSection.__dict__.get('setActive') is _setActive:
        ProfileSection.setActive = _original
