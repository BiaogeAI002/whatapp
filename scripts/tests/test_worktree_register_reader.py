"""Exercise the candidate's registration gate without entering unlink/remove."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / 'remove_worktree.sh'
OLD = 'docs/delivery/BRANCH-ARCHIVE.md'
NEW = 'docs/delivery/WORKTREE-REGISTER.md'


class RegisterReader(unittest.TestCase):
    def probe(self, case, want, ancestor=False, author=False):
        source = SCRIPT.read_text()
        # Use the real declarations and all of gate ③, never its destructive successor.
        header, sep, _ = source.partition('[ $# -ge 1 ]')
        gate = source[source.index('# ③ HEAD'):source.index('# ③b ')]
        self.assertTrue(sep)
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            def git(*args):
                return subprocess.check_output(['git', '-C', tmp, *args], text=True).strip()
            git('init', '-q', '-b', 'main')
            git('config', 'user.name', 'Fixture')
            git('config', 'user.email', 'fixture@example.invalid')
            git('config', 'commit.gpgsign', 'false')
            target = str(repo / 'target')
            (repo / OLD).parent.mkdir(parents=True)
            for name in (OLD, NEW):
                if name == NEW and case == 'missing':
                    continue
                exact = (name == OLD and case in ('old', 'missing')) or (name == NEW and case == 'new')
                (repo / name).write_text((target if exact else target + '-OLD') + '\n')
                git('add', name)
            git('commit', '-qm', 'fixture')
            if case == 'dirty':
                for name in (OLD, NEW):
                    (repo / name).write_text(target + '\n')
            head = git('rev-parse', 'main') if ancestor else git('commit-tree', 'main^{tree}', '-m', 'unrelated')
            ancestry = subprocess.run(['git', '-C', tmp, 'merge-base', '--is-ancestor', head, 'main']).returncode
            self.assertEqual(ancestry, 0 if ancestor else 1)
            env = dict(os.environ, WA_REPO=tmp, WA_AUTHOR_APPROVED=str(int(author)))
            result = subprocess.run(['bash', '-c', header + '\nreal="$1"; head_sha="$2"\n' + gate, 'fixture', target, head], env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, want, result.stdout + result.stderr)
            if want:
                self.assertIn('REFUSED: 前置③', result.stderr)
            else:
                self.assertIn('已登记=' + ('no' if case == 'fallback' else 'yes'), result.stdout)
            print(f'{case} ancestor={ancestor} author={author} rc={result.returncode}')

    def probe_porcelain(self, registered, want):
        source = SCRIPT.read_text()
        header, sep, _ = source.partition('[ $# -ge 1 ]')
        command = source.index('git -C "$REPO" worktree list --porcelain')
        start = source.rfind('\n', 0, command) + 1
        gate = source[start:source.index('echo "== $real"', command)]
        self.assertTrue(sep)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fakebin = root / 'bin'
            fakebin.mkdir()
            target = '/var/tmp/arch-registered-early'
            (fakebin / 'git').write_text('''#!/usr/bin/env python3
import os
import sys

expected = ['-C', os.environ['WA_REPO'], 'worktree', 'list', '--porcelain']
if sys.argv[1:] != expected:
    os._exit(97)
target = os.environ['FIXTURE_TARGET']
lines = []
if os.environ['FIXTURE_REGISTERED'] == '1':
    lines.append(f"worktree {target}\\nHEAD {'0' * 40}\\ndetached\\n")
for index in range(6000):
    lines.append(f"worktree /var/tmp/fixture-{index:04d}-{'x' * 100}\\nHEAD {'1' * 40}\\ndetached\\n")
if os.environ['FIXTURE_REGISTERED'] != '1':
    lines.append(f"worktree {target}-OLD\\nHEAD {'0' * 40}\\ndetached\\n")
view = memoryview(''.join(lines).encode())
while view:
    try:
        written = os.write(1, view)
    except BrokenPipeError:
        os._exit(141)
    view = view[written:]
''')
            (fakebin / 'git').chmod(0o755)
            env = dict(
                os.environ,
                PATH=str(fakebin) + os.pathsep + os.environ['PATH'],
                WA_REPO=str(root),
                FIXTURE_TARGET=target,
                FIXTURE_REGISTERED=str(int(registered)),
            )
            result = subprocess.run(
                ['bash', '-c', header + '\nreal="$1"\n' + gate, 'fixture', target],
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, want, result.stdout + result.stderr)
            if want:
                self.assertIn('REFUSED: 不是已登记的 worktree', result.stderr)
            print(f'porcelain registered={registered} rc={result.returncode}')

    def test_long_porcelain_registered_early(self):
        self.probe_porcelain(True, 0)

    def test_long_porcelain_unregistered(self):
        self.probe_porcelain(False, 1)

    def test_old(self): self.probe('old', 0)
    def test_new(self): self.probe('new', 0)
    def test_similar(self): self.probe('similar', 1)
    def test_uncommitted(self): self.probe('dirty', 1)
    def test_missing_new(self): self.probe('missing', 0)
    def test_fallback(self):
        for ancestor, author, want in ((True, True, 0), (True, False, 1), (False, True, 1)):
            with self.subTest(ancestor=ancestor, author=author):
                self.probe('fallback', want, ancestor, author)
