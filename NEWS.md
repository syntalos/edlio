Version 0.3.5
-------------
Released: 2026-12-12

### Features:
 * Read the completion state of EDL units
 * Allow data parts in subdirectories of a dataset
 * Add experimental reader for SpikeGLX data

### Bugfixes:
 * Don't require unit keys in extended-pandas JSON files
 * video: Stop at the last timestamp of recovered videos
 * intan: Don't crash on empty time-sync files
 * Check data part paths when writing them as well
 * Keep data paths valid when a dataset is renamed or moved
 * Leave a unit untouched if moving it to another group fails
 * Load units from paths like "." and via renamed symlinks
 * Avoid same-path renames when loading collections
 * tsync: Report truncated files with a proper error
 * intan: Fix reading time-sync data that is split into multiple files
 * intan: Fully set up readers that have no time-sync data
 * intan: Treat empty time-sync files like the video reader does
 * intan: Do not overflow sync sample indices of long recordings
 * intan: Keep sample times if a sync point is past the end of the data
 * video: Warn if a video ends before its timestamps do
 * video: Match each video file with its own timestamp file
 * video: Find the timestamps of each video by name

### Miscellaneous:
 * Tighten OpenCV dependency to ensure AV1 support

### Contributors:
 Matthias Klumpp, caenrigen

Version 0.3.4
-------------
Released: 2026-06-18

### Bugfixes:
 * Import annotations, fixing an issue with older Pint
 * Fix aux-data mediatype serialization on save
 * Properly listify single string/bytes items
 * video: Guard against video length / timesync-data length mismatches
 * dataset: Pass kwargs to aux-data loaders
 * Allow name-changes on not-yet-persisted units

### Miscellaneous:
 * Unconditionally depend on zstandard
 * Add small example how to write an EDL data structure
 * tests: Add tests for writing EDL metadata

Version 0.3.3
-------------
Released: 2026-06-16

### Features:
 * tsync: Provide tolerance values as Pint quantities

### Bugfixes:
 * tsync: Properly read inconsistent tsync files from Syntalos 3.0.0

Version 0.3.2
-------------
Released: 2026-06-12

### Bugfixes:
 * tsync: Parse legacy data all in one class, drop support for ancient files

### Miscellaneous:
 * Update Zarr test data
 * tests: Add sample with AV1 video
 * tests: Convert to using pathlib.Path as well

Version 0.3.1
-------------
Released: 2026-06-06

### Features:
 * Implement support for reading Zarr arrays
 * Support & use pathlib.Path everywhere

### Bugfixes:
 * zarr: Load data from paths with odd URL elements correctly

### Miscellaneous:
 * Add Zarr test data

Version 0.3.0
-------------
Released: 2026-04-01

### Features:
 * Modernize & update type annotations

### Bugfixes:
 * Fix tests to work with more recent versions of pandas
 * Fix datetime.utcfromtimestamp deprecation warning
 * Fix wrong unit when loading video timestamps from an older tsync file
 * Use the right UUID version, if possible
 * More typing fixes, make MyPy stricter
 * typing: Mark package as typed according to PEP 561
 * Ensure Frame.index has no units

### Miscellaneous:
 * Expand README with some brief usage information
 * ci: Test on Python 3.13 and 3.14
 * Add missing dependencies in pyproject.toml, add dev dependencies

### Contributors:
 Matthias Klumpp, Victor Negîrneac

Version 0.2.1
-------------
Released: 2024-10-01

### Features:
 * Accept microsecond-precision video timestamps

### Bugfixes:
 * intan: Load digital input channel even if it has an alternative name

### Documentation:
 * docs: Add project comparison section
 * docs: Expand the ephys reader example

Version 0.2.0
-------------
Released: 2024-02-18

### Features:
 * ci: Test with Python 3.11
 * csv: Allow loading CSV as Pandas dataframe
 * tests: Add JSON/CSV example data
 * Implement support for reading JSON table/array data
 * Bump minimum required Python version

### Bugfixes:
 * Add test dependencies and optional dependencies
 * Modernize type-hints slightly

### Documentation:
 * docs: Add more descriptions to example code
 * docs: Add an example for reading raw tsync files
 * Add readthedocs.yaml file for documentation build
 * docs: Allow JSON for table/array storage

Version 0.1.2
-------------
Released: 2022-08-06

### Features:
 * Switch to tomlkit for TOML read/write support
 * Format code with Black
 * tests: Add example recording in EDL format

### Bugfixes:
 * intan: Don't extrapolate to the beginning
 * intan: Never apply the initial offset twice

Version 0.1.1
-------------
Released: 2021-12-16

### Bugfixes:
  * Print bad tsync format version in case there was a mismatch
  * Make sure the wheel build always contains dependency data
  * Always explicitly specify encoding when opening text files
  * intan: Offset-correct raw time vector if we did not have enough sync points

Version 0.1.0
-------------
Released: 2021-05-18

### Notes:
  * Initial release
