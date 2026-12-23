"""Single-process Railway entry point."""
import json
import os

import uvicorn


def main():
    port = int(os.environ["PORT"])
    public_host = os.environ["RAILWAY_PUBLIC_DOMAIN"]
    local = f"127.0.0.1:{port}"
    os.environ.update(
        APP_ENV="production",
        MCP_SERVER_URL=f"http://{local}/mcp",
        MCP_ALLOWED_HOSTS=json.dumps([public_host, local]),
    )
    uvicorn.run("app.main:app", host="0.0.0.0", port=port, access_log=False)


if __name__ == "__main__":
    main()
