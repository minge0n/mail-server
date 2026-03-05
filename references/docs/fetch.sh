#!/usr/bin/env sh
set -eu

root_dir="$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)"
snap_dir="$root_dir/references/docs/_snapshots"

mkdir -p "$snap_dir/iana" "$snap_dir/python" "$snap_dir/openssl" "$snap_dir/mozilla" "$snap_dir/unicode"

fetch() {
  url="$1"
  out="$2"
  echo "Fetching $url"
  curl -fsSL "$url" -o "$out"
}

# IANA registries
fetch "https://www.iana.org/assignments/mail-parameters/" "$snap_dir/iana/mail-parameters.html"
fetch "https://www.iana.org/assignments/imap-capabilities/" "$snap_dir/iana/imap-capabilities.html"
fetch "https://www.iana.org/assignments/imap-response-codes/" "$snap_dir/iana/imap-response-codes.html"
fetch "https://www.iana.org/assignments/message-headers/" "$snap_dir/iana/message-headers.html"
fetch "https://www.iana.org/assignments/media-types/" "$snap_dir/iana/media-types.html"
fetch "https://www.iana.org/assignments/sasl-mechanisms/" "$snap_dir/iana/sasl-mechanisms.html"
fetch "https://www.iana.org/assignments/smtp-enhanced-status-codes/" "$snap_dir/iana/smtp-enhanced-status-codes.html"

# Python / TLS
fetch "https://docs.python.org/3/library/ssl.html" "$snap_dir/python/ssl.html"

# OpenSSL manpages
fetch "https://docs.openssl.org/master/man1/openssl-s_client/" "$snap_dir/openssl/openssl-s_client.html"

# Hardening references
fetch "https://ssl-config.mozilla.org/" "$snap_dir/mozilla/ssl-config.html"

# Unicode IDNA
fetch "https://www.unicode.org/reports/tr46/" "$snap_dir/unicode/tr46.html"

echo "Done. Snapshots are in references/docs/_snapshots (gitignored)."
