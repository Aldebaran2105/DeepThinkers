# Endpoints de BLB

## Presentación pública

| Método | URL | Contenido |
| --- | --- | --- |
| GET | [Panel BLB](https://main.d3h9c297ghvmyw.amplifyapp.com/) | Demo interactiva de BLB. |
| GET | [Resumen SageMaker en JSON](https://main.d3h9c297ghvmyw.amplifyapp.com/demo/sagemaker/resumen.json) | Total de cartera, versión del modelo y estimaciones por sede. |
| GET | [Demanda por sede en CSV](https://main.d3h9c297ghvmyw.amplifyapp.com/demo/sagemaker/demanda-por-sede.csv) | Diez sedes con clientes asignados y desembolsos estimados. |

Los archivos públicos corresponden a la corrida de SageMaker Processing `sedes-20261205193407`. El modelo estimó que 13.524 de los 68.248 clientes recibirían al menos un desembolso en octubre de 2025. La asignación a sedes es simulada. Los archivos son una instantánea y se actualizan al volver a publicarlos.

Cada push a `main` ejecuta el [workflow de Amplify](https://github.com/Aldebaran2105/DeepThinkers/actions/workflows/amplify.yml). El workflow compila Vite y conserva el resumen y el CSV ya publicados. El [JSON de versión](https://main.d3h9c297ghvmyw.amplifyapp.com/version.json) indica el commit publicado.

```bash
curl -fsS https://main.d3h9c297ghvmyw.amplifyapp.com/demo/sagemaker/resumen.json
curl -fsS https://main.d3h9c297ghvmyw.amplifyapp.com/demo/sagemaker/demanda-por-sede.csv
```

### Contrato de los resultados de SageMaker

Ambas rutas son `GET` públicas y responden `200 OK` sin cabecera `Authorization`, firma AWS ni parámetros. Sirven una instantánea de SageMaker Processing.

| Campo JSON | Tipo | Significado |
| --- | --- | --- |
| `cohort_size` | entero | Clientes incluidos en la cartera. |
| `expected_count` | entero | Clientes que se estima recibirán al menos un desembolso. |
| `as_of` | cadena ISO 8601 | Fecha de corte de los datos. |
| `prediction_month` | cadena `AAAA-MM` | Mes para el que se estimó la demanda. |
| `model_version` | cadena | Versión del modelo usado en la corrida. |
| `assignment` | cadena | `simulated` identifica la asignación simulada por sede. |
| `branches` | arreglo | Una fila por sede con `id_sede` (cadena), `clientes_asignados` (entero) y `total_estimado` (entero). |

El CSV contiene las mismas filas por sede, con el encabezado `ID_SEDE,CLIENTES_ASIGNADOS,TOTAL_ESTIMADO`. Usa `id_sede` o `ID_SEDE` para cruzar con tu catálogo de sedes.

## API operativa con JWT

URL base `https://9ps5h9q441.execute-api.us-east-1.amazonaws.com`. Envía `Authorization: Bearer <JWT>`. El backend valida `token_use=id` y usa `custom:tenant_id` para seleccionar la organización.

| Método | Ruta | Operación |
| --- | --- | --- |
| GET | `/branches` | Lista las sedes de la organización. |
| PUT | `/branches/{branch_id}` | Registra o actualiza una sede. |
| POST | `/allocations` | Genera y guarda una propuesta de asignación de personal. |
| GET | `/allocations/{allocation_id}` | Consulta una propuesta guardada. |
| GET | `/portfolio` | Consulta el último agregado publicado para la organización. |

La ejecución de SageMaker Processing, el modelo, los insumos y el bucket de datos requieren permisos AWS. La presentación consulta los agregados por Amplify Hosting.
