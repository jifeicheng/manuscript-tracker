import argparse
import signal

from app import create_app


def main():
    parser = argparse.ArgumentParser(description="学术稿件状态监控 Flask API")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=5000, type=int)
    parser.add_argument("--db", help="SQLite 文件路径")
    args = parser.parse_args()

    def terminate(_number, _frame):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, terminate)
    app = create_app({"DB_PATH": args.db} if args.db else None)
    try:
        app.run(host=args.host, port=args.port, use_reloader=False, threaded=True)
    finally:
        app.extensions["sync"].stop()


if __name__ == "__main__":
    main()
