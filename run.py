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
LANGUAGES = ("Rinzu", "Go", "Dart")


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
        "Dart": executable("dart"),
    }
    for language, tool in tools.items():
        flag = "version" if language == "Go" else "--version"
        version = checked([tool, flag], env, work)
        print(
            f"{language}: {(version.stdout + version.stderr).decode().strip()}",
            flush=True,
        )

    programs = {language: work / language.lower() for language in LANGUAGES}
    checked(
        [tools["Rinzu"], "build", SOURCE / "main.rinzu", "--output", programs["Rinzu"]],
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
            programs["Go"],
            SOURCE / "main.go",
        ],
        env,
        work,
    )
    checked(
        [
            tools["Dart"],
            "--suppress-analytics",
            "compile",
            "exe",
            SOURCE / "main.dart",
            "-o",
            programs["Dart"],
        ],
        env,
        work,
    )
    return programs


def verify_examples(programs, env, work):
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
    for data, output in [(b"", b"{}\n"), (rows, expected)]:
        fixture.write_bytes(data)
        for language, program in programs.items():
            if checked([program, fixture], env, work).stdout != output:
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
            result = command([program, fixture], env, work)
            if result.returncode == 0 or result.stdout:
                raise RuntimeError(f"{language} did not reject an invalid row")


def measure(program, input_path, env, work):
    with (
        tempfile.TemporaryFile(dir=work) as stdout,
        tempfile.TemporaryFile(dir=work) as stderr,
    ):
        start = time.perf_counter()
        with subprocess.Popen(
            [program, input_path], cwd=work, env=env, stdout=stdout, stderr=stderr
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
            raise RuntimeError(f"{program.name} failed ({child.returncode}):\n{detail}")
        stdout.seek(0)
        # macOS reports bytes and Linux reports KiB.
        unit = 1 if sys.platform == "darwin" else 1024
        return elapsed, usage.ru_maxrss * unit, stdout.read()


def benchmark(args, programs, env, work):
    if args.input is None:
        rows = args.rows if args.rows is not None else 10_000_000
        input_path = work / "measurements.txt"
        print(f"Generating {rows:,} rows", flush=True)
        expected = checked(
            [programs["Go"], "--generate", str(rows), input_path], env, work
        ).stdout
    else:
        rows = None
        input_path = args.input.resolve(strict=True)
        if args.expected is not None:
            expected = args.expected.read_bytes()
        else:
            expected = checked([programs["Go"], input_path], env, work).stdout

    size = input_path.stat().st_size
    print(f"Input: {size:,} bytes. Scanning it once before timing.", flush=True)
    with input_path.open("rb") as source:
        for _ in iter(lambda: source.read(1024 * 1024), b""):
            pass

    observations = {language: [] for language in LANGUAGES}
    for index in range(args.runs):
        rotate = index % len(LANGUAGES)
        for language in LANGUAGES[rotate:] + LANGUAGES[:rotate]:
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

    print(
        "\nLanguage     Median (s)    Peak RSS (MiB)      MiB/s"
        + ("    M rows/s" if rows else "")
    )
    for language, values in observations.items():
        elapsed = statistics.median(value[0] for value in values)
        rss = max(value[1] for value in values)
        rate = f"{rows / 1_000_000 / elapsed:12.2f}" if rows else ""
        print(
            f"{language:<10}{elapsed:13.3f}{rss / 2**20:18.1f}{size / 2**20 / elapsed:11.1f}{rate}"
        )


def positive(text):
    number = int(text)
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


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
        programs = build(args, env, work)
        verify_examples(programs, env, work)
        print("Verified all three implementations against the fixtures.", flush=True)
        if not args.check_only:
            benchmark(args, programs, env, work)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError) as error:
        sys.exit(str(error))
