"""あすけん(asken.jp)へのログイン・セッション維持を担当するモジュール。

スクレイピング処理自体はこのモジュールをimportして使う側(asken_scraper.py等)に書く。
"""
import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

import requests
from dotenv import load_dotenv

load_dotenv()

COOKIE_FILE = Path(__file__).parent / ".asken_cookies.json"
VERIFY_URL = "https://www.asken.jp/login/verify"
CODE_PATTERN = re.compile(r'name="LoginVerification\[code\]"')

LOGIN_URL = "https://www.asken.jp/login"
CSRF_PATTERN = re.compile(r'name="_csrfToken"\s+value="([^"]+)"')
CSRF_META_PATTERN = re.compile(r'<meta name="csrfToken" content="([^"]+)"')


class AskenLoginError(RuntimeError):
    pass


class AskenMaintenanceError(RuntimeError):
    pass


class AskenVerifyRequired(AskenLoginError):
    """メール認証コードの入力が必要。`python asken_verify.py` で本人が入力する。"""


def _raise_if_maintenance(res: requests.Response, *args, **kwargs) -> None:
    """メンテ中は200でメンテ告知ページに転送される。空の結果と取り違えないよう例外にする。"""
    if urlsplit(res.url).path.startswith("/maintenance/"):
        raise AskenMaintenanceError(f"あすけんがメンテナンス中です: {res.url}")


class AskenAuth:
    def __init__(self, email: str | None = None, password: str | None = None):
        self.email = email or os.environ["ASKEN_EMAIL"]
        self.password = password or os.environ["ASKEN_PASSWORD"]
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": "Mozilla/5.0"})
        self.session.hooks["response"].append(_raise_if_maintenance)
        self._csrf_header_token: str | None = None
        self._load_cookies()

    def _load_cookies(self) -> None:
        try:
            data = json.loads(COOKIE_FILE.read_text())
        except (OSError, ValueError):
            return
        for c in data:
            self.session.cookies.set(c["name"], c["value"], domain=c.get("domain"), path=c.get("path", "/"))

    def save_cookies(self) -> None:
        data = [
            {"name": c.name, "value": c.value, "domain": c.domain, "path": c.path}
            for c in self.session.cookies
        ]
        COOKIE_FILE.write_text(json.dumps(data))
        COOKIE_FILE.chmod(0o600)

    def _fetch_csrf_token(self) -> str:
        res = self.session.get(LOGIN_URL)
        res.raise_for_status()
        match = CSRF_PATTERN.search(res.text)
        if not match:
            raise AskenLoginError("ログインページから_csrfTokenを取得できませんでした")
        return match.group(1)

    def _is_login_page(self, res: requests.Response) -> bool:
        # _csrfTokenはログイン後のページ(体重フォーム等)にもあるので、ログイン専用の項目で判定する
        return res.url.startswith(LOGIN_URL) or 'name="CustomerMember[passwd_plain]"' in res.text

    def login(self) -> None:
        token = self._fetch_csrf_token()
        payload = {
            "_csrfToken": token,
            "CustomerMember[email]": self.email,
            "CustomerMember[passwd_plain]": self.password,
            "CustomerMember[autologin]": "1",
        }
        res = self.session.post(LOGIN_URL, data=payload)
        res.raise_for_status()
        if urlsplit(res.url).path.startswith("/login/verify") or CODE_PATTERN.search(res.text):
            self._verify_page = res
            raise AskenVerifyRequired(
                "メール認証コードが必要です。`python asken_verify.py` を実行し, 届いたコードを本人が入力してください"
            )
        if self._is_login_page(res):
            raise AskenLoginError("ログインに失敗しました。ASKEN_EMAIL/ASKEN_PASSWORDを確認してください")
        self.save_cookies()

    def submit_verification_code(self, code: str) -> None:
        """login()がAskenVerifyRequiredを投げた直後に, 本人が入力したコードを送る"""
        match = CSRF_PATTERN.search(self._verify_page.text)
        if not match:
            raise AskenLoginError("認証ページから_csrfTokenを取得できませんでした")
        res = self.session.post(
            VERIFY_URL,
            data={"_csrfToken": match.group(1), "LoginVerification[code]": code.strip()},
        )
        res.raise_for_status()
        if self._is_login_page(res) or CODE_PATTERN.search(res.text):
            raise AskenLoginError("認証コードが違うか期限切れです")
        self.save_cookies()

    def _remember_csrf_header_token(self, res: requests.Response) -> None:
        match = CSRF_META_PATTERN.search(res.text)
        if match:
            self._csrf_header_token = match.group(1)

    def get(self, url: str, **kwargs) -> requests.Response:
        """セッション切れなら自動で再ログインしてから取り直す"""
        res = self.session.get(url, **kwargs)
        if self._is_login_page(res):
            self.login()
            res = self.session.get(url, **kwargs)
        self._remember_csrf_header_token(res)
        return res

    def post(self, url: str, **kwargs) -> requests.Response:
        """セッション切れなら自動で再ログインしてから投げ直す

        あすけんのAjax POSTは、直前のGETで得た<meta name="csrfToken">の値を
        X-CSRF-Tokenヘッダで要求する(無いと403)。
        """
        def send() -> requests.Response:
            headers = dict(kwargs.get("headers") or {})
            if self._csrf_header_token:
                headers.setdefault("X-CSRF-Token", self._csrf_header_token)
                headers.setdefault("X-Requested-With", "XMLHttpRequest")
            return self.session.post(url, **{**kwargs, "headers": headers})

        res = send()
        if self._is_login_page(res):
            self.login()
            res = send()
        return res

    def get_session(self) -> requests.Session:
        if not self.session.cookies:
            self.login()
        return self.session


if __name__ == "__main__":
    auth = AskenAuth()
    res = auth.get("https://www.asken.jp/mypage")
    print("status:", res.status_code)
    print("logged in ok" if not auth._is_login_page(res) else "login failed")
