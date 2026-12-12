# -*- coding: utf-8 -*-
#
# Copyright (C) 2025-2026 Matthias Klumpp <matthias@tenstral.net>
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

from pathlib import Path

import pytest
import tomlkit as toml

import edlio
from edlio import EDLDataFile, EDLDataPart


def _build_collection(root: Path) -> edlio.EDLCollection:
    coll = edlio.EDLCollection('myrec')
    coll.root_path = root
    coll.generator_id = 'edlio-tests/1.0'
    coll.attributes['subject_id'] = 'mouse01'

    videos = coll.group_by_name('videos', create=True)
    dset = videos.dataset_by_name('camera', create=True)

    # main data: a video, identified by a media type
    dset.data.media_type = 'video/x-matroska'
    _, video_path = dset.data.new_part('camera.mkv')
    video_path.write_bytes(b'not-a-real-video')

    # aux data: a tsync file, identified by a *file type* (different kind than
    # the main data - this is what regressed bug #1 in _serialize_data_md)
    aux = EDLDataFile(dset.path, file_type='tsync')
    _, tsync_path = aux.new_part('camera.tsync')
    tsync_path.write_bytes(b'not-a-real-tsync')
    dset.add_aux_data(aux)

    return coll


def test_create_and_save_roundtrip(tmp_path: Path) -> None:
    coll = _build_collection(tmp_path)

    # this must not raise: aux data of a different type-kind than the main data
    # previously made save() crash because a None media_type was serialized.
    coll.save()

    # a collection's root_path is its parent, so it lives in <root>/<name>
    reloaded = edlio.load(tmp_path / 'myrec')
    assert isinstance(reloaded, edlio.EDLCollection)
    assert reloaded.generator_id == 'edlio-tests/1.0'
    assert reloaded.attributes.get('subject_id') == 'mouse01'
    assert reloaded.collection_id == coll.collection_id

    dset = reloaded.group_by_name('videos').dataset_by_name('camera')
    assert dset is not None

    # main data survived
    assert dset.data.media_type == 'video/x-matroska'
    assert [str(p.fname) for p in dset.data.parts] == ['camera.mkv']

    # aux data survived with its own file_type intact (regression guard, bug #1)
    assert len(dset.aux_data) == 1
    assert dset.aux_data[0].file_type == 'tsync'
    assert dset.aux_data[0].media_type is None
    assert [str(p.fname) for p in dset.aux_data[0].parts] == ['camera.tsync']


def test_new_part_works_on_freshly_created_dataset(tmp_path: Path) -> None:
    # A dataset created via *_by_name(create=True) should have a usable base
    # path so that data.new_part() resolves to a concrete on-disk location.
    coll = edlio.EDLCollection('rec')
    coll.root_path = tmp_path
    dset = coll.dataset_by_name('numbers', create=True)

    _, path = dset.data.new_part('values.csv')
    assert path == dset.path / 'values.csv'
    assert list(dset.data.part_paths()) == [dset.path / 'values.csv']


def test_parts_in_subdirectories_roundtrip(tmp_path: Path) -> None:
    coll = edlio.EDLCollection('rec')
    coll.root_path = tmp_path
    dset = coll.dataset_by_name('numbers', create=True)

    _, path = dset.data.new_part(Path('run0') / 'values.csv')
    assert path == dset.path / 'run0' / 'values.csv'
    aux = EDLDataFile(dset.path, file_type='tsync')
    aux.new_part('sync/values.tsync')
    dset.add_aux_data(aux)
    coll.save()

    # the manifest always uses a slash as separator
    mf = toml.loads((dset.path / 'manifest.toml').read_text(encoding='utf-8'))
    assert mf['data']['parts'][0]['fname'] == 'run0/values.csv'
    assert mf['data_aux'][0]['parts'][0]['fname'] == 'sync/values.tsync'

    reloaded = edlio.load(tmp_path / 'rec').dataset_by_name('numbers')
    assert list(reloaded.data.part_paths()) == [dset.path / 'run0' / 'values.csv']
    assert list(reloaded.aux_data[0].part_paths()) == [dset.path / 'sync' / 'values.tsync']


def test_parts_outside_of_dataset_are_rejected(tmp_path: Path) -> None:
    coll = edlio.EDLCollection('rec')
    coll.root_path = tmp_path
    dset = coll.dataset_by_name('numbers', create=True)

    # we would refuse to load such a dataset, so we must not write one
    for bad_fname in ('../escape.csv', str(tmp_path / 'abs.csv'), 'a/../../x.csv', '.'):
        with pytest.raises(ValueError, match='within the dataset directory'):
            dset.data.new_part(bad_fname)
    assert dset.data.parts == []

    dset.data.file_type = 'csv'
    dset.data.parts.append(EDLDataPart('../escape.csv'))
    with pytest.raises(edlio.EDLError, match='not within the dataset directory'):
        dset.save()


def test_data_paths_follow_renamed_units(tmp_path: Path) -> None:
    coll = _build_collection(tmp_path)
    coll.save()
    coll = edlio.load(tmp_path / 'myrec')
    videos = coll.group_by_name('videos')
    dset = videos.dataset_by_name('camera')

    def check_paths() -> None:
        assert list(dset.data.part_paths()) == [dset.path / 'camera.mkv']
        assert list(dset.aux_data[0].part_paths()) == [dset.path / 'camera.tsync']
        assert (dset.path / 'camera.mkv').read_bytes() == b'not-a-real-video'
        assert (dset.path / 'camera.tsync').read_bytes() == b'not-a-real-tsync'

    check_paths()
    dset.change_name('cam-renamed')
    assert dset.path == tmp_path / 'myrec' / 'videos' / 'cam-renamed'
    check_paths()
    videos.change_name('vids')
    assert dset.path == tmp_path / 'myrec' / 'vids' / 'cam-renamed'
    check_paths()
    coll.change_name('otherrec')
    assert dset.path == tmp_path / 'otherrec' / 'vids' / 'cam-renamed'
    check_paths()

    # moving the dataset to another group works the same way
    coll.group_by_name('other', create=True).add_child(dset)
    assert dset.path == tmp_path / 'otherrec' / 'other' / 'cam-renamed'
    check_paths()


def test_custom_data_paths_survive_rename(tmp_path: Path) -> None:
    coll = edlio.EDLCollection('rec')
    coll.root_path = tmp_path
    dset = coll.dataset_by_name('numbers', create=True)

    # data that was deliberately placed outside of the dataset stays where it is
    custom_dir = tmp_path / 'custom'
    dset.data = EDLDataFile(custom_dir, file_type='csv')
    dset.data.new_part('values.csv')
    aux = EDLDataFile(custom_dir, file_type='tsync')
    aux.new_part('values.tsync')
    dset.add_aux_data(aux)

    dset.change_name('renamed')
    assert list(dset.data.part_paths()) == [custom_dir / 'values.csv']
    assert list(aux.part_paths()) == [custom_dir / 'values.tsync']


def test_add_child_moves_unit_between_groups(tmp_path: Path) -> None:
    coll = _build_collection(tmp_path)
    coll.save()
    videos = coll.group_by_name('videos')
    other = coll.group_by_name('other', create=True)
    dset = videos.dataset_by_name('camera')

    other.add_child(dset)
    assert dset.parent is other
    assert list(videos.children) == []
    assert list(other.children) == [dset]
    assert not (videos.path / 'camera').exists()
    assert (other.path / 'camera' / 'camera.mkv').is_file()

    # adding it again does nothing
    other.add_child(dset)
    assert list(other.children) == [dset]


def test_add_child_failure_keeps_child_intact(tmp_path: Path) -> None:
    coll = _build_collection(tmp_path)
    coll.save()
    videos = coll.group_by_name('videos')
    dset = videos.dataset_by_name('camera')

    # a different dataset with the same name already exists in the target group
    other = coll.group_by_name('other', create=True)
    existing = other.dataset_by_name('camera', create=True)

    with pytest.raises(ValueError, match='already exists'):
        other.add_child(dset)
    assert dset.parent is videos
    assert dset.path == videos.path / 'camera'
    assert list(videos.children) == [dset]
    assert list(other.children) == [existing]
    assert list(dset.data.part_paths()) == [videos.path / 'camera' / 'camera.mkv']
    assert (videos.path / 'camera' / 'camera.mkv').is_file()

    # a new unit that was never saved must not shadow an existing one either
    with pytest.raises(ValueError, match='already exists'):
        videos.add_child(edlio.EDLDataset('camera'))
    assert list(videos.children) == [dset]


def test_save_dataset_without_parts_omits_data(tmp_path: Path) -> None:
    coll = edlio.EDLCollection('rec')
    coll.root_path = tmp_path
    coll.dataset_by_name('empty', create=True)
    coll.save()

    reloaded = edlio.load(tmp_path / 'rec')
    dset = reloaded.dataset_by_name('empty')
    assert dset is not None
    assert dset.data.parts == []


def test_state_roundtrip(tmp_path: Path) -> None:
    coll = _build_collection(tmp_path)
    coll.state = 'recovered'
    coll.save()

    mf = toml.loads((tmp_path / 'myrec' / 'manifest.toml').read_text(encoding='utf-8'))
    assert mf['state'] == 'recovered'
    # complete units do not write a state at all
    mf = toml.loads((tmp_path / 'myrec' / 'videos' / 'manifest.toml').read_text(encoding='utf-8'))
    assert 'state' not in mf

    with pytest.warns(edlio.EDLRecoveredWarning):
        reloaded = edlio.load(tmp_path / 'myrec')
    assert reloaded.state == 'recovered'
    assert reloaded.group_by_name('videos').state == 'complete'


def test_resave_keeps_file_and_media_type(samples_dir: Path, tmp_path: Path) -> None:
    import shutil

    # Syntalos writes JSON data as file_type 'json.zst' plus media_type 'application/zstd',
    # and the media type alone does not tell which reader to use
    shutil.copytree(samples_dir / 'jsoncsv1', tmp_path / 'jsoncsv1')
    edlio.load(tmp_path / 'jsoncsv1').save()

    mf = toml.loads(
        (tmp_path / 'jsoncsv1' / 'numbers-json' / 'manifest.toml').read_text(encoding='utf-8')
    )
    assert mf['data']['file_type'] == 'json.zst'
    assert mf['data']['media_type'] == 'application/zstd'

    dset = edlio.load(tmp_path / 'jsoncsv1').dataset_by_name('numbers-json')
    assert dset.data.file_type == 'json.zst'
    assert len(next(dset.read_data())) > 0


def test_save_part_with_str_fname(tmp_path: Path) -> None:
    coll = edlio.EDLCollection('rec')
    coll.root_path = tmp_path
    dset = coll.dataset_by_name('numbers', create=True)
    dset.data.new_part('values.csv')
    dset.data.parts[0].fname = 'other.csv'  # type: ignore[assignment]
    coll.save()

    reloaded = edlio.load(tmp_path / 'rec').dataset_by_name('numbers')
    assert list(reloaded.data.part_paths()) == [dset.path / 'other.csv']
