# -*- coding: utf-8 -*-
"""Vehicle keep: keeps the vehicle list in memory during a battle.

The client throws away its vehicle list when a battle starts and builds every
vehicle again afterwards. This mod keeps the list and gives the unchanged
vehicles back, so that only changed vehicles are built again.

  1. ItemsRequester.invalidateCache() without a diff empties the vehicle list
     when the garage data is complete. The mod then copies the account data
     that vehicles are built from (_AccountData).
  2. ItemsRequester.invalidateCache(diff) is how the client itself drops changed
     vehicles in the garage. The mod remembers which ones it dropped.
  3. ItemsRequester.clear() runs when a battle starts. The mod takes the
     vehicles out just before that.
  4. After the battle, at step 1, a vehicle goes back into the list only if the
     client did not drop it and none of its data changed. Everything else is
     built by the client, as always.

If data that affects all vehicles changed (prices, server settings, another
account), nothing is given back. An exception switches the mod off, and the
client builds everything itself.
"""
import logging
from functools import wraps
from timeit import default_timer
from constants import CustomizationInvData, SkinInvData
from gui.shared.gui_items import GUI_ITEM_TYPE
from gui.shared.utils.requesters import ItemsRequester as requesterModule
from helpers import dependency, isPlayerAccount
from items import vehicles
from nation_change.nation_change_helpers import iterVehTypeCDsInNationGroup
from skeletons.connection_mgr import IConnectionManager
from skeletons.gui.lobby_context import ILobbyContext
from skeletons.gui.shared import IItemsCache

_logger = logging.getLogger('ZippyGarage.VehicleKeep')
_VEHICLE = GUI_ITEM_TYPE.VEHICLE
_MODULES = ('_gun', '_turret', '_engine', '_chassis', '_radio', '_fuelTank')


def _freeze(value):
    """Copy plain data into an immutable form that can be compared later.

    A copy is needed because the client updates its own dictionaries in place.
    """
    if isinstance(value, dict):
        return frozenset([(key, _freeze(item)) for key, item in value.iteritems()])
    if isinstance(value, (list, tuple)):
        return tuple([_freeze(item) for item in value])
    if isinstance(value, (set, frozenset)):
        return frozenset([_freeze(item) for item in value])
    return value


def _freezeVehicle(data):
    """Like _freeze, without the empty slots at the end of equipment lists.

    When the client builds a vehicle, it adds these empty slots to the account
    data itself (vehicle_equipment.py, __getInvData). That is not a change.
    """
    result = []
    for key, value in data.iteritems():
        value = _freeze(value)
        if key.startswith(('eqs', 'boosters')) and isinstance(value, tuple):
            value = tuple([_withoutEmptyEnd(item) for item in _withoutEmptyEnd(value)])
        result.append((key, value))
    return frozenset(result)


def _withoutEmptyEnd(value):
    if isinstance(value, tuple):
        while value and value[-1] == 0:
            value = value[:-1]
    return value


def _isComplete(items):
    return all(requester.isSynced() for requester in (items.inventory, items.stats, items.shop, items.goodies, items.recycleBin, items.vehicleRotation))


def _vehicleCache(items):
    return items._ItemsRequester__itemsCache[_VEHICLE]


class _AccountData(object):
    """Copy of the account data that vehicle objects are built from."""

    def __init__(self, items):
        inventory, stats, shop = items.inventory, items.stats, items.shop
        serverSettings = dependency.instance(ILobbyContext).getServerSettings()
        self.accountID = dependency.instance(IConnectionManager).databaseID
        raw = inventory.getCacheValue(_VEHICLE, {})
        owned = dict((invID, vehicles.getVehicleTypeCompactDescr(compDescr)) for invID, compDescr in raw.get('compDescr', {}).iteritems())
        self.ownedCount = len(owned)
        # {name: {vehicle intCD: data}}, a change affects only that vehicle.
        self.perVehicle = perVehicle = {}
        rawVehicles = inventory.getItems(_VEHICLE) or {}
        perVehicle['inventory'] = dict((owned[invID], (invID, _freezeVehicle(data))) for invID, data in rawVehicles.iteritems() if invID in owned)
        for key in ('customRoleSlots', 'postProgression'):
            perVehicle[key] = self.__byID(raw.get(key))
        perVehicle['crew'] = self.__getCrews(inventory, owned)
        perVehicle['outfits'] = self.__byID(inventory.getCacheValue(GUI_ITEM_TYPE.CUSTOMIZATION, {}).get(CustomizationInvData.OUTFITS))
        perVehicle['xp'] = self.__byID(stats.getCacheValue('vehTypeXP'))
        perVehicle['locks'] = self.__byID(stats.getCacheValue('vehTypeLocks'))
        perVehicle['elite'] = dict.fromkeys(stats.eliteVehicles, True)
        perVehicle['firstWin'] = dict.fromkeys(stats.multipliedVehicles, True)
        perVehicle['selected'] = dict((owned[invID], True) for invID in stats.oldVehInvIDs if invID in owned)
        perVehicle['restore'] = self.__byID(items.recycleBin.vehiclesBuffer)
        discounts = {}
        for goodieID, discount in shop.personalVehicleDiscounts.iteritems():
            discounts.setdefault(discount.target.targetValue, set()).add(goodieID)
        perVehicle['discounts'] = discounts
        # {name: data} that can affect every vehicle.
        self.shared = shared = {}
        shared['shop revision'] = shop.getCacheValue('rev')
        shared['wallet'] = stats.isResourcesConsumptionAllowed
        shared['initial unlocks'] = _freeze(stats.initialUnlocks)
        shared['global locks'] = _freeze(stats.globalVehicleLocks)
        shared['rotation'] = _freeze((items.vehicleRotation.getCacheValue('groupLocks'), items.vehicleRotation.getCacheValue('vehiclesGroupMapping')))
        shared['field modification settings'] = _freeze(serverSettings.vehiclePostProgression)
        tradeIn = serverSettings.getTradeInConfig()
        shared['trade-in settings'] = _freeze(tradeIn)
        # Rent offers depend on the running season and trade-in on tokens, so
        # these vehicles are always built again.
        self.alwaysBuild = always = set(intCD for intCD, offers in shop.getVehicleRentPrices().iteritems() if offers)
        always.update(owned[invID] for invID, data in rawVehicles.iteritems() if data.get('rent') and invID in owned)
        for group in (tradeIn or {}).get('vehicleGroups', {}).itervalues():
            always.update(group)

    @staticmethod
    def __byID(data):
        return dict((key, _freeze(value)) for key, value in (data or {}).iteritems())

    @staticmethod
    def __getCrews(inventory, owned):
        tankmen = inventory.getCacheValue(GUI_ITEM_TYPE.TANKMAN, {})
        skins = inventory.getCacheValue(GUI_ITEM_TYPE.CREW_SKINS, {}).get(SkinInvData.OUTFITS, {})
        crews = {}
        for tankmanID, invID in tankmen.get('vehicle', {}).iteritems():
            if invID in owned:
                data = [ (key, _freeze(values[tankmanID])) for key, values in tankmen.iteritems() if isinstance(values, dict) and tankmanID in values ]
                crews.setdefault(owned[invID], []).append((tankmanID, skins.get(tankmanID), frozenset(data)))
        return dict((intCD, frozenset(crew)) for intCD, crew in crews.iteritems())

    def getChangedShared(self, other):
        if self.accountID != other.accountID:
            return ['account']
        if self.shared['shop revision'] is None:
            return ['shop revision unknown']
        return sorted(name for name in self.shared if self.shared[name] != other.shared[name])

    def getChangedVehicles(self, other):
        """Return {name: set of changed vehicle intCDs}."""
        changed = {}
        for name, before in self.perVehicle.iteritems():
            after = other.perVehicle[name]
            different = set(intCD for intCD in set(before) | set(after) if before.get(intCD) != after.get(intCD))
            # XP is shared by the versions of a vehicle in several nations.
            for intCD in tuple(different):
                different.update(iterVehTypeCDsInNationGroup(intCD))
            if different:
                changed[name] = different
        return changed


def _refresh(vehicle, unlocks, stock):
    """Set the few values that the client does not keep up to date inside a
    vehicle, the way Vehicle.__init__ and FittingItem.__init__ do."""
    modules = [ getattr(vehicle, name) for name in _MODULES ]
    modules.extend(vehicle._gun._defaultAmmo)
    for item in modules:
        item._inventoryCount = stock.get(item.itemTypeID, {}).get(item.intCD) or 0
        item._isUnlocked = item.intCD in unlocks
    vehicle._isUnlocked = vehicle.intCD in unlocks
    vehicle._isFullyElite = vehicle._isElite and not any(data[1] not in unlocks for data in vehicle.descriptor.type.unlocksDescrs)
    # Filled again by the client on first use.
    vehicle._postProgression = None
    # The mark "not suitable for this platoon or mode". A new vehicle has none,
    # the client sets it again after the battle where it still applies.
    vehicle.clearCustomState()


class _VehicleKeeper(object):

    def __init__(self):
        self.__active = False
        self.__hooks = []
        self.__data = None
        self.__dropped = set()
        self.__kept = None

    def start(self):
        cls = requesterModule.ItemsRequester
        items = dependency.instance(IItemsCache).items
        # Fails here, before anything is patched, if the client renamed these.
        _vehicleCache(items)
        for name in ('invalidateCache', 'clear'):
            cls.__dict__[name]
        dependency.instance(IConnectionManager).onDisconnected += self.__onDisconnected
        self.__active = True
        self.__patch(cls, 'invalidateCache', self.__makeInvalidateHook)
        self.__patch(cls, 'clear', self.__makeClearHook)

    def stop(self):
        self.__active = False
        self.__forget()
        dependency.instance(IConnectionManager).onDisconnected -= self.__onDisconnected
        # Put the originals back, unless another mod has wrapped our hook since.
        # In that case the hook stays and only passes calls through.
        while self.__hooks:
            cls, name, original, hook = self.__hooks.pop()
            if cls.__dict__.get(name) is hook:
                setattr(cls, name, original)

    def __patch(self, cls, name, makeHook):
        original = cls.__dict__[name]
        hook = makeHook(original)
        self.__hooks.append((cls, name, original, hook))
        setattr(cls, name, hook)

    def __forget(self):
        self.__data = None
        self.__kept = None
        self.__dropped = set()

    def __fail(self, where):
        _logger.exception('failed in %s, vehicles are no longer kept, the game continues normally', where)
        self.stop()

    def __makeInvalidateHook(self, original):

        @wraps(original)
        def invalidateCache(requester, diff=None):
            result = original(requester, diff)
            if self.__active:
                if diff is None:
                    self.__onAllInvalidated(requester)
                else:
                    self.__onSomeInvalidated(result)
            return result

        return invalidateCache

    def __makeClearHook(self, original):

        @wraps(original)
        def clear(requester):
            if self.__active:
                self.__onBeforeClear(requester)
            return original(requester)

        return clear

    def __onSomeInvalidated(self, invalidated):
        try:
            self.__dropped.update(invalidated.get(_VEHICLE, ()))
        except Exception:
            self.__fail('reading an update')

    def __onBeforeClear(self, requester):
        # Runs when a battle starts, and again (with an empty list) on disconnect.
        try:
            cache = _vehicleCache(requester)
            if cache and self.__data is not None:
                self.__kept = dict(cache)
                _logger.info('%d vehicles kept in memory', len(self.__kept))
        except Exception:
            self.__fail('keeping the vehicles')

    def __onAllInvalidated(self, requester):
        cache = None
        try:
            started = default_timer()
            before, self.__data = self.__data, None
            kept, self.__kept = self.__kept, None
            dropped, self.__dropped = self.__dropped, set()
            if not isPlayerAccount() or not _isComplete(requester):
                return
            self.__data = after = _AccountData(requester)
            if before is None or not kept:
                _logger.info('no vehicles were kept, the game builds all of them')
                return
            shared = before.getChangedShared(after)
            if shared:
                _logger.info('the game builds all vehicles, because this changed: %s', ', '.join(shared))
                return
            changed = before.getChangedVehicles(after)
            skip = after.alwaysBuild | dropped
            skip.update(*changed.values())
            unlocks = requester.stats.unlocks
            stock = dict((itemTypeID, requester.inventory.getCacheValue(itemTypeID, {})) for itemTypeID in GUI_ITEM_TYPE.VEHICLE_MODULES + (GUI_ITEM_TYPE.FUEL_TANK, GUI_ITEM_TYPE.SHELL))
            given = {}
            for intCD, vehicle in kept.iteritems():
                if intCD not in skip:
                    _refresh(vehicle, unlocks, stock)
                    given[intCD] = vehicle
            cache = _vehicleCache(requester)
            cache.update(given)
            _logger.info('back in the garage: %d of %d vehicles reused, %d are built again (data changed: %s; updated by the game: %d; rent or trade-in: %d), took %.0f ms', len(given), len(kept), len(kept) - len(given), ', '.join('%s %d' % (name, len(changed[name])) for name in sorted(changed)) or 'none', len(dropped), len(after.alwaysBuild), (default_timer() - started) * 1000)
        except Exception:
            if cache is not None:
                cache.clear()
            self.__fail('giving the vehicles back')

    def __onDisconnected(self):
        self.__forget()


_keeper = None


def init():
    global _keeper
    try:
        keeper = _VehicleKeeper()
        keeper.start()
        _keeper = keeper
        _logger.info('loaded')
    except Exception:
        _logger.exception('NOT loaded, the game builds all vehicles as usual')
    return _keeper is not None


def fini():
    global _keeper
    keeper, _keeper = _keeper, None
    if keeper is not None:
        try:
            keeper.stop()
        except Exception:
            _logger.exception('failed while stopping')
