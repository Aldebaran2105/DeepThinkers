# BLB · Branch Load Balancer

BLB es el panel de planificación comercial del equipo DeepThinkers para Data League 2026. La idea es anticipar cuántos clientes podrían necesitar atención por un nuevo crédito de consumo y usar esa previsión para planificar la campaña. El gerente comercial puede revisar la demanda estimada, consultar el aforo por sede y calcular una propuesta de distribución de personal.

## El reto 3 de Data League 2026

El banco quiere anticipar el volumen de nuevos créditos para decidir cuánto personal y tiempo dedicar a su campaña. El objetivo de la competencia es estimar, para cada lote, cuántos clientes recibirán **al menos un desembolso de crédito de consumo durante octubre de 2025 en cualquier entidad financiera**. Cada cliente cuenta una vez. La suma de los 20 conteos estimados es el volumen esperado para la cartera de prueba.

| Insumo | Contenido y uso |
| --- | --- |
| Entrenamiento | Cortes de mayo a agosto de 2025 para desarrollar y evaluar el modelo con orden temporal. |
| Prueba | Información disponible al cierre de septiembre de 2025. Contiene 68.248 registros distribuidos en 20 lotes de tamaño similar. |
| `mapa_lotes_reto3.csv` | Relaciona cada `ID_REGISTRO` con su `ID_LOTE` para agregar el resultado. |
| `plantilla_envio_reto3.csv` | Plantilla de entrega con dos columnas, `ID_LOTE` y `TOTAL_ESTIMADO`, y una fila por lote de `L01` a `L20`. |

Kaggle usa el **error absoluto medio de los conteos por lote (MAE)**. Por ejemplo, si se estiman 720 clientes y el conteo real es 700, el error de ese lote es 20 clientes. El puntaje promedia los errores de los lotes evaluados. El ranking público usa 6 lotes y el ranking final usa los 14 reservados. Los 10 equipos mejor ubicados en el ranking final que cumplan las bases clasifican a la fase presencial.

## Cómo estimamos la demanda

- El historial se evalúa con cortes temporales. Las transformaciones y los calibradores se ajustan con la historia disponible para cada corte. Se distingue el desempeño retrospectivo, con embargo, LOMO y oráculo. Agosto conserva su valor confirmatorio mientras quede fuera de la selección.
- Los identificadores, el lote, la fecha y el orden quedan fuera de las variables predictoras. El mapa de lotes se usa únicamente para agregar conteos. La selección se hace por MAE de conteos y la puntuación individual se trata como un insumo de agregación.
- El flujo de AWS usa SageMaker Training y Automatic Model Tuning, y genera puntuaciones con Batch Transform. Feature Store conserva el historial de variables para consultas a un corte con Athena. SageMaker Model Monitor compara la distribución de la cartera con la referencia en cuentas habilitadas. SageMaker Processing cubre esa comparación bajo demanda en otras cuentas. [Operación de SageMaker](infra/ml/README.md)

La etiqueta del reto describe desembolsos observados en el mercado. En BLB la estimación sirve para dimensionar una campaña y el personal de atención. La decisión crediticia corresponde al proceso del banco.

## Del modelo a la operación de sedes

| Módulo | Qué hace |
| --- | --- |
| Demanda | Presenta el volumen esperado y una referencia para que el gerente planifique la atención. Las predicciones individuales quedan en almacenamiento privado y al panel operativo llega un agregado aprobado. |
| Aforo | Distingue sedes disponibles, con alta ocupación, completas o sobre el límite. EventBridge y Step Functions procesan observaciones de ticketería simuladas. El conector real depende del contrato del proveedor. |
| Personal | El algoritmo húngaro propone asignaciones para cubrir vacantes de cada sede y minimizar el costo de traslado, respetando la disponibilidad de personal. |
| Organizaciones | Una organización puede gestionar varias sedes. El panel operativo autentica con Cognito y restringe los datos a la organización correspondiente. DynamoDB guarda el estado y las propuestas. |

Hoy, **Entrar** abre la demo React sin credenciales. Usa datos sintéticos para mostrar los módulos. Los cambios simulados se mantienen durante la sesión del navegador. La variante operativa con Cognito se publica por separado para consultar datos autorizados.

## Código y puesta en marcha

- [Frontend](infra/dashboard/) · Vite, React, TypeScript y Tailwind.
- [Infraestructura](Serverless.yml) · S3 privado con CloudFront para el sitio, API Gateway y Lambda para la operación, y recursos de SageMaker para ML.
- [Despliegue desde EC2](README_EC2.md) · Terminal web de Session Manager, transferencia del código y publicación sin SSH.
- [Arquitectura operativa](README.md) · Configuración, Feature Store, integración de ticketería y costos.

El código y la demo se verificaron en local. El despliegue de la cuenta de destino y la integración del artefacto real del modelo siguen pendientes.
