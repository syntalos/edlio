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

import string
from pathlib import Path

import pytest
import tomlkit as toml

import edlio
from edlio import (
    EDLError,
    EDLGroup,
    EDLDataset,
    EDLDataFile,
    EDLDataPart,
    EDLCollection,
)
from edlio.utils import listify, sanitize_name


def test_sanitize_name_replaces_path_separators() -> None:
    assert sanitize_name('a/b\\c:d') == 'a_b_cd'


def test_sanitize_name_strips_non_printable() -> None:
    # accented/non-ASCII characters are not in string.printable and get dropped
    assert sanitize_name('héllo') == 'hllo'


def test_sanitize_name_none_and_empty() -> None:
    assert sanitize_name(None) is None
    assert sanitize_name('') is None


def test_sanitize_name_falls_back_to_random_when_empty_after_filter() -> None:
    fallback = sanitize_name('日本語')
    assert fallback is not None
    assert len(fallback) == 4
    assert all(c in (string.ascii_uppercase + string.digits) for c in fallback)


def test_listify() -> None:
    assert listify('Jane Doe') == ['Jane Doe']

    src = ['a', 'b']
    assert listify(src) is src
    assert listify(('a', 'b')) == ['a', 'b']
    assert listify(42) == [42]

    assert listify(None) == []
    assert listify('') == []
    assert listify([]) == []


def test_datapart_ordering_and_equality() -> None:
    parts = [EDLDataPart('c', 2), EDLDataPart('a', 0), EDLDataPart('b', 1)]
    parts.sort()
    assert [p.index for p in parts] == [0, 1, 2]
    assert EDLDataPart('x', 1) == EDLDataPart('y', 1)
    assert EDLDataPart('x', 0) < EDLDataPart('y', 1)
    assert EDLDataPart('x', 0) != 'not-a-part'


def test_add_child_propagates_collection_id_and_path() -> None:
    coll = EDLCollection('rec')
    coll.root_path = Path('/tmp/does-not-need-to-exist')

    group = EDLGroup('grp')
    coll.add_child(group)
    assert group.parent is coll
    assert group.collection_id == coll.collection_id
    assert group.root_path == coll.path

    dset = EDLDataset('dd')
    group.add_child(dset)
    assert dset.parent is group
    assert dset.collection_id == coll.collection_id
    assert dset.root_path == group.path


def test_change_name_in_memory_unit() -> None:
    # renaming a unit that was never saved must not raise (no path to move)
    dset = EDLDataset('old')
    dset.change_name('new')
    assert dset.name == 'new'


def test_change_name_on_disk(tmp_path: Path) -> None:
    coll = EDLCollection('rec')
    coll.root_path = tmp_path
    dset = coll.dataset_by_name('old', create=True)
    old_dir = dset.path
    assert old_dir.is_dir()

    dset.change_name('renamed')
    assert dset.name == 'renamed'
    assert dset.path.is_dir()
    assert dset.path.name == 'renamed'
    assert not old_dir.exists()


def test_load_non_edl_directory_raises(tmp_path: Path) -> None:
    with pytest.raises(EDLError):
        edlio.load(tmp_path)


def _write_manifest(path: Path, **fields: object) -> None:
    path.mkdir(parents=True, exist_ok=True)
    with open(path / 'manifest.toml', 'w', encoding='utf-8') as f:
        toml.dump(dict(fields), f)


def test_load_unknown_type_raises(tmp_path: Path) -> None:
    unit_dir = tmp_path / 'weird'
    _write_manifest(unit_dir, format_version='1', type='banana', time_created='2024-01-01 00:00:00')
    with pytest.raises(EDLError):
        edlio.load(unit_dir)


def test_load_unsupported_format_version_raises(tmp_path: Path) -> None:
    unit_dir = tmp_path / 'fromfuture'
    _write_manifest(
        unit_dir, format_version='999', type='dataset', time_created='2024-01-01 00:00:00'
    )
    with pytest.raises(EDLError):
        edlio.load(unit_dir)


def test_read_without_type_association_raises() -> None:
    df = EDLDataFile(None)
    df.parts.append(EDLDataPart('x.bin'))
    with pytest.raises(EDLError):
        df.read()


def test_read_unknown_type_raises() -> None:
    df = EDLDataFile(None, file_type='nonsense')
    df.parts.append(EDLDataPart('x.nonsense'))
    with pytest.raises(EDLError):
        df.read()


def test_tsync_corruption_is_detected(tmp_path: Path, samples_dir: Path) -> None:
    from edlio.dataio.tsyncfile import TSyncFile

    src = samples_dir / 'tsync' / 'syntalos-3.x-valid.tsync'
    raw = bytearray(src.read_bytes())

    # flip a byte deep in the data region; this must trip the block checksum
    # (or terminator) validation rather than silently returning wrong data
    raw[len(raw) // 2] ^= 0xFF
    corrupt = tmp_path / 'corrupt.tsync'
    corrupt.write_bytes(raw)

    with pytest.raises(ValueError):
        TSyncFile(corrupt)


def test_tsync_truncation_is_detected(tmp_path: Path, samples_dir: Path) -> None:
    from edlio.dataio.tsyncfile import TSyncFile, LegacyTSyncFile

    aux = EDLDataFile(tmp_path, file_type='tsync')
    aux.parts.append(EDLDataPart('short.tsync'))
    for sample in ('syntalos-3.x-valid.tsync', 'syntalos-2.x-valid.tsync'):
        raw = (samples_dir / 'tsync' / sample).read_bytes()
        reader = (
            LegacyTSyncFile
            if LegacyTSyncFile.is_legacy(samples_dir / 'tsync' / sample)
            else TSyncFile
        )

        # an empty file, and files cut off in the magic number, the header and its terminator
        for length in (0, 4, 8, 11, 30, 60):
            (tmp_path / 'short.tsync').write_bytes(raw[:length])
            with pytest.raises(ValueError, match='truncated|too long|damaged'):
                reader(tmp_path / 'short.tsync')
            with pytest.raises(ValueError):
                list(aux.read())


def _write_unit_tree(root: Path, states: dict[str, str | None]) -> None:
    """Write a collection 'rec' with a group 'grp' and a dataset 'grp/dset', with the given states."""
    paths = {'rec': ('collection', root / 'rec'), 'grp': ('group', root / 'rec' / 'grp')}
    paths['dset'] = ('dataset', root / 'rec' / 'grp' / 'dset')
    for key, (utype, path) in paths.items():
        fields = {'format_version': '1', 'type': utype, 'time_created': '2026-12-06 08:00:00'}
        if states.get(key):
            fields['state'] = states[key]
        _write_manifest(path, **fields)


def test_unit_state_defaults_to_complete(tmp_path: Path) -> None:
    _write_unit_tree(tmp_path, {})
    coll = edlio.load(tmp_path / 'rec')
    dset = coll.group_by_name('grp').dataset_by_name('dset')
    assert coll.state == 'complete'
    assert dset.state == 'complete'
    assert EDLDataset().state == 'complete'


def test_unit_state_unknown_raises(tmp_path: Path) -> None:
    _write_unit_tree(tmp_path, {'dset': 'banana'})
    with pytest.raises(EDLError, match='unknown state'):
        edlio.load(tmp_path / 'rec')

    with pytest.raises(ValueError):
        EDLDataset().state = 'banana'  # type: ignore[assignment]


def test_unit_state_recording_raises(tmp_path: Path) -> None:
    # a unit of an unfinished recording must not load, even if its parents claim to be complete
    _write_unit_tree(tmp_path, {'dset': 'recording'})
    with pytest.raises(EDLError, match='EDL Doctor'):
        edlio.load(tmp_path / 'rec')
    with pytest.raises(EDLError, match='interrupted'):
        edlio.load(tmp_path / 'rec' / 'grp' / 'dset')

    # we could never load such a unit again, so we must not be able to create one
    dset = EDLDataset('dset')
    with pytest.raises(ValueError, match='recording'):
        dset.state = 'recording'
    assert dset.state == 'complete'


def test_unit_state_recovered_warns_once(tmp_path: Path) -> None:
    import warnings

    _write_unit_tree(tmp_path, {'rec': 'recovered', 'grp': 'recovered', 'dset': 'recovered'})
    with warnings.catch_warnings(record=True) as wlist:
        warnings.simplefilter('always')
        coll = edlio.load(tmp_path / 'rec')
    recovered_warnings = [w for w in wlist if issubclass(w.category, edlio.EDLRecoveredWarning)]
    assert len(recovered_warnings) == 1
    assert 'interrupted recording' in str(recovered_warnings[0].message)

    assert coll.state == 'recovered'
    assert coll.group_by_name('grp').dataset_by_name('dset').state == 'recovered'

    # a recovered unit below a complete one still warns
    _write_unit_tree(tmp_path / 'b', {'dset': 'recovered'})
    with pytest.warns(edlio.EDLRecoveredWarning, match='dset'):
        edlio.load(tmp_path / 'b' / 'rec')


def test_load_relative_and_symlinked_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _write_unit_tree(tmp_path, {})
    rec_dir = tmp_path / 'rec'

    # the name of the unit is the one of its directory, however we got there
    monkeypatch.chdir(rec_dir)
    for path in ('.', 'grp/..', '../rec'):
        coll = edlio.load(path)
        assert coll.name == 'rec'
        assert coll.path == rec_dir
        assert coll.group_by_name('grp').dataset_by_name('dset').path == rec_dir / 'grp' / 'dset'
    monkeypatch.chdir(rec_dir / 'grp')
    assert edlio.load('.').path == rec_dir / 'grp'

    # a link with a different name loads under the name of the link
    link_dir = tmp_path / 'links'
    link_dir.mkdir()
    try:
        (link_dir / 'link_rec').symlink_to(rec_dir, target_is_directory=True)
        (rec_dir / 'grp' / 'link_dset').symlink_to(
            rec_dir / 'grp' / 'dset', target_is_directory=True
        )
    except OSError:
        pytest.skip('Can not create symbolic links here')
    coll = edlio.load(link_dir / 'link_rec')
    assert coll.name == 'link_rec'
    assert coll.path == link_dir / 'link_rec'
    grp = coll.group_by_name('grp')
    assert sorted(d.name for d in grp.datasets) == ['dset', 'link_dset']
    assert grp.dataset_by_name('link_dset').path == link_dir / 'link_rec' / 'grp' / 'link_dset'
    # loading must never move anything around
    assert (rec_dir / 'grp' / 'dset' / 'manifest.toml').is_file()
    assert (rec_dir / 'grp' / 'link_dset').is_symlink()


def test_data_parts_in_subdirectories(tmp_path: Path) -> None:
    dset_dir = tmp_path / 'dset'
    _write_manifest(
        dset_dir,
        format_version='1',
        type='dataset',
        time_created='2026-12-06 08:00:00',
        data={'file_type': 'bin', 'parts': [{'fname': 'run_g0/run_g0_imec0'}, {'fname': 'b.bin'}]},
    )
    dset = edlio.load(dset_dir)
    assert list(dset.data.part_paths()) == [
        dset_dir / 'run_g0' / 'run_g0_imec0',
        dset_dir / 'b.bin',
    ]

    # parts must not point outside of the dataset directory
    for bad_fname in ('../other/x.bin', '/tmp/x.bin', 'a/../../x.bin', '.'):
        _write_manifest(
            dset_dir,
            format_version='1',
            type='dataset',
            time_created='2026-12-06 08:00:00',
            data={'file_type': 'bin', 'parts': [{'fname': bad_fname}]},
        )
        with pytest.raises(EDLError, match='not within the dataset directory'):
            edlio.load(dset_dir)
