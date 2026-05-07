# Optimization Todo List

## P0
- [x] Restrict startup schema patch logic to explicit opt-in mode.
- [x] Unify auth failure responses in middleware to reduce duplication and drift.
- [x] Add readiness endpoint with dependency status checks.
- [x] Add regression tests for startup/readiness/auth behavior.
- [x] Refactor Redis initialization to lazy startup mode (avoid import-time side effects).

## P1
- [x] Split oversized API modules by domain (knowledge, users) into smaller handlers.
- [x] Add API response schema checks for critical endpoints.
- [x] Add idempotency guard for knowledge import flow.

## Follow-up
- [x] Investigate Redis client shutdown warning in test teardown (mitigated by lazy init in websocket/extensions during tests).

## P2
- [x] Add layered rate limiting by tenant and endpoint.
- [x] Add request_id correlation to operation/login logs query outputs.
- [x] Add cache strategy and query budget for heavy stats endpoints.

## Learning Module

### P0
- [x] Fix admin learning trigger-all path to avoid runtime import error.
- [x] Align Conversation -> LearningSample field contract so sample collection uses the real conversation answer/source shape.
- [x] Fix manual and auto apply-to-knowledge-base paths to use the real KnowledgeBase schema.
- [x] Add regression coverage for sample collection compatibility and knowledge-base apply flow.

### P1
- [x] Add task idempotency for Celery retry to avoid duplicated learning rounds.
- [x] Ensure async learning task uses correct model fields (`total_samples`) to avoid runtime attribute errors.
- [x] Add minimum regression tests for trigger-all API and learning task idempotency.
- [x] Align learning status/report payloads with admin dashboard fields to eliminate UI/data contract drift.
- [x] Add learning result effect metrics before/after apply, apply source, rollback signal.

### P2
- [x] Add DB-dialect compatible time bucketing in learning trend analyzer.
- [x] Optimize admin learning status aggregation to avoid N+1 tenant loop queries.
- [x] Align learning model comments/docs with real schema to reduce migration confusion.
- [x] Introduce LLM-assisted candidate optimization behind rule validation for high-confidence intents.
- [x] Add staged auto-apply policy by tenant/category/risk level.

### Upgrade Route
1. P0 运行闭环修复
	- 统一 Conversation、LearningSample、KnowledgeBase 三段字段契约。
	- 先保证采样、优化、人工应用、自动应用四条路径都能稳定执行。
	- 用回归测试覆盖人工应用和自动应用写库场景。
2. P1 指标与产品契约对齐
	- 对齐 `/api/admin/learning/status`、`/report` 与管理台 dashboard 所需字段。
	- 补充 applied/optimized/pending 的真实统计口径和效果追踪字段。
3. P2 受控增强
	- 在规则优化器前后增加更强候选生成与验收机制。
	- 把自动应用改成可配置分层策略，而不是单一阈值放行。
