# Karaokê

```bash
uv run python -m karaoke
```

Abra http://127.0.0.1:8000. Precisa de `ffmpeg` instalado e de uma placa NVIDIA.
A primeira música baixa os modelos (alguns GB). Na bateria o preparo fica bem mais lento.

Testes:

```bash
uv run pytest && node --test tests/*.test.mjs
```

Treino: em "Cantar", clique em "Ligar microfone", use fone e "Calibrar" uma vez por microfone.

Prova da pontuação com a voz original (deve dar 85 ou mais, zero no silêncio):

```bash
node tests/selfcheck.mjs data/songs/<id>
```

Ajustes: no palco, o botão "Ajustes" liga e desliga cada ajuda ("Só cantar" ou "Treino").

Fila pelo celular (mesmo Wi-Fi):

```bash
uv run python -m karaoke --rede
```

A tela do PC mostra um QR code. Com o firewall ligado, libere a porta para a rede de casa:

```bash
sudo ufw allow from 192.168.3.0/24 to any port 8000 proto tcp
```

Use só em rede de confiança: o tráfego é HTTP, sem criptografia.

Dividido em dois (ponte guarda e entrega; computador prepara), para a futura instalação no Umbrel:

```bash
uv run python -m karaoke --ponte --porta 8100 --dados /tmp/ponte
```

```bash
uv run python -m karaoke --computador http://127.0.0.1:8100
```

A ponte cria o arquivo `chave` na pasta de dados dela; copie para `data-computador/chave`.
