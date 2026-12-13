# ADR 001 · 运行时与持久化

选择 Python 3.11+ 标准库、argparse、显式校验和 SQLite，避免运行时第三方依赖。实测 Python 3.12，系统无 ensurepip，使用 pip --python 引导。每次 CLI 为独立进程，SQLite 唯一约束和事务负责一致性，远端网络操作放在事务外。私有 SSH 配置可覆盖默认 XDG 路径，测试使用每端独立受信连接。为防止个人信息进入提交，项目使用本地 Git 身份。
