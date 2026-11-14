# local_sd: 手元のPCで SDXL を動かす

stable-diffusion.cpp を使い、ネットにつながずに SDXL で画像を生成する。

## なぜ WSL で動かすのか

Windows の「スマート アプリ コントロール」がオンのため、Windows 版の exe(署名なし)は実行がブロックされる。そこで WSL の Ubuntu で Linux 版を動かす。GPU は使わず CPU で生成する。WSL の Ubuntu は外付けSSD(D:)に入っているので、SSD をつないでおくこと。

## フォルダ構成

| パス | 中身 | git管理 |
|---|---|---|
| `bin/linux-cpu/` | stable-diffusion.cpp Linux CPU版(release master-1104-5dcfa79) | しない |
| `bin/vulkan/`, `bin/cpu/` | Windows 版(スマート アプリ コントロールのため現状は使えない) | しない |
| `models/` | `sd_xl_base_1.0.safetensors`、`sdxl_vae_fp16_fix.safetensors` | しない |
| `outputs/` | 生成した画像 | しない |
| `scripts/test_wsl.sh` | 動作確認用(1枚だけ生成) | する |
| `scripts/batch_from_md.py` | プロンプトの md から全枠を順に生成 | する |

モデルの入手先:
- https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0 (`sd_xl_base_1.0.safetensors`)
- https://huggingface.co/madebyollin/sdxl-vae-fp16-fix (`sdxl_vae.safetensors` を `sdxl_vae_fp16_fix.safetensors` として保存)

## 使い方(PowerShell から)

```powershell
# 動作確認(1枚)
wsl -d Ubuntu --cd "<このフォルダのWSLパス>" -- bash scripts/test_wsl.sh

# プロンプト md から一括生成(まず --dry-run で読み取り結果を確認)
wsl -d Ubuntu --cd "<このフォルダのWSLパス>" -- python3 scripts/batch_from_md.py "<mdのWSLパス>" --dry-run
wsl -d Ubuntu --cd "<このフォルダのWSLパス>" -- python3 scripts/batch_from_md.py "<mdのWSLパス>"
```

- WSL パスは `C:\...` を `/mnt/c/...` に読み替えたもの
- md の形式: `## <ID>` の見出しの下に `### Positive` と `### Negative` の段落。`---` で区切る
- 出力は `outputs/<ID>.png`。既にある枠は飛ばす
- オプション: `--only 04-m30,04-m35`(枠を絞る)、`--seeds 3`(1枠3枚)、`--steps 20`、`--width` / `--height`

## 速度の目安(Ryzen 7 PRO 6850U、WSL に 16 スレッド・14GB)

- 768×1344、20 steps: 1枚 約20分(1 step 約58秒 + VAE 約66秒)
- 12枠を 25 steps で回すと、約5時間

## 注意

- SDXL base 1.0 は試し用。アニメ調にはアニメ系の SDXL 派生モデルの方が向く(`batch_from_md.py` の `MODEL` を差し替える)
- VAE は fp16-fix 版を使う(合わないと真っ黒な画像になることがある)
