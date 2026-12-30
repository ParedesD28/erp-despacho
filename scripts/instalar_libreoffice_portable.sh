#!/usr/bin/env bash
# Instala LibreOffice portable dentro del proyecto, sin root ni Docker.
# Sirve para el runtime Python nativo de Render.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DEST="${LIBREOFFICE_PORTABLE_DIR:-$ROOT/.libreoffice}"
VERSION="25.8.7"
ARCHIVO="LibreOffice_${VERSION}_Linux_x86-64_deb.tar.gz"
URL="https://download.documentfoundation.org/libreoffice/stable/${VERSION}/deb/x86_64/${ARCHIVO}"
SHA256="7f4d7b2e36921eec5122c655249a24cc88935ee357e8261fd3bccd15aa1f7b9f"
SOFFICE="$DEST/opt/libreoffice25.8/program/soffice"

if [[ -x "$SOFFICE" ]]; then
  echo "LibreOffice portable ya está en $SOFFICE"
  exit 0
fi

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

echo "Descargando LibreOffice ${VERSION}..."
curl -fsSL "$URL" -o "$TMP/$ARCHIVO"
echo "${SHA256}  $TMP/$ARCHIVO" | sha256sum -c -

mkdir -p "$TMP/extraido" "$DEST"
tar -xzf "$TMP/$ARCHIVO" -C "$TMP/extraido"
shopt -s nullglob
for deb in "$TMP/extraido"/LibreOffice_*_Linux_x86-64_deb/DEBS/*.deb; do
  dpkg-deb -x "$deb" "$DEST"
done

if [[ ! -x "$SOFFICE" ]]; then
  echo "No quedó el ejecutable de LibreOffice en $SOFFICE" >&2
  exit 1
fi

echo "LibreOffice portable listo: $SOFFICE"
"$SOFFICE" --headless --version
