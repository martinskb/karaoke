**English** | [Português](README.pt-BR.md)

# Lá em casa ("At Our Place")

Home karaoke from YouTube videos. Pick a song: the computer separates the vocals,
syncs the lyrics and plays. With the microphone on, it scores you while you sing. Phones
request songs by QR code, and the TV plays through a Fire Stick app. The interface is in Portuguese,
so button names are quoted as they appear.

- Word-by-word lyrics in Portuguese, English and Japanese (with romaji)
- Real-time scoring, records per song and practice aids (pitch guide, section repeat)
- Key and speed adjustable while the song plays
- From the phone, with nothing to install: download a new song, join the singing queue and control the screen
- TV screen driven by the remote control, with a guide voice you can turn on and off
- Three ways to run it: **computer only**, **server stores and computer processes**, or
  **server does everything**

## What you need

| | |
|---|---|
| Computer | Linux, NVIDIA GPU (tested with 6 GB), 8 GB of RAM or more |
| Software | [uv](https://docs.astral.sh/uv/) and `ffmpeg` |
| TV (optional) | Fire TV Stick with Fire OS (the Vega OS model does not work) |
| Server (optional) | storage only: any machine with Docker (for example, Umbrel with Portainer). For processing: needs an NVIDIA GPU |

| Way | Who stores | Who separates the vocals |
|---|---|---|
| Computer only | computer | computer |
| Server + computer | server (can be weak) | computer |
| Server does everything | server with NVIDIA GPU | server |

The first song downloads the models (a few GB) and takes a while. On battery, preparation is much slower.
With 8 GB of RAM the margin is small: close heavy programs while a song is being prepared, and have
swap on disk (zram does not add memory).

## Computer only

```bash
uv run python -m karaoke
```

Open http://127.0.0.1:8000, search for the song and click **Cantar** (sing). In this mode nothing leaves the computer.

To let phones and TVs in (same Wi-Fi):

```bash
uv run python -m karaoke --rede
```

With a firewall on, open the port to your home network (use your own range):

```bash
sudo ufw allow from YOUR-NETWORK/24 to any port 8000 proto tcp
```

`scripts/karaoke.sh` does this in the background (no terminal, uses systemd) and opens the browser;
`scripts/karaoke.sh desligar` turns it off. You can create a menu shortcut pointing to it.

**Practice:** in "Cantar", click "Ligar microfone" (turn on microphone), use headphones and run "Calibrar" (calibrate) once per
microphone. The "Ajustes" (settings) button turns each aid on and off ("Só cantar", just sing, or "Treino", practice).

## TV with Fire Stick

On the stick, enable developer options (My Fire TV > About: click 7 times on the device
name) and turn on **ADB debugging**. On the computer, install a JDK 17, `adb` and the Android SDK
(build-tools and one platform, in `~/Android/Sdk`).

```bash
fire/instalar.sh STICK-IP SCREEN-NAME
```

For example, `fire/instalar.sh STICK-IP sala`. The first time, accept the prompt on the TV and run it
again. Each screen has its own QR code.

Without a server, the computer must be on with `--rede` for the TV to work, preferably
with a fixed IP on the router: the address is stored on the stick.

**Remote:** arrows choose and **OK** plays and pauses. During a song, the side arrows rewind and
skip 5 seconds, the up arrow switches between instrumental only, with backing vocals and original,
the down arrow toggles the pitch line, **≡** changes the key, and **Back** exits. In the list, the
side arrows switch between newest, most sung and favorites, and **≡** marks a favorite.

**Download and sing are separate lists:** "Baixar" (download) only prepares the song. Whoever taps **Cantar** on a
ready song joins the queue, which shows at the top of the TV and on the "A seguir" (up next) screen between songs.

To see the TV screen in the computer's own browser: `http://localhost:8000/tv.html?tela=sala`.

## Server stores, computer processes

The server (the "bridge", `ponte`) stores the songs and serves phones and TVs. The computer only needs
to be on to prepare a new song or to sing with scoring. The bridge uses no GPU and fits on a
weak machine (tested on a Celeron with 4 GB).

1. Generate the file, with the server's IP:

   ```bash
   uv run python ponte/pacote.py SERVER-IP
   ```

   It outputs `dist/pilha.yml`, a compose file with the code and the **house key inside: do not share it**.
2. In Portainer: **Stacks > Add stack**, name `karaoke`, method **Upload**, choose the file and
   **Deploy the stack**. Without Portainer: `docker compose -f pilha.yml up -d --build` on the server.
3. Move the songs already prepared and connect this computer to the bridge:

   ```bash
   uv run python -m karaoke --migrar http://SERVER-IP:8420
   ```

4. From then on, `scripts/karaoke.sh` uses the server. Install (or reinstall) the sticks so they
   point to it.

**Update:** generate again and, in the stack, replace the contents and **Update the stack**. The songs stay
in the volume. If you copy the file through an editor, reopen it first, so you do not copy the old version.

**Going back to computer only:** delete `data-computador/ponte` and reinstall the sticks. Songs
prepared after the move stay on the server.

## Server does everything

For a server with an NVIDIA GPU, which prepares songs with no computer turned on. It runs
both roles, straight from the code (the Docker stack above is lightweight and does not process). In two
terminals on the server, with the same key (make up a long one) and its IP:

```bash
KARAOKE_CHAVE=your-long-key uv run python -m karaoke --ponte --porta 8420 --endereco SERVER-IP
```

```bash
KARAOKE_CHAVE=your-long-key uv run python -m karaoke --computador http://127.0.0.1:8420
```

On the computer where you choose songs and sing with scoring (no GPU needed),
save the same key in `data-computador/chave`, the address in `data-computador/ponte`, and run:

```bash
uv run python -m karaoke --computador http://SERVER-IP:8420 --sem-preparo
```

This way has not yet been tested on a server with a real GPU.

## How the lyrics are found

1. Looks for synced lyrics in public databases ([LRCLIB](https://lrclib.net)).
2. Aligns each word with the separated vocals.
3. If no database has the song, it writes down what it hears. It can be wrong: use **mais…** (more), **trocar letra** (replace lyrics) to paste the right one.

Vocal separation is automatic, with a second pass to remove what is left in the instrumental.
Choirs and backing vocals are turned off together with the guide voice; on the computer there is a control to
hear them.

## Changing the cover

On the computer, **mais…**, **trocar capa** replaces the song's background image with one of yours (ideally 1920×1080).

## Fixing the lyrics

On a ready song, **corrigir letra** (fix lyrics) opens the lyrics phrase by phrase: you can change the text and when it
starts and ends (by typing, in 0.1 s steps, or by playing with some margin and pressing **aqui** (here); ▶ plays exactly
the marked section), and create and delete
phrases. **Voltar à versão anterior** (restore previous version) undoes the last save; the last 10 versions are kept.

## Colors per singer

In the lyrics editor (**corrigir letra**), each phrase has six color dots under "Canta" (sings). One dot paints the
phrase with the color of whoever sings it; two or more blend the colors into a gradient, for singing together.
With no dot, the phrase keeps the default color. Shows on the PC and the TV.

## Fixing with an AI (MCP)

The server (the bridge) has an MCP at `/mcp`: an AI reads each song's lyrics as text, compares them with the
reference lyrics and the sections where the voice is singing, and fixes text, timing, who sings each part and the colors.
It does not delete songs or touch the audio, and **desfazer** (undo) goes back to the previous version.

To connect it in Claude Code, in the project folder (the MCP key only opens the MCP; it is derived from the house key):

```bash
claude mcp add --scope user --transport http karaoke http://SERVER-IP:8420/mcp --header "Authorization: Bearer $(uv run python -m karaoke --mcp)"
```

In another program, use the same address and the header `Authorization: Bearer <key>`. Away from home, replace the
IP with the server's Tailscale IP. For Claude on the phone and web, which only reaches public addresses, generate the stack with
`--internet`: it creates a `karaoke` device in your Tailscale and opens only `/mcp` through Funnel (the approval link appears in the
`internet` container's logs and is valid for 15 minutes). Then just ask: "fix the timing on Sugar", "Leo sings the verses and Ana the chorus".

## Security

Made for a home network, over unencrypted HTTP: do not expose it to the internet. A QR guest can search,
request, join the queue, control the song on their screen and fix lyrics (the code expires in 6 hours and can be turned off). The TV only watches and
plays. Deleting, renaming and replacing lyrics can only be done on the karaoke computer.

## Development

```bash
uv run pytest && node --test tests/*.test.mjs
```

Scoring check with the original vocals (should give 85 or more, zero on silence):

```bash
node tests/selfcheck.mjs data/songs/<id>
```

## Notice

For personal use. Downloading videos may go against YouTube's terms, and songs and lyrics have owners;
the project distributes none. Code under the [MIT](LICENSE) license. The interface font is
Bricolage Grotesque, under the [SIL Open Font License](web/fonts/OFL.txt).
