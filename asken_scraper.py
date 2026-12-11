"""あすけんの栄養データを日付指定で取得する。"""
import os
import json
import re
from datetime import date as date_cls
from pathlib import Path

from bs4 import BeautifulSoup

from asken_auth import AskenAuth

ADVICE_URL = "https://www.asken.jp/wsp/advice/{date}"
COMMENT_URL = "https://www.asken.jp/wsp/comment/{date}"
MEAL_URL = "https://www.asken.jp/wsp/meal/{meal_type}/{date}"
STEP2_KEYWORD_URL = "https://www.asken.jp/meal/step2_keyword"
STEP3_MENU_URL = "https://www.asken.jp/meal/step3_menu/{menu_id}"
ADD_MENU_URL = "https://www.asken.jp/meal/add_menu"
DATA_DIR = Path(
    os.environ.get("HEALTH_DIR")
    or Path.home() / "Library/Mobile Documents/iCloud~md~obsidian/Documents/Vault/attachments/health"
)

MEAL_TYPES = ("breakfast", "lunch", "dinner", "sweets")
MEAL_TYPE_LABELS = {"breakfast": "朝食", "lunch": "昼食", "dinner": "夕食", "sweets": "間食"}

_VALUE_PATTERN = re.compile(r"^([\d.]+)\s*([^\d.]*)$")
_NOEAT_PATTERN = re.compile(r"noeat(?:_notmove)?\('(\w+)'\)")
_MENU_CHOICE_PATTERN = re.compile(r'choseMenuBySearch\("(\d+)",\s*"([^"]*)",\s*"([a-f0-9]+)"\)')
_QUANTITY_PATTERN = re.compile(r'choseQuantity\("([\d.]+)"\)')
_UNIT_NAME_PATTERN = re.compile(r"^[\d./]+(.+)$")


def _parse_value(text: str) -> tuple[float | None, str | None]:
    match = _VALUE_PATTERN.match(text.strip())
    if not match:
        return None, None
    return float(match.group(1)), match.group(2) or None


def get_nutrition(target_date: str | date_cls, auth: AskenAuth | None = None) -> dict:
    """指定日の栄養価(エネルギー・PFC・ビタミン・ミネラル等)を取得する。

    Returns:
        {
            "date": "2026-07-17",
            "nutrients": {
                "エネルギー": {"amount": 1055.0, "unit": "kcal", "reference": "1761～2161kcal"},
                ...
            },
        }
    """
    if isinstance(target_date, date_cls):
        target_date = target_date.isoformat()

    auth = auth or AskenAuth()
    res = auth.get(ADVICE_URL.format(date=target_date))
    res.raise_for_status()
    soup = BeautifulSoup(res.text, "html.parser")

    nutrients = {}
    for row in soup.select("li.line_left"):
        title_el = row.select_one(".title")
        val_el = row.select_one(".val")
        ref_el = row.select_one(".center")
        if not title_el or not val_el:
            continue
        name = title_el.get_text(strip=True)
        val_text = val_el.get_text(strip=True)
        if not name or name == "栄養素" or val_text == "摂取量":
            continue
        amount, unit = _parse_value(val_text)
        nutrients[name] = {
            "amount": amount,
            "unit": unit,
            "reference": ref_el.get_text(strip=True) if ref_el else None,
        }

    return {"date": target_date, "nutrients": nutrients}


def save_nutrition(result: dict, output_dir: Path = DATA_DIR) -> Path:
    """get_nutrition()の結果を data/{date}.json として保存する"""
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / f"{result['date']}.json"
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def get_missing_meals(target_date: str | date_cls, auth: AskenAuth | None = None) -> list[str]:
    """まだ記録も「食べなかった」登録もされていない食事区分(breakfast/lunch/dinner/sweets)の一覧を返す"""
    if isinstance(target_date, date_cls):
        target_date = target_date.isoformat()

    auth = auth or AskenAuth()
    res = auth.get(COMMENT_URL.format(date=target_date))
    res.raise_for_status()
    # 生HTMLでは href が noeat_notmove(&#039;lunch&#039;) のようにエンティティエスケープされているため、
    # BeautifulSoup経由でデコード済みのhref属性値を見る(res.textへの直接正規表現だとマッチしない)
    soup = BeautifulSoup(res.text, "html.parser")
    missing = []
    for a in soup.find_all("a"):
        # 旧マークアップは href(noeat_notmove), 現行は onclick(V2WspMeal.noeat) に書かれている
        match = _NOEAT_PATTERN.search(a.get("href", "") + " " + a.get("onclick", "") + " " + a.get("data-csp-click", ""))
        if match and match.group(1) not in missing:
            missing.append(match.group(1))
    return missing


def search_menu(
    keyword: str,
    meal_type: str,
    target_date: str | date_cls,
    auth: AskenAuth | None = None,
) -> list[dict]:
    """食品名で検索し、候補メニューの一覧を返す(登録はしない)。

    Returns:
        [{"menu_id": "144", "menu_name": "醤油ラーメン", "authcode": "...", "kcal": "457kcal"}, ...]
    """
    if isinstance(target_date, date_cls):
        target_date = target_date.isoformat()

    auth = auth or AskenAuth()
    # 検索はあすけん側で「今どの食事を編集中か」というセッション状態に依存するため、
    # 先に該当の食事編集ページを開いてセッション状態を合わせる
    auth.get(MEAL_URL.format(meal_type=meal_type, date=target_date))
    res = auth.post(STEP2_KEYWORD_URL, data={"MenuSearch[word]": keyword})
    res.raise_for_status()
    soup = BeautifulSoup(res.text, "html.parser")

    candidates = []
    for wrapper in soup.select(".menu-wrapper"):
        link = wrapper.select_one('a[onclick*="choseMenuBySearch"], a[data-csp-click*="choseMenuBySearch"]')
        if not link:
            continue
        match = _MENU_CHOICE_PATTERN.search(link.get("onclick", "") or link.get("data-csp-click", ""))
        if not match:
            continue
        kcal_el = wrapper.select_one(".kcal")
        candidates.append(
            {
                "menu_id": match.group(1),
                "menu_name": match.group(2),
                "authcode": match.group(3),
                "kcal": kcal_el.get_text(strip=True) if kcal_el else None,
            }
        )
    return candidates


def add_meal(
    meal_type: str,
    target_date: str | date_cls,
    menu_id: str,
    menu_name: str,
    authcode: str,
    kcal: str | None,
    auth: AskenAuth | None = None,
) -> None:
    """search_menu()で選んだ候補を、標準の分量(デフォルト量)で登録する。

    分量・トッピングのカスタマイズはせず、あすけんのデフォルト量(例: 1人前)で登録する。
    """
    if isinstance(target_date, date_cls):
        target_date = target_date.isoformat()

    auth = auth or AskenAuth()

    auth.get(MEAL_URL.format(meal_type=meal_type, date=target_date))
    step3_res = auth.post(STEP3_MENU_URL.format(menu_id=menu_id))
    step3_res.raise_for_status()
    step3_soup = BeautifulSoup(step3_res.text, "html.parser")

    quantity = "1.0"
    unit_name = "人前"
    active = step3_soup.select_one("a.active")
    if active:
        qty_match = _QUANTITY_PATTERN.search(active.get("onclick", ""))
        if qty_match:
            quantity = qty_match.group(1)
        unit_match = _UNIT_NAME_PATTERN.match(active.get_text(strip=True))
        if unit_match:
            unit_name = unit_match.group(1)

    base_energy = re.sub(r"[^\d]", "", kcal or "") or "0"

    payload = {
        "menu_id": menu_id,
        "menu_name": menu_name,
        "menu_quantity": quantity,
        "menu_unit_name": unit_name,
        "input_method": "select",
        "self_energy": "0",
        "baseEnergy": base_energy,
        "SelfQuantityValue": "",
        "SelfEnergyValue": "",
        "soup": "1.0",
        "SearchAuthcode[authcode]": authcode,
        "Favorite[add_flag]": "0",
    }
    res = auth.post(ADD_MENU_URL, data=payload)
    res.raise_for_status()


if __name__ == "__main__":
    import sys

    target = sys.argv[1] if len(sys.argv) > 1 else date_cls.today().isoformat()
    result = get_nutrition(target)
    saved_path = save_nutrition(result)
    print(f"saved: {saved_path}")
