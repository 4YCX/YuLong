"""Optional Git + SSH comparison. Share safety fixtures, bypass managed services."""

import argparse
import json
import os
from pathlib import Path
import time
import lab02
import peer
from phase02 import DEMO, ROOT, local_check
from yulong import resources
from yulong.core import uid, check, dump
from yulong.db import DB
from yulong.transfers import engine

RAW = r"""
from uuid import UUID
def manual(q):
    base=Path.home()/".local"/"share"/"yulong-test"/str(UUID(q["session"]))
    require(base.resolve()==base and (base/"marker").read_text()==q["side"]+q["session"],"OTHER_SESSION")
    root=base/"code"
    require(root.resolve()==root,"UNSAFE_PATH")
    out=root/".yulong"/"manual"
    target=root/".yulong"/"inputs"/str(UUID(q["aid"]))
    require(target.resolve()==target and out.resolve()==out,"UNSAFE_PATH")
    if q["prepare"]:
        target.parent.mkdir(mode=0o700,parents=True)
        return {"path":str(target)}
    out.mkdir(mode=0o700,parents=True)
    env={"PATH":os.defpath,"HOME":str(out),"TMPDIR":str(out),"YULONG_RUN_DIR":str(out),
         "YULONG_RUN_ID":str(UUID(q["run"])),"YULONG_EXPERIMENT_ID":q["session"],
         "MKL_NUM_THREADS":"1","OMP_NUM_THREADS":"1","OPENBLAS_NUM_THREADS":"1","CUDA_VISIBLE_DEVICES":""}
    cmd=[sys.executable,"-B","train.py","--steps"]
    if q["side"]=="a":cmd+=["30"]
    else:
        require(subprocess.check_output(["sha256sum",str(target)]).split()[0].decode()==q["sha256"],"CHECKSUM_MISMATCH")
        cmd+=["100","--resume",str(target)]
    with (out/"log").open("xb") as log:
        subprocess.run(cmd,cwd=root,env=env,timeout=90,stdout=log,stderr=log,check=True)
    result={"metrics":json.loads((out/"result.json").read_text())}
    if q["side"]=="a":
        src=out/"state.pt"
        result.update(size=src.stat().st_size,mtime=src.stat().st_mtime_ns,path=str(src),
            sha256=subprocess.check_output(["sha256sum",str(src)]).split()[0].decode())
    return result
OPS["manual"]=manual
"""


def main(args):
    os.umask(0o077)
    start = time.monotonic()
    root = args.evidence.resolve()
    check(not root.is_relative_to(ROOT), "PRIVATE_DIR_REQUIRED")
    path = root / "control.json"
    if args.action == "setup":
        root.mkdir(mode=0o700, parents=True)
        check(args.a and args.b and args.expected_dir, "MISSING_ARGS")
        db = DB(root)
        expected = {
            h: json.loads((args.expected_dir / (h + "-preflight.json")).read_text())[
                "expected"
            ]
            for h in "ab"
        }
        info = lab02.prepare(
            db,
            [args.a, args.b],
            (DEMO / "train.py").read_text(),
            (DEMO / "config.json").read_text(),
            ["torch"],
            expected,
        )
        d = dict(info=info, aid=uid(), elapsed_ms={})
    else:
        d = json.loads(path.read_text())
        db = DB(root)
        info = d["info"]

    def call(side, prepare=False):
        return resources.call(
            db,
            side,
            "manual",
            RAW,
            timeout=110,
            session=info["session"],
            side=side,
            aid=d["aid"],
            run=uid(),
            prepare=prepare,
            sha256=d.get("source", {}).get("sha256"),
        )

    if args.action == "source":
        d["source"] = call("a")
    elif args.action == "copy":
        check(args.temporary_peer_keys, "APPROVAL_REQUIRED")
        src = d["source"]
        dst = call("b", True)["path"]
        auth = peer.authorize(
            db,
            info["session"],
            "a",
            "b",
            args.temporary_peer_keys,
            artifact_ids=[d["aid"]],
        )
        try:
            opts = dict(id=uid(), attempt=uid(), path=dst, size=src["size"])
            argv = engine.peer(db, "b", auth["config"], dict(op="receive", **opts))
            counters = resources.call(
                db,
                "a",
                "direct",
                engine.REMOTE,
                path=src["path"],
                size=src["size"],
                mtime=src["mtime"],
                peer=argv,
            )
            check(
                counters["sent"] == counters["received"] == src["size"], "SHORT_WRITE"
            )
            resources.call(
                db, "b", "publish", engine.REMOTE, sha256=src["sha256"], **opts
            )
            d["bytes"] = counters["sent"]
        finally:
            peer.revoke(db, auth)
    elif args.action == "resume":
        os.environ["YULONG_ALLOWED_RESOURCES"] = "b"
        out = call("b")["metrics"]
        check(
            out["first_step"] == 31
            and out["final_step"] == 100
            and out["loaded"] == d["source"]["metrics"]["final"],
            "BAD_RESUME",
        )
        d["resumed"] = out
        d["files_scanned"] = local_check(
            root, dict(size_bytes=d["bytes"], sha256=d["source"]["sha256"])
        )
    elif args.action == "cleanup":
        lab02.cleanup(db, info)
        d["cleanup"] = "verified"
    d["elapsed_ms"][args.action] = round((time.monotonic() - start) * 1000)
    d["db_bytes"] = (
        db.one("PRAGMA page_count")["page_count"]
        * db.one("PRAGMA page_size")["page_size"]
    )
    d["local_bytes"] = sum(f.stat().st_size for f in root.rglob("*") if f.is_file())
    path.write_text(dump(d))
    print(args.action, d["elapsed_ms"][args.action], "ms")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action", choices=["setup", "source", "copy", "resume", "cleanup"]
    )
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--a")
    parser.add_argument("--b")
    parser.add_argument("--expected-dir", type=Path)
    parser.add_argument("--temporary-peer-keys", type=Path)
    main(parser.parse_args())
