from pathlib import Path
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

    def test_exit_codes_and_filter(self):
        args = [sys.executable, HERE/'skillatlas.py', self.root, '--check', '--find', 'nothing']
        self.assertEqual(subprocess.run(args, capture_output=True).returncode, 1)
        self.add('card')
        self.assertEqual(subprocess.run(args, capture_output=True).returncode, 0)
        self.add('bad', name='wrong')
        self.assertEqual(subprocess.run(args, capture_output=True).returncode, 1)


if __name__ == '__main__':
    unittest.main()
