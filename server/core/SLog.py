# 
# Re0 Server
# 
# Author: zhuWin <zhuwin666@gmail.com>
# 

# 261112: copied from /server/logging_setup.py, need test



"""统一日志初始化：**stdout + 服务端自建日志文件**。

- 默认日志文件：`logs/<kind>/<kind>_yyyyMMdd_HHmmss.log`（相对**当前工作目录**）。
- `--log-file <路径>` 可直接指定文件；`--log-dir <目录>` 指定目录（仍用默认文件名）。
- 目的：不再依赖 shell 重定向（如 pwsh `*> "logs/...$(Get-Date ...).log"`）才能落盘；
  每条记录即时 flush（`logging` 的 StreamHandler/FileHandler 默认行为），崩溃不丢。

（2026-10-09 第 8 轮，对应 TODO「服务端自行获取时间创建日志」。）
"""
from __future__ import annotations

import logging
import time
from pathlib import Path

_FMT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def setup_logging(kind: str, level: str = "INFO", log_file: str = "", log_dir: str = "") -> Path:
    """初始化 root logger（stdout + 文件），返回日志文件路径。

    kind: 服务端类型名（"version" / "world" / "field"），用于默认目录/文件名。
    """
    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    for h in list(root.handlers):          # 幂等：重复调用/重定向时不重复挂 handler
        root.removeHandler(h)
    sh = logging.StreamHandler()
    sh.setFormatter(logging.Formatter(_FMT))
    root.addHandler(sh)

    if log_file:
        path = Path(log_file)
    else:
        d = Path(log_dir) if log_dir else Path("logs") / kind
        path = d / f"{kind}_{time.strftime('%Y%m%d_%H%M%S')}.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    fh = logging.FileHandler(str(path), encoding="utf-8")
    fh.setFormatter(logging.Formatter(_FMT))
    root.addHandler(fh)
    return path
