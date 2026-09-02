#!/usr/bin/env python3
"""Local web interface for the deterministic fortune engine."""

from __future__ import annotations

import os
from datetime import date, datetime
from typing import Any

from flask import Flask, jsonify, render_template, request

import fortune


def _public_result(result: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in result.items() if key != "debug"}


def _parse_date(value: Any, field: str, default: date | None = None) -> date:
    if value in (None, "") and default is not None:
        return default
    if not isinstance(value, str):
        raise ValueError(f"{field} 格式不正确")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{field} 必须是 YYYY-MM-DD") from exc
    if not 1900 <= parsed.year <= 2100:
        raise ValueError(f"{field} 年份需在 1900–2100 之间")
    return parsed


def _custom_profile(payload: dict[str, Any]) -> dict[str, str]:
    birth_date = _parse_date(payload.get("birth_date"), "出生日期")
    birth_time = payload.get("birth_time") or "12:00"
    if not isinstance(birth_time, str):
        raise ValueError("出生时间格式不正确")
    try:
        parsed_time = datetime.strptime(birth_time, "%H:%M").time()
    except ValueError as exc:
        raise ValueError("出生时间必须是 HH:MM") from exc

    gender = payload.get("gender")
    if gender not in {"male", "female"}:
        raise ValueError("请选择性别")

    birth_local = datetime.combine(birth_date, parsed_time).isoformat()
    return {
        "birth_local": birth_local,
        "birth_timezone": "Asia/Shanghai",
        "gender": gender,
        "time_precision": birth_time,
    }


def create_app() -> Flask:
    app = Flask(__name__)
    app.json.ensure_ascii = False
    app.json.sort_keys = False

    @app.after_request
    def privacy_headers(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    @app.get("/")
    def index() -> str:
        return render_template("index.html", today=date.today().isoformat())

    @app.get("/health")
    def health():
        return jsonify({"status": "ok"})

    @app.get("/api/fortune")
    def default_fortune():
        try:
            target = _parse_date(request.args.get("date"), "测算日期", date.today())
            result = fortune.generate(target)
            return jsonify(_public_result(result))
        except (ValueError, FileNotFoundError) as exc:
            return jsonify({"error": str(exc)}), 400

    @app.post("/api/fortune/custom")
    def custom_fortune():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify({"error": "请提供有效的 JSON 请求"}), 400
        try:
            target = _parse_date(payload.get("target_date"), "测算日期", date.today())
            profile = _custom_profile(payload)
            result = fortune._full_analysis(profile, target)
            result["text"] = fortune._render(result)
            return jsonify(_public_result(result))
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

    @app.errorhandler(404)
    def not_found(_error):
        return jsonify({"error": "页面不存在"}), 404

    return app


app = create_app()


if __name__ == "__main__":
    from waitress import serve

    host = os.environ.get("FORTUNE_WEB_HOST", "127.0.0.1")
    port = int(os.environ.get("FORTUNE_WEB_PORT", "8787"))
    serve(app, host=host, port=port, threads=4)
