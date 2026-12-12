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
import logging as log
from pathlib import Path

import pint
import numpy as np

try:
    from neo.rawio import IntanRawIO
    from neo.io.basefromrawio import BaseFromRaw
except ImportError as e:
    raise ImportError(
        'Unable to find the neo module. Can not read Intan electrophysiology data. {}'.format(
            str(e)
        )
    ) from e

from .. import ureg
from ..unit import EDLRecoveredWarning
from ..utils import warn_user
from ..dataset import EDLDataFile
from .tsyncfile import TSyncFileMode


# pylint: disable=abstract-method
class SyncIntanReader(IntanRawIO, BaseFromRaw):
    """Reader for Intan electrophysiology data.

    This class is the same as IntanIO from NEO, but additionally also provides
    synchronized timestamps in its :meth:`sync_times` property.
    """

    _prefered_signal_group_mode = 'group-by-same-units'

    def __init__(self, intan_filename: os.PathLike[str]):
        IntanRawIO.__init__(self, filename=intan_filename)
        BaseFromRaw.__init__(self, intan_filename)
        self._sync_ts = None
        self._nosync_ts = None
        self._timestamp_len = 0
        self._digin_channels: np.ndarray | None = None

    def _parse_header(self) -> None:
        IntanRawIO._parse_header(self)

    @property
    def has_adjusted_times(self) -> bool:
        """Returns True if we have synchronized or otherwise adjusted time data."""
        return self._sync_ts is not None

    @property
    def sync_times(self) -> T.Any:
        """Synchronized timestamps vector"""
        return self._sync_ts

    @property
    def digin_channels_raw(self) -> np.ndarray:
        """Obtain the raw data of digital input channels"""
        if self._digin_channels is not None:
            return self._digin_channels

        digin_raw = None
        dig_fields = ('DIGITAL-IN', 'USB board digital input channel')
        for field in dig_fields:
            if field in self._raw_data.dtype.names:  # pylint: disable=no-member
                digin_raw = self._raw_data[field].flatten()
                break
        if digin_raw is None:
            raise ValueError(
                'Unable to find board digital input channel data! (Available fields: {})'.format(
                    self._raw_data.dtype.names  # pylint: disable=no-member
                )
            )

        if digin_raw.size > 0:
            # FIXME: We just assume 16 digital channels. This code should actually go into NEO
            # in a better form, instead of being hacked in here
            digin_chan_n = 16
            self._digin_channels = np.zeros((digin_chan_n, digin_raw.size), dtype=bool)
            for i in range(0, digin_chan_n):
                self._digin_channels[i, :] = np.not_equal(np.bitwise_and(digin_raw, (1 << i)), 0)
        else:
            # empty dummy value, so we don't try to load this again
            self._digin_channels = np.zeros((0, 0), dtype=bool)

        return self._digin_channels


def _make_nosync_tsvec(
    data_len: int, sample_rate: pint.Quantity[int], init_offset: pint.Quantity[int]
) -> pint.Quantity[np.ndarray]:
    """Create time vector taking only the start time into account."""
    tv = np.arange(0, data_len).astype(np.float64) * ureg.dimensionless
    tv = (tv / sample_rate).to(ureg.msec) - init_offset.to(ureg.msec)

    return tv


def _make_synced_tsvec(
    data_len: int,
    sample_rate: pint.Quantity[int],
    idx_intan: np.ndarray,
    sync_map: pint.Quantity[np.ndarray],
) -> pint.Quantity[np.ndarray]:
    """Create time vector, synchronizing all timepoints.

    Syntalos monitors the timestamps coming from the external device and compares them to a
    prediction about what the actual timestamp based on its master clock should be.
    If the device timestamp is too large or to small compared to the prediction,
    Syntalos writes down the timepoint on its master clock next to the timestamp of the external
    device.
    Then it resets the prediction again based on the newly corrected time.

    To get continuous synchronized timestamps from the data provided by Syntalos, we just do a
    linear interpolation from one time point to the next.
    To do this quickly, we calculate the sampling index (based on the device time and device
    sampling rate) of each timepoint in :sync_map and move from one to the other.

    This works very well with accurate timing devices like Intan's RHD2000, CED, etc.
    It has *not* been tested with every device running its own clock.

    This specific function is written only for use with Intan (as it makes certain assumptions
    about the structure of the data).
    """

    sync_len = sync_map.shape[0]
    if sync_len <= 2:
        # nothing to synchronize (we just have the initial offset and the end point),
        # just return the shifted vector
        log.debug(
            'Intan time sync map was too short for synchronization, '
            'returning timeshifted timestamp vector.'
        )
        init_offset = sync_map[0][0] - sync_map[0][1]
        return _make_nosync_tsvec(data_len, sample_rate, init_offset)

    tv_adj = np.zeros((data_len,), dtype=np.float64) * ureg.msec
    for i in range(sync_len - 1):
        # beginning of the 'frame' in master clock time
        m_start = sync_map[i, 1].to(ureg.msec)
        # end of the 'frame' in master clock time
        m_end = sync_map[i + 1, 1].to(ureg.msec)

        # beginning of the 'frame' in Intan sample indices
        d_start = idx_intan[i]
        # end of the 'frame' in Intan sample indices
        d_end = idx_intan[i + 1] + 1
        if d_end > data_len:
            log.error(
                'Intan sync index is bigger than the amount of recorded data ({} > {}). '
                'This means data may be missing or the time-sync files does not belong '
                'to this dataset'.format(d_end, data_len)
            )
            # keep the times of the samples we have where they are, and abort as there is
            # nothing we can do anymore
            slope = (m_end - m_start) / (d_end - d_start - 1)
            tv_adj[d_start:data_len] = m_start + np.arange(data_len - d_start) * slope
            break

        # linear interpolation between the beginning time point and the end time point
        # from the beginning sample index up to the end sample index
        tv_adj[d_start:d_end] = np.linspace(m_start, m_end, d_end - d_start)

        # last timepoint: just use the same slope and extrapolate to the end
        if i == (sync_len - 2):
            slope_part = (m_end - m_start) / (d_end - d_start)
            values_part = (np.arange(d_end, data_len) - d_end) * slope_part
            tv_adj[d_end : data_len + 1] = values_part + tv_adj[d_end - 1]
            break

    return tv_adj


def load_data(
    part_paths: T.Iterable[Path],
    aux_data_entries: T.Sequence[EDLDataFile],
    do_timesync: bool = True,
    include_nosync_time: bool = False,
    recovered: bool = False,
) -> T.Iterator[SyncIntanReader]:
    """Entry point for automatic dataset loading.

    This function is used internally to load Intan RHD signals data
    and apply time synchronization.

    Parameters
    ----------
    part_paths
        Paths of the RHD files, in order.
    aux_data_entries
        Auxiliary data of the dataset, used to find the time-sync information.
    do_timesync
        Correct the timestamps using all sync points. If disabled, the times are
        only shifted by the initial offset to the master clock.
    include_nosync_time
        Also create a time vector that is only shifted by the initial offset.
    recovered
        The data was recovered from an interrupted recording, which may have ended
        before the first sync point was written. If set, an empty time-sync file gives
        a warning and the data is loaded without adjusted times, instead of raising
        an error. This is set automatically for datasets with ``state = "recovered"``.

    Without any time-sync information, the readers have no adjusted times at all.
    """

    start_offset = 0 * ureg.usec
    sync_map = np.empty([0, 2]) * ureg.usec

    aux_data: EDLDataFile | None = None
    for adf in aux_data_entries:
        if (adf.file_type and 'tsync' in adf.file_type) or (
            adf.media_type and 'tsync' in adf.media_type
        ):
            aux_data = adf
            break

    if aux_data:
        sync_parts = []
        for tsf in aux_data.read():
            if tsf.sync_mode != TSyncFileMode.SYNCPOINTS:
                raise ValueError(
                    'Can not synchronize RHD signal timestamps using a tsync file '
                    'that is not in \'syncpoints\' mode.'
                )
            if tsf.time_units != (ureg.usec, ureg.usec):
                raise ValueError(
                    'For RHD signal synchronization, both timestamp units in tsync '
                    'file must be microseconds. Found: {}'.format(tsf.time_units)
                )
            sync_parts.append(tsf.times)
        if len(sync_parts) > 1:
            log.warning(
                'More than one tsync file found for Intan data '
                '- this is unusual and not a well-tested scenario.'
            )
        if sync_parts:
            sync_map = np.vstack(sync_parts) * ureg.usec

        if sync_map.shape[0] == 0:
            if not recovered:
                raise ValueError(
                    'Time-sync data for Intan recording is empty. The sync data likely does '
                    'not belong to this recording, or the recording was interrupted.'
                )
            # the recording was interrupted before any sync point was written
            warn_user(
                'Time-sync data for Intan recording is empty, loading data without '
                'timestamp correction. The recording was interrupted, so no sync point '
                'was written.',
                EDLRecoveredWarning,
            )
        else:
            # the very first entry in the tsync file is the initial Intan to master-clock offset
            start_offset = sync_map[0][0] - sync_map[0][1]

    has_sync_info = sync_map.size > 0
    log.info(
        'Initial RHD time offset: {} µs ({})'.format(
            start_offset.magnitude, 'sync info found' if has_sync_info else 'no sync info'
        )
    )

    # data is lazily loaded from an mmap'ed file, so we can stash all readers here for now
    intan_readers = [SyncIntanReader(fname) for fname in part_paths]
    if not intan_readers:
        return

    # sanity checks and collect absolute data length of the whole recording
    recording_data_len = 0
    sample_rate = None
    for reader in intan_readers:
        if sample_rate is None:
            sample_rate = reader._max_sampling_rate * ureg.hertz
        else:
            if sample_rate != reader._max_sampling_rate * ureg.hertz:
                raise ValueError(
                    'Samplig rate in Intan recording slice file differs from previous '
                    'files. The data may not belong to the same recording.'
                )
        timestamps = reader._raw_data['timestamp']
        if not hasattr(timestamps, 'size'):
            # Data that is split into one file per channel has no single timestamp
            # array. We never supported time vectors for it, but it can still be
            # read if no times are needed.
            if has_sync_info or include_nosync_time:
                raise ValueError(
                    'Can not create time vectors for Intan data that is stored as '
                    'one file per channel.'
                )
            continue
        reader._timestamp_len = timestamps.size
        recording_data_len += reader._timestamp_len

    if sample_rate is None:
        raise ValueError('Unable to determine sample rate from Intan data.')

    # without sync information the start offset is zero, so this is plain device time
    tvec_noadj: pint.Quantity[np.ndarray] | None = None
    if include_nosync_time:
        tvec_noadj = _make_nosync_tsvec(recording_data_len, sample_rate, start_offset)

    # we can only provide adjusted times if we know how the device clock relates to the master clock
    tvec: pint.Quantity[np.ndarray] | None = None
    if has_sync_info:
        if do_timesync:
            # convert to seconds and multiply with sampling rate to obtain sample indices
            intan_sync_idx = (sync_map[:, 0].to(ureg.seconds) * sample_rate).magnitude
            intan_sync_idx = intan_sync_idx.astype(np.int64)
            tvec = _make_synced_tsvec(recording_data_len, sample_rate, intan_sync_idx, sync_map)
        else:
            tvec = (
                tvec_noadj
                if tvec_noadj is not None
                else _make_nosync_tsvec(recording_data_len, sample_rate, start_offset)
            )

    last_ts_idx = 0
    for reader in intan_readers:
        ts_len = reader._timestamp_len

        if tvec_noadj is not None:
            reader._nosync_ts = tvec_noadj[last_ts_idx : last_ts_idx + ts_len]

        if tvec is not None:
            reader._sync_ts = tvec[last_ts_idx : last_ts_idx + ts_len]
        last_ts_idx += ts_len

        yield reader
