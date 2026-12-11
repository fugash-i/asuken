"""あすけんのメール認証(本人認証)を通し, セッションCookieを保存する。

認証コードは本人が端末で入力する(Claudeには渡さない)。
成功すると .asken_cookies.json が作られ, 以降の asken_scraper.py はコード不要でログインできる。
"""
from asken_auth import AskenAuth, AskenVerifyRequired


def main() -> None:
    auth = AskenAuth()
    try:
        auth.login()
        print("認証済み(コード不要)でログインできました")
        return
    except AskenVerifyRequired:
        print("認証コードをメールに送信しました。届いたコードを入力してください")
    code = input("認証コード: ")
    auth.submit_verification_code(code)
    print("認証に成功しました。.asken_cookies.json に保存しました")


if __name__ == "__main__":
    main()
