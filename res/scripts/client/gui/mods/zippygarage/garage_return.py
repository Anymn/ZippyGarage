# -*- coding: utf-8 -*-
"""Garage return: keeps the garage page while a menu is open.

Normally the client destroys the garage page when a menu screen opens and
builds a new one when you come back. This mod hides the page instead and shows
the same page again. The hidden page stays subscribed to the game's own data
events, so it keeps updating itself. The equipment panel is the exception: it
works on its own copy of the vehicle and only makes a new copy when another
vehicle is selected. This mod has the panel make a new copy before the page is
shown again if vehicle data changed in the meantime.

The page is handed back to the client's normal destroy/rebuild path when:
  * a full data resync happens (the vehicle list ignores some of those),
  * the game mode changes,
  * the player queues for a battle or leaves the lobby,
  * anything in this mod raises an exception (it then switches itself off).

Patched: WulfPackageLayoutAdapter.initWindow / load / destroy. The client's own
bookkeeping for the old screen still runs in full. Only the inner garage window
survives it.
"""
import logging
from functools import partial
from timeit import default_timer
import BigWorld
from PlayerEvents import g_playerEvents
from frameworks.wulf import ViewStatus, WindowLayer, WindowStatus
from gui.Scaleform.framework.entities.wulf_adapter import WulfPackageLayoutAdapter
from gui.Scaleform.framework.managers.loaders import SFViewLoadParams
from gui.shared import EVENT_BUS_SCOPE, g_eventBus
from gui.shared.events import PrebattleEvent
from gui.shared.gui_items import GUI_ITEM_TYPE
from gui.shared.items_cache import CACHE_SYNC_REASON
from helpers import dependency, isPlayerAccount
from skeletons.gui.shared import IItemsCache

_logger = logging.getLogger('ZippyGarage.GarageReturn')
_PAGE_MODULE = 'gui.impl.lobby.hangar.random.random_hangar'
_PAGE_WINDOW = 'HangarWindow'


def _isGaragePage(windowClass):
    return windowClass.__name__ == _PAGE_WINDOW and windowClass.__module__ == _PAGE_MODULE


def _attr(obj, cls, name):
    """Read a name-mangled private attribute."""
    return getattr(obj, '_%s__%s' % (cls, name))


class _SurvivingWindow(object):
    """Stands in for the garage window while the client destroys its adapter.

    Everything is passed through, except that destroy() hides and keeps the page.
    """

    def __init__(self, window, keeper):
        self.__dict__['_window'] = window
        self.__dict__['_keeper'] = keeper

    def __getattr__(self, name):
        return getattr(self._window, name)

    def __setattr__(self, name, value):
        # Reached by "window.onStatusChanged -= handler". Event.__isub__ works in
        # place, so there is nothing to store.
        pass

    def destroy(self):
        self._keeper.park(self._window)


class _Page(object):
    """The parts of a garage page that must not be active while it is hidden."""

    def __init__(self, window):
        self.window = window
        self.view = window.content
        # Vehicle data changed while the page was hidden.
        self.vehicleChanged = False
        self.__suspended = False

    def isAlive(self):
        return self.window.proxy is not None and self.window.windowStatus == WindowStatus.LOADED and self.view.proxy is not None and self.view.viewStatus == ViewStatus.LOADED

    def belongsTo(self, app):
        return app is not None and _attr(self.view, 'RandomHangar', 'inputManager') is app.gameInputManager

    def suspend(self):
        view = self.view
        # Look everything up first, so a renamed attribute fails before a change.
        inputManager = _attr(view, 'RandomHangar', 'inputManager')
        escapeHandler = _attr(view, 'RandomHangar', 'escapeHandler')
        sound = _attr(view, 'View', 'soundExtension')
        selectables = self.__selectables()
        self.__getLoadout()
        self.__suspended = True
        view.onStatusChanged += self.__onViewStatus
        inputManager.removeEscapeListener(escapeHandler)
        for _, logic in selectables:
            logic.fini()
        sound.destroySoundManager()
        view.blur.disable()

    def resume(self):
        if not self.__suspended:
            return
        self.__suspended = False
        view = self.view
        view.onStatusChanged -= self.__onViewStatus
        sound = _attr(view, 'View', 'soundExtension')
        sound.initSoundManager()
        sound.startSoundSpace()
        for presenter, logic in self.__selectables():
            logic.init(presenter)
        self.__restoreEscape()

    def refreshLoadout(self):
        """Let the equipment panel copy the current vehicle again.

        Without a vehicle, the panel does what it does after another vehicle is
        selected: new copy, new slots.
        """
        item, onVehicleChanged = self.__getLoadout()
        before = item.getItem()
        item.setItem(None)
        onVehicleChanged()
        if item.getItem() is None:
            # No vehicle is selected, so the panel did nothing.
            item.setItem(before)

    def destroy(self):
        """Destroy for good, leaving the page's own cleanup balanced."""
        if self.window.proxy is None:
            return
        self.__balance()
        self.window.destroy()

    def __onViewStatus(self, status):
        # The game itself destroys the hidden page, for example when it closes.
        if status == ViewStatus.DESTROYING:
            self.__balance()

    def __balance(self):
        """The page's cleanup releases its sound and Escape key, so give those back first."""
        if not self.__suspended:
            return
        self.__suspended = False
        if self.view.proxy is not None:
            _attr(self.view, 'View', 'soundExtension').initSoundManager()
            self.__restoreEscape()

    def __restoreEscape(self):
        view = self.view
        _attr(view, 'RandomHangar', 'inputManager').addEscapeListener(_attr(view, 'RandomHangar', 'escapeHandler'))

    def __getLoadout(self):
        for child in self.view._childrenByUid.values():
            handler = getattr(child, '_LoadoutPresenter__onVehicleChanged', None)
            if handler is not None:
                return child._vehInteractingItem, handler
        raise LookupError('equipment panel not found')

    def __selectables(self):
        children = self.view._childrenByUid.values()
        return [ (child, child._selectableLogic) for child in children if getattr(child, '_selectableLogic', None) is not None ]


class _Keeper(object):

    def __init__(self):
        self.enabled = False
        self.__page = None
        self.__discardReason = None
        self.__discardCallbackID = None
        self.__pending = {}
        self.__counts = {'reused': 0, 'rebuilt': 0}

    # --- life cycle

    def init(self):
        g_playerEvents.onAccountBecomeNonPlayer += self.__onLeaveLobby
        g_playerEvents.onDisconnected += self.__onLeaveLobby
        self.enabled = True

    def fini(self):
        self.enabled = False
        g_playerEvents.onAccountBecomeNonPlayer -= self.__onLeaveLobby
        g_playerEvents.onDisconnected -= self.__onLeaveLobby
        self.__discard('mod is shutting down')

    def switchOff(self, where):
        """An unexpected error: use the client's own behaviour from now on."""
        self.enabled = False
        _logger.exception('error in %s. Switched off until the next game start, the normal garage rebuild is used', where)
        self.__discard('error')

    # --- leaving the garage

    def canPark(self, adapter):
        window = adapter._WulfPackageLayoutAdapter__window
        if not self.enabled or window is None or not _isGaragePage(type(window)):
            return False
        if not isPlayerAccount() or not _Page(window).isAlive():
            return False
        app = self.__getApp()
        if app is None or app.containerManager is None:
            return False
        lsm = app.stateMachine
        if not lsm.isRunning():
            return False
        states = [ state.getStateID().lower() for state in lsm.getNonEmptyEnteredStates() ]
        if any('queue' in stateID for stateID in states):
            _logger.info('battle queue opened, the garage page is not kept')
            return False
        # Only keep the page when another screen takes its place. During a
        # shutdown there is none, and the page must really be destroyed.
        container = app.containerManager.getContainer(WindowLayer.SUB_VIEW)
        if container is None:
            return False
        others = list(container._views.values()) + list(container.getAllLoadingViews())
        return any(view is not adapter and not view.isDisposed() for view in others)

    def park(self, window):
        page = _Page(window)
        try:
            self.__discard('replaced')
            page.suspend()
            window.hide()
            self.__page = page
            self.__watchData(True)
        except Exception:
            self.__page = None
            self.switchOff('hiding the page')
            page.destroy()

    # --- returning to the garage

    def claim(self, adapter):
        """Return the hidden window for this adapter, or None for a normal rebuild."""
        page = self.__page
        if page is None or not self.enabled:
            return None
        if self.__discardReason is None and not page.isAlive():
            self.__discardReason = 'the page is no longer valid'
        if self.__discardReason is None and not page.belongsTo(self.__getApp()):
            self.__discardReason = 'the lobby was restarted'
        if self.__discardReason is not None:
            self.__discard(self.__discardReason)
            return None
        self.__watchData(False)
        self.__page = None
        self.__pending[id(adapter)] = [page, None, default_timer()]
        return page.window

    def isPending(self, adapter):
        return id(adapter) in self.__pending

    def scheduleShow(self, adapter):
        # The client registers the new screen right after load() returns, so the
        # page may only report "loaded" on the next frame.
        pending = self.__pending[id(adapter)]
        pending[1] = BigWorld.callback(0.0, partial(self.__show, adapter))

    def cancelPending(self, adapter):
        page, callbackID, _ = self.__pending.pop(id(adapter))
        if callbackID is not None:
            BigWorld.cancelCallback(callbackID)
        return page

    def noteRebuild(self):
        self.__counts['rebuilt'] += 1

    def __show(self, adapter):
        page, _, started = self.__pending.pop(id(adapter))
        try:
            page.resume()
            if page.vehicleChanged:
                page.refreshLoadout()
            # Same order as the client: report ready (removes the old screen), then show.
            adapter._WulfPackageLayoutAdapter__onViewLoaded()
            page.window.show()
            self.__counts['reused'] += 1
            _logger.info('garage page shown again after %d ms%s (%d reused, %d rebuilt this session)', (default_timer() - started) * 1000, ', equipment panel refreshed' if page.vehicleChanged else '', self.__counts['reused'], self.__counts['rebuilt'])
        except Exception:
            self.switchOff('showing the page')
            self.__recover(adapter, page)

    def __recover(self, adapter, page):
        """Drop the broken page and load a new one, as entering the garage does."""
        key = adapter.key
        try:
            if not adapter.isDisposed():
                adapter.destroy()
            else:
                page.destroy()
        except Exception:
            _logger.exception('could not remove the kept page')
        BigWorld.callback(0.0, partial(self.__loadNormally, key))

    def __loadNormally(self, key):
        app = self.__getApp()
        if app is not None and isPlayerAccount():
            app.loadView(SFViewLoadParams(key.alias, key.name))

    # --- reasons to give the hidden page up

    def __watchData(self, enable):
        itemsCache = dependency.instance(IItemsCache)
        if enable:
            itemsCache.onSyncCompleted += self.__onSyncCompleted
            itemsCache.onSyncFailed += self.__onSyncFailed
            g_eventBus.addListener(PrebattleEvent.SWITCHED, self.__onModeSwitched, scope=EVENT_BUS_SCOPE.LOBBY)
        else:
            itemsCache.onSyncCompleted -= self.__onSyncCompleted
            itemsCache.onSyncFailed -= self.__onSyncFailed
            g_eventBus.removeListener(PrebattleEvent.SWITCHED, self.__onModeSwitched, scope=EVENT_BUS_SCOPE.LOBBY)

    def __onSyncCompleted(self, reason, changed):
        if reason != CACHE_SYNC_REASON.CLIENT_UPDATE:
            self.__discardSoon('full data resync (reason %s)' % reason)
        elif self.__page is not None and changed and changed.get(GUI_ITEM_TYPE.VEHICLE):
            self.__page.vehicleChanged = True

    def __onSyncFailed(self, _):
        self.__discardSoon('data sync failed')

    def __onModeSwitched(self, _):
        self.__discardSoon('game mode changed')

    def __onLeaveLobby(self, *_):
        self.__discard('leaving the lobby')

    def __discardSoon(self, reason):
        # Called from a data event the page itself also listens to. Destroying it
        # right now could break its handlers that are still waiting their turn.
        if self.__page is not None and self.__discardReason is None:
            self.__discardReason = reason
            self.__discardCallbackID = BigWorld.callback(0.0, partial(self.__discardLater, reason))

    def __discardLater(self, reason):
        self.__discardCallbackID = None
        self.__discard(reason)

    def __discard(self, reason):
        page, self.__page = self.__page, None
        self.__discardReason = None
        if self.__discardCallbackID is not None:
            BigWorld.cancelCallback(self.__discardCallbackID)
            self.__discardCallbackID = None
        if page is None:
            return
        try:
            self.__watchData(False)
        except Exception:
            _logger.exception('could not stop watching data')
        try:
            page.destroy()
            _logger.info('hidden garage page dropped: %s', reason)
        except Exception:
            _logger.exception('could not destroy the hidden garage page')

    @staticmethod
    def __getApp():
        from skeletons.gui.app_loader import IAppLoader
        return dependency.instance(IAppLoader).getDefLobbyApp()


_keeper = _Keeper()
_originals = {}


def _initWindow(self, windowClass, *args, **kwargs):
    if _keeper.enabled and _isGaragePage(windowClass):
        try:
            window = _keeper.claim(self)
            if window is not None:
                self._WulfPackageLayoutAdapter__window = window
                window.onStatusChanged += self._WulfPackageLayoutAdapter__onStatusChanged
                window.onShowingStatusChanged += self._WulfPackageLayoutAdapter__onShowingStatusChanged
                return
        except Exception:
            if _keeper.isPending(self):
                _keeper.cancelPending(self).destroy()
            self._WulfPackageLayoutAdapter__window = None
            _keeper.switchOff('reopening the page')
    _originals['initWindow'](self, windowClass, *args, **kwargs)


def _load(self):
    if _keeper.isPending(self):
        _keeper.scheduleShow(self)
        return
    if _keeper.enabled and _isGaragePage(type(self._WulfPackageLayoutAdapter__window)):
        _keeper.noteRebuild()
    _originals['load'](self)


def _destroy(self):
    if _keeper.isPending(self):
        # Left again before the page was shown.
        page = _keeper.cancelPending(self)
        try:
            page.resume()
        except Exception:
            _keeper.switchOff('cancelling the return')
    else:
        try:
            if _keeper.canPark(self):
                window = self._WulfPackageLayoutAdapter__window
                window.onReady -= self._WulfPackageLayoutAdapter__onViewLoaded
                self._WulfPackageLayoutAdapter__window = _SurvivingWindow(window, _keeper)
        except Exception:
            _keeper.switchOff('leaving the garage')
    _originals['destroy'](self)


_PATCHES = {'initWindow': _initWindow, 'load': _load, 'destroy': _destroy}


def init():
    try:
        for name in ('_WulfPackageLayoutAdapter__onStatusChanged', '_WulfPackageLayoutAdapter__onShowingStatusChanged', '_WulfPackageLayoutAdapter__onViewLoaded', '_WulfPackageLayoutAdapter__window'):
            if not hasattr(WulfPackageLayoutAdapter, name):
                raise AttributeError(name)
        for name in _PATCHES:
            _originals[name] = getattr(WulfPackageLayoutAdapter, name).__func__
        _keeper.init()
        for name, function in _PATCHES.iteritems():
            setattr(WulfPackageLayoutAdapter, name, function)
        _logger.info('loaded')
    except Exception:
        _keeper.enabled = False
        for name, function in _originals.iteritems():
            setattr(WulfPackageLayoutAdapter, name, function)
        _logger.exception('NOT loaded, the garage page is rebuilt as usual')
    return _keeper.enabled


def fini():
    try:
        _keeper.fini()
    except Exception:
        _logger.exception('error while shutting down')
