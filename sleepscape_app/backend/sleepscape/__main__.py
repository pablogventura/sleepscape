"""Process entry point. Admin and stream listen on different ports."""

import uvicorn

from sleepscape.api import create_app
from sleepscape.runtime import Runtime
from sleepscape.settings import load_settings


def main() -> None:
    settings = load_settings()
    runtime = Runtime(settings)
    app = create_app(runtime, settings)
    uvicorn.run(app, host=settings.admin_host, port=settings.admin_port, access_log=False)


if __name__ == "__main__":
    main()
