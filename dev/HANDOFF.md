# 引き継ぎ指示：視聴者コメント＋PayPay 応援（スパチャ風）機能

あなたは hand-cam-timer（`shunshuntiyumaru-arch/hand-cam-timer`）の作業を途中から引き継ぎます。
まずリポジトリ直下の `CLAUDE.md`（作業ルール・機能一覧）と `README.md` の「開発メモ」を読んでください。返信は日本語で書いてください。

## ユーザーの依頼（原文）
> 視聴者がコメント送れる機能実装して欲しい あとPayPayのリンク送ったら、送った金額だけ大々的に表示されるようにしてほしい その時のデザインはYouTubeのスパチャ参考にしてほしい

## ブランチと状態
- 作業ブランチ：`claude/laughing-meitner-adnpaq`。実装はこのブランチにコミット済みですが、**main にはまだ反映していません**
- main は 6b2474d（配信予定＋視聴パスワードまで）。main への push は、ユーザーが「mainに反映する」と言ったときだけ行う（`git merge-base --is-ancestor origin/main HEAD` を確認してから `git push origin HEAD:main`）

## 実装済みの内容（index.html）
コメントや応援は、既存の配信の仕組み（PeerJS の DataConnection）に乗せています。
- 視聴者側
  - 画面下の `#chatBar`：名前 `#chatName`、コメント `#chatText`、送信 `#chatSend`、応援ボタン `#scOpen`（¥）
  - 応援シート `#scSheet`：名前・金額 `#scAmount`・PayPay リンク `#scLink`・メッセージ `#scText`・プレビュー `#scPrev`
  - パスワードが合って 'welcome' を受け取ると表示され（`viewerChatUI(true)`）、待機中は隠れる
  - 送信は1.5秒に1回まで。名前は localStorage `hct-chatname-v1` に保存
- 配信者側
  - `liveOnMsg(v,msg)`：パスワードが合った視聴者（`v.ok`）からのメッセージだけを受け付ける。10秒に5件まで。名前は20文字、本文は100文字で切る
  - 'sc'（応援）では、金額が1〜100000であることと `isPayPayLink`（https で、ホストが paypay.ne.jp で終わる）を確認する
  - PayPay リンクは配信者の端末（localStorage `hct-sc-v1`）にだけ保存し、**視聴者にはリンクを除いて配る**
  - 配信画面 `#p-live` の「応援（PayPay）」欄（`#scTotal` / `#scClear` / `#scList`）で、リンクを開いて受け取り済みにできる
- 表示（配信者・視聴者の両方）
  - 左下 `#chat` にコメントと応援カードを出す（設定画面を開いている間は隠す）
  - 中央 `#scBig` に応援を大きく出す。複数あれば順番に出し、1件の表示時間は min(15秒, 5秒＋√金額×0.1秒)。1000円以上は `.big` で光らせる
  - 色は YouTube のスパチャに近い段階：10000以上は赤 #e62117、5000以上はピンク、2000以上はオレンジ、1000以上は黄、500以上は緑 #1de9b6、200以上はシアン、それ未満は青
  - 文字は textContent で入れている（HTML として解釈しない）
- `dev/tests/test_live.py` は、`test_chat.py` から読み込めるように最後を `if __name__ == "__main__":` で囲んだ

## テストの状況
- `dev/tests/test_chat.py`（新規、31項目）は全部通過。配信1人＋視聴者で、次を確認している
  - コメントが届くこと
  - HTML が文字のまま出ること
  - 応援の大表示と色
  - リンクが視聴者に届かないこと
  - 配信者の一覧に出ること
  - 不正な金額やリンクを弾くこと
- 画面写真は `dev/tests/shots/s0〜s3`（git には入らない）。見た目は確認済み
- **未実施**：ほかのテストを全部まとめて流すこと（test_page / test_eta / test_tap / test_guides / test_zoom / test_text / test_live / test_calendar）
  - 起動：リポジトリ直下で `python3 -m http.server 8765`
  - test_live と test_chat は手元の PeerJS サーバー（127.0.0.1:9000）を自動で起動する
  - test_calendar は Firebase エミュレーター（`npx firebase-tools@14`、Java 21）を自動で起動する
  - Playwright（Python）と `/usr/bin/google-chrome` を使う。この環境に入っていなければ `pip install playwright` が必要

## 残りの作業
1. 上のテストを全部実行し、落ちたら直す
2. `CLAUDE.md` を更新する
   - 「実装済みの機能」に今回の機能を書く
   - テストの一覧に `test_chat.py` を足す
   - 「次にやる候補」の 0 を消す
   - 「まだ確認できていないこと」に足す：PayPay の実際のリンクの形（今はドメインだけを見ている）、金額は視聴者の自己申告でページからは確かめられないこと、実機での表示
3. `README.md` の「開発メモ」に、仕組みとテストを短く足す
4. コミットして作業ブランチに push する。コミットメッセージの最後には、使っているツールが指定する署名を付ける
5. ユーザーに日本語で報告し、main に反映するか聞く。未確認のことは未確認とはっきり書く

## 注意
- 日本語の表示には日本語フォント（Noto Sans JP など）を使う。中国語用フォントは使わない
- 視聴パスワードはプログラムに書かない（リポジトリが公開のため）
- この環境からは 0.peerjs.com・apis.google.com・GitHub Pages の公開URL に接続できないので、本番での動作は確認できない
