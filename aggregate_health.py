"""HealthKit（Shortcuts出力）とあすけんのデータを集計し、日記の ### health 用テキストを出力する。"""
import os
import json
import re
import sys
from datetime import date as date_cls
from pathlib import Path

HEALTH_DIR = Path(
    os.environ.get("HEALTH_DIR")
    or Path.home() / "Library/Mobile Documents/iCloud~md~obsidian/Documents/Vault/attachments/health"
)


def _sum_healthkit_dir(dirpath: Path) -> float:
    """ディレクトリ内の .txt ファイル名を数値として合計する。"""
    total = 0.0
    for f in dirpath.glob("*.txt"):
        try:
            total += float(f.stem)
        except ValueError:
            continue
    return total


def aggregate(target_date: str) -> dict:
    result = {"date": target_date}

    steps_dir = HEALTH_DIR / f"{target_date}_steps"
    if steps_dir.is_dir():
        result["steps"] = int(_sum_healthkit_dir(steps_dir))

    exercise_dir = HEALTH_DIR / f"{target_date}_exercise"
    if exercise_dir.is_dir():
        result["exercise_minutes"] = int(_sum_healthkit_dir(exercise_dir))

    activeenergy_dir = HEALTH_DIR / f"{target_date}_activeenergy"
    if activeenergy_dir.is_dir():
        result["active_energy_kcal"] = round(_sum_healthkit_dir(activeenergy_dir), 1)

    asken_json = HEALTH_DIR / f"{target_date}.json"
    if asken_json.exists():
        data = json.loads(asken_json.read_text(encoding="utf-8"))
        result["nutrition"] = data.get("nutrients", {})

    return result


def format_markdown(data: dict) -> str:
    lines = []

    parts = []
    if "steps" in data:
        parts.append(f"歩数 {data['steps']:,}歩")
    if "exercise_minutes" in data:
        parts.append(f"運動 {data['exercise_minutes']}分")
    if "active_energy_kcal" in data:
        parts.append(f"消費 {data['active_energy_kcal']}kcal")
    if parts:
        lines.append("- " + " / ".join(parts))

    nut = data.get("nutrition", {})
    if nut:
        energy = nut.get("エネルギー", {})
        protein = nut.get("タンパク質", {})
        fat = nut.get("脂質", {})
        carb = nut.get("糖質", {})
        kcal = energy.get("amount")
        if kcal is not None:
            pfc = []
            if protein.get("amount") is not None:
                pfc.append(f"P{protein['amount']}g")
            if fat.get("amount") is not None:
                pfc.append(f"F{fat['amount']}g")
            if carb.get("amount") is not None:
                pfc.append(f"C{carb['amount']}g")
            pfc_str = f"（{'・'.join(pfc)}）" if pfc else ""
            lines.append(f"- 摂取 {kcal}kcal{pfc_str}")

    return "\n".join(lines)


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else date_cls.today().isoformat()
    data = aggregate(target)
    md = format_markdown(data)
    if md:
        print(md)
    else:
        print(f"(データなし: {target})", file=sys.stderr)
        sys.exit(1)
