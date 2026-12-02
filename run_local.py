import argparse
import signal
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from display.local_console import serve_console
from rounds.local_office import OfficeHandler, serve_office


class ReadyOfficeHandler(OfficeHandler):
    def do_GET(self):
        if self.path == "/health":
            self.reply(200, {"status": "ready"})
        else:
            self.reply(404, {"status": "error", "code": "unknown_route"})


def serve(port):
    with TemporaryDirectory(prefix="qinghe-api-") as directory:
        root = Path(directory)
        with serve_console(root / "console.sqlite3") as console:
            console_url = f"http://127.0.0.1:{console.server_port}"
            with serve_office(root / "office.sqlite3", console_url, port) as office:
                office.RequestHandlerClass = ReadyOfficeHandler
                worker = Thread(target=console.serve_forever, kwargs={"poll_interval": 0.05})
                worker.start()
                try:
                    print(f"office=http://127.0.0.1:{office.server_port} console={console_url}", flush=True)
                    office.serve_forever(poll_interval=0.05)
                finally:
                    console.shutdown()
                    worker.join()


def interrupt(_signum, _frame):
    raise KeyboardInterrupt


def main():
    parser = argparse.ArgumentParser(description="启动青禾课堂办公端与现场端")
    parser.add_argument("--host", choices=["127.0.0.1"], default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8011)
    args = parser.parse_args()
    signal.signal(signal.SIGTERM, interrupt)
    try:
        serve(args.port)
    except KeyboardInterrupt:
        return


if __name__ == "__main__":
    main()
