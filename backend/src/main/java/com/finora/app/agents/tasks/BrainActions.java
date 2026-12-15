package com.finora.app.agents.tasks;


import com.fasterxml.jackson.databind.ObjectMapper;
import com.finora.app.agents.tasks.BrainInterpreter.*;
import org.springframework.security.core.Authentication;
import org.springframework.stereotype.Service;

import java.time.*;
import java.util.*;

import static com.finora.app.agents.tasks.BrainInterpreter.Operation.*;

@Service
class BrainActions {
    private final AgentTaskRepository tasks;
    private final AgentMemoryService memory;
    private final DurableTaskQueue queue;
    private final ObjectMapper json;

    BrainActions(AgentTaskRepository tasks, AgentMemoryService memory, DurableTaskQueue queue, ObjectMapper json) {
        this.tasks = tasks;
        this.memory = memory;
        this.queue = queue;
        this.json = json;
    }

    record Answer(Operation operation, String agent, String reply, List<UUID> ids) {
        Answer(Operation operation, String agent, String reply, UUID... ids) {
            this(operation, agent, reply, List.of(ids));
        }
    }

    BrainInterpreter.Context context(Authentication auth, List<BrainTurn> history, BrainConversation chat, UUID selected) {
        var styles = memory.preferences(auth, "credit").stream()
                .filter(p -> p.kind().name().matches("PRESENTATION|INTERACTION"))
                .filter(p -> p.expiresAt() == null || p.expiresAt().isAfter(Instant.now()))
                .map(AgentMemoryService.Preference::value).toList();
        var owner = AgentTaskService.owner(auth);
        var draft = chat.draftCurrency == null ? null : new Draft(chat.draftAmount, chat.draftCurrency,
                chat.draftTerm, chat.draftPurpose);
        UUID id = selected != null ? selected : chat.creditTask;
        if (id == null) id = history.stream().filter(t -> "credit".equals(t.agent))
                .map(t -> t.view().taskIds()).filter(ids -> ids.size() == 1)
                .map(List::getFirst).findFirst().orElse(null);
        var task = id == null ? null : tasks.findByIdAndOwner_Id(id, owner)
                .filter(t -> !t.memoryExcluded && "credit".equals(t.agentType)).orElse(null);
        if (task == null) return new Context(null, null, null, 0, styles, null, null, draft, List.of(), null);
        return new Context(task.status.name(),
                task.objective.hasNonNull("amount") ? task.objective.path("amount").decimalValue() : null,
                task.objective.hasNonNull("term_months") ? task.objective.path("term_months").asInt() : null,
                task.result == null ? 0 : task.result.path("results").size(), styles,
                draft == null && task.id.equals(chat.creditTask) && chat.draftPurpose != null
                        ? chat.draftPurpose : task.objective.path("purpose").asText(null),
                task.objective.path("currency").asText("PEN"),
                draft, CreditContext.from(task.result), task.id);
    }

    Answer run(Authentication auth, BrainController.Chat input, Decision plan, BrainTurn last, Context context) {
        var agent = plan.agent();
        if (!queue.enabled(agent)) return new Answer(UNSUPPORTED, null, "Ese agente no está disponible.");
        return switch (plan.operation()) {
            case PURPOSE, EVIDENCE -> {
                if (context.source() == null || plan.reply() == null || owned(auth, context.source(), "credit").memoryExcluded)
                    throw AgentTaskService.notFound();
                yield new Answer(plan.operation() == PURPOSE ? PURPOSE : RESULT, "credit", plan.reply(), context.source());
            }
            case GENERAL -> new Answer(GENERAL, null, plan.reply() == null ? "¡Hola! Estoy aquí para ayudarte. ¿Qué tienes en mente?" : plan.reply());
            case UNSUPPORTED -> new Answer(UNSUPPORTED, null,
                    "Solo puedo investigar información pública. No realizo trámites, pagos ni seguimiento externo.");
            case CLARIFY -> plan.reply() == null ? clarify(agent) : new Answer(CLARIFY, agent, plan.reply());
            case CREATE -> create(auth, input, plan, null, null);
            case LIST, CANCEL, STATUS -> activity(auth, input, plan, last);
            case RESULT, CONTINUE, CHANGE -> recall(auth, input, plan, last, context);
        };
    }

    private Answer clarify(String agent) {
        if ("debt".equals(agent)) return new Answer(CLARIFY, agent,
                "¿Cuánto debes en soles? Para detallar varias deudas, cuotas e ingresos, abre Sarela Debt.");
        if ("credit".equals(agent)) return new Answer(CLARIFY, agent,
                "¿Qué monto necesitas en soles? También puedes indicar el plazo y el propósito.");
        return new Answer(CLARIFY, null, "¿Puedes contarme un poco más sobre lo que necesitas?");
    }

    private Answer activity(Authentication auth, BrainController.Chat input, Decision plan, BrainTurn last) {
        var owner = AgentTaskService.owner(auth);
        var statuses = plan.operation() == CANCEL || plan.pending()
                ? List.of(TaskStatus.QUEUED, TaskStatus.RUNNING, TaskStatus.WAITING_FOR_USER)
                : List.of(TaskStatus.values());
        var candidates = tasks.browse(owner, plan.agent() == null ? "credit" : plan.agent(), statuses, org.springframework.data.domain.PageRequest.of(0, 12));
        var matches = candidates
                .stream().filter(t -> plan.amount() == null ||
                        plan.amount().compareTo(t.objective.path("amount").decimalValue()) == 0)
                .map(t -> t.id).toList();
        if (plan.operation() == LIST) return new Answer(LIST, plan.agent(),
                matches.isEmpty() ? "No encontré tareas con ese filtro." : "Estas son tus tareas más recientes.", matches);
        UUID id = input.taskId();
        if (id == null && plan.operation() == CANCEL && candidates.size() == 12)
            return choose(candidates.stream().map(t -> t.id).toList());
        if (id == null && plan.operation() == STATUS && last != null && last.view().taskIds().size() == 1
                && matches.contains(last.view().taskIds().getFirst())) id = last.view().taskIds().getFirst();
        if (id == null && matches.size() != 1) return choose(matches);
        var task = owned(auth, id == null ? matches.getFirst() : id, plan.agent());
        if (plan.operation() == STATUS)
            return new Answer(STATUS, task.agentType, "Aquí tienes el estado de la tarea.", task.id);
        if (!input.message().strip().matches("(?iu)^(?:por favor[, ]+)?(?:cancela|cancelar|detén|deten|detener)\\b.*")
                || !task.status.allows(TaskStatus.CANCELLED) || task.availableAt == null)
            return new Answer(STATUS, task.agentType, "No he cancelado esta tarea. Revisa su estado.", task.id);
        queue.cancel(auth, task.agentType, task.id.toString().replace("-", ""));
        return new Answer(CANCEL, task.agentType, "Tarea cancelada.", task.id);
    }

    private AgentTask owned(Authentication auth, UUID id, String agent) {
        return tasks.findByIdAndOwner_Id(id, AgentTaskService.owner(auth))
                .filter(t -> queue.enabled(t.agentType)).filter(t -> agent == null || t.agentType.equals(agent)).orElseThrow(AgentTaskService::notFound);
    }

    private Answer choose(List<UUID> ids) {
        return new Answer(CLARIFY, null, ids.isEmpty() ? "No encontré una tarea que coincida. Revisa Actividad."
                : "¿A cuál te refieres? Elige una tarea para continuar.", ids);
    }

    private Answer recall(Authentication auth, BrainController.Chat input, Decision plan, BrainTurn last, Context context) {
        UUID id = input.taskId();
        if (id == null && last != null && !plan.yesterday() && !plan.latest()
                && last.view().taskIds().size() == 1 && (plan.agent() == null || plan.agent().equals(last.agent))
                && (plan.amount() == null || plan.operation() == CHANGE))
            id = last.view().taskIds().getFirst();
        if (id == null && !plan.yesterday() && !plan.latest()
                && (plan.agent() == null || "credit".equals(plan.agent()))
                && (plan.operation() == CHANGE || plan.amount() == null && plan.purpose() == null))
            id = context.source();
        if (id == null) {
            var today = LocalDate.now(ZoneId.of("America/Lima")).atStartOfDay(ZoneId.of("America/Lima"));
            var agents = plan.agent() == null ? List.of("credit") : List.of(plan.agent());
            List<AgentMemoryService.Match> matches = new ArrayList<>();
            for (var agent : agents) {
                boolean filter = agent.equals("credit") && plan.operation() != CHANGE;
                var query = new AgentMemoryService.Query(agent, filter ? plan.purpose() : null,
                        filter ? plan.amount() : null, null, plan.yesterday() ? today.minusDays(1).toInstant() : null,
                        plan.yesterday() ? today.toInstant().minusNanos(1000) : null);
                matches.addAll(memory.retrieve(auth, query).candidates());
            }
            matches.sort(Comparator.comparing(AgentMemoryService.Match::createdAt).reversed());
            if (matches.isEmpty() || matches.size() > 1 && !plan.latest())
                return choose(matches.stream().map(AgentMemoryService.Match::taskId).toList());
            id = matches.getFirst().taskId();
        }
        var task = owned(auth, id, plan.agent());
        var episode = memory.episode(auth, id);
        if (plan.operation() == RESULT || !task.status.isTerminal() && task.result == null) {
            String reply = episode.task().result() == null ? "Esta tarea aún no tiene un resultado disponible."
                    : "PARTIAL".equals(episode.quality()) ? "Encontré un resultado parcial." : "Recuperé el resultado guardado.";
            return new Answer(RESULT, task.agentType, reply, id);
        }
        if (!task.agentType.equals("credit")) return clarify("debt");
        return create(auth, input, plan, task, task.id.equals(context.source()) ? context.purpose() : null);
    }

    private Answer create(Authentication auth, BrainController.Chat input, Decision plan, AgentTask source, String purpose) {
        String agent = source == null ? plan.agent() : source.agentType;
        if (agent == null || source == null && plan.amount() == null) return clarify(agent);
        var objective = json.createObjectNode().put("research_only", true);
        if (agent.equals("credit")) {
            objective.put("currency", "PEN");
            if (source != null) {
                for (String field : List.of("amount", "purpose", "term_months"))
                    if (source.objective.hasNonNull(field)) objective.set(field, source.objective.get(field));
            }
            if (plan.amount() != null) objective.put("amount", plan.amount());
            if (plan.term() != null) objective.put("term_months", plan.term());
            if (purpose != null) objective.put("purpose", purpose);
            if (plan.purpose() != null) objective.put("purpose", plan.purpose());
        } else if (agent.equals("debt")) {
            objective.putArray("debts").addObject().put("label", "Saldo declarado").put("balance", plan.amount());
        } else return clarify(null);
        var job = queue.enqueue(auth, agent, objective, "brain:" + input.conversationId() + ":" + input.requestId(),
                source == null ? null : source.id);
        return new Answer(plan.operation(), agent, agent.equals("credit")
                ? "Delegué la investigación a Sarela Credit." : "Envié el saldo a Sarela Debt para su análisis.",
                AgentTaskService.taskReference(job.id()));
    }
}
