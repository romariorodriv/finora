package com.finora.app.agents.tasks;


import com.fasterxml.jackson.databind.JsonNode;
import com.finora.app.shared.error.ApiException;
import org.springframework.data.domain.PageRequest;
import org.springframework.security.core.Authentication;
import org.springframework.web.bind.annotation.*;

import java.time.Instant;
import java.util.*;

@RestController
@RequestMapping("/api/v1/agents/tasks")
class ActivityController {
    private final AgentTaskRepository tasks;

    ActivityController(AgentTaskRepository tasks) { this.tasks = tasks; }

    record Card(UUID id, String agent, TaskStatus status, JsonNode objective, Instant createdAt, Instant updatedAt,
                int progress, JsonNode activity, String quality, boolean cancellable, boolean resumable, JsonNode result) {}

    private Card card(AgentTask task, boolean detail) {
        return new Card(task.id, task.agentType, task.status, task.objective, task.createdAt, task.updatedAt,
                task.progress, task.activity, task.result == null ? null : task.result.path("completion").asText(null),
                task.availableAt != null && task.status.allows(TaskStatus.CANCELLED),
                task.agentType.equals("credit") && !task.memoryExcluded && (task.result != null || task.status.isTerminal()),
                detail ? task.result : null);
    }

    @GetMapping
    List<Card> list(Authentication auth, @RequestParam(required = false) String agent,
                    @RequestParam(required = false) TaskStatus status, @RequestParam(defaultValue = "0") int page) {
        if (page < 0 || page > 5000) throw new ApiException(400, "PAGE", "Página inválida.");
        if (agent != null && !"credit".equals(agent)) return List.of();
        return tasks.browse(AgentTaskService.owner(auth), "credit", status == null ? List.of(TaskStatus.values()) :
                List.of(status), PageRequest.of(page, 12)).stream().map(t -> card(t, false)).toList();
    }

    @GetMapping("/{id}")
    Card get(Authentication auth, @PathVariable UUID id) {
        return card(tasks.findByIdAndOwner_Id(id, AgentTaskService.owner(auth))
                .filter(t -> "credit".equals(t.agentType)).orElseThrow(AgentTaskService::notFound), true);
    }
}
