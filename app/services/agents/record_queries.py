"""Live schema and constrained PostgreSQL execution for the clinician data agent."""

import json
from dataclasses import dataclass
from uuid import UUID

import sqlglot
from sqlalchemy import text
from sqlglot import exp

SCHEMA_SQL = text("""
    SELECT c.table_name, c.column_name, c.data_type,
           obj_description(cl.oid, 'pg_class') AS meaning,
           col_description(cl.oid, a.attnum) AS column_meaning
    FROM information_schema.columns c
    JOIN pg_namespace n ON n.nspname=c.table_schema
    JOIN pg_class cl ON cl.relnamespace=n.oid AND cl.relname=c.table_name
    JOIN pg_attribute a ON a.attrelid=cl.oid AND a.attname=c.column_name AND a.attnum>0
    WHERE c.table_schema='clinical_read'
    ORDER BY c.table_name, c.ordinal_position
""")

# Everything outside the supported SELECT grammar is rejected before execution.
EXPRESSIONS = frozenset(
    """
    Select Union Intersect Except With CTE Subquery Table TableAlias From Identifier Column Star
    Alias Join Where Group Having Order Ordered Limit Offset Distinct Literal Null Boolean
    Paren And Or Not EQ NEQ GT GTE LT LTE Is In Between Like ILike Add Sub Mul Div Mod Neg
    Exists Case If JSONExtract JSONExtractScalar JSONPath JSONPathRoot JSONPathKey JSONPathSubscript
    Window WindowSpec Filter Interval Var DataType DataTypeParam
    Count Sum Avg Min Max Abs Round Coalesce Nullif Cast TryCast Concat Lower Upper Trim
    DateTrunc TimestampTrunc Extract CurrentDate CurrentTimestamp AtTimeZone
    RowNumber Rank DenseRank Lag Lead FirstValue LastValue ArrayAgg
""".split()
)
ANONYMOUS = frozenset({"date_trunc", "date_part", "jsonb_array_length", "jsonb_typeof", "to_char"})
DATA_TYPES = frozenset(
    """
    INT BIGINT SMALLINT FLOAT DOUBLE DECIMAL BOOLEAN TEXT VARCHAR DATE TIMESTAMP TIMESTAMPTZ
    TIMESTAMPNTZ TIME UUID JSON JSONB INTERVAL
""".split()
)


@dataclass(frozen=True)
class RecordScope:
    clinician_id: UUID
    timezone: str
    episode_id: UUID | None = None
    patient_ids: frozenset[str] | None = None


def checked_select(sql: str, tables: set[str]) -> str:
    if len(sql) > 8000:
        raise ValueError("Query is too large")
    statements = sqlglot.parse(sql, read="postgres")
    if len(statements) != 1 or not isinstance(statements[0], (exp.Select, exp.SetOperation)):
        raise ValueError("Provide one PostgreSQL SELECT")
    statement = statements[0]
    aliases = {cte.alias_or_name for cte in statement.find_all(exp.CTE)}
    if aliases & tables:
        raise ValueError("A CTE must not shadow a clinical view")
    for node in statement.walk():
        if isinstance(node, exp.Anonymous):
            if node.name.lower() not in ANONYMOUS:
                raise ValueError("Function not permitted")
        elif type(node).__name__ not in EXPRESSIONS:
            raise ValueError(f"Unsupported query expression: {type(node).__name__}")
        if isinstance(node, exp.With) and node.args.get("recursive"):
            raise ValueError("Recursive SQL is unavailable")
        if isinstance(node, exp.Table):
            if node.catalog or node.db not in ("", "clinical_read"):
                raise ValueError("Only clinical_read views are available")
            if not isinstance(node.this, exp.Identifier) or node.name not in tables | aliases:
                raise ValueError("Unknown clinical view")
            if node.name in tables:
                node.set("db", exp.to_identifier("clinical_read"))
            elif node.db:
                raise ValueError("CTEs are unqualified")
        if isinstance(node, exp.DataType) and node.this.value not in DATA_TYPES:
            raise ValueError("Cast type not permitted")
    # Execute only parsed and regenerated SQL. The raw model string never reaches PostgreSQL.
    return statement.sql(
        dialect="postgres", comments=False, unsupported_level=sqlglot.ErrorLevel.RAISE
    )


async def set_clinical_scope(session, scope: RecordScope):
    await session.execute(text("SET TRANSACTION READ ONLY"))
    await session.execute(text("SET LOCAL ROLE ahm_clinician_reader"))
    await session.execute(text("SET LOCAL search_path = pg_catalog, clinical_read"))
    await session.execute(text("SET LOCAL standard_conforming_strings = on"))
    await session.execute(text("SET LOCAL statement_timeout = '2500ms'"))
    await session.execute(
        text(
            "SELECT set_config('ahm.clinician', :doctor, true), "
            "set_config('ahm.episode', :episode, true), set_config('TimeZone', :zone, true), "
            "set_config('ahm.patients', :patients, true)"
        ),
        {
            "doctor": str(scope.clinician_id),
            "episode": str(scope.episode_id or ""),
            "zone": scope.timezone,
            "patients": ""
            if scope.patient_ids is None
            else "{" + ",".join(scope.patient_ids) + "}",
        },
    )


async def describe_clinical_schema(sessions, scope: RecordScope) -> dict:
    async with sessions.begin() as session:
        await set_clinical_scope(session, scope)
        rows = (await session.execute(SCHEMA_SQL)).mappings().all()
    schema = {}
    for row in rows:
        table = schema.setdefault(row["table_name"], {"description": row["meaning"], "columns": {}})
        table["columns"][row["column_name"]] = {
            "type": row["data_type"],
            "description": row["column_meaning"],
        }
    return schema


async def execute_clinical_select(sessions, scope: RecordScope, schema: dict, sql: str) -> dict:
    checked = checked_select(sql, set(schema))
    async with sessions.begin() as session:
        await set_clinical_scope(session, scope)
        # SQLAlchemy's text() interprets colons in literal SQL. The driver can execute this
        # canonical, parameter-free statement directly, preserving timestamps and JSON paths.
        conn = await session.connection()
        result = await conn.exec_driver_sql(
            f"SELECT * FROM ({checked}) AS clinical_result LIMIT 51"
        )
        columns = list(result.keys())
        rows = [[value for value in row] for row in result.fetchall()]
    payload = {"columns": columns, "rows": [], "truncated": len(rows) > 50}
    size = 0
    for row in rows[:50]:
        encoded = json.dumps(row, default=str, allow_nan=False)
        size += len(encoded)
        if size > 24000:
            payload["truncated"] = True
            break
        payload["rows"].append(json.loads(encoded))
    return payload
