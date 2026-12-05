import argparse
from datetime import date
from hashlib import sha256
import json
import re
import sys
from pathlib import Path

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from model import clean_features, development, feature_columns, METADATA, named_csv, validated_schema


def identifier(value):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,19}", value) or value.endswith("-"):
        raise argparse.ArgumentTypeError("Nombre requerido de 1 a 20 caracteres alfanuméricos o guiones.")
    return value


def date_value(value):
    return date.fromisoformat(value).isoformat()


class Jobs:
    def __init__(self, args):
        session = boto3.Session(region_name=args.region)
        self.sm = session.client("sagemaker")
        self.s3 = session.client("s3")
        self.bucket = args.bucket
        self.tenant = args.tenant
        self.root = f"ml/{args.tenant}"
        self.role = args.role
        self.image = args.image
        self.instance = args.instance_type
        if args.command in {"train", "tune", "register", "drift"} and not (
            self.role and self.image and re.search(r"@sha256:[0-9a-f]{64}$", self.image)
        ):
            raise ValueError("Proporciona --role y --image con digest de ECR.")
        if args.command in {"native-baseline", "native-schedule"} and not self.role:
            raise ValueError("Proporciona --role para Model Monitor.")

    def key(self, suffix):
        return f"{self.root}/{suffix}"

    def uri(self, suffix):
        return f"s3://{self.bucket}/{self.key(suffix)}"

    def name(self, kind, user):
        name = f"dt-{self.tenant}-{kind}-{user}"
        if kind == "tune" and len(name) > 32:
            suffix = sha256(name.encode()).hexdigest()[:8]
            return f"{name[:23]}-{suffix}"
        return name

    def tags(self):
        return [{"Key": "managed-by", "Value": "deepthinkers"}, {"Key": "tenant", "Value": self.tenant}]

    def store(self, suffix, content, content_type):
        key = self.key(suffix)
        fingerprint = sha256(content).hexdigest()
        try:
            self.s3.put_object(
                Bucket=self.bucket, Key=key, Body=content,
                ContentType=content_type, IfNoneMatch="*", Metadata={"sha256": fingerprint},
            )
        except ClientError as error:
            if error.response["Error"]["Code"] not in {"PreconditionFailed", "412"}:
                raise
            existing = self.s3.head_object(Bucket=self.bucket, Key=key)
            if existing["Metadata"].get("sha256") != fingerprint:
                raise ValueError("La ruta ya contiene una versión distinta. Usa una ruta nueva.") from None

    def json(self, suffix):
        body = self.s3.get_object(Bucket=self.bucket, Key=self.key(suffix))["Body"]
        with body:
            return json.load(body)

    def require(self, suffix):
        self.s3.head_object(Bucket=self.bucket, Key=self.key(suffix))

    def stage_development(self, args):
        schema = validated_schema(json.loads(args.schema.read_text(encoding="utf-8")))
        limits = {field: getattr(args, field) for field in ("train_before", "tune_before", "label_cutoff")}
        train, valid = development(args.csv, schema, **limits)
        reference = clean_features(train, schema)
        clean_features(valid, schema)
        run = f"development/{args.name}"
        self.store(f"{run}/schema.json", json.dumps(schema).encode(), "application/json")
        frame = named_csv(args.csv, feature_columns(schema) + METADATA)
        eligible_indices = train.index.union(valid.index)
        self.store(f"{run}/history.csv", frame.loc[eligible_indices].to_csv(index=False).encode(), "text/csv")
        self.store(
            f"reference/{args.name}/features.csv",
            reference.to_csv(index=False, header=False, lineterminator="\n").encode(), "text/csv",
        )
        self.store(f"{run}/limits.json", json.dumps(limits).encode(), "application/json")
        return {"development": self.uri(run), "reference_rows": len(train), "validation_rows": len(valid)}

    def stage_cohort(self, args):
        schema = self.json(f"development/{args.development}/schema.json")
        frame = clean_features(named_csv(args.csv, feature_columns(schema)), schema)
        if len(frame) != args.expected_rows:
            raise ValueError("El CSV no contiene el número esperado de clientes.")
        if frame.isna().all(axis=1).any():
            raise ValueError("Hay registros sin ninguna variable.")
        suffix = f"cohorts/{args.name}/features.csv"
        self.store(suffix, frame.to_csv(index=False, header=False, lineterminator="\n").encode(), "text/csv")
        self.store(
            f"cohorts/{args.name}/contract.json",
            json.dumps({"development": args.development, "rows": len(frame)}).encode(), "application/json",
        )
        return {"cohort": self.uri(suffix), "rows": len(frame)}

    def train(self, args, tune=False):
        limits = self.json(f"development/{args.development}/limits.json")
        kind = "tune" if tune else "train"
        job = self.name(kind, args.name)
        config = {
            "RoleArn": self.role,
            "AlgorithmSpecification": {
                "TrainingImage": self.image, "TrainingInputMode": "File",
                "MetricDefinitions": [{"Name": "count_mae", "Regex": r"count_mae=([0-9]+(?:\.[0-9]+)?)"}],
            },
            "ResourceConfig": {"InstanceCount": 1, "InstanceType": self.instance, "VolumeSizeInGB": 10},
            "StoppingCondition": {"MaxRuntimeInSeconds": 1200},
            "InputDataConfig": [{
                "ChannelName": "development",
                "DataSource": {"S3DataSource": {
                    "S3DataType": "S3Prefix", "S3Uri": self.uri(f"development/{args.development}/"),
                    "S3DataDistributionType": "FullyReplicated",
                }},
            }],
            "OutputDataConfig": {"S3OutputPath": self.uri(f"artifacts/{args.name}")},
            "EnableNetworkIsolation": True,
        }
        if tune:
            self.sm.create_hyper_parameter_tuning_job(
                HyperParameterTuningJobName=job,
                HyperParameterTuningJobConfig={
                    "Strategy": "Bayesian",
                    "HyperParameterTuningJobObjective": {"Type": "Minimize", "MetricName": "count_mae"},
                    "ResourceLimits": {"MaxNumberOfTrainingJobs": args.trials, "MaxParallelTrainingJobs": 1},
                    "ParameterRanges": {"ContinuousParameterRanges": [
                        {"Name": "C", "MinValue": "0.01", "MaxValue": "10", "ScalingType": "Logarithmic"},
                    ]},
                },
                TrainingJobDefinition={**config, "StaticHyperParameters": limits},
                Tags=self.tags(),
            )
        else:
            self.sm.create_training_job(
                TrainingJobName=job, HyperParameters={**limits, "C": str(args.strength)},
                Tags=self.tags(), **config,
            )
        return {"job": job}

    def register(self, args):
        if args.tuning:
            tuning = self.sm.describe_hyper_parameter_tuning_job(
                HyperParameterTuningJobName=self.name("tune", args.tuning),
            )
            if tuning["HyperParameterTuningJobStatus"] != "Completed":
                raise ValueError("El trabajo de tuning todavía no ha terminado correctamente.")
            job = tuning["BestTrainingJob"]["TrainingJobName"]
        else:
            job = self.name("train", args.training)
        training = self.sm.describe_training_job(TrainingJobName=job)
        if training["TrainingJobStatus"] != "Completed":
            raise ValueError("El entrenamiento todavía no ha terminado correctamente.")
        artifact = training["ModelArtifacts"]["S3ModelArtifacts"]
        if not artifact.startswith(self.uri("artifacts/")) or training["AlgorithmSpecification"]["TrainingImage"] != self.image:
            raise ValueError("Artefacto o imagen incompatible con el tenant y la versión aprobada.")
        source = training["InputDataConfig"][0]["DataSource"]["S3DataSource"]["S3Uri"]
        prefix = self.uri("development/")
        if not source.startswith(prefix):
            raise ValueError("El entrenamiento no pertenece al conjunto esperado.")
        development_name = identifier(source.removeprefix(prefix).rstrip("/"))
        model = self.name("model", args.name)
        self.sm.create_model(
            ModelName=model, ExecutionRoleArn=self.role, EnableNetworkIsolation=True,
            PrimaryContainer={"Image": self.image, "ModelDataUrl": artifact},
            Tags=self.tags(),
        )
        self.store(
            f"models/{args.name}/contract.json",
            json.dumps({"development": development_name, "training_job": job}).encode(), "application/json",
        )
        return {"model": model, "training_job": job}

    def batch(self, args):
        dataset = f"reference/{args.reference}" if args.reference else f"cohorts/{args.cohort}"
        self.require(f"{dataset}/features.csv")
        contract = self.json(f"models/{args.model}/contract.json")
        data_development = args.reference or self.json(f"{dataset}/contract.json")["development"]
        if contract["development"] != data_development:
            raise ValueError("El esquema de la cohorte no corresponde al modelo.")
        model = self.name("model", args.model)
        job = self.name("batch", args.name)
        native = {}
        if args.capture and not args.join_features:
            raise ValueError("La captura requiere --join-features para comparar las mismas columnas.")
        if args.join_features:
            native["DataProcessing"] = {"JoinSource": "Input"}
        if args.capture:
            native["DataCaptureConfig"] = {
                "DestinationS3Uri": self.uri(f"capture/{args.model}"), "GenerateInferenceId": False,
            }
        self.sm.create_transform_job(
            TransformJobName=job, ModelName=model, BatchStrategy="MultiRecord",
            MaxConcurrentTransforms=1, MaxPayloadInMB=6,
            TransformInput={
                "DataSource": {"S3DataSource": {
                    "S3DataType": "S3Prefix", "S3Uri": self.uri(f"{dataset}/features.csv"),
                }},
                "ContentType": "text/csv", "SplitType": "Line",
            },
            TransformOutput={
                "S3OutputPath": self.uri(f"predictions/{args.name}/"), "Accept": "text/csv",
                "AssembleWith": "Line",
            },
            TransformResources={"InstanceCount": 1, "InstanceType": self.instance},
            Tags=self.tags(), **native,
        )
        return {"job": job, "output": self.uri(f"predictions/{args.name}/")}

    def batch_result(self, run, dataset=None):
        job = self.sm.describe_transform_job(TransformJobName=self.name("batch", run))
        if job["TransformJobStatus"] != "Completed":
            raise ValueError("Batch Transform todavía no ha terminado correctamente.")
        if job["TransformOutput"]["S3OutputPath"] != self.uri(f"predictions/{run}/"):
            raise ValueError("El resultado tiene un prefijo inesperado.")
        actual = job["TransformInput"]["DataSource"]["S3DataSource"]["S3Uri"]
        if dataset and actual != self.uri(f"{dataset}/features.csv"):
            raise ValueError("El resultado no corresponde al conjunto de datos esperado.")
        return job

    def process(self, kind, name, image, inputs, output, **kwargs):
        job = self.name(kind, name)
        self.sm.create_processing_job(
            ProcessingJobName=job, RoleArn=self.role,
            AppSpecification={"ImageUri": image, **kwargs.pop("app", {})},
            ProcessingInputs=[
                {"InputName": label, "S3Input": {
                    "S3Uri": self.uri(source), "LocalPath": f"/opt/ml/processing/{label}",
                    "S3DataType": "S3Prefix", "S3InputMode": "File",
                    "S3DataDistributionType": "FullyReplicated",
                }}
                for label, source in inputs.items()
            ],
            ProcessingOutputConfig={"Outputs": [{
                "OutputName": "report", "S3Output": {
                    "S3Uri": self.uri(output), "LocalPath": "/opt/ml/processing/output",
                    "S3UploadMode": "EndOfJob",
                },
            }]},
            ProcessingResources={"ClusterConfig": {
                "InstanceCount": 1, "InstanceType": self.instance, "VolumeSizeInGB": 20,
            }},
            StoppingCondition={"MaxRuntimeInSeconds": 1800},
            Tags=self.tags(), **kwargs,
        )
        return {"job": job, "output": self.uri(output)}

    def drift(self, args):
        cohort = f"cohorts/{args.cohort}"
        contract = self.json(f"{cohort}/contract.json")
        if contract != {"development": args.development, "rows": args.expected_rows}:
            raise ValueError("La cohorte no corresponde a la referencia o tamaño seleccionado.")
        batch = self.batch_result(args.batch, cohort)
        joined = batch.get("DataProcessing", {}).get("JoinSource") == "Input"
        return self.process("drift", args.name, self.image, {
            "schema": f"development/{args.development}/schema.json",
            "reference": f"reference/{args.development}/features.csv",
            "cohort": f"{cohort}/features.csv",
            "predictions": f"predictions/{args.batch}/features.csv.out",
        }, f"drift/{args.name}/",
            app={"ContainerArguments": ["drift", str(args.expected_rows), str(int(joined))]},
            NetworkConfig={"EnableNetworkIsolation": True},
        )

    def native_baseline(self, args):
        reference = self.batch_result(args.reference_batch, f"reference/{args.development}")
        if reference.get("DataProcessing", {}).get("JoinSource") != "Input":
            raise ValueError("El batch de referencia requiere --join-features.")
        result = self.process("baseline", args.name, args.analyzer,
            {"baseline": f"predictions/{args.reference_batch}/features.csv.out"},
            f"baselines/{args.name}/",
            Environment={
                "dataset_format": '{"csv":{"header":false}}',
                "dataset_source": "/opt/ml/processing/baseline",
                "output_path": "/opt/ml/processing/output",
                "publish_cloudwatch_metrics": "Disabled",
            },
        )
        self.store(
            f"baseline-contracts/{args.name}/contract.json",
            json.dumps({"model": reference["ModelName"], "analyzer": args.analyzer}).encode(), "application/json",
        )
        return result

    def native_schedule(self, args):
        baseline = f"baselines/{args.baseline}"
        self.require(f"{baseline}/constraints.json")
        self.require(f"{baseline}/statistics.json")
        contract = self.json(f"baseline-contracts/{args.baseline}/contract.json")
        if contract != {"model": self.name("model", args.model), "analyzer": args.analyzer}:
            raise ValueError("El baseline corresponde a un modelo o analizador diferente.")
        name = self.name("monitor", args.name)
        self.sm.create_monitoring_schedule(
            MonitoringScheduleName=name, Tags=self.tags(),
            MonitoringScheduleConfig={
                "MonitoringType": "DataQuality",
                "ScheduleConfig": {"ScheduleExpression": args.cron},
                "MonitoringJobDefinition": {
                    "RoleArn": self.role,
                    "BaselineConfig": {
                        "ConstraintsResource": {"S3Uri": self.uri(f"{baseline}/constraints.json")},
                        "StatisticsResource": {"S3Uri": self.uri(f"{baseline}/statistics.json")},
                    },
                    "MonitoringInputs": [{"BatchTransformInput": {
                        "DataCapturedDestinationS3Uri": self.uri(f"capture/{args.model}"),
                        "DatasetFormat": {"Csv": {"Header": False}}, "LocalPath": "/opt/ml/processing/input",
                    }}],
                    "MonitoringOutputConfig": {"MonitoringOutputs": [{"S3Output": {
                        "S3Uri": self.uri(f"monitoring/{args.name}/"),
                        "LocalPath": "/opt/ml/processing/output", "S3UploadMode": "EndOfJob",
                    }}]},
                    "MonitoringResources": {"ClusterConfig": {
                        "InstanceCount": 1, "InstanceType": self.instance, "VolumeSizeInGB": 20,
                    }},
                    "MonitoringAppSpecification": {"ImageUri": args.analyzer},
                    "StoppingCondition": {"MaxRuntimeInSeconds": 1800},
                },
            },
        )
        return {"schedule": name, "output": self.uri(f"monitoring/{args.name}/")}


def parser():
    cli = argparse.ArgumentParser()
    cli.add_argument("--region", required=True)
    cli.add_argument("--bucket", required=True)
    cli.add_argument("--tenant", required=True, type=identifier)
    cli.add_argument("--role")
    cli.add_argument("--image")
    cli.add_argument("--instance-type", default="ml.m5.large")
    commands = cli.add_subparsers(dest="command", required=True)
    staging = commands.add_parser("stage-development")
    staging.add_argument("name", type=identifier)
    staging.add_argument("--schema", required=True, type=Path)
    staging.add_argument("--csv", required=True, type=Path)
    for option in ("train-before", "tune-before", "label-cutoff"):
        staging.add_argument(f"--{option}", required=True, type=date_value)
    cohort = commands.add_parser("stage-cohort")
    cohort.add_argument("name", type=identifier)
    cohort.add_argument("--development", required=True, type=identifier)
    cohort.add_argument("--csv", required=True, type=Path)
    cohort.add_argument("--expected-rows", type=int, default=68000)
    train = commands.add_parser("train")
    tune = commands.add_parser("tune")
    for command in (train, tune):
        command.add_argument("name", type=identifier)
        command.add_argument("--development", required=True, type=identifier)
    train.add_argument("--strength", type=float, default=1)
    tune.add_argument("--trials", type=int, default=6, choices=range(2, 13))
    register = commands.add_parser("register")
    register.add_argument("name", type=identifier)
    runs = register.add_mutually_exclusive_group(required=True)
    runs.add_argument("--training", type=identifier)
    runs.add_argument("--tuning", type=identifier)
    batch = commands.add_parser("batch")
    batch.add_argument("name", type=identifier)
    batch.add_argument("--model", required=True, type=identifier)
    datasets = batch.add_mutually_exclusive_group(required=True)
    datasets.add_argument("--cohort", type=identifier)
    datasets.add_argument("--reference", type=identifier)
    batch.add_argument("--join-features", action="store_true")
    batch.add_argument("--capture", action="store_true")
    drift = commands.add_parser("drift")
    drift.add_argument("name", type=identifier)
    for option in ("development", "cohort", "batch"):
        drift.add_argument(f"--{option}", type=identifier, required=True)
    drift.add_argument("--expected-rows", type=int, default=68000)
    baseline = commands.add_parser("native-baseline")
    baseline.add_argument("name", type=identifier)
    baseline.add_argument("--development", required=True, type=identifier)
    baseline.add_argument("--reference-batch", required=True, type=identifier)
    baseline.add_argument("--analyzer", required=True)
    schedule = commands.add_parser("native-schedule")
    schedule.add_argument("name", type=identifier)
    schedule.add_argument("--model", required=True, type=identifier)
    schedule.add_argument("--baseline", required=True, type=identifier)
    schedule.add_argument("--analyzer", required=True)
    schedule.add_argument("--cron", default="cron(0 4 ? * * *)")
    return cli


if __name__ == "__main__":
    options = parser().parse_args()
    try:
        jobs = Jobs(options)
        if options.command in {"train", "tune"}:
            result = jobs.train(options, tune=options.command == "tune")
        else:
            result = getattr(jobs, options.command.replace("-", "_"))(options)
        print(json.dumps(result, ensure_ascii=False))
    except ClientError as error:
        sys.exit(f"AWS devolvió {error.response['Error']['Code']} en {error.operation_name}.")
    except (BotoCoreError, OSError, ValueError, KeyError):
        sys.exit("Operación rechazada. Revisa identidad, esquema, rutas y estado del trabajo.")
