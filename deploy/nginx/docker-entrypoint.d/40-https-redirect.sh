#!/bin/sh
# Genere /etc/nginx/https-redirect.conf (redirection HTTP -> HTTPS) a partir de :
#   PUBLIC_HTTPS_PORT  port HTTPS vu par le navigateur (defaut 443 ; ex. 8443 si l'hote publie 8443:443)
#   PUBLIC_HOST        nom d'hote impose dans la redirection (defaut : l'en-tete Host de la requete)
set -eu
port="${PUBLIC_HTTPS_PORT:-443}"
host="${PUBLIC_HOST:-}"
case "$port" in
  ''|*[!0-9]*) echo "40-https-redirect: PUBLIC_HTTPS_PORT must be numeric" >&2; exit 1 ;;
esac
if [ "$port" -lt 1 ] || [ "$port" -gt 65535 ]; then
  echo "40-https-redirect: PUBLIC_HTTPS_PORT out of range" >&2; exit 1
fi
case "$host" in
  *[!A-Za-z0-9.-]*) echo "40-https-redirect: PUBLIC_HOST has invalid characters" >&2; exit 1 ;;
esac
if [ -n "$host" ]; then target="$host"; else target='$host'; fi
if [ "$port" = "443" ]; then suffix=""; else suffix=":$port"; fi
printf 'return 301 https://%s%s$request_uri;\n' "$target" "$suffix" > /etc/nginx/https-redirect.conf
echo "40-https-redirect: $(cat /etc/nginx/https-redirect.conf)"
