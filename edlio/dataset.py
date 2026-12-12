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
import typing as T
import functools
from pathlib import Path

from .unit import EDLUnit, EDLError
from .dataio import DATA_LOADERS, load_dataio_module


def _is_part_fname_valid(fname: str | os.PathLike[str]) -> bool:
    """Check that a data part name is a relative path that stays within its dataset directory."""
    norm_fname = Path(os.path.normpath(os.fspath(fname)))
    return bool(norm_fname.parts) and not norm_fname.anchor and norm_fname.parts[0] != '..'


@functools.total_ordering
class EDLDataPart:
    """Describes a part of a data block that has been split into multiple files."""

    index: int = -1
    fname: Path

    def __init__(self, fname: os.PathLike[str], index: int = -1):
        self.fname = Path(fname)
        self.index = index

    def __lt__(self, other: object) -> bool:
        if not isinstance(other, EDLDataPart):
            return NotImplemented
        return self.index < other.index

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, EDLDataPart):
            return False
        return self.index == other.index

    def __repr__(self) -> str:
        idx_str = '' if self.index < 0 else ', index=' + (str(self.index))
        return 'EDLDataPart(' + str(self.fname) + idx_str + ')'


class EDLDataFile:
    """A data file, associated with a dataset"""

    parts: list[EDLDataPart]

    def __init__(
        self,
        base_path: os.PathLike[str] | None,
        media_type: str | None = None,
        file_type: str | None = None,
        unit_attrs: dict[str, T.Any] | None = None,
        *,
        dataset: EDLDataset | None = None,
    ):
        if not unit_attrs:
            unit_attrs = {}

        self._base_path = Path(base_path) if base_path else None
        self._media_type = media_type
        self._file_type = file_type
        self._unit_attrs = unit_attrs
        # the dataset this data belongs to, if any
        self._dataset = dataset
        self._summary: str | None = None
        self.parts = []

    @property
    def data_type(self) -> tuple[str | None, str | None]:
        return (self._media_type, self._file_type)

    @property
    def base_path(self) -> Path | None:
        """Directory that the file parts are stored in, relative to which part names resolve."""
        return self._base_path

    @base_path.setter
    def base_path(self, path: os.PathLike[str] | None) -> None:
        self._base_path = Path(path) if path else None

    @property
    def media_type(self) -> str | None:
        """The media (MIME) type of this data."""
        return self._media_type

    @media_type.setter
    def media_type(self, mime: str | None) -> None:
        self._media_type = mime

    @property
    def file_type(self) -> str | None:
        """The filetype, in case no media type was available."""
        return self._file_type

    @file_type.setter
    def file_type(self, ftype: str | None) -> None:
        self._file_type = ftype

    @property
    def summary(self) -> str | None:
        """A human-readable summary of what this data is about."""
        return self._summary

    @summary.setter
    def summary(self, text: str | None) -> None:
        """Set the summary text for this data."""
        self._summary = text

    def __repr__(self) -> str:
        data_type = str(self._media_type if self._media_type else self._file_type)
        return (
            'EDLDataFile(type='
            + data_type
            + ', parts='
            + str(self.parts)
            + ', summary='
            + str(self.summary)
            + ')'
        )

    def part_paths(self) -> T.Iterator[os.PathLike[str]]:
        """
        Return a generator for the path of each file-part, in their correct
        sorting order.
        """
        if not self._base_path:
            raise RuntimeError('Base path for this data file is not set.')
        for part in self.parts:
            yield self._base_path.joinpath(part.fname)

    def new_part(
        self, fname: os.PathLike[str], index: int = -1, *, allow_exists: bool = False
    ) -> tuple[EDLDataPart, Path]:
        if not fname:
            raise ValueError('File name is not valid.')
        if not _is_part_fname_valid(fname):
            # we would not be able to load the dataset again
            raise ValueError(
                'File name "{}" is not valid: Data parts must be within the dataset '
                'directory.'.format(fname)
            )
        _, fext = os.path.splitext(str(fname))
        if fext and fext.startswith('.'):
            fext = fext[1:]
        if not self._file_type:
            self._file_type = fext
        elif self._file_type != fext:
            raise ValueError(
                'New part does not have the right extension for this data: {}'.format(
                    self._file_type
                )
            )

        if not self._base_path:
            raise RuntimeError('Can not add data part: Base path is not set.')

        for ep in self.parts:
            if ep.fname == Path(fname):
                if allow_exists:
                    return ep, self._base_path.joinpath(ep.fname)
                raise ValueError('A file part with name "{}" already exists.'.format(fname))
        part = EDLDataPart(fname, index)
        self.parts.append(part)
        return part, self._base_path.joinpath(part.fname)

    def read(
        self, aux_data_entries: T.Optional[T.Sequence[EDLDataFile]] = None, **kwargs: T.Any
    ) -> T.Any:
        """Read all data parts in this set.

        This returns a generator which reads all the individual data parts in this data file.
        The data reader may take auxiliary data into account, if :aux_data is passed.
        """
        if not aux_data_entries:
            aux_data_entries = []

        dclass = self.media_type if self.media_type else self.file_type
        if not dclass:
            raise EDLError(
                (
                    'This data file has no type association. EDL metadata was '
                    'probably invalid, or this file does not exist.'
                )
            )
        if dclass.startswith('video/'):
            dclass = 'video'
        elif dclass.startswith('text/csv'):
            dclass = 'csv'
        elif dclass == 'application/json':
            dclass = 'json'
        elif dclass == 'application/zstd':
            if self.file_type == 'json.zst':
                dclass = 'json'
        elif 'json' in dclass:
            dclass = 'json'

        if dclass not in DATA_LOADERS:
            raise EDLError('I do not know how to read data of type "{}".'.format(dclass))

        if dclass == 'json':
            # knowing the JSON schema in advance is very useful
            kwargs['json_schema'] = self._unit_attrs.get('json_schema')
        elif dclass in ('video', 'rhd'):
            # data of an interrupted recording may have incomplete timestamps, e.g. videos
            # may have a few more frames than timestamps
            recovered = self._dataset is not None and self._dataset.state == 'recovered'
            kwargs.setdefault('recovered', recovered)
        elif dclass == 'spikeglx':
            # needed to find the start time of the recording, which is stored in a sibling dataset
            kwargs.setdefault('dataset', self._dataset)

        load_data = load_dataio_module(dclass)
        return load_data(self.part_paths(), aux_data_entries, **kwargs)


class EDLDataset(EDLUnit):
    """
    An EDL Dataset
    """

    def __init__(self, name: str | None = None):
        """
        Create a new EDL dataset.

        If the dataset has no name and path set, it can not be saved
        to disk.

        Parameters
        ----------
        name
            Name of this dataset, or None
        """
        EDLUnit.__init__(self, name)
        self._data = EDLDataFile(None, unit_attrs=self.attributes, dataset=self)
        self._aux_data: list[EDLDataFile] = []

    @property
    def root_path(self) -> Path | None:
        return self._root_path

    @root_path.setter
    def root_path(self, path: os.PathLike[str]) -> None:
        old_path = self.path if (self._root_path and self._name) else None
        self._root_path = Path(path)
        self._update_data_base_paths(old_path)

    def change_name(self, new_name: str) -> None:
        old_path = self.path if (self._root_path and self._name) else None
        EDLUnit.change_name(self, new_name)
        self._update_data_base_paths(old_path)

    def _update_data_base_paths(self, old_path: Path | None) -> None:
        """Make our data files follow the dataset to its current location."""
        if not self._root_path or not self._name:
            return
        # Data files without a base path get one, so that parts can be added to a
        # freshly created dataset (e.g. via data.new_part()) once the dataset has
        # been given a location.
        for df in [self._data] + self._aux_data:
            # leave data alone that was deliberately placed somewhere else
            if df.base_path is None or df.base_path == old_path:
                df.base_path = self.path

    @property
    def data(self) -> EDLDataFile:
        return self._data

    @data.setter
    def data(self, df: EDLDataFile) -> None:
        self._data = df
        if df._dataset is None:
            df._dataset = self
        if self._root_path and self._name and df.base_path is None:
            df.base_path = self.path

    @property
    def aux_data(self) -> list[EDLDataFile]:
        return self._aux_data

    def add_aux_data(self, adf: EDLDataFile) -> None:
        if adf._dataset is None:
            adf._dataset = self
        if self._root_path and self._name and adf.base_path is None:
            adf.base_path = self.path
        self._aux_data.append(adf)

    def _parse_data_md(self, d: dict[str, T.Any]) -> EDLDataFile:
        df = EDLDataFile(
            self.path,
            d.get('media_type'),
            d.get('file_type'),
            unit_attrs=self.attributes,
            dataset=self,
        )
        df.summary = d.get('summary')
        for pi in d.get('parts', []):
            # parts may be in subdirectories, but must stay within the dataset directory
            fname = str(pi['fname'])
            if not _is_part_fname_valid(fname):
                raise EDLError(
                    'Data part "{}" of dataset "{}" is not within the dataset directory.'.format(
                        fname, self.path
                    )
                )
            df.parts.append(EDLDataPart(Path(fname), pi.get('index', -1)))
        if df.parts:
            df.parts.sort()
        return df

    def load(
        self, path: os.PathLike[str], mf: T.Optional[T.MutableMapping[str, T.Any]] = None
    ) -> None:
        """
        Load an EDL dataset from a path.

        Parameters
        ----------
        path
            Filesystem path of this dataset.
        mf
            Manifest file data as dictionary, if data from :path should not be used.
        """
        if not mf:
            mf = {}
        EDLUnit.load(self, path, mf)

        self._data = EDLDataFile(self.path, unit_attrs=self.attributes, dataset=self)
        self._aux_data = []
        if 'data' in mf:
            self._data = self._parse_data_md(mf['data'])
        if 'data_aux' in mf:
            daux_raw = mf['data_aux']
            if isinstance(daux_raw, dict):
                self._aux_data.append(self._parse_data_md(daux_raw))
            else:
                for adf_raw in daux_raw:
                    self._aux_data.append(self._parse_data_md(adf_raw))

    def _serialize_data_md(self, df: EDLDataFile) -> dict[str, T.Any]:
        d: dict[str, T.Any] = {}
        if not df.parts:
            return {}
        if df.file_type:
            d['file_type'] = df.file_type
        if df.media_type:
            d['media_type'] = df.media_type
        if df.summary:
            d['summary'] = df.summary
        d['parts'] = []
        for part in df.parts:
            if not _is_part_fname_valid(part.fname):
                raise EDLError(
                    'Data part "{}" of dataset "{}" is not within the dataset directory.'.format(
                        part.fname, self.path
                    )
                )
            # subdirectories are always separated by a slash, no matter where we run
            pd: dict[str, T.Any] = {'fname': Path(part.fname).as_posix()}
            if part.index >= 0:
                pd['index'] = part.index
            d['parts'].append(pd)
        return d

    def save(self) -> None:
        """Save dataset changes to their current location on disk."""
        if not self.path:
            raise ValueError('No path set for EDL group "{}"'.format(self.name))
        self.path.mkdir(parents=True, exist_ok=True)

        mf = self._make_manifest_dict()
        mf['data'] = self._serialize_data_md(self._data)
        if self._aux_data:
            adf_list = []
            for adf in self._aux_data:
                adf_list.append(self._serialize_data_md(adf))
            mf['data_aux'] = adf_list

        self._save_metadata(mf, self.attributes)

    def read_data(self, **kwargs: T.Any) -> T.Any:
        """Read data from this dataset.

        Returns a generator to read data from this dataset by individual chunks, taking
        auxiliary data into account.
        """
        if not self._data:
            return None
        return self._data.read(self._aux_data, **kwargs)

    def read_aux_data(self, key: str | None = None, **kwargs: T.Any) -> T.Any | None:
        """
        Read auxiliary data from this dataset.

        Parameters
        ----------
        key
            Identifier key for the auxiliary dataset to load.
            Will look for a substring match in file_type/media_type
            properties of the data first, then look for a summary text match
            to determine which data was requested. If not set, the first dataset
            is loaded.
        kwargs
            Additional keyword arguments forwarded to the data loader
            (e.g. ``as_dataframe`` for CSV/JSON aux data).
        Returns
        -------
        The data, or None in case no aux-data or aux-data entry was found.
        """
        if not self._aux_data:
            return None
        if not key:
            return self._aux_data[0].read(**kwargs)
        for adf in self._aux_data:
            if (adf.file_type and key in adf.file_type) or (
                adf.media_type and key in adf.media_type
            ):
                return adf.read(**kwargs)
        for adf in self._aux_data:
            if adf.summary and key in adf.summary:
                return adf.read(**kwargs)
        return None
