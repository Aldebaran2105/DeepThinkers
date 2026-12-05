# Consultar resultados de SageMaker

Las dos URLs son públicas. Consúltalas con `GET`, sin JWT, credenciales AWS ni parámetros. Amplify Hosting sirve los agregados de la última corrida publicada de SageMaker Processing. Cada solicitud lee esa instantánea.

| Formato | URL | Uso |
| --- | --- | --- |
| JSON | [resumen.json](https://main.d3h9c297ghvmyw.amplifyapp.com/demo/sagemaker/resumen.json) | Integrar los totales y el desglose por sede en tu API. |
| CSV | [demanda-por-sede.csv](https://main.d3h9c297ghvmyw.amplifyapp.com/demo/sagemaker/demanda-por-sede.csv) | Descargar o importar las filas por sede. |

## Consumir desde tu API

Ejemplo para Node.js con `fetch`. La función devuelve la respuesta completa lista para usar.

```javascript
export async function consultarResultadosSageMaker() {
  const response = await fetch(
    "https://main.d3h9c297ghvmyw.amplifyapp.com/demo/sagemaker/resumen.json",
    {
      headers: { Accept: "application/json" },
      signal: AbortSignal.timeout(5000),
    },
  );

  if (!response.ok) {
    throw new Error(`Resultados de SageMaker no disponibles (HTTP ${response.status})`);
  }

  return response.json();
}
```

Prueba directa desde una terminal.

```bash
curl -fsS https://main.d3h9c297ghvmyw.amplifyapp.com/demo/sagemaker/resumen.json
curl -fsS https://main.d3h9c297ghvmyw.amplifyapp.com/demo/sagemaker/demanda-por-sede.csv -o demanda-por-sede.csv
```

## Campos del JSON

| Campo | Tipo | Qué representa |
| --- | --- | --- |
| `cohort_size` | entero | Clientes de la cartera evaluada. |
| `expected_count` | entero | Clientes que se estima recibirán al menos un desembolso de crédito de consumo durante el mes proyectado. |
| `as_of` | cadena ISO 8601 | Fecha de corte de los datos de la cartera. |
| `prediction_month` | cadena `AAAA-MM` | Mes proyectado. |
| `model_version` | cadena | Versión del modelo que generó los resultados. |
| `assignment` | cadena | `simulated` indica que la asignación de clientes a sedes es simulada. |
| `branches` | arreglo | Una fila por sede. |
| `branches[].id_sede` | cadena | Identificador de sede para cruzar con el catálogo de BLB. |
| `branches[].clientes_asignados` | entero | Clientes de la cartera asignados a esa sede. |
| `branches[].total_estimado` | entero | Clientes asignados que se estima recibirán al menos un desembolso. |

La corrida publicada usa el corte del 30 de septiembre de 2025 y estima **13.524 clientes con desembolso** sobre **68.248 clientes** en octubre de 2025. La suma de `branches[].total_estimado` coincide con `expected_count`. La suma de `branches[].clientes_asignados` coincide con `cohort_size`.

## Columnas del CSV

```csv
ID_SEDE,CLIENTES_ASIGNADOS,TOTAL_ESTIMADO
at,6824,1355
```

Las columnas equivalen a `id_sede`, `clientes_asignados` y `total_estimado` en el JSON. El archivo contiene diez filas de datos.
