# Rinzu 1BRC

The One Billion Row Challenge implemented in Rinzu, Go, and Dart. Each program
reads UTF-8 `station;temperature` rows and prints the minimum, mean, and maximum
temperature per station in Java string order. Temperatures are stored in integer
tenths, with halfway means rounded toward positive infinity.
[Original challenge by Gunnar Morling](https://github.com/gunnarmorling/1brc)

## Requirements

- Apple Silicon macOS or x86-64 Linux with glibc and the native build tools
  required by Rinzu. [Rinzu installation guide](https://github.com/remi0753/rinzu/blob/v0.6.1/docs/getting-started/installation.md)
- Python 3.10 or newer, Go, and the Dart SDK.
- Rinzu 0.6.1 or later.

Download the toolchain archive and its checksum for your host. Verify the
archive, extract the full bundle, and add its `bin/` directory to `PATH`. Use
`rinzu doctor` to check the installation. [Rinzu 0.6.1 release](https://github.com/remi0753/rinzu/releases/tag/v0.6.1) ·
[Checksum and bundle instructions](https://github.com/remi0753/rinzu/blob/v0.6.1/docs/tooling/distribution.md#export-the-toolchain)

## Run the comparison

From this repository, run the following with `rinzu` on `PATH`.

```sh
python3 run.py --check-only
python3 run.py --rows 10000000
python3 run.py --rows 1000000000 --runs 1
```

To select a different installed CLI, set `RINZU` or pass `--rinzu /path/to/rinzu`.

The generator uses a fixed seed and 413 synthetic stations. Allow about 19 GB
of free temporary space for one billion rows. To use an existing dataset, pass
`--input /path/to/measurements.txt`. Add `--expected /path/to/reference.out` to
check against your own reference. The runner uses Go's output as the reference
when none is supplied for an external dataset.

The runner builds native executables, verifies small fixtures, reads the input
once to warm the file cache, and then times the programs in rotating order.
Each implementation uses one aggregation loop. Go runs with `GOMAXPROCS=1`.
The reported time includes file I/O, parsing, aggregation, sorting, and output.
The runner compares output from every timed run and reports median wall time
and the highest peak RSS. Generated files and tool caches are temporary.

## Reference run

Apple M1 (arm64), synthetic input, Rinzu commit `c7c2272f`, Go 1.27.4, and
Dart 3.13.2. Times are medians.
[Rinzu revision used for this run](https://github.com/remi0753/rinzu/commit/c7c2272ff5af98ef7bfe3fc29328d540eed7dd54)

| Implementation | 10 million rows (7 runs) | 100 million rows (3 runs) | Peak RSS at 100 million rows |
| -------------- | -----------------------: | ------------------------: | ---------------------------: |
| Rinzu          |                  0.797 s |                   7.913 s |                      8.0 MiB |
| Go             |                  0.476 s |                   4.759 s |                      4.1 MiB |
| Dart           |                  1.118 s |                  11.041 s |                     14.9 MiB |

## License

This project uses the Apache License, Version 2.0, matching the original
challenge. [License text](LICENSE.txt)
