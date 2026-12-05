# Reproducir BLB

## 1. Levantar el monolito en EC2

1. En **EC2 → Launch instance**, selecciona Ubuntu 22.04 LTS de 64 bits (x86), un volumen de al menos 30 GiB y un tipo con memoria suficiente para procesar el histórico, por ejemplo `m6i.xlarge`. Adjunta un perfil IAM con acceso a Session Manager y, si vas a ejecutar el paso 2 desde la instancia, permisos para los recursos que indica ese paso.
2. Comprueba que la instancia tenga acceso saliente a internet o a los servicios necesarios. En **EC2 → Instances → Connect → Session Manager**, abre la terminal. Mantén el puerto 8000 fuera de las reglas de entrada; el monolito se verifica desde la terminal de la instancia. [Conectar a EC2](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/connect.html)

En la terminal de EC2, instala Docker con el plugin Compose y clona el repositorio. [Instalar Docker en Ubuntu](https://docs.docker.com/engine/install/ubuntu/)

```bash
sudo apt-get update
sudo apt-get install -y ca-certificates curl git jq unzip
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
printf 'deb [arch=%s signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu jammy stable\n' "$(dpkg --print-architecture)" | sudo tee /etc/apt/sources.list.d/docker.list >/dev/null
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo systemctl enable --now docker
git clone https://github.com/Aldebaran2105/DeepThinkers.git
cd DeepThinkers
git rev-parse HEAD
sudo docker compose version
```

Coloca los cuatro CSV oficiales y `diccionario.xlsx` del reto en una carpeta privada accesible desde la EC2. Conserva los nombres originales. Copia los insumos a `datos/` y levanta el servicio.

```bash
read -rp "Ruta absoluta de la carpeta con los datos oficiales: " DATA_DIR
install -d -m 700 datos deploy_data
for name in entrenamiento.csv prueba.csv mapa_lotes_reto3.csv plantilla_envio_reto3.csv diccionario.xlsx; do
  test -s "$DATA_DIR/$name" || { printf 'Falta %s\n' "$name"; break; }
  install -m 600 "$DATA_DIR/$name" "datos/$name"
done
sudo env TADQ_PORT=127.0.0.1:8000 docker compose up -d --build --wait
curl -fsS http://127.0.0.1:8000/health
curl -fsS http://127.0.0.1:8000/uploads/status | jq -e '.missing == []'
```

Este contenedor ejecuta el monolito TADQ del repositorio. Para reproducir también el inicio de sesión y la red operativa del frontend, usa el backend compatible que expone `/api/v1/auth/login`, `/api/v1/branches`, `/api/v1/graph` y `/api/v1/dashboard/summary`. Ese backend se obtiene por separado.

## 2. Ejecutar SageMaker con los insumos del reto

Usa una terminal Bash con AWS CLI v2, Docker y `jq`. En la misma región, prepara un bucket S3 privado, un repositorio privado ECR y un rol de ejecución de SageMaker. El rol debe confiar en `sagemaker.amazonaws.com`, poder descargar la imagen, leer y listar los insumos, escribir las salidas del trabajo y publicar sus logs. La identidad que ejecuta estos comandos debe poder cargar los archivos a S3, publicar la imagen en ECR, crear y consultar el trabajo, y pasar ese rol con `iam:PassRole`. [Instalar AWS CLI v2](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html)

Desde la raíz del repositorio, introduce los nombres de los recursos. Coloca también `asignacion_sedes.csv` en la carpeta privada de insumos. Debe tener las columnas `ID_REGISTRO` e `ID_SEDE`, incluir diez sedes y asignar los 68.248 registros de prueba una sola vez.

```bash
read -rp "Región: " AWS_REGION
export AWS_REGION AWS_DEFAULT_REGION="$AWS_REGION" AWS_PAGER=
aws sts get-caller-identity
read -rp "Bucket privado S3: " BLB_BUCKET
read -rp "Nombre del repositorio ECR: " BLB_ECR
read -rp "ARN del rol de ejecución de SageMaker: " BLB_ROLE
read -rp "Ruta absoluta de la carpeta con los seis insumos: " DATA_DIR

BLB_RUN="blb-sedes-$(date -u +%Y%m%d%H%M%S)"
BLB_INPUT="s3://$BLB_BUCKET/ml/input/$BLB_RUN"
BLB_OUTPUT="s3://$BLB_BUCKET/ml/runs/$BLB_RUN"

(
  set -e
  for name in entrenamiento.csv prueba.csv mapa_lotes_reto3.csv plantilla_envio_reto3.csv diccionario.xlsx asignacion_sedes.csv; do
    test -s "$DATA_DIR/$name"
  done
  for name in entrenamiento.csv prueba.csv mapa_lotes_reto3.csv plantilla_envio_reto3.csv diccionario.xlsx asignacion_sedes.csv; do
    aws s3 cp "$DATA_DIR/$name" "$BLB_INPUT/$name" --only-show-errors
  done
)
aws s3 ls "$BLB_INPUT/"
```

Construye y publica la imagen, y recupera el digest para ejecutar esa versión exacta.

```bash
BLB_REPO=$(aws ecr describe-repositories --repository-names "$BLB_ECR" --query 'repositories[0].repositoryUri' --output text)
BLB_REGISTRY=${BLB_REPO%%/*}
aws ecr get-login-password | sudo docker login --username AWS --password-stdin "$BLB_REGISTRY"
sudo docker buildx build --platform linux/amd64 --provenance=false --sbom=false \
  --output type=image,push=true,oci-mediatypes=false \
  -f infra/ml/Dockerfile.frozen -t "$BLB_REPO:$BLB_RUN" .
BLB_DIGEST=$(aws ecr describe-images --repository-name "$BLB_ECR" --image-ids "imageTag=$BLB_RUN" --query 'imageDetails[0].imageDigest' --output text)
BLB_IMAGE="$BLB_REPO@$BLB_DIGEST"
sudo docker logout "$BLB_REGISTRY"
```

Crea el trabajo de Processing. La región debe tener cuota para una instancia `ml.m5.2xlarge`. [Parámetros de SageMaker Processing](https://docs.aws.amazon.com/cli/latest/reference/sagemaker/create-processing-job.html)

```bash
umask 077
BLB_JOB_FILE=$(mktemp)
jq -n --arg name "$BLB_RUN" --arg image "$BLB_IMAGE" --arg role "$BLB_ROLE" \
  --arg input "$BLB_INPUT/" --arg output "$BLB_OUTPUT/" '{
  ProcessingJobName: $name,
  RoleArn: $role,
  AppSpecification: {ImageUri: $image, ContainerArguments: ["--require-branches"]},
  NetworkConfig: {EnableNetworkIsolation: true},
  ProcessingResources: {ClusterConfig: {InstanceCount: 1, InstanceType: "ml.m5.2xlarge", VolumeSizeInGB: 30}},
  StoppingCondition: {MaxRuntimeInSeconds: 3600},
  ProcessingInputs: [{InputName: "data", S3Input: {
    S3Uri: $input, LocalPath: "/opt/ml/processing/input/data",
    S3DataType: "S3Prefix", S3InputMode: "File", S3DataDistributionType: "FullyReplicated"
  }}],
  ProcessingOutputConfig: {Outputs: (["report", "model"] | map(. as $part | {
    OutputName: $part,
    S3Output: {
      S3Uri: ($output + $part + "/"),
      LocalPath: ("/opt/ml/processing/output/" + $part),
      S3UploadMode: "EndOfJob"
    }
  }))}
}' > "$BLB_JOB_FILE"
aws sagemaker create-processing-job --cli-input-json "file://$BLB_JOB_FILE"
aws sagemaker wait processing-job-completed-or-stopped --processing-job-name "$BLB_RUN"
aws sagemaker describe-processing-job --processing-job-name "$BLB_RUN" \
  --query '{Estado:ProcessingJobStatus,Error:FailureReason}' --output table
aws s3 ls "$BLB_OUTPUT/report/"
```

Continúa cuando el estado sea `Completed` y aparezcan `portfolio.json` y `demanda_por_sede.csv`.

## 3. Compilar y publicar en Amplify

Usa Node.js 22.12 o posterior. En `infra/dashboard/src/api.ts`, revisa `baseUrl`: debe apuntar a la URL HTTPS del backend operativo compatible, incluyendo `/api/v1`. Permite el origen del frontend en el backend y usa una cuenta de prueba de ese servicio para verificar el acceso.

En la raíz del repositorio, compila el frontend. Para añadir los agregados de la corrida al despliegue, ejecuta el resto del bloque en la misma sesión que el paso 2 o recupera el valor de `BLB_OUTPUT`.

```bash
npm --prefix infra/dashboard ci
npm --prefix infra/dashboard run build

BLB_PUBLIC=infra/dashboard/dist/demo/sagemaker
BLB_REPORT=$(mktemp -d)
mkdir -p "$BLB_PUBLIC"
aws s3 cp "$BLB_OUTPUT/report/portfolio.json" "$BLB_REPORT/portfolio.json" --only-show-errors
aws s3 cp "$BLB_OUTPUT/report/demanda_por_sede.csv" "$BLB_PUBLIC/demanda-por-sede.csv" --only-show-errors
python3 - "$BLB_REPORT/portfolio.json" "$BLB_PUBLIC" <<'PY'
import csv
import json
import sys
from pathlib import Path

portfolio = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
out = Path(sys.argv[2])
with (out / "demanda-por-sede.csv").open(encoding="utf-8", newline="") as file:
    rows = list(csv.DictReader(file))
branches = [
    {
        "id_sede": row["ID_SEDE"],
        "clientes_asignados": int(row["CLIENTES_ASIGNADOS"]),
        "total_estimado": int(row["TOTAL_ESTIMADO"]),
    }
    for row in rows
]
assert len({branch["id_sede"] for branch in branches}) == len(branches) == 10
assert sum(branch["clientes_asignados"] for branch in branches) == portfolio["cohort_size"]
assert sum(branch["total_estimado"] for branch in branches) == portfolio["expected_count"]
summary = {
    **portfolio,
    "prediction_month": "2025-10",
    "assignment": "simulated",
    "branches": branches,
}
(out / "resumen.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
PY

python3 - <<'PY'
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

dist = Path("infra/dashboard/dist")
with ZipFile("BLB-Amplify.zip", "w", ZIP_DEFLATED) as archive:
    for file in sorted(dist.rglob("*")):
        if file.is_file():
            archive.write(file, file.relative_to(dist).as_posix())
PY
python3 -m zipfile -t BLB-Amplify.zip
```

1. En **Amplify → Create new app**, elige la opción para desplegar sin un repositorio Git. Indica `BLB` como nombre y `main` como rama. Para actualizar una aplicación que ya existe, abre esa rama y elige el despliegue manual.
2. En **Drag and drop**, sube `BLB-Amplify.zip` y espera a que el despliegue muestre **Deployed**. Usa la URL pública de la rama que aparece en Amplify. [Despliegue manual en Amplify](https://docs.aws.amazon.com/amplify/latest/userguide/manual-deploys.html)
3. Abre la URL, inicia sesión con la cuenta del backend operativo y verifica que cargue la red. Desde la terminal, verifica también los dos agregados.

```bash
read -rp "URL pública de Amplify, sin / final: " BLB_URL
curl -fsS "$BLB_URL/" >/dev/null
curl -fsS "$BLB_URL/demo/sagemaker/resumen.json" | jq -e '.branches | length == 10'
curl -fsS "$BLB_URL/demo/sagemaker/demanda-por-sede.csv" | head -n 3
```
