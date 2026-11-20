#!/usr/bin/env python3
"""BytePlus ModelArk の Seedance で動画を作る(テキスト→動画 / 画像→動画)。

標準ライブラリだけで動く。API キーは環境変数 ARK_API_KEY から読む(ファイルには書かない)。

例:
  # 料金の見積もりとリクエスト内容だけ表示(API は呼ばない)
  python seedance_video.py --prompt "雨の街を歩く猫" --dry-run

  # 画像→動画(最初のフレームに画像を使う)。既定は 1.0 Pro Fast / 10秒 / 9:16 / 480p
  python seedance_video.py --image ../outputs/test_cat.png --prompt "猫がゆっくり振り向く"

  # 2.0 Mini で音声つき
  python seedance_video.py --model 2.0-mini --prompt "..." --audio

仕様と料金は docs/tech_watch/topics/seedance/ のノートを参照(2026-11-20 時点)。
実在人物の顔を含む画像・動画は 2.0 / 2.5 では直接入力できない(1.0 の扱いは未確認)。
"""
import argparse
import base64
import json
import mimetypes
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE_URL = "https://ark.ap-southeast.bytepluses.com/api/v3/contents/generations/tasks"

# 別名 -> (モデルID, 世代, 単価 USD/100万トークン(動画入力なし・オンライン), 対応解像度)
MODELS = {
    "1.0-pro-fast": ("seedance-1-0-pro-fast-251015", "1.0", {"default": 1.0}, ("480p", "720p", "1080p")),
    "1.0-pro": ("seedance-1-0-pro-250528", "1.0", {"default": 2.5}, ("480p", "720p", "1080p")),
    "2.0-mini": ("dreamina-seedance-2-0-mini-260615", "2.0", {"default": 3.5}, ("480p", "720p")),
    "2.0-fast": ("dreamina-seedance-2-0-fast-260128", "2.0", {"default": 5.6}, ("480p", "720p")),
    "2.0": ("dreamina-seedance-2-0-260128", "2.0", {"default": 7.0, "1080p": 7.7}, ("480p", "720p", "1080p")),
}

# 出力の幅×高さ(公式ドキュメントの表、世代ごと)。1.0 と 2.0 で値が違う。
DIMS = {
    "1.0": {
        "480p": {"16:9": (864, 480), "4:3": (736, 544), "1:1": (640, 640), "3:4": (544, 736), "9:16": (480, 864), "21:9": (960, 416)},
        "720p": {"16:9": (1248, 704), "4:3": (1120, 832), "1:1": (960, 960), "3:4": (832, 1120), "9:16": (704, 1248), "21:9": (1504, 640)},
        "1080p": {"16:9": (1920, 1088), "4:3": (1664, 1248), "1:1": (1440, 1440), "3:4": (1248, 1664), "9:16": (1088, 1920), "21:9": (2176, 928)},
    },
    "2.0": {
        "480p": {"16:9": (864, 496), "4:3": (752, 560), "1:1": (640, 640), "3:4": (560, 752), "9:16": (496, 864), "21:9": (992, 432)},
        "720p": {"16:9": (1280, 720), "4:3": (1112, 834), "1:1": (960, 960), "3:4": (834, 1112), "9:16": (720, 1280), "21:9": (1470, 630)},
        "1080p": {"16:9": (1920, 1080), "4:3": (1664, 1248), "1:1": (1440, 1440), "3:4": (1248, 1664), "9:16": (1080, 1920), "21:9": (2206, 946)},
    },
}
DURATION_RANGE = {"1.0": (2, 12), "2.0": (4, 15)}
FPS = 24


def estimate_cost(alias, resolution, ratio, duration):
    """動画入力なしのオンライン推論の見積もり。(トークン数, USD) を返す。"""
    _, gen, prices, _ = MODELS[alias]
    w, h = DIMS[gen][resolution][ratio]
    tokens = duration * w * h * FPS / 1024
    price = prices.get(resolution, prices["default"])
    return int(tokens), tokens * price / 1_000_000


def image_to_data_uri(path):
    mime = mimetypes.guess_type(path)[0] or "image/png"
    if not mime.startswith("image/"):
        sys.exit(f"画像ファイルではありません: {path}")
    size = os.path.getsize(path)
    if size > 20 * 1024 * 1024:  # 公式の上限は1枚30MB・リクエスト全体64MB。Base64 で増えるので余裕を見る。
        sys.exit("画像が大きすぎます(20MB 以下にしてください)")
    data = base64.b64encode(Path(path).read_bytes()).decode("ascii")
    return f"data:{mime.lower()};base64,{data}"


def build_payload(args):
    model_id, gen, _, resolutions = MODELS[args.model]
    content = [{"type": "text", "text": args.prompt}]
    if args.image:
        content.append({
            "type": "image_url",
            "image_url": {"url": image_to_data_uri(args.image)},
            "role": "first_frame",
        })
    payload = {
        "model": model_id,
        "content": content,
        "resolution": args.resolution,
        "ratio": args.ratio,
        "duration": args.duration,
        "watermark": args.watermark,
    }
    if gen == "2.0":
        payload["generate_audio"] = args.audio  # 1.0 世代は音声に非対応のため送らない
    if args.seed is not None and gen == "1.0":
        payload["seed"] = args.seed  # seed は 1.0 世代のみ対応
    if args.flex:
        payload["service_tier"] = "flex"  # オフライン推論(半額)。1.0 のみ対応
    return payload


def api(method, url, key, body=None):
    req = urllib.request.Request(
        url,
        method=method,
        data=None if body is None else json.dumps(body).encode("utf-8"),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as res:
            return json.loads(res.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")
        sys.exit(f"API エラー {e.code}: {detail}")


def find_video_url(task):
    content = task.get("content")
    if isinstance(content, dict):
        return content.get("video_url")
    return None


def main():
    p = argparse.ArgumentParser(description="Seedance で動画を作る(BytePlus ModelArk)")
    p.add_argument("--prompt", required=True, help="動画の内容(英語または日本語)")
    p.add_argument("--image", help="最初のフレームにする画像(省略するとテキスト→動画)")
    p.add_argument("--model", choices=list(MODELS), default="1.0-pro-fast")
    p.add_argument("--duration", type=int, default=10, help="秒数。1.0 は 2〜12、2.0 は 4〜15")
    p.add_argument("--ratio", default="9:16", choices=["16:9", "4:3", "1:1", "3:4", "9:16", "21:9"])
    p.add_argument("--resolution", default="480p", choices=["480p", "720p", "1080p"])
    p.add_argument("--audio", action="store_true", help="音声を付ける(2.0 系のみ)")
    p.add_argument("--watermark", action="store_true", help="AI Generated の透かしを入れる")
    p.add_argument("--seed", type=int, help="乱数の種(1.0 系のみ)")
    p.add_argument("--flex", action="store_true", help="オフライン推論(半額・遅い。1.0 系のみ)")
    p.add_argument("--out", default=str(Path(__file__).resolve().parent.parent / "outputs" / "video"))
    p.add_argument("--poll", type=int, default=10, help="状態確認の間隔(秒)")
    p.add_argument("--timeout", type=int, default=1800, help="待つ最大時間(秒)")
    p.add_argument("--dry-run", action="store_true", help="見積もりとリクエスト内容を表示して終了(API は呼ばない)")
    args = p.parse_args()

    model_id, gen, _, resolutions = MODELS[args.model]
    lo, hi = DURATION_RANGE[gen]
    if not lo <= args.duration <= hi:
        sys.exit(f"{args.model} の秒数は {lo}〜{hi} です")
    if args.resolution not in resolutions:
        sys.exit(f"{args.model} は {args.resolution} に対応していません(対応: {', '.join(resolutions)})")
    if args.audio and gen != "2.0":
        sys.exit("音声は 2.0 系のモデルのみ対応です")
    if args.flex and gen != "1.0":
        sys.exit("flex(オフライン推論)は 1.0 系のみ対応です")

    tokens, usd = estimate_cost(args.model, args.resolution, args.ratio, args.duration)
    if args.flex:
        usd /= 2
    w, h = DIMS[gen][args.resolution][args.ratio]
    print(f"モデル: {args.model} ({model_id})")
    print(f"設定: {args.duration}秒 / {args.ratio} / {args.resolution} ({w}x{h}) / "
          f"{'画像→動画' if args.image else 'テキスト→動画'}"
          f"{' / 音声あり' if args.audio else ''}{' / flex' if args.flex else ''}")
    print(f"見積もり: 約 {tokens:,} トークン ≒ ${usd:.2f}(動画入力なし。失敗した生成は課金されない)")

    payload = build_payload(args)
    if args.dry_run:
        shown = json.loads(json.dumps(payload))
        for item in shown["content"]:
            if item.get("type") == "image_url":
                item["image_url"]["url"] = item["image_url"]["url"][:40] + "...(省略)"
        print("--- リクエスト(dry-run、画像データは省略) ---")
        print(json.dumps(shown, ensure_ascii=False, indent=2))
        return

    key = os.environ.get("ARK_API_KEY")
    if not key:
        sys.exit("環境変数 ARK_API_KEY が未設定です(BytePlus ModelArk の API キー)")

    task = api("POST", BASE_URL, key, payload)
    task_id = task.get("id")
    if not task_id:
        sys.exit(f"タスクIDが返りませんでした: {task}")
    print(f"タスク作成: {task_id}")

    deadline = time.time() + args.timeout
    while True:
        info = api("GET", f"{BASE_URL}/{task_id}", key)
        status = info.get("status")
        print(f"  状態: {status}")
        if status == "succeeded":
            break
        if status in ("failed", "expired", "cancelled"):
            sys.exit(f"生成に失敗しました: {json.dumps(info.get('error'), ensure_ascii=False)}")
        if time.time() > deadline:
            sys.exit(f"{args.timeout}秒待ちましたが終わりません。タスクID {task_id} は後で確認できます")
        time.sleep(args.poll)

    url = find_video_url(info)
    if not url:
        sys.exit(f"動画のURLが見つかりません: {json.dumps(info, ensure_ascii=False)[:500]}")

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{time.strftime('%Y%m%d_%H%M%S')}_{args.model}_{args.ratio.replace(':', 'x')}_{args.resolution}"
    video_path = out_dir / f"{stem}.mp4"
    urllib.request.urlretrieve(url, video_path)  # URL は24時間で失効するのですぐ保存する
    (out_dir / f"{stem}.json").write_text(
        json.dumps({"request": {k: v for k, v in payload.items() if k != "content"},
                    "prompt": args.prompt, "image": args.image, "response": info},
                   ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    usage = info.get("usage") or {}
    tok = usage.get("completion_tokens") or usage.get("total_tokens")
    print(f"保存: {video_path}")
    if tok:
        price = MODELS[args.model][2].get(args.resolution, MODELS[args.model][2]["default"])
        print(f"実際のトークン: {tok:,} ≒ ${tok * price / 1_000_000 * (0.5 if args.flex else 1):.3f}")


if __name__ == "__main__":
    main()
