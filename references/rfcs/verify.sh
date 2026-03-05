#!/usr/bin/env sh
set -eu

root_dir="$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)"
base_dir="$root_dir/references/rfcs"

cd "$root_dir"

if [ ! -f "references/rfcs/meta/sha256sums.txt" ]; then
  echo "Missing references/rfcs/meta/sha256sums.txt (run ./references/rfcs/update.sh first)" >&2
  exit 1
fi

cd "$base_dir/txt"
shasum -a 256 -c "$base_dir/meta/sha256sums.txt"
