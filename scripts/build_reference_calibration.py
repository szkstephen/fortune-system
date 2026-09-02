#!/usr/bin/env python3
"""Rebuild the global V3 scoring anchors from a synthetic reference cohort."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import fortune  # noqa: E402


PERCENTILES = [0.0, 0.01, 0.1, 0.5, 0.9, 0.99, 1.0]
TARGET_SCORES = [1.0, 1.0, 2.0, 3.0, 4.0, 5.0, 5.0]
AREA_NAMES = ("工作", "人际", "财运", "情感", "情绪", "健康")


def _profiles() -> list[dict[str, Any]]:
    profiles: list[dict[str, Any]] = []
    for index in range(120):
        year = 1940 + (index * 17) % 60
        month = 1 + (index * 7) % 12
        day = 4 + (index * 11) % 24
        hour = 1 + 2 * ((index * 5) % 12)
        for gender in ("male", "female"):
            profiles.append({
                "birth_local": f"{year:04d}-{month:02d}-{day:02d}T{hour:02d}:00:00",
                "birth_timezone": "Asia/Shanghai",
                "gender": gender,
            })
    return profiles


def _target_dates() -> list[date]:
    targets: list[date] = []
    for year in range(2000, 2030):
        for quarter, month in enumerate((2, 5, 8, 11)):
            offset = (year - 2000) * 4 + quarter
            targets.append(date(year, month, 4 + (offset * 7) % 24))
    return targets


def _quantile(values: list[float], percentile: float) -> float:
    ordered = sorted(values)
    position = (len(ordered) - 1) * percentile
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    fraction = position - lower
    value = ordered[lower] + fraction * (ordered[upper] - ordered[lower])
    return fortune._round_to(value, 4)


def _map_reference(
    evidence_score: float,
    evidence_anchors: list[float],
) -> float:
    if evidence_score <= evidence_anchors[0]:
        return TARGET_SCORES[0]
    if evidence_score >= evidence_anchors[-1]:
        return TARGET_SCORES[-1]
    for index in range(len(evidence_anchors) - 1):
        lower = evidence_anchors[index]
        upper = evidence_anchors[index + 1]
        if evidence_score > upper:
            continue
        fraction = (evidence_score - lower) / (upper - lower)
        target = TARGET_SCORES[index] + fraction * (
            TARGET_SCORES[index + 1] - TARGET_SCORES[index]
        )
        return fortune._clamp(target)
    raise ValueError("evidence score fell outside calibration anchors")


def build() -> dict[str, Any]:
    area_evidence = {name: [] for name in AREA_NAMES}
    observations: list[dict[str, float]] = []
    for profile in _profiles():
        for target in _target_dates():
            result = fortune._full_analysis(profile, target)
            record = {
                name: result["areas"][name]["score_breakdown"]["evidence_score"]
                for name in AREA_NAMES
            }
            observations.append(record)
            for name, evidence_score in record.items():
                area_evidence[name].append(evidence_score)

    area_anchors = {
        name: [_quantile(values, percentile) for percentile in PERCENTILES]
        for name, values in area_evidence.items()
    }
    overall_evidence: list[float] = []
    for record in observations:
        scores = [
            _map_reference(record[name], area_anchors[name])
            for name in AREA_NAMES
        ]
        area_mean = sum(scores) / len(scores)
        strong_count = sum(score >= 3.5 for score in scores)
        weak_count = sum(score <= 2.5 for score in scores)
        breadth = fortune._cap(0.12 * (strong_count - weak_count), 0.4)
        overall_evidence.append(area_mean + breadth)

    return {
        "version": "v3-reference-2026-08",
        "method": "piecewise_linear_percentile",
        "percentiles": PERCENTILES,
        "target_scores": TARGET_SCORES,
        "reference_cohort": {
            "profile_count": len(_profiles()),
            "target_date_count": len(_target_dates()),
            "observation_count": len(observations),
            "birth_year_range": [1940, 1999],
            "target_year_range": [2000, 2029],
            "genders": ["male", "female"],
            "real_user_data": False,
            "description": (
                "Deterministic structural cohort spanning a 60-year birth cycle, "
                "12 months, 12 traditional double-hours, both genders, and 30 "
                "target years."
            ),
        },
        "areas": area_anchors,
        "overall": [
            _quantile(overall_evidence, percentile)
            for percentile in PERCENTILES
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "fortune_calibration.json",
    )
    args = parser.parse_args()
    args.output.write_text(
        json.dumps(build(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
