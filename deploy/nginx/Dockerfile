# Image nginx du Lot 3 : build des deux applications Vite, puis nginx.
# CONTEXTE DE BUILD = RACINE DU DEPOT (le filtrage est fait par Dockerfile.dockerignore) :
#   docker build -f deploy/nginx/Dockerfile -t lot3-nginx .

FROM node:22-alpine@sha256:4e5e4d771c83a7427bf92fa7706b43a3bb0e0374ff2583319a4af2e46e05e694 AS build-agency
WORKDIR /build
COPY frontend/agency-portal/package.json frontend/agency-portal/package-lock.json ./
RUN npm ci
COPY frontend/agency-portal/ ./
RUN npm run build

FROM node:22-alpine@sha256:4e5e4d771c83a7427bf92fa7706b43a3bb0e0374ff2583319a4af2e46e05e694 AS build-atm
WORKDIR /build
COPY frontend/atm-interface/package.json frontend/atm-interface/package-lock.json ./
RUN npm ci
COPY frontend/atm-interface/ ./
RUN npm run build

FROM nginx:1.30-alpine@sha256:8eb04fe3b385090e9aa02961f77398ad09b6bf33ab07f6669a5bb7acce22c0d3
# curl pour la sonde de sante : le wget de BusyBox n'a pas d'option --ca-certificate
# (la sonde verifiait donc le certificat du listener 443 avec --no-check-certificate).
RUN apk add --no-cache curl \
    && rm -f /etc/nginx/conf.d/default.conf /usr/share/nginx/html/index.html /usr/share/nginx/html/50x.html
COPY deploy/nginx/nginx.conf /etc/nginx/nginx.conf
COPY deploy/nginx/conf/ /etc/nginx/conf/
# Lot 4 : le script d'entree reecrit ce fichier au demarrage. /etc/nginx/https-redirect.conf est un
# lien vers /run (tmpfs en Compose avec read_only: true : un fichier ne peut pas etre un tmpfs).
COPY deploy/nginx/https-redirect.conf /run/https-redirect.conf
RUN ln -sf /run/https-redirect.conf /etc/nginx/https-redirect.conf
COPY --chmod=755 deploy/nginx/docker-entrypoint.d/40-https-redirect.sh /docker-entrypoint.d/40-https-redirect.sh
COPY --from=build-agency /build/dist /usr/share/nginx/html/agency
COPY --from=build-atm /build/dist /usr/share/nginx/html/atm
# Les certificats ne sont JAMAIS copies dans l'image : montes en lecture seule dans
# /etc/nginx/certs (server.crt, server.key), voir gen-certs.sh.
EXPOSE 80 443 8443
