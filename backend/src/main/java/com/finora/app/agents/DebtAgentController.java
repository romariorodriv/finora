package com.finora.app.agents;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.finora.app.agents.tasks.DurableTaskQueue;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.http.CacheControl;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.Authentication;
import org.springframework.web.bind.annotation.*;

@org.springframework.boot.autoconfigure.condition.ConditionalOnProperty(name="SARELA_INTERNAL_DEBT", havingValue="true")
@RestController
@RequestMapping({"/api/v1/agents/debt", "/api/agents/debt"})
public class DebtAgentController {
    private final DurableTaskQueue queue;
    private final ObjectMapper mapper;

    public DebtAgentController(DurableTaskQueue queue, ObjectMapper mapper) {
        this.queue = queue;
        this.mapper = mapper;
    }

    public record DebtItem(@NotBlank @Size(max=80) String label,
      @NotNull @DecimalMin(value="0",inclusive=false) @DecimalMax("10000000") java.math.BigDecimal balance,
      @DecimalMin("0") @DecimalMax("10000000") java.math.BigDecimal payment) {}
    public record Objective(@NotNull @Size(min=1,max=60) java.util.List<@NotNull @Valid DebtItem> debts,
      @DecimalMin("0") @DecimalMax("10000000") java.math.BigDecimal income,
      @DecimalMin("0") @DecimalMax("10000000") java.math.BigDecimal expenses) {}

    @PostMapping("/jobs")
    public ResponseEntity<?> start(Authentication auth, @Valid @RequestBody Objective body,
            @RequestHeader(value="Idempotency-Key", required=false) String requestKey) {
        ObjectNode objective = mapper.valueToTree(body);
        objective.put("research_only", true);
        return view(queue.enqueue(auth, "debt", objective, requestKey));
    }

    @GetMapping("/jobs/{id}")
    public ResponseEntity<?> status(Authentication auth, @PathVariable String id) {
        return view(queue.get(auth, "debt", id));
    }

    @DeleteMapping("/jobs/{id}")
    public ResponseEntity<?> cancel(Authentication auth, @PathVariable String id) {
        return view(queue.cancel(auth, "debt", id));
    }

    private static ResponseEntity<?> view(DurableTaskQueue.Job job) {
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(job);
    }
}
