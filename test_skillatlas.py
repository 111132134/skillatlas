from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest

import skillatlas as s

HERE = Path(__file__).resolve().parent


class SkillTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def add(self, folder, name='card', desc='A card', body='Write.'):
        d = self.root / folder
        d.mkdir(parents=True)
        path = d / 'SKILL.md'
        path.write_text(f'---\nname: {name}\ndescription: {desc}\n---\n{body}\n', encoding='utf8')
        return path

    def test_real_examples(self):
        skills = s.scan(HERE / 'examples')
        self.assertEqual(len(skills), 3)
        self.assertFalse(any(x.findings for x in skills))
        self.assertEqual(skills[-1].links, ['references/card.md'])
        self.assertIn('location and two', skills[-1].description)

    def test_duplicate_in_two_collections(self):
        self.add('b/card')
        self.add('a/card')
        items = s.scan(self.root)
        self.assertEqual([x.path for x in items], ['a/card/SKILL.md', 'b/card/SKILL.md'])
        self.assertEqual([x.findings[0].code for x in items], ['duplicate', 'duplicate'])

    def test_broken_and_nonportable_with_lines(self):
        self.add('card', body='[missing](x.md#readme)\n![](../x.jpg)\n[x](%2fetc/example)')
        findings = s.scan(self.root)[0].findings
        self.assertEqual([(f.code, f.line) for f in findings],
                         [('broken-link', 5), ('nonportable', 6), ('nonportable', 7)])

    def test_fenced_and_inline_examples_ignored(self):
        self.add('card', body='```md\n[x](missing)\n```\n`[x](y)`\n[a](#heading) [x](https://example.org)')
        self.assertEqual(s.scan(self.root)[0].links, [])

    def test_link_with_spaces_and_symlink(self):
        root = self.add('card', body='[a](<the file.md>) [b](link)').parent
        (root/'the file.md').touch()
        (root/'link').symlink_to('the file.md')
        self.assertEqual([i.code for i in s.scan(self.root)[0].findings], ['symlink'])

    def test_html_is_escaped(self):
        self.add('card', desc="'It''s <script>oops</script> #1'")
        report = s.html_report(s.scan(self.root))
        self.assertNotIn('<script>oops', report)
        self.assertIn('&lt;script&gt;', report)

    def test_directory_itself_is_a_skill(self):
        root = self.add('unexpected-name').parent
        self.assertEqual(s.scan(root)[0].findings[0].code, 'folder')

    def test_invalid_body_and_header(self):
        self.add('card', name='A--B', desc='', body='')
        codes = {f.code for f in s.scan(self.root)[0].findings}
        self.assertTrue({'name-format', 'folder', 'missing-description', 'empty-body'} <= codes)

    def compare(self, *args):
        cmd = [sys.executable, HERE/'skillatlas.py', self.root/'new',
               '--against', self.root/'old', '--format', 'json', *args]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        self.assertIn(proc.returncode, (0, 1), proc.stderr)
        return proc.returncode, json.loads(proc.stdout)

    def test_moved_and_modified_without_copying_body(self):
        self.add('old/a/card', body='Keep the old private notes here.')
        self.add('new/b/card', body='A different private note.')
        status, rows = self.compare('--check-new')
        self.assertEqual((status, len(rows)), (0, 1))
        row = rows[0]
        self.assertEqual(row['status'], 'moved')
        self.assertEqual(row['previous_path'], 'a/card/SKILL.md')
        self.assertEqual(row['current']['path'], 'b/card/SKILL.md')
        self.assertEqual(row['fields'], ['instructions'])
        self.assertNotIn('private', json.dumps(row))
        self.assertEqual(len(self.compare('--find', 'a/card')[1]), 1)

    def test_unchanged_debt_and_new_repeat(self):
        self.add('old/card', body='[x](absent.md)')
        path = self.add('new/card', body='Moved down.\n[x](absent.md)')
        self.assertEqual(self.compare('--check-new')[0], 0)
        self.assertEqual(self.compare('--check')[0], 1)
        path.write_text(path.read_text() + '[x](absent.md)\n')
        status, rows = self.compare('--check-new')
        self.assertEqual(status, 1)
        self.assertEqual([v['line'] for v in rows[0]['introduced']], [7])
        self.assertEqual(rows[0]['resolved'], [])
        self.assertEqual(self.compare('--check-new', '--find', 'other'), (1, []))

    def test_added_removed_and_repaired(self):
        self.add('old/card', body='[a](missing.md)')
        self.add('new/card', body='[a](missing.md)').with_name('missing.md').write_text('OK')
        self.add('old/apple', name='apple')
        self.add('new/orange', name='orange')
        code, rows = self.compare('--check-new')
        self.assertEqual(code, 0)
        by_kind = {r['status']:r for r in rows}
        self.assertEqual(by_kind['removed']['previous']['name'], 'apple')
        self.assertEqual(by_kind['added']['current']['name'], 'orange')
        self.assertEqual(by_kind['changed']['fields'], ['findings'])
        self.assertEqual(by_kind['changed']['resolved'][0]['code'], 'broken-link')

    def test_ambiguous_names_never_guess_a_move(self):
        for path in ('old/x/card', 'old/y/card', 'new/z/card'):
            self.add(path)
        _, rows = self.compare()
        self.assertEqual(sorted(row['status'] for row in rows), ['added', 'removed', 'removed'])

    def test_empty_inventory_and_missing_arguments(self):
        self.add('old/card', name='card')
        (self.root/'new').mkdir()
        self.assertEqual(self.compare('--check-new')[0], 1)
        proc = subprocess.run([sys.executable, HERE/'skillatlas.py', self.root, '--check-new'],
                              capture_output=True)
        self.assertEqual(proc.returncode, 2)

    def test_identical_directory_does_not_report_an_edit(self):
        for side in ('old', 'new'):
            self.add(side+'/card', body='Same.')
        self.assertEqual(self.compare()[1][0]['status'], 'unchanged')

    def test_exit_codes_and_filter(self):
        args = [sys.executable, HERE/'skillatlas.py', self.root, '--check', '--find', 'nothing']
        self.assertEqual(subprocess.run(args, capture_output=True).returncode, 1)
        self.add('card')
        self.assertEqual(subprocess.run(args, capture_output=True).returncode, 0)
        self.add('bad', name='wrong')
        self.assertEqual(subprocess.run(args, capture_output=True).returncode, 1)


if __name__ == '__main__':
    unittest.main()
