#!/usr/bin/env python

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

import openpyxl

from app import create_app
from services.knowledge_service import KnowledgeService


DEFAULT_EXCEL_PATH = Path('/Users/parker/ai_chat/AI客服0326.xlsx')

SHEET_CONFIG = {
    '问题库': {'category': 'sheet_question_bank', 'question_col': '问题标准问法', 'similar_col': '相似问法\n(逗号隔开）'},
    'FAQ问答-0': {'category': 'faq', 'question_col': '问题标准问法', 'similar_col': '相似问法'},
    'API类型-1': {'category': 'api_query', 'question_col': '问题标准问法', 'similar_col': '相似问法'},
    '工单类型-2': {'category': 'ticket', 'question_col': '问题标准问法', 'similar_col': '相似问法'},
    '人工类型-4': {'category': 'manual_service', 'question_col': '问题标准问法', 'similar_col': '相似问法'},
}

SKIP_SHEETS = {'Sheet2', '客服渠道', '工单查询类型-3'}


def _normalize_text(value: Any) -> str:
    if value is None:
        return ''
    return str(value).strip()


def _is_meaningful_label(value: str) -> bool:
    normalized = _normalize_text(value)
    if not normalized:
        return False
    return not normalized.isdigit()


def _normalize_keywords(raw: str, platforms: str = '', question_type: str = '') -> str:
    tokens = []
    seen = set()

    def add_many(parts: list[str]):
        for item in parts:
            token = _normalize_text(item)
            if not token:
                continue
            token = token.replace('；', ',').replace(';', ',')
            for piece in token.replace('\n', ',').replace(' ', ',').split(','):
                cleaned = _normalize_text(piece)
                if not cleaned or cleaned in seen:
                    continue
                seen.add(cleaned)
                tokens.append(cleaned)

    extra_type = question_type if _is_meaningful_label(question_type) else ''
    add_many([raw, platforms, extra_type])
    return ','.join(tokens)


def _build_content(question: str, similar: str, platforms: str, sheet_name: str, query_steps: str = '') -> str:
    lines = [question]

    similar = _normalize_text(similar)
    if similar:
        lines.append(f'相似问法: {similar}')

    platforms = _normalize_text(platforms)
    if platforms:
        lines.append(f'适用平台: {platforms}')

    if sheet_name == '问题库' and _normalize_text(query_steps):
        lines.append(f'查询步骤: {_normalize_text(query_steps)}')

    return '\n'.join(lines)


def _row_to_item(sheet_name: str, headers: list[str], row: tuple[Any, ...], tenant_id: int) -> dict[str, Any] | None:
    row_map = {
        headers[index]: row[index]
        for index in range(min(len(headers), len(row)))
    }

    question = _normalize_text(row_map.get('问题标准问法'))
    if not question:
        question = _normalize_text(row_map.get('问题问法'))

    response = _normalize_text(row_map.get('回复内容'))
    if not response or response == '-':
        return None

    similar = _normalize_text(row_map.get('相似问法')) or _normalize_text(row_map.get('相似问法\n(逗号隔开）'))
    keywords = _normalize_text(row_map.get('关键词')) or _normalize_text(row_map.get('关键词\n（空格隔开）'))
    platforms = _normalize_text(row_map.get('适用平台系列')) or _normalize_text(row_map.get('适用平台系列\n（逗号隔开,全选all）'))
    question_type = _normalize_text(row_map.get('类型'))
    query_steps = _normalize_text(row_map.get('查询步骤'))

    if not question:
        return None

    config = SHEET_CONFIG[sheet_name]
    category = config['category']
    if _is_meaningful_label(question_type):
        category = f'{category}:{question_type}'

    return {
        'tenant_id': tenant_id,
        'category': category,
        'title': question,
        'content': _build_content(question, similar, platforms, sheet_name, query_steps),
        'response': response,
        'keywords': _normalize_keywords(keywords, platforms, question_type),
        'is_active': False,
    }


def load_excel_items(excel_path: Path, tenant_id: int) -> tuple[list[dict[str, Any]], dict[str, int]]:
    workbook = openpyxl.load_workbook(excel_path, read_only=True, data_only=True)
    items: list[dict[str, Any]] = []
    stats: dict[str, int] = {}

    for sheet_name in workbook.sheetnames:
        if sheet_name in SKIP_SHEETS or sheet_name not in SHEET_CONFIG:
            continue

        sheet = workbook[sheet_name]
        header_row = next(sheet.iter_rows(min_row=1, max_row=1, values_only=True), None)
        if not header_row:
            continue
        headers = [_normalize_text(cell) for cell in header_row]

        sheet_count = 0
        for row in sheet.iter_rows(min_row=2, values_only=True):
            item = _row_to_item(sheet_name, headers, row, tenant_id)
            if not item:
                continue
            items.append(item)
            sheet_count += 1

        stats[sheet_name] = sheet_count

    return items, stats


def import_knowledge_from_excel(excel_path: Path, tenant_id: int, created_by: int, dry_run: bool = False):
    app = create_app()

    with app.app_context():
        items, stats = load_excel_items(excel_path, tenant_id)
        print(f'Excel: {excel_path}')
        print(f'Tenant ID: {tenant_id}')
        print(f'Created By: {created_by}')
        print('Sheet stats:')
        for sheet_name, count in stats.items():
            print(f'  - {sheet_name}: {count}')
        print(f'Total valid items: {len(items)}')

        if dry_run:
            print('Dry run only, no data written.')
            return

        service = KnowledgeService()
        result = service.batch_create_knowledge(items, created_by=created_by)

        print('Import result:')
        print(f"  success={result.get('success', 0)}")
        print(f"  skipped={result.get('skipped', 0)}")
        print(f"  fail={result.get('fail', 0)}")

        fail_details = result.get('fail_details') or []
        skip_details = result.get('skip_details') or []
        if fail_details:
            print('Fail details:')
            for line in fail_details:
                print(f'  * {line}')
        if skip_details:
            print('Skip details:')
            for line in skip_details[:10]:
                print(f'  * {line}')


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description='Import Excel knowledge into knowledge_base.')
    parser.add_argument('--excel', default=str(DEFAULT_EXCEL_PATH), help='Excel file path')
    parser.add_argument('--tenant-id', type=int, required=True, help='Target tenant id')
    parser.add_argument('--created-by', type=int, default=1, help='Admin id used as created_by')
    parser.add_argument('--dry-run', action='store_true', help='Parse only, do not write DB')
    return parser.parse_args()


if __name__ == '__main__':
    args = parse_args()
    import_knowledge_from_excel(
        excel_path=Path(args.excel),
        tenant_id=args.tenant_id,
        created_by=args.created_by,
        dry_run=args.dry_run,
    )