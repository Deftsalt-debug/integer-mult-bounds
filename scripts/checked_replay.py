"""Run a retained verifier without changing its archived source or receipts.

Usage: python3 -B scripts/checked_replay.py path/to/command [arguments...]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import struct
import subprocess
import sys
import tempfile
import unicodedata


# Keep the historical frontier drivers byte-for-byte intact. Check their
# stage-zero inventories before giving control to the pinned Bash scripts.
PACKAGES = {
    'verify_frontier531.py': 'e8-bit-carrier-skeleton',
    'verify_frontier535.py': 'e8-bit-carrier-skeleton',  # via #531
    'verify_frontier588.py': 'e8-bit-r420',
    'verify_frontier596.py': 'e8-bit-r420',
    'verify_frontier617.py': 'e8-bit-r420',
    'verify_frontier626.py': 'e8-bit-r420',
    'verify_frontier741.py': 'e8-bit-p111-tuned',
    'verify_frontier799.py': 'e8-bit-p111-tuned',  # cold replay via #741
}


def package_files(directory: Path):
    # Inspect entries without following links or opening e.g. a named pipe.
    # Unlike rglob(), iterdir() propagates errors reading a directory.
    for member in directory.iterdir():
        mode = member.lstat().st_mode
        if stat.S_ISDIR(mode):
            yield from package_files(member)
        elif stat.S_ISREG(mode):
            yield member
        else:
            raise ValueError(f'Unsupported package entry: {member}')


def check_inventory(package: Path) -> None:
    if package.is_symlink():
        raise ValueError(f'Package must be a directory, not a symlink: {package}')
    manifest = package / 'MANIFEST.sha256'
    actual = {p.relative_to(package).as_posix() for p in package_files(package)
              if p != manifest and '__pycache__' not in p.parent.relative_to(package).parts}
    listed = set()
    for line in manifest.read_text().splitlines():
        digest, path = line.split('  ', 1)
        if path not in actual:
            raise FileNotFoundError(f'Missing package file: {path}')
        if path in listed or hashlib.sha256((package / path).read_bytes()).hexdigest() != digest:
            raise ValueError(f'Manifest mismatch: {path}')
        listed.add(path)
    if not listed or actual != listed:
        raise ValueError(f'Unexpected package inventory: {sorted(actual ^ listed)}')


def folded_name(path: Path) -> str:
    return unicodedata.normalize('NFD', path.name.casefold())


def source_root(script: Path) -> Path:
    # Covers scripts/, research/<package>/ and references/copied-fixed/pr44/
    # in the maintained checkout and in separately extracted source trees.
    for directory in script.parents:
        if folded_name(directory) in ('scripts', 'research', 'references'):
            return directory.parent
    raise ValueError(f'Cannot identify the source tree for {script}')


def fresh_output(path: Path, source: Path) -> None:
    resolved = path.resolve()
    # mkdir(parents=True) also creates missing components before a '..',
    # even if resolving the final path would hide that in-tree write.
    if (path.is_symlink() or resolved.exists()
            or any(p.name == '..' and not p.parent.is_dir() for p in path.parents)
            or any(p.exists() and p.samefile(source) for p in resolved.parents)):
        raise ValueError(f'Use a new output path outside {source}: {path}')


def same_destination(left: Path, right: Path) -> bool:
    # A child may create both directories before writing its summary. Compare
    # missing components conservatively, then use identity for existing parents.
    left, right = left.resolve(), right.resolve()
    while not left.exists() and not right.exists():
        if folded_name(left) != folded_name(right):
            return False
        left, right = left.parent, right.parent
    return left.exists() and right.exists() and left.samefile(right)


def matching_report(command: list[str], package: Path, work: Path) -> int:
    # Each file has a two-word header followed by the declared number of
    # two-word records. Historical comparisons ignore record order.
    pair = struct.Struct('<2I')
    references = {}
    for filename in ('links-23.uses', 'links-25.uses'):
        source = package / filename
        data = source.read_bytes()
        if len(data) < pair.size or len(data) != pair.size * (1 + pair.unpack_from(data)[1]):
            raise ValueError(f'Invalid reference length: {source}')
        references[source] = data

    # Delay the historical equality messages until both files pass.
    run = subprocess.run(command, text=True, stdout=subprocess.PIPE)
    if run.returncode:
        sys.stderr.write(run.stdout)
        return run.returncode
    for source, expected in references.items():
        output = work / source.name
        if output.is_symlink() or output.samefile(source) or source.read_bytes() != expected:
            raise ValueError(f'Changed or aliased reference: {source}')
        actual = output.read_bytes()
        if (len(actual) != len(expected) or actual[:pair.size] != expected[:pair.size]
                or sorted(pair.iter_unpack(actual[pair.size:])) != sorted(pair.iter_unpack(expected[pair.size:]))):
            raise ValueError(f'Matching output differs from reference: {output}')
    sys.stdout.write(run.stdout)
    return 0


def refresh_exported_graph_counts(path: Path) -> None:
    # Old writers captured these two counts before finalizing the arrays.
    data = json.loads(path.read_text())
    data['counts'].update(side_root_uses=sum(r['kind'] == 'side' for r in data['roots']),
                          signed_additions=sum(s < 0 for s in data['signs']))
    path.write_text(json.dumps(data, separators=(',', ':')) + '\n')


def sink_report(command: list[str], args: list[str]) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--candidate', required=True)
    parser.add_argument('--output', type=Path, required=True)
    opts = parser.parse_args(args)
    with tempfile.TemporaryDirectory() as temp:
        report = Path(temp) / 'report.json'
        run = subprocess.run([*command, '--candidate', opts.candidate, '--output', str(report)],
                             text=True, stdout=subprocess.PIPE)
        if run.returncode:
            sys.stdout.write(run.stdout)
            return run.returncode
        full, summary = json.loads(report.read_text()), json.loads(run.stdout)
        if sys.platform == 'darwin':
            for row in (full, summary):
                row['rss_kib'] //= 1024
        with opts.output.open('x') as out:
            json.dump(full, out, indent=2)
            out.write('\n')
        print(json.dumps(summary, indent=2))
    return 0


def shell_package(script: Path, args: list[str]) -> Path | None:
    """Locate the inventory read by a shell stage, including indirect calls."""
    name = folded_name(script)
    parent = folded_name(script.parent)
    parser = argparse.ArgumentParser(add_help=False)
    if name in PACKAGES:
        root = script.parent.parent
        parser.add_argument('--work', type=Path)
        if name == 'verify_frontier799.py':
            parser.add_argument('--ancestor', type=Path)
        opts, _ = parser.parse_known_args(args)
        if opts.work is not None:
            fresh_output(opts.work, root)
        if getattr(opts, 'ancestor', None) is not None:
            return None  # Reuse runs the driver's binding checks without #741.
        return root / 'research' / PACKAGES[name]
    if name == 'pr543-ssd-adapter.sh':
        return Path.cwd() / 'pr543-run-layout/research/e8-bit-r420'
    if name.endswith('.sh'):
        return script.parent.parent if parent == 'tune' else script.parent
    if name == 'run_r420.py':
        # The vendored driver uses a caller-supplied package, even when
        # invoked directly with options preceding the positional arguments.
        parser.add_argument('package', type=Path)
        parser.add_argument('--cxx')
        parser.add_argument('--boost-include')
        opts, _ = parser.parse_known_args(args)
        return opts.package.resolve() / 'vendor/e8-bit-r420'
    if name == 'verify.py':
        if parent in ('e8-r480-dead-totals', 'e8-r480-nine-stage', 'e8-punctured111-star'):
            if '--light' not in args:
                return script.parent.parent / 'e8-bit-carrier-skeleton'
        elif parent == 'subspace16-r420':
            return script.parent / 'vendor/e8-bit-r420'
        elif parent in ('pr695-digest-audit', 'submitted806'):
            parser.add_argument('--work', type=Path, required=True)
            work = parser.parse_args(args).work.resolve()
            if not (work / 'complex/ASSEMBLY.json').is_file():
                # Both retained copies invoke #626 relative to this ROOT.
                return script.parents[2] / 'research/e8-bit-r420'
    return None


def launch(script: Path, args: list[str]) -> int:
    if sys.flags.optimize or os.environ.get('PYTHONOPTIMIZE', '') not in ('', '0'):
        raise ValueError('Replay requires assertions. Remove -O, -OO and PYTHONOPTIMIZE.')
    script = script.resolve(strict=True)
    name = folded_name(script)
    package = shell_package(script, args)
    if package is not None:
        check_inventory(package)
    if name.endswith('.sh'):
        return subprocess.call(['bash', str(script), *args])
    command = [sys.executable, '-B', str(script)]
    if name == 'check_sinks.py':
        return sink_report(command, args)
    parser = argparse.ArgumentParser(add_help=False)
    graph = None
    if name == 'paired_cube_bit_word.py':
        mode = parser.add_mutually_exclusive_group()
        mode.add_argument('--check', action='store_true')
        mode.add_argument('--solve-matching', action='store_true')
        parser.parse_known_args(args)
    elif name == 'optimize_matching.py':
        parser.add_argument('--work-dir', type=Path, required=True)
        work = parser.parse_args(args).work_dir
        fresh_output(work, source_root(script))
        return matching_report([*command, *args], script.parent, work)
    elif name == 'paired_cube_producer.py':
        parser.add_argument('--work-dir', type=Path)
        parser.add_argument('--output', type=Path)
        opts, _ = parser.parse_known_args(args)
        root = source_root(script)
        if opts.work_dir is not None:
            fresh_output(opts.work_dir, root)
            graph = opts.work_dir / 'graph.json'
        if opts.output is not None:
            fresh_output(opts.output, root)
            if opts.work_dir is not None and any(
                same_destination(opts.output, opts.work_dir / item)
                for item in ('', 'graph.json', 'frames.json', 'selection.json')
            ):
                raise ValueError('Choose a summary path distinct from the exported files.')
    elif name == 'verify_parallel.py':
        parser.add_argument('--output', type=Path, required=True)
        opts, _ = parser.parse_known_args(args)
        fresh_output(opts.output, source_root(script))
    elif name == 'replay_delta.py' and folded_name(script.parent) == 'source535-review':
        raise ValueError('Use research/post-center-rank4-global/replay_delta.py with its matching source tree.')
    result = subprocess.call([*command, *args])
    if result == 0 and graph is not None:
        refresh_exported_graph_counts(graph)
    return result


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ('-h', '--help'):
        print(__doc__)
        return 0 if len(sys.argv) > 1 else 2
    try:
        return launch(Path(sys.argv[1]), sys.argv[2:])
    except (OSError, ValueError) as error:
        print(f'Replay stopped: {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
