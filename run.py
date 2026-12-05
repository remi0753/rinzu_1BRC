#!/usr/bin/env python3
import argparse
import os
from pathlib import Path
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import time


SOURCE = Path(__file__).resolve().parent


def command(args, env, directory):
    return subprocess.run(args, cwd=directory, env=env, capture_output=True)


def checked(args, env, directory):
    result = command(args, env, directory)
    if result.returncode != 0:
        detail = (
            (result.stderr or result.stdout).decode(errors="replace").strip()[-4096:]
        )
        raise RuntimeError(f"{args[0]} failed ({result.returncode}):\n{detail}")
    return result


def executable(name):
    path = shutil.which(str(name))
    if path is None:
        raise RuntimeError(f"executable not found: {name}")
    return Path(path).resolve()


def build(args, env, work):
    tools = {
        "Rinzu": executable(args.rinzu),
        "Go": executable("go"),
    }
    if not args.rinzu_workers:
        tools["Dart"] = executable("dart")
    for language, tool in tools.items():
        flag = "version" if language == "Go" else "--version"
        version = checked([tool, flag], env, work)
        print(
            f"{language}: {(version.stdout + version.stderr).decode().strip()}",
            flush=True,
        )

    rinzu = work / "rinzu"
    go = work / "go"
    checked(
        [tools["Rinzu"], "build", SOURCE / "main.rinzu", "--output", rinzu],
        env,
        work,
    )
    checked(
        [
            tools["Go"],
            "build",
            "-pgo=off",
            "-trimpath",
            "-o",
            go,
            SOURCE / "main.go",
        ],
        env,
        work,
    )
    programs = {"Rinzu": (rinzu,)}
    if args.rinzu_workers:
        parallel = work / "rinzu-parallel"
        checked(
            [tools["Rinzu"], "build", SOURCE / "parallel.rinzu", "--output", parallel],
            env,
            work,
        )
        for workers in args.rinzu_workers:
            unit = "worker" if workers == 1 else "workers"
            programs[f"Rinzu ({workers} {unit})"] = (
                parallel,
                "--workers",
                str(workers),
            )
    else:
        dart = work / "dart"
        checked(
            [
                tools["Dart"],
                "--suppress-analytics",
                "compile",
                "exe",
                SOURCE / "main.dart",
                "-o",
                dart,
            ],
            env,
            work,
        )
        programs.update(Go=(go,), Dart=(dart,))
    return programs, go


def verify_examples(programs, env, work, parallel=False):
    fixture = work / "fixture.txt"
    long_name = "W" * 100
    # The first byte of the emoji lands at byte 65,535.
    rows = (
        b"A;0.0\n" * (65536 // 6)
        + (
            "abc🌦;9.9\n"
            "Bounds;-99.9\nBounds;99.9\n"
            "Negative;-0.1\nNegative;-0.2\nNegative;-0.2\n"
            "TieNegative;-0.1\nTieNegative;-0.0\n"
            "TiePositive;0.0\nTiePositive;0.1\n"
            f"{long_name};1.0\n"
            "🌦;3.0\n\ue000;4.0\n\ufeffZ;5.0"
        ).encode()
    )
    expected = (
        "{A=0.0/0.0/0.0, Bounds=-99.9/0.0/99.9, Negative=-0.2/-0.2/-0.1, "
        "TieNegative=-0.1/0.0/0.0, TiePositive=0.0/0.1/0.1, "
        f"{long_name}=1.0/1.0/1.0, abc🌦=9.9/9.9/9.9, "
        "🌦=3.0/3.0/3.0, \ue000=4.0/4.0/4.0, \ufeffZ=5.0/5.0/5.0}\n"
    ).encode()
    valid_examples = [(b"", b"{}\n"), (rows, expected)]
    if parallel:
        # Exercise batch splitting and reduction with repeated UTF-8 station names.
        block = "Loop;-0.1\nLoop;0.0\nStation🌦;3.0\nStation🌦;-1.0\n".encode()
        data = block * (20 * 2**20 // len(block)) + b"Loop;0.1"
        expected = "{Loop=-0.1/0.0/0.1, Station🌦=-1.0/1.0/3.0}\n".encode()
        valid_examples.append((data, expected))
    for data, output in valid_examples:
        fixture.write_bytes(data)
        for language, program in programs.items():
            if checked([*program, fixture], env, work).stdout != output:
                raise RuntimeError(
                    f"{language} returned incorrect output for a verification input"
                )

    for data in (
        b"A;1.z\n",
        b"A;0.\x80\n",
        b"A;B;-12.3\n",
        b"A;1.0\nA;B;1.0",
        b"\xff;1.0\n",
        b"A" * 107 + b";1.0\n",
    ):
        fixture.write_bytes(data)
        for language, program in programs.items():
            result = command([*program, fixture], env, work)
            if result.returncode == 0 or result.stdout:
                raise RuntimeError(f"{language} did not reject an invalid row")


def measure(program, input_path, env, work):
    with (
        tempfile.TemporaryFile(dir=work) as stdout,
        tempfile.TemporaryFile(dir=work) as stderr,
    ):
        start = time.perf_counter()
        with subprocess.Popen(
            [*program, input_path], cwd=work, env=env, stdout=stdout, stderr=stderr
        ) as child:
            try:
                _, status, usage = os.wait4(child.pid, 0)
            except BaseException:
                child.kill()
                child.wait()
                raise
            child.returncode = os.waitstatus_to_exitcode(status)
            elapsed = time.perf_counter() - start
        if child.returncode != 0:
            stderr.seek(0)
            detail = stderr.read().decode(errors="replace").strip()[-4096:]
            raise RuntimeError(
                f"{program[0].name} failed ({child.returncode}):\n{detail}"
            )
        stdout.seek(0)
        # macOS reports bytes and Linux reports KiB.
        unit = 1 if sys.platform == "darwin" else 1024
        return elapsed, usage.ru_maxrss * unit, stdout.read()


def benchmark(args, programs, go, env, work):
    if args.input is None:
        rows = args.rows if args.rows is not None else 10_000_000
        input_path = work / "measurements.txt"
        print(f"Generating {rows:,} rows", flush=True)
        expected = checked([go, "--generate", str(rows), input_path], env, work).stdout
    else:
        rows = None
        input_path = args.input.resolve(strict=True)
        if args.expected is not None:
            expected = args.expected.read_bytes()
        else:
            expected = checked([go, input_path], env, work).stdout

    size = input_path.stat().st_size
    print(f"Input: {size:,} bytes. Scanning it once before timing.", flush=True)
    with input_path.open("rb") as source:
        for _ in iter(lambda: source.read(1024 * 1024), b""):
            pass

    languages = list(programs)
    observations = {language: [] for language in languages}
    for index in range(args.runs):
        rotate = index % len(languages)
        for language in languages[rotate:] + languages[:rotate]:
            print(
                f"Run {index + 1}/{args.runs}: {language}", file=sys.stderr, flush=True
            )
            elapsed, rss, output = measure(programs[language], input_path, env, work)
            if output != expected:
                raise RuntimeError(f"{language} output differs on run {index + 1}")
            observations[language].append((elapsed, rss))
            print(
                f"  {elapsed:.3f} s, {rss / 2**20:.1f} MiB peak RSS",
                file=sys.stderr,
                flush=True,
            )

    label_width = max(10, *(len(language) for language in languages))
    heading = f"\n{'Language':<{label_width}}{'Median (s)':>13}{'Peak RSS (MiB)':>18}{'MiB/s':>11}"
    print(heading + ("    M rows/s" if rows else ""))
    for language, values in observations.items():
        elapsed = statistics.median(value[0] for value in values)
        rss = max(value[1] for value in values)
        rate = f"{rows / 1_000_000 / elapsed:12.2f}" if rows else ""
        print(
            f"{language:<{label_width}}{elapsed:13.3f}{rss / 2**20:18.1f}{size / 2**20 / elapsed:11.1f}{rate}"
        )


def positive(text):
    number = int(text)
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


def worker_count(text):
    count = positive(text)
    if count > 8:
        raise argparse.ArgumentTypeError("must be at most 8")
    return count


def main():
    parser = argparse.ArgumentParser(
        description="Compare 1BRC AOT executables on the same input."
    )
    parser.add_argument(
        "--rinzu",
        default=os.environ.get("RINZU", "rinzu"),
        help="path to the Rinzu CLI",
    )
    source = parser.add_mutually_exclusive_group()
    source.add_argument(
        "--rows", type=positive, help="generate this many rows (default: 10000000)"
    )
    source.add_argument(
        "--input", type=Path, help="use an existing 1BRC measurements.txt"
    )
    parser.add_argument("--expected", type=Path, help="reference output for --input")
    parser.add_argument(
        "--runs", type=positive, default=3, help="timed runs per language (default: 3)"
    )
    parser.add_argument(
        "--rinzu-workers",
        type=worker_count,
        action="append",
        metavar="N",
        help="compare sequential Rinzu with N workers; repeat for multiple counts",
    )
    parser.add_argument(
        "--check-only", action="store_true", help="build and verify small fixtures"
    )
    args = parser.parse_args()
    if args.rows is not None and args.rows > 1_000_000_000:
        parser.error("--rows must be at most 1000000000")
    if args.expected is not None and args.input is None:
        parser.error("--expected requires --input")
    if sys.platform not in ("darwin", "linux"):
        parser.error("peak RSS collection requires macOS or Linux")

    print(
        f"Host: {platform.system()} {platform.release()} {platform.machine()}",
        flush=True,
    )
    with tempfile.TemporaryDirectory(prefix="rinzu-1brc-") as directory:
        work = Path(directory)
        for name in ("tmp", "rinzu-cache", "go-cache", "go-path", "dart-config"):
            (work / name).mkdir()
        env = dict(
            os.environ,
            LC_ALL="C",
            TMPDIR=str(work / "tmp"),
            RINZU_CACHE_DIR=str(work / "rinzu-cache"),
            GOCACHE=str(work / "go-cache"),
            GOPATH=str(work / "go-path"),
            GOENV="off",
            GOFLAGS="",
            GO111MODULE="off",
            CGO_ENABLED="0",
            GOMAXPROCS="1",
            GOTOOLCHAIN="local",
            GOTELEMETRY="off",
            XDG_CONFIG_HOME=str(work / "dart-config"),
        )
        programs, go = build(args, env, work)
        verify_examples(programs, env, work, parallel=bool(args.rinzu_workers))
        print("Verified all benchmark configurations against the fixtures.", flush=True)
        if not args.check_only:
            benchmark(args, programs, go, env, work)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError) as error:
        sys.exit(str(error))
