# Rinzu 1BRC

The One Billion Row Challenge implemented in Rinzu, Go, and Dart. Each program
reads UTF-8 `station;temperature` rows and prints the minimum, mean, and maximum
temperature per station in Java string order. Temperatures are stored in integer
tenths, with halfway means rounded toward positive infinity.
[Original challenge by Gunnar Morling](https://github.com/gunnarmorling/1brc)

## Requirements

- macOS or Linux with a supported Rinzu native toolchain.
- Python 3.10 or newer, Go, and the Dart SDK.
- A Rinzu development build with `rinzu.bytes.readInt64LE` in the standard SDK.
  This API requires a checkout newer than the published Rinzu 0.6.0 source.
  [Rinzu source](https://github.com/remi0753/rinzu)

To build the CLI, run `cargo build --locked -p rinzu-driver --bin rinzu` in a
compatible Rinzu source checkout. This produces `target/debug/rinzu`.

## Run the comparison

From this repository, point `RINZU` at the CLI or use `--rinzu /path/to/rinzu`.

```sh
export RINZU=/path/to/rinzu/target/debug/rinzu
python3 run.py --check-only
python3 run.py --rows 10000000
python3 run.py --rows 1000000000 --runs 1
```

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

Apple M1 (arm64), synthetic input, Rinzu development commit `c7c2272f`,
Go 1.27.4, and Dart 3.13.2. Times are medians.

| Implementation | 10 million rows (7 runs) | 100 million rows (3 runs) | Peak RSS at 100 million rows |
| -------------- | -----------------------: | ------------------------: | ---------------------------: |
| Rinzu          |                  0.797 s |                   7.913 s |                      8.0 MiB |
| Go             |                  0.476 s |                   4.759 s |                      4.1 MiB |
| Dart           |                  1.118 s |                  11.041 s |                     14.9 MiB |

## License

This project uses the Apache License, Version 2.0, matching the original
challenge. [License text](LICENSE.txt)
