import json
import time

from flask import request, g, current_app, make_response

from middleware.auth import require_admin
from utils.lock import RedisLock
from extensions import redis_client


_IMPORT_RESULT_CACHE = {}
_IMPORT_RESULT_TTL_SECONDS = 3600


def _import_result_cache_key(tenant_id: int, idempotency_key: str) -> str:
    return f"knowledge_import:result:{tenant_id}:{idempotency_key}"


def _get_cached_import_result(tenant_id: int, idempotency_key: str):
    if not idempotency_key:
        return None

    cache_key = _import_result_cache_key(tenant_id, idempotency_key)
    now = int(time.time())

    local_hit = _IMPORT_RESULT_CACHE.get(cache_key)
    if local_hit and local_hit.get("expires_at", 0) > now:
        return local_hit.get("data")

    try:
        if redis_client:
            cached = redis_client.get(cache_key)
            if cached:
                return json.loads(cached)
    except Exception:
        pass

    return None


def _set_cached_import_result(tenant_id: int, idempotency_key: str, data: dict):
    if not idempotency_key:
        return

    cache_key = _import_result_cache_key(tenant_id, idempotency_key)
    expires_at = int(time.time()) + _IMPORT_RESULT_TTL_SECONDS
    _IMPORT_RESULT_CACHE[cache_key] = {
        "data": data,
        "expires_at": expires_at,
    }

    try:
        if redis_client:
            redis_client.setex(cache_key, _IMPORT_RESULT_TTL_SECONDS, json.dumps(data, ensure_ascii=False))
    except Exception:
        pass


def register_knowledge_import_routes(bp, knowledge_service, success, error):
    @bp.route("/import", methods=["POST"])
    @require_admin
    def import_knowledge():
        """批量导入知识条目，支持 Excel 和 TXT 格式。"""
        try:
            from utils.excel_parser import ExcelParser
            from utils.txt_parser import TxtParser

            if "file" not in request.files:
                return error("请上传文件", 400)

            file = request.files["file"]
            if file.filename == "":
                return error("请选择文件", 400)

            tenant_id = request.form.get("tenant_id", type=int)
            if not tenant_id:
                return error("tenant_id is required", 400)

            file_content = file.read()
            filename = file.filename.lower()

            items = []
            if filename.endswith((".xlsx", ".xls", ".csv")):
                items = ExcelParser.parse_excel(file_content, filename)
            elif filename.endswith(".txt"):
                try:
                    text_content = file_content.decode("utf-8")
                except UnicodeDecodeError:
                    text_content = file_content.decode("gbk", errors="ignore")
                items = TxtParser.parse_txt(text_content)
            else:
                return error("不支持的文件格式，请上传 Excel 或 TXT 文件", 400)

            if not items:
                return error("文件中没有有效的知识条目", 400)

            for item in items:
                item["tenant_id"] = tenant_id

            idempotency_key = (
                request.headers.get("X-Idempotency-Key")
                or request.form.get("idempotency_key")
                or ""
            ).strip()

            cached_result = _get_cached_import_result(tenant_id, idempotency_key)
            if cached_result is not None:
                return success(cached_result)

            def _execute_import():
                result = knowledge_service.batch_create_knowledge(
                    items=items,
                    created_by=g.admin_id,
                )

                payload = {
                    "success_count": result["success"],
                    "fail_count": result["fail"],
                    "skipped_count": result.get("skipped", 0),
                    "fail_details": result["fail_details"],
                    "skip_details": result.get("skip_details", []),
                }
                _set_cached_import_result(tenant_id, idempotency_key, payload)
                return success(payload)

            if idempotency_key:
                lock_key = f"knowledge_import:{tenant_id}:{idempotency_key}"
                with RedisLock(lock_key, timeout=30, blocking=False) as lock:
                    if not lock:
                        return error("import_in_progress", 409)

                    cached_result = _get_cached_import_result(tenant_id, idempotency_key)
                    if cached_result is not None:
                        return success(cached_result)

                    return _execute_import()

            return _execute_import()

        except ImportError as e:
            current_app.logger.error(f"导入工具类失败: {str(e)}")
            return error("请先安装 pandas: pip install pandas openpyxl xlrd", 500)
        except Exception as e:
            current_app.logger.error(f"批量导入失败: {str(e)}", exc_info=True)
            return error("import_failed", 500)

    @bp.route("/import/template", methods=["GET"])
    @require_admin
    def download_template():
        """下载导入模板，支持 Excel 和 TXT 格式。"""
        try:
            from utils.excel_parser import ExcelParser
            from utils.txt_parser import TxtParser

            file_format = request.args.get("format", "excel")

            if file_format == "excel":
                content = ExcelParser.generate_template()
                filename = "knowledge_import_template.xlsx"
                mimetype = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            else:
                content = TxtParser.generate_template().encode("utf-8")
                filename = "knowledge_import_template.txt"
                mimetype = "text/plain"

            response = make_response(content)
            response.headers["Content-Type"] = mimetype
            response.headers["Content-Disposition"] = f"attachment; filename={filename}"

            return response

        except ImportError as e:
            current_app.logger.error(f"导入工具类失败: {str(e)}")
            return error("请先安装 pandas: pip install pandas openpyxl xlrd", 500)
        except Exception as e:
            current_app.logger.error(f"下载模板失败: {str(e)}")
            return error("download_template_failed", 500)
