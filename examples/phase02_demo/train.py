"""Trusted CPU-only fixture. Run only with its own verified weights-only archive."""

import argparse
import hashlib
import json
import os
from pathlib import Path

# Pin CPU dispatch before loading torch, even on different CPU generations.
os.environ.update(
    MKL_CBWR="COMPATIBLE",
    ATEN_CPU_CAPABILITY="default",
    ONEDNN_MAX_CPU_ISA="SSE41",
    CUDA_VISIBLE_DEVICES="",
)
import torch  # noqa: E402

ROOT = Path(os.environ["YULONG_RUN_DIR"])
EXP = os.environ["YULONG_EXPERIMENT_ID"]
RUN = os.environ["YULONG_RUN_ID"]
FORMAT = "toy-torch-v1"


def fingerprint(obj):
    h = hashlib.sha256()

    def visit(x):
        if torch.is_tensor(x):
            h.update(str((x.dtype, tuple(x.shape))).encode())
            h.update(bytes(x.contiguous().reshape(-1).view(torch.uint8).tolist()))
        elif isinstance(x, dict):
            for k in sorted(x, key=str):
                visit(k)
                visit(x[k])
        elif isinstance(x, (list, tuple)):
            h.update(str(len(x)).encode())
            for v in x:
                visit(v)
        else:
            h.update(json.dumps(x, allow_nan=False).encode())
        h.update(b"\0")

    visit(obj)
    return h.hexdigest()


def write(name, content):
    tmp = ROOT / (name + ".incomplete")
    with tmp.open("xb") as f:
        if name.endswith(".pt"):
            torch.save(content, f)
        else:
            f.write(json.dumps(content, allow_nan=False).encode())
        f.flush()
        os.fsync(f.fileno())
    os.link(tmp, ROOT / name)
    tmp.unlink()
    fd = os.open(ROOT, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def train():
    p = argparse.ArgumentParser()
    p.add_argument("--steps", type=int, required=True)
    p.add_argument("--resume", type=Path)
    args = p.parse_args()
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    torch.use_deterministic_algorithms(True)
    torch.set_default_dtype(torch.float64)
    cfg = json.loads(Path("config.json").read_text())
    torch.manual_seed(cfg["seed"])
    x = torch.randn(cfg["samples"], 4)
    y = (x[:, 0:1] * 0.5 - x[:, 1:2] + x[:, 2:3].square()).tanh()
    model = torch.nn.Sequential(
        torch.nn.Linear(4, 8),
        torch.nn.Tanh(),
        torch.nn.Dropout(0.2),
        torch.nn.Linear(8, 1),
    )
    opt = torch.optim.SGD(model.parameters(), lr=cfg["learning_rate"], momentum=0.9)
    sched = torch.optim.lr_scheduler.StepLR(opt, step_size=12, gamma=0.85)
    step = cursor = 0

    def state():
        return dict(
            model=model.state_dict(),
            optimizer=opt.state_dict(),
            scheduler=sched.state_dict(),
            rng=torch.get_rng_state(),
            global_step=step,
            data_cursor=cursor,
        )

    def hashes():
        return {k: fingerprint(v) for k, v in state().items()}

    loaded = None
    if args.resume:
        ckpt = torch.load(args.resume, map_location="cpu", weights_only=True)
        if (
            ckpt["format"] != FORMAT
            or ckpt["experiment"] != EXP
            or ckpt["config"] != cfg
        ):
            raise ValueError("contract")
        saved = ckpt["state"]
        model.load_state_dict(saved["model"], strict=True)
        opt.load_state_dict(saved["optimizer"])
        sched.load_state_dict(saved["scheduler"])
        torch.set_rng_state(saved["rng"])
        step, cursor = saved["global_step"], saved["data_cursor"]
        if (
            step != cfg["split"]
            or cursor != step * cfg["batch"] % len(x)
            or not opt.state
            or sched.last_epoch != step
        ):
            raise ValueError("invalid training state")
        loaded = hashes()
        if loaded != {k: fingerprint(v) for k, v in saved.items()}:
            raise ValueError("state not restored")
    start = step
    first = None
    with (ROOT / "progress.jsonl").open("x") as progress:
        while step < args.steps:
            idx = (torch.arange(cfg["batch"]) + cursor) % len(x)
            opt.zero_grad(set_to_none=True)
            loss = (model(x[idx]) - y[idx]).square().mean()
            loss.backward()
            opt.step()
            sched.step()
            step += 1
            if first is None:
                first = step
            cursor = (cursor + cfg["batch"]) % len(x)
            progress.write(json.dumps({"step": step, "loss": loss.item()}) + "\n")
            progress.flush()
    if args.steps == cfg["split"]:
        write(
            "state.pt", dict(format=FORMAT, experiment=EXP, config=cfg, state=state())
        )
        path = ROOT / "state.pt"
        with path.open("rb") as f:
            sha = hashlib.file_digest(f, "sha256").hexdigest()
        member = dict(
            path=path.name,
            roles=list(state()),
            size=path.stat().st_size,
            sha256=sha,
            entry=True,
        )
        write(
            "manifest.json",
            dict(
                schema_version=1,
                sealed=True,
                step=step,
                format=FORMAT,
                run_id=RUN,
                experiment_id=EXP,
                members=[member],
            ),
        )
    result = dict(
        start_step=start,
        first_step=first,
        final_step=step,
        loaded=loaded,
        final=hashes(),
        loss=loss.item(),
        lr=sched.get_last_lr()[0],
        device="cpu",
        threads=torch.get_num_threads(),
        framework=str(torch.__version__),
    )
    write("result.json", result)
    print("optimizer steps", start, first, step, "loss", loss.item())


if __name__ == "__main__":
    train()
