#!/usr/bin/env python3
"""プロンプトの md から各枠(## <ID> 見出し)の Positive / Negative を読み、SDXL で順に生成する。

WSL の Ubuntu で実行する想定(stable-diffusion.cpp の Linux CPU 版を使う)。

使い方:
  python3 scripts/batch_from_md.py <プロンプト.md> [--model X.safetensors] [--out outputs/X]
                                   [--only 04-m30,04-m35] [--seeds 2] [--dry-run]

- 出力: <out>/<ID>.png(--seeds 2 以上なら <out>/<ID>_s<seed>.png)。<out> の既定は outputs
- 既にファイルがある枠は飛ばす(やり直す時はファイルを消すか移動する)
"""
import argparse
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BIN = ROOT / "bin" / "linux-cpu"
MODEL = ROOT / "models" / "sd_xl_base_1.0.safetensors"
VAE = ROOT / "models" / "sdxl_vae_fp16_fix.safetensors"

HEADING = re.compile(r"^##\s+(\S+)")          # 例: "## 04-m30　メロ 30–34 ..."
SECTION = re.compile(r"^###\s+(Positive|Negative)\s*$", re.IGNORECASE)


def parse(md_text):
    """[(id, positive, negative), ...] を返す。Positive が無い見出し(使い方のメモ など)は除く。"""
    entries, cur, sec, buf = [], None, None, {}

    def flush():
        if cur and buf.get("positive"):
            entries.append((cur, buf["positive"], buf.get("negative", "")))

    for line in md_text.splitlines():
        if m := HEADING.match(line):
            flush()
            cur, sec, buf = m.group(1), None, {}
            continue
        if m := SECTION.match(line):
            sec = m.group(1).lower()
            buf[sec] = ""
            continue
        if line.strip() == "---":
            sec = None
            continue
        if sec and line.strip():
            buf[sec] = (buf[sec] + " " + line.strip()).strip()
    flush()
    return [(i, " ".join(p.split()), " ".join(n.split())) for i, p, n in entries]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("md")
    ap.add_argument("--only", help="カンマ区切りの ID(例: 04-m30,04-m35)")
    ap.add_argument("--seeds", type=int, default=1, help="1枠あたりの枚数(seed を変えて生成)")
    ap.add_argument("--seed", type=int, default=1000, help="最初の seed")
    ap.add_argument("--steps", type=int, default=25)
    ap.add_argument("--cfg", type=float, default=6.0)
    ap.add_argument("--width", type=int, default=768)
    ap.add_argument("--height", type=int, default=1344)
    ap.add_argument("--model", help="モデルのファイル名(models/ 内)かパス。省略時は SDXL base 1.0")
    ap.add_argument("--out", default="outputs", help="出力フォルダ(local_sd からの相対パス)。モデルごとに分けると比べやすい")
    ap.add_argument("--dry-run", action="store_true", help="読み取ったプロンプトを表示するだけ")
    args = ap.parse_args()

    entries = parse(Path(args.md).read_text(encoding="utf-8"))
    if args.only:
        want = {s.strip() for s in args.only.split(",")}
        entries = [e for e in entries if e[0] in want]
    print(f"{len(entries)} 枠: {', '.join(e[0] for e in entries)}")

    if args.dry_run:
        for i, p, n in entries:
            print(f"\n[{i}]\n  + {p}\n  - {n}")
        return

    model = MODEL
    if args.model:
        p = Path(args.model)
        model = p if p.is_absolute() or p.exists() else ROOT / "models" / args.model
    if not model.exists():
        sys.exit(f"モデルが見つからない: {model}")
    print(f"モデル: {model.name}")

    out_dir = ROOT / args.out
    out_dir.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, LD_LIBRARY_PATH=f"{BIN}:{os.environ.get('LD_LIBRARY_PATH', '')}")
    (BIN / "sd-cli").chmod(0o755)

    for i, pos, neg in entries:
        for k in range(args.seeds):
            seed = args.seed + k
            name = f"{i}.png" if args.seeds == 1 else f"{i}_s{seed}.png"
            out = out_dir / name
            if out.exists():
                print(f"skip {name}(既にある)")
                continue
            print(f"生成中 {name} ...", flush=True)
            t0 = time.time()
            cmd = [
                str(BIN / "sd-cli"), "-m", str(model), "--vae", str(VAE),
                "-p", pos, "-n", neg,
                "-W", str(args.width), "-H", str(args.height),
                "--steps", str(args.steps), "--cfg-scale", str(args.cfg),
                "--sampling-method", "euler_a", "-s", str(seed),
                "-t", str(os.cpu_count() or 4), "-o", str(out),
            ]
            r = subprocess.run(cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
            if r.returncode != 0:
                print(f"  失敗(exit {r.returncode}): {r.stderr[-500:]}", file=sys.stderr)
                continue
            print(f"  完了 {time.time() - t0:.0f} 秒", flush=True)


if __name__ == "__main__":
    main()
