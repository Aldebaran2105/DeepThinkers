import argparse
import csv
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import re
from pathlib import Path
from uuid import uuid4

import boto3
from botocore.config import Config


TENANT = r"[a-z0-9][a-z0-9_-]{0,63}"
ENTITY = r"[A-Za-z0-9_-]{1,100}"
IDENTIFIER = r"[a-z][a-z0-9_]*"
COLUMNS = ("entity", "eventtime", "availableat", "balance", "utilization", "obligations")


def timestamp(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("Se requiere una zona horaria explícita.")
    return parsed.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def number(value):
    parsed = Decimal(value)
    if not parsed.is_finite() or abs(parsed) > Decimal("1e100"):
        raise ValueError("Valor numérico fuera del rango admitido.")
    return parsed


def records(source, tenant):
    with source.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != COLUMNS:
            raise SystemExit("Usa el encabezado exacto: " + ",".join(COLUMNS))
        for line, row in enumerate(reader, 2):
            try:
                if None in row or not re.fullmatch(ENTITY, row["entity"]):
                    raise ValueError("Entidad inválida.")
                event = timestamp(row["eventtime"])
                available = timestamp(row["availableat"])
                if available < event:
                    raise ValueError("La fecha de disponibilidad debe ser posterior o igual al evento.")
                obligations = number(row["obligations"])
                if obligations != int(obligations) or not 0 <= obligations < 2**63:
                    raise ValueError("Obligaciones debe ser entero no negativo.")
                values = {
                    "entitykey": f"{tenant}#{row['entity']}", "tenantid": tenant,
                    "eventtime": event, "availableat": available,
                    "balance": str(number(row["balance"])),
                    "utilization": str(number(row["utilization"])),
                    "obligations": str(int(obligations)),
                }
            except (ValueError, InvalidOperation, TypeError):
                raise SystemExit(f"Registro inválido en la línea {line}.") from None
            yield [{"FeatureName": key, "ValueAsString": value} for key, value in values.items()]


def ingest(client, feature_group, source, tenant):
    total = sum(1 for _ in records(source, tenant))
    if not total:
        raise SystemExit("El CSV está vacío.")
    for count, record in enumerate(records(source, tenant), 1):
        try:
            client.put_record(FeatureGroupName=feature_group, Record=record, TargetStores=["OfflineStore"])
        except client.exceptions.ClientError as error:
            code = error.response["Error"]["Code"]
            raise SystemExit(f"Ingesta detenida tras {count - 1} filas confirmadas ({code}).") from None
    return total


def point_in_time_sql(database, table, tenant, cut, mode):
    if not all(re.fullmatch(IDENTIFIER, name) for name in (database, table)) or not re.fullmatch(TENANT, tenant):
        raise ValueError("Nombre de catálogo o tenant inválido.")
    cutoff = f"from_iso8601_timestamp('{timestamp(cut)}')"
    written = f"AND write_time <= CAST({cutoff} AT TIME ZONE 'UTC' AS timestamp)" if mode == "serving" else ""
    return f"""
WITH visible AS (
  SELECT entitykey, eventtime, availableat, balance, utilization, obligations, is_deleted,
         row_number() OVER (
           PARTITION BY entitykey
           ORDER BY from_iso8601_timestamp(eventtime) DESC, api_invocation_time DESC, write_time DESC
         ) AS rn
  FROM "{database}"."{table}"
  WHERE starts_with(entitykey, '{tenant}#')
    AND (tenantid = '{tenant}' OR is_deleted)
    AND from_iso8601_timestamp(eventtime) <= {cutoff}
    AND from_iso8601_timestamp(coalesce(availableat, eventtime)) <= {cutoff}
    {written}
)
SELECT entitykey, eventtime, availableat, balance, utilization, obligations
FROM visible
WHERE rn = 1 AND NOT coalesce(is_deleted, false)
""".strip()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", default="dev")
    parser.add_argument("--region")
    parser.add_argument("--profile")
    parser.add_argument("--tenant", required=True)
    commands = parser.add_subparsers(dest="action", required=True)
    load = commands.add_parser("ingest")
    load.add_argument("source", type=Path)
    query = commands.add_parser("query")
    query.add_argument("--as-of", required=True)
    query.add_argument("--mode", choices=("serving", "backfill"), default="serving")
    args = parser.parse_args()
    if not re.fullmatch(TENANT, args.tenant) or not re.fullmatch(r"[a-z][a-z0-9]{0,14}", args.stage):
        parser.error("Tenant o stage inválido.")
    session = boto3.Session(profile_name=args.profile, region_name=args.region)
    stack = session.client("cloudformation").describe_stacks(StackName=f"deepthinkers-bank-{args.stage}")
    outputs = {item["OutputKey"]: item["OutputValue"] for item in stack["Stacks"][0]["Outputs"]}
    if args.action == "ingest":
        client = session.client("sagemaker-featurestore-runtime", config=Config(retries={"mode": "adaptive", "total_max_attempts": 8}))
        total = ingest(client, outputs["FeatureGroupName"], args.source, args.tenant)
        print(f"Registros aceptados: {total}")
        return
    sql = point_in_time_sql(outputs["FeatureDatabaseName"], outputs["FeatureTableName"], args.tenant, args.as_of, args.mode)
    response = session.client("athena").start_query_execution(
        QueryString=sql, WorkGroup=outputs["FeatureWorkGroup"], ClientRequestToken=uuid4().hex,
    )
    print(response["QueryExecutionId"])


if __name__ == "__main__":
    main()
