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
