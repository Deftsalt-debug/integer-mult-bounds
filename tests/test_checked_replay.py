"""Exercise replay boundaries with tiny stand-ins instead of recomputing certificates."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from scripts import checked_replay as replay


class ReplayTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.repo = self.root / 'tree'
        self.package = self.repo / 'research' / 'unit'
        self.package.mkdir(parents=True)
        self.marker = self.root / 'started'

    def stub(self, filename, program=None):
        f = self.package / filename
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(program or f"open({str(self.marker)!r}, 'w').close()")
        return f

    def case_alias(self, path):
        alias = path.with_name(path.name.swapcase())
        if not alias.exists():  # Exercise both spellings on case-sensitive CI too.
            if path.is_dir():
                alias.symlink_to(path, target_is_directory=True)
            else:
                alias.hardlink_to(path)
        self.assertTrue(alias.samefile(path))
        return alias

    def write_manifest(self, directory, *members):
        manifest = directory / 'MANIFEST.sha256'
        manifest.write_text(''.join(f'{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n'
                                    for p in members))

    def test_no_optimized_replay(self):
        f = self.stub('verify_receipt_hashes.py', "assert False\nprint('PASS')")
        for options, level in ((['-O'], ''), (['-OO'], ''), ([], '1'), ([], '2')):
            p = subprocess.run([sys.executable, *options, replay.__file__, f],
                               env=dict(os.environ, PYTHONOPTIMIZE=level), capture_output=True)
            self.assertNotEqual(0, p.returncode)
            self.assertIn(b'Replay requires assertions', p.stderr)
            self.assertNotIn(b'PASS', p.stdout)
        self.assertNotEqual(0, replay.launch(self.stub('ordinary.py', 'raise SystemExit(7)'), []))

    def test_inventory_stops_before_shell_stage(self):
        f = self.stub('verify.sh', 'touch "$1"')
        readme = self.stub('README.md', 'ok')
        self.write_manifest(self.package, f, readme)
        def run():
            return replay.launch(f, [str(self.marker)])
        self.assertEqual(0, run())
        self.assertTrue(self.marker.exists())
        self.marker.unlink()
        readme.write_text('edited')
        with self.assertRaises(ValueError):
            run()
        readme.unlink()
        with self.assertRaises(FileNotFoundError):
            run()
        readme.write_text('ok')
        self.stub('extra.txt')
        with self.assertRaises(ValueError):
            run()
        self.assertFalse(self.marker.exists())

    def test_inventory_stops_on_links_and_special_files(self):
        f = self.stub('verify.sh', 'touch "$1"')
        self.write_manifest(self.package, f)
        for name, target in [('broken', self.root / 'missing'), ('link', f),
                             ('dir', self.root), ('__pycache__', self.root)]:
            with self.subTest(name=name):
                link = self.package / name
                link.symlink_to(target)
                with self.assertRaisesRegex(ValueError, 'Unsupported package entry'):
                    replay.launch(f, [str(self.marker)])
                link.unlink()
        if hasattr(os, 'mkfifo'):
            os.mkfifo(self.package / 'pipe')
            with self.assertRaisesRegex(ValueError, 'Unsupported package entry'):
                replay.launch(f, [str(self.marker)])
        self.assertFalse(self.marker.exists())

    def test_adapter_reads_its_run_layout(self):
        f = self.case_alias(self.stub('PR543-SSD-ADAPTER.sh', 'touch "$1"'))
        layout = self.root / 'pr543-run-layout/research/e8-bit-r420'
        layout.mkdir(parents=True)
        file = layout / 'entry'
        file.write_text('original')
        (layout / 'MANIFEST.sha256').write_text(hashlib.sha256(file.read_bytes()).hexdigest() + '  entry\n')
        with contextlib.chdir(self.root):
            self.assertEqual(0, replay.launch(f, [str(self.marker)]))
            self.marker.unlink()
            file.write_text('different')
            with self.assertRaises(ValueError):
                replay.launch(f, [str(self.marker)])
        self.assertFalse(self.marker.exists())

    def test_driver_checks_package_before_start(self):
        f = self.stub('verify_frontier741.py')
        with self.assertRaises(FileNotFoundError):
            replay.launch(f, [])
        self.assertFalse(self.marker.exists())

    def test_indirect_shell_drivers_check_their_own_package(self):
        skeleton = self.repo / 'research/e8-bit-carrier-skeleton'
        tuned = self.repo / 'research/e8-bit-p111-tuned'
        r420 = self.repo / 'research/e8-bit-r420'
        vendor = self.repo / 'research/subspace16-r420/vendor/e8-bit-r420'
        work = ['--work', str(self.root / 'new')]
        for path, package, args in [
            ('scripts/verify_frontier535.py', skeleton, work),
            ('scripts/verify_frontier799.py', tuned, work),
            ('research/e8-r480-dead-totals/verify.py', skeleton, []),
            ('research/e8-r480-nine-stage/verify.py', skeleton, []),
            ('research/e8-punctured111-star/verify.py', skeleton, []),
            ('research/pr695-digest-audit/verify.py', r420, work),
            ('research/submitted806/verify.py', r420, work),
            ('research/subspace16-r420/verify.py', vendor, work),
            ('research/subspace16-r420/code/run_r420.py', vendor,
             ['--boost-include', '/include', str(vendor.parents[1]), 'new']),
        ]:
            with self.subTest(path=path):
                f = self.stub(self.repo / path)
                self.write_manifest(package, self.stub(package / 'README.md'))
                extra = self.stub(package / 'extra')
                for spelling in (f, self.case_alias(f)):
                    with self.assertRaisesRegex(ValueError, 'Unexpected package inventory'):
                        replay.launch(spelling, args)
                    self.assertFalse(self.marker.exists())
                extra.unlink()
                self.assertEqual(0, replay.launch(f, args))
                self.marker.unlink()

    def test_reuse_does_not_launch_a_shell_stage(self):
        f = self.stub(self.repo / 'scripts/verify_frontier799.py')
        self.assertEqual(0, replay.launch(f, ['--ancestor=old', '--work', str(self.root / 'new')]))
        self.assertTrue(self.marker.exists())
        self.marker.unlink()
        f = self.stub(self.repo / 'research/e8-r480-nine-stage/verify.py')
        self.assertEqual(0, replay.launch(f, ['new', '--light']))
        self.assertTrue(self.marker.exists())

    def test_incompatible_modes(self):
        f = self.stub('paired_cube_bit_word.py')
        for spelling in (f, self.case_alias(f)):
            for flags in (['--check', '--solve-matching'], ['--solve-matching', '--check']):
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                    replay.launch(spelling, flags)
        self.assertFalse(self.marker.exists())
        for flags in ([], ['--check'], ['--solve-matching']):
            self.assertEqual(0, replay.launch(f, flags))

    def test_fresh_outputs_only(self):
        alias = self.root / 'alias'
        alias.symlink_to(self.package)
        ref = self.stub('reference', 'original')
        tree = self.case_alias(self.repo)
        for name, flag in [('optimize_matching.py', '--work-dir'), ('verify_parallel.py', '--output'),
                           (self.repo / 'references/copied-fixed/pr44/optimize_matching.py', '--work-dir'),
                           (self.repo / 'scripts/paired_cube_producer.py', '--output')]:
            f = self.stub(name)
            for spelling in (f, self.case_alias(f)):
                for bad in (self.repo / 'new', alias / 'new', tree / 'sub' / 'new',
                            tree / 'stray/../../external', self.root, self.package):
                    with self.subTest(script=spelling, output=bad), self.assertRaisesRegex(ValueError, 'outside'):
                        replay.launch(spelling, [flag, str(bad)])
            self.assertFalse(self.marker.exists())
            if name == 'verify_parallel.py':
                self.assertEqual(0, replay.launch(f, [flag, str(self.root / 'new')]))
                self.marker.unlink()
        self.assertEqual('original', ref.read_text())
        self.assertFalse((self.repo / 'stray').exists())

    def matching_fixture(self):
        f = self.stub('optimize_matching.py', '''import pathlib, sys
work = pathlib.Path(sys.argv[-1])
work.mkdir()
for filename in ('links-23.uses', 'links-25.uses'):
    source = work.parent / filename
    if source.exists():
        (work / filename).write_bytes(source.read_bytes())
print('equals pinned links: True')
''')
        header = struct.pack('<2I', 7, 2)
        one, two = struct.pack('<2I', 1, 9), struct.pack('<2I', 3, 4)
        for filename in ('links-23.uses', 'links-25.uses'):
            (self.package / filename).write_bytes(header + one + two)
            (self.root / filename).write_bytes(header + two + one)
        return f, header, one, two

    def test_matching_all_records_and_both_headers(self):
        f, header, one, two = self.matching_fixture()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(0, replay.launch(f, ['--work-dir', str(self.root / 'good')]))
        for filename in ('links-23.uses', 'links-25.uses'):
            data = self.root / filename
            for case, payload in [
                ('wrong-header', struct.pack('<2I', 8, 2) + one + two),
                ('bad-count', struct.pack('<2I', 7, 1) + one + two),
                ('duplicate', header + one * 2),
                ('extra', header + one + two + one),
                ('truncated', header + one + two[:-1]),
                ('missing', None),
            ]:
                with self.subTest(filename=filename, case=case):
                    if payload is None:
                        data.unlink()
                    else:
                        data.write_bytes(payload)
                    dest = self.root / (filename + case)
                    result = subprocess.run([sys.executable, '-B', replay.__file__, f,
                                             '--work-dir', dest], capture_output=True, text=True)
                    self.assertNotEqual(0, result.returncode)
                    self.assertIn(filename, result.stderr)
                    self.assertNotIn('equals pinned links: True', result.stdout)
                    self.assertEqual(header + one + two, (self.package / filename).read_bytes())
            data.write_bytes(header + two + one)

    def test_matching_rejects_self_comparison_and_propagates_failure(self):
        self.matching_fixture()
        f = self.stub('optimize_matching.py', '''import pathlib, sys
work = pathlib.Path(sys.argv[-1])
work.mkdir()
for name in ('links-23.uses', 'links-25.uses'):
    (work / name).symlink_to(pathlib.Path(__file__).parent / name)
''')
        with self.assertRaises(ValueError):
            replay.launch(f, ['--work-dir', str(self.root / 'alias')])
        f.write_text('raise SystemExit(7)')
        self.assertEqual(7, replay.launch(f, ['--work-dir', str(self.root / 'failure')]))

    def test_matching_checks_references_before_and_after(self):
        f, header, one, two = self.matching_fixture()
        source = self.package / 'links-23.uses'
        dest = self.root / 'new'
        source.write_bytes(header + one)
        with self.assertRaisesRegex(ValueError, 'Invalid reference length'):
            replay.launch(f, ['--work-dir', str(dest)])
        self.assertFalse(dest.exists())
        source.write_bytes(header + one + two)
        f.write_text(f.read_text() + """
(pathlib.Path(__file__).parent / 'links-23.uses').write_bytes(b'changed')
""")
        with self.assertRaisesRegex(ValueError, 'Changed or aliased reference'):
            replay.launch(f, ['--work-dir', str(dest)])

    def test_sink_units_in_both_reports(self):
        f = self.stub('check_sinks.py', '''import sys,json
with open(sys.argv[-1], 'w') as out:
    json.dump(dict(rss_kib=8192, sinks=[1]), out)
print(json.dumps(dict(rss_kib=8192)))
''')
        for platform, value, script in [('darwin', 8, self.case_alias(f)), ('linux', 8192, f)]:
            dest = self.root / platform
            buf = io.StringIO()
            with mock.patch.object(sys, 'platform', platform), contextlib.redirect_stdout(buf):
                self.assertEqual(0, replay.launch(script, ['--candidate', '.', '--output', str(dest)]))
            self.assertEqual(dict(rss_kib=value, sinks=[1]), json.loads(dest.read_text()))
            self.assertEqual(dict(rss_kib=value), json.loads(buf.getvalue()))

    def test_summary_cannot_overwrite_export(self):
        f = self.stub('paired_cube_producer.py')
        work = self.root / 'work'
        alias = self.root / 'alias'
        alias.symlink_to(self.root)
        for output in (work / 'graph.json', work / 'frames.json', work / 'selection.json', f,
                       work / 'FRAMES.JSON', self.root / 'WORK/frames.json',
                       alias / 'WoRk/SeleCTion.json', work):
            with self.subTest(output=output), self.assertRaises(ValueError):
                replay.launch(f, ['--work-dir', str(work), '--output', str(output)])
        self.assertFalse(self.marker.exists())
        self.assertFalse(work.exists())

    def test_refresh_merged_counts(self):
        f = self.stub('paired_cube_producer.py', '''import sys,json,pathlib
work=pathlib.Path(sys.argv[-1])
work.mkdir()
(work/'frames.json').write_text('export')
pathlib.Path(sys.argv[2]).write_text('summary')
(work/'graph.json').write_text(json.dumps(dict(roots=[dict(kind='side'),dict(kind='other')],
    signs=[-1,1,-1],counts=dict(other=8,side_root_uses=9,signed_additions=6))))
''')
        dest = self.root / 'work'
        summary = dest / 'summary.json'
        self.assertEqual(0, replay.launch(f, ['--output', str(summary), '--work-dir', str(dest)]))
        self.assertEqual('summary', summary.read_text())
        self.assertEqual('export', (dest / 'frames.json').read_text())
        self.assertEqual(dict(side_root_uses=1, signed_additions=2, other=8),
                         json.loads((dest / 'graph.json').read_text())['counts'])

    def test_historical_comparator_identifies_maintained_replacement(self):
        f = self.stub('source535-review/replay_delta.py')
        for spelling in (f, self.case_alias(f), self.case_alias(f.parent) / f.name):
            with self.assertRaisesRegex(ValueError, 'post-center-rank4-global'):
                replay.launch(spelling, ['--rebuild-local'])
        self.assertFalse(self.marker.exists())


if __name__ == '__main__':
    unittest.main()
