# Image du backend FastAPI (Lot 4). CONTEXTE DE BUILD = RACINE DU DEPOT : le backend importe les
# paquets racine `biometrics` et `security`. Filtre du contexte : Dockerfile.dockerignore.
#   docker build -f deploy/backend/Dockerfile -t atmdemo-backend .
# Aucun secret, aucun jeu de donnees, aucun modele, aucun certificat dans l'image : la biometrie
# fonctionne avec un descripteur LBP+HOG du depot (aucun telechargement). La cascade Haar de la
# detection de visage (FACE_DETECTION=required, desactivee par defaut) vient de la roue OpenCV.
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONPATH=/app
WORKDIR /app

COPY deploy/backend/requirements.lock.txt /tmp/requirements.lock.txt
RUN pip install -r /tmp/requirements.lock.txt && rm /tmp/requirements.lock.txt

COPY backend ./backend
COPY security ./security
COPY biometrics ./biometrics
COPY --chmod=755 deploy/backend/migrate-and-seed.sh /usr/local/bin/migrate-and-seed.sh

RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin atm
USER 10001:10001
EXPOSE 8000
# La commande reelle (--forwarded-allow-ips = IP fixe de nginx) est donnee par docker-compose.yml.
CMD ["python", "-m", "uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--proxy-headers", "--forwarded-allow-ips", "127.0.0.1"]
