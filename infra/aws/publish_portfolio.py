import argparse
from datetime import datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
import re

import boto3


FIELDS = {"cohort_size", "expected_count", "as_of", "model_version"}


def summary(path):
    values = json.loads(path.read_text(encoding="utf-8"), parse_float=Decimal)
    if not isinstance(values, dict) or set(values) != FIELDS:
        raise ValueError("Se requiere un JSON con los cuatro campos del resumen.")
    size = values["cohort_size"]
    count = values["expected_count"]
    if type(size) is not int or size < 10 or type(count) not in (int, Decimal):
        raise ValueError("Tamaño de cohorte o conteo inválido.")
    count = Decimal(count)
    if not count.is_finite() or not 0 <= count <= size:
        raise ValueError("Conteo estimado fuera del tamaño de la cohorte.")
    version = values["model_version"]
    if not isinstance(version, str) or not re.fullmatch(r"[a-zA-Z0-9._-]{1,100}", version):
        raise ValueError("Versión de modelo inválida.")
    raw_date = values["as_of"]
    as_of = datetime.fromisoformat(raw_date.replace("Z", "+00:00"))
    if not as_of.tzinfo or as_of > datetime.now(timezone.utc):
        raise ValueError("El corte debe ser una fecha pasada con zona horaria.")
    return {
        "as_of": as_of.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z"),
        "cohort_size": size, "expected_count": count.quantize(Decimal("0.01")), "model_version": version,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--table", required=True)
    parser.add_argument("--tenant", required=True)
    parser.add_argument("--region", required=True)
    parser.add_argument("--profile")
    parser.add_argument("approved_summary", type=Path)
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", args.tenant):
        parser.error("Tenant inválido.")
    try:
        values = summary(args.approved_summary)
    except (ValueError, AttributeError, ArithmeticError) as error:
        parser.error(str(error))
    session = boto3.Session(profile_name=args.profile, region_name=args.region)
    table = session.resource("dynamodb").Table(args.table)
    table.put_item(
        Item={"PK": f"TENANT#{args.tenant}", "SK": "PORTFOLIO#LATEST", **values},
        ConditionExpression="attribute_not_exists(PK) OR #cut < :cut",
        ExpressionAttributeNames={"#cut": "as_of"},
        ExpressionAttributeValues={":cut": values["as_of"]},
    )
    print("Resumen publicado.")


if __name__ == "__main__":
    main()
