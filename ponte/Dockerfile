# Só a ponte: guarda e entrega. Nada de torch nem GPU (isso fica no notebook).
FROM python:3.12-slim
WORKDIR /app
COPY ponte/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY karaoke karaoke
COPY web web
RUN useradd -u 1000 -m karaoke && mkdir /dados && chown karaoke /dados
USER karaoke
VOLUME /dados
ENV PYTHONUNBUFFERED=1
CMD ["python", "-m", "karaoke", "--ponte", "--dados", "/dados", "--porta", "8420"]
