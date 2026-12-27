# SkillAtlas

A collection can contain two skills called `release-lines`, each in a perfectly sensible directory. SkillAtlas reports both paths. It also checks the local file links in `SKILL.md` without loading a skill into an agent.

```sh
python3 skillatlas.py examples --check
python3 skillatlas.py examples --format html > catalog.html
```

Open `catalog.html` locally. Type `配色` into the search field, or expand **Files (1)** on the `sky-log` row to see its reference. The [sample catalog](docs/catalog.html) uses the three small skills in [examples](examples).

![Searchable list of skill names, paths, descriptions and referenced files](docs/preview.png)

## Check a collection

Pass a directory containing skills, or a single skill directory. Python 3.9+ is enough. Try `--format json` to get structured findings with one-based line numbers. `--find` filters names, descriptions and paths after the scan. It cannot hide a failing check elsewhere in the collection.

`--check` returns 1 for a finding or an empty inventory. A bad root or failed directory traversal returns 2. Without `--check`, a report with findings is still a successful run.

This is a small reader for top-level `name` and `description` strings, including common quoted and block forms. It doesn't implement the full YAML or Markdown grammars. It checks inline relative links and images, skips fenced examples and external URLs, and flags parent references and symlink targets. A link to a shared file above the skill folder will be flagged even if it resolves on your machine. Files over 1 MiB are reported without parsing. Review reports before sharing them, as they include relative paths and descriptions.

## Compare two directories

```sh
python3 skillatlas.py examples --against examples/sky-log --check-new
python3 skillatlas.py examples --against examples/sky-log --format html > changes.html
```

The [comparison](docs/changes.html) starts with just `sky-log`. Moving it into a collection changes its path from `SKILL.md` to `sky-log/SKILL.md`. The other two skills are new. Replace `examples` with the current tree and `examples/sky-log` with an older copy.

Paths match first. A name identifies a move only when unique in both trees. Changes cover names, descriptions, local links, findings and instruction text after the header. Other metadata and the **contents** of linked files are outside the comparison. Instruction text stays out of reports. A moved skill can also list changed fields. In comparison JSON each result holds `current`, or `previous` for a removed skill.

`--check-new` fails on a new finding anywhere in the current tree or on an empty tree. A finding matches by code and detail, so a line shift alone doesn't fail the check. Repeating a broken reference twice instead of once introduces a new finding. Removing a skill is shown but does not itself fail the check. Use `--check` if pre-existing findings should also block the run.

## 中文用法

把命令里的 `examples` 换成技能目录。想知道哪个技能引用了文件，可以在生成的网页里搜文件名。只看问题时勾选 `Only with findings`。

比如把 `sky-log` 搬走时漏了 `references/card.md`，报告会指出 `SKILL.md` 中链接所在的行。扫描器不执行技能脚本，也不访问外部链接。它能检查常见的元数据和本地引用，复杂 YAML、引用式链接和跨文件夹共享资源仍需人工核对。`--find` 只筛选显示结果，`--check` 始终检查整个目录。

想比较更新前后两个目录，运行 `python3 skillatlas.py 新目录 --against 旧目录 --check-new`。先按相对路径认同一份技能，路径变了就看两边的名字是否各自唯一。重名时不会猜。旧问题只换了行号不会拦住检查，新增一个相同的坏链接会。报告标出指令正文是否变化，不复制正文，也不比较引用文件内部的内容。

Tests run with `python3 -m unittest`. [MIT](LICENSE) · #deClaude
