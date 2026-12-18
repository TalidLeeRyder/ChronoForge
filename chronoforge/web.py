"""本地单进程工作台入口。首次运行生成仅本机可读的邀请文件。"""

import os
import secrets
from pathlib import Path

import uvicorn

from chronoforge.storage.db import load_settings


def main():
    load_settings()
    if not os.getenv("CF_INVITE"):
        path = Path("artifacts/invite.txt")
        path.parent.mkdir(exist_ok=True)
        if not path.exists():
            with os.fdopen(
                os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w"
            ) as f:
                f.write(secrets.token_urlsafe(18) + "\n")
        os.environ["CF_INVITE"] = path.read_text().strip()
        print("本地注册邀请码保存在 artifacts/invite.txt")
    uvicorn.run(
        "chronoforge.api.app:app",
        host="127.0.0.1",
        port=int(os.getenv("CF_PORT", "8765")),
        access_log=False,
    )


if __name__ == "__main__":
    main()
