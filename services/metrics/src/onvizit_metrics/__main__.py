import os

import uvicorn

from .app import create_app

port = int(os.environ.get("PORT", "8000"))
uvicorn.run(create_app(), host="0.0.0.0", port=port, access_log=False)  # noqa: S104
