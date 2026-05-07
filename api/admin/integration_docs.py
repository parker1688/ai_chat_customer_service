from datetime import datetime
from pathlib import Path

from flask import Blueprint, jsonify, g

from middleware.auth import require_admin_or_tenant


bp = Blueprint("admin_integration_docs", __name__, url_prefix="/api/admin/integration-docs")


README_PATH = Path(__file__).resolve().parents[2] / "README.md"
DOC_TITLE = "租户对接 API 文档（完整联调版）"
DOC_HEADING = f"## {DOC_TITLE}"


def _extract_doc_section(content: str) -> str:
    lines = content.splitlines()
    start = -1

    for idx, line in enumerate(lines):
        if line.strip() == DOC_HEADING:
            start = idx
            break

    if start < 0:
        return ""

    end = len(lines)
    for idx in range(start + 1, len(lines)):
        if lines[idx].startswith("## "):
            end = idx
            break

    return "\n".join(lines[start:end]).strip()


@bp.route("/tenant", methods=["GET"])
@require_admin_or_tenant
def get_tenant_integration_doc():
    try:
        markdown = README_PATH.read_text(encoding="utf-8")
        section = _extract_doc_section(markdown)

        if not section:
            return jsonify({
                "code": 404,
                "message": "integration_doc_not_found"
            }), 404

        modified_at = datetime.fromtimestamp(README_PATH.stat().st_mtime).isoformat()

        return jsonify({
            "code": 0,
            "message": "success",
            "data": {
                "title": DOC_TITLE,
                "format": "markdown",
                "content": section,
                "updated_at": modified_at,
                "viewer_type": getattr(g, "user_type", "unknown")
            }
        })
    except FileNotFoundError:
        return jsonify({
            "code": 404,
            "message": "readme_not_found"
        }), 404
    except Exception:
        return jsonify({
            "code": 500,
            "message": "get_integration_doc_failed"
        }), 500
