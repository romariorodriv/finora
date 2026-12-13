package com.finora.app.agents.tasks;

import com.finora.app.shared.error.ApiException;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.security.core.Authentication;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import java.time.Instant;
import java.util.*;

@RestController
@RequestMapping("/api/v1/agents/applications")
@Transactional
class ApplicationController {
    enum Mode { DISABLED, SIMULATION, CONTROLLED_LIVE }
    private final Consents consents;
    private final AgentTaskRepository tasks;
    private final Mode mode;
    static final String CHANNEL = "SIMULATION/v1 · Cooperativa Demo · formulario web local · préstamo personal";

    ApplicationController(Consents consents, AgentTaskRepository tasks,
                          @Value("${SARELA_ACTION_MODE:DISABLED}") Mode mode) {
        this.consents = consents;
        this.tasks = tasks;
        this.mode = mode;
    }

    record Review(UUID id, UUID source, String scope, Instant expiresAt, Instant authorizedAt,
                  Instant revokedAt, Instant intentAt, String state, String evidence, Instant resolvedAt) {}
    record Approval(String scope, boolean authorize) {}

    private Review view(CreditConsent c) {
        return new Review(c.id, c.source.id, c.scope, c.expiresAt, c.authorizedAt, c.revokedAt,
                c.intentAt, c.state(Instant.now()), c.evidence, c.resolvedAt);
    }

    @GetMapping
    List<Review> history(Authentication auth) {
        return consents.findTop50BySource_Owner_IdOrderByCreatedAtDesc(AgentTaskService.owner(auth))
                .stream().map(this::view).toList();
    }

    @GetMapping("/simulation")
    boolean available() { return mode == Mode.SIMULATION; }

    static String scope(AgentTask task) {
        var amount = task.objective.path("amount");
        var term = task.objective.path("term_months");
        if (!task.agentType.equals("credit") || task.status != TaskStatus.COMPLETED || task.memoryExcluded
                || !amount.isNumber() || amount.asDouble() <= 0 || amount.asDouble() > 1000000
                || amount.decimalValue().stripTrailingZeros().scale() > 2
                || !term.isIntegralNumber() || !term.canConvertToInt() || term.asInt() < 1 || term.asInt() > 120)
            throw conflict();
        return CHANNEL + " · S/ " + amount.decimalValue().stripTrailingZeros().toPlainString()
                + " · " + term.asInt() + " meses · una solicitud simulada sin consulta crediticia";
    }

    @PostMapping("/review/{source}")
    Review review(Authentication auth, @PathVariable String source) {
        if (!available()) throw conflict();
        var task = tasks.lockOwned(AgentTaskService.taskReference(source), AgentTaskService.owner(auth))
                .orElseThrow(AgentTaskService::notFound);
        var scope = scope(task);
        return view(consents.findBySource_Id(task.id).orElseGet(() -> {
            var c = new CreditConsent();
            c.source = task;
            c.scope = scope;
            c.createdAt = Instant.now();
            c.expiresAt = c.createdAt.plusSeconds(900);
            return consents.saveAndFlush(c);
        }));
    }

    @PostMapping("/{id}/decision")
    Review decide(Authentication auth, @PathVariable UUID id, @RequestBody Approval choice) {
        var c = consents.findByIdAndSource_Owner_Id(id, AgentTaskService.owner(auth))
                .orElseThrow(AgentTaskService::notFound);
        if (c.intentAt != null || c.revokedAt != null || !c.scope.equals(choice.scope)) throw conflict();
        var now = Instant.now();
        if (!choice.authorize) c.revokedAt = now;
        else {
            if (!available() || !c.state(now).equals("WAITING_FOR_CONSENT") || !scope(c.source).equals(c.scope))
                throw conflict();
            c.authorizedAt = now;
        }
        return view(c);
    }

    static ApiException conflict() {
        return new ApiException(409, "APPLICATION_BLOCKED", "Revisa el objetivo, el plazo y la autorización vigente.");
    }
}
