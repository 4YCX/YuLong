"""Temporary, restricted SSH receiver for two explicitly approved disposable hosts.

Refuses to edit any preexisting authorized_keys. No key material goes into reports.
"""

import json
from pathlib import Path
from yulong.transport import worker
from yulong.transfers.engine import REMOTE
from yulong import resources
from yulong.core import check

# The forced command discards executable text and accepts only two structured actions.
GUARD = r"""
import shlex
import sys
from pathlib import Path
os.umask(0o077)
q=json.loads(shlex.split(os.environ["SSH_ORIGINAL_COMMAND"])[-1])
root=Path(__file__).resolve().parent
if q["expected"]!=identity():sys.exit(1)
if q["op"]=="identity":print(json.dumps({"identity":identity()}))
elif q["op"]=="receive" and type(q["size"]) is int and 0<q["size"]<=67108864:
    if q["path"] not in [str(root/n) for n in ("sample.pt","recovery.pt")]:sys.exit(1)
    if any(root.glob("*.partial")) and not q.get("offset"):sys.exit(1)
    print(json.dumps(receive(q)))
else:sys.exit(1)
"""

AUTH = r"""
from datetime import datetime,timedelta
from uuid import UUID
import re
def auth(q):
    root=Path.home()/".local"/"share"/"yulong-test"/str(UUID(q["session"]))
    require(root.resolve()==root and (root/"marker").read_text()==q["side"]+q["session"],"OTHER_SESSION")
    ssh=Path.home()/".ssh"
    keys=ssh/"authorized_keys"
    guard=root/"receiver.py"
    key=root/"peer"
    files=[key,root/"peer.pub",root/"known_hosts",root/"config"]
    if q["action"]=="generate":
        require(not any(os.path.lexists(p) for p in files),"EXISTING_KEYS")
        subprocess.run(["ssh-keygen","-q","-t","ed25519","-N","","-C","yulong-"+q["session"],"-f",str(key)],check=True)
        with files[2].open("x") as f:f.write(q["trusted"]+"\n")
        with files[3].open("x") as f:
            f.write('Host *\n  IdentitiesOnly yes\n  IdentityAgent none\n  IdentityFile "' +str(key)+'"\n  UserKnownHostsFile "'+str(files[2])+'"\n  HostKeyAlgorithms ssh-ed25519\n')
        return {"public":files[1].read_text().strip(),"config":str(files[3])}
    if q["action"]=="grant":
        require(ssh.is_dir() and ssh.resolve()==ssh and not ssh.stat().st_mode&0o022 and not os.path.lexists(keys),"EXISTING_AUTHORIZATION")
        require(re.fullmatch(r"ssh-ed25519 [A-Za-z0-9+/=]+ yulong-"+q["session"],q["public"]),"INVALID_PUBLIC_KEY")
        require(re.fullmatch(r"[/A-Za-z0-9_.-]+",sys.executable+str(guard)),"UNSAFE_PATH")
        expiry=(datetime.now()+timedelta(minutes=15)).strftime("%Y%m%d%H%M%S")
        line='restrict,expiry-time="'+expiry+'",command="'+sys.executable+' -I '+str(guard)+'" '+q["public"]+'\n'
        with guard.open("x") as f:f.write(q["script"])
        try:
            with keys.open("x") as f:f.write(line)
        except Exception:
            guard.unlink()
            raise
        return {"fingerprint":hashlib.sha256(line.encode()).hexdigest(),"expiry":expiry}
    if q["action"]=="revoke":
        require(not keys.is_symlink() and hashlib.sha256(keys.read_bytes()).hexdigest()==q["fingerprint"],"AUTH_CHANGED")
        keys.unlink()
        guard.unlink()
        return {"removed":not os.path.lexists(keys) and not guard.exists()}
    if q["action"]=="erase":
        for path in files:path.unlink()
        return {"removed":not any(os.path.lexists(p) for p in files)}
    raise RuntimeError("INVALID_ACTION")
OPS["auth"]=auth
"""


def invoke(db, session, side, action, **kwargs):
    return resources.call(
        db, side, "auth", AUTH, session=session, side=side, action=action, **kwargs
    )


def record(db, name, value):
    with (db.root / name).open("w") as f:
        json.dump(value, f)


def authorize(db, session, src, dst, known_hosts, artifact_ids=()):
    ep = resources.endpoint(db, db.get("resource", dst)["id"])
    key = f"[{ep['host']}]:{ep['port']}" if ep["port"] != 22 else ep["host"]
    lines = [
        s
        for s in Path(known_hosts).read_text().splitlines()
        if s.startswith(key + " ssh-ed25519 ")
    ]
    check(len(lines) == 1, "NEED_VERIFIED_KEY")
    data = invoke(db, session, src, "generate", trusted=lines[0])
    record(
        db,
        "peer-" + src + ".json",
        dict(session=session, src=src, dst=dst, config=data["config"]),
    )
    try:
        from uuid import UUID

        guard = GUARD
        if artifact_ids:
            allowed = tuple("code/.yulong/inputs/" + str(UUID(a)) for a in artifact_ids)
            guard = guard.replace('("sample.pt","recovery.pt")', repr(allowed))
            check(repr(allowed) in guard, "GUARD_SETUP")
        script = Path(worker.__file__).read_text() + "\n" + REMOTE + "\n" + guard
        grant = invoke(db, session, dst, "grant", public=data["public"], script=script)
    except BaseException:
        invoke(db, session, src, "erase")
        raise
    info = dict(session=session, src=src, dst=dst, config=data["config"], **grant)
    record(db, "peer-" + src + ".json", info)
    return info


def revoke(db, info):
    session, src, dst = info["session"], info["src"], info["dst"]
    try:
        result = invoke(db, session, dst, "revoke", fingerprint=info["fingerprint"])
        check(result["removed"], "AUTH_CLEANUP_FAILED")
    finally:
        check(invoke(db, session, src, "erase")["removed"], "KEY_CLEANUP_FAILED")
    record(db, "peer-" + src + ".json", dict(**info, removed=True))
