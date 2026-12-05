# Incident agent traces (OpenTelemetry GenAI)

The Mistral incident agent emits OpenTelemetry traces following the
[GenAI semantic conventions](https://github.com/open-telemetry/semantic-conventions-genai).
Each incident gives one trace with two spans:

- `invoke_agent incident_agent`: the whole analysis. Carries `incident.drone_id`,
  `incident.sim_ts` (simulated seconds), `incident.threat`, `incident.proposed_action` (what the
  model asked for), `incident.action` (what the station kept) and `incident.route_replaced`.
- `chat <model>`: the call to Mistral. Carries `gen_ai.request.model`, `gen_ai.response.model`,
  `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, `gen_ai.response.finish_reasons`.

A failed call sets the span status to error and `error.type` to `timeout`, the HTTP status code,
`malformed_answer` or the httpx exception name. The stub agent is not traced.

## Run it

1. Start the collector (Docker must be running). It reads the `CLICKHOUSE_*` settings from
   `sim/.env`, the same ones the telemetry store uses:

   ```sh
   otel/run-collector.sh
   ```

   It listens on `http://localhost:4318` and, on first start, creates the `otel_traces` table
   in `CLICKHOUSE_DATABASE`. Leave it running; Ctrl-C stops it.

2. Tell the simulation where the collector is, in `sim/.env` or the shell:

   ```sh
   OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318
   # Optional: also record the prompt and the model's answer on the chat span.
   OTEL_INSTRUMENTATION_GENAI_CAPTURE_CONTENT=SPAN_ONLY
   ```

   Without `OTEL_EXPORTER_OTLP_ENDPOINT` nothing is exported. The standard `OTEL_*` variables
   (`OTEL_SERVICE_NAME`, `OTEL_RESOURCE_ATTRIBUTES`, `OTEL_EXPORTER_OTLP_HEADERS`, ...) apply;
   the service name defaults to `operator-station`.

3. Run a scenario with the Mistral agent, then query:

   ```sql
   SELECT
       Timestamp,
       SpanAttributes['gen_ai.response.model'] AS model,
       toUInt32OrZero(SpanAttributes['gen_ai.usage.input_tokens']) AS input_tokens,
       toUInt32OrZero(SpanAttributes['gen_ai.usage.output_tokens']) AS output_tokens,
       Duration / 1e9 AS seconds,
       StatusCode
   FROM otel_traces
   WHERE SpanAttributes['gen_ai.operation.name'] = 'chat'
   ORDER BY Timestamp DESC
   LIMIT 20;
   ```

   The `incident.*` attributes are on the parent span: join on `TraceId` to get them on the
   same row.
