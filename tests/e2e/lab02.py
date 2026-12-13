"""Helpers for explicitly authorized Phase 02 test sessions."""

from yulong import resources
from yulong.core import uid, check, dump
from yulong.workspace import bindings
from fixture import setup, fixture

OPERATIONS = r"""
from uuid import UUID
def demo(q):
    root=Path.home()/".local"/"share"/"yulong-test"/str(UUID(q["session"]))
    require(root.resolve()==root and (root/"marker").read_text()==q["side"]+q["session"],"OTHER_SESSION")
    code=root/"code"
    require(code.resolve()==code,"UNSAFE_PATH")
    if q["action"]=="deploy":
        code.mkdir(mode=0o700)
        for name in ("train.py","config.json"):
            with (code/name).open("x") as f:f.write(q[name])
        env={"PATH":os.defpath,"HOME":str(root),"GIT_CONFIG_NOSYSTEM":"1","GIT_AUTHOR_DATE":"2020-01-01T00:00:00Z","GIT_COMMITTER_DATE":"2020-01-01T00:00:00Z"}
        for argv in (["init","-q"],["add","--","train.py","config.json"],["-c","user.name=Demo","-c","user.email=demo@localhost","commit","-qm","approved fixture"]):
            subprocess.run(["git",*argv],cwd=code,env=env,check=True,timeout=10,capture_output=True)
        return {"path":str(code),"python":sys.executable}
    if q["action"]=="remove":
        require({p.name for p in code.iterdir()}<={".git","train.py","config.json",".yulong"},"UNEXPECTED_REMAINDER")
        require(shutil.rmtree.avoids_symlink_attacks,"UNSAFE_PATH")
        shutil.rmtree(code)
        return {"removed":not code.exists()}
    raise RuntimeError("INVALID_ACTION")
OPS["demo"]=demo
"""


def operate(db, session, h, action, **params):
    return resources.call(
        db, h, "demo", OPERATIONS, session=session, side=h, action=action, **params
    )


def prepare(db, aliases, source, config, packages, expected=None):
    session = uid()
    db.project("demo", "CPU training continuity")
    for side, alias in zip("ab", aliases, strict=True):
        resources.register(db, side, ssh_alias=alias)
        r = resources.inspect_resource(db, side)
        if expected:
            check(expected[side] == r["identity_evidence"], "HOST_IDENTITY_MISMATCH")
    dirs = setup(db, session)
    info = dict(session=session, dirs=dirs)
    for h in dirs:
        env = operate(
            db, session, h, "deploy", **{"train.py": source, "config.json": config}
        )
        b = bindings.bind(db, "demo", h, env["path"])
        s = bindings.snapshot(db, b["id"], env["python"], "config.json", packages)
        bindings.validate(db, s["id"])
        info[h] = s
    check(
        info["a"]["git_commit"] == info["b"]["git_commit"]
        and info["a"]["config_hash"] == info["b"]["config_hash"],
        "CODE_NOT_REPRODUCIBLE",
    )
    (db.root / "lab.json").write_text(dump(info))
    return info


def cleanup(db, info):
    session = info["session"]
    for h in "ab":
        check(
            fixture(db, session, h, "inventory")["names"] == ["code", "marker"],
            "UNEXPECTED_REMAINDER",
        )
        operate(db, session, h, "remove")
        fixture(db, session, h, "remove")
        check(not fixture(db, session, h, "exists")["exists"], "CLEANUP_UNVERIFIED")
        with db.tx():
            for loc in db.rows(
                "SELECT * FROM location WHERE resource_id=?",
                db.get("resource", h)["id"],
            ):
                if loc["remote_path"].startswith(info["dirs"][h] + "/"):
                    db.change(
                        "location",
                        loc["id"],
                        status="missing",
                        verification_level="unknown",
                    )
            db.change("binding", info[h]["binding_id"], status="unknown")
