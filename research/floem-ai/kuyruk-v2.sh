#!/usr/bin/env bash
# İlk kuyruk bittikten sonra tasarım ve düzenleme bölümlerini v2 ve v3 istemleriyle yeniden çalıştırır.
# Kullanım: bash research/floem-ai/kuyruk-v2.sh <ilk-kuyruğun-çıktı-dosyası>
ILK="$1"
SUNUCU=D:/FloemAI/runtime/vulkan/llama-server.exe
cd "$(dirname "$0")/../.."
until grep -q "kuyruk bitti" "$ILK"; do sleep 30; done
kos() {  # ad dosya şablon istem
  [ -f "D:/FloemAI/modeller/$2" ] || { echo "$1-$4: model yok"; return; }
  echo "$1-$4 başladı $(date +%H:%M)"
  PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe research/floem-ai/degerlendir.py --ad "$1-$4" --istem "$4" --bolum tasarim,duzenleme \
    --gguf "D:/FloemAI/modeller/$2" --sunucu "$SUNUCU" --sablon "$3" -- --device Vulkan1 -t 8 > "research/floem-ai/sonuclar/$1-$4.log" 2>&1
  echo "$1-$4 bitti $(date +%H:%M) kod $?"
  grep -E "^(tasarim|duzenleme) " "research/floem-ai/sonuclar/$1-$4.log"
}
for istem in v2 v3; do
  kos qwen3.5-4b-q4km Qwen3.5-4B-Q4_K_M.gguf '{"enable_thinking": false}' $istem
  kos gemma-4-e4b-q4km gemma-4-E4B-it-Q4_K_M.gguf '{"enable_thinking": false}' $istem
done
echo "v2 kuyruğu bitti"
