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

import typing as T
from pathlib import Path
from datetime import datetime, timezone

import numpy as np
import pytest

import edlio
from edlio import ureg
from edlio.dataset import EDLDataFile, EDLDataPart
from edlio.dataio.video import load_data as load_video_data

from . import source_root


def _can_decode_video(fname: Path) -> bool:
    """Check whether the installed OpenCV can actually decode the given video."""
    import cv2 as cv

    cap = cv.VideoCapture(str(fname))
    try:
        ok, _ = cap.read()
        return bool(ok)
    finally:
        cap.release()


def test_load_intan_raw(samples_dir: Path) -> None:
    test_coll = edlio.load(samples_dir / 'blink1')
    assert isinstance(test_coll, edlio.EDLCollection)
    assert test_coll.collection_idname == 'blink1_21-02-08_608bc0ea'

    dset = test_coll.dataset_by_name('intan-signals')

    for intan in dset.read_data(include_nosync_time=True):
        times = intan.sync_times
        dig_chan_all = intan.digin_channels_raw
        assert dig_chan_all.any()

        ts_raw = intan._raw_data['timestamp']
        assert ts_raw.any()
        assert intan._timestamp_len == 1304640
        assert intan.digin_channels_raw[0].size == 1304640

        assert times[0] == 6.196 * ureg.ms
        assert intan._nosync_ts[0] == 6.196 * ureg.ms


def test_load_tsync_only(samples_dir: Path) -> None:
    test_coll = edlio.load(samples_dir / 'blink1')
    assert isinstance(test_coll, edlio.EDLCollection)
    assert test_coll.collection_idname == 'blink1_21-02-08_608bc0ea'

    dset = test_coll.group_by_name('videos').dataset_by_name('miniscope')

    tsync_data = [tsync for tsync in dset.read_aux_data('tsync')]
    assert len(tsync_data) == 1
    tsync = tsync_data[0]

    assert tsync.time_units == (ureg.dimensionless, ureg.millisecond)
    assert tsync.time_labels == ('frame-no', 'master-time')
    assert tsync.time_created == datetime.fromisoformat('2021-02-08 17:17:31').replace(
        tzinfo=timezone.utc
    )
    assert tsync.times.shape == (1287, 2)
    assert tsync.times.size == 2574


def test_load_tsync_variants(samples_dir: Path) -> None:
    from edlio.dataio.tsyncfile import TSyncFile, LegacyTSyncFile

    tsync_dir = samples_dir / 'tsync'

    valid_2x = LegacyTSyncFile(tsync_dir / 'syntalos-2.x-valid.tsync')
    assert valid_2x.generator_name == 'Overview Recorder'
    assert valid_2x.time_labels == ('frame-no', 'master-time')
    assert valid_2x.time_units == (ureg.dimensionless, ureg.microsecond)
    assert valid_2x.times.shape == (36064, 2)
    assert tuple(valid_2x.times[0]) == (1, 274135)
    assert tuple(valid_2x.times[-1]) == (36064, 1204758385)

    broken_3x = LegacyTSyncFile(tsync_dir / 'syntalos-3.0-temp-broken.tsync')
    assert broken_3x.generator_name == 'Video Recorder'
    assert broken_3x.time_labels == ('frame-no', 'master-time')
    assert broken_3x.time_units == (ureg.dimensionless, ureg.microsecond)
    assert broken_3x.times.shape == (27060, 2)
    assert tuple(broken_3x.times[0]) == (0, 167896)
    assert tuple(broken_3x.times[-1]) == (27059, 903756703)

    valid_3x = TSyncFile(tsync_dir / 'syntalos-3.x-valid.tsync')
    assert valid_3x.generator_name == 'VR Raw'
    assert valid_3x.time_labels == ('frame-no', 'master-time')
    assert valid_3x.time_units == (ureg.dimensionless, ureg.microsecond)
    assert valid_3x.times.shape == (3125, 2)
    assert tuple(valid_3x.times[0]) == (0, 46911)
    assert tuple(valid_3x.times[-1]) == (3124, 125006924)


def test_load_crop1(samples_dir: Path) -> None:
    from uuid import UUID

    test_coll = edlio.load(samples_dir / 'crop1')
    assert isinstance(test_coll, edlio.EDLCollection)
    assert test_coll.collection_idname == 'crop1_26-06-12_37301b2c'
    assert test_coll.collection_id == UUID('019ebcd3-adfe-7f14-9723-692237301b2c')

    videos = test_coll.group_by_name('videos')
    for name, generator in (('raw-video', 'VR Raw'), ('cropped-video', 'VR Crop')):
        dset = videos.dataset_by_name(name)

        tsync_data = [tsync for tsync in dset.read_aux_data('tsync')]
        assert len(tsync_data) == 1
        tsync = tsync_data[0]

        assert tsync.generator_name == generator
        assert tsync.collection_id == test_coll.collection_id
        assert tsync.time_labels == ('frame-no', 'master-time')
        assert tsync.time_units == (ureg.dimensionless, ureg.microsecond)
        assert tsync.times.shape == (82, 2)


def test_load_crop1_video_frames(samples_dir: Path) -> None:
    # The crop1 videos are AV1-encoded. The opencv-python wheels do not bundle a
    # software AV1 decoder yet (opencv/opencv-python#1209), so skip the frame
    # decoding checks when the installed OpenCV can not decode them.
    crop1_dir = samples_dir / 'crop1' / 'videos'
    raw_mkv = crop1_dir / 'raw-video' / '37301b2c-raw-video.mkv'
    if not _can_decode_video(raw_mkv):
        pytest.skip('Installed OpenCV has no working AV1 decoder (opencv/opencv-python#1209)')

    test_coll = edlio.load(samples_dir / 'crop1')
    videos = test_coll.group_by_name('videos')

    # raw and cropped variants share frame count and timing, but the cropped
    # video has smaller frame dimensions (height, width, channels)
    for name, frame_shape in (('raw-video', (512, 512, 3)), ('cropped-video', (119, 128, 3))):
        dset = videos.dataset_by_name(name)
        tsync = next(dset.read_aux_data('tsync'))

        frames = list(dset.read_data())
        assert len(frames) == 82
        first = frames[0]
        assert first.mat.shape == frame_shape
        assert first.index == 0
        assert first.time == tsync.times[0, 1] * ureg.microsecond
        assert frames[-1].index == 81


def test_load_video_tsync_preserves_millisecond_timestamp_scale() -> None:
    dataset_path = source_root / 'tests' / 'samples' / 'blink1' / 'videos' / 'generic-camera'

    aux_data = EDLDataFile(dataset_path, file_type='tsync')
    aux_data.parts.append(EDLDataPart('video_timestamps.tsync', 0))
    tsync = next(aux_data.read())

    frames = load_video_data([dataset_path / 'video.mkv'], [aux_data])
    frame = next(frames)
    expected_time_msec = tsync.times[0, 1]
    assert frame.time.to(tsync.time_units[1]).magnitude == expected_time_msec


def test_load_video_tsync_keeps_frame_index_unitless() -> None:
    dataset_path = source_root / 'tests' / 'samples' / 'blink1' / 'videos' / 'generic-camera'

    aux_data = EDLDataFile(dataset_path, file_type='tsync')
    aux_data.parts.append(EDLDataPart('video_timestamps.tsync', 0))
    tsync = next(aux_data.read())

    frame = next(load_video_data([dataset_path / 'video.mkv'], [aux_data]))
    assert frame.index == tsync.times[0, 0]
    assert not hasattr(frame.index, 'units')


def test_load_extended_json_metadata_keys(tmp_path: Path) -> None:
    from edlio.dataio.jsondata import load_data

    # Syntalos writes units only if the stream has them, and adds keys like the line labels
    fname = tmp_path / 'events.json'
    fname.write_text(
        '{"collection_id": "01a22e9f-4bc6-7ee6-b6ae-d70009c23e0a",\n'
        '"time_unit": "microseconds",\n'
        '"signal_names": ["TestIn"],\n'
        '"lines": [8],\n'
        '"columns": ["timestamp_usec","line_id","value"],\n'
        '"data": [\n[14682,8,1],\n[15003,8,0]\n]}\n',
        encoding='utf-8',
    )
    dfs = list(load_data([fname], [], json_schema='extended-pandas'))
    assert len(dfs) == 1
    assert dfs[0].columns.tolist() == ['timestamp_usec', 'line_id', 'value']
    assert dfs[0].values.tolist() == [[14682, 8, 1], [15003, 8, 0]]


def test_load_json_csv(samples_dir: Path) -> None:
    jcstore = edlio.load(samples_dir / 'jsoncsv1')
    assert isinstance(jcstore, edlio.EDLCollection)
    assert jcstore.collection_idname == 'jsoncsv1_24-02-18_1779a25f'

    # check reading a pandas-extended JSON integer numbers set
    dset = jcstore.dataset_by_name('numbers-json')
    assert dset.attributes == {
        'json_data_unit': 'au',
        'json_schema': 'extended-pandas',
        'json_time_unit': 'milliseconds',
    }
    dfs = list(dset.read_data())
    assert len(dfs) == 1
    assert dfs[0].dtypes.array == [np.int64, np.int64]
    assert dfs[0].columns.tolist() == ['timestamp_msec', 'Int 1']
    assert dfs[0].shape == (4524, 2)

    # check reading a pandas-compatible JSON float numbers set
    dset = jcstore.dataset_by_name('sines-json')
    assert dset.attributes == {
        'json_data_unit': 'au',
        'json_schema': 'pandas-split',
        'json_time_unit': 'milliseconds',
    }
    dfs = list(dset.read_data())
    assert len(dfs) == 1
    assert dfs[0].dtypes.array == [np.int64, np.float64, np.float64, np.float64]
    assert dfs[0].columns.tolist() == ['timestamp_msec', 'Sine 1', 'Sine 2', 'Sine 3']
    assert dfs[0].shape == (4524, 4)

    # check reading a JSON string table
    dset = jcstore.dataset_by_name('table-json')
    assert dset.attributes == {'json_schema': 'pandas-split'}
    dfs = list(dset.read_data())
    assert len(dfs) == 1
    assert dfs[0].dtypes.array == [np.int64, np.dtype('O'), np.dtype('O')]
    assert dfs[0].columns.tolist() == ['Time', 'Tag', 'Value']
    assert dfs[0].shape == (5, 3)

    # check reading a CSV table as Pandas DataFrame
    dset = jcstore.dataset_by_name('table-csv')
    dfs = list(dset.read_data(as_dataframe=True))
    assert len(dfs) == 1
    assert dfs[0].dtypes.array == [np.int64, np.dtype('O'), np.dtype('O')]
    assert dfs[0].columns.tolist() == ['Time', 'Tag', 'Value']
    assert dfs[0].shape == (5, 3)

    # check reading a CSV table row-by-row
    dset = jcstore.dataset_by_name('table-csv')
    rows = list(dset.read_data())
    assert len(rows) == 6
    assert rows[0] == ['Time', 'Tag', 'Value']
    assert rows[-1] == ['20015', 'beta', 'eLcwGIFVu1A9NV']


def test_load_zarr(samples_dir: Path) -> None:
    import zarr

    zcoll = edlio.load(samples_dir / 'zarrtest1')
    assert isinstance(zcoll, edlio.EDLCollection)

    # 1D integer signal
    dset = zcoll.dataset_by_name('numbers_i32')
    stores = list(dset.read_data())
    assert len(stores) == 1
    root = stores[0]
    assert isinstance(root, zarr.Group)

    data = root['data']
    assert data.shape == (22476,)
    assert data.dtype == np.int32
    assert data.attrs['signal_names'] == ['Int Low']
    assert data.attrs['data_unit'] == 'au'

    timestamps = root['timestamps']
    assert timestamps.shape == (22476,)
    assert timestamps.dtype == np.uint64
    assert timestamps.attrs['time_unit'] == 'microseconds'

    # 2D multi-channel float signal
    dset = zcoll.dataset_by_name('sinesource')
    stores = list(dset.read_data())
    assert len(stores) == 1
    root = stores[0]
    assert isinstance(root, zarr.Group)

    data = root['data']
    assert data.shape == (22476, 3)
    assert data.dtype == np.float32
    assert data.attrs['signal_names'] == ['Low', 'High', 'Low+High']

    timestamps = root['timestamps']
    assert timestamps.shape == (22476,)
    assert timestamps.dtype == np.uint64
    assert timestamps.attrs['time_unit'] == 'microseconds'

    # 2D multi-channel integer signal with scale/offset metadata
    dset = zcoll.dataset_by_name('oe-acq-hs-a1')
    stores = list(dset.read_data())
    assert len(stores) == 1
    root = stores[0]
    assert isinstance(root, zarr.Group)

    data = root['data']
    assert data.shape == (168576, 8)
    assert data.dtype == np.uint16
    assert data.attrs['signal_names'] == ['CH{:02d}'.format(i) for i in range(1, 9)]
    assert data.attrs['data_unit'] == 'µV'
    assert data.attrs['data_scale'] == 0.19499999284744263
    assert data.attrs['data_offset'] == -6389.759765625

    timestamps = root['timestamps']
    assert timestamps.shape == (168576,)
    assert timestamps.dtype == np.uint64
    assert timestamps.attrs['time_unit'] == 'index'

    # 2D event signal
    dset = zcoll.dataset_by_name('oe-acq-ttl')
    stores = list(dset.read_data())
    assert len(stores) == 1
    root = stores[0]
    assert isinstance(root, zarr.Group)

    data = root['data']
    assert data.shape == (86, 2)
    assert data.dtype == np.uint32
    assert data.attrs['signal_names'] == ['line_id', 'value']
    assert data.attrs['data_unit'] == 'ttl'

    timestamps = root['timestamps']
    assert timestamps.shape == (86,)
    assert timestamps.dtype == np.uint64
    assert timestamps.attrs['time_unit'] == 'microseconds'


def test_load_interrupted_recording(samples_dir: Path) -> None:
    # a recording that never finished needs to be completed with EDL Doctor first
    with pytest.raises(edlio.EDLError, match='EDL Doctor'):
        edlio.load(samples_dir / 'interrupted1')
    with pytest.raises(edlio.EDLError, match='never finished'):
        edlio.load(samples_dir / 'interrupted1' / 'videos' / 'raw-video')


def test_load_recovered_video(samples_dir: Path) -> None:
    with pytest.warns(edlio.EDLRecoveredWarning, match='interrupted recording'):
        coll = edlio.load(samples_dir / 'recovered1')
    assert coll.state == 'recovered'
    dset = coll.group_by_name('videos').dataset_by_name('camera')
    assert dset.state == 'recovered'

    # the video has 24 frames, but the crash left timestamps for only 20 of them
    with pytest.warns(edlio.EDLRecoveredWarning, match='only the first 20 frame'):
        frames = list(dset.read_data())
    assert len(frames) == 20
    assert frames[0].time == 51200 * ureg.usec
    assert frames[-1].index == 19
    assert frames[-1].time == (51200 + 19 * 40000) * ureg.usec


def test_load_short_video_timestamps_raises(samples_dir: Path, tmp_path: Path) -> None:
    import shutil

    # the same data in a dataset that claims to be complete is an error
    dset_dir = tmp_path / 'camera'
    shutil.copytree(samples_dir / 'recovered1' / 'videos' / 'camera', dset_dir)
    mf_fname = dset_dir / 'manifest.toml'
    mf_fname.write_text(
        mf_fname.read_text(encoding='utf-8').replace("state = 'recovered'\n", ''), encoding='utf-8'
    )

    dset = edlio.load(dset_dir)
    assert dset.state == 'complete'
    with pytest.raises(ValueError, match='shorter than the video'):
        list(dset.read_data())


def test_load_video_with_empty_tsync(samples_dir: Path, tmp_path: Path) -> None:
    from .tsyncwriter import write_tsync

    video_fname = samples_dir / 'recovered1' / 'videos' / 'camera' / '1c0d7e42-camera.mkv'
    write_tsync(tmp_path / 'empty.tsync', [])
    aux_data = EDLDataFile(tmp_path, file_type='tsync')
    aux_data.parts.append(EDLDataPart('empty.tsync'))

    with pytest.warns(edlio.EDLRecoveredWarning, match='no timestamps at all'):
        frames = list(load_video_data([video_fname], [aux_data], recovered=True))
    assert not frames

    with pytest.raises(ValueError, match='ran out at frame 0'):
        list(load_video_data([video_fname], [aux_data]))


def test_load_video_with_spare_timestamps(samples_dir: Path, tmp_path: Path) -> None:
    import warnings

    from .tsyncwriter import write_tsync

    # the video has 24 frames, but there are timestamps for 30
    video_fname = samples_dir / 'recovered1' / 'videos' / 'camera' / '1c0d7e42-camera.mkv'
    write_tsync(tmp_path / 'long.tsync', [(i, 1000 + i * 40000) for i in range(30)])
    aux_data = EDLDataFile(tmp_path, file_type='tsync')
    aux_data.parts.append(EDLDataPart('long.tsync'))

    with pytest.warns(UserWarning, match='ended 6 frame') as wlist:
        frames = list(load_video_data([video_fname], [aux_data]))
    assert len(frames) == 24
    assert frames[-1].index == 23
    assert not any(issubclass(w.category, edlio.EDLRecoveredWarning) for w in wlist)

    with pytest.warns(edlio.EDLRecoveredWarning, match='ended 6 frame'):
        frames = list(load_video_data([video_fname], [aux_data], recovered=True))
    assert len(frames) == 24

    # nothing to complain about if both have the same length
    write_tsync(tmp_path / 'long.tsync', [(i, 1000 + i * 40000) for i in range(24)])
    with warnings.catch_warnings():
        warnings.simplefilter('error')
        assert len(list(load_video_data([video_fname], [aux_data]))) == 24


def test_load_multipart_video(samples_dir: Path, tmp_path: Path) -> None:
    import warnings

    from .tsyncwriter import write_tsync

    # two video files of 24 frames each
    video_fname = samples_dir / 'recovered1' / 'videos' / 'camera' / '1c0d7e42-camera.mkv'
    video_fnames = [video_fname, video_fname]

    def make_aux_data(*counts: int, restart: bool = True) -> EDLDataFile:
        aux_data = EDLDataFile(tmp_path, file_type='tsync')
        first = 0
        for i, count in enumerate(counts):
            fname = 'ts{}-{}.tsync'.format(len(counts), i)
            if restart:
                # frame numbers start again in every file, the times continue
                times = [(n, (i * 100 + n) * 40000) for n in range(count)]
            else:
                times = [(n, n * 40000) for n in range(first, first + count)]
            write_tsync(tmp_path / fname, times)
            aux_data.parts.append(EDLDataPart(fname, i))
            first += count
        return aux_data

    with warnings.catch_warnings():
        warnings.simplefilter('error')
        frames = list(load_video_data(video_fnames, [make_aux_data(24, 24)]))
    assert len(frames) == 48
    assert [frames[i].index for i in (0, 23, 24, 47)] == [0, 23, 0, 23]
    assert frames[24].time == 100 * 40000 * ureg.usec

    # spare timestamps of the first file must not be used for frames of the second one
    with pytest.warns(UserWarning, match='1c0d7e42-camera.mkv" ended 6 frame'):
        frames = list(load_video_data(video_fnames, [make_aux_data(30, 24)]))
    assert len(frames) == 48
    assert frames[23].time == 23 * 40000 * ureg.usec
    assert frames[24].index == 0
    assert frames[24].time == 100 * 40000 * ureg.usec

    # missing timestamps in the first file do not shift the second one either
    with pytest.warns(edlio.EDLRecoveredWarning, match='only the first 23 frame.s. of this file'):
        frames = list(load_video_data(video_fnames, [make_aux_data(23, 24)], recovered=True))
    assert len(frames) == 47
    assert frames[23].index == 0
    assert frames[23].time == 100 * 40000 * ureg.usec
    assert frames[-1].index == 23
    with pytest.raises(ValueError, match='ran out at frame 23'):
        list(load_video_data(video_fnames, [make_aux_data(23, 24)]))

    # timestamp files that keep counting are not tied to the video files, so they
    # may be split at any frame
    with warnings.catch_warnings():
        warnings.simplefilter('error')
        frames = list(load_video_data(video_fnames, [make_aux_data(30, 18, restart=False)]))
    assert len(frames) == 48
    assert [frames[i].index for i in (0, 24, 30, 47)] == [0, 24, 30, 47]
    assert frames[30].time == 30 * 40000 * ureg.usec

    # a single file with all timestamps is still read as one long list
    with warnings.catch_warnings():
        warnings.simplefilter('error')
        frames = list(load_video_data(video_fnames, [make_aux_data(48)]))
    assert len(frames) == 48
    assert frames[24].index == 24
    assert frames[24].time == 24 * 40000 * ureg.usec


def test_load_video_sections(samples_dir: Path, tmp_path: Path) -> None:
    import shutil
    import warnings

    from .tsyncwriter import write_tsync

    # A video recording that was stopped and started again twice. Syntalos <= 3.2.x lists
    # the timestamp files of these sections in a different order than the videos.
    video_fname = samples_dir / 'recovered1' / 'videos' / 'camera' / '1c0d7e42-camera.mkv'
    names = ['cam', 'cam_sec1', 'cam_sec2']
    video_fnames = []
    for i, name in enumerate(names):
        shutil.copyfile(video_fname, tmp_path / (name + '.mkv'))
        video_fnames.append(tmp_path / (name + '.mkv'))
        write_tsync(
            tmp_path / (name + '_timestamps.tsync'),
            [(n, (i * 100 + n) * 40000) for n in range(24)],
        )

    aux_data = EDLDataFile(tmp_path, file_type='tsync')
    for i, name in enumerate(['cam_sec1', 'cam_sec2', 'cam']):
        aux_data.parts.append(EDLDataPart(name + '_timestamps.tsync', i))

    with warnings.catch_warnings():
        warnings.simplefilter('error')
        frames = list(load_video_data(video_fnames, [aux_data]))
    assert len(frames) == 72
    assert [frames[i].index for i in (0, 24, 48, 71)] == [0, 0, 0, 23]
    assert [frames[i].time for i in (0, 24, 48)] == [
        0 * ureg.usec,
        100 * 40000 * ureg.usec,
        200 * 40000 * ureg.usec,
    ]

    # if one name does not match, the files are paired by their position
    shutil.move(tmp_path / 'cam.mkv', tmp_path / 'other.mkv')
    video_fnames[0] = tmp_path / 'other.mkv'
    frames = list(load_video_data(video_fnames, [aux_data]))
    assert len(frames) == 72
    assert frames[0].time == 100 * 40000 * ureg.usec


def test_load_intan_with_empty_tsync(samples_dir: Path, tmp_path: Path) -> None:
    from edlio.dataio.intan import load_data as load_intan_data
    from edlio.dataio.tsyncfile import TSyncFileMode, TSyncTimeUnit

    from .tsyncwriter import write_tsync

    # a header-only tsync file, as left behind by a recording that crashed early
    write_tsync(
        tmp_path / 'empty.tsync',
        [],
        mode=TSyncFileMode.SYNCPOINTS,
        units=(TSyncTimeUnit.MICROSECONDS, TSyncTimeUnit.MICROSECONDS),
        labels=('intan-time', 'master-time'),
    )
    aux_data = EDLDataFile(tmp_path, file_type='tsync')
    aux_data.parts.append(EDLDataPart('empty.tsync'))

    rhd_fname = samples_dir / 'blink1' / 'intan-signals' / 'a870_data_210208_181726.rhd'
    with pytest.warns(edlio.EDLRecoveredWarning, match='without timestamp correction'):
        readers = list(load_intan_data([rhd_fname], [aux_data], recovered=True))
    assert len(readers) == 1
    assert not readers[0].has_adjusted_times
    assert readers[0].sync_times is None
    assert readers[0].digin_channels_raw.shape == (16, 1304640)

    # in a recording that claims to be complete, this is an error
    with pytest.raises(ValueError, match='Time-sync data for Intan recording is empty'):
        list(load_intan_data([rhd_fname], [aux_data]))

    # the state of the dataset decides which one it is
    dset = edlio.EDLDataset('intan-signals')
    dset.root_path = tmp_path
    dset.data = EDLDataFile(rhd_fname.parent, file_type='rhd', dataset=dset)
    dset.data.parts.append(EDLDataPart(rhd_fname.name))
    dset.add_aux_data(aux_data)
    with pytest.raises(ValueError, match='Time-sync data for Intan recording is empty'):
        list(dset.read_data())
    dset.state = 'recovered'
    with pytest.warns(edlio.EDLRecoveredWarning, match='without timestamp correction'):
        assert len(list(dset.read_data())) == 1


def test_load_intan_without_sync_data(samples_dir: Path) -> None:
    from edlio.dataio.intan import load_data as load_intan_data

    rhd_fname = samples_dir / 'blink1' / 'intan-signals' / 'a870_data_210208_181726.rhd'
    readers = list(load_intan_data([rhd_fname], []))
    assert len(readers) == 1
    reader = readers[0]
    assert not reader.has_adjusted_times
    assert reader.sync_times is None
    assert reader._nosync_ts is None

    # the reader must be fully usable without time-sync data
    assert reader._timestamp_len == 1304640
    assert reader.digin_channels_raw.shape == (16, 1304640)
    assert reader.digin_channels_raw.any()

    # there is no offset to the master clock, so this is the plain device time
    reader = next(load_intan_data([rhd_fname], [], do_timesync=False, include_nosync_time=True))
    assert not reader.has_adjusted_times
    assert reader._nosync_ts.shape == (1304640,)
    assert reader._nosync_ts[0] == 0 * ureg.ms
    assert reader._nosync_ts[20000].to(ureg.ms).magnitude == pytest.approx(1000.0)

    assert not list(load_intan_data([], []))


def test_load_intan_with_split_tsync(samples_dir: Path, tmp_path: Path) -> None:
    from edlio.dataio.intan import load_data as load_intan_data
    from edlio.dataio.tsyncfile import TSyncFileMode, TSyncTimeUnit

    from .tsyncwriter import write_tsync

    dset = edlio.load(samples_dir / 'blink1').dataset_by_name('intan-signals')
    rhd_fnames = list(dset.data.part_paths())
    sync_points = [(0, 6196), (5000000, 5001000), (10000000, 10002500), (14997000, 14999096)]

    def read_with_parts(*parts: list[tuple[int, int]]) -> T.Any:
        aux_data = EDLDataFile(tmp_path, file_type='tsync')
        for i, points in enumerate(parts):
            fname = 'sync{}-{}.tsync'.format(len(parts), i)
            write_tsync(
                tmp_path / fname,
                points,
                mode=TSyncFileMode.SYNCPOINTS,
                units=(TSyncTimeUnit.MICROSECONDS, TSyncTimeUnit.MICROSECONDS),
                labels=('intan-time', 'master-time'),
            )
            aux_data.parts.append(EDLDataPart(fname, i))
        reader = next(load_intan_data(rhd_fnames, [aux_data]))
        assert reader.has_adjusted_times
        return reader.sync_times

    # the same sync points split over two files must give the same times
    expected = read_with_parts(sync_points)
    times = read_with_parts(sync_points[:1], sync_points[1:])
    assert times.units == expected.units
    assert np.array_equal(times.magnitude, expected.magnitude)
    assert times[0] == 6.196 * ureg.ms
    # the clocks drift apart, so this is not just a shifted time vector
    assert times[100000].to(ureg.ms).magnitude == pytest.approx(5001.0)


def test_intan_sync_point_after_data_end() -> None:
    from edlio.dataio.intan import _make_synced_tsvec

    # 100 samples at 1 kHz, but the last sync point is at sample 200, e.g. because
    # the end of the data is missing
    sync_map = np.array([[0, 0], [50000, 50000], [200000, 200000]]) * ureg.usec
    sync_idx = np.array([0, 50, 200], dtype=np.int64)
    tvec = _make_synced_tsvec(100, 1000 * ureg.hertz, sync_idx, sync_map)

    # the samples that we have keep their times, they are not squeezed in between the sync points
    assert tvec.shape == (100,)
    assert tvec.to(ureg.msec).magnitude == pytest.approx(np.arange(100))


def test_intan_extrapolates_after_last_sync_point() -> None:
    from edlio.dataio.intan import _make_synced_tsvec

    # 100 samples at 1 kHz, the last sync point is at sample 80
    sync_map = np.array([[0, 0], [50000, 50000], [80000, 80000]]) * ureg.usec
    sync_idx = np.array([0, 50, 80], dtype=np.int64)
    tvec = _make_synced_tsvec(100, 1000 * ureg.hertz, sync_idx, sync_map)

    # samples after the last sync point continue with the same step
    assert tvec.to(ureg.msec).magnitude == pytest.approx(np.arange(100))


def test_load_spikeglx(samples_dir: Path, tmp_path: Path) -> None:
    import warnings

    coll = edlio.load(samples_dir / 'spikeglx1')
    dset = coll.group_by_name('spikeglx').dataset_by_name('sglx-data')
    assert dset.data.file_type == 'spikeglx'

    with warnings.catch_warnings():
        warnings.simplefilter('error', UserWarning)
        readers = list(dset.read_data())
    assert len(readers) == 1
    reader = readers[0]
    assert list(reader.header['signal_streams']['name']) == [
        'imec0.ap',
        'imec0.lf',
        'imec0.ap-SYNC',
        'imec0.lf-SYNC',
    ]
    assert reader.get_signal_size(0, 0, 0) == 120
    assert reader.get_signal_size(0, 0, 1) == 10
    chunk = reader.get_analogsignal_chunk(0, 0, 0, 2, stream_index=0)
    assert chunk.shape == (2, 384)
    assert chunk[1, 0] == 385 - 2048

    # Neo itself still uses SpikeGLX time: firstSample / sample rate
    assert reader.get_signal_t_start(0, 0, 0) == pytest.approx(19008 / 30000)
    assert reader.get_signal_t_start(0, 0, 1) == pytest.approx(1584 / 2500)

    # recording was enabled at 24768 µs master time, which is where the first sample is placed
    assert reader.has_master_start_time
    expected_offset = 24768 / 1e6 - 0.6336
    assert set(reader.approx_master_time_offsets.keys()) == set(
        reader.header['signal_streams']['name']
    )
    for stream in ('imec0.ap', 'imec0.lf', 'imec0.ap-SYNC', 2):
        offset = reader.get_approx_master_time_offset(stream)
        assert offset.to(ureg.sec).magnitude == pytest.approx(expected_offset)
        t_start = reader.get_approx_master_t_start(stream)
        assert t_start.to(ureg.sec).magnitude == pytest.approx(0.024768)

    times = reader.get_approx_master_times('imec0.ap')
    assert times.shape == (120,)
    assert times[0].to(ureg.sec).magnitude == pytest.approx(0.024768)
    assert (times[1] - times[0]).to(ureg.sec).magnitude == pytest.approx(1 / 30000)
    times = reader.get_approx_master_times('imec0.lf', i_start=5, i_stop=100)
    assert times.shape == (5,)
    assert times[0].to(ureg.sec).magnitude == pytest.approx(0.024768 + 5 / 2500)

    # unknown streams give the same error, however they are named
    for bad_stream in ('nidq', -1, 4, 99):
        with pytest.raises(ValueError, match='not found|out of range'):
            reader.get_approx_master_time_offset(bad_stream)
        with pytest.raises(ValueError, match='not found|out of range'):
            reader.get_approx_master_t_start(bad_stream)
        with pytest.raises(ValueError, match='not found|out of range'):
            reader.get_approx_master_times(bad_stream)

    # the dataset still finds its remote-control dataset when it is loaded on its own
    dset = edlio.load(samples_dir / 'spikeglx1' / 'spikeglx' / 'sglx-data')
    reader = next(dset.read_data())
    assert reader.get_approx_master_t_start('imec0.ap').to(ureg.sec).magnitude == pytest.approx(
        0.024768
    )

    # time alignment can be disabled
    reader = next(dset.read_data(align_start=False))
    assert not reader.has_master_start_time
    assert reader.get_approx_master_t_start('imec0.ap') is None

    # a link to the dataset has no siblings, they are next to the real directory
    link_dir = tmp_path / 'links'
    link_dir.mkdir()
    try:
        (link_dir / 'sglx-data').symlink_to(dset.path, target_is_directory=True)
        (link_dir / 'other-name').symlink_to(dset.path, target_is_directory=True)
    except OSError:
        pytest.skip('Can not create symbolic links here')
    for name in ('sglx-data', 'other-name'):
        with warnings.catch_warnings():
            warnings.simplefilter('error', UserWarning)
            reader = next(edlio.load(link_dir / name).read_data())
        assert reader.has_master_start_time


def test_load_spikeglx_without_start_time(samples_dir: Path, tmp_path: Path) -> None:
    import shutil
    import warnings

    shutil.copytree(samples_dir / 'spikeglx1', tmp_path / 'spikeglx1')
    grp_dir = tmp_path / 'spikeglx1' / 'spikeglx'
    attrs_fname = grp_dir / 'sglx-remote' / 'attributes.toml'
    attrs = attrs_fname.read_text(encoding='utf-8')
    assert 'record_start_master_time_us = 24768\n' in attrs
    attrs = attrs.replace('record_start_master_time_us = 24768\n', '')
    attrs_fname.write_text(attrs, encoding='utf-8')

    # the sample-count reference points are still there, but must never be used
    assert '[reference_points.imec0]' in attrs
    grp = edlio.load(grp_dir)
    dset = grp.dataset_by_name('sglx-data')
    with pytest.warns(UserWarning, match='has no "record_start_master_time_us" attribute'):
        reader = next(dset.read_data())
    assert not reader.has_master_start_time
    assert reader.get_approx_master_time_offset('imec0.ap') is None
    assert reader.get_approx_master_t_start('imec0.ap') is None
    assert reader.get_approx_master_times('imec0.lf') is None
    assert reader.get_signal_t_start(0, 0, 0) == pytest.approx(19008 / 30000)

    # a start time that can not be one is ignored as well
    for bad_value in ('nan', 'inf', '-5', '1' + '0' * 400, 'true', '"24768"'):
        attrs_fname.write_text(
            'record_start_master_time_us = {}\n'.format(bad_value) + attrs, encoding='utf-8'
        )
        dset = edlio.load(grp_dir).dataset_by_name('sglx-data')
        with pytest.warns(UserWarning, match='"record_start_master_time_us" attribute'):
            reader = next(dset.read_data())
        assert not reader.has_master_start_time
    attrs_fname.write_text('record_start_master_time_us = 24768\n' + attrs, encoding='utf-8')

    # if the dataset is loaded on its own, a broken remote-control dataset must not
    # prevent us from reading the data
    mf_fname = grp_dir / 'sglx-remote' / 'manifest.toml'
    mf = mf_fname.read_text(encoding='utf-8')
    mf_fname.write_text("state = 'recording'\n" + mf, encoding='utf-8')
    dset = edlio.load(grp_dir / 'sglx-data')
    with pytest.warns(UserWarning, match='Unable to load remote-control dataset "sglx-remote"'):
        reader = next(dset.read_data())
    assert not reader.has_master_start_time
    assert reader.get_signal_size(0, 0, 0) == 120

    # and one that was recovered is used without any complaints
    mf_fname.write_text("state = 'recovered'\n" + mf, encoding='utf-8')
    with warnings.catch_warnings():
        warnings.simplefilter('error')
        reader = next(dset.read_data())
    assert reader.get_approx_master_t_start('imec0.ap').to(ureg.sec).magnitude == pytest.approx(
        0.024768
    )

    # without the remote-control dataset, we can not align anything either
    shutil.rmtree(grp_dir / 'sglx-remote')
    dset = edlio.load(grp_dir / 'sglx-data')
    with pytest.warns(UserWarning, match='"sglx-remote" .* was not found'):
        reader = next(dset.read_data())
    assert not reader.has_master_start_time


def _move_spikeglx_sample_to_gate(samples_dir: Path, tmp_path: Path, gate: int) -> Path:
    """Copy the SpikeGLX sample, with its data written by another gate than the first one."""
    import shutil

    shutil.copytree(samples_dir / 'spikeglx1', tmp_path / 'spikeglx1')
    dset_dir = tmp_path / 'spikeglx1' / 'spikeglx' / 'sglx-data'
    gate_suffix = '_g{}'.format(gate)
    for path in sorted(dset_dir.rglob('*_g0*'), key=lambda p: len(p.parts), reverse=True):
        if path.suffix == '.meta':
            path.write_text(
                path.read_text(encoding='utf-8').replace('_g0', gate_suffix), encoding='utf-8'
            )
        path.rename(path.with_name(path.name.replace('_g0', gate_suffix)))
    mf_fname = dset_dir / 'manifest.toml'
    mf_fname.write_text(
        mf_fname.read_text(encoding='utf-8').replace('_g0', gate_suffix), encoding='utf-8'
    )
    return tmp_path / 'spikeglx1'


def test_load_spikeglx_without_first_gate(samples_dir: Path, tmp_path: Path) -> None:
    # pretend that the first gate was lost and the data starts with the second one
    coll_dir = _move_spikeglx_sample_to_gate(samples_dir, tmp_path, 1)

    dset = edlio.load(coll_dir).group_by_name('spikeglx').dataset_by_name('sglx-data')
    with pytest.warns(UserWarning, match='starts with gate 1 and trigger 0'):
        readers = list(dset.read_data())
    assert len(readers) == 1
    assert not readers[0].has_master_start_time
    assert readers[0].get_approx_master_t_start('imec0.ap') is None
    assert readers[0].get_signal_t_start(0, 0, 0) == pytest.approx(19008 / 30000)


def test_load_spikeglx_gate_only(samples_dir: Path, tmp_path: Path) -> None:
    import warnings

    # SpikeGLX was already running, and Syntalos opened its third gate
    coll_dir = _move_spikeglx_sample_to_gate(samples_dir, tmp_path, 2)
    attrs_fname = coll_dir / 'spikeglx' / 'sglx-remote' / 'attributes.toml'
    attrs = attrs_fname.read_text(encoding='utf-8')
    attrs = attrs.replace("run_control = 'full-control'", "run_control = 'gate-only'")

    def read_first_reader(remote_attrs: str) -> T.Any:
        attrs_fname.write_text(remote_attrs, encoding='utf-8')
        dset = edlio.load(coll_dir).group_by_name('spikeglx').dataset_by_name('sglx-data')
        return next(dset.read_data())

    for remote_attrs in (
        attrs.replace('last_gate_index = 0', 'last_gate_index = 2'),
        # without knowing the gate, we can only check the trigger
        attrs.replace('last_gate_index = 0\n', ''),
    ):
        with warnings.catch_warnings():
            warnings.simplefilter('error')
            reader = read_first_reader(remote_attrs)
        assert reader.has_master_start_time
        assert reader.get_approx_master_t_start('imec0.ap').to(ureg.sec).magnitude == pytest.approx(
            0.024768
        )

    # the data must start with the gate that Syntalos opened
    with pytest.warns(UserWarning, match='starts with gate 2 and trigger 0 instead of gate 3'):
        reader = read_first_reader(attrs.replace('last_gate_index = 0', 'last_gate_index = 3'))
    assert not reader.has_master_start_time

    # if Syntalos started the SpikeGLX run, the data must start with its first gate
    with pytest.warns(UserWarning, match='starts with gate 2 and trigger 0 instead of gate 0'):
        reader = read_first_reader(
            attrs.replace("run_control = 'gate-only'", "run_control = 'full-control'").replace(
                'last_gate_index = 0', 'last_gate_index = 2'
            )
        )
    assert not reader.has_master_start_time


def test_warnings_point_to_caller(samples_dir: Path, tmp_path: Path) -> None:
    import shutil
    import warnings

    def check_location(wlist: list[warnings.WarningMessage], count: int) -> None:
        # the warning must name the code that called into edlio, not edlio itself
        assert len(wlist) == count
        for w in wlist:
            assert w.filename == __file__

    with warnings.catch_warnings(record=True) as wlist:
        warnings.simplefilter('always')
        coll = edlio.load(samples_dir / 'recovered1')
        check_location(wlist, 1)
        del wlist[:]
        edlio.load(samples_dir / 'recovered1' / 'videos' / 'camera')
        check_location(wlist, 1)
        del wlist[:]
        list(coll.group_by_name('videos').dataset_by_name('camera').read_data())
        check_location(wlist, 1)
        del wlist[:]

        # warnings from different depths of the SpikeGLX loader
        shutil.copytree(samples_dir / 'spikeglx1', tmp_path / 'spikeglx1')
        grp_dir = tmp_path / 'spikeglx1' / 'spikeglx'
        attrs_fname = grp_dir / 'sglx-remote' / 'attributes.toml'
        attrs = attrs_fname.read_text(encoding='utf-8')
        attrs_fname.write_text(attrs.replace('record_start_master_time_us', 'unused'), 'utf-8')
        next(edlio.load(grp_dir).dataset_by_name('sglx-data').read_data())
        check_location(wlist, 1)
        del wlist[:]
        shutil.rmtree(grp_dir / 'sglx-remote')
        next(edlio.load(grp_dir).dataset_by_name('sglx-data').read_data())
        check_location(wlist, 1)
