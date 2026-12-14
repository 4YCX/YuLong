"""Equivalent Git/OpenSSH control. Uses isolation, identity and restricted byte
receiver fixtures only. No YuLong workflow, managed Run, migration or GUI."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime
import os
from pathlib import Path
import resource
import time

from yulong import resources
from yulong.core import uid, check, dump, Error
from yulong.db import DB
from yulong.transfers import engine
from phase02 import local_check, ROLES
from phase03 import begin
import workflow_lab as lab
from measure import Measure
import peer

# Bounded commands use the same Python, environment, input and tracked entry
# as the managed path. Each process has an independent output/log directory.
SCRIPT = r"""
from uuid import UUID
from datetime import datetime, timezone
def plain(q):
    base=Path.home()/".local"/"share"/"yulong-test"/str(UUID(q["session"]))
    require(base.resolve()==base and (base/"marker").read_text()==q["side"]+q["session"],"OTHER_SESSION")
    root=base/"code"
    run_id=str(UUID(q["run"]))
    target=root/".yulong"/"inputs"/str(UUID(q["aid"]))
    out=root/".yulong"/run_id
    require(all(p.resolve()==p for p in (root,target,out)),"UNSAFE_PATH")
    def sha(p):
        with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
    if q["action"]=="progress":
        p=out/"progress.jsonl"
        if not p.is_file():return {"step":None}
        with p.open("rb") as f:
            f.seek(max(0,p.stat().st_size-32768))
            for line in reversed(f.read(32768).splitlines()):
                try:return {"step":json.loads(line)["step"]}
                except ValueError:continue
        return {"step":None}
    if q["action"]=="prepare":
        target.parent.mkdir(mode=0o700,parents=True)
        return {"path":str(target)}
    require(subprocess.check_output(["git","rev-parse","HEAD"],cwd=root).decode().strip()==q["commit"],"CODE_CHANGED")
    require(not subprocess.check_output(["git","diff","--name-only","HEAD"],cwd=root),"DIRTY")
    require(sha(root/"config.json")==q["cfg"],"CONFIG_CHANGED")
    command=[sys.executable,"-B","-u","train.py","--steps","30" if q["side"]=="b" else "100"]
    if q["action"]=="resume":
        require(q["side"]=="a" and sha(target)==q["digest"],"CHECKSUM_MISMATCH")
        command+=["--resume",str(target)]
    out.mkdir(mode=0o700,parents=True,exist_ok=False)
    env=dict(PATH=os.defpath,HOME=str(out),TMPDIR=str(out),LANG="C.UTF-8",
        YULONG_RUN_DIR=str(out),YULONG_RUN_ID=run_id,YULONG_EXPERIMENT_ID=q["experiment"],
        PYTHONNOUSERSITE="1",YULONG_INPUTS="{}",MKL_NUM_THREADS="1",
        OMP_NUM_THREADS="1",OPENBLAS_NUM_THREADS="1",CUDA_VISIBLE_DEVICES="")
    with (out/"log").open("xb") as f:
        with subprocess.Popen(command,cwd=root,env=env,stdout=f,stderr=f) as p:
            start=datetime.now(timezone.utc).isoformat()
            status=p.wait(timeout=150)
            end=datetime.now(timezone.utc).isoformat()
    require(status==0,"TRAINING_FAILED")
    result=dict(id=run_id,experiment=q["experiment"],started=start,ended=end,exit=status,
                metrics=json.loads((out/"result.json").read_text()),log=sha(out/"log"),
                tail=(out/"log").read_bytes()[-512:].decode(errors="replace"))
    if q["side"]=="b":
        src=out/"state.pt"
        m=json.loads((out/"manifest.json").read_text())
        require(m["sealed"] and m["step"]==30 and m["run_id"]==run_id and m["experiment_id"]==q["experiment"] and m["format"]=="toy-torch-v1","BAD_MANIFEST")
        entry,=m["members"]
        require(entry["entry"] and entry["path"]==src.name and entry["size"]==src.stat().st_size and sha(src)==entry["sha256"],"BAD_MEMBER")
        result.update(size=src.stat().st_size,mtime=src.stat().st_mtime_ns,path=str(src),sha256=entry["sha256"],roles=entry["roles"])
    return result
OPS["plain"]=plain
"""


def run(args):
    check(args.temporary_peer_keys, "APPROVAL_REQUIRED")
    db, info, _, start, result = begin(args, managed=False)
    ids = {k: uid() for k in ("baseline", "method", "resume")}
    experiments = {k: uid() for k in ("baseline", "method")}
    aid = uid()

    def call(name, action="train", digest=None):
        side = "b" if name == "method" else "a"
        conn = DB(db.root)
        with closing(conn.conn):
            return resources.call(
                conn,
                side,
                "plain",
                SCRIPT,
                timeout=170,
                session=info["session"],
                side=side,
                action=action,
                aid=aid,
                run=ids[name],
                experiment=experiments["baseline" if name == "baseline" else "method"],
                commit=info[side]["git_commit"],
                cfg=info[side]["config_hash"],
                digest=digest,
            )

    timer = Measure(db)
    check(
        info["a"]["git_commit"] == info["b"]["git_commit"]
        and info["a"]["config_hash"] == info["b"]["config_hash"],
        "PREPARE",
    )
    result.update(prepare=True, ids=ids)
    with ThreadPoolExecutor(max_workers=2) as pool:
        issued = time.monotonic()
        futures = {key: pool.submit(call, key) for key in ("baseline", "method")}
        result["parallel_submit_s"] = time.monotonic() - issued
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            time.sleep(1)
            observed = {k: call(k, "progress")["step"] for k in futures}
            if all(observed.values()) and not any(f.done() for f in futures.values()):
                result["parallel_steps"] = observed
                break
            if any(f.done() for f in futures.values()):
                break
        src = futures["method"].result()
        check(
            src["metrics"]["final_step"] == 30 and set(src["roles"]) == set(ROLES),
            "BAD_SEGMENT",
        )
        result["blocked"] = src["metrics"]["final_step"] < 100
        base = futures["baseline"].result()
    check(
        result.get("parallel_steps")
        and result["blocked"]
        and base["metrics"]["final_step"] == 100,
        "EARLY_COMPARE",
    )
    left = max(x["started"] for x in (base, src))
    right = min(x["ended"] for x in (base, src))
    overlap = (
        datetime.fromisoformat(right) - datetime.fromisoformat(left)
    ).total_seconds()
    check(overlap > 0, "NO_OVERLAP")
    result.update(overlap=[left, right, overlap], baseline=base, source=src)
    (db.root / "segments.json").write_text(dump(result))
    dst = call("resume", "prepare")["path"]
    auth = peer.authorize(
        db, info["session"], "b", "a", args.temporary_peer_keys, artifact_ids=[aid]
    )
    try:
        opts = dict(id=uid(), attempt=uid(), path=dst, size=src["size"])
        argv = engine.peer(db, "a", auth["config"], dict(op="receive", **opts))
        counters = resources.call(
            db,
            "b",
            "direct",
            engine.REMOTE,
            path=src["path"],
            size=src["size"],
            mtime=src["mtime"],
            peer=argv,
        )
        check(counters["sent"] == counters["received"] == src["size"], "SHORT_WRITE")
        resources.call(db, "a", "publish", engine.REMOTE, sha256=src["sha256"], **opts)
        result["bytes_sent"] = counters["sent"]
    finally:
        peer.revoke(db, auth)
    os.environ["YULONG_ALLOWED_RESOURCES"] = "a"
    try:
        resources.active(db, "b")
        raise AssertionError("source unrestricted")
    except Error as e:
        check(e.code == "RESOURCE_DENIED", "SOURCE_RESTRICTION")
    resumed = call("resume", "resume", src["sha256"])
    out = resumed["metrics"]
    check(
        resumed["experiment"] == src["experiment"]
        and out["start_step"] == 30
        and out["first_step"] == 31
        and out["loaded"] == src["metrics"]["final"]
        and out["final_step"] == 100
        and set(out["final"]) == set(ROLES)
        and all(
            out[k] == base["metrics"][k] for k in ("framework", "loss", "lr", "final")
        ),
        "COMPARE",
    )
    result.update(
        core=timer.finish(),
        resumed=resumed,
        parent=src["id"],
        compare=True,
        denied=True,
    )
    result.update(
        wall_s=round(time.monotonic() - start, 3),
        ssh_total=Path(os.environ["YL_CALLS"]).stat().st_size,
        files_scanned=local_check(
            db.root.parent, dict(size_bytes=src["size"], sha256=src["sha256"])
        ),
    )
    (db.root / "before.json").write_text(dump(result))
    os.environ.pop("YULONG_ALLOWED_RESOURCES")
    t = time.monotonic()
    result.update(
        cleanup=lab.cleanup(db, info), cleanup_s=round(time.monotonic() - t, 3)
    )
    for name, kind in [
        ("self", resource.RUSAGE_SELF),
        ("children", resource.RUSAGE_CHILDREN),
    ]:
        result[name] = dict(peak_kib=resource.getrusage(kind).ru_maxrss)
    (db.root / "result.json").write_text(dump(result))
    print("PASS", result["core"]["wall_s"], overlap, result["bytes_sent"])


if __name__ == "__main__":
    run(lab.options())
