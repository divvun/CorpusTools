"""Test convert2xml input selection and preflight."""

from unittest.mock import Mock

import pytest

from corpustools import convertermanager
from corpustools.corpuspath import make_corpus_path

POINTER = (
    b"version https://git-lfs.github.com/spec/v1\n"
    b"oid sha256:" + b"ab" * 32 + b"\nsize 12345\n"
)


@pytest.fixture
def dispatch(monkeypatch):
    """Exercise the CLI without external converters or worker processes."""
    monkeypatch.setattr(convertermanager, "sanity_check", lambda: None)
    dispatch = Mock()
    monkeypatch.setattr(convertermanager, "convert_serially", dispatch)
    monkeypatch.setattr(convertermanager, "convert_in_parallel", dispatch)
    return dispatch


@pytest.mark.parametrize("serial", [True, False])
def test_lfs_pointer_aborts_entire_batch(tmp_path, monkeypatch, dispatch, serial):
    folder = tmp_path / "corpus-sms-orig" / "admin"
    folder.mkdir(parents=True)
    first = folder / "first.txt"
    first.write_text("Sámi", encoding="utf-8")
    pointer = folder / "second.txt"
    pointer.write_bytes(POINTER)
    existing = tmp_path / "corpus-sms" / "converted" / "admin" / "first.txt.xml"
    existing.parent.mkdir(parents=True)
    existing.write_bytes(b"<existing/>")
    if serial:
        args = ["--serial", str(first), str(pointer)]
    else:
        # Directory discovery uses the sidecars, not the originals.
        make_corpus_path(str(first))
        make_corpus_path(str(pointer))
        args = [str(folder.parent)]
    monkeypatch.setattr("sys.argv", ["convert2xml", *args])

    with pytest.raises(SystemExit, match="git lfs pull") as exc:
        convertermanager.main()

    assert str(pointer) in str(exc.value)
    dispatch.assert_not_called()
    assert existing.read_bytes() == b"<existing/>"
    if serial:
        assert not list(folder.glob("*.xsl"))


@pytest.mark.parametrize(
    "content",
    [
        "Sámi".encode(),
        b"%PDF-1.7\n\x00\xff\x80",
        b"Read https://git-lfs.github.com/spec/v1",
        POINTER.replace(b"ab" * 32, b"bad"),
        POINTER.replace(b"12345", b"unknown"),
        POINTER + b"Part of an article.\n",
    ],
)
def test_non_pointers_are_dispatched(tmp_path, monkeypatch, dispatch, content):
    source = tmp_path / "corpus-sms-orig" / "example.txt"
    source.parent.mkdir()
    source.write_bytes(content)
    monkeypatch.setattr("sys.argv", ["convert2xml", str(source)])

    convertermanager.main()

    dispatch.assert_called_once()
    assert [f.orig for f in dispatch.call_args.args[0]] == [source]
    assert source.with_suffix(".txt.xsl").exists()


def test_only_check_selected_originals(tmp_path, monkeypatch, dispatch):
    source = tmp_path / "corpus-sms-orig" / "example.pdf"
    source.parent.mkdir()
    extended = POINTER.replace(b"oid ", b"ext-0-test sha256:" + b"cd" * 32 + b"\noid ")
    source.write_bytes(extended.replace(b"\n", b"\r\n"))
    path = make_corpus_path(str(source))
    path.metadata.set_variable("conversion_status", "goldstandard")
    path.metadata.write_file()
    monkeypatch.setattr("sys.argv", ["convert2xml", str(path.xsl)])

    convertermanager.main()
    assert dispatch.call_args.args[0] == []

    monkeypatch.setattr("sys.argv", ["convert2xml", "--goldstandard", str(path.xsl)])
    with pytest.raises(SystemExit, match="git lfs pull"):
        convertermanager.main()
    dispatch.assert_called_once()


def test_unselected_file_still_gets_metadata(tmp_path, monkeypatch, dispatch):
    source = tmp_path / "corpus-sms-orig" / "example.txt"
    source.parent.mkdir()
    source.write_text("Sámi", encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["convert2xml", "--goldstandard", str(source)])

    convertermanager.main()

    assert dispatch.call_args.args[0] == []
    assert source.with_suffix(".txt.xsl").exists()


def test_large_documents_are_not_opened(tmp_path, monkeypatch):
    source = tmp_path / "document.pdf"
    source.write_bytes(b"x" * 1024)
    opened = Mock()
    monkeypatch.setattr(type(source), "open", opened)

    assert not convertermanager.is_lfs_pointer(source)
    opened.assert_not_called()
