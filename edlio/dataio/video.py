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

import typing as T
import warnings
from pathlib import Path
from collections.abc import Generator

import cv2 as cv
import numpy as np
from pint.facets.plain import PlainQuantity

from .. import ureg
from ..unit import EDLRecoveredWarning
from ..dataset import EDLDataFile
from .tsyncfile import TSyncFileMode


class Frame:
    mat: np.ndarray
    time: int | PlainQuantity[int]
    index: int

    def __init__(self, mat: np.ndarray, time: int | PlainQuantity[int], index: int):
        """Create a new frame representation for a video file.

        Parameters
        ----------
        mat
            OpenCV matrix containing the image data.
        time
            Time as quantity (usually in microseconds)
        index
            An optional frame index that increases monotonically.
        """
        self.mat = mat
        self.time = time
        self.index = index


def _read_video_aux_data(
    aux_data: EDLDataFile,
) -> Generator[tuple[int, PlainQuantity[int]], None, None]:
    if aux_data.file_type == 'csv' or aux_data.media_type == 'text/csv':
        for index, timestamp in aux_data.read():
            if index == 'frame':
                # we have a table header, skip it
                continue
            yield int(index), int(timestamp) * ureg.usec
        return

    if aux_data.file_type == 'tsync':
        for tsf in aux_data.read():
            if tsf.sync_mode != TSyncFileMode.CONTINUOUS:
                raise ValueError(
                    'Can not synchronize video timestamps using a non-continuous tsync file.'
                )
            if tsf.time_units[0] != ureg.dimensionless:
                raise ValueError(
                    'Unit of first time in tsync mapping has to be \'index\' for video files.'
                )
            if tsf.time_units[1] not in (ureg.msec, ureg.usec):
                raise ValueError(
                    'We currently expect video timestamps to be in microseconds or milliseconds (unit was {}).'.format(
                        tsf.time_units[1]
                    )
                )
            for index, timestamp in tsf.times:
                yield int(index), (int(timestamp) * tsf.time_units[1]).to(ureg.usec)

        return

    raise ValueError(
        'Unknown auxiliary data type ({}|{}) for video file.'.format(
            aux_data.file_type, aux_data.media_type
        )
    )


def _warn_about_spare_timestamps(
    sync_map_gen: T.Iterator[tuple[int, PlainQuantity[int]]], recovered: bool
) -> None:
    """Warn if there are timestamps left after the last frame of a video was read."""
    spare_count = sum(1 for _ in sync_map_gen)
    if spare_count == 0:
        return
    msg = (
        'Video data ended {} frame(s) before its timestamps did: Frames are missing at the '
        'end of the video.'
    ).format(spare_count)
    if recovered:
        # the video file is not flushed as often as the timestamps are
        warnings.warn(
            msg + ' The recording was interrupted, so they were likely never written.',
            EDLRecoveredWarning,
            stacklevel=3,
        )
    else:
        warnings.warn(
            msg + ' The video may be damaged, or the sync data does not belong to it.',
            stacklevel=3,
        )


def load_data(
    part_paths: T.Iterable[Path],
    aux_data_entries: T.Sequence[EDLDataFile],
    recovered: bool = False,
) -> T.Iterator[Frame]:
    """Entry point for automatic dataset loading.

    This function is used internally to load data from a video and expose
    it as stream of frames.

    Parameters
    ----------
    part_paths
        Paths of the video files, in order.
    aux_data_entries
        Auxiliary data of the dataset, used to find the frame timestamps.
    recovered
        The video was recovered from an interrupted recording. Its timestamps
        are written in blocks, so a crash may leave a few frames at the end of
        the video without one. If set, reading stops with a warning at the last
        frame that has a timestamp, instead of raising an error.
        This is set automatically for datasets with ``state = "recovered"``.
    """
    aux_data: EDLDataFile | None = None
    valid_timestamp_aux_keys = ['tsync', 'csv']
    for adf in aux_data_entries:
        for vtak in valid_timestamp_aux_keys:
            if (adf.file_type and vtak in adf.file_type) or (
                adf.media_type and vtak in adf.media_type
            ):
                aux_data = adf
                break
        if aux_data is not None:
            break

    sync_map_gen = None
    if aux_data:
        sync_map_gen = _read_video_aux_data(aux_data)

    frame_index = 0
    for fname in part_paths:
        vc = cv.VideoCapture(str(fname))
        while True:
            ret, mat = vc.read()
            if not ret:
                break
            if sync_map_gen is None:
                frame = Frame(mat, time=-1, index=frame_index)
            else:
                try:
                    index, time = next(sync_map_gen)
                except StopIteration:
                    vc.release()
                    if recovered:
                        if frame_index == 0:
                            msg = 'Video "{}" has no timestamps at all.'.format(fname)
                        else:
                            msg = (
                                'Video "{}" has more frames than timestamps, only the first {} '
                                'frame(s) of this dataset have one.'
                            ).format(fname, frame_index)
                        warnings.warn(
                            msg + ' The recording was interrupted, so we stop reading at the '
                            'last frame with a timestamp.',
                            EDLRecoveredWarning,
                            stacklevel=2,
                        )
                        return
                    # The auxiliary timestamp data ran out before the video did,
                    # so the sync information does not cover all frames. We raise
                    # an error rather than letting StopIteration escape this
                    # generator (PEP 479).
                    raise ValueError(
                        'Video timestamp data is shorter than the video: the auxiliary '
                        'timing information ran out at frame {}. The sync data likely does '
                        'not belong to this video, or the video has extra frames.'.format(
                            frame_index
                        )
                    ) from None
                frame = Frame(mat, time=time, index=index)
            yield frame
            frame_index += 1
        vc.release()

    if sync_map_gen is not None:
        _warn_about_spare_timestamps(sync_map_gen, recovered)
