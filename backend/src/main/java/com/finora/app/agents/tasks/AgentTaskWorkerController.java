package com.finora.app.agents.tasks;

import com.fasterxml.jackson.databind.JsonNode;
import com.finora.app.shared.error.ApiException;
import jakarta.validation.Valid;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.CacheControl;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.List;
import java.util.UUID;

@RestController
@RequestMapping("/internal/v1/agent-tasks")
class AgentTaskWorkerController {
    private final DurableTaskQueue queue;
    private final byte[] key;

    AgentTaskWorkerController(DurableTaskQueue queue, @Value("${SARELA_TASK_WORKER_KEY:}") String key) {
        this.queue = queue;
        this.key = key.isBlank() ? new byte[0] : key.getBytes(StandardCharsets.UTF_8);
    }

    record Claim(@NotNull UUID worker, @NotNull @Size(min = 1, max = 32)
                 List<@NotNull @Pattern(regexp = "[a-z][a-z0-9_-]{0,39}") String> agents) {}
    record Heartbeat(@NotNull UUID worker, JsonNode activity) {}
    record ContextRequest(@NotNull UUID worker) {}
    record SaveResearch(@NotNull UUID worker, @NotNull UUID writeId, @Min(0) int revision,
                        @NotNull JsonNode state) {}
    record Complete(@NotNull UUID worker, @NotNull DurableTaskQueue.Outcome outcome,
                    JsonNode result, JsonNode activity, @Pattern(regexp = "[A-Z][A-Z0-9_]{0,39}") String errorCode) {}

    @PostMapping("/claim")
    ResponseEntity<DurableTaskQueue.Lease> claim(@RequestHeader(value = "X-Sarela-Task-Key", defaultValue = "") String supplied,
                                               @Valid @RequestBody Claim body) {
        authorize(supplied);
        var lease = queue.claim(body.worker(), body.agents());
        return lease == null ? ResponseEntity.noContent().build()
                : ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(lease);
    }

    @PostMapping("/{task}/runs/{run}/heartbeat")
    ResponseEntity<Void> heartbeat(@RequestHeader(value = "X-Sarela-Task-Key", defaultValue = "") String supplied,
                                   @PathVariable UUID task, @PathVariable UUID run, @Valid @RequestBody Heartbeat body) {
        authorize(supplied);
        queue.heartbeat(task, run, body.worker(), body.activity());
        return ResponseEntity.noContent().build();
    }

    @PostMapping("/{task}/runs/{run}/complete")
    ResponseEntity<Void> complete(@RequestHeader(value = "X-Sarela-Task-Key", defaultValue = "") String supplied,
                                  @PathVariable UUID task, @PathVariable UUID run, @Valid @RequestBody Complete body) {
        authorize(supplied);
        queue.complete(task, run, body.worker(),
                new DurableTaskQueue.Completion(body.outcome(), body.result(), body.activity(), body.errorCode()));
        return ResponseEntity.noContent().build();
    }

    @PostMapping("/{task}/runs/{run}/research")
    ResponseEntity<Void> saveResearch(@RequestHeader(value = "X-Sarela-Task-Key", defaultValue = "") String supplied,
                                      @PathVariable UUID task, @PathVariable UUID run,
                                      @Valid @RequestBody SaveResearch body) {
        authorize(supplied);
        queue.saveResearch(task, run, body.worker(), body.writeId(), body.revision(), body.state());
        return ResponseEntity.noContent().build();
    }

    @PostMapping("/{task}/runs/{run}/context")
    ResponseEntity<AgentMemoryService.Context> memoryContext(
            @RequestHeader(value = "X-Sarela-Task-Key", defaultValue = "") String supplied,
            @PathVariable UUID task, @PathVariable UUID run, @Valid @RequestBody ContextRequest body) {
        authorize(supplied);
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(queue.memoryContext(task, run, body.worker()));
    }

    @PostMapping("/{task}/runs/{run}/intent")
    ResponseEntity<DurableTaskQueue.Permit> intent(
            @RequestHeader(value = "X-Sarela-Task-Key", defaultValue = "") String supplied,
            @PathVariable UUID task, @PathVariable UUID run, @Valid @RequestBody ContextRequest body) {
        authorize(supplied);
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(queue.authorizeIntent(task, run, body.worker()));
    }

    private void authorize(String supplied) {
        if (key.length == 0 || !MessageDigest.isEqual(key, supplied.getBytes(StandardCharsets.UTF_8))) {
            throw new ApiException(401, "TASK_WORKER_AUTH_REQUIRED", "Credencial interna no válida.");
        }
    }
}
