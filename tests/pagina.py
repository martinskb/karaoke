import re


def files_of(client, page):
    """Abre a página e tudo o que ela pede, inclusive os import dos .js. Devolve {arquivo: status}."""
    seen, left = {}, [page]
    while left:
        path = left.pop()
        if path in seen:
            continue
        answer = client.get(path)
        seen[path] = answer.status_code
        if path.endswith((".html", ".js", ".css")):
            found = re.findall(r"""(?:from |import |src=|href=|url\()["']?(?:\./)?([\w/-]+\.(?:js|css|svg|png|woff2|webmanifest))""", answer.text)
            left += [f"/{name}" for name in found]
    return seen
