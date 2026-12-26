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

## 中文用法

把命令里的 `examples` 换成技能目录。想知道哪个技能引用了文件，可以在生成的网页里搜文件名。只看问题时勾选 `Only with findings`。

比如把 `sky-log` 搬走时漏了 `references/card.md`，报告会指出 `SKILL.md` 中链接所在的行。扫描器不执行技能脚本，也不访问外部链接。它能检查常见的元数据和本地引用，复杂 YAML、引用式链接和跨文件夹共享资源仍需人工核对。`--find` 只筛选显示结果，`--check` 始终检查整个目录。

Tests run with `python3 -m unittest`. [MIT](LICENSE) · #deClaude
