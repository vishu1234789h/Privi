FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PORT=10000
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir kaggle \
    && groupadd --system privi && useradd --system --gid privi --create-home privi
COPY --chown=privi:privi server.py cloud_clip.py kaggle_personal.py /app/
COPY --chown=privi:privi tools/kaggle_personal_render.py /app/tools/kaggle_personal_render.py
COPY --chown=privi:privi public/ /app/public/
USER privi
EXPOSE 10000
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s CMD ["python","-c","import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('PORT','10000')+'/api/health',timeout=3).close()"]
CMD ["python","server.py"]
