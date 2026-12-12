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

from __future__ import annotations

import os
import uuid
import typing as T
import warnings
from pathlib import Path
from datetime import datetime

import tomlkit as toml

from .utils import listify, sanitize_name

# version of the EDL specification
EDL_FORMAT_VERSION: str = '1'

# completion state of an EDL unit:
#  complete  - all data was written and the metadata was finalized (no state key in the manifest)
#  recording - provisional metadata, written while data was still being recorded
#  recovered - the recording was interrupted, and its metadata was completed afterwards
EDLUnitState = T.Literal['complete', 'recording', 'recovered']
EDL_UNIT_STATES: tuple[str, ...] = T.get_args(EDLUnitState)


def make_collection_uuid() -> uuid.UUID:
    """Create an UUID for use in an EDL collection."""
    f = getattr(uuid, 'uuid7', None)
    if f is not None:
        return f()
    return uuid.uuid4()


class EDLError(Exception):
    """Exception raised for errors in the input.

    Attributes:
        message -- explanation of the error
    """

    def __init__(self, message: str):
        self.message = message
        super(EDLError, self).__init__(self.message)


class EDLRecoveredWarning(UserWarning):
    """Warning emitted when loading data that was recovered from an interrupted recording."""


class EDLUnit:
    """
    Generic base class for all EDL unit types.
    """

    def __init__(self, name: str | None = None):
        self._parent: EDLUnit | None = None
        self._name = sanitize_name(name)
        self._collection_id = make_collection_uuid()
        self._root_path: Path | None = None
        self._authors: list[T.Any] = []
        self._attrs: dict[str, T.Any] = {}
        self._format_version = EDL_FORMAT_VERSION
        self._generator_id: str | None = None
        self._unit_type = self._type_as_unittype()
        self._time_created = datetime.now().replace(microsecond=0)
        self._state: EDLUnitState = 'complete'

    @property
    def parent(self) -> EDLUnit | None:
        return self._parent

    @property
    def name(self) -> str | None:
        return self._name

    @property
    def unit_type(self) -> str:
        return self._unit_type

    @property
    def time_created(self) -> datetime:
        return self._time_created

    @time_created.setter
    def time_created(self, v: datetime) -> None:
        self._time_created = v

    @property
    def collection_id(self) -> uuid.UUID:
        return self._collection_id

    @collection_id.setter
    def collection_id(self, v: uuid.UUID) -> None:
        self._collection_id = v

    @property
    def state(self) -> EDLUnitState:
        """Completion state of this unit.

        This is ``complete`` for regular data, ``recording`` for provisional metadata
        of a recording that never finished, and ``recovered`` if the recording was
        interrupted and its metadata was completed afterwards (e.g. by Syntalos' EDL Doctor).

        Units in ``recording`` state can not be loaded, so this state can not be set either.
        """
        return self._state

    @state.setter
    def state(self, v: EDLUnitState) -> None:
        if v not in EDL_UNIT_STATES:
            raise ValueError('Invalid EDL unit state: {}'.format(v))
        if v == 'recording':
            # we never load units in this state, so we would not be able to open
            # the unit again after saving it
            raise ValueError(
                'Can not set EDL unit state to "recording": This state is only used by the '
                'recording software for provisional metadata.'
            )
        self._state = v

    @property
    def path(self) -> Path:
        if not self._root_path or not self._name:
            raise RuntimeError('Path of this unit was empty.')
        return self._root_path / self._name

    @property
    def root_path(self) -> Path | None:
        return self._root_path

    @root_path.setter
    def root_path(self, path: os.PathLike[str]) -> None:
        self._root_path = Path(path)

    @property
    def authors(self) -> list[T.Any]:
        return self._authors

    @property
    def attributes(self) -> dict:
        return self._attrs

    @attributes.setter
    def attributes(self, v: dict[str, T.Any]) -> None:
        self._attrs = v

    def change_name(self, new_name: str) -> None:
        old_name = self.name
        # An in-memory unit may not have a path yet (no root_path/name set);
        # in that case there is no directory to rename, we just update the name.
        old_dir_path = self.path if (self._root_path and self._name) else None

        # set new name, but sanitize it to be portable across many filesystems
        self._name = sanitize_name(new_name)

        if old_dir_path and old_dir_path.exists():
            try:
                if not self.path:
                    raise RuntimeError('New path was empty.')
                old_dir_path.rename(self.path)
            except Exception as e:
                self._name = old_name
                raise ValueError('Unable to set new unit name: {}'.format(str(e))) from e

    def load(self, path: os.PathLike[str], mf: T.MutableMapping[str, T.Any] | None = None) -> None:
        """
        Load an EDL unit from a path or path/data combination.

        Parameters
        ----------
        path
            Filesystem path of this dataset.
        mf
            Manifest file data as dictionary, if data from :path should not be used.
        """
        path = Path(path)
        if not path.is_dir():
            raise EDLError(
                (
                    'Can not load unit from path "{}": Does not specify an ' 'existing directory'
                ).format(path)
            )
        if not mf:
            mf = {}

        if path.name in ('', '.', '..'):
            # paths like "." have no usable last component to name the unit after
            path = path.resolve()
        # Keep the name we were asked for, even if it is a symbolic link to a directory
        # with a different name. We must not resolve the link itself, as the unit
        # would then no longer be found below its root path.
        self._name = path.name
        self._root_path = path.parent.resolve()

        self._attrs = {}
        if not mf:
            with open(self.path / 'manifest.toml', 'r', encoding='utf-8') as f:
                mf = toml.load(f)

        self._format_version = str(mf.get('format_version', 'unknown'))
        if self._format_version != EDL_FORMAT_VERSION:
            self._root_path = None
            self._name = None
            raise EDLError(
                (
                    'Can not load unit: Format version is unsupported '
                    '(was \'{}\', expected \'{}\').'
                ).format(self._format_version, EDL_FORMAT_VERSION)
            )

        unit_type = mf.get('type')
        if unit_type != self._unit_type:
            self._root_path = None
            self._name = None
            msg = 'EDL Unit type of "{}" can not be loaded by this "{}" object.'.format(
                unit_type, self._unit_type
            )
            raise EDLError(msg)

        # a missing state key means the unit is complete
        state = str(mf.get('state', '')) or 'complete'
        if state not in EDL_UNIT_STATES:
            unit_path = self.path
            self._root_path = None
            self._name = None
            raise EDLError('EDL unit "{}" has unknown state "{}".'.format(unit_path, state))
        if state == 'recording':
            unit_path = self.path
            self._root_path = None
            self._name = None
            raise EDLError(
                (
                    'Can not load EDL unit "{}": The recording was interrupted and never finished '
                    '(maybe something crashed or lost power?). You may be able to repair it with '
                    'EDL Doctor (part of Syntalos) before loading it.'
                ).format(unit_path)
            )
        self._state = T.cast(EDLUnitState, state)
        if self._state == 'recovered' and not self._has_recovered_ancestor():
            # warn only once for a whole tree of recovered units
            warnings.warn(
                (
                    'EDL unit "{}" was recovered from an interrupted recording. '
                    'Its data may end earlier than expected.'
                ).format(self.path),
                EDLRecoveredWarning,
                stacklevel=2,
            )

        if (self.path / 'attributes.toml').is_file():
            with open(self.path / 'attributes.toml', 'r', encoding='utf-8') as f:
                self._attrs = toml.load(f)

        raw_time_created = mf['time_created']
        if raw_time_created:
            self._time_created = datetime.fromisoformat(str(raw_time_created))
        if 'collection_id' in mf:
            self._collection_id = uuid.UUID(str(mf['collection_id']))
        if 'generator' in mf:
            self._generator_id = str(mf['generator'])
        if 'authors' in mf:
            self._authors = listify(mf['authors'])

    def _has_recovered_ancestor(self) -> bool:
        parent = self._parent
        while parent is not None:
            if parent.state == 'recovered':
                return True
            parent = parent.parent
        return False

    def _type_as_unittype(self) -> str:
        from .group import EDLGroup
        from .dataset import EDLDataset
        from .collection import EDLCollection

        if isinstance(self, EDLCollection):
            return 'collection'
        if isinstance(self, EDLGroup):
            return 'group'
        if isinstance(self, EDLDataset):
            return 'dataset'
        raise NotImplementedError('An abstract EDL object does not have a defined type.')

    def _make_manifest_dict(self) -> dict[str, T.Any]:
        if not self._time_created:
            # set default creation time, with second-resolution (milliseconds are stripped)
            self._time_created = datetime.now().replace(microsecond=0)

        doc: dict[str, T.Any] = {}
        doc['format_version'] = self._format_version
        doc['type'] = self._type_as_unittype()

        if self.collection_id:
            doc['collection_id'] = str(self.collection_id)

        doc['time_created'] = self._time_created

        if self._state != 'complete':
            doc['state'] = self._state

        if self._generator_id:
            doc['generator'] = self._generator_id

        if self._authors:
            doc['authors'] = self._authors

        return doc

    def _save_metadata(self, manifest: dict[str, T.Any], attributes: dict[str, T.Any]) -> None:
        if not self.path:
            raise EDLError('No path is set for this EDL unit')
        self.path.mkdir(parents=True, exist_ok=True)

        with open(self.path / 'manifest.toml', 'w', encoding='utf-8') as f:
            toml.dump(manifest, f)

        if attributes:
            with open(self.path / 'attributes.toml', 'w', encoding='utf-8') as f:
                toml.dump(attributes, f)

    def save(self) -> None:
        raise NotImplementedError('Subclasses need to implement save().')
