# Changelog

## 1.0.2

- Fixed: the equipment panel in the garage showed old data after a change in a menu, for example a new slot type or a second loadout from a field modification. It was correct again after selecting another vehicle or playing a battle. This affected 1.0.0 and 1.0.1.

## 1.0.1

- Vehicles that the game had marked as unsuitable, for example for a platoon, are now also kept during a battle. In 1.0.0 they were built again even when nothing had changed.

## 1.0.0

First release, for client 2.4.2.2.

- Returning to the garage from a menu no longer rebuilds the garage page.
- Returning to the garage from a battle only rebuilds the vehicles that changed.
- The service record tabs no longer fade in.

Merged from the test versions garage return 0.1.0, menu fade 0.2.0 and vehicle keep 0.3.1. The measuring code of those versions and the background check of vehicle keep were taken out.
