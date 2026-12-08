# Karaokê da casa: Umbrel como ponte, notebook no pesado, TVs com Fire Stick

## Intenção

Cantar em qualquer tela de casa. O celular escaneia o QR code e pede música; a TV toca;
o notebook faz o trabalho pesado. Pontuação e microfone só no notebook.

## Metas, não metas, anti-metas

- Metas: fila pelo celular sem instalar nada; app nos dois Fire Sticks (letra, fila, QR);
  um atalho no KDE que liga tudo; música pronta toca mesmo com o notebook desligado.
- Não metas: microfone ou pontuação na TV; acesso de fora de casa; contas de usuário.
- Fracasso mesmo funcionando: precisar mexer em terminal numa noite de karaokê; a TV
  engasgar; um celular da rede conseguir apagar a biblioteca.

## Restrições

- Umbrel (192.168.3.69): Celeron N4020, 2 threads, 4 GB (~900 MB livres), 73 GB livres em cartão SD.
  Só guarda e entrega; nada de GPU, torch ou conversão de áudio.
- Notebook: RTX 4050 6 GB. Todo o processamento.
- Fire Sticks com Android (Fire OS) e depuração ADB pela rede. Modelo 4K Select (Vega OS) não serve.
- Só rede local, HTTP.

## Caminhos considerados

1. **Umbrel como central (escolhido).** Toca sem o notebook; exige dividir o app em dois papéis.
2. Tudo no notebook, TVs ligadas nele. Muito mais simples; notebook sempre ligado.
3. Umbrel só como disco de rede. Não resolve a fila com o notebook desligado.

## Desenho

Um código só, dois papéis.

**Ponte (Umbrel, Docker).** Biblioteca, fila, páginas, busca no YouTube (leve, funciona sem o
notebook) e downloads de arquivos prontos. Não importa `karaoke/gpu`. É a única cópia que vale.

**Trabalhador (notebook).** Pergunta à ponte se há música a preparar, baixa do YouTube, separa,
sincroniza e envia o resultado. A ponte nunca chama o notebook, então o firewall dele não muda.

- Um trabalho por vez, com prazo renovado enquanto processa. Prazo vencido devolve à fila.
- Envio arquivo a arquivo numa pasta provisória; só vira música quando chega inteira.
  O que já chegou não é reenviado.
- Refazer sincronia (trocar letra): o trabalhador baixa da ponte os arquivos que não tiver.
- Sem notebook: a música pedida aparece como "esperando o computador"; as prontas tocam.

**Notebook como tela.** O atalho do KDE liga o trabalhador e um repasse local, e abre
`http://localhost:8000`. Por ser localhost, o microfone funciona sem certificado.

**Quem pode o quê** (substitui a regra atual de "é o próprio computador"):

| Papel | Como prova | Pode |
|---|---|---|
| Notebook | chave fixa num arquivo dele | tudo |
| TV | chave gravada na instalação do app | ver fila e músicas prontas, tocar, pular |
| Convidado | cookie vindo do QR, que o anfitrião liga e desliga e vence em 6 h | buscar, pedir, tirar o próprio pedido |

Convidado continua negado por padrão, com os limites de hoje contados por aparelho na rede.
Para isso o contêiner usa a rede do host.

**Fila por tela.** Cada tela (as duas TVs e o notebook) tem a sua fila e o seu QR.
Quem escaneia na sala entra na fila da sala.

**TV.** App Android mínimo que só abre a página `/tv` do Umbrel em tela cheia. Controle remoto:
setas, OK e voltar. Dá para escolher uma música pronta sem celular; música nova vem do celular
ou do notebook. O notebook gera dois áudios compactos por música (instrumental e com voz guia,
AAC ~5 MB), e a TV toca um só, sem separar faixas.

## Etapas (um plano para cada)

- **4A. Ponte e trabalhador**, os dois rodando no notebook: papéis por chave, fila de trabalhos,
  envio retomável, repasse local. Pronto quando o karaokê de hoje funciona pelos dois processos.
- **4B. Umbrel:** contêiner, migrar as músicas, atalho no KDE. Pronto quando o celular pede,
  o notebook prepara e a música toca vinda do Umbrel.
- **4C. Tela de TV:** `/tv`, fila por tela, QR, áudios compactos. Testada em navegador comum.
  A TV avisa quando o computador está desligado (`/api/status`): pronta toca, nova espera.
- **4D. App do Fire Stick:** gerar, instalar pelos IPs e testar nos dois.

## Precisa de você

- 4B: criar a pilha no Portainer (usa o seu login) e reservar o IP .69 no roteador.
- 4D: autorizar baixar o kit de Android no notebook, informar os IPs dos Fire Sticks e aceitar
  o aviso de depuração em cada TV.

## Riscos

Cartão SD pode corromper (gravação inteira ou nada; cópia dos dados de cada música no notebook);
pouca memória livre no Umbrel; o navegador embutido do Fire OS pode barrar áudio automático
(testar cedo); o yt-dlp quebra de tempos em tempos.

## Fica a cargo de quem constrói

Formato das rotas entre ponte e trabalhador, intervalos de consulta, aparência da tela de TV
(seguindo o visual Encarte).
