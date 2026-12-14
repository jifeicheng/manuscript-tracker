bind = "127.0.0.1:5000"
workers = 1
threads = 4
preload_app = False
control_socket_disable = True
timeout = 180
graceful_timeout = 300


def worker_exit(_server, worker):
    extensions = getattr(getattr(worker, "wsgi", None), "extensions", {})
    if "sync" in extensions:
        extensions["sync"].stop()
