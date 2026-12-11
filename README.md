# asuken

あすけん(asken.jp)の食事・栄養データを日付指定で取得し、HealthKit(Shortcuts出力)のデータと合わせて日記用の集計テキストにするスクリプト。

自分のアカウントで自分のデータを取得する用途の個人ツール。サイトの仕様変更で動かなくなることがある。利用は自己責任で、あすけんの利用規約に従うこと。

## ファイル

- `asken_auth.py`: ログインとセッション(Cookie)の維持
- `asken_verify.py`: メールで届く本人認証コードを端末で入力し、Cookieを保存する
- `asken_scraper.py`: 日付指定で食事・アドバイス・コメントを取得し、メニューの登録も行う
- `aggregate_health.py`: HealthKitのデータとあすけんのデータを集計する

## 使い方

```
conda env create -f environment.yml
cp .env.example .env     # ASKEN_EMAIL / ASKEN_PASSWORD を書く
python asken_verify.py   # 初回のみ。メールの認証コードを入力する
```

取得結果の保存先は環境変数 `HEALTH_DIR` で指定する(未設定なら Obsidian Vault の `attachments/health`)。
`.env` と `.asken_cookies.json` は `.gitignore` で除外している。
