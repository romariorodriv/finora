package com.finora.app.agents.tasks;

import com.finora.app.gmail.security.TokenCipher;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.security.core.Authentication;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import java.time.Instant;
import java.util.*;

@RestController
@RequestMapping("/api/v1/agents/requirements")
@Transactional
class PrivateRequirementController {
    private final AgentTaskRepository tasks;
    private final TokenCipher cipher;
    private final int days;

    PrivateRequirementController(AgentTaskRepository tasks,
            @Value("${SARELA_REQUIREMENT_KEY:}") String key,
            @Value("${SARELA_REQUIREMENT_DAYS:7}") int days) {
        this.tasks = tasks;
        cipher = key.strip().length() >= 32 ? new TokenCipher(key) : null;
        this.days = Math.clamp(days, 1, 30);
    }

    enum Employment { DEPENDENT, INDEPENDENT }
    record Choice(Employment employment, boolean remember) {}
    record Answer(UUID task, Employment employment, Instant until) {}

    private boolean required(AgentTask task) {
        if (cipher == null || task.memoryExcluded || task.status != TaskStatus.COMPLETED
                || !"credit".equals(task.agentType) || task.result == null) return false;
        for (var item : task.result.path("results")) {
            for (var form : item.path("observed_forms")) {
                if (!"PUBLIC_PURPOSE_VERIFIED".equals(form.path("verification_status").asText())
                        || !Set.of("CREDIT_PREQUALIFICATION","CREDIT_APPLICATION","CREDIT_EVALUATION")
                        .contains(form.path("kind").asText())) continue;
                for (var field : form.path("required_fields"))
                    if ("employment".equals(field.asText())) return true;
            }
        }
        return false;
    }

    private Answer answer(AgentTask task) {
        if (task.employmentExpiry == null || !task.employmentExpiry.isAfter(Instant.now()))
            return new Answer(task.id, null, null);
        var plain = cipher.decrypt(task.employmentCipher);
        String prefix = task.id + "/";
        if (!plain.startsWith(prefix)) throw ApplicationController.conflict();
        return new Answer(task.id, Employment.valueOf(plain.substring(prefix.length())), task.employmentExpiry);
    }

    @GetMapping
    List<Answer> list(Authentication auth, @RequestParam(required=false) String task) {
        var owner = AgentTaskService.owner(auth);
        if (cipher == null) return List.of();
        if (task == null) return tasks.savedData(owner, Instant.now()).stream().map(this::answer).toList();
        return tasks.findByIdAndOwner_Id(AgentTaskService.taskReference(task), owner)
                .filter(this::required).map(this::answer).stream().toList();
    }

    @PutMapping("/{task}")
    Answer store(Authentication auth, @PathVariable UUID task, @RequestBody Choice choice) {
        var source = owned(auth, task);
        if (!choice.remember || choice.employment == null || !required(source)) throw ApplicationController.conflict();
        source.employmentCipher = cipher.encrypt(task + "/" + choice.employment.name());
        source.employmentExpiry = Instant.now().plusSeconds(days * 86400L);
        return answer(source);
    }

    @DeleteMapping("/{task}")
    void forget(Authentication auth, @PathVariable UUID task) {
        var source = owned(auth, task);
        source.employmentCipher = null;
        source.employmentExpiry = null;
    }

    private AgentTask owned(Authentication auth, UUID task) {
        return tasks.lockOwned(task, AgentTaskService.owner(auth)).orElseThrow(AgentTaskService::notFound);
    }

    @Scheduled(fixedDelay=3600000)
    public void purge() { tasks.purgePrivateData(Instant.now()); }
}
