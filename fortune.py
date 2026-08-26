#!/usr/bin/env python3
"""Local-first daily fortune engine — professional analysis, plain-language output.

The calculation layer is deterministic. Output is structured by life area
(work / social / wealth / marriage / mood / health / dos & don'ts).

Technical details are preserved in the JSON run file only; the rendered
text is designed for a non-expert reader.
"""

from __future__ import annotations

import argparse
import json
import os
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any

import swisseph as swe
from cryptography.fernet import Fernet
from lunar_python import Lunar, Solar

# ---------------------------------------------------------------------------
# Paths & encryption
# ---------------------------------------------------------------------------
_HERE = Path(__file__).resolve().parent


def _detect_root() -> Path:
    env = os.environ.get("FORTUNE_ROOT")
    if env:
        return Path(env).expanduser().resolve()
    parent = _HERE.parent
    # Backward compatible with the original workspace layout.
    if _HERE.name == "fortune-system" and (parent / ".fortune-private").exists():
        return parent
    return _HERE


ROOT = _detect_root()
PRIVATE_DIR = Path(
    os.environ.get("FORTUNE_PRIVATE_DIR", str(ROOT / ".fortune-private"))
).expanduser()
RUN_DIR = Path(os.environ.get("FORTUNE_RUN_DIR", str(_HERE / "runs"))).expanduser()
KEY_PATH = Path(
    os.environ.get(
        "FORTUNE_KEY_PATH",
        str(Path.home() / ".config" / "fortune-system" / "profile.key"),
    )
).expanduser()
PROFILE_PATH = Path(
    os.environ.get("FORTUNE_PROFILE_PATH", str(PRIVATE_DIR / "profile.enc"))
).expanduser()

# ---------------------------------------------------------------------------
# Ba Zi constants
# ---------------------------------------------------------------------------
GAN = "甲乙丙丁戊己庚辛壬癸"
ZHI = "子丑寅卯辰巳午未申酉戌亥"
WUXING_GAN = dict(zip(GAN, "木木火火土土金金水水"))
WUXING_ZHI = dict(zip(ZHI, "水土木木火火土土金金水水"))
YANG_GAN = set("甲丙戊庚壬")
ZHI_HIDE_GAN = {
    "子": "癸", "丑": "己癸辛", "寅": "甲丙戊", "卯": "乙",
    "辰": "戊乙癸", "巳": "丙戊庚", "午": "丁己", "未": "己丁乙",
    "申": "庚壬戊", "酉": "辛", "戌": "戊辛丁", "亥": "壬甲",
}

WEEKDAYS = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")

# 三合局（地支）及对应的五行
TRIPLE_UNION_SETS = [
    {"申", "子", "辰"},  # 水局
    {"亥", "卯", "未"},  # 木局
    {"寅", "午", "戌"},  # 火局
    {"巳", "酉", "丑"},  # 金局
]
TRIPLE_UNION_WX = {"申子辰": "水", "亥卯未": "木", "寅午戌": "火", "巳酉丑": "金"}

# 三会局（地支）
DIRECTIONAL_UNION = [
    {"寅", "卯", "辰"},  # 东方木
    {"巳", "午", "未"},  # 南方火
    {"申", "酉", "戌"},  # 西方金
    {"亥", "子", "丑"},  # 北方水
]

# ---------------------------------------------------------------------------
# Astrology constants
# ---------------------------------------------------------------------------
PLANETS = {
    "太阳": swe.SUN, "月亮": swe.MOON, "水星": swe.MERCURY,
    "金星": swe.VENUS, "火星": swe.MARS, "木星": swe.JUPITER,
    "土星": swe.SATURN, "天王星": swe.URANUS, "海王星": swe.NEPTUNE,
    "冥王星": swe.PLUTO,
}
ZODIAC = ("白羊座", "金牛座", "双子座", "巨蟹座", "狮子座", "处女座",
          "天秤座", "天蝎座", "射手座", "摩羯座", "水瓶座", "双鱼座")
ASPECTS = ((0, "合相", 8), (60, "六合", 5), (90, "刑相", 6),
           (120, "拱相", 6), (180, "对冲", 8))

# Astrology → life area mapping
AREA_ASTRO = {
    "工作": ("太阳", "水星", "土星", "火星"),
    "人际": ("水星", "金星", "月亮"),
    "财运": ("木星", "金星"),
    "情绪": ("月亮", "火星", "海王星"),
    "情感": ("金星", "月亮", "冥王星"),
    "健康": ("土星", "火星", "太阳"),
}
ASPECT_MOOD = {"合相": 0, "六合": 1, "拱相": 1, "对冲": -1, "刑相": -1}

# ---------------------------------------------------------------------------
# Encryption helpers
# ---------------------------------------------------------------------------
def _chmod_private(path: Path, mode: int = 0o600) -> None:
    path.chmod(mode)


def _load_key() -> bytes:
    if not KEY_PATH.exists():
        raise FileNotFoundError(f"missing encryption key: {KEY_PATH}")
    return KEY_PATH.read_bytes().strip()


def save_profile(profile: dict[str, Any]) -> None:
    KEY_PATH.parent.mkdir(parents=True, exist_ok=True)
    PRIVATE_DIR.mkdir(parents=True, exist_ok=True)
    if not KEY_PATH.exists():
        KEY_PATH.write_bytes(Fernet.generate_key())
        _chmod_private(KEY_PATH)
    token = Fernet(_load_key()).encrypt(json.dumps(profile, ensure_ascii=False).encode())
    PROFILE_PATH.write_bytes(token)
    _chmod_private(PROFILE_PATH)
    _chmod_private(PRIVATE_DIR, 0o700)


def load_profile() -> dict[str, Any]:
    return json.loads(Fernet(_load_key()).decrypt(PROFILE_PATH.read_bytes()))


# ---------------------------------------------------------------------------
# Ba Zi core
# ---------------------------------------------------------------------------
def _eight_char(local_dt: datetime) -> tuple[Any, Any]:
    solar = Solar.fromYmdHms(local_dt.year, local_dt.month, local_dt.day,
                             local_dt.hour, local_dt.minute, local_dt.second)
    lunar = solar.getLunar()
    return lunar, lunar.getEightChar()


def _relationship(a: str, b: str) -> list[str]:
    result: list[str] = []
    if a == b:
        result.append("伏吟")
    if (a, b) in {("子", "午"), ("午", "子"), ("丑", "未"), ("未", "丑"),
                  ("寅", "申"), ("申", "寅"), ("卯", "酉"), ("酉", "卯"),
                  ("辰", "戌"), ("戌", "辰"), ("巳", "亥"), ("亥", "巳")}:
        result.append("冲")
    if (a, b) in {("子", "丑"), ("丑", "子"), ("寅", "亥"), ("亥", "寅"),
                  ("卯", "戌"), ("戌", "卯"), ("辰", "酉"), ("酉", "辰"),
                  ("巳", "申"), ("申", "巳"), ("午", "未"), ("未", "午")}:
        result.append("合")
    if (a, b) in {("子", "卯"), ("卯", "子"), ("寅", "巳"), ("巳", "申"),
                  ("申", "寅"), ("巳", "亥"), ("亥", "巳"), ("丑", "戌"),
                  ("戌", "未"), ("未", "丑")}:
        result.append("刑")
    if (a, b) in {("子", "未"), ("未", "子"), ("丑", "午"), ("午", "丑"),
                  ("寅", "巳"), ("巳", "寅"), ("卯", "辰"), ("辰", "卯"),
                  ("申", "亥"), ("亥", "申"), ("酉", "戌"), ("戌", "酉")}:
        result.append("害")
    # 半合: any two branches from the same 三合 set
    if a != b:
        for s in TRIPLE_UNION_SETS:
            if a in s and b in s:
                result.append("半合")
                break
    return result


def _check_triple_union(day_zhi: str, birth_branches: list[str]) -> list[str]:
    """Check whether the day branch completes a 三合 or 三会 with birth branches."""
    result = []
    for s in TRIPLE_UNION_SETS:
        if day_zhi in s and (s - {day_zhi}).issubset(set(birth_branches)):
            result.append("三合")
            break
    for s in DIRECTIONAL_UNION:
        if day_zhi in s and (s - {day_zhi}).issubset(set(birth_branches)):
            result.append("三会")
            break
    return result


def _ten_god(day_gan: str, other: str) -> str:
    same_polarity = (other in YANG_GAN) == (day_gan in YANG_GAN)
    rel = {
        ("木", "木"): ("比肩", "劫财"), ("木", "火"): ("食神", "伤官"),
        ("木", "土"): ("偏财", "正财"), ("木", "金"): ("七杀", "正官"),
        ("木", "水"): ("偏印", "正印"), ("火", "火"): ("比肩", "劫财"),
        ("火", "土"): ("食神", "伤官"), ("火", "金"): ("偏财", "正财"),
        ("火", "水"): ("七杀", "正官"), ("火", "木"): ("偏印", "正印"),
        ("土", "土"): ("比肩", "劫财"), ("土", "金"): ("食神", "伤官"),
        ("土", "水"): ("偏财", "正财"), ("土", "木"): ("七杀", "正官"),
        ("土", "火"): ("偏印", "正印"), ("金", "金"): ("比肩", "劫财"),
        ("金", "水"): ("食神", "伤官"), ("金", "木"): ("偏财", "正财"),
        ("金", "火"): ("七杀", "正官"), ("金", "土"): ("偏印", "正印"),
        ("水", "水"): ("比肩", "劫财"), ("水", "木"): ("食神", "伤官"),
        ("水", "火"): ("偏财", "正财"), ("水", "土"): ("七杀", "正官"),
        ("水", "金"): ("偏印", "正印"),
    }
    return rel[(WUXING_GAN[day_gan], WUXING_GAN[other])][0 if same_polarity else 1]


# ---------------------------------------------------------------------------
# Astrology helpers
# ---------------------------------------------------------------------------
def _julian_day(dt_utc: datetime) -> float:
    return swe.julday(dt_utc.year, dt_utc.month, dt_utc.day,
                      dt_utc.hour + dt_utc.minute / 60 + dt_utc.second / 3600)


def _planet_positions(dt_utc: datetime) -> dict[str, dict[str, float]]:
    jd = _julian_day(dt_utc)
    flags = swe.FLG_SWIEPH | swe.FLG_SPEED
    result = {}
    for name, body in PLANETS.items():
        values, _ret_code, _err = swe.calc_ut(jd, body, flags)
        result[name] = {"longitude": round(values[0], 6),
                        "latitude": round(values[1], 6),
                        "speed": round(values[3], 6)}
    return result


def _zodiac(longitude: float) -> tuple[str, float]:
    index = int(longitude // 30) % 12
    return ZODIAC[index], round(longitude % 30, 2)


def _aspect(a: float, b: float) -> tuple[str, float] | None:
    delta = abs((a - b + 180) % 360 - 180)
    for exact, name, orb in ASPECTS:
        if abs(delta - exact) <= orb:
            return name, round(delta - exact, 2)
    return None


def _astrology_result(profile: dict[str, Any], target: date) -> dict[str, Any]:
    birth = datetime.fromisoformat(profile["birth_local"]).replace(
        tzinfo=timezone(timedelta(hours=8)))
    target_dt = datetime.combine(target, time(12, 0),
                                 tzinfo=timezone(timedelta(hours=8)))
    birth_pos = _planet_positions(birth.astimezone(timezone.utc).replace(tzinfo=None))
    transit_pos = _planet_positions(
        target_dt.astimezone(timezone.utc).replace(tzinfo=None))
    aspects = []
    for t_name, t_val in transit_pos.items():
        for n_name, n_val in birth_pos.items():
            found = _aspect(t_val["longitude"], n_val["longitude"])
            if found and t_name in {"月亮", "水星", "金星", "火星", "木星", "土星"}:
                aspects.append({"transit": t_name, "natal": n_name,
                                "aspect": found[0], "orb": found[1]})
    sun_sign, sun_deg = _zodiac(transit_pos["太阳"]["longitude"])
    moon_sign, moon_deg = _zodiac(transit_pos["月亮"]["longitude"])
    return {"natal": birth_pos, "transit": transit_pos,
            "transit_sun": f"{sun_sign}{sun_deg}°",
            "transit_moon": f"{moon_sign}{moon_deg}°",
            "aspects": aspects[:24]}


# ---------------------------------------------------------------------------
# Life-area analysis engine
# ---------------------------------------------------------------------------
def _clamp(score: float) -> float:
    return round(max(1.0, min(5.0, score)), 1)


def _stars(score: float) -> str:
    s = round(score)
    return "★" * s + "☆" * (5 - s)


def _area_text(conclusion: str, basis: str, advice: str) -> str:
    """Keep each user-facing explanation concise but sufficiently grounded."""
    return f"{conclusion} {basis} {advice}"


def _analyze_work(day_gan: str, day_zhi: str, birth_day_gan: str,
                  relations: dict, astrology: dict) -> dict:
    """Career / work analysis."""
    score = 3.0
    notes: list[str] = []
    day_tg = _ten_god(birth_day_gan, day_gan)

    # --- Ba Zi signals ---
    # 官杀 (career/authority) → 正官/七杀 from day stem
    if day_tg in ("正官", "七杀"):
        if day_tg == "正官":
            notes.append("今日适合处理流程审批、制度类事务，宜按规矩办事")
            score += 0.5
        else:
            notes.append("今天可能面临一些压力或挑战，但也是突破的机会")
            score -= 0.2

    if day_tg in ("正印", "偏印"):
        notes.append("适合学习、梳理文档、向有经验的人请教")
        score += 0.3

    if day_tg in ("食神", "伤官"):
        notes.append("创意和灵感不错，适合做方案、写东西，但注意别和上级硬碰硬")
        score += 0.2

    # Check 地支 relationships involving 月支 (career house)
    mz = list(relations.keys())[1]  # month branch
    if "冲" in relations.get(mz, []):
        notes.append("工作上可能有变动或不同意见，稳住节奏即可")
        score -= 0.4
    if "合" in relations.get(mz, []):
        notes.append("团队协作或外部合作有助力")
        score += 0.3
    if "半合" in relations.get(mz, []):
        notes.append("团队协作或外部合作有潜在助力")
        score += 0.2

    # --- Astrology signals ---
    for a in astrology.get("aspects", []):
        if a["transit"] in AREA_ASTRO["工作"]:
            mood = ASPECT_MOOD.get(a["aspect"], 0)
            if mood > 0:
                score += 0.15
            elif mood < 0:
                score -= 0.15
                if a["transit"] == "土星" and mood < 0:
                    if "事务推进可能偏慢" not in str(notes):
                        notes.append("事务推进可能偏慢，需要多一份耐心")
                if a["transit"] == "火星" and mood < 0:
                    if "注意沟通方式" not in str(notes):
                        notes.append("注意沟通方式，避免不必要的争执")

    if not notes:
        notes.append("按部就班推进即可，今天适合把现有任务收尾")

    score = _clamp(score)
    if score >= 3.5:
        text = _area_text(
            "今天的工作推进感较强，适合把关键事项往前推一步。",
            "你对重点和优先级的判断会更清楚，沟通也更容易得到回应。",
            "优先处理需要协同或拍板的事项，别把精力分散在零碎任务上。",
        )
    elif score <= 2.5:
        text = _area_text(
            "今天工作上容易有卡顿感，先稳住节奏比硬推进更有效。",
            "外部反馈、流程或沟通环节容易出现延迟，临时变动也会增加。",
            "把事项拆小、提前确认节点，重要结论留痕并避免情绪化表达。",
        )
    else:
        text = _area_text(
            "今天适合稳步推进已有事项，不适合靠蛮力连续开新战线。",
            "整体节奏偏审慎，处理细节和确认节点会比一味催进度更有效。",
            "先完成最重要的一件事，再处理沟通和收尾工作。",
        )
    return {"score": score, "text": text, "signals": list(dict.fromkeys(notes))}


def _analyze_social(day_gan: str, day_zhi: str, birth_day_gan: str,
                    relations: dict, astrology: dict) -> dict:
    """Social / interpersonal analysis."""
    score = 3.0
    notes: list[str] = []
    day_tg = _ten_god(birth_day_gan, day_gan)

    # 比劫 (peers) presence
    if day_tg in ("比肩", "劫财"):
        notes.append("今天适合团队协作，同辈关系融洽")
        score += 0.4

    # 地支合 → social harmony
    day_branches = list(relations.keys())
    if any("合" in relations.get(b, []) for b in day_branches):
        notes.append("人际关系顺畅，适合约人聊聊或参加聚会")
        score += 0.3
    if any("半合" in relations.get(b, []) for b in day_branches):
        notes.append("人际中有潜在的默契感，适合顺势推进合作")
        score += 0.2

    if any("刑" in relations.get(b, []) for b in day_branches):
        notes.append("与人相处时注意分寸，有些话可以换个方式说")
        score -= 0.3
    if any("害" in relations.get(b, []) for b in day_branches):
        notes.append("关注身边可能的小摩擦，别让小问题积累")
        score -= 0.25

    # Astrology
    for a in astrology.get("aspects", []):
        if a["transit"] in AREA_ASTRO["人际"]:
            mood = ASPECT_MOOD.get(a["aspect"], 0)
            if mood > 0:
                score += 0.15
            elif mood < 0:
                score -= 0.15

    score = _clamp(score)
    if score >= 3.5:
        text = _area_text(
            "今天人际互动比较顺，适合主动约人沟通或推进协作。",
            "你更容易表达清楚，也比较容易得到对方的配合和善意回应。",
            "可以把需要协调的人和事集中处理，但别替别人承担本不该承担的责任。",
        )
    elif score <= 2.5:
        text = _area_text(
            "今天人际上要稍微留白，别急着解释或说服别人。",
            "双方对同一件事的理解可能不完全一致，小情绪也更容易被放大。",
            "涉及敏感议题时先确认事实，把话说短、说具体。",
        )
    else:
        text = _area_text(
            "今天人际关系总体平稳，适合维系联络，不必强求热络。",
            "没有特别强的冲突信号，沟通的关键在于具体、直接，而不是反复揣测。",
            "需要协作时明确分工和截止时间，会让彼此都更轻松。",
        )
    return {"score": score, "text": text, "signals": list(dict.fromkeys(notes))}


def _analyze_wealth(day_gan: str, day_zhi: str, birth_day_gan: str,
                    relations: dict, astrology: dict,
                    birth_branches: list[str]) -> dict:
    """Wealth / finance analysis."""
    score = 3.0
    notes: list[str] = []
    day_tg = _ten_god(birth_day_gan, day_gan)

    # 财星 signals
    if day_tg in ("正财", "偏财"):
        if day_tg == "正财":
            notes.append("今天更适合处理预算、报销、报价或稳健的理财安排")
        else:
            notes.append("今天对资源和钱的敏感度较高，可能出现临时机会，也容易有计划外支出")
        score += 0.5

    # 食伤生财
    if day_tg in ("食神", "伤官"):
        notes.append("创意思路清晰，可能带来新的收入思路或副业灵感")
        score += 0.3

    # 比劫夺财 (day branch has 比劫 hidden, and day is 财星)
    if day_tg in ("正财", "偏财"):
        for b in birth_branches:
            if "冲" in relations.get(b, []):
                notes.append("财务方面可能有意外支出，建议今天不做大额决策")
                score -= 0.4

    # Astrology
    for a in astrology.get("aspects", []):
        if a["transit"] in AREA_ASTRO["财运"]:
            mood = ASPECT_MOOD.get(a["aspect"], 0)
            if mood > 0:
                score += 0.15
            elif mood < 0:
                score -= 0.15

    score = _clamp(score)
    if score >= 3.5:
        text = _area_text(
            "今天适合把注意力放在资源、预算和实际回报上。",
            "你对机会和成本会更敏感，容易发现可以优化的支出或推进一笔实际事项。",
            "可以做预算梳理、价格比较或收益评估，但大额决定仍建议隔一晚再确认。",
        )
    elif score <= 2.5:
        text = _area_text(
            "今天财务上宜保守，先守住现金流和既定计划。",
            "临时支出、他人请求或一时冲动更容易打乱原有安排。",
            "避免高风险投资、冲动下单和替人兜底。",
        )
    else:
        text = _area_text(
            "今天财运平稳，更适合管理而不是冒险。",
            "收入和支出大体可控，但细节上的疏漏比机会本身更值得留意。",
            "把账目、预算或待付款项过一遍，能减少后续的被动。",
        )
    return {"score": score, "text": text, "signals": list(dict.fromkeys(notes))}


def _analyze_marriage(day_gan: str, day_zhi: str, birth_day_gan: str,
                      birth_day_zhi: str, relations: dict,
                      astrology: dict) -> dict:
    """Marriage / partnership analysis (female, married with children)."""
    score = 3.0
    notes: list[str] = []
    day_tg = _ten_god(birth_day_gan, day_gan)

    # 日支 relationship (spouse palace)
    day_rel = relations.get(birth_day_zhi, [])
    if "冲" in day_rel:
        notes.append("今天和伴侣可能有些意见不合，多听少说，别让小事升级")
        score -= 0.5
    elif "合" in day_rel:
        notes.append("和伴侣默契度不错，适合安排家庭时间，聊聊孩子的事")
        score += 0.4
    elif "刑" in day_rel:
        notes.append("和伴侣沟通时注意语气，避免翻旧账")
        score -= 0.3
    elif "半合" in day_rel:
        notes.append("和伴侣之间有自然的默契感，适合一起做点轻松的事")
        score += 0.3

    # 官杀 (spouse star for women)
    if day_tg in ("正官", "七杀"):
        if day_tg == "正官":
            notes.append("和伴侣的关系今天比较正式，适合一起规划家庭事务")
        else:
            notes.append("情感上可能有些紧绷，给自己和对方一些空间")
        score += (0.3 if day_tg == "正官" else -0.2)

    # Astrology
    for a in astrology.get("aspects", []):
        if a["transit"] in AREA_ASTRO["情感"]:
            mood = ASPECT_MOOD.get(a["aspect"], 0)
            if mood > 0:
                score += 0.15
            elif mood < 0:
                score -= 0.15

    score = _clamp(score)
    if score >= 3.5:
        text = _area_text(
            "今天家庭与伴侣之间的配合感较好，适合把心里话说开一点。",
            "彼此更容易接住对方的需求，日常琐事也更容易谈出一致方案。",
            "可以安排一点专属相处时间，也适合一起确认孩子或家庭安排。",
        )
    elif score <= 2.5:
        text = _area_text(
            "今天在家庭沟通上要少一点反应、多一点耐心。",
            "疲惫或压力容易让小事被放大，双方都可能更在意语气而非事情本身。",
            "有分歧先暂停，等情绪平稳后再谈，不翻旧账。",
        )
    else:
        text = _area_text(
            "今天家庭关系总体平稳，照顾好日常节奏就是加分项。",
            "彼此没有明显的对立感，但忙起来时容易只顾处理事务、忽略情绪回应。",
            "晚些时候留一点时间关心伴侣和孩子的状态，会让关系更有温度。",
        )
    return {"score": score, "text": text, "signals": list(dict.fromkeys(notes))}


def _analyze_mood(day_gan: str, day_zhi: str, birth_day_gan: str,
                  birth_day_zhi: str, relations: dict,
                  astrology: dict) -> dict:
    """Mood / emotional state analysis."""
    score = 3.0
    notes: list[str] = []
    day_tg = _ten_god(birth_day_gan, day_gan)

    # 冲刑 → mood disturbance
    day_rel = relations.get(birth_day_zhi, [])
    if "冲" in day_rel:
        notes.append("今天情绪可能有些波动，遇到事先缓一缓再回应")
        score -= 0.4
    if "刑" in day_rel:
        notes.append("内心可能有些纠结，别钻牛角尖，做点轻松的事调节一下")
        score -= 0.3
    if "合" in day_rel:
        notes.append("情绪比较放松，适合做自己喜欢的事")
        score += 0.3
    if "半合" in day_rel:
        notes.append("情绪比较安定，适合处理需要耐心的事")
        score += 0.2

    # 十神 mood tones
    if day_tg in ("食神",):
        notes.append("心情不错，适合享受美食或做点有创意的事")
        score += 0.3
    if day_tg in ("七杀",):
        notes.append("可能感觉有些焦虑或压力，但这是正常的，不必过度解读")
        score -= 0.3

    # Astrology — moon is primary mood indicator
    for a in astrology.get("aspects", []):
        if a["transit"] in AREA_ASTRO["情绪"]:
            mood = ASPECT_MOOD.get(a["aspect"], 0)
            if a["transit"] == "月亮":
                if a["aspect"] == "对冲":
                    notes.append("情绪上可能有些沉重感，适合独处或安静做事")
                    score -= 0.4
                elif a["aspect"] == "六合":
                    notes.append("心情比较轻松，适合和朋友聊聊天")
                    score += 0.3
                elif a["aspect"] == "刑相":
                    notes.append("内心可能有些矛盾，别急着做决定")
                    score -= 0.3
            else:
                if mood > 0:
                    score += 0.1
                elif mood < 0:
                    score -= 0.1

    score = _clamp(score)
    has_moon_tension = any(
        a["transit"] == "月亮" and a["aspect"] in {"对冲", "刑相"}
        for a in astrology.get("aspects", [])
    )
    has_moon_support = any(
        a["transit"] == "月亮" and a["aspect"] in {"六合", "拱相"}
        for a in astrology.get("aspects", [])
    )
    if has_moon_tension and has_moon_support:
        text = _area_text(
            "今天情绪会有一点“先松后紧”的感觉，不算糟，但容易被小事触发。",
            "交流和互动能带来轻松感，但一遇到责任、进度或控制感相关的事，心里又容易收紧。",
            "重要决定尽量放在心态平稳时做；觉得烦时先走动、喝水或暂时离开现场。",
        )
    elif score >= 3.5:
        text = _area_text(
            "今天心态比较舒展，做事和与人相处都更容易进入状态。",
            "内在压力感较低，得到回应或完成小目标时会明显增强信心。",
            "适合安排让自己恢复能量的活动，把好心情用在重要关系上。",
        )
    elif score <= 2.5:
        text = _area_text(
            "今天情绪敏感度偏高，别急着把当下感受当成最终结论。",
            "压力感或不确定感容易放大，你可能会反复琢磨一件小事。",
            "减少无效信息输入，先处理身体需求和最小可执行的一步。",
        )
    else:
        text = _area_text(
            "今天情绪整体可控，但需要给自己留一点缓冲空间。",
            "忙碌或沟通密集时更容易累，安静下来后就能恢复判断力。",
            "把待办排得松一点，避免在疲惫时回复重要消息。",
        )
    return {"score": score, "text": text, "signals": list(dict.fromkeys(notes))}


def _analyze_health(day_gan: str, day_zhi: str, birth_day_gan: str,
                    relations: dict, astrology: dict) -> dict:
    """Health / body analysis."""
    score = 3.0
    notes: list[str] = []
    day_wx_gan = WUXING_GAN.get(day_gan, "?")
    day_wx_zhi = WUXING_ZHI.get(day_zhi, "?")
    birth_wx = WUXING_GAN.get(birth_day_gan, "?")

    # 五行克泄
    # 木日主怕金克、火泄
    if birth_wx == "木":
        if day_wx_gan in ("金",) or day_wx_zhi in ("金",):
            notes.append("注意肝胆、筋骨方面的保养，避免久坐，适当活动")
            score -= 0.3
        if day_wx_gan in ("火",) or day_wx_zhi in ("火",):
            notes.append("精力消耗可能偏大，注意休息，别熬夜")
            score -= 0.2
        if day_wx_gan in ("水",) or day_wx_zhi in ("水",):
            notes.append("身体状态不错，可以适当增加运动量")
            score += 0.3

    elif birth_wx == "火":
        if day_wx_gan in ("水",) or day_wx_zhi in ("水",):
            notes.append("注意心血管和循环系统，保持情绪稳定")
            score -= 0.3

    elif birth_wx == "土":
        if day_wx_gan in ("木",) or day_wx_zhi in ("木",):
            notes.append("注意脾胃消化，饮食清淡为宜")
            score -= 0.3

    elif birth_wx == "金":
        if day_wx_gan in ("火",) or day_wx_zhi in ("火",):
            notes.append("注意呼吸道和皮肤，多喝水")
            score -= 0.3

    elif birth_wx == "水":
        if day_wx_gan in ("土",) or day_wx_zhi in ("土",):
            notes.append("注意肾脏和泌尿系统，不要憋尿，多喝水")
            score -= 0.3

    # 冲刑 → 身体
    for b, rels in relations.items():
        if "冲" in rels or "刑" in rels:
            score -= 0.15

    # Astrology
    for a in astrology.get("aspects", []):
        if a["transit"] in AREA_ASTRO["健康"]:
            mood = ASPECT_MOOD.get(a["aspect"], 0)
            if mood > 0:
                score += 0.1
            elif mood < 0:
                score -= 0.1

    score = _clamp(score)
    if score >= 3.5:
        text = _area_text(
            "今天身体状态和精力分配都不错，适合做一点主动恢复。",
            "整体消耗感不强，规律活动反而能让精神更清醒。",
            "安排二三十分钟步行、拉伸或轻运动，比久坐硬扛更有效。",
        )
    elif score <= 2.5:
        text = _area_text(
            "今天身体更需要被照顾，别把疲惫当成可以继续透支的信号。",
            "压力和情绪容易反映在睡眠、肩颈或消化状态上。",
            "尽量按时吃饭、少熬夜，出现持续不适应以医生建议为准。",
        )
    else:
        text = _area_text(
            "今天身体状态总体平稳，但要防止忙起来后不知不觉透支。",
            "没有特别强的消耗信号，不过久坐、紧绷和晚睡会直接拉低第二天的状态。",
            "把喝水、活动和正常吃饭排进日程，晚上尽量给自己留出收尾时间。",
        )
    return {"score": score, "text": text, "signals": list(dict.fromkeys(notes))}


def _synthesize_dos_donts(areas: dict) -> tuple[list[str], list[str]]:
    """Synthesize 宜忌 from all area analyses."""
    yi: list[str] = []
    ji: list[str] = []

    for area_name, area in areas.items():
        s = area["score"]
        if s >= 3.5:
            if area_name == "工作":
                yi.extend(["推进重点项目", "主动沟通汇报"])
            elif area_name == "人际":
                yi.extend(["约人聊聊", "团队协作"])
            elif area_name == "财运":
                yi.extend(["理财规划", "预算梳理"])
            elif area_name == "情感":
                yi.extend(["安排家庭时间", "和伴侣沟通"])
            elif area_name == "情绪":
                yi.extend(["做喜欢的事", "适度放松"])
            elif area_name == "健康":
                yi.extend(["运动锻炼", "规律作息"])
        elif s <= 2.5:
            if area_name == "工作":
                ji.extend(["做重大决策", "和上级硬碰硬"])
            elif area_name == "人际":
                ji.extend(["涉及敏感话题", "替人做决定"])
            elif area_name == "财运":
                ji.extend(["冲动消费", "大额投资"])
            elif area_name == "情感":
                ji.extend(["翻旧账", "冷战"])
            elif area_name == "情绪":
                ji.extend(["情绪化决策", "钻牛角尖"])
            elif area_name == "健康":
                ji.extend(["熬夜", "暴饮暴食"])

    # Default if nothing triggered
    if not yi:
        yi = ["梳理今日待办", "按节奏推进", "适度休息"]
    if not ji:
        ji = ["过度消耗", "临时做重大决定"]

    return yi[:5], ji[:5]


# ---------------------------------------------------------------------------
# Full analysis & rendering
# ---------------------------------------------------------------------------
def _full_analysis(profile: dict[str, Any], target: date) -> dict[str, Any]:
    """Run the full analysis pipeline and return structured results."""
    birth = datetime.fromisoformat(profile["birth_local"])
    birth_lunar, birth_ec = _eight_char(birth)
    day_lunar, day_ec = _eight_char(datetime.combine(target, time(12, 0)))

    day_gan = day_ec.getDayGan()
    day_zhi = day_ec.getDayZhi()
    birth_day_gan = birth_ec.getDayGan()
    birth_day_zhi = birth_ec.getDayZhi()

    pillars = [birth_ec.getYear(), birth_ec.getMonth(),
               birth_ec.getDay(), birth_ec.getTime()]
    birth_branches = [p[1] for p in pillars]
    relations = {branch: _relationship(branch, day_zhi) for branch in birth_branches}

    astro = _astrology_result(profile, target)

    areas = {
        "工作": _analyze_work(day_gan, day_zhi, birth_day_gan, relations, astro),
        "人际": _analyze_social(day_gan, day_zhi, birth_day_gan, relations, astro),
        "财运": _analyze_wealth(day_gan, day_zhi, birth_day_gan,
                                relations, astro, birth_branches),
        "情感": _analyze_marriage(day_gan, day_zhi, birth_day_gan,
                                  birth_day_zhi, relations, astro),
        "情绪": _analyze_mood(day_gan, day_zhi, birth_day_gan,
                              birth_day_zhi, relations, astro),
        "健康": _analyze_health(day_gan, day_zhi, birth_day_gan,
                                relations, astro),
    }

    overall = round(sum(a["score"] for a in areas.values()) / len(areas), 1)
    yi, ji = _synthesize_dos_donts(areas)

    return {
        "date": target.isoformat(),
        "weekday": WEEKDAYS[target.weekday()],
        "overall_score": overall,
        "areas": areas,
        "yi": yi,
        "ji": ji,
        # Technical details preserved for audit / debugging
        "debug": {
            "birth_pillars": pillars,
            "day_gan_zhi": day_lunar.getDayInGanZhiExact2(),
            "day_ten_god": _ten_god(birth_day_gan, day_gan),
            "day_relations": {b: _relationship(b, day_zhi) for b in birth_branches},
            "triple_union": _check_triple_union(day_zhi, birth_branches),
            "year_gan_zhi": day_lunar.getYearInGanZhiExact(),
            "month_gan_zhi": day_lunar.getMonthInGanZhiExact(),
            "astrology": {
                "transit_sun": astro["transit_sun"],
                "transit_moon": astro["transit_moon"],
                "aspects": astro["aspects"][:8],
            },
        },
    }


def _render(result: dict[str, Any]) -> str:
    """Render analysis to plain-language, friendly text."""
    lines: list[str] = []
    d = result["date"]

    # Header
    lines.append(f"📅 {d} {result['weekday']}")
    lines.append("")
    overall = result["overall_score"]
    lines.append(f"今日综合运势 {_stars(overall)}")
    lines.append("")

    # Area emoji mapping
    area_emoji = {
        "工作": "💼", "人际": "👥", "财运": "💰",
        "情感": "💕", "情绪": "😊", "健康": "🏥",
    }

    for name, area in result["areas"].items():
        emoji = area_emoji.get(name, "▪️")
        lines.append(f"{emoji} {name} {_stars(area['score'])}")
        lines.append(area["text"])
        lines.append("")

    # 宜忌
    if result.get("yi"):
        lines.append(f"✅ 宜：{' / '.join(result['yi'])}")
    if result.get("ji"):
        lines.append(f"❌ 忌：{' / '.join(result['ji'])}")
    lines.append("")
    lines.append("——")
    lines.append("基于个人命盘与星象的本地算法生成，仅供自我观察与节奏管理参考。")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI entry points
# ---------------------------------------------------------------------------
def generate(target: date | None = None,
             profile: dict[str, Any] | None = None) -> dict[str, Any]:
    target = target or date.today()
    if profile is None:
        profile = load_profile()
    result = _full_analysis(profile, target)
    result["text"] = _render(result)
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    output = RUN_DIR / f"{target.isoformat()}.json"
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    _chmod_private(output)
    return result


def _add_profile_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--birth", help="出生时间，ISO 本地时间，例如 1990-06-15T08:30:00")
    parser.add_argument("--gender", choices=("female", "male"), help="性别")
    parser.add_argument("--city", help="出生城市，仅写入档案")
    parser.add_argument("--lat", type=float, help="出生地纬度")
    parser.add_argument("--lon", type=float, help="出生地经度")
    parser.add_argument("--timezone", default="Asia/Shanghai", help="出生时区，默认 Asia/Shanghai")
    parser.add_argument("--time-precision", dest="time_precision", help="出生时辰精度说明")
    parser.add_argument("--from-json", help="从 JSON 档案读取出生信息")


def _profile_from_cli(args: argparse.Namespace) -> dict[str, Any]:
    if getattr(args, "from_json", None):
        path = Path(args.from_json).expanduser()
        data = json.loads(path.read_text(encoding="utf-8"))
        if "birth_local" not in data:
            raise SystemExit(f"profile json missing birth_local: {path}")
        return data
    if getattr(args, "birth", None):
        if not args.gender:
            raise SystemExit("使用 --birth 时必须同时提供 --gender female|male")
        profile: dict[str, Any] = {
            "birth_local": args.birth,
            "birth_timezone": args.timezone or "Asia/Shanghai",
            "gender": args.gender,
        }
        if args.city:
            profile["birth_city"] = args.city
        if args.lat is not None:
            profile["latitude"] = args.lat
        if args.lon is not None:
            profile["longitude"] = args.lon
        if args.time_precision:
            profile["time_precision"] = args.time_precision
        return profile
    return load_profile()


def cmd_init(args: argparse.Namespace) -> int:
    if not args.from_json and not args.birth:
        raise SystemExit(
            "init 需要 --birth 和 --gender，或 --from-json。\n"
            "示例：python fortune.py init --birth 1990-06-15T08:30:00 "
            "--gender female --city 上海 --lat 31.2304 --lon 121.4737"
        )
    profile = _profile_from_cli(args)
    save_profile(profile)
    print(f"profile saved: {PROFILE_PATH}")
    print(f"key path: {KEY_PATH}")
    return 0


def cmd_generate(args: argparse.Namespace) -> int:
    target = date.fromisoformat(args.date) if args.date else date.today()
    if args.from_json or args.birth:
        profile = _profile_from_cli(args)
    else:
        profile = load_profile()
    result = generate(target, profile=profile)
    if args.json:
        slim = {k: v for k, v in result.items() if k != "debug"}
        print(json.dumps(slim, ensure_ascii=False, indent=2))
    else:
        print(result["text"])
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="本地每日运势引擎：八字 + 西方占星，确定性计算，明文输出。"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    init_p = sub.add_parser("init", help="加密保存出生档案（密钥与密文分离）")
    _add_profile_flags(init_p)
    init_p.set_defaults(func=cmd_init)

    gen = sub.add_parser("generate", help="生成指定日期运势")
    gen.add_argument("--date", help="YYYY-MM-DD；默认今天")
    gen.add_argument("--json", action="store_true",
                     help="输出结构化 JSON，而不是渲染文本")
    _add_profile_flags(gen)
    gen.set_defaults(func=cmd_generate)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
