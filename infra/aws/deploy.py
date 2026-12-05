import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from urllib.error import HTTPError
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "infra" / "web"
DASHBOARD = ROOT / "infra" / "dashboard"
MEDIA_TYPES = {
    ".avif": "image/avif", ".css": "text/css", ".gif": "image/gif",
    ".html": "text/html; charset=utf-8", ".ico": "image/x-icon",
    ".jpeg": "image/jpeg", ".jpg": "image/jpeg", ".js": "application/javascript",
    ".png": "image/png", ".svg": "image/svg+xml", ".webp": "image/webp",
    ".woff": "font/woff", ".woff2": "font/woff2",
}


def run(command, environment, *, capture=False):
    executable = shutil.which(command[0])
    if not executable:
        raise SystemExit(f"No se encontró {command[0]} en PATH.")
    return subprocess.run(
        [executable, *command[1:]], cwd=ROOT, env=environment, check=True,
        text=True, capture_output=capture, encoding="utf-8",
    ).stdout


def aws(environment, *arguments, capture=False):
    return run(["aws", *arguments, "--no-cli-pager"], environment, capture=capture)


def outputs(environment, stack):
    result = aws(
        environment, "cloudformation", "describe-stacks", "--stack-name", stack,
        "--query", "Stacks[0].Outputs", "--output", "json", capture=True,
    )
    return {item["OutputKey"]: item["OutputValue"] for item in json.loads(result)}


def build_frontend(environment):
    run(["npm", "ci", "--prefix", str(DASHBOARD), "--no-fund", "--no-audit"], environment)
    run(["npm", "run", "build", "--prefix", str(DASHBOARD)], environment)


def upload_frontend(environment, values, frontend):
    source = DASHBOARD / "dist" if frontend == "demo" else WEB
    index = source / "index.html"
    if not index.is_file():
        raise SystemExit(f"No existe {index}.")
    destination = f"s3://{values['DashboardBucketName']}"
    for path in sorted(source.rglob("*")):
        if not path.is_file() or path.is_symlink() or path in (index, source / "config.js"):
            continue
        relative = path.relative_to(source)
        media_type = MEDIA_TYPES.get(path.suffix)
        if not media_type or any(part.startswith(".") for part in relative.parts):
            continue
        cache = (
            "public,max-age=31536000,immutable"
            if frontend == "demo" and relative.parts[0] == "assets"
            else "public,max-age=300"
        )
        aws(
            environment, "s3", "cp", str(path), f"{destination}/{relative.as_posix()}",
            "--only-show-errors", "--cache-control", cache, "--content-type", media_type,
        )
    config_script = None
    if frontend == "authenticated":
        config = {
            "apiBaseUrl": values["HttpApiUrl"],
            "cognitoDomain": values["CognitoDomainUrl"],
            "clientId": values["CognitoClientId"],
            "redirectUri": values["DashboardUrl"],
        }
        config_script = "window.DEEPTHINKERS_CONFIG = " + json.dumps(config) + ";\n"
        with tempfile.TemporaryDirectory(prefix="deepthinkers-web-") as directory:
            config_file = Path(directory, "config.js")
            config_file.write_text(config_script, encoding="utf-8", newline="\n")
            aws(
                environment, "s3", "cp", str(config_file), f"{destination}/config.js",
                "--only-show-errors", "--cache-control", "no-cache", "--content-type", "application/javascript",
            )
    aws(
        environment, "s3", "cp", str(index), f"{destination}/index.html", "--only-show-errors",
        "--cache-control", "no-cache", "--content-type", "text/html; charset=utf-8",
    )
    return index.read_bytes(), config_script


def publish(environment, stack, frontend="demo"):
    values = outputs(environment, stack)
    index, config_script = upload_frontend(environment, values, frontend)
    response = aws(
        environment, "cloudfront", "create-invalidation", "--distribution-id", values["DashboardDistributionId"],
        "--paths", "/*", "--query", "Invalidation.Id", "--output", "text", capture=True,
    )
    aws(
        environment, "cloudfront", "wait", "invalidation-completed", "--distribution-id",
        values["DashboardDistributionId"], "--id", response.strip(),
    )
    with urlopen(values["DashboardUrl"], timeout=30) as site:
        if site.status != 200 or site.read() != index:
            raise SystemExit("CloudFront no está sirviendo el HTML de este despliegue.")
    if config_script is not None:
        with urlopen(f"{values['DashboardUrl']}config.js", timeout=30) as runtime_config:
            if runtime_config.read().decode("utf-8") != config_script:
                raise SystemExit("CloudFront no está sirviendo la configuración de este despliegue.")
    request = Request(f"{values['HttpApiUrl']}/branches")
    try:
        with urlopen(request, timeout=30):
            raise SystemExit("El API permitió acceso sin identidad.")
    except HTTPError as error:
        if error.code != 401:
            raise
    print(f"Panel disponible en {values['DashboardUrl']}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("check", "package", "deploy", "publish", "outputs"))
    parser.add_argument("--region", default=os.getenv("AWS_REGION") or os.getenv("AWS_DEFAULT_REGION"))
    parser.add_argument("--profile")
    parser.add_argument("--stage", default="dev")
    parser.add_argument("--account")
    parser.add_argument("--ml-tenant", default="banco-demo")
    parser.add_argument("--frontend", choices=("demo", "authenticated"), default="demo")
    parser.add_argument("--monitor-analyzer")
    parser.add_argument("--monitor-tenant")
    parser.add_argument("--monitor-baseline")
    parser.add_argument("--monitor-model")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z][a-z0-9]{0,14}", args.stage):
        parser.error("--stage requiere 1 a 15 letras minúsculas y números, comenzando con letra.")
    tenant_pattern = r"[a-z0-9](?:[a-z0-9-]{0,18}[a-z0-9])?"
    if not re.fullmatch(tenant_pattern, args.ml_tenant):
        parser.error("--ml-tenant requiere 1 a 20 letras minúsculas, números o guiones internos.")
    if not args.region:
        parser.error("Indica --region o configura AWS_REGION.")
    monitor = {
        "monitorAnalyzer": args.monitor_analyzer, "monitorTenant": args.monitor_tenant,
        "monitorBaseline": args.monitor_baseline, "monitorModel": args.monitor_model,
    }
    if any(monitor.values()) and not all(monitor.values()):
        parser.error("El monitor nativo requiere los cuatro argumentos --monitor-*.")
    if args.monitor_tenant and args.monitor_tenant != args.ml_tenant:
        parser.error("--monitor-tenant debe coincidir con --ml-tenant.")
    for name in ("monitorTenant", "monitorBaseline", "monitorModel"):
        if monitor[name] and not re.fullmatch(tenant_pattern, monitor[name]):
            parser.error("El tenant, la línea base y el modelo deben ser identificadores de SageMaker.")
    environment = os.environ.copy()
    environment.update(AWS_REGION=args.region, AWS_DEFAULT_REGION=args.region, SLS_TELEMETRY_DISABLED="1")
    if args.profile:
        environment["AWS_PROFILE"] = args.profile
    stack = f"deepthinkers-bank-{args.stage}"
    if args.action in {"deploy", "publish"} and not args.account:
        parser.error("--account es obligatorio para confirmar la cuenta de destino.")
    if args.action != "package":
        account = aws(environment, "sts", "get-caller-identity", "--query", "Account", "--output", "text", capture=True).strip()
        if args.account and account != args.account:
            raise SystemExit(f"La identidad AWS corresponde a {account}; se esperaba {args.account}.")
        print(f"AWS verificado para la cuenta {account} en {args.region}.", flush=True)
    if args.action == "outputs":
        for key, value in sorted(outputs(environment, stack).items()):
            print(f"{key}={value}")
    if args.action in {"deploy", "publish"} and args.frontend == "demo":
        build_frontend(environment)
    if args.action in {"package", "deploy"}:
        directory = tempfile.mkdtemp(prefix=f"{stack}-")
        command = [
            "npx", "--yes", "serverless@3.40.0", args.action, "--config", "Serverless.yml",
            "--stage", args.stage, "--region", args.region, "--package", directory,
            f"--param=mlTenant={args.ml_tenant}",
        ]
        command.extend(f"--param={key}={value}" for key, value in monitor.items() if value)
        if all(monitor.values()):
            command.append("--param=monitorMode=enabled")
        if args.action == "deploy":
            run([*command[:3], "package", *command[4:]], environment)
        run(command, environment)
        print(f"Paquete en {directory}")
    if args.action in {"deploy", "publish"}:
        publish(environment, stack, args.frontend)


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as error:
        if error.stderr:
            print(error.stderr.strip(), flush=True)
        raise SystemExit(error.returncode) from None
