#!/usr/bin/env python3
"""Inventory local SKILL.md packages without importing or running them."""
import argparse
from collections import Counter, defaultdict
from hashlib import blake2s
from dataclasses import asdict, dataclass, field
from html import escape
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import unquote, urlsplit

SKIP = {'.git', '.hg', '.svn', '.venv', '__pycache__', 'node_modules'}
MAX_DOCUMENT = 1024 * 1024
LINK = re.compile(r'!?\[[^\]\n]*\]\(\s*(?:<([^>\n]+)>|([^\s()]+(?:\([^()\s]*\)[^\s()]*)*))'
                  r'''(?:\s+["'][^)]*["'])?\s*\)''')


@dataclass
class Finding:
    code: str
    line: int
    detail: str


@dataclass
class Skill:
    path: str
    name: str = ''
    description: str = ''
    links: list[str] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)


def scalar(raw):
    """Read the plain, quoted and block strings used for skill identity."""
    value = raw.strip()
    if value.startswith('"'):
        parsed, end = json.JSONDecoder().raw_decode(value)
        if value[end:].strip() and not value[end:].strip().startswith('#'):
            raise ValueError('unexpected text after quote')
        return parsed
    if value.startswith("'"):
        match = re.fullmatch(r"'((?:[^']|'')*)'\s*(?:#.*)?", value)
        if not match:
            raise ValueError('invalid quotes')
        return match.group(1).replace("''", "'")
    return re.sub(r'(^|\s+)#.*', '', value).strip()


def metadata(lines, result, directory):
    if not lines or lines[0].strip() != '---':
        result.findings.append(Finding('header', 1, 'Start with a --- metadata block'))
        return 0
    end = next((i for i in range(1, len(lines)) if lines[i].strip() == '---' and
                not lines[i].startswith((' ', '\t'))), None)
    if end is None:
        result.findings.append(Finding('header', 1, 'Missing closing --- delimiter'))
        return 0
    found = {}
    i = 1
    while i < end:
        match = re.match(r'^(name|description)\s*:(.*)$', lines[i])
        line = i + 1
        i += 1
        if not match:
            continue
        key, raw = match.groups()
        if key in found:
            result.findings.append(Finding('repeated-key', line, key))
        found[key] = line
        try:
            value = scalar(raw)
        except ValueError:
            result.findings.append(Finding('syntax', line, f'Invalid {key} string'))
            continue
        if re.fullmatch(r'[|>][+-]?', value) or not value:
            block = []
            while i < end and (not lines[i].strip() or lines[i].startswith(' ')):
                block.append(lines[i].strip())
                i += 1
            value = ('\n' if value.startswith('|') else ' ').join(block).strip()
        setattr(result, key, value)
    for key in ('name', 'description'):
        if not getattr(result, key).strip():
            result.findings.append(Finding('missing-' + key, found.get(key, 1), f'Provide a {key}'))
    if result.name:
        if len(result.name) > 64 or not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', result.name):
            result.findings.append(Finding('name-format', found['name'], 'Use 1–64 lowercase letters, digits and single hyphens'))
        if directory != result.name:
            result.findings.append(Finding('folder', found['name'], 'Match the parent directory name'))
    if len(result.description) > 1024:
        result.findings.append(Finding('long-description', found['description'], 'Use at most 1024 characters'))
    return end + 1


def local_links(lines, start):
    fence = None
    for i, raw in enumerate(lines[start:], start + 1):
        if fence:
            if re.fullmatch(r' {0,3}' + re.escape(fence[0]) + '{' + str(len(fence)) + r',}\s*', raw):
                fence = None
            continue
        opening = re.match(r'^ {0,3}(`{3,}|~{3,})', raw)
        if opening:
            fence = opening.group(1)
            continue
        if raw.startswith(('    ', '\t')):
            continue
        text = re.sub(r'(`+).*?\1', '', raw)
        for match in LINK.finditer(text):
            target = match.group(1) or match.group(2)
            try:
                parsed = urlsplit(target)
            except ValueError:
                yield i, None
                continue
            if parsed.scheme or parsed.netloc or not parsed.path:
                continue
            yield i, unquote(parsed.path)


def inspect(path, root, bodies=None):
    skill = Skill(path.relative_to(root).as_posix())
    try:
        with path.open('rb') as f:
            data = f.read(MAX_DOCUMENT + 1)
        if len(data) > MAX_DOCUMENT:
            skill.findings.append(Finding('size', 1, 'SKILL.md exceeds 1 MiB'))
            return skill
        lines = data.decode('utf-8-sig').splitlines()
    except (OSError, UnicodeError) as exc:
        skill.findings.append(Finding('read', 1, type(exc).__name__))
        return skill
    start = metadata(lines, skill, path.resolve().parent.name)
    if bodies is not None:
        bodies[skill.path] = blake2s('\n'.join(lines[start:]).encode()).digest()
    if not any(line.strip() for line in lines[start:]):
        skill.findings.append(Finding('empty-body', start + 1, 'Add instructions below the header'))
    for number, ref in local_links(lines, start):
        if ref is None or '\0' in ref:
            skill.findings.append(Finding('invalid-link', number, 'Invalid link target'))
            continue
        skill.links.append(ref)
        relative = Path(ref)
        if relative.is_absolute() or '..' in relative.parts:
            skill.findings.append(Finding('nonportable', number, ref))
            continue
        target = path.parent
        try:
            for part in relative.parts:
                target = target / part
                if target.is_symlink():
                    skill.findings.append(Finding('symlink', number, ref))
                    break
            else:
                if not target.exists():
                    skill.findings.append(Finding('broken-link', number, ref))
        except OSError as exc:
            skill.findings.append(Finding('link-error', number, type(exc).__name__))
    return skill


def scan(root, bodies=None):
    if not root.is_dir() or root.is_symlink():
        raise ValueError('Provide a directory, not a symbolic link')
    def fail(error):
        raise error
    skills = []
    index = defaultdict(list)
    for base, dirs, files in os.walk(root, onerror=fail):
        parent = Path(base)
        dirs[:] = sorted(d for d in dirs if d not in SKIP and not (parent / d).is_symlink())
        if 'SKILL.md' in files:
            path = parent / 'SKILL.md'
            if path.is_symlink() or not path.is_file():
                raise ValueError(f'Not a regular file: {path.relative_to(root)}')
            item = inspect(path, root, bodies)
            skills.append(item)
            if item.name:
                index[item.name.casefold()].append(item)
    for group in index.values():
        if len(group) > 1:
            for item in group:
                others = [s.path for s in group if s is not item]
                item.findings.append(Finding('duplicate', 1, ', '.join(others)))
    return skills


@dataclass
class Change:
    status: str
    current: Skill
    previous_path: str = ''
    fields: list[str] = field(default_factory=list)
    introduced: list[Finding] = field(default_factory=list)
    resolved: list[Finding] = field(default_factory=list)


def remaining(findings, subtract):
    """Match repetitions by type and target, ignoring ordinary line shifts."""
    counts = Counter((f.code, f.detail) for f in subtract)
    for finding in findings:
        key = (finding.code, finding.detail)
        if counts[key]:
            counts[key] -= 1
        else:
            yield finding


def changes(before, after, old_body, new_body):
    lookup = {item.path: item for item in before}
    old_names = defaultdict(list)
    for item in before:
        old_names[item.name].append(item)
    current_names = Counter(item.name for item in after)
    paths = {item.path for item in after}
    matched = set()
    output = []
    for item in after:
        prev = lookup.get(item.path)
        if (not prev and item.name and current_names[item.name] == 1 and
                len(old_names[item.name]) == 1 and old_names[item.name][0].path not in paths):
            prev = old_names[item.name][0]
        if not prev:
            output.append(Change('added', item, introduced=item.findings))
            continue
        matched.add(prev.path)
        moved = item.path != prev.path
        fields = [key for key in ('name', 'description', 'links')
                  if getattr(item, key) != getattr(prev, key)]
        if item.path in new_body and prev.path in old_body and new_body[item.path] != old_body[prev.path]:
            fields.append('instructions')
        added = list(remaining(item.findings, prev.findings))
        closed = list(remaining(prev.findings, item.findings))
        if added or closed:
            fields.append('findings')
        status = 'moved' if moved else 'changed' if fields else 'unchanged'
        output.append(Change(status, item, prev.path, fields, added, closed))
    for prev in before:
        if prev.path not in matched:
            output.append(Change('removed', prev, prev.path))
    return output


def change_label(change):
    label = change.status.capitalize()
    if change.fields:
        label += ' · ' + ', '.join(change.fields)
    if change.status == 'moved':
        label += ' · from ' + change.previous_path
    return label


def compare_report(records):
    cards = []
    for change in records:
        item = change.current
        issues = ''
        for label, group in [('New', change.introduced), ('Resolved', change.resolved)]:
            for f in group:
                issues += f'<li><b>{label}</b> L{f.line} · {escape(f.code)} / {escape(f.detail)}</li>'
        cards.append(f'''<article data-warning="{int(bool(change.introduced))}" data-kind="{change.status}">
<div><h2>{escape(item.name or 'Unnamed skill')}</h2><small>{escape(item.path)}</small></div>
<div><p>{escape(change_label(change))}</p><ul class="errors">{issues}</ul></div>
<div><small>{len(change.introduced)} new<br>{len(change.resolved)} resolved</small></div></article>''')
    return page(cards, 'Changes', 'Only new findings', is_diff=True)


def show_changes(records, fmt):
    if fmt == 'json':
        rows = []
        for change in records:
            row = asdict(change)
            if change.status == 'removed':
                row['previous'] = row.pop('current')
            rows.append(row)
        print(json.dumps(rows, ensure_ascii=False, indent=2))
    elif fmt == 'html':
        print(compare_report(records), end='')
    else:
        for change in records:
            print(f'{change.current.path}  {change_label(change)}')
            for label, items in [('+', change.introduced), ('-', change.resolved)]:
                for f in items:
                    print(f'  {label} L{f.line} {f.code}: {f.detail}')
        print(f'{len(records)} entries shown · {sum(len(c.introduced) for c in records)} new findings shown')


def html_report(skills):
    cards = []
    for skill in skills:
        issues = ''.join(f'<li>L{f.line} · {escape(f.code)} / {escape(f.detail)}</li>' for f in skill.findings)
        links = ''.join(f'<li>{escape(link)}</li>' for link in skill.links)
        refs = f'<details><summary>Files ({len(skill.links)})</summary><ul>{links}</ul></details>' if links else '<small>—</small>'
        cards.append(f'''<article data-warning="{int(bool(issues))}">
<div><h2>{escape(skill.name or 'Unnamed skill')}</h2><small>{escape(skill.path)}</small></div>
<div><p>{escape(skill.description)}</p><ul class="errors">{issues}</ul></div>
<div>{refs}</div></article>''')
    return page(cards, 'Catalog', 'Only with findings')


def page(cards, title, label, is_diff=False):
    filters = ''
    if is_diff:
        filters = '''<label><input id="edits" type="checkbox"> Hide unchanged</label>'''
    return '''<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>SkillAtlas · ''' + title + '''</title>
<style>
*{box-sizing:border-box}
body{max-width:1140px;margin:auto;padding:5vh 4vw;font:16px/1.55 system-ui;color:#173752}
header,section{display:flex;align-items:center;gap:18px;flex-wrap:wrap}
header{justify-content:space-between;border-bottom:3px solid}
h1{font-size:30px;letter-spacing:-.045em;margin:0 0 .4em}
section{padding:20px 0}input[type=search]{flex:1;min-width:180px;padding:10px 14px;border:1px solid #a3b7c5;border-radius:4px;font:inherit}
article{display:grid;grid-template-columns:28% 1fr 18%;gap:24px;overflow-wrap:anywhere;border-top:1px solid #cad6df;padding:22px 12px}
article:last-child{border-bottom:1px solid #cad6df}
article[data-kind="removed"] h2{text-decoration:line-through;color:#694e43}
article[data-kind="added"]{box-shadow:inset 4px 0 #39826b}
article[data-kind="moved"]{box-shadow:inset 4px 0 #447cb1}
article[data-kind="changed"]{box-shadow:inset 4px 0 #c1a14a}
article:hover{background:#f3f9ff}article[hidden]{display:none}
article[data-warning="1"]{box-shadow:inset 4px 0 #d5691c;background:#fffbf5}.errors{color:#94360c}
h2{font:650 18px/1.4 ui-monospace,monospace;color:#195f60}h2,p,ul{margin:0}
ul:not(:empty){padding:10px 0 0 1.2em}small,summary,output{font:14px/1.55 ui-monospace,monospace;color:#416482}
summary{cursor:pointer}input{accent-color:#276882}main>p{padding:30px 0}
@media(max-width:670px){article{grid-template-columns:1fr;gap:8px;padding:18px 10px}article:has(details) div:last-child{margin-top:3px}article div:last-child:has(small){display:none}}
</style><header><h1>SkillAtlas''' + (' / Changes' if is_diff else '') + '''</h1><output aria-live="polite"></output></header>
<section><input type="search" placeholder="Search names, text and files" aria-label="Search skills">
<label><input type="checkbox"> ''' + label + '''</label>''' + filters + '''</section><main><p hidden>No skills match this view.</p>''' + ''.join(cards) + '''</main>
<script>
const cards=[...document.querySelectorAll('article')], [search, only, edits]=document.querySelectorAll('input');
function update(){
 let shown=0;
 for(const card of cards){
   card.hidden=(edits && edits.checked && card.dataset.kind==='unchanged') || (only.checked && card.dataset.warning==='0') || !card.textContent.toLowerCase().includes(search.value.toLowerCase().trim());
   if(!card.hidden) shown++;
 }
 document.querySelector('main>p').hidden=shown>0;\n document.querySelector('output').textContent=shown+' / '+cards.length+(''' + ("' entries'" if is_diff else "' skills'") + ''');
}
document.addEventListener('input',update);update();
</script></html>
'''


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('root', type=Path)
    p.add_argument('--format', choices=['text', 'json', 'html'], default='text')
    p.add_argument('--check', action='store_true', help='exit 1 for findings or empty inventory')
    p.add_argument('--find', default='', help='filter output after checking the whole directory')
    p.add_argument('--against', type=Path, metavar='OLD', help='compare this directory with an earlier copy')
    p.add_argument('--check-new', action='store_true', help='exit 1 for new findings or empty current inventory')
    args = p.parse_args()
    if args.check_new and args.against is None:
        p.error('--check-new requires --against')
    try:
        old_body, new_body = {}, {}
        all_skills = scan(args.root, new_body if args.against is not None else None)
        if args.against is not None:
            previous = scan(args.against, old_body)
            records = changes(previous, all_skills, old_body, new_body)
    except (OSError, ValueError) as exc:
        p.error(str(exc))
    skills = [s for s in all_skills if args.find.casefold() in
              f'{s.path} {s.name} {s.description}'.casefold()]
    if args.against is not None:
        keep = set(item.path for item in skills)
        query = args.find.casefold()
        visible = [r for r in records if r.current.path in keep or
                   query in r.previous_path.casefold() or
                   (r.status == 'removed' and query in f'{r.current.name} {r.current.description}'.casefold())]
        show_changes(visible, args.format)
        if args.check_new and (not all_skills or any(c.introduced for c in records)):
            return 1
    elif args.format == 'json':
        print(json.dumps([asdict(s) for s in skills], ensure_ascii=False, indent=2))
    elif args.format == 'html':
        print(html_report(skills), end='')
    else:
        for item in skills:
            print(f'{item.name or "?"}  {item.path}  [{len(item.links)} links]')
            for f in item.findings:
                print(f'  L{f.line} {f.code}: {f.detail}')
        print(f'{len(skills)} skills shown · {sum(len(s.findings) for s in skills)} findings shown')
    if args.check and (not all_skills or any(s.findings for s in all_skills)):
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
