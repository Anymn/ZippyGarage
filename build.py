# -*- coding: utf-8 -*-
"""Build the ZippyGarage .wotmod. Run with CPython 2.7 (tested with 2.7.15):

    python2.7 -E -s build.py <game folder> <output folder>

The game folder is only read. One small style file in the package is the game's
own file plus no-fade.css, so it comes from the installed game and is not in
this repository.

The same input always gives the same file: a .pyc and a zip normally store file
times, so both get a fixed time here.
"""
from __future__ import print_function
import glob
import imp
import marshal
import os
import re
import struct
import sys
import zipfile

ROOT = os.path.dirname(os.path.abspath(__file__))
MODS = 'res/scripts/client/gui/mods/'
STYLE = 'gui/gameface/_dist/production/lobby/achievements/AchievementsMainView/AchievementsMainView.css'
STYLE_CLASS = b'.App_base_d1725 {'
FIXED_TIME = (2026, 12, 28, 0, 0, 0)
PYC_TIME = 0


def read(*path):
    with open(os.path.join(ROOT, *path), 'rb') as source:
        return source.read()


def compile_module(path):
    with open(os.path.join(ROOT, path), 'rU') as source:
        # The file name is what tracebacks in game.log show.
        code = compile(source.read(), path[len(MODS):], 'exec', dont_inherit=True)
    return imp.get_magic() + struct.pack('<I', PYC_TIME) + marshal.dumps(code)


def game_style(game_dir):
    for package in sorted(glob.glob(os.path.join(game_dir, 'res', 'packages', 'gui-part*.pkg'))):
        with zipfile.ZipFile(package) as archive:
            if STYLE in archive.namelist():
                style = archive.read(STYLE)
                if STYLE_CLASS not in style:
                    sys.exit('The game changed %s, check no-fade.css first' % STYLE)
                return style
    sys.exit('%s not found in %s' % (STYLE, game_dir))


def main(game_dir, output_dir):
    if sys.version_info[:2] != (2, 7):
        sys.exit('The game needs Python 2.7 bytecode, this is %s' % sys.version.split()[0])
    meta = read('meta.xml')
    version = re.search(r'<version>(.+?)</version>', meta).group(1)
    if "VERSION = '%s'" % version not in read(MODS, 'zippygarage', '__init__.py'):
        sys.exit('meta.xml and zippygarage/__init__.py have different versions')
    files = {'res/' + STYLE: game_style(game_dir) + read('no-fade.css')}
    for pattern in ('mod_*.py', 'zippygarage/*.py'):
        for path in glob.glob(os.path.join(ROOT, MODS, pattern)):
            name = os.path.relpath(path, ROOT).replace(os.sep, '/')
            files[name + 'c'] = compile_module(name)
    output = os.path.join(output_dir, 'anymn.zippygarage_%s.wotmod' % version)
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_STORED) as archive:
        add(archive, 'meta.xml', meta)
        folders = set()
        for name in sorted(files):
            parts = name.split('/')
            for depth in range(1, len(parts)):
                folder = '/'.join(parts[:depth]) + '/'
                if folder not in folders:
                    folders.add(folder)
                    add(archive, folder, b'')
            add(archive, name, files[name])
    print('wrote %s' % output)


def add(archive, name, data):
    info = zipfile.ZipInfo(name, FIXED_TIME)
    info.compress_type = zipfile.ZIP_STORED  # the game only reads uncompressed packages
    info.create_system = 0
    archive.writestr(info, data)


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
