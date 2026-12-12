package com.finora.app.agents.tasks;

import com.fasterxml.jackson.databind.JsonNode;
import com.finora.app.auth.UserRepository;
import com.finora.app.shared.error.ApiException;
import org.springframework.data.domain.PageRequest;
import org.springframework.security.core.Authentication;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.List;
import java.util.UUID;
import java.util.regex.Pattern;

/** Persists task state and history for the owner resolved by Spring Security. */
@Service
@Transactional(readOnly = true)
public class AgentTaskService {
    private static final Pattern AGENT_TYPE = Pattern.compile("[a-z][a-z0-9_-]{0,39}");
    private final AgentTaskRepository tasks;
    private final AgentTaskRunRepository runs;
    private final AgentTaskEventRepository events;
    private final UserRepository users;

    AgentTaskService(AgentTaskRepository tasks, AgentTaskRunRepository runs, AgentTaskEventRepository events,
                     UserRepository users) {
        this.tasks = tasks;
        this.runs = runs;
        this.events = events;
        this.users = users;
    }

    public record TaskView(UUID id, String agentType, JsonNode objective, TaskStatus status, int priority, int progress,
                           Instant createdAt, Instant updatedAt, Instant startedAt, Instant completedAt,
                           UUID parentTaskId, JsonNode result) {}
    public record RunView(UUID id, int attempt, TaskStatus status, Instant startedAt, Instant finishedAt) {}
    public record EventView(long id, UUID runId, String type, TaskStatus status, int progress, Instant createdAt) {}

    @Transactional
    public TaskView create(Authentication auth, String agentType, JsonNode objective, int priority, UUID parentTaskId) {
        Long owner = owner(auth);
        if (agentType == null || !AGENT_TYPE.matcher(agentType).matches() || priority < 0 || priority > 9
                || !validObject(objective, 16_384) || objective.isEmpty()) {
            throw new ApiException(400, "INVALID_TASK", "El objetivo, agente o prioridad no es válido.");
        }
        // Account deletion locks this same user before removing the identity.
        var user = users.locked(owner).orElseThrow(AgentTaskService::unauthenticated);
        if (parentTaskId != null && !tasks.existsByIdAndOwner_Id(parentTaskId, owner)) throw notFound();
        AgentTask task = tasks.save(new AgentTask(user, agentType, objective, (short) priority,
                parentTaskId, Instant.now()));
        events.save(new AgentTaskEvent(task, null, AgentTaskEvent.Type.CREATED));
        return view(task);
    }

    public TaskView get(Authentication auth, UUID id) {
        return view(find(id, owner(auth)));
    }

    public List<TaskView> history(Authentication auth, int page, int size) {
        return tasks.findByOwner_IdOrderByCreatedAtDescIdDesc(owner(auth), page(page, size)).stream()
                .map(AgentTaskService::view).toList();
    }

    public List<RunView> runs(Authentication auth, UUID id, int page, int size) {
        Long owner = owner(auth);
        find(id, owner);
        return runs.findByTask_IdAndTask_Owner_IdOrderByAttemptDesc(id, owner, page(page, size)).stream()
                .map(run -> new RunView(run.id, run.attempt, run.status, run.startedAt, run.finishedAt)).toList();
    }

    public List<EventView> events(Authentication auth, UUID id, int page, int size) {
        Long owner = owner(auth);
        find(id, owner);
        return events.findByTask_IdAndTask_Owner_IdOrderByIdDesc(id, owner, page(page, size)).stream()
                .map(event -> new EventView(event.id, event.runId, event.eventType.name(), event.status,
                        event.progress, event.createdAt)).toList();
    }

    @Transactional
    public TaskView recordStatus(Authentication auth, UUID id, TaskStatus next, JsonNode result) {
        Long owner = owner(auth);
        AgentTask task = tasks.lockOwned(id, owner).orElseThrow(AgentTaskService::notFound);
        if (task.availableAt != null) throw new ApiException(409, "DURABLE_TASK", "La tarea requiere un intento vigente.");
        if (next == null || !task.status.allows(next)) {
            throw new ApiException(409, "INVALID_TASK_TRANSITION", "La transición de la tarea no es válida.");
        }
        if (result != null && ((next != TaskStatus.COMPLETED && next != TaskStatus.FAILED)
                || !validObject(result, 262_144))) {
            throw new ApiException(400, "INVALID_TASK_RESULT", "El resultado de la tarea no es válido.");
        }
        Instant now = Instant.now();
        AgentTaskRun run = null;
        if (next == TaskStatus.RUNNING) {
            int attempts = runs.findFirstByTask_IdAndTask_Owner_IdOrderByAttemptDesc(id, owner)
                    .map(last -> last.attempt).orElse(0);
            run = runs.save(new AgentTaskRun(task, attempts + 1, now));
        } else if (task.status == TaskStatus.RUNNING) {
            run = runningAttempt(id, owner);
            run.finish(next, now);
        }
        short progress = next == TaskStatus.COMPLETED ? 100 : task.progress;
        task.apply(next, progress, result, now);
        events.save(new AgentTaskEvent(task, run, AgentTaskEvent.Type.STATUS_CHANGED));
        return view(task);
    }

    @Transactional
    public TaskView recordProgress(Authentication auth, UUID id, int progress) {
        Long owner = owner(auth);
        AgentTask task = tasks.lockOwned(id, owner).orElseThrow(AgentTaskService::notFound);
        if (task.availableAt != null) throw new ApiException(409, "DURABLE_TASK", "La tarea requiere un intento vigente.");
        if (task.status != TaskStatus.RUNNING || progress < task.progress || progress >= 100) {
            throw new ApiException(409, "INVALID_TASK_PROGRESS", "El progreso no es válido para el estado actual.");
        }
        if (progress != task.progress) {
            AgentTaskRun run = runningAttempt(id, owner);
            task.apply(TaskStatus.RUNNING, (short) progress, null, Instant.now());
            events.save(new AgentTaskEvent(task, run, AgentTaskEvent.Type.PROGRESS_UPDATED));
        }
        return view(task);
    }

    private AgentTaskRun runningAttempt(UUID id, Long owner) {
        return runs.findFirstByTask_IdAndTask_Owner_IdOrderByAttemptDesc(id, owner)
                .filter(run -> run.status == TaskStatus.RUNNING)
                .orElseThrow(() -> new IllegalStateException("Running task has no active attempt"));
    }

    private AgentTask find(UUID id, Long owner) {
        return tasks.findByIdAndOwner_Id(id, owner).orElseThrow(AgentTaskService::notFound);
    }

    static Long owner(Authentication auth) {
        if (auth != null && auth.isAuthenticated() && auth.getPrincipal() instanceof Long id && id > 0) return id;
        throw unauthenticated();
    }

    static ApiException unauthenticated() {
        return new ApiException(401, "TASK_AUTH_REQUIRED", "Inicia sesión para acceder a tus tareas.");
    }

    static ApiException notFound() {
        return new ApiException(404, "TASK_NOT_FOUND", "No se encontró la tarea.");
    }

    public static UUID taskReference(String value) {
        if (value != null && value.matches("(?i)[0-9a-f]{32}")) {
            value = value.replaceFirst("(.{8})(.{4})(.{4})(.{4})(.{12})", "$1-$2-$3-$4-$5");
        }
        if (value == null || !value.matches("(?i)[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")) throw notFound();
        return UUID.fromString(value);
    }

    private static PageRequest page(int page, int size) {
        if (page < 0 || size < 1 || size > 100 || (long) page * size > Integer.MAX_VALUE) {
            throw new ApiException(400, "INVALID_TASK_PAGE", "La página solicitada no es válida.");
        }
        return PageRequest.of(page, size);
    }

    static boolean validObject(JsonNode payload, int bytes) {
        return payload != null && payload.isObject() && payload.toString().getBytes(StandardCharsets.UTF_8).length <= bytes;
    }

    private static TaskView view(AgentTask task) {
        return new TaskView(task.id, task.agentType, task.objective.deepCopy(), task.status, task.priority,
                task.progress, task.createdAt, task.updatedAt, task.startedAt, task.completedAt, task.parentTaskId,
                task.result == null ? null : task.result.deepCopy());
    }
}
