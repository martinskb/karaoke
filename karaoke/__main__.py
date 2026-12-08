import argparse
import secrets
import socket
from pathlib import Path

import uvicorn

from karaoke.app import create_app
from karaoke.jobs import Jobs
from karaoke.library import Library
from karaoke.queue import Queue


def lan_ip() -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect(("192.0.2.1", 9))  # não envia nada; só descobre a interface de saída
        return s.getsockname()[0]


parser = argparse.ArgumentParser(prog="karaoke")
parser.add_argument("--rede", action="store_true", help="deixa celulares do mesmo Wi-Fi entrarem na fila")
args = parser.parse_args()

data = Path(__file__).resolve().parents[1] / "data"
library = Library(data / "songs")
jobs = Jobs(library)
jobs.start()
lan = {"ip": lan_ip(), "code": secrets.token_urlsafe(16)} if args.rede else None
if lan:
    print(f"Celulares na rede: abra o app no PC e leia o QR code ({lan['ip']})")
uvicorn.run(create_app(library, jobs, Queue(data / "queue.json"), lan=lan),
            host="0.0.0.0" if lan else "127.0.0.1", port=8000, proxy_headers=False)
