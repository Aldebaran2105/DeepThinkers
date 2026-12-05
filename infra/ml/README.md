# Operación de SageMaker desde la EC2

El modelo de este flujo estima propensión de demanda para planificación comercial. La suma de probabilidades estima cuántos clientes podrían demandar atención. El resultado individual queda restringido a los operadores de ML. Las decisiones de crédito siguen el proceso del banco.

## 1. Preparar la sesión y publicar la imagen

Entra en la EC2 por Session Manager o por el mecanismo autorizado por el equipo. Usa el perfil IAM de la instancia y abre la raíz del repositorio. Comprueba el ID de cuenta antes de continuar. Usa Python 3.12, Docker con el daemon activo, AWS CLI v2 y las cuotas de SageMaker de la región habilitadas.

```bash
aws sts get-caller-identity
read -rp "Región del stack: " AWS_REGION
read -rp "Nombre del stack desplegado: " STACK
read -rp "Identificador del tenant: " TENANT
output() {
  aws cloudformation describe-stacks --region "$AWS_REGION" --stack-name "$STACK" \
    --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue | [0]" --output text
}
BUCKET=$(output DataBucket)
ROLE=$(output SageMakerRoleArn)
REPOSITORY=$(output ModelRepositoryUri)
test "$TENANT" = "$(output MlTenant)"
REGISTRY="${REPOSITORY%%/*}"
TAG="dt-$(date -u +%Y%m%d%H%M%S)"
aws ecr get-login-password --region "$AWS_REGION" | docker login --username AWS --password-stdin "$REGISTRY"
docker build --platform linux/amd64 -t "$REPOSITORY:$TAG" infra/ml
docker push "$REPOSITORY:$TAG"
DIGEST=$(aws ecr describe-images --region "$AWS_REGION" --repository-name "${REPOSITORY#*/}" \
  --image-ids imageTag="$TAG" --query 'imageDetails[0].imageDigest' --output text)
IMAGE="$REPOSITORY@$DIGEST"
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -U boto3 -r infra/ml/requirements-container.txt
ml() {
  python infra/ml/operations.py --region "$AWS_REGION" --bucket "$BUCKET" --tenant "$TENANT" \
    --role "$ROLE" --image "$IMAGE" "$@"
}
```

Los valores de sesión anteriores identifican recursos. La instancia obtiene credenciales temporales mediante su perfil IAM. El operador necesita acceso a las salidas del stack, al prefijo de datos del tenant, a ECR para publicar la imagen, a las operaciones de SageMaker utilizadas aquí y a `iam:PassRole` limitado al rol del stack y al servicio SageMaker. El rol de ejecución del stack solo lee y escribe objetos en el prefijo ML de su tenant.

## 2. Recibir y preparar el ZIP

Coloca el ZIP recibido en `deploy_data/incoming/`, restringido al operador. Si necesitas conservar el original, calcula su hash, archívalo en el bucket de datos privado y registra la versión de S3. Mantén el prefijo de archivo fuera de los permisos del rol de entrenamiento cuando separe tu política de operador. Inspecciona el inventario, valida el origen y extrae su contenido aprobado en una carpeta de trabajo privada.

```bash
read -rp "Ruta local del ZIP recibido: " ZIP
ZIP_SHA=$(sha256sum "$ZIP" | cut -d' ' -f1)
aws s3 cp "$ZIP" "s3://$BUCKET/intake/$TENANT/$ZIP_SHA/original.zip" --region "$AWS_REGION" --only-show-errors
```

Un ZIP de datos requiere convertir sus tablas al contrato siguiente. Un ZIP de modelo entrenado queda en el archivo de ingreso hasta revisar el código, las dependencias, la procedencia y la validación temporal. Este contenedor consume el `model.tar.gz` generado por SageMaker y espera `model.joblib` con el contrato de `model.py`. Para migrar un artefacto entrenado con otra estructura, adapta el código de inferencia y verifica la equivalencia de los resultados antes de registrarlo. Usa versiones nuevas para conservar el modelo que ya funciona en EC2.

## 3. Entrenar y buscar hiperparámetros

Guarda estos archivos privados bajo `deploy_data/ml/` y reemplaza los nombres de ejemplo por las variables aprobadas por el banco.

- `schema.json` con listas `numeric` y `categorical`, por ejemplo `{"numeric":["ingreso_mensual"],"categorical":["producto"]}`.
- `history.csv` con cabecera y las variables del esquema más `as_of` (fecha de observación en UTC), `label_available_at` (momento real en que se conoció la etiqueta), `lot` (lote para evaluación) y `target` (demanda observada 0/1). Genera las observaciones mediante un corte point-in-time con la historia de Feature Store. Comprueba que cada fila represente una observación válida y que cada lote esté completo.
- `cohort.csv` con cabecera y solo las variables del esquema, una fila por cliente. Si el banco necesita asociar resultados, guarda el índice de fila y un identificador opaco aparte y limita su lectura al operador. Cada archivo de Batch Transform conserva el orden de su archivo de entrada correspondiente.

Los cortes de ejemplo usan la historia disponible antes de junio, validan cohortes de junio y julio y esperan hasta el corte indicado para que maduren sus etiquetas. Agosto queda reservado para confirmación. Si cambias los cortes para incluir agosto en la selección o ajuste, regístralo en la bitácora y considera agosto exploratorio. La evaluación agrupa por `as_of` y lote y calcula MAE de conteos sobre la suma redondeada de probabilidades. El preprocesamiento aprende solo del corte de entrenamiento y el artefacto ganador conserva ese ajuste. Para un entrenamiento individual, usa `ml train train-v1 --development history-v1` y registra con `--training train-v1`.

```bash
ml stage-development history-v1 --schema deploy_data/ml/schema.json --csv deploy_data/ml/history.csv \
  --train-before 2026-06-01 --tune-before 2026-08-01 --label-cutoff 2026-09-01
TUNING_JOB=$(ml tune tune-v1 --development history-v1 --trials 6 | python -c 'import json,sys; print(json.load(sys.stdin)["job"])')
aws sagemaker describe-hyper-parameter-tuning-job --region "$AWS_REGION" \
  --hyper-parameter-tuning-job-name "$TUNING_JOB" \
  --query '{estado:HyperParameterTuningJobStatus,mejor:BestTrainingJob.FinalHyperParameterTuningJobObjectiveMetric.Value}'
```

Cuando el estado sea `Completed`, revisa el MAE y la documentación del modelo, incluida la validación independiente y el uso aprobado, y registra el modelo seleccionado. Un modelo registrado para Batch Transform no levanta un endpoint permanente.

```bash
ml register demand-v1 --tuning tune-v1
```

## 4. Predecir y comparar la cohorte de 68 000

Ejecuta el lote después de validar la extracción de la cohorte. Usa `--expected-rows` en ambos comandos para una prueba sintética de tamaño distinto. Para otra cohorte utiliza un nombre nuevo.

```bash
ml stage-cohort cohort-v1 --development history-v1 --csv deploy_data/ml/cohort.csv
ml batch cohort-v1 --cohort cohort-v1 --model demand-v1
aws sagemaker wait transform-job-completed-or-stopped --region "$AWS_REGION" \
  --transform-job-name "dt-$TENANT-batch-cohort-v1"
ml drift cohort-v1 --cohort cohort-v1 --batch cohort-v1 --development history-v1
aws sagemaker wait processing-job-completed-or-stopped --region "$AWS_REGION" \
  --processing-job-name "dt-$TENANT-drift-cohort-v1"
aws s3 cp "s3://$BUCKET/ml/$TENANT/drift/cohort-v1/report.json" deploy_data/ml/report.json --region "$AWS_REGION"
```

El informe contiene el conteo, la demanda esperada, la probabilidad media y las distancias por variable respecto a la historia permitida. SageMaker Processing compara todas las filas y publica solo agregados. Usa KS para numéricas, distancia de variación total para categóricas y diferencia en proporción de faltantes. Los umbrales iniciales son 0,10 para distancia y 5 puntos porcentuales para faltantes. Valídalos con carteras históricas antes de usarlos como alertas de negocio. Para medir desempeño de predicción y recalcular el MAE se requieren etiquetas maduras. El bucket del frontend no recibe los datos ni las predicciones.

## 5. Habilitar Model Monitor si la cuenta ya tiene acceso

AWS cerró Model Monitor a clientes nuevos. Usa el informe de SageMaker Processing de la sección anterior para cualquier cuenta con SageMaker Processing habilitado. Las cuentas con acceso previo pueden añadir la ejecución programada siguiente. [Disponibilidad de Model Monitor](https://docs.aws.amazon.com/sagemaker/latest/dg/model-monitor-availability-change.html)

Obtén la URI regional de `sagemaker-model-monitor-analyzer` del registro administrado por AWS. Para las siguientes llamadas usa una instancia `ml.m5.xlarge` si es la que admite el analizador en tu región. [Contenedor preconstruido de Model Monitor](https://docs.aws.amazon.com/sagemaker/latest/dg/model-monitor-pre-built-container.html)

```bash
read -rp "URI regional del analizador de AWS: " ANALYZER
monitor() {
  python infra/ml/operations.py --region "$AWS_REGION" --bucket "$BUCKET" --tenant "$TENANT" \
    --role "$ROLE" --image "$IMAGE" --instance-type ml.m5.xlarge "$@"
}
ml batch reference-v1 --reference history-v1 --model demand-v1 --join-features
aws sagemaker wait transform-job-completed-or-stopped --region "$AWS_REGION" \
  --transform-job-name "dt-$TENANT-batch-reference-v1"
monitor native-baseline demand-v1 --development history-v1 --reference-batch reference-v1 --analyzer "$ANALYZER"
aws sagemaker wait processing-job-completed-or-stopped --region "$AWS_REGION" \
  --processing-job-name "dt-$TENANT-baseline-demand-v1"
monitor native-schedule demand-v1 --model demand-v1 --baseline demand-v1 --analyzer "$ANALYZER"
ml batch cohort-native-v1 --cohort cohort-v1 --model demand-v1 --join-features --capture
```

El baseline y los datos monitoreados conservan el mismo orden de características seguido por `p_demanda`, con columnas posicionales. La salida nativa queda en `ml/<tenant>/monitoring/`. La captura hace referencia a archivos privados en S3 y la programación diaria usa UTC. Usa la ruta bajo demanda para cohortes esporádicas y elimina programaciones nativas obsoletas con `aws sagemaker delete-monitoring-schedule` cuando termine su uso. [Captura de Batch Transform](https://docs.aws.amazon.com/sagemaker/latest/dg/model-monitor-data-capture-batch.html)
