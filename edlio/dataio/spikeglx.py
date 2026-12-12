# -*- coding: utf-8 -*-
#
# Copyright (C) 2026 Matthias Klumpp <matthias@tenstral.net>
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

"""Read SpikeGLX recordings that were added to an EDL collection.

The data of a SpikeGLX run is stored unchanged in its original directory layout,
every data part of the dataset is one SpikeGLX run directory (e.g. one per gate).
Data is read using `Neo <https://neuralensemble.org/neo/>`_.

Time alignment
--------------

SpikeGLX counts samples in its own time base, and so far we can not synchronize it properly
with the Syntalos master clock: The sample counts which the Syntalos "SpikeGLX Remote" module
polls over the network are far too inaccurate for that, so neither its time-sync files nor
its sample-count reference points are used here.

What we do know is when the recording was started: The Syntalos module sends the command to
enable recording to SpikeGLX and waits for its acknowledgement, and stores the master-clock
time of that as ``record_start_master_time_us`` in its dataset (taken halfway between sending
the command and receiving the reply). That dataset is named in the ``remote_ctl_dataset``
attribute of the SpikeGLX dataset, and lives next to it in the same group.

We assume that the first sample which SpikeGLX saved was acquired at that time, and compute a
constant offset from SpikeGLX time to master time for each stream from it::

    offset = record_start_master_time_us / 1e6 - t_first_sample_spikeglx
    t_master = t_spikeglx + offset

The first sample is the one of the first run directory (the first gate), all later ones use the
same offset. If Syntalos started the SpikeGLX run, the data must start with its first gate and
trigger (``g0_t0``). If SpikeGLX was already running and Syntalos only opened a gate of that run
("gate-only" run control), the data must start with that gate (``last_gate_index`` of the
remote-control dataset) and its first trigger. Otherwise the start of the recording is missing
and no offset is computed at all.

This is a **rough** alignment of the start of the data, and nothing more. SpikeGLX does not start
writing at the instant it acknowledges the command (and with a trigger mode other than "immediate"
it may start a lot later), the command travels over the network, and clock drift between SpikeGLX and
Syntalos is not corrected at all, so the error grows over the course of a recording.
Relative timing within the SpikeGLX data is not affected by any of this.
For precise alignment, record a shared hardware signal (e.g. the SpikeGLX sync wave)
in both systems and use its edges.

Note that Neo reports the times of digital events in ``nidq`` data relative to the start of
their file, not in SpikeGLX time. To get them in master time, add the master-time start of the
``nidq`` stream (see :meth:`EDLSpikeGLXReader.get_approx_master_t_start`), not just the offset.
"""

from __future__ import annotations

import math
import typing as T
import warnings
from pathlib import Path

import pint
import numpy as np

try:
    from neo.io import SpikeGLXIO
except ImportError as e:
    raise ImportError(
        'Unable to find the neo module. Can not read SpikeGLX electrophysiology data. {}'.format(
            str(e)
        )
    ) from e

from .. import ureg
from ..unit import EDLError, EDLRecoveredWarning
from ..group import EDLGroup
from ..utils import warn_user
from ..dataset import EDLDataset, EDLDataFile

__all__ = ['EDLSpikeGLXReader', 'load_data']


# pylint: disable=abstract-method
class EDLSpikeGLXReader(SpikeGLXIO):
    """Reader for one SpikeGLX run directory.

    This is the same as SpikeGLXIO from Neo, and all times returned by Neo itself are
    in SpikeGLX time. In addition, it knows the offset of each stream to the Syntalos
    master clock (if the start time of the recording was found), and provides methods
    to get times relative to the master clock. These times are only roughly aligned at
    the start of the recording, see the module documentation on how (in)accurate they are.

    All times are Pint quantities in seconds.
    """

    def __init__(
        self, dirname: str | Path, approx_master_time_offsets: T.Mapping[str, float] | None = None
    ):
        SpikeGLXIO.__init__(self, str(dirname))
        self._time_offsets: dict[str, pint.Quantity[float]] = {}
        self._set_approx_master_time_offsets(approx_master_time_offsets or {})

    def _set_approx_master_time_offsets(self, offsets: T.Mapping[str, float]) -> None:
        stream_names = {str(n) for n in self.header['signal_streams']['name']}
        self._time_offsets = {
            name: float(offset) * ureg.sec
            for name, offset in offsets.items()
            if name in stream_names
        }

    @property
    def has_master_start_time(self) -> bool:
        """True if times of at least one stream can be given in master time."""
        return bool(self._time_offsets)

    @property
    def approx_master_time_offsets(self) -> dict[str, pint.Quantity[float]]:
        """Offsets from SpikeGLX time to Syntalos master time, by stream name."""
        return dict(self._time_offsets)

    def _stream_index(self, stream: int | str) -> int:
        names = list(self.header['signal_streams']['name'])
        if isinstance(stream, str):
            if stream not in names:
                raise ValueError(
                    'SpikeGLX stream "{}" not found (available: {})'.format(
                        stream, ', '.join(names)
                    )
                )
            return names.index(stream)

        stream_index = int(stream)
        if not 0 <= stream_index < len(names):
            raise ValueError(
                'SpikeGLX stream index {} is out of range (there are {} streams)'.format(
                    stream_index, len(names)
                )
            )
        return stream_index

    def get_approx_master_time_offset(self, stream: int | str) -> pint.Quantity[float] | None:
        """Get the offset from SpikeGLX time to master time for a stream.

        Parameters
        ----------
        stream
            Index or name of the Neo signal stream (e.g. ``imec0.ap``).

        Returns
        -------
        The offset, or None if the start time of this stream in master time is not known.
        """
        name = str(self.header['signal_streams']['name'][self._stream_index(stream)])
        return self._time_offsets.get(name)

    def get_approx_master_t_start(
        self, stream: int | str, seg_index: int = 0
    ) -> pint.Quantity[float] | None:
        """Get the start time of a stream in a segment, in master time.

        This is a rough estimate, see the module documentation.
        Returns None if this stream can not be aligned to the master clock.
        """
        stream_index = self._stream_index(stream)
        offset = self.get_approx_master_time_offset(stream_index)
        if offset is None:
            return None
        return self.get_signal_t_start(0, seg_index, stream_index) * ureg.sec + offset

    def get_approx_master_times(
        self,
        stream: int | str,
        seg_index: int = 0,
        i_start: int | None = None,
        i_stop: int | None = None,
    ) -> pint.Quantity[np.ndarray] | None:
        """Get master-clock times for a range of samples of a stream.

        The range works just like for Neo's ``get_analogsignal_chunk()``.
        The times are a rough estimate, see the module documentation.
        Returns None if this stream can not be aligned to the master clock.
        """
        stream_index = self._stream_index(stream)
        t_start = self.get_approx_master_t_start(stream_index, seg_index)
        if t_start is None:
            return None
        size = self.get_signal_size(0, seg_index, stream_index)
        i_start = 0 if i_start is None else max(0, i_start)
        i_stop = size if i_stop is None else min(size, i_stop)
        rate = self.get_signal_sampling_rate(stream_index)
        offsets = np.arange(i_start, max(i_start, i_stop), dtype=np.float64) / rate
        return t_start + offsets * ureg.sec


def _find_remote_ctl_dataset(dataset: EDLDataset | None) -> EDLDataset | None:
    """Find the dataset of the Syntalos module that controlled the SpikeGLX recording."""
    if dataset is None:
        warn_user(
            'No EDL dataset given for SpikeGLX data, start times are not aligned to the master clock.',
        )
        return None

    ctl_name = str(dataset.attributes.get('remote_ctl_dataset', ''))
    if not ctl_name:
        warn_user(
            'SpikeGLX dataset "{}" has no "remote_ctl_dataset" attribute, times are not aligned '
            'to the master clock.'.format(dataset.name),
        )
        return None
    # the name is that of a sibling directory, so it must not point anywhere else
    if ctl_name in ('.', '..') or '/' in ctl_name or '\\' in ctl_name:
        warn_user(
            'SpikeGLX dataset "{}" names an invalid remote-control dataset "{}", start times are not '
            'aligned to the master clock.'.format(dataset.name, ctl_name),
        )
        return None

    ctl_dset = None
    if isinstance(dataset.parent, EDLGroup):
        ctl_dset = dataset.parent.dataset_by_name(ctl_name)
    if ctl_dset is None and dataset.root_path is not None:
        # the dataset may have been loaded on its own, without its group
        ctl_path = dataset.root_path / ctl_name
        if not (ctl_path / 'manifest.toml').is_file():
            # we may have been loaded via a symbolic link, its siblings are next to the real directory
            ctl_path = dataset.path.resolve().parent / ctl_name
        if (ctl_path / 'manifest.toml').is_file():
            ctl_dset = EDLDataset()
            try:
                with warnings.catch_warnings():
                    # we only want its attributes, so nobody needs to know that it was recovered
                    warnings.simplefilter('ignore', EDLRecoveredWarning)
                    ctl_dset.load(ctl_path)
            except (EDLError, OSError, ValueError, KeyError) as e:
                # the SpikeGLX data itself is fine, we only lose its start time
                warn_user(
                    'Unable to load remote-control dataset "{}" of SpikeGLX dataset "{}", start '
                    'times are not aligned to the master clock: {}'.format(
                        ctl_name, dataset.name, str(e)
                    ),
                )
                return None
    if ctl_dset is None:
        warn_user(
            'Remote-control dataset "{}" of SpikeGLX dataset "{}" was not found, start times are not '
            'aligned to the master clock.'.format(ctl_name, dataset.name),
        )
    return ctl_dset


def _record_start_time(ctl_dset: EDLDataset | None) -> float | None:
    """Get the master-clock time (in seconds) at which the SpikeGLX recording was started."""
    if ctl_dset is None:
        return None

    # NOTE: We must not use the sample-count reference points or the time-sync files of this
    # dataset for anything, the polled sample counts are not accurate enough.
    start_us = ctl_dset.attributes.get('record_start_master_time_us')
    if isinstance(start_us, bool) or not isinstance(start_us, (int, float)):
        # the module did not start the recording itself (e.g. it was only monitoring SpikeGLX)
        warn_user(
            'Remote-control dataset "{}" has no "record_start_master_time_us" attribute, times of '
            'the SpikeGLX data are not aligned to the master clock.'.format(ctl_dset.name),
        )
        return None

    try:
        start_sec = float(start_us) / 1e6
    except OverflowError:
        # integers in TOML can be larger than any float
        start_sec = math.inf
    if not math.isfinite(start_sec) or start_sec < 0:
        # the master clock starts at zero, so this can not be a time on it
        warn_user(
            'Remote-control dataset "{}" has an invalid "record_start_master_time_us" '
            'attribute, times of the SpikeGLX data are not aligned to the master '
            'clock.'.format(ctl_dset.name),
        )
        return None
    return start_sec


def _approx_master_time_offsets(reader: SpikeGLXIO, record_start: float) -> dict[str, float]:
    """Compute the SpikeGLX to master-time offsets (in seconds) of all streams.

    We assume that the first sample of each stream in this reader was acquired
    when the recording was started.
    """
    offsets = {}
    for stream_index, stream_name in enumerate(reader.header['signal_streams']['name']):
        offsets[str(stream_name)] = record_start - float(
            reader.get_signal_t_start(0, 0, stream_index)
        )
    return offsets


def _expected_first_gate(ctl_dset: EDLDataset) -> int | None:
    """Get the index of the gate that the data of the recording starts with.

    None means that the gate is not known.
    """
    if ctl_dset.attributes.get('run_control') != 'gate-only':
        # Syntalos started the SpikeGLX run, so the recording starts with its first gate
        return 0

    # SpikeGLX was already running, and Syntalos only opened one gate of that run
    gate = ctl_dset.attributes.get('last_gate_index')
    if isinstance(gate, bool) or not isinstance(gate, int) or gate < 0:
        return None
    return gate


def _first_gate_and_trigger(reader: SpikeGLXIO) -> tuple[int | None, int | None]:
    """Get the gate and trigger index of the first segment in a run directory.

    An index is None if it is not known, e.g. because the files were renamed
    or concatenated.
    """
    gates = set()
    triggers = set()
    for (seg_index, _), info in reader.signals_info_dict.items():
        if seg_index != 0:
            continue
        gates.add(info.get('gate_num'))
        triggers.add(info.get('trigger_num'))

    gate = min((g for g in gates if isinstance(g, int)), default=None)
    trigger = min((t for t in triggers if isinstance(t, int)), default=None)
    return gate, trigger


def load_data(
    part_paths: T.Iterable[Path],
    aux_data_entries: T.Sequence[EDLDataFile],
    dataset: EDLDataset | None = None,
    align_start: bool = True,
) -> T.Iterator[EDLSpikeGLXReader]:
    """Entry point for automatic dataset loading.

    This function is used internally to load SpikeGLX data, one reader for
    each run directory. Only the start of the data is roughly aligned to the
    master clock, see the module documentation for details.

    Parameters
    ----------
    part_paths
        Paths of the SpikeGLX run directories.
    aux_data_entries
        Auxiliary data of the dataset (unused).
    dataset
        The dataset the data belongs to, needed to find the start time of the recording.
        This is set automatically when reading data via the dataset.
    align_start
        Roughly align the start of the data to the Syntalos master clock.
    """
    record_start: float | None = None
    expected_gate: int | None = 0
    if align_start:
        ctl_dset = _find_remote_ctl_dataset(dataset)
        record_start = _record_start_time(ctl_dset)
        if ctl_dset is not None:
            expected_gate = _expected_first_gate(ctl_dset)

    offsets: dict[str, float] | None = None
    for path in part_paths:
        reader = EDLSpikeGLXReader(path, offsets)
        if record_start is not None and offsets is None:
            gate, trigger = _first_gate_and_trigger(reader)
            gate_valid = gate is None or expected_gate is None or gate == expected_gate
            if not gate_valid or trigger not in (None, 0):
                # The recording was started with the very first file that was written. If that
                # one is missing, we would place data at the start that was acquired much later.
                # This should not happen for runs that Syntalos controlled.
                warn_user(
                    'SpikeGLX data in "{}" starts with gate {} and trigger {} instead of {}. '
                    'The data from the start of the recording is missing, start times are not '
                    'aligned to the master clock.'.format(
                        Path(path).name,
                        '?' if gate is None else gate,
                        '?' if trigger is None else trigger,
                        (
                            'the first trigger'
                            if expected_gate is None
                            else 'gate {} and trigger 0'.format(expected_gate)
                        ),
                    ),
                )
                record_start = None
            else:
                # the recording started with the first run directory, all later ones
                # continue in the same SpikeGLX time base
                offsets = _approx_master_time_offsets(reader, record_start)
                reader._set_approx_master_time_offsets(offsets)  # pylint: disable=protected-access
        yield reader
