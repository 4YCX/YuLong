"""Create an explicit synthetic project in a fresh private directory."""

import argparse
from pathlib import Path
from yulong.db import DB
from yulong.product import command


def seed(root):
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    db = DB(root)
    pid = command(
        db,
        "project",
        name="星图 · Meridian",
        stage="方法验证",
        objective="比较两种采样方法，保留复现实验所需的证据。",
        next_step="复核基线，记录差异。",
    )["id"]

    def do(op, **kw):
        return command(db, op, project_id=pid, **kw)

    t = do(
        "task",
        name="核对两组样本的覆盖范围",
        owner="研究者",
        priority="P1",
        acceptance="列出两组的样本数量及排除原因",
    )
    do("transition", id=t["id"], base=1, state="InProgress")
    do("task", name="整理复现步骤", priority="P2", mode="External")
    do("session", name="独立复核", notes="这是手工会话，没有启动外部工具。")
    do(
        "note",
        name="抽样协议需要复核",
        category="Decision",
        body="## 检查清单\n\n- 检查分组是否互斥\n- 记录数据版本\n- 补充排除理由",
    )
    do("experiment", name="采样对照", task_id=t["id"])
    docs = root / "materials"
    docs.mkdir(mode=0o700)
    (docs / "notes.md").write_text("# 演示材料\n\n此文件只用于本地索引验证。")
    env = do("environment", name="本机资料", workdir=str(docs))
    do("index_asset", environment_id=env["id"], rel="notes.md", asset_type="Reports")
    command(db, "register_service", name="手工交接", adapter_id="l0-external")
    db.conn.close()
    return pid


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    seed(parser.parse_args().directory)
