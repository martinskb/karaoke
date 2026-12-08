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

## Karaokê no Umbrel

O Umbrel guarda as músicas e a fila; o notebook prepara as novas. Uma vez só:

1. Gere o arquivo: `uv run python ponte/pacote.py` (cria `dist/pilha.yml`, com o código e a
   chave da casa: não compartilhe).
2. No Portainer do Umbrel (porta 9000): **Stacks > Add stack**, nome `karaoke`, método
   **Upload**, escolha `dist/pilha.yml`.
3. **Deploy the stack** (a primeira vez leva alguns minutos).
4. Leve as músicas já prontas: `uv run python -m karaoke --migrar http://192.168.3.69:8420`.
   A partir daí o atalho **Karaokê** usa o Umbrel.

Para atualizar a ponte: gere de novo e, na pilha, cole o arquivo novo e **Update the stack**. As músicas ficam no
volume. Para voltar a usar só o notebook, apague `data-computador/ponte`.

## Tela da TV

Cada tela tem a sua fila e o seu QR code. No navegador do notebook (com o atalho ligado):
`http://localhost:8000/tv.html?tela=sala`.

Para uma TV, o link com a chave dela (não compartilhe) sai de:
`uv run python -m karaoke --tv sala`

Controle: setas escolhem, **OK** toca e pausa, seta direita pula, seta para cima liga a voz
guia, **Voltar** sai. As músicas já prontas ganham o áudio da TV na primeira vez que o
notebook ligar depois da atualização.

## App do Fire Stick

No stick, ligue a **Depuração ADB** (Minha Fire TV > Opções do desenvolvedor). No notebook,
com Java e o kit do Android:

`fire/instalar.sh IP-DO-STICK NOME-DA-TELA` (ex.: `fire/instalar.sh 192.168.3.7 tv3`)

O app só abre a tela da TV; o link com a chave dela é gravado na instalação. Depois de mudar o
app, `fire/gerar.sh` gera de novo. A chave de assinatura fica em `data-computador/`.
