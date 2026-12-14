import atexit
import os

from flask import Flask
from flask_cors import CORS
from sqlalchemy.exc import IntegrityError
from werkzeug.exceptions import HTTPException

from .i18n import jsonify
from .config import AppError, BASE_DIR, database_path
from .crypto import Cipher, load_key
from .database import Database
from .frontend import register_frontend
from .models import SmtpConfig
from .routes import accounts, auth, settings, smtp, submissions
from .services.mailer import Mailer
from .services.sync_engine import BusyError, SyncEngine


def create_app(config=None):
    app = Flask(__name__, static_folder=None)
    app.config.from_mapping(
        DB_PATH=database_path(),
        START_SCHEDULER=os.environ.get("TRACKER_START_SCHEDULER", "1") == "1",
        CORS_ORIGINS=os.environ.get("TRACKER_CORS_ORIGINS", "").split(","),
        FRONTEND_DIST=BASE_DIR / "frontend_dist",
        MAX_CONTENT_LENGTH=65536,
    )
    app.config.update(config or {})
    app.json.ensure_ascii = False
    origins = app.config["CORS_ORIGINS"]
    if isinstance(origins, str):
        origins = origins.split(",")
    origins = [origin.strip() for origin in origins if origin.strip()]
    CORS(app, resources={r"/api/.*": {"origins": origins}})

    database = Database(app.config["DB_PATH"])
    cipher = Cipher(load_key(database))
    with database.write() as session:
        if session.get(SmtpConfig, 1) is None:
            session.add(SmtpConfig(id=1))
    mailer = Mailer(database, cipher)
    sync = SyncEngine(database, cipher, mailer)
    app.extensions.update(db=database, cipher=cipher, mailer=mailer, sync=sync)

    for module in (auth, submissions, accounts, smtp, settings):
        app.register_blueprint(module.bp, url_prefix="/api")
    register_frontend(app)

    @app.errorhandler(AppError)
    def application_error(error):
        result = {"error": str(error)}
        if isinstance(error, BusyError):
            result["sync"] = error.sync
        return jsonify(result), error.status

    @app.errorhandler(IntegrityError)
    def integrity_error(_):
        return jsonify(error="数据冲突，请刷新后重试"), 409

    @app.errorhandler(HTTPException)
    def http_error(error):
        messages = {400: "请求格式错误", 404: "接口不存在", 405: "请求方法不受支持",
                    413: "请求内容过大", 415: "请求内容格式不受支持"}
        return jsonify(error=messages.get(error.code, "服务器无法处理该请求")), error.code

    @app.errorhandler(Exception)
    def unexpected_error(error):
        app.logger.exception("API 处理失败")
        return jsonify(error="服务器处理请求时发生错误"), 500

    if app.config["START_SCHEDULER"]:
        sync.start()
        atexit.register(sync.stop)
    return app
