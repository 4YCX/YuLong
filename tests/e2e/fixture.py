"""Explicit real-host fixture operations, scoped to a fresh UUID under HOME."""

import json
from pathlib import Path
from yulong.resources import call
from yulong.core import now, dump, check

FIXTURE = r"""
from uuid import UUID

def fixture(q):
    session=str(UUID(q["session"]))
    root=Path.home()/".local"/"share"/"yulong-test"/session
    require(root.resolve()==root,"UNSAFE_PATH")
    op=q["action"]
    if op=="exists":
        return {"exists":root.exists()}
    if op=="create":
        root.mkdir(mode=0o700,parents=True,exist_ok=False)
        with (root/"marker").open("x") as f:f.write(q["marker"])
        return {"root":str(root),"free":shutil.disk_usage(root).free}
    require((root/"marker").read_text()==q["marker"],"OTHER_SESSION")
    if op=="check":return {"marker":(root/"marker").read_text()}
    if op=="remove":
        require(list(root.iterdir())==[root/"marker"],"UNEXPECTED_REMAINDER")
        (root/"marker").unlink()
        root.rmdir()
        return {"removed":True}
    if op=="inventory":return {"names":sorted(p.name for p in root.iterdir())}
    name=q["name"]
    require(Path(name).name==name and name not in ("","..","marker"),"INVALID_PATH")
    path=root/name
    if op=="generate":
        require(q["mib"] in (8,64),"SIZE_LIMIT")
        with path.open("xb") as f:
            for _ in range(q["mib"]):f.write(os.urandom(1024*1024))
        return {"size":path.stat().st_size}
    if op=="delete":
        require(path.is_file() and not path.is_symlink(),"UNSAFE_PATH")
        path.unlink()
        return {"deleted":name}
    if op=="digest":
        return {"size":path.stat().st_size,"sha256":subprocess.check_output(["sha256sum"],stdin=path.open("rb")).split()[0].decode()}
    raise RuntimeError("INVALID_ACTION")
OPS["fixture"]=fixture
"""


def fixture(db, session, side, action, name="", mib=8):
    result = call(
        db,
        side,
        "fixture",
        FIXTURE,
        session=session,
        marker=side + session,
        action=action,
        name=name,
        mib=mib,
    )
    with (Path(db.root) / "fixture.jsonl").open("a") as f:
        f.write(
            dump(
                dict(
                    time=now(),
                    side=side,
                    action=action,
                    session=session,
                    name=name,
                    result=result,
                )
            )
            + "\n"
        )
    return result


def setup(db, session):
    check(not fixture(db, session, "a", "exists")["exists"], "SESSION_EXISTS")
    check(not fixture(db, session, "b", "exists")["exists"], "SESSION_EXISTS")
    dirs = {"a": fixture(db, session, "a", "create")["root"]}
    if fixture(db, session, "b", "exists")["exists"]:
        raise RuntimeError("SHARED_STORAGE")
    dirs["b"] = fixture(db, session, "b", "create")["root"]
    for h in dirs:
        check(
            fixture(db, session, h, "check")["marker"] == h + session, "MARKER_MISMATCH"
        )
        with db.tx():
            r = db.get("resource", h)
            data = json.loads(r["profile_summary"])
            data["test_write"] = "ok"
            db.change("resource", r["id"], profile_summary=dump(data))
            db.event("resource", r["id"], "isolated_write_ok")
    return dirs
