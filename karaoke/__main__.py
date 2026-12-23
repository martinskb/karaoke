import argparse
import os
import secrets
import socket
import threading
from pathlib import Path

import httpx
import uvicorn

from karaoke.app import create_app
from karaoke.library import Library
from karaoke.queue import Queue

ROOT = Path(__file__).resolve().parents[1]


def lan_ip() -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect(("192.0.2.1", 9))  # não envia nada; só descobre a interface de saída
        return s.getsockname()[0]


def read_key(folder: Path, create: bool) -> str:
    if key := os.environ.get("KARAOKE_CHAVE"):
        return key
    path = folder / "chave"
    if not path.exists():
        if not create:
            raise SystemExit(f"Falta a chave da ponte: copie para {path} ou defina KARAOKE_CHAVE.")
        folder.mkdir(parents=True, exist_ok=True)
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
            file.write(secrets.token_urlsafe(32))
    return path.read_text().strip()


parser = argparse.ArgumentParser(prog="karaoke")
mode = parser.add_mutually_exclusive_group()
mode.add_argument("--rede", action="store_true", help="deixa celulares do mesmo Wi-Fi pedirem música")
mode.add_argument("--ponte", action="store_true", help="só guarda e entrega; o computador prepara")
mode.add_argument("--computador", metavar="URL", help="prepara as músicas da ponte e abre a tela aqui")
mode.add_argument("--migrar", metavar="URL", help="copia para a ponte as músicas já prontas daqui")
mode.add_argument("--tv", metavar="TELA", help="mostra o link que a TV abre (ex.: sala)")
mode.add_argument("--mcp", action="store_true", help="mostra a chave do MCP que corrige as letras")
parser.add_argument("--sem-preparo", action="store_true", help="com --computador: só a tela, quando outra máquina prepara")
parser.add_argument("--dados", type=Path, help="pasta dos dados")
parser.add_argument("--endereco", help="IP pelo qual os celulares chegam à ponte")
parser.add_argument("--porta", type=int, default=8000)
args = parser.parse_args()

if args.tv:
    from karaoke.guest import SCREEN, tv_key

    if not SCREEN.fullmatch(args.tv):
        raise SystemExit("use um nome curto para a tela: letras minúsculas e números")
    # a mesma escolha do atalho: com ponte ligada, a TV fala com ela; sem, com este computador
    bridge_file = ROOT / "data-computador" / "ponte"
    if bridge_file.exists():
        base, key = bridge_file.read_text().strip(), read_key(ROOT / "data-computador", create=False)
    else:
        base = f"http://{args.endereco or lan_ip()}:{args.porta}"
        key = read_key(args.dados or ROOT / "data", create=True)
    print(f"{base}/entrar-tv?k={tv_key(key)}&tela={args.tv}")
elif args.mcp:
    from karaoke.songs_mcp import mcp_key

    print(mcp_key(read_key(args.dados or ROOT / "data-computador", create=False)))
elif args.migrar:
    from karaoke import migrate

    key = read_key(ROOT / "data-computador", create=False)
    with httpx.Client(base_url=args.migrar, headers={"Authorization": f"Bearer {key}"}, timeout=120) as client:
        copied, kept, left = migrate.send(client, Library((args.dados or ROOT / "data") / "songs"))
        seen = client.get("/api/status").json()["you"]
    print(f"{copied} copiadas, {kept} já estavam na ponte.")
    for title, why in left:
        print(f"Ficou de fora: {title} ({why})")
    # se o Docker esconder o IP de quem chega, todos os celulares viram a mesma pessoa
    print(f"A ponte vê este computador como {seen} (o esperado é {lan_ip()}).")
    # daqui em diante o atalho liga este computador a essa ponte
    (ROOT / "data-computador" / "ponte").write_text(args.migrar)
elif args.computador:
    from karaoke import worker
    from karaoke.jobs import Jobs
    from karaoke.proxy import create_proxy

    data = args.dados or ROOT / "data-computador"
    key = read_key(data, create=False)
    library = Library(data / "songs")
    if not args.sem_preparo:
        client = httpx.Client(base_url=args.computador, headers={"Authorization": f"Bearer {key}"}, timeout=120)
        threading.Thread(target=worker.run, args=(client, library, Jobs(library)), daemon=True).start()
    uvicorn.run(create_proxy(args.computador, key), host="127.0.0.1", port=args.porta)
else:
    data = args.dados or ROOT / "data"
    library = Library(data / "songs")
    key = None
    if args.ponte:
        from karaoke.bridge import Dispatch

        key, jobs = read_key(data, create=True), Dispatch(library)
    else:
        from karaoke.jobs import Jobs

        jobs = Jobs(library)
    jobs.start()
    shared = args.rede or args.ponte
    lan = {"ip": args.endereco or lan_ip(), "port": args.porta} if shared else None
    if lan:
        print(f"Celulares na rede: leia o QR code na tela do karaokê ({lan['ip']}:{args.porta})")
    tv_secret = read_key(data, create=True) if args.rede else None
    uvicorn.run(create_app(library, jobs, Queue(data / "queue.json"), lan=lan, key=key, tv_secret=tv_secret),
                host="0.0.0.0" if shared else "127.0.0.1", port=args.porta, proxy_headers=False)
