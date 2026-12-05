# Ejecutar el modelo congelado de BLB en SageMaker

BLB usa **EBM + RFF con mediana acotada** (`ebm_cap`), el candidato principal congelado del repo. En la evaluación histórica comparable obtuvo MAE de conteos de 122,80 en rolling y 179,63 con embargo frente a 126,07 y 189,00 de `v7_full`. Son métricas históricas. [Estrategia de entrega](../../reports/final_competitive_research/submission_strategy.md)

El trabajo de **SageMaker Processing** ejecuta el ajuste congelado, la estimación de la cartera completa, la agregación de 20 lotes y la comparación de distribución contra el histórico. La corrección RFF requiere observar la cohorte completa, por lo que se ejecuta junta. El historial de mayo a agosto se usa para el ajuste final de inferencia después de congelar la selección. No se vuelve a usar agosto para elegir o ajustar hiperparámetros ni se reporta el ajuste final como confirmación. El flujo separa los identificadores y lotes de las variables predictoras. No registra un endpoint, ni envía archivos a Kaggle. Los scripts del flujo genérico anterior quedan en el historial de Git.

## 1. Confirmar cuenta y obtener rutas

Entra a la terminal de la EC2 mediante [Cloud9 o Session Manager](../../README_EC2.md). Desde la raíz del repo y con las variables de esa guía, ejecuta:

```bash
python3 infra/aws/deploy.py check --region "$AWS_REGION" --account "$DT_ACCOUNT"
export DT_STACK="deepthinkers-bank-$DT_STAGE"
output() {
  aws cloudformation describe-stacks --region "$AWS_REGION" --stack-name "$DT_STACK" \
    --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue | [0]" --output text
}
DT_BUCKET=$(output DataBucket)
DT_TENANT=$(output MlTenant)
DT_REPOSITORY=$(output ModelRepositoryUri)
DT_OPERATIONS_TABLE=$(output OperationsTable)
export DT_DATASET=reto3-v1
DT_INPUT="s3://$DT_BUCKET/ml/$DT_TENANT/input/$DT_DATASET/"
printf 'Subir los cinco archivos a %s\n' "$DT_INPUT"
```

## 2. Subir los cinco archivos

En **AWS Console → S3 → Buckets**, abre el bucket devuelto como `DataBucket` y crea la ruta `ml/<MlTenant>/input/reto3-v1/`. Selecciona **Upload** dentro de esa carpeta. Con el tenant de ejemplo, la ruta es **`s3://<DataBucket>/ml/banco-demo/input/reto3-v1/`**.

| Nombre exacto | Contenido |
| --- | --- |
| `entrenamiento.csv` | Histórico etiquetado de mayo a agosto de 2025. |
| `prueba.csv` | 68.248 registros al 30 de septiembre de 2025. |
| `mapa_lotes_reto3.csv` | Relación de registros con sus lotes oficiales. |
| `plantilla_envio_reto3.csv` | Plantilla oficial de 20 lotes. |
| `diccionario.xlsx` | Diccionario oficial. Es Excel. |

Mantén el bloqueo de acceso público. Los archivos crudos deben quedar fuera de Git, del bucket de CloudFront y de los logs. Cuando cambies un archivo, publica la revisión en una carpeta nueva, por ejemplo `reto3-v2`. Conserva intacta la carpeta de una corrida que ya empezó.

Si los archivos ya están en una carpeta privada de la EC2, usa este bloque en lugar de subirlos mediante la consola. El chequeo de la cuenta precede a la carga.

```bash
read -rp "Carpeta privada con los cinco archivos: " DT_DATA_DIR
if python3 infra/aws/deploy.py check --region "$AWS_REGION" --account "$DT_ACCOUNT"; then
  for filename in entrenamiento.csv prueba.csv mapa_lotes_reto3.csv plantilla_envio_reto3.csv diccionario.xlsx; do
    aws s3 cp "$DT_DATA_DIR/$filename" "$DT_INPUT$filename" --region "$AWS_REGION" --only-show-errors || break
  done
fi
```

## 3. Construir la imagen y lanzar SageMaker

Instala Docker en la EC2 según la [guía de despliegue](../../README_EC2.md#6-preparar-el-modelo-en-sagemaker). Ejecuta los comandos siguientes desde la raíz del repo y con una revisión de Git limpia. Docker usa un contexto que excluye los datos privados.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install 'boto3>=1.39,<2'
frozen() {
  python infra/ml/run_frozen.py --region "$AWS_REGION" --account "$DT_ACCOUNT" --stage "$DT_STAGE" "$@"
}
frozen check "$DT_DATASET"
```

Si el inventario está completo, construye y publica la imagen. Usa el digest de ECR para ejecutar el modelo con una versión exacta del contenedor. No se necesita un archivo de modelo entrenado previo.

```bash
DT_TAG="$(git rev-parse --short HEAD)-$(date -u +%Y%m%d%H%M%S)"
DT_REGISTRY=$(printf '%s\n' "$DT_REPOSITORY" | cut -d/ -f1)
DT_ECR_NAME=$(printf '%s\n' "$DT_REPOSITORY" | cut -d/ -f2-)
docker build --platform linux/amd64 -f infra/ml/Dockerfile.frozen -t "$DT_REPOSITORY:$DT_TAG" .
aws ecr get-login-password --region "$AWS_REGION" | docker login --username AWS --password-stdin "$DT_REGISTRY"
docker push "$DT_REPOSITORY:$DT_TAG"
DT_DIGEST=$(aws ecr describe-images --region "$AWS_REGION" --repository-name "$DT_ECR_NAME" \
  --image-ids imageTag="$DT_TAG" --query 'imageDetails[0].imageDigest' --output text)
DT_IMAGE="$DT_REPOSITORY@$DT_DIGEST"
DT_RUN="reto3-$(date -u +%Y%m%d-%H%M%S)"
printf 'Corrida: %s\n' "$DT_RUN"
frozen start "$DT_DATASET" "$DT_RUN" --image "$DT_IMAGE" --wait
```

Si cierras la terminal después de enviar la corrida, recupera las variables y ejecuta `frozen status "$DT_RUN" --wait` con el mismo nombre. También puedes abrir **SageMaker AI → Processing → Processing jobs**. El comando espera estado `Completed` y valida los archivos de salida. Una corrida nueva necesita un nombre nuevo. La configuración predeterminada usa una instancia `ml.m5.2xlarge` durante hasta una hora. Consulta la cuota regional de Processing antes de iniciar el trabajo.

## 4. Revisar y publicar el agregado

Los resultados quedan en `s3://<DataBucket>/ml/<MlTenant>/runs/<corrida>/`.

| Archivo | Contenido |
| --- | --- |
| `report/submission.csv` | Conteos validados de `L01` a `L20`. |
| `report/portfolio.json` | Agregado listo para revisión. |
| `report/drift.json` | Deriva por variable, faltantes y tamaño de las cohortes. |
| `report/manifest.json` | Versión y huellas de datos, configuración y resultado. |
| `model/model.joblib` | Modelo ajustado para esta corrida. |

Después de revisar y aprobar el agregado, publícalo para el tenant del panel operativo. La demo pública sigue con datos sintéticos.

```bash
DT_RESULTS="s3://$DT_BUCKET/ml/$DT_TENANT/runs/$DT_RUN/report/"
DT_REVIEW=$(mktemp -d)
aws s3 cp "${DT_RESULTS}portfolio.json" "$DT_REVIEW/portfolio.json" --region "$AWS_REGION" --only-show-errors
aws s3 cp "${DT_RESULTS}drift.json" "$DT_REVIEW/drift.json" --region "$AWS_REGION" --only-show-errors
python infra/aws/publish_portfolio.py --table "$DT_OPERATIONS_TABLE" --tenant "$DT_TENANT" \
  --region "$AWS_REGION" "$DT_REVIEW/portfolio.json"
```

El comando de publicación requiere `dynamodb:PutItem` para la partición del tenant. Si existe un resumen con el mismo corte o uno posterior, la condición de DynamoDB protege el valor publicado.
