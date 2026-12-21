# 手元カメラ＋タイマー

LINEの画面シェアで「手元のカメラ映像＋タイマー＋問題数＋画像」を配信するためのページです。
iPhoneのSafariで開いて使います。

## できること
- 外カメラ／内カメラ・レンズの切り替え、反転、ズーム
- タイマー（カウントダウン／ストップウォッチ／現在時刻）。フォント・大きさ・色・縁取り・背景・位置を変更可
- 問題数の表示（第3問 / 全20問 など）。配信中はタップで＋1、長押しで−1。全問終わるとタイマーを自動停止
- 画像を重ねて表示（端末の中だけに保存され、どこにも送信されません）
- 文字（テキストボックス）を重ねて表示。いくつでも追加でき、複数行・大きさ・色・背景を1つずつ変えられる
- 設定・タイマー・問題数は自動保存（ページを開き直しても続きから）
- このページから直接配信（試作）。「配信」→「配信を始める」で視聴用リンクを作り、LINEなどで送る。映像と声は視聴者に直接届き、タイマーなどは視聴者の画面で描き直す。視聴は3人程度まで
- 配信予定：配信画面で Google でログインして予定を作ると、視聴者は視聴用リンクとパスワードで、配信していないときも予定を見られる（Firebase を使用）
- 視聴者コメント＋PayPay 応援（スパチャ風）：直接配信中、視聴者はコメントを送れる。PayPay のリンクと金額を送ると、金額に応じて色が変わる大きな表示が出る（金額は視聴者の自己申告）
- 勉強の軌跡：直接配信中、画面の ✍️ からノートの写真を投稿すると、視聴者は「勉強の軌跡W」でノートだけを一覧・拡大して見られる
- 設定画面の説明文（ガイド。「LINEで配信する手順」も含む）は右端の×で1つずつ消せる。「使い方」の「証拠隠滅」でまとめて消せて、「元に戻す」で全部戻る

## 使い方
1. ページでカメラ・タイマー・問題数・画像を整えて「完了」
2. LINEでビデオ通話 → LINEのカメラをオフ →「画面シェア」→「自分の画面」→「ブロードキャストを開始」
3. このページに戻る（カメラが止まっていたら設定の「カメラ」→「カメラを再起動」）
4. 配信中：タイマーをタップでスタート／一時停止、問題数をタップで次の問題へ、何もないところを長押しで設定

## 開発メモ
- 本体は `index.html` 1ファイル（HTML/CSS/JS）。GitHub Pages（main / root）で公開
- 保存先：localStorage `hct-settings-v1`（設定。テキストボックスは `texts` に保存。消したガイドは `ui.hiddenGuides` に `data-guide` の名前で保存）, `hct-timer-v1`（タイマー状態）, `hct-counter-v1`（問題数 `n`=今何問目、`marks`=各問を解き終えた時点のタイマー経過ms、`doneAt`）／画像は IndexedDB `hand-cam-timer`
- 終了予定：平均ペース＝最後に解き終えた時点の経過時間÷解いた問題数。残り時間＝ペース×(残り問題数−1)＋max(0, ペース−今の問題にかけた時間)
- テスト（Playwright＋Chrome の仮カメラ）：リポジトリ直下で `python3 -m http.server 8765` を起動し、`python3 dev/tests/test_page.py` / `test_eta.py` / `test_tap.py` / `test_guides.py` / `test_zoom.py` / `test_text.py` / `test_live.py` / `test_calendar.py` / `test_chat.py` / `test_audio.py` / `test_viewer_msg.py` / `test_dup.py` / `test_reconnect.py` / `test_remember.py` / `test_notes.py`
  - `test_tap.py` は指のブレ・長めのタップ・端のタップ・2連続タップ・長押しを実際のタッチ操作で再現
  - `test_live.py` は手元に PeerJS の待ち合わせサーバーが要る（起動していなければ `npx --yes peer@1.0.2 --port 9000 --host 127.0.0.1` で自動起動）
  - `test_chat.py` はコメントと PayPay 応援（配信1人＋視聴2人。待ち合わせサーバーは `test_live.py` と同じ）
  - `test_viewer_msg.py` は視聴者の画面の案内（配信していないときのパスワード、違うパスワード、直接つながらない回線のまね）
  - `test_dup.py` は同じリンクで2か所から配信しようとしたとき（後から始めたほうに「もう配信中」と出る）と、別々のリンクで2人同時に配信できること
  - `test_reconnect.py` は待ち合わせサーバーとの接続が切れたとき（自分専用のサーバーを 127.0.0.1:9001 で動かし、止めて動かし直す）。配信する側が自分の名前を載せ直し、今の視聴者を切らずに新しい視聴者が入れること
  - `test_remember.py` は視聴者のパスワードを覚えておくこと（開き直すと入力なしでつながる。配信者が変えたら入力欄に戻る）
  - `test_notes.py` は勉強の軌跡（投稿・視聴者の一覧と拡大・削除・あとから入った視聴者・パスワード違いには届かない・読み込み直しても残る）
  - `test_audio.py` は配信の声（声が映像より後に届く場合・音ありの自動再生が断られる場合・配信中にマイクが止まる場合。待ち合わせサーバーは `test_live.py` と同じ）
  - `test_calendar.py` は Firebase エミュレーターが要る（起動していなければ `npx --yes firebase-tools@14 emulators:start --only auth,firestore --project demo-hct --config dev/firebase/firebase.json` で自動起動。Java 21 以上）
- 予定：Firestore `calendars/{calId}`（calId＝視聴用リンクの番号＋視聴パスワードのハッシュ）と `owners/{uid}`。ルールは `dev/firebase/firestore.rules`。`?fb=emu` でエミュレーターを使う
- 配信：PeerJS（`vendor/peerjs.min.js`）。配信する側の ID は localStorage `hct-live-v1`。視聴モードは `#watch=ID`、テスト用に `?sig=ホスト:ポート` で待ち合わせサーバーを差し替えられる。視聴者は3秒ごとに合図を送り、10秒途切れたら抜けたとみなす
  - 勉強の軌跡：ノートは IndexedDB（キー `note-…`）と localStorage `hct-notes-v1`（id・時刻・解き終えた問題数）。視聴者は hello で持っているノートの id を送り、配信者は `notelist`（今ある id）と、足りない分の `note`（JPEG の ArrayBuffer）を送る。削除は `notedel` / `noteclr`
  - 声：視聴側は 'stream' が届くたび（声が映像より後から足されても）`viewerAudio()` で音の有無を確かめ直す。音ありの自動再生が断られたら音なしで流し「タップで音を出す」を出す。配信側はマイクが止まると配信画面に知らせ、「マイクをつなぎ直す」で各視聴者への声を差し替える（`test_audio.py`）
- コメント・応援：配信の PeerJS DataConnection に乗せる。パスワードが合った視聴者からのものだけ配信者が受け付け、ほかの視聴者へ配る。PayPay リンクは配信者の端末（localStorage `hct-sc-v1`）にだけ保存し、視聴者にはリンクを除いて配る。金額は視聴者の自己申告で、送金されたかはページからは確かめられない。視聴者の名前は localStorage `hct-chatname-v1`
  - フォントの読み込み確認に `document.fonts.check()` は使わない。Google Fonts は区切りファイルが重なっていて、表示に使われない側が未読込のまま残るため常に false になる（`test_page.py` は FontFace の status で判定）
