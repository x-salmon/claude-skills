"""File-mode rules (batch %, CRLF, here-strings, long paths) and the scanner itself."""
from conftest import rule_ids
from st_lex import build_ctx


# --- batch file percent handling -------------------------------------------------
def test_batch_for_variable_needs_double_percent():
    assert "CMD-PCT-01" in rule_ids("@echo off\nfor %i in (1 2) do echo %i\n", "cmd", is_file=True)


def test_batch_for_variable_double_percent_is_fine():
    assert "CMD-PCT-01" not in rule_ids("for %%i in (1 2) do echo %%i\n", "cmd", is_file=True)


def test_command_line_for_variable_with_double_percent_is_wrong():
    assert "CMD-PCT-01" in rule_ids("for %%i in (1 2) do echo %%i", "cmd", is_file=False)


def test_command_line_for_variable_single_percent_is_fine():
    assert "CMD-PCT-01" not in rule_ids("for %i in (1 2) do echo %i", "cmd", is_file=False)


def test_batch_literal_percent_flagged():
    assert "CMD-PCT-02" in rule_ids("@echo off\necho 100% done\n", "cmd", is_file=True)


def test_batch_escaped_and_variable_percents_not_flagged():
    text = "@echo off\necho 100%% done\necho %PATH%\necho %~dp0 %1 %*\nset A=%B:x=y%\n"
    assert "CMD-PCT-02" not in rule_ids(text, "cmd", is_file=True)


def test_literal_percent_only_checked_for_files():
    assert "CMD-PCT-02" not in rule_ids("echo 100% done", "cmd", is_file=False)


# --- CRLF --------------------------------------------------------------------------
def test_crlf_bash_script_flagged():
    assert "FILE-CRLF-01" in rule_ids("#!/bin/bash\r\necho hi\r\n", "bash", is_file=True)


def test_lf_bash_script_not_flagged():
    assert "FILE-CRLF-01" not in rule_ids("#!/bin/bash\necho hi\n", "bash", is_file=True)


def test_crlf_in_powershell_or_cmd_is_normal():
    assert "FILE-CRLF-01" not in rule_ids("echo hi\r\n", "cmd", is_file=True)
    assert "FILE-CRLF-01" not in rule_ids("Write-Host hi\r\n", "powershell5", is_file=True)


def test_crlf_does_not_leak_into_other_rules():
    assert rule_ids("echo hi\r\necho there\r\n", "bash", is_file=True) == {"FILE-CRLF-01"}


# --- here-strings ------------------------------------------------------------------
def test_here_string_body_is_not_scanned_as_code():
    text = "$h = @'\ngit status && rm -rf x\n'@\n"
    assert rule_ids(text, "powershell5") == set()


def test_here_string_crlf_closer_ok():
    assert "PS-HERE-01" not in rule_ids("$h = @'\r\nbody\r\n'@\r\n", "powershell5")


def test_here_string_unterminated_flagged():
    assert "PS-HERE-01" in rule_ids("$h = @'\nbody\n", "powershell5")


def test_block_comment_hides_code():
    assert rule_ids("<# a && b #>\nWrite-Host ok\n", "powershell5") == set()


# --- heredocs ----------------------------------------------------------------------
def test_bash_heredoc_body_skipped_by_syntax_rules():
    text = "cat <<'EOF'\ncmd /c dir > NUL\nEOF\necho done\n"
    assert rule_ids(text, "bash") == set()


def test_bash_heredoc_dash_form_and_terminator():
    ctx = build_ctx("cat <<-EOF\n\tbody\n\tEOF\necho after\n", "bash")
    assert ctx.body == {2, 3}
    assert [s.head for s in ctx.segs] == ["cat", "echo"]


def test_unterminated_heredoc_does_not_crash():
    assert rule_ids("python - <<EOF\nprint(1)\n", "bash") == set()


# --- long paths ---------------------------------------------------------------------
def test_path_over_259_chars_flagged():
    p = "C:\\" + "\\".join(["d" * 20] * 14) + "\\f.txt"
    assert len(p) >= 260
    assert "PATH-LEN-01" in rule_ids("type " + p, "cmd")


def test_path_under_260_not_flagged():
    p = "C:\\" + "\\".join(["d" * 20] * 5) + "\\f.txt"
    assert "PATH-LEN-01" not in rule_ids("type " + p, "cmd")


def test_ampersand_in_path_with_npm_flagged():
    assert "PATH-AMP-01" in rule_ids("cd 'C:/Users/example/Spool & Steel' && npm run build", "bash")


def test_ampersand_in_path_without_node_tooling_not_flagged():
    assert "PATH-AMP-01" not in rule_ids("cd 'C:/Users/example/Spool & Steel'", "bash")


# --- scanner behaviour --------------------------------------------------------------
def test_operators_inside_quotes_do_not_split():
    ctx = build_ctx("echo 'a && b' \"c | d\" ; echo e", "bash")
    assert [s.head for s in ctx.segs] == ["echo", "echo"]
    assert ctx.segs[0].arg_texts() == ["a && b", "c | d"]


def test_bash_env_prefix_is_not_the_head():
    seg = build_ctx("A=1 B=2 python x.py", "bash").segs[0]
    assert seg.head == "python" and [e.text for e in seg.env] == ["A=1", "B=2"]


def test_redirect_target_and_fd_dup_parsed():
    seg = build_ctx("tool 2>&1 > out.txt", "bash").segs[0]
    ops = [(t.text, g.text if g else None) for t, g in seg.redirs]
    assert ops == [("2>&1", None), (">", "out.txt")]
    assert seg.arg_texts() == []


def test_powershell_call_operator_head_is_next_word():
    assert build_ctx('& "C:\\x\\Python.EXE" a.py', "powershell5").segs[0].head == "python"


def test_powershell_assignment_prefix_is_skipped():
    assert build_ctx("$o = git status", "powershell5").segs[0].head == "git"


def test_powershell_doubled_single_quote_escape():
    seg = build_ctx("Write-Output 'it''s' x", "powershell5").segs[0]
    assert seg.arg_texts() == ["it's", "x"]


def test_cmd_caret_escapes_ampersand():
    ctx = build_ctx("echo a^&b & echo c", "cmd")
    assert len(ctx.segs) == 2 and ctx.segs[0].arg_texts() == ["a&b"]


def test_cmd_rem_and_colon_comments_ignored():
    assert rule_ids("rem rm -rf x\n:: ls -la\n", "cmd") == set()


def test_comment_text_is_ignored_in_bash():
    assert rule_ids("echo ok # cmd /c dir > NUL", "bash") == set()


def test_unknown_shell_raises():
    import pytest
    from shelltraps import check
    with pytest.raises(ValueError):
        check("x", "zsh")


def test_empty_input_is_clean():
    for sh in ("bash", "powershell5", "pwsh", "cmd"):
        assert rule_ids("", sh) == set()
        assert rule_ids("\n\n   \n", sh) == set()
