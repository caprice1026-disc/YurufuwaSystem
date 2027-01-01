# YurufuwaSystem

[ゆるふわシステムの公式サイト](https://yurufuwasystem.dev/)を管理するリポジトリです。Wikipedia の読書記録サービス「wikimf」の Web 版と共通アカウントはどなたでも利用できます。

- [サービス案内・共通アカウント](https://yurufuwasystem.dev/services/)
- [利用規約](https://yurufuwasystem.dev/terms/)
- [プライバシーポリシー](https://yurufuwasystem.dev/privacy/)
- [一般のご質問（GitHub Issues）](https://github.com/caprice1026-disc/YurufuwaSystem/issues)

Issues の投稿はすべて公開されます。連絡先、読書履歴、認証情報、脆弱性の詳細は投稿しないでください。個別の退会やデータに関するご相談は、[お問い合わせの案内](https://yurufuwasystem.dev/services/#contact)をご覧ください。

## 編集と確認

配信するファイルは `public/` にまとめています。トップページは `index.html`、サービス案内は `services/index.html`、各文書は `terms/index.html` と `privacy/index.html` です。全ページで同じヘッダー、フッター、`site.css` と `favicon.svg` を使います。CSS の変更時は各ページの参照先のバージョンも更新してください。

検索向けの `public/sitemap.xml` には、このホストの公開ページの正規 URL だけを各1回記載します。`public/robots.txt` はサイトマップの場所だけを示します。ページ内にサイトマップへのリンクは置きません。公開ページを追加したときは、サイトマップと検査対象の両方を更新してください。

Python 3.10 以降の標準ライブラリだけで確認できます。

```sh
python3 -IB tools/check.py
python3 -IB tests/test_update.py
python3 -m http.server --bind 127.0.0.1 --directory public 8000
```

ブラウザで [ローカルのトップページ](http://127.0.0.1:8000/) を開きます。公開対象やファイル名を変える場合は、検査と配備処理の許可リストも変更し、先に配備先の更新プログラムを点検してください。

### ブラウザでの回帰テスト（任意）

Playwright for Python と対応する Chromium が使える環境では、`python3 -IB tests/check_navigation.py` を実行できます。外部通信を遮断し、ローカルの公開ファイルを非表示のブラウザに読み込みます。サーバーの起動は不要です。

幅 320・375・1280px で各ページのお問い合わせメニューを確認します。タッチ操作では目次と戻るリンクの高さが 44px 以上あること、タップでページの先頭とトップページに戻れることを確認します。外部フォームの送信やログインは行いません。

サービス案内と利用規約から記録の管理手順を開き、リンクの中央をクリックした場合とタップした場合の動作を検査します。端末の記録消去・連携解除、wikimf と共通アカウントの退会については、Tab と Enter でも該当する見出しにフォーカスが移ること、ブラウザの「戻る」で元の見出しかリンクが画面に戻ることを確認します。

目次の検査では、幅 320px と 960px で Tab キーを使って全項目をたどります。960×540px では文字を 16px と 32px に切り替え、フォーカス中の項目が画面に収まること、Enter で該当する節に移り、次の Tab で本文のリンクに進めることも確認します。

## 公開手順

1. 作業ブランチから `main` へのプルリクエストを作り、[Site CI](https://github.com/caprice1026-disc/YurufuwaSystem/actions/workflows/ci.yml) でページ、リンク、配布物の検査と復旧試験を確認します。
2. 取り込み後、`main` への push に対する Site CI が成功したことを確認します。ここまでは本番に反映されません。
3. 所有者が `main` の先頭に、現在の公開版より新しい `site-vX.Y.Z` 形式のタグを付けます。タグの作成が公開の承認です。公開済みのタグは動かさず、修正時は新しい番号を使います。

```sh
git fetch origin main --tags
# 例。公開済みの番号と重ならないように変更してください。
tag=site-v1.0.1
git tag -a "$tag" origin/main -m "YurufuwaSystem $tag"
git push origin "refs/tags/$tag"
```

[Release site](https://github.com/caprice1026-disc/YurufuwaSystem/actions/workflows/release.yml) は所有者、タグ、コミット、CI の成功を確認し、公開ファイルだけの ZIP と SHA-256 チェックサムを [Releases](https://github.com/caprice1026-disc/YurufuwaSystem/releases) に登録します。配布後に再取得して内容を照合します。

## 自動更新の仕組み

配備先は約5分ごとに新しいリリースを確認します。公開用の GitHub API を読み取り、所有者によるリリース、対象コミット、CI と配布処理の成功を照合します。ZIP の SHA-256 と、各ファイルが対象コミットの内容と一致することを確認してから、公開先を一度に切り替えます。配備先の SSH 鍵は GitHub Actions に登録しません。

切り替え後に公開 URL の内容を検査し、一致しない場合は直前の版に戻して自動更新を一時停止します。運営者は原因と現在の表示を確認し、修正した新しい版の準備後に停止を解除します。以前の版を再公開する場合も、修正を `main` に取り込んだうえで新しいタグを作成してください。

`ops/` は別途インストールする更新プログラムと systemd の設定です。静的サイトの自動更新では、サーバー上のプログラムや設定を差し替えません。公開リポジトリに鍵、トークン、個人情報、稼働環境のログを含めないでください。
