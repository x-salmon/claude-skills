from conftest import lint, rules, skill_md, GOOD_BODY


def body(extra):
    return GOOD_BODY + extra


def test_broken_markdown_link_is_error(make_skill):
    r = lint(make_skill(text=skill_md(body=body("See [guide](references/guide.md).\n"))))
    assert "LK001" in rules(r, "error")


def test_valid_link_and_external_links_ok(make_skill):
    text = skill_md(body=body("See [guide](references/guide.md#top) and [web](https://example.com/x), "
                              "[anchor](#top), [mail](mailto:a@example.com).\n"))
    r = lint(make_skill(text=text, files={"references/guide.md": "# Guide\n"}))
    assert not rules(r, "error") and "LK001" not in rules(r)


def test_links_inside_code_fences_ignored(make_skill):
    text = skill_md(body=body("```\n[x](nowhere/missing.md)\n```\n"))
    assert "LK001" not in rules(lint(make_skill(text=text)))


def test_missing_mentioned_path_warns(make_skill):
    text = skill_md(body=body("Run `python scripts/run.py` first.\n"))
    r = lint(make_skill(text=text))
    assert "LK002" in rules(r, "warn")


def test_existing_mentioned_path_ok(make_skill):
    text = skill_md(body=body("Run `python scripts/run.py` first.\n"))
    r = lint(make_skill(text=text, files={"scripts/run.py": "print('x')\n"}))
    assert "LK002" not in rules(r) and "OR001" not in rules(r)


def test_skill_dir_variable_and_placeholders(make_skill):
    text = skill_md(body=body("Run ${CLAUDE_SKILL_DIR}/scripts/run.py and scripts/<name>.py and scripts/*.py\n"))
    r = lint(make_skill(text=text, files={"scripts/run.py": "x = 1\n"}))
    assert "LK002" not in rules(r)


def test_absolute_and_backslash_links(make_skill):
    text = skill_md(body=body("[a](/etc/thing.md) [b](references\\x.md)\n"))
    r = lint(make_skill(text=text))
    assert {"LK003", "LK007"} <= rules(r, "warn")


def test_link_leaving_skill_folder(make_skill, tmp_path):
    (tmp_path / "outside.md").write_text("x", encoding="utf-8")
    text = skill_md(body=body("[o](../outside.md)\n"))
    assert "LK004" in rules(lint(make_skill(text=text)), "warn")


def test_broken_link_in_reference_file(make_skill):
    r = lint(make_skill(files={"references/a.md": "[x](missing.md)\n"}, text=skill_md(
        body=body("See references/a.md.\n"))))
    assert "LK005" in rules(r, "warn")


def test_orphan_script_and_reference(make_skill):
    r = lint(make_skill(files={"scripts/lonely.py": "x = 1\n", "references/lost.md": "# Lost\n"}))
    names = [f.message for f in r.findings if f.rule == "OR001"]
    assert len(names) == 2 and any("lonely.py" in n for n in names)


def test_script_reached_through_import(make_skill):
    text = skill_md(body=body("Run scripts/main.py.\n"))
    r = lint(make_skill(text=text, files={"scripts/main.py": "import helper\n",
                                          "scripts/helper.py": "x = 1\n"}))
    assert "OR001" not in rules(r) and "OR002" not in rules(r)


def test_package_import_forms(make_skill):
    text = skill_md(body=body("Run scripts/main.py.\n"))
    files = {"scripts/main.py": "from pkg import (\n    one,\n    two,\n)\n",
             "scripts/pkg/__init__.py": "from . import one\n",
             "scripts/pkg/one.py": "x = 1\n", "scripts/pkg/two.py": "y = 2\n"}
    assert "OR001" not in rules(lint(make_skill(text=text, files=files)))


def test_mentioned_only_in_readme_is_info(make_skill):
    r = lint(make_skill(files={"references/x.md": "# X\n", "README.md": "see references/x.md\n"}))
    assert "OR002" in rules(r, "info") and "OR001" not in rules(r)


def test_tests_folder_does_not_rescue_script(make_skill):
    r = lint(make_skill(files={"scripts/tool.py": "x = 1\n", "tests/test_tool.py": "import tool\n"}))
    assert "OR001" in rules(r, "warn")


def test_folder_mention_covers_example_files(make_skill):
    text = skill_md(body=body("See examples/demo/ for a sample.\n"))
    r = lint(make_skill(text=text, files={"examples/demo/a.txt": "a", "examples/demo/b/c.txt": "c"}))
    assert "OR001" not in rules(r)


def test_pycache_and_init_ignored(make_skill):
    r = lint(make_skill(files={"scripts/__pycache__/x.pyc": "", "scripts/__init__.py": "",
                               "scripts/requirements.txt": "x"}))
    assert "OR001" not in rules(r)
