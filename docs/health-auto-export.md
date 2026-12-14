# Health Auto Export: Apple Health → dashboard

Reemplaza al Atajo del paso 4c. La app
**Health Auto Export – JSON+CSV** (iPhone) lee Salud en segundo plano y manda los datos a la
API con una automatización "REST API". La báscula Cubitt sigue guardando en Salud; la app solo
los reenvía.

- **Endpoint:** `POST https://fitness.example.com/api/ingest/health-auto-export`
- **Autenticación:** el mismo token del Atajo (`Authorization: Bearer fdi_…`). Se crea o rota en
  **Settings → Apple Health** (se muestra una sola vez). Crear uno nuevo invalida el anterior,
  así que si el Atajo ya no se usa, no pasa nada.
- **Qué se guarda:** peso, % de grasa, IMC y masa magra (y energía en reposo si llega), en `body_metrics`
  (fuente `apple_health`, la misma que el Atajo), una fila por día. Todo lo demás (pasos, ritmo
  cardiaco, sueño, entrenamientos) se recibe pero **no** se guarda, para no duplicar lo que ya
  llega de Strava, Hevy y Ultrahuman; la respuesta lo lista en `ignored` y `workouts_ignored`.
- **Sin duplicados:** cada día es una sola fila por usuario. Reenviar los mismos días actualiza
  esa fila; una medición que no viene en el envío conserva el valor guardado.

## Configurar la automatización en el iPhone

1. Instala **Health Auto Export – JSON+CSV** y dale permiso de lectura a Salud para: *Weight &
   Body Mass*, *Body Fat Percentage*, *Body Mass Index* y *Lean Body Mass*.
   (Las automatizaciones pueden requerir la versión Premium de la app.)
2. En el dashboard: **Settings → Apple Health → Create token** (o *Rotate*). Copia el token.
3. En la app: **Export → Automated → New Automation**. Ponle nombre (p. ej. "Fitness dashboard")
   y elige el destino **REST API**.
4. Llena así:

   | Campo | Valor |
   |---|---|
   | URL | `https://fitness.example.com/api/ingest/health-auto-export` |
   | HTTP Headers | Key `Authorization`, Value `Bearer fdi_…` (la palabra `Bearer`, un espacio y el token) |
   | Data Type | **Health Metrics** |
   | Metrics | Solo las cuatro del paso 1. **No incluyas Resting Energy** (ver abajo) |
   | Export Format | **JSON** |
   | Export Version | **Version 2** |
   | Summarize Data | **Activado** (apagado, un envío de dos días pesó 19 MB y fue rechazado) |
   | Time Grouping | **Day** (un valor por día) |
   | Date Range | **Default** (ayer y hoy). No uses *Since Last Sync*: mandaría solo la parte del día desde el último envío. |
   | Sync Frequency | Cada **1 hora** (o 30 minutos) |
   | Batch Requests | Desactivado (el envío es pequeño; el servidor acepta hasta 20 MB) |
   | Request Timeout | El que trae por defecto |

5. Activa **Enabled** y toca **Update**.

Para que corra en segundo plano: iPhone desbloqueado de vez en cuando (iOS no deja leer Salud con
el teléfono bloqueado), **Background App Refresh** activado para la app y **Low Power Mode**
apagado. La frecuencia es la deseada, no garantizada: iOS decide cuándo la corre. Si quieres el
dato justo después de pesarte, abre Health Auto Export un momento después de cerrar Cubitt.

### Cargar el historial

Con *Date Range* en **Default** la app solo manda ayer y hoy, así que los pesos anteriores a la
configuración no llegan solos. Para cargarlos una vez: en la automatización cambia *Date Range* a
un rango largo (por ejemplo desde el 30 de junio de 2026 hasta hoy), deja todo lo demás igual,
haz que corra una vez (abre la app o usa la exportación manual) y regresa *Date Range* a
**Default**. Con *Summarize Data* activado es un valor por día, muy lejos del límite de 20 MB.
Reenviar días no duplica nada: cada día es una sola fila que se actualiza.

### Por qué no Resting Energy

Probado el 6 de diciembre de 2026: con *Summarize Data* activado, la app suma en un solo valor
diario la energía en reposo de la báscula Cubitt y la del Apple Watch (salieron 3,629 kcal en vez
de ~1,900). Con *Summarize Data* apagado, el Watch manda una lectura cada pocos segundos: 118,659
muestras y 19 MB en un envío de dos días, que el servidor rechaza. El endpoint sigue aceptando
`basal_energy_burned` por si algún día se manda solo el valor de la báscula.

## Comprobar que funciona

- En **Settings → Apple Health**, "Latest data" debe mostrar el día de tu último pesaje.
- Desde una computadora (con el token en `$TOKEN`):

  ```bash
  curl -sS -X POST https://fitness.example.com/api/ingest/health-auto-export \
    -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
    -d '{"data":{"metrics":[{"name":"weight_body_mass","units":"lb","data":[{"date":"2026-12-05 07:30:00 -0600","qty":151.2}]}]}}'
  ```

  Respuesta esperada: `{"accepted":1,"days_saved":1,"dates":["2026-12-05"],"ignored":[],"workouts_ignored":0}`.
  Ojo: esto sí guarda ese peso; vuelve a mandar tu peso real o deja que la app lo corrija en su
  siguiente envío.

Errores: `401` = falta el header o el token no es válido (¿se rotó?); `422` = el cuerpo no es el
JSON de la app o trae más de 100,000 muestras; `413` = envío de más de 20 MB (activa *Summarize
Data* y quita métricas). El motivo de un `422` queda en `docker compose logs api` (línea
`health-auto-export from … rejected`).

## Formato que se recibe

```json
{"data": {
  "metrics": [
    {"name": "weight_body_mass", "units": "kg",
     "data": [{"date": "2026-12-05 00:00:00 -0600", "qty": 68.1, "source": "Cubitt Health"}]}
  ],
  "workouts": []
}}
```

| Métrica de la app | Columna | Conversión |
|---|---|---|
| `weight_body_mass` | `weight_lb` | kg → lb; sin unidad o con otra se ignora |
| `body_fat_percentage` | `body_fat_pct` | 0.184 → 18.4 |
| `body_mass_index` | `bmi` | — |
| `lean_body_mass` | `lean_body_mass_lb` | kg → lb |
| `basal_energy_burned` | `basal_metabolic_rate` | kJ → kcal; lecturas sueltas del día se suman |

La fecha del día sale del desfase de cada muestra (`-0600`), no de UTC. Con varias mediciones el
mismo día queda la última. Ejemplo completo en `tests/fixtures/health_auto_export.json`.

Referencia del formato: [Export format](https://help.healthyapps.dev/en/health-auto-export/export-format),
[REST API](https://help.healthyapps.dev/en/health-auto-export/automations/rest-api).
