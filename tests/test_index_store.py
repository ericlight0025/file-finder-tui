"""索引快取（SQLite）的保存、還原與異常處理；只使用暫存資料。"""

import sqlite3
from pathlib import Path
from threading import Event

import pytest

import finder
import finder.index_store
import finder.scanner
from finder import FlatIndex, IndexStore, scan_names


def make_index(config, database):
    index = FlatIndex(IndexStore(database))
    index.configure(tuple(root.path for root in config.roots), config.extensions, config.excludes)
    return index


def test_restart_restores_full_index_without_enumeration(project, monkeypatch):
    config, file = project
    database = file.with_name("cache.sqlite3")
    for number in range(230):
        (config.roots[0].path / f"report{number:03}.txt").touch()
    (config.roots[1].path / "deep").mkdir()
    (config.roots[1].path / "deep" / "report-deep.txt").touch()
    first = make_index(config, database)
    assert first.rebuild(Event()).complete
    monkeypatch.setattr(finder.scanner.os, "scandir", lambda *_: pytest.fail("從快取還原不得掃描磁碟"))
    restored = make_index(config, database)
    assert restored.load_cache(Event())
    state = restored.state()
    assert state.ready and state.from_cache and state.entries == first.state().entries
    report = scan_names(config, "report", index=restored)
    assert report.total == 231 and report.complete
    assert any(item.path == config.roots[1].path / "deep" / "report-deep.txt" for item in report.items)


def test_cache_is_only_used_for_same_roots_types_and_excludes(project):
    config, file = project
    database = file.with_name("cache.sqlite3")
    make_index(config, database).rebuild(Event())
    changed = FlatIndex(IndexStore(database))
    changed.configure(tuple(root.path for root in config.roots), ("sql",), config.excludes)
    assert not changed.load_cache(Event())
    other_roots = FlatIndex(IndexStore(database))
    other_roots.configure((config.roots[0].path,), config.extensions, config.excludes)
    assert not other_roots.load_cache(Event())


@pytest.mark.parametrize("kind", ["corrupt", "foreign", "newer-version"])
def test_invalid_database_is_preserved_and_search_uses_memory(project, kind):
    config, file = project
    database = file.with_name("cache.sqlite3")
    if kind == "corrupt":
        database.write_bytes(b"not a database")
    else:
        with sqlite3.connect(database) as connection:
            if kind == "foreign":
                connection.execute("CREATE TABLE private_data(value TEXT)")
            else:
                connection.execute("CREATE TABLE flat_meta(version INTEGER, signature TEXT, built_at REAL)")
                connection.execute("INSERT INTO flat_meta VALUES (99, 'x', 1.0)")
                connection.execute("CREATE TABLE flat_chunks(id INTEGER PRIMARY KEY, payload TEXT)")
    original = database.read_bytes()
    index = make_index(config, database)
    assert not index.load_cache(Event()) and index.store.error
    (config.roots[0].path / "report.txt").touch()
    assert index.rebuild(Event()).complete
    assert scan_names(config, "report", index=index).total == 1
    assert database.read_bytes() == original


@pytest.mark.parametrize("payload", [
    '[["relative", [["report.txt", false, 1.0]]]]',
    '[["{root}", [["..", true, 1.0]]]]',
    '[["{root}", [["a\\\\b.txt", false, 1.0]]]]',
    '[["{root}", [["a/b.txt", false, 1.0]]]]',
    '[["{root}", [["report.txt", "no", 1.0]]]]',
    '[["{root}", [["report.txt", false, "yesterday"]]]]',
    '[["{root}", [["report.txt", false, 1e99]]]]',
    '[["{root}", [["bad\\u0000.txt", false, 1.0]]]]',
    '{"not": "a list"}',
])
def test_tampered_records_are_rejected_as_a_whole(project, payload):
    """竄改的快取不可注入路徑或錯誤型別；整份拒用並重新掃描。"""
    config, file = project
    database = file.with_name("cache.sqlite3")
    index = make_index(config, database)
    index.rebuild(Event())
    root = str(config.roots[0].path).replace("\\", "\\\\")
    with sqlite3.connect(database) as connection:
        connection.execute("DELETE FROM flat_chunks")
        connection.execute("INSERT INTO flat_chunks (payload) VALUES (?)", (payload.replace("{root}", root),))
    assert not make_index(config, database).load_cache(Event())


def test_oversized_chunk_rejects_whole_cache(project, monkeypatch):
    """不使用缺了一段的索引；整份拒用，改由背景重掃。"""
    config, file = project
    database = file.with_name("cache.sqlite3")
    (config.roots[0].path / "report.txt").touch()
    make_index(config, database).rebuild(Event())
    monkeypatch.setattr(finder.index_store, "MAX_CHUNK_BYTES", 5)
    restored = make_index(config, database)
    assert not restored.load_cache(Event())
    assert not restored.state().ready


def test_cancelled_rebuild_is_not_persisted_and_keeps_previous_index(project):
    config, file = project
    database = file.with_name("cache.sqlite3")
    (config.roots[0].path / "old.txt").touch()
    index = make_index(config, database)
    index.rebuild(Event())
    (config.roots[0].path / "new.txt").touch()
    cancel = Event()
    cancel.set()
    assert index.rebuild(cancel) is None
    assert scan_names(config, "new", index=index).total == 0
    assert scan_names(config, "old", index=index).total == 1
    restored = make_index(config, database)
    restored.load_cache(Event())
    assert scan_names(config, "new", index=restored).total == 0


def test_clear_only_removes_cache_records_not_source_files(project):
    config, file = project
    database = file.with_name("cache.sqlite3")
    source = config.roots[0].path / "keep.txt"
    source.write_text("內容", encoding="utf-8")
    index = make_index(config, database)
    index.rebuild(Event())
    index.clear()
    assert source.read_text(encoding="utf-8") == "內容"
    assert index.state().entries == 0 and not index.state().ready
    assert not make_index(config, database).load_cache(Event())
    assert database.exists()


def test_write_failure_stays_nonfatal(project, monkeypatch):
    config, file = project
    database = file.with_name("cache.sqlite3")
    (config.roots[0].path / "report.txt").touch()

    def broken(*args, **kwargs):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(finder.index_store.sqlite3, "connect", broken)
    index = make_index(config, database)
    assert index.rebuild(Event()).complete
    assert index.store.error and "記憶體索引" in index.store.error
    assert scan_names(config, "report", index=index).total == 1


def test_locked_database_is_a_warning_not_a_permanent_error(project, monkeypatch):
    config, file = project
    database = file.with_name("cache.sqlite3")

    def locked(*args, **kwargs):
        error = sqlite3.OperationalError("database is locked")
        error.sqlite_errorcode = sqlite3.SQLITE_BUSY
        raise error

    monkeypatch.setattr(finder.index_store.sqlite3, "connect", locked)
    index = make_index(config, database)
    index.rebuild(Event())
    assert index.store.warning and not index.store.error
    monkeypatch.undo()
    index.rebuild(Event())
    assert not index.store.warning
    assert make_index(config, database).load_cache(Event())


@pytest.mark.parametrize("code,transient", [
    (sqlite3.SQLITE_BUSY, True), (sqlite3.SQLITE_LOCKED, True), (sqlite3.SQLITE_BUSY | (2 << 8), True),
    (sqlite3.SQLITE_IOERR, False), (sqlite3.SQLITE_READONLY, False), (None, False),
])
def test_only_busy_or_locked_sqlite_errors_are_transient(code, transient):
    error = sqlite3.OperationalError("模擬錯誤")
    if code is not None:
        error.sqlite_errorcode = code
    assert IndexStore._transient(error) is transient
    assert not IndexStore._transient(ValueError("索引版本不符"))


def test_cache_never_uses_pickle():
    """pickle 載入被竄改的檔案可執行程式；快取只能用 JSON 文字。"""
    source = Path(finder.__file__).parent
    for module in source.glob("*.py"):
        assert "pickle" not in module.read_text(encoding="utf-8").replace("不使用 pickle", "").replace("被竄改的 pickle", "")
