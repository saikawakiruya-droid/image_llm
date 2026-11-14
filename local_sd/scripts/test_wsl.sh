#!/usr/bin/env bash
# 動作確認用: SDXL で1枚だけ生成する(WSL の Ubuntu で、CPU で実行)
set -euo pipefail
cd "$(dirname "$0")/.."

BIN=bin/linux-cpu
chmod +x "$BIN/sd-cli"
export LD_LIBRARY_PATH="$PWD/$BIN:${LD_LIBRARY_PATH:-}"

mkdir -p outputs
start=$(date +%s)
"$BIN/sd-cli" \
  -m models/sd_xl_base_1.0.safetensors \
  --vae models/sdxl_vae_fp16_fix.safetensors \
  -p "anime style illustration, a black cat sitting on a windowsill at night, city lights, soft lamp light" \
  -n "blurry, low quality, watermark, text" \
  -W 768 -H 1344 \
  --steps 20 --cfg-scale 6 --sampling-method euler_a \
  -s 42 -t "$(nproc)" \
  -o outputs/test_cat.png
end=$(date +%s)
echo "elapsed: $((end - start)) s"
