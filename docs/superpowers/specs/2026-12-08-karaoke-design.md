# Karaokê caseiro com treino de canto

## Intenção
App web local (localhost) para o dono do PC treinar canto cantando por cima da música original do YouTube, sem a voz. Outras pessoas podem usar se quiserem. Inspirado no app do FunkyBlackCat (https://youtu.be/6i3vDPOjexA), somando pontuação e tela de treino. O design visual vem depois, em etapa própria.

## Objetivos
- Buscar no YouTube, escolher a música e cantar com a letra sincronizada.
- Separar a voz usando a placa de vídeo.
- Ver ao vivo a nota do cantor original e a própria nota, e receber pontuação.
- Escolher o microfone (interno ou externo).

Sucesso: escolher uma música e, depois do processamento, cantar com a letra no tempo; quando sair torta, dá para consertar na hora; a nota sobe quando se canta certo e cai quando se desafina.

## Fora do escopo
Auto-tune e efeitos de voz, mudar o tom da música, contas/login, acesso pela internet, Windows, app de celular.

## Anti-objetivos
- Letra dessincronizada sem jeito de corrigir.
- Nota que parece aleatória.
- Processamento sem mostrar o que está acontecendo.

## Restrições
- Linux (CachyOS), RTX 4050 Laptop 6 GB, PipeWire. `ffmpeg`, `yt-dlp`, `uv`, `node` já instalados.
- Python do sistema é 3.14; as libs de IA podem não suportar. Usar 3.12 via `uv`.
- Um trabalho de GPU por vez. Cada etapa de IA roda como subprocesso próprio (libera a VRAM; ambientes `uv` separados se as versões conflitarem).

## Abordagens consideradas
1. Usar app pronto (Open Karaoke, Nightingale): zero código, mas treino e design não são nossos.
2. **Escolhida:** app próprio, Python processa e o navegador toca e ouve o microfone. Simples e com pouco atraso; com caixa de som a nota piora.
3. App próprio com microfone no Python e DeepFilterNet: filtra melhor, porém com mais atraso e peças.

## Arquitetura
**Servidor** (Python, FastAPI), ouvindo só em `127.0.0.1`, servindo também a página (HTML/CSS/JS sem build).
**Biblioteca** em disco: uma pasta por música com áudios, letra, melodia e `meta.json`. Sem banco de dados.

### Preparo de cada música (fila, com estado visível)
1. Busca com `yt-dlp` (`ytsearch5:`), com prévia de 5 s do meio via player do YouTube.
2. Baixa o áudio.
3. Separa na GPU com `audio-separator`: BS-Roformer (voz x instrumental) e depois um modelo karaokê (voz principal x backing).
4. Letra: busca no LRCLIB (artista + título, duração ±3 s). Entre as candidatas com tempo, escolhe a que melhor encaixa nos trechos com voz da faixa principal e calcula o deslocamento do clipe. As palavras são alinhadas dentro de cada linha (`stable-ts` `align_words`, large-v3-turbo). O usuário pode trocar a letra ou colar o texto (aí o alinhamento é livre).
   - Linha mal alinhada usa o tempo do LRCLIB; se mais de um terço falhar, a música toda fica por linha.
   - Texto colado que falhar: espalha as linhas pelos trechos com voz, para ajuste manual.
   - A tela mostra de onde vieram os tempos.
5. Melodia de referência: extrai a altura da voz principal (candidato `torchcrepe`).
6. Capa de fundo pela busca do iTunes.

### Tocar e cantar (navegador)
- Toca instrumental, com volumes separados para backing e voz original (guia). As três faixas são buffers num único `AudioContext`, cujo `currentTime` é o relógio da letra e da nota (vários `<audio>` dessincronizam).
- Letra destacada palavra por palavra; ajuste manual (adiantar/atrasar e clicar na linha), salvo por música.
- Tela cheia.

### Pontuação e treino
- Microfone via `getUserMedia` com cancelamento de eco, supressão de ruído e ganho automático **desligados** (distorcem a altura). Detecção de altura no navegador (candidato `pitchy`).
- Calibração de atraso do microfone/saída, salva.
- Faixa na tela com a nota de referência e a nota cantada.
- Compara em semitons, ignorando a oitava, com tolerância; só conta onde o original canta. Nota por linha e nota final.
- Repetir um trecho para treinar (proposta minha).
- Recomendado: fone de ouvido.

## Etapas
1. Buscar, separar, letra sincronizada e cantar.
2. Pontuação e tela de treino.
3. Fila pelo celular (QR code na rede de casa; cada um só apaga a própria música). Só aqui o servidor passa a ouvir na rede.
4. Depois, se fizer falta: API paga como alternativa à GPU; filtro de ruído (DeepFilterNet, já que o NVIDIA Broadcast não existe no Linux) se o ruído atrapalhar a nota.

Cada etapa funciona sozinha e ganha seu próprio plano.

## Testes que importam
- Usar a própria voz principal como "microfone" dá nota quase máxima; silêncio dá zero; a mesma voz deslocada em 3 semitons dá nota baixa.
- Alinhamento conferido de ouvido em pelo menos uma música em português e uma em inglês.

## Fica a cargo de quem constrói
Nomes dos modelos exatos, formato dos arquivos, valores de tolerância, layout provisório.

## Etapa 3: fila pelo celular, visual e ajustes (aprovado em conversa)

### Fila
- O celular lê o QR code no mesmo Wi-Fi, diz o nome uma vez, busca e entra na fila.
- O PC mostra o próximo; alguém aperta para começar. Cada um só tira a própria música.
- Apagar músicas, trocar letra e ajustar sincronia só no PC.

### Visual "Encarte" (escolhido entre Encarte e Cancioneiro)
- A capa de cada música pinta a tela; quase nada em volta. Simples, limpo, sem cara genérica.
- Letra grande alinhada à esquerda; controles somem enquanto toca.

### Auxílios liga/desliga
- Botão "Ajustes": guia de tom, ponteiro, nota, contagem, próxima frase, capa de fundo, volumes, ajuste de letra, repetir trecho.
- Atalhos "Só cantar" e "Treino". A escolha fica salva no navegador.

### Segurança (modo rede)
- Opcional: só com `--rede`. Sem isso, continua só no PC.
- PC (loopback) é o anfitrião; qualquer outro aparelho é convidado, negado por padrão fora de uma lista curta.
- Convidado precisa do código da sessão do QR (novo a cada execução). Sem HTTPS: aceito para rede de casa.
- Limites: 3 músicas pendentes por aparelho, 20 na fila, 10 buscas por minuto por IP, vídeo de até 15 min conferido no servidor.
