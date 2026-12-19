#!/usr/bin/env bash
# v2 kuyruğundan sonra büyük adayları v2 ve v3 istemleriyle çalıştırır.
# Kullanım: bash research/floem-ai/kuyruk-v3.sh <v2-kuyruğunun-çıktı-dosyası>
ONCEKI="$1"
SUNUCU=D:/FloemAI/runtime/vulkan/llama-server.exe
cd "$(dirname "$0")/../.."
until grep -q "v2 kuyruğu bitti" "$ONCEKI"; do sleep 30; done
kos() {  # ad dosya şablon istem
  echo "$1-$4 başladı $(date +%H:%M)"
  PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe research/floem-ai/degerlendir.py --ad "$1-$4" --istem "$4" --bolum tasarim,duzenleme \
    --gguf "D:/FloemAI/modeller/$2" --sunucu "$SUNUCU" --sablon "$3" -- --device Vulkan1 -t 8 > "research/floem-ai/sonuclar/$1-$4.log" 2>&1
  echo "$1-$4 bitti $(date +%H:%M) kod $?"
  grep -E "^(tasarim|duzenleme) " "research/floem-ai/sonuclar/$1-$4.log"
}
kos qwen3.6-35b-a3b-iq3s Qwen3.6-35B-A3B-UD-IQ3_S.gguf '{"enable_thinking": false}' v2
kos qwen3.6-35b-a3b-iq3s Qwen3.6-35B-A3B-UD-IQ3_S.gguf '{"enable_thinking": false}' v3
kos gpt-oss-20b-mxfp4 gpt-oss-20b-MXFP4.gguf '{"reasoning_effort": "low"}' v3
echo "v3 kuyruğu bitti"
