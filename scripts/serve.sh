#!/usr/bin/env bash
# llama-server で Inkling 2 Mini を 127.0.0.1:8189 に立てる (llama.cpp b12611 以降が必要)。
# -c はコンテキストの長さ。絵を何枚も見るので 96K にしている。メモリが足りなければ 32768 などに下げる。
set -euo pipefail
cd "$(dirname "$0")/.."
exec llama-server \
  -m models/Inkling-2-Mini-UD-Q4_K_XL.gguf \
  --mmproj models/mmproj-F16.gguf \
  --jinja -c "${CTX:-98304}" -ngl 99 -np 1 \
  --host 127.0.0.1 --port "${PORT:-8189}"
