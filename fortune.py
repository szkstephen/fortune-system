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
from decimal import Decimal, ROUND_FLOOR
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
CALIBRATION_PATH = _HERE / "fortune_calibration.json"
REFERENCE_CALIBRATION: dict[str, Any] = json.loads(
    CALIBRATION_PATH.read_text(encoding="utf-8")
)

# ---------------------------------------------------------------------------
# Ba Zi constants
# ---------------------------------------------------------------------------
GAN = "甲乙丙丁戊己庚辛壬癸"
ZHI = "子丑寅卯辰巳午未申酉戌亥"
WUXING_GAN = dict(zip(GAN, "木木火火土土金金水水"))
WUXING_ZHI = dict(zip(ZHI, "水土木木土火火土金金土水"))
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

COPY_BAND_TEMPLATES = {
    "high": (
        "今天{subject}{tone}，适合主动把握{focus}。",
        "{subject}今天{tone}，可以把精力集中在{focus}上。",
        "今天在{subject}上{tone}，{focus}值得优先处理。",
        "{subject}的有效窗口正在打开，{focus}可以更主动一些。",
        "今天{subject}更容易形成进展，先抓住{focus}。",
        "从整体节奏看，{subject}{tone}，宜把握{focus}。",
    ),
    "steady": (
        "今天{subject}{tone}，重点不是加速，而是照顾好{focus}。",
        "{subject}今天{tone}，守住{focus}会更有效。",
        "今天适合用常规节奏处理{subject}，把{focus}做扎实即可。",
        "{subject}今天以稳定为主，耐心照顾{focus}比追求速度更重要。",
        "今天{subject}更适合边做边校准，先稳住{focus}。",
        "从整体节奏看，{subject}{tone}，守好{focus}即可。",
    ),
    "low": (
        "今天{subject}{tone}，先收一收力度，优先处理{focus}。",
        "{subject}今天{tone}，暂时不宜硬推，先稳住{focus}。",
        "今天在{subject}上容易被细节牵动，留出余地并看紧{focus}更重要。",
        "{subject}今天不宜追求一步到位，先把{focus}守住。",
        "今天{subject}需要更谨慎地分配精力，优先照顾{focus}。",
        "从整体节奏看，{subject}{tone}，先减少暴露在{focus}上的风险。",
    ),
}

COPY_ACTION_FRAMES = (
    "落到行动上，{action}。",
    "更实际的做法是：{action}。",
    "今天可以先做一件小事：{action}。",
    "如果只做一个调整，建议{action}。",
    "对应到今天的安排，先{action}。",
)

COPY_BASIS_FRAMES = (
    "今天的关键依据是：{signals}。",
    "真正值得留意的是：{signals}。",
    "从当天信号看，{signals}。",
    "{signals}，这是今天这一项的主要背景。",
)

AREA_COPY_META = {
    "工作": {
        "subject": "工作推进",
        "focus": {
            "high": "关键任务与协作窗口",
            "steady": "现有事项、交付节点和沟通细节",
            "low": "优先级、过程留痕和风险边界",
        },
        "action": {
            "high": "先拿下最关键的一项，再集中处理需要协同或拍板的事项",
            "steady": "完成最重要的一件事，并把下一节点和责任人确认清楚",
            "low": "把任务拆小，重要结论留痕，暂缓不成熟的新安排",
        },
    },
    "人际": {
        "subject": "人际互动",
        "focus": {
            "high": "主动沟通、合作回应和关系连接",
            "steady": "事实表达、分工边界和日常联络",
            "low": "语气、信息核对和彼此边界",
        },
        "action": {
            "high": "把需要协调的人集中沟通，但不要替别人承担责任",
            "steady": "把需求、分工和截止时间说具体，减少来回猜测",
            "low": "敏感话题先确认事实，回复保持简短，并给对方留出空间",
        },
    },
    "财运": {
        "subject": "财务安排",
        "focus": {
            "high": "资源配置、预算效率和实际回报",
            "steady": "日常收支、账目细节和既定计划",
            "low": "现金流、临时支出和决策边界",
        },
        "action": {
            "high": "做一次价格或收益比较，大额决定仍留一晚复核",
            "steady": "核对账目、预算和待付款项，不为小机会打乱计划",
            "low": "暂停冲动下单和高风险决定，也不要替别人兜底",
        },
    },
    "情感": {
        "subject": "重要关系",
        "focus": {
            "high": "真实回应、共同安排和相处质量",
            "steady": "日常关心、情绪回应和生活节奏",
            "low": "沟通语气、情绪降温和关系边界",
        },
        "action": {
            "high": "留一段不被打断的相处时间，把真实需求说清楚",
            "steady": "主动问问对方的状态，并确认一项共同安排",
            "low": "有分歧先暂停，不翻旧账，等双方平静后再谈事实",
        },
    },
    "情绪": {
        "subject": "情绪状态",
        "focus": {
            "high": "恢复感、行动信心和正向互动",
            "steady": "信息输入、精力节奏和心理缓冲",
            "low": "压力来源、身体需求和即时反应",
        },
        "action": {
            "high": "安排一件能恢复能量的小事，把好状态留给重要事项",
            "steady": "把待办排松一点，疲惫时延后回复重要消息",
            "low": "减少无效信息输入，先走动、喝水，再处理最小的一步",
        },
    },
    "健康": {
        "subject": "身体状态",
        "focus": {
            "high": "恢复节奏、规律活动和精力分配",
            "steady": "饮食、喝水、活动和睡眠节奏",
            "low": "休息、消耗管理和不适信号",
        },
        "action": {
            "high": "安排二三十分钟步行、拉伸或轻运动，避免久坐",
            "steady": "把喝水、正常吃饭和短暂活动写进今天的日程",
            "low": "按时吃饭并减少熬夜，持续不适应以医生建议为准",
        },
    },
}
ASPECT_MOOD = {"合相": 0, "六合": 1, "拱相": 1, "对冲": -1, "刑相": -1}
POSITIVE_SIGNAL_HINTS = (
    "适合", "助力", "顺畅", "默契", "轻松", "不错", "补益", "恢复",
    "融洽", "清晰", "灵感", "新鲜感",
)
NEGATIVE_SIGNAL_HINTS = (
    "压力", "变动", "不同意见", "偏慢", "争执", "小摩擦", "意外支出",
    "不做大额", "意见不合", "注意语气", "紧绷", "波动", "纠结", "焦虑",
    "沉重", "矛盾", "消耗", "冲动", "硬碰硬",
    "留出恢复时间",
)
SIGNAL_SOURCE_HINTS = {
    "星象": ("相位", "月亮", "火星", "土星", "行运"),
    "关系": ("冲合刑害", "夫妻宫", "伴侣", "团队协作", "外部合作", "人际关系"),
    "五行": ("五行",),
    "八字": ("十神", "财星", "食伤", "命局", "同辈", "七杀", "官", "印"),
}
ASPECT_ORB = {name: orb for _angle, name, orb in ASPECTS}
GENERATES = {"木": "火", "火": "土", "土": "金", "金": "水", "水": "木"}
CONTROLS = {"木": "土", "土": "水", "水": "火", "火": "金", "金": "木"}
PILLAR_NAMES = ("year", "month", "day", "hour")
ASTRO_PLANET_WEIGHTS = {
    "月亮": 0.30, "水星": 0.20, "金星": 0.20,
    "火星": 0.20, "木星": 0.16, "土星": 0.16,
}
CONJUNCTION_MOOD = {
    "金星": 0.5, "木星": 0.5, "火星": -0.5, "土星": -0.5,
}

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
        result[name] = {"longitude": _round_to(values[0], 6),
                        "latitude": _round_to(values[1], 6),
                        "speed": _round_to(values[3], 6)}
    return result


def _zodiac(longitude: float) -> tuple[str, float]:
    index = int(longitude // 30) % 12
    return ZODIAC[index], _round_to(longitude % 30, 2)


def _aspect(a: float, b: float) -> tuple[str, float] | None:
    delta = abs((a - b + 180) % 360 - 180)
    for exact, name, orb in ASPECTS:
        if abs(delta - exact) <= orb:
            return name, _round_to(delta - exact, 2)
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
            "aspects": aspects}


# ---------------------------------------------------------------------------
# Life-area analysis engine
# ---------------------------------------------------------------------------
def _clamp(score: float) -> float:
    return _round_to(max(1.0, min(5.0, score)), 1)


def _round_to(value: float, digits: int) -> float:
    """Apply decimal half-even rounding consistently across runtimes."""
    factor = Decimal(10) ** digits
    sign = -1 if value < 0 else 1
    scaled = abs(Decimal(str(value))) * factor
    lower = int(scaled.to_integral_value(rounding=ROUND_FLOOR))
    fraction = scaled - lower
    tolerance = Decimal("1e-9")
    if fraction < Decimal("0.5") - tolerance:
        rounded = lower
    elif fraction > Decimal("0.5") + tolerance:
        rounded = lower + 1
    else:
        rounded = lower if lower % 2 == 0 else lower + 1
    return float(Decimal(sign * rounded) / factor)


def _cap(value: float, limit: float) -> float:
    return max(-limit, min(limit, value))


def _reference_calibration(
    evidence_score: float,
    evidence_anchors: list[float],
) -> tuple[float, float]:
    """Map an evidence score to the fixed reference scale and percentile."""
    percentiles = REFERENCE_CALIBRATION["percentiles"]
    target_scores = REFERENCE_CALIBRATION["target_scores"]
    if len(evidence_anchors) != len(percentiles):
        raise ValueError("calibration anchors do not match percentile points")

    if evidence_score <= evidence_anchors[0]:
        return target_scores[0], _round_to(percentiles[0] * 100, 1)
    if evidence_score >= evidence_anchors[-1]:
        return target_scores[-1], _round_to(percentiles[-1] * 100, 1)

    for index in range(len(evidence_anchors) - 1):
        lower = evidence_anchors[index]
        upper = evidence_anchors[index + 1]
        if evidence_score > upper:
            continue
        fraction = (evidence_score - lower) / (upper - lower)
        target = target_scores[index] + fraction * (
            target_scores[index + 1] - target_scores[index]
        )
        percentile = percentiles[index] + fraction * (
            percentiles[index + 1] - percentiles[index]
        )
        return _clamp(target), _round_to(percentile * 100, 1)
    raise ValueError("evidence score fell outside calibration anchors")


def _pillar_relations(birth_branches: list[str], day_zhi: str) -> list[dict]:
    return [
        {
            "pillar": pillar,
            "branch": branch,
            "relations": _relationship(branch, day_zhi),
        }
        for pillar, branch in zip(PILLAR_NAMES, birth_branches)
    ]


def _pillar_relation(relations: list[dict], pillar: str) -> list[str]:
    for item in relations:
        if item["pillar"] == pillar:
            return item["relations"]
    return []


def _has_relation(relations: list[dict], relation: str) -> bool:
    return any(relation in item["relations"] for item in relations)


def _element_relation(day_element: str, other_element: str) -> float:
    if other_element == day_element:
        return 1.0
    if GENERATES[other_element] == day_element:
        return 0.8
    if GENERATES[day_element] == other_element:
        return -0.45
    if CONTROLS[other_element] == day_element:
        return -0.8
    return -0.55


def _chart_balance(pillars: list[str], birth_day_gan: str) -> dict[str, Any]:
    day_element = WUXING_GAN[birth_day_gan]
    strength = 0.0
    stem_weights = (0.7, 1.0, 0.0, 0.7)
    branch_weights = (0.8, 1.8, 0.8, 0.8)

    for pillar, weight in zip(pillars, stem_weights):
        strength += _element_relation(day_element, WUXING_GAN[pillar[0]]) * weight
    for pillar, weight in zip(pillars, branch_weights):
        hidden = ZHI_HIDE_GAN[pillar[1]]
        hidden_weights = {
            1: (1.0,),
            2: (0.7, 0.3),
            3: (0.6, 0.25, 0.15),
        }[len(hidden)]
        for hidden_gan, hidden_weight in zip(hidden, hidden_weights):
            strength += (
                _element_relation(day_element, WUXING_GAN[hidden_gan])
                * weight * hidden_weight
            )

    strong = strength >= 0
    resource = next(element for element, output in GENERATES.items()
                    if output == day_element)
    output = GENERATES[day_element]
    wealth = CONTROLS[day_element]
    officer = next(element for element, target in CONTROLS.items()
                   if target == day_element)
    favorable = ({output, wealth, officer} if strong else {day_element, resource})
    return {
        "strong": strong,
        "strength": _round_to(strength, 2),
        "favorable_elements": sorted(favorable),
    }


def _balance_delta(day_gan: str, day_zhi: str, balance: dict) -> float:
    favorable = set(balance["favorable_elements"])
    positive = 0.10 if balance["strong"] else 0.15
    negative = -0.15 if balance["strong"] else -0.10
    values = (WUXING_GAN[day_gan], WUXING_ZHI[day_zhi])
    return _round_to(sum(positive if value in favorable else negative
                         for value in values), 2)


def _astrology_delta(astrology: dict, area_name: str) -> float:
    grouped: dict[str, list[tuple[float, float]]] = {}
    for aspect in astrology.get("aspects", []):
        transit = aspect["transit"]
        if transit not in AREA_ASTRO[area_name]:
            continue
        mood = ASPECT_MOOD.get(aspect["aspect"], 0)
        if aspect["aspect"] == "合相":
            mood = CONJUNCTION_MOOD.get(transit, 0)
        if mood == 0:
            continue
        orb_limit = ASPECT_ORB[aspect["aspect"]]
        strength = max(0.0, 1.0 - abs(aspect["orb"]) / orb_limit)
        grouped.setdefault(transit, []).append((mood, strength))

    total = 0.0
    for transit, values in grouped.items():
        denominator = sum(strength for _mood, strength in values)
        if denominator == 0:
            continue
        signal = sum(mood * strength for mood, strength in values) / denominator
        total += signal * ASTRO_PLANET_WEIGHTS[transit]
    return _round_to(_cap(total, 0.6), 2)


def _score_components(
    area_name: str,
    bazi: float,
    relations: float,
    astrology: float,
) -> tuple[float, dict]:
    breakdown = {
        "baseline": 3.0,
        "bazi": _round_to(_cap(bazi, 0.7), 2),
        "relations": _round_to(_cap(relations, 0.6), 2),
        "astrology": _round_to(_cap(astrology, 0.6), 2),
    }
    evidence_score = _round_to(
        max(1.0, min(5.0, sum(breakdown.values()))),
        2,
    )
    score, percentile = _reference_calibration(
        evidence_score,
        REFERENCE_CALIBRATION["areas"][area_name],
    )
    breakdown.update({
        "evidence_score": evidence_score,
        "reference_percentile": percentile,
        "reference_adjustment": _round_to(score - evidence_score, 2),
        "calibration_version": REFERENCE_CALIBRATION["version"],
    })
    return score, breakdown


def _stars(score: float) -> str:
    s = int(_round_to(score, 0))
    return "★" * s + "☆" * (5 - s)


def _area_text(conclusion: str, basis: str, advice: str) -> str:
    """Keep each user-facing explanation concise but sufficiently grounded."""
    return f"{conclusion} {basis} {advice}"


def _copy_band(score: float) -> str:
    if score >= 3.5:
        return "high"
    if score <= 2.5:
        return "low"
    return "steady"


def _copy_seed(area_name: str, band: str, day_gan: str, day_zhi: str,
               notes: list[str]) -> int:
    token = f"{day_gan}{day_zhi}{area_name}{band}{'|'.join(notes)}"
    return sum((index + 1) * ord(char) for index, char in enumerate(token))


def _copy_tone(score: float, band: str) -> str:
    if band == "high":
        return "明显有展开空间" if score >= 4.5 else "有较好的展开空间"
    if band == "low":
        return "阻力感比较集中" if score <= 1.5 else "更考验耐心"
    return "没有明显的大起大落"


def _normalize_signal(signal: str) -> str:
    value = signal.strip().rstrip("。；")
    for prefix in ("今天", "今日"):
        if value.startswith(prefix):
            value = value[len(prefix):].lstrip("，, ")
            break
    return value


def _signal_source(signal: str, area_name: str) -> str:
    for source, hints in SIGNAL_SOURCE_HINTS.items():
        if any(hint in signal for hint in hints):
            return source
    return {
        "工作": "八字", "人际": "关系", "财运": "八字",
        "情感": "关系", "情绪": "关系", "健康": "五行",
    }.get(area_name, "综合")


def _signal_polarity(signal: str) -> str:
    if "没有明显" in signal or "没有突出" in signal:
        return "neutral"
    positive = any(hint in signal for hint in POSITIVE_SIGNAL_HINTS)
    negative = any(hint in signal for hint in NEGATIVE_SIGNAL_HINTS)
    if positive and negative:
        return "neutral"
    if positive:
        return "positive"
    if negative:
        return "negative"
    return "neutral"


def _signal_weight(signal: str) -> float:
    strong = ("冲", "对冲", "刑", "七杀", "意外支出", "消耗感")
    moderate = ("合", "半合", "相位", "财星", "官", "印", "压力", "补益")
    if any(hint in signal for hint in strong):
        return 0.8
    if any(hint in signal for hint in moderate):
        return 0.6
    return 0.4


def _signal_details(area_name: str, notes: list[str]) -> list[dict[str, Any]]:
    """Attach stable source, direction and prominence metadata to a signal."""
    details: list[dict[str, Any]] = []
    for index, note in enumerate(dict.fromkeys(notes)):
        details.append({
            "text": note,
            "source": _signal_source(note, area_name),
            "polarity": _signal_polarity(note),
            "weight": _signal_weight(note),
            "order": index,
        })
    return details


def _component_evidence(breakdown: dict[str, Any]) -> list[dict[str, Any]]:
    meta = {
        "bazi": ("八字", "当天命盘结构"),
        "relations": ("关系", "当天地支关系"),
        "astrology": ("星象", "当日星象变化"),
    }
    details = []
    for key, (source, label) in meta.items():
        value = float(breakdown.get(key, 0))
        if abs(value) < 0.08:
            continue
        positive = value > 0
        details.append({
            "text": f"{label}对这一维度形成{'助力' if positive else '牵制'}",
            "source": source,
            "polarity": "positive" if positive else "negative",
            "weight": min(1.0, max(0.4, abs(value) / 0.6)),
            "order": len(details) + 100,
        })
    return details


def _select_signal_details(area_name: str, score: float,
                           notes: list[str],
                           breakdown: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    details = _signal_details(area_name, notes)
    if breakdown:
        details.extend(_component_evidence(breakdown))
    band = _copy_band(score)
    ranked = sorted(details, key=lambda item: (-item["weight"], item["order"]))
    positive = [item for item in ranked if item["polarity"] == "positive"]
    negative = [item for item in ranked if item["polarity"] == "negative"]
    if band == "high":
        selected = positive[:1]
        if score < 4.5 and negative:
            selected.append(negative[0])
    elif band == "low":
        selected = negative[:1]
        if score > 1.5 and positive:
            selected.append(positive[0])
    else:
        selected = []
        if positive:
            selected.append(positive[0])
        if negative:
            selected.append(negative[0])
    if not selected:
        selected = ranked[:2]
    return selected[:2]


def _compose_area_output(area_name: str, score: float, day_gan: str,
                         day_zhi: str, notes: list[str],
                         breakdown: dict[str, Any] | None = None,
                         ) -> tuple[str, list[dict[str, Any]]]:
    """Compose deterministic copy and the evidence shown with it."""
    band = _copy_band(score)
    meta = AREA_COPY_META[area_name]
    seed = _copy_seed(area_name, band, day_gan, day_zhi, notes)
    variants = COPY_BAND_TEMPLATES[band]
    conclusion = variants[seed % len(variants)].format(
        subject=meta["subject"], focus=meta["focus"][band],
        tone=_copy_tone(score, band),
    )
    actions = COPY_ACTION_FRAMES
    action = actions[(seed // len(variants)) % len(actions)].format(
        action=meta["action"][band],
    )
    selected_details = _select_signal_details(
        area_name, score, notes, breakdown,
    )
    unique_notes = [_normalize_signal(item["text"]) for item in selected_details]
    if unique_notes:
        frame = COPY_BASIS_FRAMES[
            (seed // (len(variants) * len(actions))) % len(COPY_BASIS_FRAMES)
        ]
        basis = frame.format(signals="；".join(unique_notes))
    else:
        basis = "今天没有形成特别突出的单一信号，节奏仍是主要变量。"
    evidence = [
        {
            "text": _normalize_signal(item["text"]),
            "source": item["source"],
            "polarity": item["polarity"],
            "weight": item["weight"],
        }
        for item in selected_details
    ]
    return f"{conclusion} {basis} {action}", evidence


def _compose_area_text(area_name: str, score: float, day_gan: str,
                       day_zhi: str, notes: list[str]) -> str:
    return _compose_area_output(area_name, score, day_gan, day_zhi, notes)[0]


def _analyze_work(day_gan: str, day_zhi: str, birth_day_gan: str,
                  relations: list[dict], astrology: dict,
                  balance: dict) -> dict:
    """Career / work analysis."""
    bazi_score = _balance_delta(day_gan, day_zhi, balance) * 0.5
    relation_score = 0.0
    notes: list[str] = []
    day_tg = _ten_god(birth_day_gan, day_gan)

    # --- Ba Zi signals ---
    # 官杀 (career/authority) → 正官/七杀 from day stem
    if day_tg in ("正官", "七杀"):
        if day_tg == "正官":
            notes.append("今日适合处理流程审批、制度类事务，宜按规矩办事")
            bazi_score += 0.5
        else:
            notes.append("今天可能面临一些压力或挑战，但也是突破的机会")
            bazi_score -= 0.2

    if day_tg in ("正印", "偏印"):
        notes.append("适合学习、梳理文档、向有经验的人请教")
        bazi_score += 0.3

    if day_tg in ("食神", "伤官"):
        notes.append("创意和灵感不错，适合做方案、写东西，但注意别和上级硬碰硬")
        bazi_score += 0.2

    # Check 地支 relationships involving 月支 (career house)
    month_relations = _pillar_relation(relations, "month")
    if "冲" in month_relations:
        notes.append("工作上可能有变动或不同意见，稳住节奏即可")
        relation_score -= 0.4
    if "合" in month_relations:
        notes.append("团队协作或外部合作有助力")
        relation_score += 0.3
    if "半合" in month_relations:
        notes.append("团队协作或外部合作有潜在助力")
        relation_score += 0.2
    if "刑" in month_relations or "害" in month_relations:
        relation_score -= 0.15

    # --- Astrology signals ---
    astrology_score = _astrology_delta(astrology, "工作")
    for a in astrology.get("aspects", []):
        if ASPECT_MOOD.get(a["aspect"], 0) >= 0:
            continue
        if a["transit"] == "土星" and "事务推进可能偏慢" not in str(notes):
            notes.append("事务推进可能偏慢，需要多一份耐心")
        if a["transit"] == "火星" and "注意沟通方式" not in str(notes):
            notes.append("注意沟通方式，避免不必要的争执")

    if not notes:
        notes.append("按部就班推进即可，今天适合把现有任务收尾")

    score, breakdown = _score_components(
        "工作", bazi_score, relation_score, astrology_score,
    )
    text, evidence = _compose_area_output(
        "工作", score, day_gan, day_zhi, notes, breakdown,
    )
    return {
        "score": score,
        "text": text,
        "signals": list(dict.fromkeys(notes)),
        "evidence": evidence,
        "score_breakdown": breakdown,
    }


def _analyze_social(day_gan: str, day_zhi: str, birth_day_gan: str,
                    relations: list[dict], astrology: dict,
                    balance: dict) -> dict:
    """Social / interpersonal analysis."""
    bazi_score = _balance_delta(day_gan, day_zhi, balance) * 0.3
    relation_score = 0.0
    notes: list[str] = []
    day_tg = _ten_god(birth_day_gan, day_gan)

    # 比劫 (peers) presence
    if day_tg in ("比肩", "劫财"):
        notes.append("今天适合团队协作，同辈关系融洽")
        bazi_score += 0.4

    # 地支合 → social harmony
    if _has_relation(relations, "合"):
        notes.append("人际关系顺畅，适合约人聊聊或参加聚会")
        relation_score += 0.3
    if _has_relation(relations, "半合"):
        notes.append("人际中有潜在的默契感，适合顺势推进合作")
        relation_score += 0.2

    if _has_relation(relations, "刑"):
        notes.append("与人相处时注意分寸，有些话可以换个方式说")
        relation_score -= 0.3
    if _has_relation(relations, "害"):
        notes.append("关注身边可能的小摩擦，别让小问题积累")
        relation_score -= 0.25

    if not notes:
        notes.append("没有明显的冲合刑害信号，互动质量更多取决于表达是否清楚")

    # Astrology
    astrology_score = _astrology_delta(astrology, "人际")
    score, breakdown = _score_components(
        "人际", bazi_score, relation_score, astrology_score,
    )
    text, evidence = _compose_area_output(
        "人际", score, day_gan, day_zhi, notes, breakdown,
    )
    return {
        "score": score,
        "text": text,
        "signals": list(dict.fromkeys(notes)),
        "evidence": evidence,
        "score_breakdown": breakdown,
    }


def _analyze_wealth(day_gan: str, day_zhi: str, birth_day_gan: str,
                    relations: list[dict], astrology: dict,
                    balance: dict) -> dict:
    """Wealth / finance analysis."""
    bazi_score = _balance_delta(day_gan, day_zhi, balance) * 0.5
    relation_score = 0.0
    notes: list[str] = []
    day_tg = _ten_god(birth_day_gan, day_gan)

    # 财星 signals
    if day_tg in ("正财", "偏财"):
        if day_tg == "正财":
            notes.append("今天更适合处理预算、报销、报价或稳健的理财安排")
        else:
            notes.append("今天对资源和钱的敏感度较高，可能出现临时机会，也容易有计划外支出")
        bazi_score += 0.5

    # 食伤生财
    if day_tg in ("食神", "伤官"):
        notes.append("创意思路清晰，可能带来新的收入思路或副业灵感")
        bazi_score += 0.3

    if not notes:
        notes.append("没有突出的财星或财务冲动信号，重点仍在日常收支管理")

    # 比劫夺财 (day branch has 比劫 hidden, and day is 财星)
    if day_tg in ("正财", "偏财"):
        if _has_relation(relations, "冲"):
            notes.append("财务方面可能有意外支出，建议今天不做大额决策")
            relation_score -= 0.4

    # Astrology
    astrology_score = _astrology_delta(astrology, "财运")
    score, breakdown = _score_components(
        "财运", bazi_score, relation_score, astrology_score,
    )
    text, evidence = _compose_area_output(
        "财运", score, day_gan, day_zhi, notes, breakdown,
    )
    return {
        "score": score,
        "text": text,
        "signals": list(dict.fromkeys(notes)),
        "evidence": evidence,
        "score_breakdown": breakdown,
    }


def _analyze_marriage(day_gan: str, day_zhi: str, birth_day_gan: str,
                      relations: list[dict], astrology: dict,
                      balance: dict, gender: str) -> dict:
    """Relationship analysis with gender-specific traditional spouse stars."""
    bazi_score = _balance_delta(day_gan, day_zhi, balance) * 0.3
    relation_score = 0.0
    notes: list[str] = []
    day_tg = _ten_god(birth_day_gan, day_gan)

    # 日支 relationship (spouse palace)
    day_rel = _pillar_relation(relations, "day")
    if "冲" in day_rel:
        notes.append("今天和伴侣可能有些意见不合，多听少说，别让小事升级")
        relation_score -= 0.5
    if "合" in day_rel:
        notes.append("和伴侣默契度不错，适合安排家庭时间，聊聊孩子的事")
        relation_score += 0.4
    if "刑" in day_rel:
        notes.append("和伴侣沟通时注意语气，避免翻旧账")
        relation_score -= 0.3
    if "害" in day_rel:
        relation_score -= 0.2
    if "半合" in day_rel:
        notes.append("和伴侣之间有自然的默契感，适合一起做点轻松的事")
        relation_score += 0.2

    # Traditional spouse-star mapping: 财星 for men, 官杀 for women.
    if gender == "male" and day_tg in ("正财", "偏财"):
        if day_tg == "正财":
            notes.append("今天适合认真经营重要关系，回应会比试探更有效")
            bazi_score += 0.3
        else:
            notes.append("今天关系中的新鲜感较强，注意把握分寸与边界")
            bazi_score += 0.15
    elif gender == "female" and day_tg in ("正官", "七杀"):
        if day_tg == "正官":
            notes.append("和伴侣的关系今天比较正式，适合一起规划家庭事务")
            bazi_score += 0.3
        else:
            notes.append("情感上可能有些紧绷，给自己和对方一些空间")
            bazi_score -= 0.2

    if not notes:
        notes.append("夫妻宫没有明显的冲合刑害信号，关系更受日常相处节奏影响")

    # Astrology
    astrology_score = _astrology_delta(astrology, "情感")
    score, breakdown = _score_components(
        "情感", bazi_score, relation_score, astrology_score,
    )
    text, evidence = _compose_area_output(
        "情感", score, day_gan, day_zhi, notes, breakdown,
    )
    return {
        "score": score,
        "text": text,
        "signals": list(dict.fromkeys(notes)),
        "evidence": evidence,
        "score_breakdown": breakdown,
    }


def _analyze_mood(day_gan: str, day_zhi: str, birth_day_gan: str,
                  relations: list[dict], astrology: dict,
                  balance: dict) -> dict:
    """Mood / emotional state analysis."""
    bazi_score = _balance_delta(day_gan, day_zhi, balance) * 0.7
    relation_score = 0.0
    notes: list[str] = []
    day_tg = _ten_god(birth_day_gan, day_gan)

    # 冲刑 → mood disturbance
    day_rel = _pillar_relation(relations, "day")
    if "冲" in day_rel:
        notes.append("今天情绪可能有些波动，遇到事先缓一缓再回应")
        relation_score -= 0.4
    if "刑" in day_rel:
        notes.append("内心可能有些纠结，别钻牛角尖，做点轻松的事调节一下")
        relation_score -= 0.3
    if "合" in day_rel:
        notes.append("情绪比较放松，适合做自己喜欢的事")
        relation_score += 0.3
    if "半合" in day_rel:
        notes.append("情绪比较安定，适合处理需要耐心的事")
        relation_score += 0.2

    # 十神 mood tones
    if day_tg in ("食神",):
        notes.append("心情不错，适合享受美食或做点有创意的事")
        bazi_score += 0.3
    if day_tg in ("七杀",):
        notes.append("可能感觉有些焦虑或压力，但这是正常的，不必过度解读")
        bazi_score -= 0.3

    # Astrology — moon is primary mood indicator
    astrology_score = _astrology_delta(astrology, "情绪")
    moon_aspects = [a for a in astrology.get("aspects", [])
                    if a["transit"] == "月亮"]
    if any(a["aspect"] == "对冲" for a in moon_aspects):
        notes.append("情绪上可能有些沉重感，适合独处或安静做事")
    if any(a["aspect"] == "六合" for a in moon_aspects):
        notes.append("心情比较轻松，适合和朋友聊聊天")
    if any(a["aspect"] == "刑相" for a in moon_aspects):
        notes.append("内心可能有些矛盾，别急着做决定")

    if not notes:
        notes.append("日支关系与月亮相位没有形成单一强信号，情绪以日常波动为主")

    score, breakdown = _score_components(
        "情绪", bazi_score, relation_score, astrology_score,
    )
    has_moon_tension = any(
        a["transit"] == "月亮" and a["aspect"] in {"对冲", "刑相"}
        for a in astrology.get("aspects", [])
    )
    has_moon_support = any(
        a["transit"] == "月亮" and a["aspect"] in {"六合", "拱相"}
        for a in astrology.get("aspects", [])
    )
    text, evidence = _compose_area_output(
        "情绪", score, day_gan, day_zhi, notes, breakdown,
    )
    return {
        "score": score,
        "text": text,
        "signals": list(dict.fromkeys(notes)),
        "evidence": evidence,
        "score_breakdown": breakdown,
    }


def _analyze_health(day_gan: str, day_zhi: str, birth_day_gan: str,
                    relations: list[dict], astrology: dict,
                    balance: dict) -> dict:
    """Health / body analysis."""
    notes: list[str] = []
    bazi_score = _balance_delta(day_gan, day_zhi, balance)
    if bazi_score > 0:
        notes.append("当日五行对命局有补益，精力恢复相对顺畅")
    elif bazi_score < 0:
        notes.append("当日五行消耗感偏强，注意给身体留出恢复时间")

    if not notes:
        notes.append("当日五行没有明显偏向，身体状态更取决于作息与消耗管理")

    relation_score = 0.0
    for item in relations:
        rels = item["relations"]
        if "合" in rels:
            relation_score += 0.12
        if "半合" in rels:
            relation_score += 0.08
        if "冲" in rels:
            relation_score -= 0.18
        if "刑" in rels:
            relation_score -= 0.14
        if "害" in rels:
            relation_score -= 0.10

    astrology_score = _astrology_delta(astrology, "健康")
    score, breakdown = _score_components(
        "健康", bazi_score, relation_score, astrology_score,
    )
    text, evidence = _compose_area_output(
        "健康", score, day_gan, day_zhi, notes, breakdown,
    )
    return {
        "score": score,
        "text": text,
        "signals": list(dict.fromkeys(notes)),
        "evidence": evidence,
        "score_breakdown": breakdown,
    }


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


def _overall_summary(areas: dict[str, Any], overall_score: float) -> str:
    strong = [name for name, area in areas.items() if area["score"] >= 3.5]
    weak = [name for name, area in areas.items() if area["score"] <= 2.5]
    if strong and weak:
        return f"今天{strong[0]}有助力，但{weak[0]}需要收一收，先把资源放在最重要的一件事上。"
    if strong:
        return f"今天{strong[0]}最有展开空间，整体适合顺势推进，同时给其他事项留出余地。"
    if weak:
        return f"今天{weak[0]}的阻力更集中，整体宜放慢节奏，先稳住状态再处理外部变化。"
    if overall_score >= 3.5:
        return "今天六个维度没有明显短板，保持稳定节奏就能逐步累积进展。"
    return "今天六个维度都在中性区间，结果更取决于节奏、边界和临场取舍。"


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
    pillars = [birth_ec.getYear(), birth_ec.getMonth(),
               birth_ec.getDay(), birth_ec.getTime()]
    birth_branches = [p[1] for p in pillars]
    relations = _pillar_relations(birth_branches, day_zhi)
    balance = _chart_balance(pillars, birth_day_gan)
    gender = profile.get("gender")
    if gender not in {"male", "female"}:
        raise ValueError("gender must be male or female")

    astro = _astrology_result(profile, target)

    areas = {
        "工作": _analyze_work(day_gan, day_zhi, birth_day_gan,
                             relations, astro, balance),
        "人际": _analyze_social(day_gan, day_zhi, birth_day_gan,
                               relations, astro, balance),
        "财运": _analyze_wealth(day_gan, day_zhi, birth_day_gan,
                               relations, astro, balance),
        "情感": _analyze_marriage(day_gan, day_zhi, birth_day_gan,
                                 relations, astro, balance, gender),
        "情绪": _analyze_mood(day_gan, day_zhi, birth_day_gan,
                             relations, astro, balance),
        "健康": _analyze_health(day_gan, day_zhi, birth_day_gan,
                               relations, astro, balance),
    }

    area_mean = sum(a["score"] for a in areas.values()) / len(areas)
    strong_count = sum(a["score"] >= 3.5 for a in areas.values())
    weak_count = sum(a["score"] <= 2.5 for a in areas.values())
    breadth = _round_to(_cap(0.12 * (strong_count - weak_count), 0.4), 2)
    overall_evidence = area_mean + breadth
    overall, overall_percentile = _reference_calibration(
        overall_evidence,
        REFERENCE_CALIBRATION["overall"],
    )
    yi, ji = _synthesize_dos_donts(areas)
    overall_summary = _overall_summary(areas, overall)

    return {
        "date": target.isoformat(),
        "weekday": WEEKDAYS[target.weekday()],
        "overall_score": overall,
        "overall_summary": overall_summary,
        "scoring_model": {
            "version": REFERENCE_CALIBRATION["version"],
            "method": REFERENCE_CALIBRATION["method"],
            "reference_basis": "fixed_structural_cohort",
            "uses_personal_history": False,
            "reference_cohort": REFERENCE_CALIBRATION["reference_cohort"],
        },
        "areas": areas,
        "yi": yi,
        "ji": ji,
        # Technical details preserved for audit / debugging
        "debug": {
            "birth_pillars": pillars,
            "day_gan_zhi": day_lunar.getDayInGanZhiExact2(),
            "day_ten_god": _ten_god(birth_day_gan, day_gan),
            "day_relations": relations,
            "chart_balance": balance,
            "overall_breakdown": {
                "area_mean": _round_to(area_mean, 2),
                "breadth_adjustment": breadth,
                "strong_areas": strong_count,
                "weak_areas": weak_count,
                "evidence_score": _round_to(overall_evidence, 4),
                "reference_percentile": overall_percentile,
                "reference_adjustment": _round_to(
                    overall - overall_evidence, 2,
                ),
                "calibration_version": REFERENCE_CALIBRATION["version"],
            },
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
    if result.get("overall_summary"):
        lines.append(result["overall_summary"])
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
