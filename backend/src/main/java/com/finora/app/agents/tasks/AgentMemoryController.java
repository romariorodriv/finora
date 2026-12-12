package com.finora.app.agents.tasks;

import jakarta.validation.Valid;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;
import org.springframework.http.CacheControl;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.Authentication;
import org.springframework.web.bind.annotation.*;

import java.math.BigDecimal;
import java.time.Instant;

@RestController
@RequestMapping("/api/v1/agents/memory")
class AgentMemoryController {
    private final AgentMemoryService memory;

    AgentMemoryController(AgentMemoryService memory) {
        this.memory = memory;
    }

    record PreferenceInput(@NotBlank @Size(max = 32) String value, boolean consent, @NotNull @Min(-1) Long version) {}
    record Recall(@NotBlank @Size(max = 40) String agent, @Size(max = 16) String purpose, BigDecimal amount,
                  @Size(max = 80) String text, Instant from, Instant to) {}

    @PostMapping("/context")
    ResponseEntity<?> context(Authentication auth, @Valid @RequestBody Recall input) {
        return privateView(memory.retrieve(auth, new AgentMemoryService.Query(
                input.agent(), input.purpose(), input.amount(), input.text(), input.from(), input.to())));
    }

    @GetMapping("/tasks/{id}")
    ResponseEntity<?> episode(Authentication auth, @PathVariable String id) {
        return privateView(memory.episode(auth, AgentTaskService.taskReference(id)));
    }

    @GetMapping("/tasks/{id}/working")
    ResponseEntity<?> working(Authentication auth, @PathVariable String id) {
        return privateView(memory.working(auth, AgentTaskService.taskReference(id)));
    }

    @DeleteMapping("/tasks/{id}")
    ResponseEntity<Void> excludeEpisode(Authentication auth, @PathVariable String id) {
        memory.excludeEpisode(auth, AgentTaskService.taskReference(id));
        return ResponseEntity.noContent().build();
    }

    @GetMapping("/preferences")
    ResponseEntity<?> preferences(Authentication auth, @RequestParam(defaultValue = "shared") String scope) {
        return privateView(memory.preferences(auth, scope));
    }

    @PutMapping("/preferences/{scope}/{kind}")
    ResponseEntity<?> remember(Authentication auth, @PathVariable String scope,
                               @PathVariable AgentMemoryService.PreferenceKind kind,
                               @Valid @RequestBody PreferenceInput input) {
        return privateView(memory.remember(auth, scope, kind, input.value(), input.consent(), input.version()));
    }

    @DeleteMapping("/preferences/{scope}/{kind}")
    ResponseEntity<Void> forget(Authentication auth, @PathVariable String scope,
                                @PathVariable AgentMemoryService.PreferenceKind kind) {
        memory.forget(auth, scope, kind);
        return ResponseEntity.noContent().build();
    }

    @GetMapping("/public-source")
    ResponseEntity<?> publicSource(Authentication auth, @RequestParam String url) {
        return privateView(memory.publicSource(auth, url));
    }

    private static ResponseEntity<?> privateView(Object value) {
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(value);
    }
}
