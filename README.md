# inkling-mcp-agent

ローカル LLM の **Inkling 2 Mini** に **MCP サーバーの道具**を持たせて、企画から仕上げまで ひとりで作業させるサンプルです。
人が用意するのは「お題」と「渡す道具」だけ。Inkling が自分で道具を呼び、できたものを画像で見て、直して、報告するところまで進めます。

例として、ローカルの画像生成サーバー [local-imagegen](https://github.com/tamoco-mocomoco/local-imagegen) を相手に、**4 ページの絵本を企画から作らせます**。

![Inkling 2 Mini が企画から作った絵本「きつねのポッコと、虹のあるひ」の 4 ページ](examples/picture-book/result/pages.jpg)

## できたもの

Inkling 2 Mini が企画から作った絵本 **「きつねのポッコと、虹のあるひ」** です ([book.md](examples/picture-book/result/book.md))。
人は お題 ([task.md](examples/picture-book/task.md)) を書いて動かしただけで、絵・文・直しには手を入れていません。

| | |
|---|---|
| 企画 | 3 つ (虹のあるひ / うさぎのたび / てんとうむしの花道) を出し、「1 匹だけで伝わる」ので虹の話を選んだ ([plan.md](examples/picture-book/result/plan.md)) |
| 主人公 | 基準の絵 ([character.png](examples/picture-book/result/character.png)) を作り、4 ページの参照に渡して見た目をそろえた |
| 自分で直したところ | 4 ページを見て「雨・虹が薄い」と判断し、2 回描きなおした (ページ 1・3 は 2 回、ページ 2・4 は 1 回) |
| かかった時間 | 19 ターン・37 分 (考えた時間 12 分、のこりは絵 11 枚の生成)。出力 11,485 トークン |
| 道具 | generate_image 11 回・look_at_image 3 回・write_file 2 回。持っていない `read_file` を 1 回呼び、エラーを返すと次へ進んだ |
| 本人の報告 (finish) | 「ページ 3 の虹はうっすら」「ページ 2 の雨の感じが弱い」「マフラーの太さがページで少しちがう」 |

設定は `--effort high` (考える量 多め)、M2 Max 64 GB。やりとりの全文は [log.jsonl](examples/picture-book/result/log.jsonl) にあります (手元のパスだけ伏せています)。

### 考える量で、どれくらい変わるか

同じお題を `--effort medium` でも動かしました (13 ターン・17 分)。絵は同じ猫にそろいましたが、

- 文に意味の通らないところが出た (「むぎゅっと あくらんぼうを さました」)
- 企画書に考えている途中の言葉が残った (「（あかちゃん? no）」)
- 企画が 3 つそろわなかった

`high` では、お話の筋 (雨 → 出かける → 虹 → 窓から見る) と文が通り、絵の直しも多めでした。企画や文が大事なお題は `high` がおすすめです。

### 見た人の指示で直す

できた絵本を人が見て、「イラストの差が感じられないので、雨や虹がわかるようにしてほしい」と感じました。
この言葉をそのまま、直し用のお題 ([task-fix.md](examples/picture-book/task-fix.md)) に入れて、同じ作業フォルダで Inkling に直させました。
お題に書いたのは指示と進め方だけで、原因や直し方は書いていません。

![上が直す前、下が Inkling が直したあと。雨・傘と水しぶき・虹のアーチ・窓の外の虹が描き足された](examples/picture-book/result-fix/before-after.jpg)

上の段が直す前、下の段が直したあと ([result-fix/](examples/picture-book/result-fix/)) です。

| | |
|---|---|
| 直したところ | ページ 1 は窓の外の雨、ページ 2 は傘と水しぶき、ページ 3 は大きな虹のアーチ、ページ 4 は窓の外の虹と青空 |
| 変えなかったところ | ポッコの見た目 (基準の絵を参照に渡したまま)、お話と文 ([book.md](examples/picture-book/result/book.md) はそのまま) |
| かかった時間 | 30 ターン・44 分 (考えた時間 17 分、のこりは絵 18 枚の生成)。出力 9,826 トークン |
| 道具 | generate_image 22 回 (うち 4 回はエラー)・look_at_image 11 回 |
| つまずいたところ | 最初に参照の絵を `character.png` とだけ書いてエラーを 4 回出し、次のターンで作業フォルダのフルパスに直した |
| 守れなかったところ | お題の「直すのは 2 回まで」を守らず、虹が出にくいページ 4 を 11 回描いた |
| 本人の報告 (finish) | 「ページ 4 の虹は、ページ 3 ほど鮮明ではない」 |

やりとりの全文は [result-fix/log.jsonl](examples/picture-book/result-fix/log.jsonl) にあります。


## しくみ

```
 Inkling 2 Mini                agent.py (このリポジトリ)              MCP サーバー
 (llama-server :8189)  <---->  ・道具の呼び出しを中継      <---->  (例 local-imagegen)
  OpenAI 互換 API               ・道具が返した画像を見せる           generate_image など
                                ・look_at_image / write_file / finish
                                ・やりとりを log.jsonl に全部残す
```

- `agent.py` は、llama-server の OpenAI 互換 API (`/v1/chat/completions`) と、stdio の MCP サーバーのあいだで道具の呼び出しを中継するだけの、短いスクリプトです (依存は `mcp` だけ)。
- MCP の道具が画像を返したら (local-imagegen の `generate_image` はプレビューを返します)、その画像を次のメッセージで Inkling に見せます。tool メッセージには画像を入れられないためです。
- agent.py 自身の道具は 3 つです。
  - `look_at_image`: 作業フォルダの画像を見る (1 回 4 枚まで)
  - `write_file`: 作業フォルダに文章 (.md .txt .json .html .csv) を書く
  - `finish`: 終わって報告する
- ファイルを読み書きできるのは作業フォルダ (`examples/<例>/work/<名前>/`) の中だけです。
- 道具がエラーを返したら、そのままエラー文を Inkling に返して、自分で直させます。
- 道具を呼ばずに止まったときは「続けてください。終わったら finish を呼んでください。」とだけ返します。

## Inkling 2 Mini について

- [Thinking Machines Lab](https://huggingface.co/thinkingmachines/Inkling-2-Mini) のオープンウェイトのモデルです (Apache 2.0)。画像も読めます。
- ここでは [Unsloth の GGUF](https://huggingface.co/unsloth/Inkling-2-Mini-GGUF) の `UD-Q4_K_XL` (17.6 GB) と、画像を読むための `mmproj-F16` (0.64 GB) を使います。
- llama.cpp で動かすには **b12611 以降**が必要です。Homebrew の llama.cpp 1.1.0 (build 12774) で動くことを確かめました。
- サンプリングは Unsloth の案内どおり (temperature 1.0 / top_p 1.0 / top_k 0 / min_p 0)。考える量は `reasoning_effort` (low / medium / high) で変えられます。

## 動かし方

試した環境: MacBook Pro (M2 Max、メモリ 64 GB)、macOS、llama.cpp 1.1.0 (build 12774)、uv 0.13。

### 1. llama.cpp とモデル

```bash
brew install llama.cpp      # すでに入っていれば brew upgrade llama.cpp (b12611 以降に)
```

```bash
./scripts/download.sh       # models/ に GGUF と mmproj を取り、sha256 を確かめる
```

`hf download` (xet) は環境によってとちゅうで止まることがあったので、`curl -C -` で続きから取れるようにしています。

```bash
./scripts/serve.sh          # 127.0.0.1:8189 で llama-server を立てる
```

コンテキストは 96K にしています (絵を何枚も見るため)。メモリが足りなければ `CTX=32768 ./scripts/serve.sh` のように下げてください。

### 2. 相手の MCP サーバー (local-imagegen)

```bash
git clone https://github.com/tamoco-mocomoco/local-imagegen
cd local-imagegen
uv sync --extra rembg --extra mcp
./run.sh                    # 画像生成サーバーを :8000 で立てる (Windows は python run.py)
```

### 3. Inkling に作らせる

```bash
IMAGEGEN_DIR=/path/to/local-imagegen uv run agent.py examples/picture-book/config.json --name run1 --effort high
```

- 作ったものとログは `examples/picture-book/work/run1/` にできます。
- `--effort low|medium|high` で考える量 (既定 medium、上の例は high)、`--max-turns` で最大のやりとりの回数を変えられます。

### 4. 見た人の指示で直させる

```bash
cp -R examples/picture-book/work/run1 examples/picture-book/work/run1-fix
IMAGEGEN_DIR=/path/to/local-imagegen uv run agent.py examples/picture-book/config.json --name run1-fix --task examples/picture-book/task-fix.md --effort high
```

- `--task` で、config の `task` の代わりに別のお題を渡せます。
- 前の作業フォルダをコピーしてから `--name` にそのフォルダ名を渡すと、前のファイルを直す形で始められます (元のフォルダは残ります)。
- `task-fix.md` には、指示の言葉と、いまの plan.md・book.md を入れています。自分で試すときは、ここを書きかえてください。

## 設定ファイル

`examples/picture-book/config.json`:

```json
{
  "task": "task.md",
  "workdir": "work",
  "mcp_servers": {
    "imagegen": {
      "command": "${IMAGEGEN_DIR}/.venv/bin/python",
      "args": ["${IMAGEGEN_DIR}/mcp_server.py"],
      "env": { "IMAGEGEN_OUTPUT_DIR": "${WORKDIR}" }
    }
  },
  "allow": ["server_status", "list_presets", "generate_image"]
}
```

| キー | 意味 |
|---|---|
| `task` | お題のファイル (設定ファイルからの相対パス)。最初の user メッセージになる |
| `workdir` | 作業フォルダを置く場所。この下に `--name` のフォルダを作る |
| `mcp_servers` | つなぐ MCP サーバー (stdio)。いくつでも並べられる。`instructions` は system に入る |
| `allow` | Inkling に渡す道具の名前。**ここにない道具は渡さない** (省略するとすべて渡す) |

`${名前}` は環境変数に置きかわります。`${WORKDIR}` (今回の作業フォルダ) と `${CONFIG_DIR}` (設定ファイルのフォルダ) も使えます。

自分の MCP サーバーで試すときは、設定ファイルとお題を 1 組作るだけです。

## お題の書き方のコツ

- **進め方を番号で書く。** 「企画を 3 つ → 1 つ選ぶ → 企画書 → 作る → 見る → 直す (2 回まで) → まとめる → finish」のように。Inkling はこの順に進めます。
- **道具の得意・不得意を書く。** お題の中身 (企画) を、道具でうまく作れる方向に寄せられます。
- **直す回数に上限をつける。** 上限がないと、いつまでも作りなおすことがあります。ただし、うまくいかないと上限をこえて描きなおすこともあるので (上の直しの例)、`--max-turns` でも止まるようにしておくと安心です。
- **直しは、見た人の言葉をそのまま渡す。** 原因や直し方まで書かなくても、Inkling は絵を見て「何が足りないか」を自分で考えます。
- **ファイルの決まりを書く。** 保存先や、参照のパスの渡し方など。
- 道具は必要なものだけ渡す (`allow`)。人が見ていない間に動くので、止める・消すような道具は渡さないほうが安心です。

## 気づいたこと

- 道具の呼び出しの形 (JSON の引数) は安定していて、引数のまちがいで止まることは ほとんどありませんでした。
- ときどき、持っていない道具 (`read_file`、`bash` など) を呼ぼうとします。エラーを返すと、ほかの道具で進めます。
- 画像を見て「どこが弱いか」に気づくのは得意です。一方、直し方は「prompt を書きかえて描きなおす」に寄りがちです。
- 絵の細かいおかしさ (しっぽが 2 本に見える、など) は、見落とすことがあります。
- M2 Max で出力は 毎秒 27 トークンほど。1 回考えるのに長いと数分かかるので、全体では数十分の作業になります。

## ライセンス

このリポジトリのコード・お題・例の出力は [MIT License](LICENSE) です。

**モデルの重みは含みません。** 各自で取得し、それぞれのライセンスに従ってください。

| モデル | 使いどころ | ライセンス |
|---|---|---|
| Inkling 2 Mini (Thinking Machines Lab) | 考える・道具を呼ぶ・絵を見る | Apache 2.0 |
| Animagine XL 4.0 (cagliostrolab) | 例の絵本の絵 (local-imagegen の `anime`) | CreativeML Open RAIL++-M |
| SDXL-Turbo (Stability AI) | ラフ (local-imagegen の `sdxl-turbo`、使った場合) | Stability AI Community License |

ライセンスは 2026-11-30 時点の確認です。最終的には各モデルのページの本文を見てください。

## 関連リポジトリ

| リポジトリ | 内容 |
|---|---|
| [local-imagegen](https://github.com/tamoco-mocomoco/local-imagegen) | 画像生成 (SDXL・Animagine XL など)。HTTP API・CLI・MCP サーバー |
| [local-musicgen](https://github.com/tamoco-mocomoco/local-musicgen) | BGM・歌入りの曲の生成 (ACE-Step 1.5)。HTTP API・CLI・MCP サーバー |
