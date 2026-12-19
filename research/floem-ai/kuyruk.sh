#!/usr/bin/env bash
# Aday modelleri inişleri doğrulandıkça sırayla değerlendirir. Kullanım: bash research/floem-ai/kuyruk.sh <indirme-günlüğü>
GUNLUK="$1"
SUNUCU=D:/FloemAI/runtime/vulkan/llama-server.exe
cd "$(dirname "$0")/../.."
calistir() {  # ad dosya şablon
  until grep -q "$2: boyut tamam, sha256 do" "$GUNLUK"; do
    grep -qE "UYUŞMUYOR|doğrulanamadı|Traceback" "$GUNLUK" && { echo "$1: indirme hatası"; return; }
    sleep 20
  done
  echo "$1 başladı $(date +%H:%M)"
  PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe research/floem-ai/degerlendir.py --ad "$1" --gguf "D:/FloemAI/modeller/$2" \
    --sunucu "$SUNUCU" --sablon "$3" -- --device Vulkan1 -t 8 > "research/floem-ai/sonuclar/$1.log" 2>&1
  echo "$1 bitti $(date +%H:%M) kod $?"
  grep -E "^(niyet|tasarim|duzenleme|dax) " "research/floem-ai/sonuclar/$1.log"
}
calistir gemma-4-e4b-q4km gemma-4-E4B-it-Q4_K_M.gguf '{"enable_thinking": false}'
calistir qwen3.5-9b-q4km Qwen3.5-9B-Q4_K_M.gguf '{"enable_thinking": false}'
calistir gpt-oss-20b-mxfp4 gpt-oss-20b-MXFP4.gguf '{"reasoning_effort": "low"}'
calistir qwen3.6-35b-a3b-iq3s Qwen3.6-35B-A3B-UD-IQ3_S.gguf '{"enable_thinking": false}'
echo "kuyruk bitti"
