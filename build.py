# -*- coding: utf-8 -*-
"""Build the .wotmod of one part. Run with CPython 2.7 (tested with 2.7.18):

    python2.7 -E -s build.py <part folder> <output.wotmod>

<part folder> holds meta.xml and one mod_*.py in res/scripts/client/gui/mods/.
The same input always gives the same file: a .pyc and a zip normally store file
times, so both get a fixed time here.
"""
from __future__ import print_function
import glob
import imp
import marshal
import os
import struct
import sys
import zipfile

TARGET = 'res/scripts/client/gui/mods/'
FIXED_TIME = (2026, 12, 28, 0, 0, 0)
PYC_TIME = 0


def compile_module(path):
    with open(path, 'rU') as source:
        # The file name is what tracebacks in game.log show.
        code = compile(source.read(), os.path.basename(path), 'exec', dont_inherit=True)
    return imp.get_magic() + struct.pack('<I', PYC_TIME) + marshal.dumps(code)


def add(archive, name, data):
    info = zipfile.ZipInfo(name, FIXED_TIME)
    info.compress_type = zipfile.ZIP_STORED  # the game only reads uncompressed packages
    info.create_system = 0
    archive.writestr(info, data)


def main(part_dir, output):
    if sys.version_info[:2] != (2, 7):
        sys.exit('The game needs Python 2.7 bytecode, this is %s' % sys.version.split()[0])
    with open(os.path.join(part_dir, 'meta.xml'), 'rb') as meta_file:
        meta = meta_file.read()
    modules = glob.glob(os.path.join(part_dir, TARGET, 'mod_*.py'))
    if len(modules) != 1:
        sys.exit('Expected one mod_*.py in %s, found %d' % (os.path.join(part_dir, TARGET), len(modules)))
    pyc = compile_module(modules[0])
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_STORED) as archive:
        add(archive, 'meta.xml', meta)
        folder = ''
        for part in TARGET.rstrip('/').split('/'):
            folder += part + '/'
            add(archive, folder, b'')
        add(archive, TARGET + os.path.basename(modules[0]) + 'c', pyc)
    print('wrote %s' % output)


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
