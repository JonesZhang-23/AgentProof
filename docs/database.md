# 数据库与数据字典

UTC 时间以无时区 datetime 存储，出站序列化补 Z。Alembic 维护 schema。事件序号在 Trace 内唯一。

```mermaid
erDiagram
    projects
    users
    projects ||--o{ agents : "project_id"
    projects ||--o{ api_keys : "project_id"
    projects ||--o{ audit_sessions : "project_id"
    projects ||--o{ operation_logs : "project_id"
    projects ||--o{ policies : "project_id"
    projects ||--o{ project_members : "project_id"
    users ||--o{ project_members : "user_id"
    users ||--o{ sessions : "user_id"
    projects ||--o{ audit_messages : "project_id"
    audit_sessions ||--o{ audit_messages : "session_id"
    projects ||--o{ audit_reports : "project_id"
    audit_sessions ||--o{ audit_reports : "session_id"
    agents ||--o{ traces : "agent_id"
    projects ||--o{ traces : "project_id"
    projects ||--o{ anomalies : "project_id"
    traces ||--o{ anomalies : "trace_id"
    projects ||--o{ approval_requests : "project_id"
    traces ||--o{ approval_requests : "trace_id"
    traces ||--o{ commitment_batches : "trace_id"
    projects ||--o{ commitment_batches : "project_id"
    traces ||--o{ execution_events : "trace_id"
    projects ||--o{ execution_events : "project_id"
    traces ||--o{ outbox_events : "trace_id"
    projects ||--o{ outbox_events : "project_id"
    projects ||--o{ spans : "project_id"
    traces ||--o{ spans : "trace_id"
    traces ||--o{ verification_records : "trace_id"
    projects ||--o{ verification_records : "project_id"
    projects ||--o{ blockchain_transactions : "project_id"
    commitment_batches ||--o{ blockchain_transactions : "batch_id"
    traces ||--o{ commitment_items : "trace_id"
    projects ||--o{ commitment_items : "project_id"
    commitment_batches ||--o{ commitment_items : "batch_id"
    projects ||--o{ token_usage : "project_id"
    traces ||--o{ token_usage : "trace_id"
    execution_events ||--o{ token_usage : "event_id"
    projects ||--o{ merkle_proofs : "project_id"
    commitment_items ||--o{ merkle_proofs : "item_id"
```

## projects

| 列 | 类型 | 可空 |
|---|---|---|
| name | VARCHAR(128) | 否 |
| description | TEXT | 否 |
| archived | BOOLEAN | 否 |
| next_batch | INTEGER | 否 |
| id | VARCHAR(36) | 否 |
| created_at | DATETIME | 否 |

索引覆盖 created_at。

## users

| 列 | 类型 | 可空 |
|---|---|---|
| email | VARCHAR(254) | 否 |
| password_hash | VARCHAR(255) | 否 |
| id | VARCHAR(36) | 否 |
| created_at | DATETIME | 否 |

索引覆盖 created_at。

## agents

| 列 | 类型 | 可空 |
|---|---|---|
| name | VARCHAR(128) | 否 |
| project_id | VARCHAR(36) | 否 |
| id | VARCHAR(36) | 否 |
| created_at | DATETIME | 否 |

索引覆盖 created_at、project_id。

## api_keys

| 列 | 类型 | 可空 |
|---|---|---|
| name | VARCHAR(128) | 否 |
| digest | VARCHAR(128) | 否 |
| prefix | VARCHAR(128) | 否 |
| scopes | JSON | 否 |
| revoked | BOOLEAN | 否 |
| project_id | VARCHAR(36) | 否 |
| id | VARCHAR(36) | 否 |
| created_at | DATETIME | 否 |

索引覆盖 created_at、project_id。

## audit_sessions

| 列 | 类型 | 可空 |
|---|---|---|
| actor | VARCHAR(128) | 否 |
| project_id | VARCHAR(36) | 否 |
| id | VARCHAR(36) | 否 |
| created_at | DATETIME | 否 |

索引覆盖 created_at、project_id。

## operation_logs

| 列 | 类型 | 可空 |
|---|---|---|
| project_id | VARCHAR(36) | 是 |
| actor | VARCHAR(128) | 否 |
| action | VARCHAR(128) | 否 |
| subject | VARCHAR(128) | 否 |
| id | VARCHAR(36) | 否 |
| created_at | DATETIME | 否 |

索引覆盖 created_at、project_id。

## policies

| 列 | 类型 | 可空 |
|---|---|---|
| name | VARCHAR(128) | 否 |
| tool | VARCHAR(128) | 否 |
| condition | JSON | 否 |
| action | VARCHAR(128) | 否 |
| enabled | BOOLEAN | 否 |
| project_id | VARCHAR(36) | 否 |
| id | VARCHAR(36) | 否 |
| created_at | DATETIME | 否 |

索引覆盖 created_at、project_id。

## project_members

| 列 | 类型 | 可空 |
|---|---|---|
| user_id | VARCHAR(36) | 否 |
| role | VARCHAR(128) | 否 |
| project_id | VARCHAR(36) | 否 |
| id | VARCHAR(36) | 否 |
| created_at | DATETIME | 否 |

索引覆盖 created_at、project_id。

## sessions

| 列 | 类型 | 可空 |
|---|---|---|
| user_id | VARCHAR(36) | 否 |
| refresh | VARCHAR(128) | 否 |
| active | BOOLEAN | 否 |
| id | VARCHAR(36) | 否 |
| created_at | DATETIME | 否 |

索引覆盖 created_at。

## audit_messages

| 列 | 类型 | 可空 |
|---|---|---|
| session_id | VARCHAR(36) | 否 |
| role | VARCHAR(128) | 否 |
| content | TEXT | 否 |
| project_id | VARCHAR(36) | 否 |
| id | VARCHAR(36) | 否 |
| created_at | DATETIME | 否 |

索引覆盖 created_at、project_id。

## audit_reports

| 列 | 类型 | 可空 |
|---|---|---|
| session_id | VARCHAR(36) | 否 |
| summary | TEXT | 否 |
| steps | JSON | 否 |
| evidence | JSON | 否 |
| details | JSON | 否 |
| project_id | VARCHAR(36) | 否 |
| id | VARCHAR(36) | 否 |
| created_at | DATETIME | 否 |

索引覆盖 created_at、project_id。

## traces

| 列 | 类型 | 可空 |
|---|---|---|
| name | VARCHAR(128) | 否 |
| agent_id | VARCHAR(36) | 是 |
| status | VARCHAR(128) | 否 |
| event_count | INTEGER | 否 |
| latency_ms | INTEGER | 否 |
| tokens | INTEGER | 否 |
| cost | NUMERIC(18, 8) | 否 |
| sealed | BOOLEAN | 否 |
| project_id | VARCHAR(36) | 否 |
| id | VARCHAR(36) | 否 |
| created_at | DATETIME | 否 |

索引覆盖 created_at、project_id、project_id+status+created_at。

## anomalies

| 列 | 类型 | 可空 |
|---|---|---|
| kind | VARCHAR(128) | 否 |
| severity | VARCHAR(128) | 否 |
| event_id | VARCHAR(128) | 否 |
| evidence | TEXT | 否 |
| suggestion | TEXT | 否 |
| status | VARCHAR(128) | 否 |
| trace_id | VARCHAR(36) | 否 |
| project_id | VARCHAR(36) | 否 |
| id | VARCHAR(36) | 否 |
| created_at | DATETIME | 否 |

索引覆盖 created_at、project_id、trace_id。

## approval_requests

| 列 | 类型 | 可空 |
|---|---|---|
| tool_name | VARCHAR(128) | 否 |
| input | JSON | 否 |
| binding | VARCHAR(128) | 否 |
| actor | VARCHAR(128) | 否 |
| status | VARCHAR(128) | 否 |
| reason | TEXT | 否 |
| expires_at | DATETIME | 否 |
| reviewer | VARCHAR(128) | 是 |
| trace_id | VARCHAR(36) | 否 |
| project_id | VARCHAR(36) | 否 |
| id | VARCHAR(36) | 否 |
| created_at | DATETIME | 否 |

索引覆盖 created_at、project_id、trace_id。

## commitment_batches

| 列 | 类型 | 可空 |
|---|---|---|
| batch | INTEGER | 否 |
| status | VARCHAR(128) | 否 |
| root | VARCHAR(128) | 是 |
| tx_hash | VARCHAR(128) | 是 |
| event_count | INTEGER | 否 |
| bundle | JSON | 是 |
| trace_id | VARCHAR(36) | 否 |
| project_id | VARCHAR(36) | 否 |
| id | VARCHAR(36) | 否 |
| created_at | DATETIME | 否 |

索引覆盖 created_at、project_id、trace_id。

## execution_events

| 列 | 类型 | 可空 |
|---|---|---|
| sequence | INTEGER | 否 |
| event_type | VARCHAR(128) | 否 |
| tool_name | VARCHAR(128) | 是 |
| payload | JSON | 否 |
| trace_id | VARCHAR(36) | 否 |
| project_id | VARCHAR(36) | 否 |
| id | VARCHAR(36) | 否 |
| created_at | DATETIME | 否 |

索引覆盖 created_at、project_id、project_id+tool_name、trace_id。

## outbox_events

| 列 | 类型 | 可空 |
|---|---|---|
| status | VARCHAR(128) | 否 |
| attempts | INTEGER | 否 |
| due | DATETIME | 否 |
| error | VARCHAR(128) | 是 |
| trace_id | VARCHAR(36) | 否 |
| project_id | VARCHAR(36) | 否 |
| id | VARCHAR(36) | 否 |
| created_at | DATETIME | 否 |

索引覆盖 created_at、project_id、status+due、trace_id。

## spans

| 列 | 类型 | 可空 |
|---|---|---|
| span_id | VARCHAR(128) | 否 |
| parent_span_id | VARCHAR(128) | 是 |
| tool_name | VARCHAR(128) | 是 |
| trace_id | VARCHAR(36) | 否 |
| project_id | VARCHAR(36) | 否 |
| id | VARCHAR(36) | 否 |
| created_at | DATETIME | 否 |

索引覆盖 created_at、project_id、trace_id。

## verification_records

| 列 | 类型 | 可空 |
|---|---|---|
| valid | BOOLEAN | 否 |
| issues | JSON | 否 |
| trace_id | VARCHAR(36) | 否 |
| project_id | VARCHAR(36) | 否 |
| id | VARCHAR(36) | 否 |
| created_at | DATETIME | 否 |

索引覆盖 created_at、project_id、trace_id。

## blockchain_transactions

| 列 | 类型 | 可空 |
|---|---|---|
| batch_id | VARCHAR(36) | 否 |
| tx_hash | VARCHAR(128) | 是 |
| status | VARCHAR(128) | 否 |
| project_id | VARCHAR(36) | 否 |
| id | VARCHAR(36) | 否 |
| created_at | DATETIME | 否 |

索引覆盖 batch_id、created_at、project_id。

## commitment_items

| 列 | 类型 | 可空 |
|---|---|---|
| batch_id | VARCHAR(36) | 否 |
| event_id | VARCHAR(128) | 否 |
| sequence | INTEGER | 否 |
| snapshot | JSON | 否 |
| trace_id | VARCHAR(36) | 否 |
| project_id | VARCHAR(36) | 否 |
| id | VARCHAR(36) | 否 |
| created_at | DATETIME | 否 |

索引覆盖 created_at、project_id、trace_id。

## token_usage

| 列 | 类型 | 可空 |
|---|---|---|
| event_id | VARCHAR(36) | 否 |
| tokens | INTEGER | 否 |
| cost | NUMERIC(18, 8) | 否 |
| trace_id | VARCHAR(36) | 否 |
| project_id | VARCHAR(36) | 否 |
| id | VARCHAR(36) | 否 |
| created_at | DATETIME | 否 |

索引覆盖 created_at、project_id、trace_id。

## merkle_proofs

| 列 | 类型 | 可空 |
|---|---|---|
| item_id | VARCHAR(36) | 否 |
| proof | JSON | 否 |
| project_id | VARCHAR(36) | 否 |
| id | VARCHAR(36) | 否 |
| created_at | DATETIME | 否 |

索引覆盖 created_at、project_id。
