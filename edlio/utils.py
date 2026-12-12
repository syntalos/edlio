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

import os
import random
import string
import typing as T
import warnings
import collections

_T = T.TypeVar('_T')

# directory of this package, to find out which code is ours
_PACKAGE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), '')


def warn_user(message: str, category: type[Warning] = UserWarning) -> None:
    """
    Emit a warning that is attributed to the code which called into edlio.

    A fixed stack level can not do this, as the same warning is reached through
    call chains of different depth (nested units, data loaders, generators).

    Parameters
    ----------
    message
        The warning message.
    category
        The category of the warning.
    """
    warnings.warn(message, category, skip_file_prefixes=(_PACKAGE_DIR,))


def sanitize_name(name: str | None) -> str | None:
    """
    Sanitize a string for use as an EDL unit name,
    by stripping or replacing invalid characters.

    Parameters
    ----------
    name
        A string to sanitize.

    Returns
    -------
    str
        The sanitized name.
    """
    if not name:
        return None
    s = ''.join(filter(lambda x: x in string.printable, name))
    s = s.replace('/', '_').replace('\\', '_').replace(':', '')
    # TODO: Replace Windows' reserved names
    if not s:
        s = ''.join(random.choices(string.ascii_uppercase + string.digits, k=4))
    return s


@T.overload
def listify(item: list[_T]) -> list[_T]: ...


@T.overload
def listify(item: _T) -> list[_T]: ...


def listify(item: T.Any) -> list[T.Any]:
    """
    Return a list of :item, unless :item already is a list.
    """
    if not item:
        return []
    if type(item) is list:
        return item
    # strings/bytes are Sequences, but should be treated as single scalar items
    if isinstance(item, (str, bytes)):
        return [item]
    if isinstance(item, collections.abc.Sequence):
        return list(item)
    return [item]
