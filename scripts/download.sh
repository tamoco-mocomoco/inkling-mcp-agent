#!/usr/bin/env bash
# Inkling 2 Mini の GGUF (Unsloth、UD-Q4_K_XL 17.6 GB) と、画像を読むための mmproj (0.64 GB) を models/ に取る。
# curl の -C - で、とちゅうで切れても続きから取れる。終わったら sha256 を Hugging Face の値と比べる。
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p models
BASE=https://huggingface.co/unsloth/Inkling-2-Mini-GGUF/resolve/main

get() {  # get <リポジトリ内のパス> <保存先> <sha256>
  local src=$1 dst=$2 sum=$3
  if [ -f "$dst" ] && echo "$sum  $dst" | shasum -a 256 -c --status 2>/dev/null; then
    echo "取得済み: $dst"; return
  fi
  echo "取得中: $src -> $dst"
  curl -L --fail --retry 20 --retry-all-errors -C - -o "$dst" "$BASE/$src"
  echo "$sum  $dst" | shasum -a 256 -c
}

# llama.cpp 本体で読める形 (Mainline_Support)。HF 上の名前は .gguf_file なので .gguf にして保存する
get Mainline_Support/Inkling-2-Mini-UD-Q4_K_XL.gguf_file models/Inkling-2-Mini-UD-Q4_K_XL.gguf \
  e64276656f072e9b2197a61723667cbdb71da66a716ffd966e572c21088f3cd3
get mmproj-F16.gguf models/mmproj-F16.gguf \
  3bff75ffeb2d6e0371ba7bd42e30d26a7d98aea681fa44b03b5a20891cfa2c5f
