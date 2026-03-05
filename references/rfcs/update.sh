#!/usr/bin/env sh
set -eu

root_dir="$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)"
base_dir="$root_dir/references/rfcs"

mkdir -p "$base_dir/txt" "$base_dir/meta"

# Keep this list sorted.
rfcs="\
1652 1870 1939 2033 \
2045 2046 2047 2048 2049 \
2087 2177 2595 2920 \
3207 3461 3463 3464 3501 \
4315 4422 4616 4954 \
5256 5321 5322 \
5890 5891 5892 5893 5894 5895 \
6125 6154 6376 6409 \
6530 6531 6532 6533 \
6851 6855 7162 7208 7489 \
7672 7817 \
8314 8460 8461 \
8555 8601 8617 9051 9208\
"

for n in $rfcs; do
  url="https://www.rfc-editor.org/rfc/rfc${n}.txt"
  out="$base_dir/txt/rfc${n}.txt"
  echo "Downloading $url"
  curl -fsSL "$url" -o "$out"
done

(cd "$base_dir/txt" && shasum -a 256 rfc*.txt) > "$base_dir/meta/sha256sums.txt"

echo "Updated RFCs and wrote references/rfcs/meta/sha256sums.txt"
