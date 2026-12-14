from pathlib import Path

from flask import abort, send_from_directory
from werkzeug.routing import PathConverter
from werkzeug.utils import safe_join

from .config import AppError


class FrontendPath(PathConverter):
    # Keep /api on Flask's normal routing path, including 404 and 405.
    regex = r"(?!api(?:/|$))[^/].*?"


def register_frontend(app):
    dist = Path(app.config["FRONTEND_DIST"]).resolve()
    app.url_map.converters["frontend"] = FrontendPath

    @app.get("/", defaults={"path": ""})
    @app.get("/<frontend:path>")
    def frontend(path):
        if path:
            filename = safe_join(str(dist), path)
            if filename is None:
                abort(404)
            asset = path.startswith("assets/")
            if Path(filename).is_file():
                response = send_from_directory(dist, path, max_age=31536000 if asset else 0)
                if asset:
                    response.cache_control.immutable = True
                return response
            if asset or Path(path).suffix:
                abort(404)
        if not (dist / "index.html").is_file():
            raise AppError("前端资源尚未构建，请先打包前端或使用 Vite 开发服务器", 404)
        return send_from_directory(dist, "index.html", max_age=0)
