# -*- coding: utf-8 -*-
#
# Copyright (C) 2020-2026 Matthias Klumpp <matthias@tenstral.net>
#
# Licensed under the GNU Lesser General Public License Version 3
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Lesser General Public License as published by
# the Free Software Foundation, either version 3 of the license, or
# (at your option) any later version.
#
# This software is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Lesser General Public License for more details.
#
# You should have received a copy of the GNU Lesser General Public License
# along with this software.  If not, see <http://www.gnu.org/licenses/>.

"""
Module to work with data in an Experiment Directory Layout (EDL) structure
"""

from __future__ import annotations

__appname__ = 'edlio'
__version__ = '0.3.5'

import os
from pathlib import Path

import pint
import tomlkit as toml

from .unit import EDLError, EDLRecoveredWarning
from .group import EDLGroup
from .dataset import EDLDataset, EDLDataFile, EDLDataPart
from .collection import EDLCollection

__all__ = [
    'ureg',
    'Q_',
    'EDLError',
    'EDLRecoveredWarning',
    'EDLGroup',
    'EDLCollection',
    'EDLDataset',
    'EDLDataFile',
    'EDLDataPart',
    'load',
]


# Pint default registry for unit conversions
ureg = pint.get_application_registry()
Q_ = ureg.Quantity


def load(path: str | os.PathLike[str]) -> EDLCollection | EDLGroup | EDLDataset:
    """
    Open an EDL unit via its filesystem path.

    This function will read an EDL unit on the filesystem and return
    an object representing it.
    Depending on the type of the EDL unit, the returned datatype may be
    a collection, group or dataset.

    Parameters
    ----------
    path
        The filesystem location of the EDL unit.

    Returns
    -------
    EDLCollection, EDLGroup, EDLDataset
        An EDL unit.
    """

    path = Path(path)
    mf_path = path / 'manifest.toml'
    if not mf_path.is_file():
        raise EDLError('The directory "{}" is no valid EDL unit.'.format(path))

    with open(mf_path, 'r', encoding='utf-8') as f:
        mf = toml.load(f)

    unit_type = mf.get('type')
    unit: EDLCollection | EDLGroup | EDLDataset
    if unit_type == 'collection':
        unit = EDLCollection()
    elif unit_type == 'group':
        unit = EDLGroup()
    elif unit_type == 'dataset':
        unit = EDLDataset()
    else:
        raise EDLError('EDL unit type "{}" is unknown, data can not be loaded.'.format(unit_type))

    unit.load(path, mf)
    return unit
