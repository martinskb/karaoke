[English](README.md) | **Português**

# Lá em casa

Karaokê caseiro a partir de vídeos do YouTube. Escolha uma música: o computador separa as vozes,
sincroniza a letra e toca. Com o microfone ligado, ele dá nota enquanto você canta. Os celulares
pedem músicas por QR code, e a TV toca com um app para Fire Stick. Interface em português.

- Letra palavra por palavra, em português, inglês e japonês (com romaji)
- Pontuação em tempo real, recordes por música e ajudas de treino (guia de afinação, repetir trecho)
- Tom e velocidade ajustáveis enquanto a música toca
- Pelo celular, sem instalar nada: baixar música nova, entrar na vez de cantar e controlar a tela
- Tela de TV controlada pelo controle remoto, com voz guia que liga e desliga
- Três jeitos de rodar: **só o computador**, **servidor guarda e o computador processa**, ou
  **o servidor faz tudo**

## O que precisa

| | |
|---|---|
| Computador | Linux, placa NVIDIA (testado com 6 GB), 8 GB de RAM ou mais |
| Programas | [uv](https://docs.astral.sh/uv/) e `ffmpeg` |
| TV (opcional) | Fire TV Stick com Fire OS (o modelo com Vega OS não serve) |
| Servidor (opcional) | para só guardar: qualquer máquina com Docker (por exemplo, Umbrel com Portainer). Para processar: precisa de placa NVIDIA |

| Jeito | Quem guarda | Quem separa as vozes |
|---|---|---|
| Só o computador | computador | computador |
| Servidor + computador | servidor (pode ser fraco) | computador |
| Servidor faz tudo | servidor com placa NVIDIA | servidor |

A primeira música baixa os modelos (alguns GB) e demora. Na bateria o preparo fica bem mais lento.
Com 8 GB de RAM a folga é pequena: feche programas pesados enquanto uma música é preparada, e tenha
swap em disco (zram não aumenta a memória).

## Só o computador

```bash
uv run python -m karaoke
```

Abra http://127.0.0.1:8000, busque a música e clique em **Cantar**. Nesse modo nada sai do computador.

Para celulares e TVs entrarem (mesmo Wi-Fi):

```bash
uv run python -m karaoke --rede
```

Com firewall ligado, libere a porta para a rede de casa (troque a faixa pela sua):

```bash
sudo ufw allow from SUA-REDE/24 to any port 8000 proto tcp
```

`scripts/karaoke.sh` faz isso em segundo plano (sem terminal, usa o systemd) e abre o navegador;
`scripts/karaoke.sh desligar` desliga. Dá para criar um atalho no menu apontando para ele.

**Treino:** em "Cantar", clique em "Ligar microfone", use fone e faça "Calibrar" uma vez por
microfone. O botão "Ajustes" liga e desliga cada ajuda ("Só cantar" ou "Treino").

## TV com Fire Stick

No stick, libere as opções de desenvolvedor (Minha Fire TV > Sobre: clique 7 vezes no nome do
aparelho) e ligue a **Depuração ADB**. No computador, instale um JDK 17, o `adb` e o Android SDK
(build-tools e uma plataforma, em `~/Android/Sdk`).

```bash
fire/instalar.sh IP-DO-STICK NOME-DA-TELA
```

Por exemplo, `fire/instalar.sh IP-DO-STICK sala`. Na primeira vez, aceite o aviso na TV e rode de
novo. Cada tela tem o próprio QR code.

Sem servidor, o computador precisa estar ligado com `--rede` para a TV funcionar, e de preferência
com IP fixo no roteador: o endereço fica gravado no stick.

**Controle:** setas escolhem e **OK** toca e pausa. Durante a música, as setas dos lados voltam e
avançam 5 segundos, a seta para cima troca entre só o instrumental, com vocais de apoio e original,
a seta para baixo liga e desliga a linha de afinação, **≡** muda o tom, e **Voltar** sai. Na lista, as
setas dos lados alternam entre mais novas, mais cantadas e favoritas, e **≡** marca a favorita.

**Baixar e cantar são listas separadas:** "Baixar" só prepara a música. Quem toca em **Cantar** numa
música pronta entra na vez, que aparece no topo da TV e na tela "A seguir" entre uma música e outra.

Para ver a tela de TV no navegador do próprio computador: `http://localhost:8000/tv.html?tela=sala`.

## Servidor guarda, computador processa

O servidor (a "ponte") guarda as músicas e atende celulares e TVs. O computador só precisa
ligar para preparar música nova ou para cantar com nota. A ponte não usa placa de vídeo e cabe em
máquina fraca (testada num Celeron com 4 GB).

1. Gere o arquivo, com o IP do servidor:

   ```bash
   uv run python ponte/pacote.py IP-DO-SERVIDOR
   ```

   Sai `dist/pilha.yml`, um compose com o código e a **chave da casa dentro: não compartilhe**.
2. No Portainer: **Stacks > Add stack**, nome `karaoke`, método **Upload**, escolha o arquivo e
   **Deploy the stack**. Sem Portainer: `docker compose -f pilha.yml up -d --build` no servidor.
3. Leve as músicas já prontas e ligue este computador à ponte:

   ```bash
   uv run python -m karaoke --migrar http://IP-DO-SERVIDOR:8420
   ```

4. Daí em diante, `scripts/karaoke.sh` usa o servidor. Instale (ou reinstale) os sticks para
   apontarem para ele.

**Atualizar:** gere de novo e, na pilha, troque o conteúdo e **Update the stack**. As músicas ficam
no volume. Se copiar o arquivo por um editor, reabra-o antes, para não copiar a versão antiga.

**Voltar a usar só o computador:** apague `data-computador/ponte` e reinstale os sticks. Músicas
preparadas depois da mudança ficam no servidor.

## Servidor faz tudo

Para um servidor com placa NVIDIA, que prepara as músicas sem nenhum computador ligado. Ele roda
os dois papéis, direto do código (a pilha do Docker acima é leve e não processa). Em dois
terminais do servidor, com a mesma chave (invente uma longa) e o IP dele:

```bash
KARAOKE_CHAVE=sua-chave-longa uv run python -m karaoke --ponte --porta 8420 --endereco IP-DO-SERVIDOR
```

```bash
KARAOKE_CHAVE=sua-chave-longa uv run python -m karaoke --computador http://127.0.0.1:8420
```

No computador de onde você escolhe músicas e canta com nota (não precisa de placa de vídeo),
guarde a mesma chave em `data-computador/chave`, o endereço em `data-computador/ponte`, e rode:

```bash
uv run python -m karaoke --computador http://IP-DO-SERVIDOR:8420 --sem-preparo
```

Este jeito ainda não foi testado num servidor com placa de vídeo de verdade.

## Como a letra é encontrada

1. Procura letra sincronizada em bancos públicos ([LRCLIB](https://lrclib.net)).
2. Alinha cada palavra com a voz separada.
3. Se nenhum banco tiver a música, escreve o que ouvir. Pode errar: use **mais…**, **trocar letra** para colar a certa.

A separação de vozes é automática, com uma segunda passada para tirar o que sobra no instrumental.
Coros e vocais de apoio ficam desligados junto com a voz guia; no computador há um controle para
ouvi-los.

## Trocar a capa

No computador, **mais…**, **trocar capa** muda a imagem de fundo da música por uma sua (o ideal é 1920×1080).

## Corrigir a letra

Em uma música pronta, **corrigir letra** abre a letra frase por frase: dá para mudar o texto e a hora em que ela
entra e sai (digitando, em passos de 0,1 s ou tocando com folga e apertando **aqui**; o ▶ toca exatamente
o trecho marcado), criar e apagar
frases. **Voltar à versão anterior** desfaz o último salvamento; as últimas 10 versões ficam guardadas.

## Cores por cantor

No editor da letra (**corrigir letra**), cada frase tem seis bolinhas de cor em "Canta". Uma bolinha pinta a
frase com a cor de quem a canta; duas ou mais misturam as cores num degradê, para quem canta junto.
Sem nenhuma bolinha, a frase fica com a cor padrão. Aparece no PC e na TV.

## Corrigir com uma IA (MCP)

O servidor (a ponte) tem um MCP em `/mcp`: uma IA lê a letra de cada música como texto, compara com a letra de
referência e com os trechos em que a voz canta, e corrige texto, tempos, quem canta cada parte e as cores.
Ela não apaga músicas nem mexe no áudio, e **desfazer** volta à versão anterior.

Para ligar no Claude Code, na pasta do projeto (a chave do MCP só abre o MCP; ela sai da chave da casa):

```bash
claude mcp add --scope user --transport http karaoke http://IP-DO-SERVIDOR:8420/mcp --header "Authorization: Bearer $(uv run python -m karaoke --mcp)"
```

Em outro programa, use o mesmo endereço e o cabeçalho `Authorization: Bearer <chave>`. Fora de casa, troque o
IP pelo do servidor no Tailscale. Para o Claude do celular e do site, que só alcança endereço público, gere a pilha com
`--internet`: ela cria um aparelho `karaoke` no seu Tailscale e abre só o `/mcp` pelo Funnel (o link de aprovação sai nos
logs do contêiner `internet` e vale 15 minutos). Depois é só pedir: "corrige os tempos de Sugar", "o Leo canta os versos e a Ana o refrão".

## Segurança

Feito para rede de casa, em HTTP sem criptografia: não exponha à internet. Convidado do QR busca,
pede, entra na vez, controla a música da tela dele e corrige letras (o código vence em 6 horas e pode ser desligado). A TV só vê e
toca. Apagar, renomear e trocar letra, só no computador do karaokê.

## Desenvolvimento

```bash
uv run pytest && node --test tests/*.test.mjs
```

Prova da pontuação com a voz original (deve dar 85 ou mais, zero no silêncio):

```bash
node tests/selfcheck.mjs data/songs/<id>
```

## Aviso

Para uso pessoal. Baixar vídeos pode contrariar os termos do YouTube, e músicas e letras têm donos;
o projeto não distribui nenhuma. Código sob a licença [MIT](LICENSE). A fonte da interface é a
Bricolage Grotesque, sob a [SIL Open Font License](web/fonts/OFL.txt).
