"""The command line end to end: cpbar cp / mv / rm / --version / no command, on real temporary files, and the helpers in utils."""
import runpy
import sys
from pathlib import Path

import pytest

import cpbar.utils as utils
from cpbar import core


@pytest.fixture(autouse=True)
def own_config(tmp_path, monkeypatch):
    """Learned speeds and the benchmark result go to a temporary config, never to the user's."""
    monkeypatch.setattr(utils, "CONFIG_FILE", tmp_path / "cfg" / "config.json")


def run(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["cpbar", *map(str, args)])
    core.main()


def test_no_command_prints_help_and_fails(monkeypatch, capsys):
    with pytest.raises(SystemExit) as e:
        run(monkeypatch)
    assert e.value.code == 1
    assert "usage: cpbar" in capsys.readouterr().out


def test_version(monkeypatch, capsys):
    with pytest.raises(SystemExit) as e:
        run(monkeypatch, "--version")
    assert e.value.code == 0
    assert capsys.readouterr().out.startswith("cpbar ")


def test_cp_copies_a_file(tmp_path, monkeypatch):
    src, dst = tmp_path / "a.txt", tmp_path / "b.txt"
    src.write_text("hola")
    run(monkeypatch, "cp", src, dst)
    assert dst.read_text() == "hola" and src.exists()


def test_cp_recursive_copies_a_tree(tmp_path, monkeypatch):
    (tmp_path / "src" / "sub").mkdir(parents=True)
    (tmp_path / "src" / "sub" / "f.txt").write_text("x" * 100)
    run(monkeypatch, "cp", "-r", tmp_path / "src", tmp_path / "dst")
    assert (tmp_path / "dst" / "sub" / "f.txt").read_text() == "x" * 100


def test_cp_dry_run_copies_nothing(tmp_path, monkeypatch, capsys):
    src, dst = tmp_path / "a.txt", tmp_path / "b.txt"
    src.write_text("hola")
    run(monkeypatch, "cp", "-n", src, dst)
    assert not dst.exists()
    assert capsys.readouterr().out


def test_cp_verify(tmp_path, monkeypatch):
    src, dst = tmp_path / "a.bin", tmp_path / "b.bin"
    src.write_bytes(bytes(range(256)) * 10)
    run(monkeypatch, "cp", "--verify", src, dst)
    assert dst.read_bytes() == src.read_bytes()


def test_mv_moves_a_file(tmp_path, monkeypatch):
    src, dst = tmp_path / "a.txt", tmp_path / "moved.txt"
    src.write_text("hola")
    run(monkeypatch, "mv", src, dst)
    assert dst.read_text() == "hola" and not src.exists()


def test_mv_dry_run_moves_nothing(tmp_path, monkeypatch):
    src, dst = tmp_path / "a.txt", tmp_path / "moved.txt"
    src.write_text("hola")
    run(monkeypatch, "mv", "-n", src, dst)
    assert src.exists() and not dst.exists()


def test_rm_force_removes_a_tree(tmp_path, monkeypatch):
    d = tmp_path / "gone"
    (d / "sub").mkdir(parents=True)
    (d / "sub" / "f.txt").write_text("x")
    run(monkeypatch, "rm", "-rf", d)
    assert not d.exists()


def test_rm_dry_run_removes_nothing(tmp_path, monkeypatch):
    f = tmp_path / "keep.txt"
    f.write_text("x")
    run(monkeypatch, "rm", "-n", f)
    assert f.exists()


def test_ctrl_c_exits_130(monkeypatch, capsys):
    def interrupted():
        raise KeyboardInterrupt
    monkeypatch.setattr(core, "_main", interrupted)
    with pytest.raises(SystemExit) as e:
        core.main()
    assert e.value.code == 130
    assert "cancelled" in capsys.readouterr().out


def test_python_dash_m(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["cpbar", "--version"])
    with pytest.raises(SystemExit):
        runpy.run_module("cpbar", run_name="__main__")
    assert capsys.readouterr().out.startswith("cpbar ")


@pytest.mark.parametrize("seconds, text", [(-1, "calculating..."), (5, "5s"), (125, "2m 5s"), (3725, "1h 2m")])
def test_format_time(seconds, text):
    assert utils.format_time(seconds) == text


@pytest.mark.parametrize("speed, unit", [(10, "B/s"), (2048, "KB/s"), (5 * 1024 ** 2, "MB/s"), (3 * 1024 ** 3, "GB/s"), (2 * 1024 ** 4, "TB/s")])
def test_format_speed(speed, unit):
    assert utils.format_speed(speed).endswith(unit)


def test_config_round_trip():
    assert utils.load_config() == {}
    utils.save_config({"optimal_parallel_workers": 6})
    assert utils.load_config()["optimal_parallel_workers"] == 6
    assert utils.get_optimal_workers() == 6


def test_broken_config_is_empty():
    utils.CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    utils.CONFIG_FILE.write_text("{not json")
    assert utils.load_config() == {}


def test_estimate_time_is_text():
    for op in ("cp", "mv", "rm"):
        assert isinstance(utils.estimate_operation_time(50 * 1024 ** 2, op), str)


def test_system_directories(tmp_path):
    assert utils.is_system_directory(Path("/usr/bin"))
    assert not utils.is_system_directory(tmp_path)


@pytest.mark.parametrize("op, key", [("cp", "copy_speeds_mbps"), ("mv", "move_speeds_mbps"), ("rm", "delete_speeds_mbps")])
def test_progress_bar_on_a_terminal(op, key, capsys):
    """The interactive bar (a terminal is not there under pytest): it draws, completes and learns the speed of the operation."""
    from cpbar.ui import ProgressBar
    bar = ProgressBar(total_items=2, total_bytes=4 * 1024 ** 2, operation=op)
    bar.is_tty = True
    bar.start_time -= 2                               # long enough for its speed to be kept
    for name in ("uno.bin", "dos.bin"):
        bar.update(name, 2 * 1024 ** 2)
        bar._update_tty_display(force=True)
        bar.complete_item()
    bar.finish()
    assert capsys.readouterr().out
    assert len(utils.load_config()[key]) == 1
