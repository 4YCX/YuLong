"""OpenSSH client. Remote command code is static, data is one quoted JSON argument."""

import json
import os
import re
import shlex
import subprocess
from pathlib import Path
from yulong.core import settings, check, Error, dump

OPTIONS = [
    "-T",
    "-oBatchMode=yes",
    "-oStrictHostKeyChecking=yes",
    "-oUpdateHostKeys=no",
    "-oForwardAgent=no",
    "-oClearAllForwardings=yes",
    "-oServerAliveInterval=10",
    "-oServerAliveCountMax=2",
    "-oControlMaster=no",
]
BOOT = """if command -v python3 >/dev/null; then py=python3; elif [ -x "$HOME/miniconda3/bin/python" ]; then py="$HOME/miniconda3/bin/python"; elif [ -x /opt/conda/bin/python ]; then py=/opt/conda/bin/python; else echo "YULONG_ERROR PYTHON_UNAVAILABLE" >&2; exit 42; fi; exec "$py" """


def valid(value, pattern=r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,252}"):
    check(isinstance(value, str) and re.fullmatch(pattern, value), "INVALID_ENDPOINT")
    return value


def options():
    try:
        timeout = int(os.getenv("YULONG_CONNECT_TIMEOUT", "7"))
    except ValueError:
        raise Error("INVALID_TIMEOUT") from None
    check(1 <= timeout <= 600, "INVALID_TIMEOUT")
    return [*OPTIONS, f"-oConnectTimeout={timeout}"]


def base():
    cfg = os.getenv("YULONG_SSH_CONFIG")
    path = Path(cfg) if cfg else settings() / "ssh_config"
    return ["ssh", *options(), *(["-F", str(path)] if cfg or path.is_file() else [])]


def classify(msg, rc):
    match = re.search(rb"YULONG_ERROR ([A-Z_]{1,48})", msg)
    if match:
        return match[1].decode()
    for needle, code in [
        (b"REMOTE HOST IDENTIFICATION HAS CHANGED", "HOST_IDENTITY_MISMATCH"),
        (b"Host key verification failed", "HOST_KEY_UNKNOWN"),
        (b"Permission denied", "AUTH_REQUIRED"),
        (b"Could not resolve hostname", "DNS_FAILED"),
        (b"timed out", "SSH_TIMEOUT"),
    ]:
        if needle in msg:
            return code
    return "SSH_UNREACHABLE" if rc == 255 else "REMOTE_COMMAND_FAILED"


def run(argv, timeout=25):
    try:
        p = subprocess.run(
            argv,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=timeout,
            env={**os.environ, "LC_ALL": "C"},
        )
    except subprocess.TimeoutExpired:
        raise Error("SSH_TIMEOUT") from None
    except OSError:
        raise Error("SSH_UNAVAILABLE") from None
    if p.returncode:
        raise Error(classify(p.stderr, p.returncode))
    return p.stdout


def resolve(ssh_alias=None, host=None, port=None, user=None):
    if ssh_alias:
        check(not any(v is not None for v in (host, user, port)), "INVALID_ENDPOINT")
        args = [valid(ssh_alias)]
    else:
        if port is None:
            port = 22
        check(isinstance(port, int) and 0 < port < 65536, "INVALID_ENDPOINT")
        args = [
            "-p",
            str(port),
            "-l",
            valid(user),
            valid(host, r"[A-Za-z0-9_:][A-Za-z0-9_.:-]{0,252}"),
        ]
    lines = run([*base(), "-G", *args], 10).decode().splitlines()
    fields = dict(line.split(" ", 1) for line in lines if " " in line)
    return dict(
        host=valid(fields["hostname"], r"[A-Za-z0-9_:][A-Za-z0-9_.:-]{0,252}"),
        port=int(fields["port"]),
        username=valid(fields["user"]),
        ssh_alias=ssh_alias,
    )


def destination(ep):
    if ep["ssh_alias"]:
        current = resolve(ep["ssh_alias"])
        check(all(ep[k] == v for k, v in current.items()), "HOST_IDENTITY_MISMATCH")
        return [ep["ssh_alias"]]
    return ["-p", str(ep["port"]), "-l", ep["username"], ep["host"]]


def command(q, extra=""):
    code = (
        Path(__file__).with_name("worker.py").read_text() + "\n" + extra + "\nmain()\n"
    )
    return BOOT + shlex.join(["-c", code, dump(q)])


def argv(ep, q, extra=""):
    key = ep.get("credential_ref")
    identity = ["-oIdentitiesOnly=yes", "-i", key] if key else []
    return [*base(), *identity, *destination(ep), command(q, extra)]


def request(ep, q, extra="", timeout=25):
    raw = run(argv(ep, q, extra), timeout)
    try:
        return json.loads(raw)
    except ValueError:
        raise Error("REMOTE_PROTOCOL") from None
