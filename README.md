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
python3 run.py --rows 10000000 --runs 7
python3 run.py --rows 100000000 --runs 3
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
The default comparison uses one aggregation loop per implementation. Go runs
with `GOMAXPROCS=1`.
The reported time includes file I/O, parsing, aggregation, sorting, and output.
The runner compares output from every timed run and reports median wall time
and the highest peak RSS. Generated files and tool caches are temporary.

## Parallel Rinzu

The sequential program is in `main.rinzu`. The Worker implementation has its
own entry point in `parallel.rinzu`.

The main domain reads the file and forms batches of roughly 6 MiB, ending at a
row boundary. Each `spawn` call runs the existing Rinzu parser on a batch in a
Worker Domain. A Worker returns immutable station totals. Main merges the
minimum, maximum, sum, and count for each station before rounding its mean.
Main also processes a batch when the oldest Worker is still running.

Pass `--rinzu-workers` to time the sequential and parallel Rinzu modes. Repeat
the option to compare several Worker limits from 1 to 8. The runner uses Go to
generate data and reference output. The timed aggregation runs use Rinzu.

```sh
python3 run.py --rows 100000000 --runs 5 --rinzu-workers 8
python3 run.py --rows 1000000000 --runs 2 --rinzu-workers 8
```

To build and run the parallel program directly:

```sh
rinzu build parallel.rinzu --output ./one-billion-rows-parallel
./one-billion-rows-parallel --workers 8 measurements.txt
```

### Parallel results

> Reproducing these parallel results requires Rinzu v0.6.2 or later.

Measured on an Apple M1 (arm64) with 16 GB RAM and macOS 27.2.1 using eight
Workers and 6 MiB batches. The development toolchain was based on Rinzu commit
`5f8fd9af` with compiler and SDK optimizations. Every run matched the reference
output. Wall times are medians, and peak RSS is the highest observed for each
input.

| Rows        | Input size (bytes) | Runs | Wall time |  Peak RSS |
| ----------- | -----------------: | ---: | --------: | --------: |
| 100 million |      1,828,419,075 |    5 |   2.116 s | 156.3 MiB |
| 1 billion   |     18,284,000,898 |    2 |  22.403 s | 173.0 MiB |

## Reference run

The host was an Apple M1 Mac (arm64) with 16 GB RAM and macOS 27.2.1. The
benchmarks used the built-in synthetic data, the official Rinzu v0.6.1
toolchain, Go 1.27.4, and Dart 3.13.2. All three implementations produced
identical aggregation output on every timed run.

Each result shows median wall time and the highest peak RSS across the listed
runs. The one-billion-row file exceeded the host's RAM. That measurement used
one timed run per language in Rinzu, Go, and Dart order.

| Rows        | Input size (bytes) | Runs per language |              Rinzu |                 Go |                 Dart |
| ----------- | -----------------: | ----------------: | -----------------: | -----------------: | -------------------: |
| 10 million  |        182,851,774 |                 7 |  0.801 s / 8.0 MiB |  0.467 s / 4.1 MiB |   1.101 s / 14.9 MiB |
| 100 million |      1,828,419,075 |                 3 |  7.905 s / 8.3 MiB |  4.592 s / 4.1 MiB |  10.901 s / 14.9 MiB |
| 1 billion   |     18,284,000,898 |                 1 | 81.753 s / 7.2 MiB | 47.739 s / 4.1 MiB | 110.787 s / 14.9 MiB |

## License

This project uses the Apache License, Version 2.0, matching the original
challenge. [License text](LICENSE.txt)
