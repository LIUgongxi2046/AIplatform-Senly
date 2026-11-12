export class SimulatedRunApi {
  run_id = "00000000-0000-4000-8000-000000000004";
  message_id = "00000000-0000-4000-8000-000000000005";
  kind = "delta";
  version = 1;
  cancelled = false;
  cancel_inputs = [];

  constructor(principal, environment, organization) {
    this.principal = principal;
    this.environment = environment;
    this.organization = organization;
  }

  reset(kind) {
    this.kind = kind;
    this.version = 1;
    this.cancelled = false;
    this.cancel_inputs = [];
  }

  view() {
    return {
      run_id: this.run_id,
      environment_id: this.environment,
      organization_id: this.organization,
      initiator_id: this.principal,
      manifest_id: "00000000-0000-4000-8000-000000000006",
      version: String(this.version),
      execution_state: this.cancelled ? "Cancelled" : "Running",
      business_state: {
        authority: "NOT_APPLICABLE",
        object_id: null,
        state: null,
        version: null,
        evidence_refs: [],
        not_applicable_reason: "SIMULATED当前Run版本验证",
      },
      metering_state: "Unknown",
      audit_state: "Pending",
      snapshot_sequence: this.cancelled ? "2" : this.version === 1 ? "0" : "1",
      cursor: this.cancelled
        ? "SIMULATED-cancelled"
        : this.version === 1
          ? "SIMULATED-initial"
          : "SIMULATED-event",
      created_at: "2026-11-11T00:00:00Z",
      deadline_at: "2026-11-12T00:00:00Z",
    };
  }

  handle(request, response) {
    const url = new URL(request.url, "http://127.0.0.1");
    const base = `/api/v1/runs/${this.run_id}`;
    response.setHeader("X-Senly-Environment", "SIMULATED");
    if (url.pathname === base) {
      response.setHeader("Content-Type", "application/json");
      response.end(JSON.stringify(this.view()));
      return true;
    }
    if (url.pathname === `${base}/snapshot`) {
      const version = this.version === 1 ? "1" : "2";
      response.setHeader("Content-Type", "application/json");
      response.end(
        JSON.stringify({
          run: this.view(),
          resources: [
            {
              object_id: this.message_id,
              resource_type: "message",
              version,
              result_ref: `SIMULATED-message-${version}`,
            },
          ],
        }),
      );
      return true;
    }
    if (url.pathname === `${base}/events`) {
      this.version = 2;
      response.writeHead(200, {
        "Content-Type": "text/event-stream",
        "Cache-Control": "no-store",
      });
      const event_type =
        this.kind === "delta" ? "message.delta" : "message.completed";
      const data =
        this.kind === "delta"
          ? {
              kind: "delta",
              message_id: this.message_id,
              part_index: 0,
              delta: "SIMULATED事件版本2",
            }
          : {
              kind: "resource_changed",
              object_id: this.message_id,
              resource_type: "message",
              version: "2",
              result_ref: "SIMULATED-message-2",
            };
      const event = {
        schema_version: "1.0.0",
        event_id: "00000000-0000-4000-8000-000000000007",
        event_type,
        run_id: this.run_id,
        environment_id: this.environment,
        organization_id: this.organization,
        sequence: "1",
        cursor: "SIMULATED-event",
        aggregate_version: "2",
        occurred_at: "2026-11-11T00:00:00Z",
        data,
      };
      response.write(
        `event: ${event_type}\ndata: ${JSON.stringify(event)}\n\n`,
      );
      return true;
    }
    if (url.pathname === `${base}/cancel`) {
      const chunks = [];
      request.on("data", (chunk) => chunks.push(chunk));
      request.on("end", () => {
        const input = JSON.parse(Buffer.concat(chunks).toString());
        this.cancel_inputs.push(input);
        response.setHeader("Content-Type", "application/json");
        if (input.expected_version !== String(this.version)) {
          response.writeHead(409);
          response.end(
            JSON.stringify({
              code: "VERSION_CONFLICT",
              request_id: this.principal,
              message: "SIMULATED当前Run版本冲突",
              recovery_action: "READ_CURRENT",
              retryable: false,
              related_refs: [],
            }),
          );
          return;
        }
        this.version++;
        this.cancelled = true;
        response.end(JSON.stringify({ run: this.view(), changed: true }));
      });
      return true;
    }
    const result =
      /^\/api\/v1\/results\/SIMULATED-(message|content)-([12])$/.exec(
        url.pathname,
      );
    if (!result) return false;
    const version = result[2];
    const completed = version === "2" && this.kind !== "delta";
    const content =
      result[1] === "message"
        ? {
            schema_version: "1.0.0",
            message_id: this.message_id,
            status: completed ? "Completed" : "Streaming",
            content_ref: `SIMULATED-content-${version}`,
            reference_ids: [],
            verified: completed,
            summary: completed ? "SIMULATED事件版本2" : null,
            next_part_index: version === "1" ? 0 : 1,
          }
        : {
            schema_version: "1.0.0",
            environment_id: this.environment,
            organization_id: this.organization,
            run_id: this.run_id,
            message_id: this.message_id,
            message_version: version,
            text: version === "1" ? "" : "SIMULATED事件版本2",
            next_part_index: version === "1" ? 0 : 1,
          };
    response.setHeader("Content-Type", "application/json");
    response.end(
      JSON.stringify({
        result_ref: `SIMULATED-${result[1]}-${version}`,
        schema_id: `urn:senly:lld:shared:1.0.0#/$defs/${result[1] === "message" ? "MessageResult" : "MessageContent"}`,
        schema_version: "1.0.0",
        content,
      }),
    );
    return true;
  }
}
