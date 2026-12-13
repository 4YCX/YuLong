import os
import pytest
from yulong.artifacts import register, show, verify
from yulong.core import Error


def test_files(lab, tmp_path):
    path = tmp_path / "玉 龙 '$HOME; $(false).pt"
    path.write_bytes(b"good")

    def add(**kwargs):
        return register(lab, "demo", "a", str(path), **kwargs)

    a = add(metadata_only=True)
    assert a["recoverability"] == "unknown"
    assert add(full=True)["id"] == a["id"]
    assert show(lab, a["id"])["recoverability"] == "verified"
    loc = a["locations"][0]
    path.write_bytes(b"evil")
    with pytest.raises(Error, match="SOURCE_CHANGED"):
        add()
    assert show(lab, a["id"])["locations"][0]["status"] == "corrupt"
    assert add(new_version=True, full=True)["id"] != a["id"]
    path.unlink()
    with pytest.raises(Error, match="MISSING"):
        verify(lab, loc)
    assert show(lab, a["id"])["locations"][0]["status"] == "missing"
    path.symlink_to("/etc/os-release")
    with pytest.raises(Error, match="UNSAFE_PATH"):
        add()
    path.unlink()
    os.mkfifo(path)
    with pytest.raises(Error, match="UNSAFE_PATH"):
        add()


def test_new_version_invalidates_old_location(lab, tmp_path):
    path = tmp_path / "test"
    path.write_bytes(b"aaa")
    a = register(lab, "demo", "a", str(path), full=True)
    path.write_bytes(b"bbb")
    b = register(lab, "demo", "a", str(path), full=True, new_version=True)
    assert show(lab, a["id"])["locations"][0]["status"] == "corrupt"
    assert b["recoverability"] == "verified"
