import argparse
from hashlib import sha256
import json
import re
import sys

import boto3
from botocore.exceptions import BotoCoreError, ClientError, WaiterError


FILES = frozenset({
    "entrenamiento.csv",
    "prueba.csv",
    "mapa_lotes_reto3.csv",
    "plantilla_envio_reto3.csv",
    "diccionario.xlsx",
})
RESULTS = frozenset({
    "report/submission.csv",
    "report/portfolio.json",
    "report/drift.json",
    "report/manifest.json",
    "model/model.joblib",
})
PROCESSING_ROOT = "/opt/ml/processing"
BRANCH_FILE = "asignacion_sedes.csv"


def identifier(value):
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", value) or len(value) > 32:
        raise argparse.ArgumentTypeError("Usa de 1 a 32 letras minúsculas o números, separados por guiones.")
    return value


def aws_account(value):
    if not re.fullmatch(r"[0-9]{12}", value):
        raise argparse.ArgumentTypeError("Escribe el ID de 12 dígitos de la cuenta AWS de destino.")
    return value


def parser():
    cli = argparse.ArgumentParser(description="Ejecuta el modelo congelado de BLB en SageMaker Processing.")
    cli.add_argument("--region", required=True)
    cli.add_argument("--account", required=True, type=aws_account)
    cli.add_argument("--stage", default="demo", type=identifier)
    commands = cli.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="Comprueba el inventario de archivos en S3 sin iniciar SageMaker.")
    check.add_argument("dataset", type=identifier)
    start = commands.add_parser("start", help="Inicia una corrida nueva.")
    start.add_argument("dataset", type=identifier)
    start.add_argument("run", type=identifier)
    start.add_argument("--image", required=True, help="URI de la imagen del contenedor con digest de ECR.")
    start.add_argument("--instance-type", default="ml.m5.2xlarge")
    start.add_argument("--wait", action="store_true")
    status = commands.add_parser("status", help="Consulta una corrida y verifica los archivos al completarla.")
    status.add_argument("run", type=identifier)
    status.add_argument("--wait", action="store_true")
    return cli


class FrozenJob:
    def __init__(self, session, account, stage):
        actual = session.client("sts").get_caller_identity()["Account"]
        if actual != account:
            raise ValueError("La identidad AWS no coincide con la cuenta solicitada.")
        self.stack = f"deepthinkers-bank-{stage}"
        description = session.client("cloudformation").describe_stacks(StackName=self.stack)
        outputs = {item["OutputKey"]: item["OutputValue"] for item in description["Stacks"][0]["Outputs"]}
        self.bucket = outputs["DataBucket"]
        self.tenant = outputs["MlTenant"]
        self.role = outputs["SageMakerRoleArn"]
        self.repository = outputs["ModelRepositoryUri"]
        self.s3 = session.client("s3")
        self.sagemaker = session.client("sagemaker")

    def uri(self, prefix):
        return f"s3://{self.bucket}/{prefix}"

    def input_prefix(self, dataset):
        return f"ml/{self.tenant}/input/{dataset}/"

    def run_prefix(self, run):
        return f"ml/{self.tenant}/runs/{run}/"

    def job_name(self, run):
        scope = sha256(f"{self.stack}/{self.tenant}/{run}".encode()).hexdigest()[:12]
        return f"blb-{run}-{scope}"

    def inventory(self, prefix):
        pages = self.s3.get_paginator("list_objects_v2").paginate(Bucket=self.bucket, Prefix=prefix)
        return {
            item["Key"].removeprefix(prefix): item["Size"] for page in pages
            for item in page.get("Contents", []) if item["Key"] != prefix
        }

    def check(self, dataset):
        prefix = self.input_prefix(dataset)
        inventory = self.inventory(prefix)
        missing = FILES - inventory.keys()
        allowed = FILES | {BRANCH_FILE}
        empty = {name for name in allowed & inventory.keys() if not inventory[name]}
        if missing or empty or inventory.keys() - allowed:
            problems = []
            if missing:
                problems.append("faltan " + ", ".join(sorted(missing)))
            if empty:
                problems.append("están vacíos " + ", ".join(sorted(empty)))
            if inventory.keys() - allowed:
                problems.append("hay archivos fuera del contrato de entrada")
            raise ValueError(f"Inventario inválido en {self.uri(prefix)}: " + ". ".join(problems))
        return {"input_uri": self.uri(prefix), "files": sorted(inventory)}

    def create(self, dataset, run, image, instance_type):
        if not re.fullmatch(re.escape(self.repository) + r"@sha256:[0-9a-f]{64}", image):
            raise ValueError("La imagen debe venir del ECR de este stack y usar un digest sha256.")
        checked = self.check(dataset)
        input_uri = checked["input_uri"]
        app = {"ImageUri": image}
        if BRANCH_FILE in checked["files"]:
            app["ContainerArguments"] = ["--require-branches"]
        prefix = self.run_prefix(run)
        if self.inventory(prefix):
            raise ValueError("Esa ruta de resultados ya existe. Usa otro nombre de corrida.")
        name = self.job_name(run)
        self.sagemaker.create_processing_job(
            ProcessingJobName=name,
            RoleArn=self.role,
            AppSpecification=app,
            NetworkConfig={"EnableNetworkIsolation": True},
            ProcessingInputs=[{"InputName": "data", "S3Input": {
                "S3Uri": input_uri, "LocalPath": f"{PROCESSING_ROOT}/input/data",
                "S3DataType": "S3Prefix", "S3InputMode": "File",
                "S3DataDistributionType": "FullyReplicated",
            }}],
            ProcessingOutputConfig={"Outputs": [
                {"OutputName": part, "S3Output": {
                    "S3Uri": self.uri(f"{prefix}{part}/"),
                    "LocalPath": f"{PROCESSING_ROOT}/output/{part}",
                    "S3UploadMode": "EndOfJob",
                }}
                for part in ("report", "model")
            ]},
            ProcessingResources={"ClusterConfig": {
                "InstanceCount": 1, "InstanceType": instance_type, "VolumeSizeInGB": 30,
            }},
            StoppingCondition={"MaxRuntimeInSeconds": 3600},
            Tags=[{"Key": "Project", "Value": "BLB"}, {"Key": "Tenant", "Value": self.tenant}],
        )
        return {"job": name, "status": "Submitted", "output_uri": self.uri(prefix)}

    def status(self, run, wait=False):
        name = self.job_name(run)
        prefix = self.run_prefix(run)
        if wait:
            try:
                self.sagemaker.get_waiter("processing_job_completed_or_stopped").wait(
                    ProcessingJobName=name, WaiterConfig={"Delay": 30, "MaxAttempts": 160},
                )
            except WaiterError:
                pass
        job = self.sagemaker.describe_processing_job(ProcessingJobName=name)
        output_config = job["ProcessingOutputConfig"]["Outputs"]
        if job["RoleArn"] != self.role or {item["S3Output"]["S3Uri"] for item in output_config} != {
            self.uri(f"{prefix}{part}/") for part in ("report", "model")
        }:
            raise ValueError("La corrida encontrada no pertenece a este entorno.")
        status = job["ProcessingJobStatus"]
        result = {"job": name, "status": status, "output_uri": self.uri(prefix)}
        if status == "Completed":
            outputs = self.inventory(prefix)
            expected = RESULTS
            if "--require-branches" in job["AppSpecification"].get("ContainerArguments", []):
                expected = expected | {"report/demanda_por_sede.csv"}
                result["branch_report_uri"] = self.uri(f"{prefix}report/demanda_por_sede.csv")
            if not all(outputs.get(name) for name in expected):
                raise ValueError("SageMaker terminó, pero faltan uno o más archivos de salida esperados.")
            result["portfolio_uri"] = self.uri(f"{prefix}report/portfolio.json")
        return result, status not in {"Failed", "Stopped"} and (not wait or status == "Completed")


def main():
    args = parser().parse_args()
    try:
        job = FrozenJob(boto3.Session(region_name=args.region), args.account, args.stage)
        if args.command == "check":
            print(json.dumps(job.check(args.dataset)), flush=True)
            return 0
        if args.command == "start":
            print(json.dumps(job.create(args.dataset, args.run, args.image, args.instance_type)), flush=True)
            if not args.wait:
                return 0
        result, ok = job.status(args.run, args.wait)
        print(json.dumps(result), flush=True)
        if not ok:
            print("Consulta la corrida en SageMaker Processing jobs y sus registros de CloudWatch.", file=sys.stderr)
        return 0 if ok else 1
    except ClientError as error:
        print(f"AWS devolvió {error.response['Error']['Code']} al ejecutar {error.operation_name}.", file=sys.stderr)
    except BotoCoreError as error:
        print(f"Falló la conexión o configuración de AWS ({type(error).__name__}).", file=sys.stderr)
    except (IndexError, KeyError):
        print("Faltan salidas del stack o campos de la corrida. Comprueba el entorno desplegado.", file=sys.stderr)
    except ValueError as error:
        print(error, file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
