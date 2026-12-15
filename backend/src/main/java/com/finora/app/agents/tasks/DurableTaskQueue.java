package com.finora.app.agents.tasks;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.finora.app.auth.UserRepository;
import com.finora.app.shared.error.ApiException;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.ConnectionCallback;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.security.core.Authentication;
import org.springframework.stereotype.Service;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionTemplate;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.time.Duration;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.util.HexFormat;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.UUID;

@Service
public class DurableTaskQueue {
    private static final int MAX_RESEARCH_BYTES = 1_200_000;
    private static final List<TaskStatus> ACTIVE = List.of(TaskStatus.QUEUED, TaskStatus.RUNNING);
    private final AgentTaskRepository tasks;
    private final AgentTaskRunRepository runs;
    private final AgentTaskEventRepository events;
    private final UserRepository users;
    private final JdbcTemplate jdbc;
    private final NamedParameterJdbcTemplate sql;
    private final TransactionTemplate transactions;
    private final ObjectMapper json;
    private final AgentMemoryService memory;
    private final PublicKnowledgeService knowledge;
    private final boolean postgres;
    private final int globalLimit, ownerLimit, leaseSeconds, maxAttempts, retrySeconds, maxRetrySeconds;

    DurableTaskQueue(AgentTaskRepository tasks, AgentTaskRunRepository runs, AgentTaskEventRepository events,
                     UserRepository users, JdbcTemplate jdbc, PlatformTransactionManager transactions, ObjectMapper json,
                     AgentMemoryService memory, PublicKnowledgeService knowledge,
                     @Value("${SARELA_TASK_GLOBAL_CONCURRENCY:1}") int globalLimit,
                     @Value("${SARELA_TASK_USER_CONCURRENCY:1}") int ownerLimit,
                     @Value("${SARELA_TASK_LEASE_SECONDS:30}") int leaseSeconds,
                     @Value("${SARELA_TASK_MAX_ATTEMPTS:3}") int maxAttempts,
                     @Value("${SARELA_TASK_RETRY_SECONDS:5}") int retrySeconds,
                     @Value("${SARELA_TASK_MAX_RETRY_SECONDS:60}") int maxRetrySeconds) {
        if (globalLimit < 1 || globalLimit > 32 || ownerLimit < 1 || ownerLimit > globalLimit
                || leaseSeconds < 6 || leaseSeconds > 300 || maxAttempts < 1 || maxAttempts > 10
                || retrySeconds < 1 || maxRetrySeconds < retrySeconds || maxRetrySeconds > 3600) {
            throw new IllegalArgumentException("Invalid durable task queue configuration");
        }
        this.tasks = tasks;
        this.runs = runs;
        this.events = events;
        this.users = users;
        this.jdbc = jdbc;
        this.sql = new NamedParameterJdbcTemplate(jdbc);
        this.transactions = new TransactionTemplate(transactions);
        this.json = json;
        this.memory = memory;
        this.knowledge = knowledge;
        this.globalLimit = globalLimit;
        this.ownerLimit = ownerLimit;
        this.leaseSeconds = leaseSeconds;
        this.maxAttempts = maxAttempts;
        this.retrySeconds = retrySeconds;
        this.maxRetrySeconds = maxRetrySeconds;
        String database = jdbc.execute((ConnectionCallback<String>) c -> c.getMetaData().getDatabaseProductName());
        if (!"PostgreSQL".equals(database) && !"H2".equals(database)) {
            throw new IllegalStateException("Unsupported queue database");
        }
        this.postgres = "PostgreSQL".equals(database);
    }

    public enum Outcome { SUCCEEDED, WAITING_FOR_USER, FAILED, RETRY }
    public record Lease(UUID taskId, UUID runId, String agent, JsonNode objective, int leaseSeconds,
                        int attempt, long elapsedMillis, int researchRevision, JsonNode researchState) {}
    public record Completion(Outcome outcome, JsonNode result, JsonNode activity, String errorCode) {}
    public record Job(String id, String agent, String state, JsonNode objective, JsonNode activity, JsonNode result,
                      UUID parentTaskId) {}

    @Value("${SARELA_RESEARCH_RPM:6}")
    private int researchRpm = 6;
    @Value("${SARELA_ACTION_RPM:3}")
    private int actionRpm = 3;

    @Transactional
    public Job enqueue(Authentication auth, String agent, JsonNode objective, String key) {
        return enqueue(auth, agent, objective, key, null);
    }

    @Transactional
    public Job enqueue(Authentication auth, String agent, JsonNode objective, String key, UUID parent) {
        if (!enabled(agent)) throw AgentTaskService.notFound();
        Long owner = AgentTaskService.owner(auth);
        if (!agent.matches("[a-z][a-z0-9_-]{0,39}") || !AgentTaskService.validObject(objective, 16_384)
                || objective.isEmpty() || (key != null && !key.matches("[A-Za-z0-9._:-]{1,128}"))) {
            throw new ApiException(400, "INVALID_TASK", "El objetivo o identificador de la tarea no es válido.");
        }
        var user = users.locked(owner).orElseThrow(AgentTaskService::unauthenticated);
        if (key != null) {
            var previous = tasks.findByOwner_IdAndAgentTypeAndIdempotencyKey(owner, agent, key);
            if (previous.isPresent()) {
                if (!sameObjective(previous.get().objective, objective) || !Objects.equals(parent, previous.get().parentTaskId)) {
                    throw new ApiException(409, "TASK_KEY_CONFLICT", "El identificador ya se usó con otro objetivo.");
                }
                return job(previous.get());
            }
        }
        if (parent != null && tasks.findByIdAndOwner_Id(parent, owner).filter(source ->
                agent.equals(source.agentType) && !source.memoryExcluded &&
                        (source.result != null || source.status.isTerminal())).isEmpty()) throw AgentTaskService.notFound();
        var active = tasks.findByOwner_IdAndAvailableAtIsNotNullAndStatusIn(owner, ACTIVE);
        if (key == null) {
            for (var existing : active) {
                if (existing.agentType.equals(agent) && Objects.equals(parent, existing.parentTaskId)
                        && sameObjective(existing.objective, objective)) return job(existing);
            }
        }
        if (active.size() >= 8) throw new ApiException(429, "TASK_QUEUE_FULL", "Tienes demasiadas tareas pendientes.");
        Instant now = now();
        boolean action = "application".equals(agent);
        if (tasks.countByOwner_IdAndAgentTypeAndCreatedAtAfter(owner, agent, now.minusSeconds(60))
                >= Math.max(1, action ? actionRpm : researchRpm)) {
            throw new ApiException(429, action ? "ACTION_LIMIT" : "RESEARCH_LIMIT",
                    action ? "Límite de acciones alcanzado." : "Límite de investigaciones alcanzado.", 60);
        }
        var task = new AgentTask(user, agent, objective, (short) 0, parent, now);
        task.availableAt = now;
        task.idempotencyKey = key;
        tasks.save(task);
        events.save(new AgentTaskEvent(task, null, AgentTaskEvent.Type.CREATED));
        transition(task, null, TaskStatus.QUEUED, null, now);
        return job(task);
    }

    @Transactional(readOnly = true)
    public Job get(Authentication auth, String agent, String id) {
        return job(forAgent(tasks.findByIdAndOwner_Id(parse(id), AgentTaskService.owner(auth))
                .orElseThrow(AgentTaskService::notFound), agent));
    }

    @Transactional
    public Job cancel(Authentication auth, String agent, String id) {
        var task = lockOwner(auth, agent, id);
        if (task.status == TaskStatus.CANCELLED) return job(task);
        if (!task.status.allows(TaskStatus.CANCELLED)) throw conflict();
        var run = task.status == TaskStatus.RUNNING ? latest(task.id) : null;
        Instant now = now();
        if (run != null) run.finish(TaskStatus.CANCELLED, now);
        transition(task, run, TaskStatus.CANCELLED, null, now);
        return job(task);
    }

    @Transactional
    public Job confirmSummary(Authentication auth, String id, JsonNode result) {
        var task = lockOwner(auth, "credit", id);
        if (task.status == TaskStatus.COMPLETED && result != null && result.equals(task.result)) return job(task);
        if (task.status != TaskStatus.WAITING_FOR_USER || !AgentTaskService.validObject(result, 1_048_576)) throw conflict();
        transition(task, null, TaskStatus.COMPLETED, result, now());
        return job(task);
    }

    // PostgreSQL serializes admission across instances. The monitor also lets the
    // local, single-process H2 profile exercise the same transaction end to end.
    @org.springframework.beans.factory.annotation.Value("${SARELA_INTERNAL_DEBT:false}")
    private boolean debtEnabled;

    boolean enabled(String agent) {
        return !"debt".equals(agent) || debtEnabled;
    }

    public Lease claim(UUID worker, List<String> agents) {
        agents = agents.stream().filter(this::enabled).toList();
        if (agents.isEmpty()) return null;
        if (postgres) return claimTransaction(worker, agents);
        synchronized (this) {
            return claimTransaction(worker, agents);
        }
    }

    private Lease claimTransaction(UUID worker, List<String> agents) {
        return transactions.execute(tx -> {
            if (postgres) jdbc.execute("SELECT pg_advisory_xact_lock(73910652019)");
            Instant now = now();
            recover(now);
            var replay = sql.query("""
                    SELECT t.id FROM agent_task_runs r
                    JOIN agent_tasks t ON t.id = r.task_id
                    WHERE r.worker_id = :worker AND r.status = 'RUNNING'
                    """, Map.of("worker", worker),
                    (rs, index) -> rs.getObject(1, UUID.class));
            if (!replay.isEmpty()) {
                var task = tasks.lockForWorker(replay.getFirst()).orElse(null);
                if (task == null || task.status != TaskStatus.RUNNING || !agents.contains(task.agentType)) return null;
                var run = latest(task.id);
                return run.workerId.equals(worker) && run.leaseUntil.isAfter(now()) ? lease(task, run) : null;
            }
            Integer active = sql.queryForObject("""
                    SELECT COUNT(*) FROM agent_task_runs
                    WHERE status = 'RUNNING' AND lease_until > :now
                    """, Map.of("now", utc(now)), Integer.class);
            if (active >= globalLimit) return null;
            var ids = sql.query("""
                    SELECT t.id FROM agent_tasks t
                    WHERE t.status = 'QUEUED' AND t.available_at <= :now AND t.agent_type IN (:agents)
                      AND (SELECT COUNT(*) FROM agent_task_runs r JOIN agent_tasks owned ON owned.id = r.task_id
                           WHERE owned.user_id = t.user_id AND r.status = 'RUNNING' AND r.lease_until > :now) < :limit
                    ORDER BY t.priority DESC, t.available_at, t.created_at, t.id
                    LIMIT 1
                    """ + rowLock(), Map.of("now", utc(now), "limit", ownerLimit, "agents", agents),
                    (rs, index) -> rs.getObject(1, UUID.class));
            if (ids.isEmpty()) return null;
            var task = tasks.lockForWorker(ids.getFirst()).orElseThrow();
            var previous = runs.findFirstByTask_IdOrderByAttemptDesc(task.id).orElse(null);
            int attempt = previous == null ? 1 : previous.attempt + 1;
            Instant acquiredAt = now();
            var run = new AgentTaskRun(task, attempt, acquiredAt);
            run.workerId = worker;
            if (previous != null) run.researchState = previous.researchState;
            renew(run, acquiredAt);
            runs.save(run);
            task.activity = null;
            transition(task, run, TaskStatus.RUNNING, null, acquiredAt);
            return lease(task, run);
        });
    }

    @Transactional
    public void heartbeat(UUID taskId, UUID runId, UUID worker, JsonNode activity) {
        var task = tasks.lockForWorker(taskId).orElseThrow(DurableTaskQueue::lostLease);
        var run = workerRun(taskId, runId, worker);
        Instant now = now();
        requireLease(task, run, now);
        renew(run, now);
        if (activity != null) task.activity = validatedActivity(activity);
    }

    @Transactional
    public void saveResearch(UUID taskId, UUID runId, UUID worker, UUID writeId, int revision, JsonNode state) {
        var task = tasks.lockForWorker(taskId).orElseThrow(DurableTaskQueue::lostLease);
        var run = workerRun(taskId, runId, worker);
        requireLease(task, run, now());
        if (!"credit".equals(task.agentType) || !AgentTaskService.validObject(state, MAX_RESEARCH_BYTES)
                || state.path("version").asInt() != 1 || !state.path("budget").isObject()
                || !(state.path("checkpoint").isNull() || state.path("checkpoint").isObject())) {
            throw new ApiException(400, "INVALID_RESEARCH_STATE", "El estado de investigación no es válido.");
        }
        if (writeId.equals(run.researchWriteId) && revision == run.researchRevision - 1
                && sameObjective(state, run.researchState)) return;
        if (revision != run.researchRevision || writeId.equals(run.researchWriteId)) throw conflict();
        run.researchState = state.deepCopy();
        run.researchRevision++;
        run.researchWriteId = writeId;
    }

    @Transactional
    public AgentMemoryService.Context memoryContext(UUID taskId, UUID runId, UUID worker) {
        var task = tasks.lockForWorker(taskId).orElseThrow(DurableTaskQueue::lostLease);
        var run = workerRun(taskId, runId, worker);
        Instant now = now();
        requireLease(task, run, now);
        return memory.forTask(task, now);
    }

    @org.springframework.beans.factory.annotation.Autowired private Consents consents;
    @org.springframework.beans.factory.annotation.Value("${SARELA_ACTION_MODE:DISABLED}")
    private ApplicationController.Mode actionMode;

    record Permit(String mode, String amount, int term, UUID consent) {}

    @Transactional
    public Permit authorizeIntent(UUID taskId, UUID runId, UUID worker) {
        var task = tasks.lockForWorker(taskId).orElseThrow(DurableTaskQueue::lostLease);
        var run = workerRun(taskId, runId, worker);
        var c = consents.findByExecution(taskId).orElseThrow(DurableTaskQueue::lostLease);
        Instant at = now();
        requireLease(task, run, at);
        if (actionMode != ApplicationController.Mode.SIMULATION || !"application".equals(task.agentType)
                || !c.id.toString().equals(task.objective.path("consent").asText())
                || !tasks.existsByIdAndOwner_Id(c.source.id, tasks.ownerId(taskId))
                || !c.state(at).equals("QUEUED") || c.authorizedAt == null
                || !ApplicationController.scope(c.source).equals(c.scope)) throw lostLease();
        c.intentAt = at;
        return new Permit(actionMode.name(), c.source.objective.path("amount").decimalValue().toPlainString(),
                c.source.objective.path("term_months").asInt(), c.id);
    }

    private void resolveAction(AgentTask task, Completion completion, Instant now) {
        var c = consents.findByExecution(task.id).orElseThrow(DurableTaskQueue::lostLease);
        if (c.revokedAt != null || c.outcome != null) return;
        var result = completion.result();
        if (c.intentAt == null) {
            if (!c.expiresAt.isAfter(now)) return;
            c.outcome = result != null && "WAITING_FOR_USER".equals(result.path("state").asText())
                    ? "WAITING_FOR_USER" : "FAILED";
        } else if (completion.outcome() == Outcome.SUCCEEDED && result != null
                && "SUBMITTED".equals(result.path("state").asText())
                && ("SIM-" + c.id).equals(result.path("reference").asText())) {
            c.evidence = result.path("reference").asText();
            c.outcome = "SUBMITTED";
        } else c.outcome = "SUBMISSION_UNCONFIRMED";
        c.resolvedAt = now;
    }

    @Transactional
    public void complete(UUID taskId, UUID runId, UUID worker, Completion completion) {
        var task = tasks.lockForWorker(taskId).orElseThrow(DurableTaskQueue::lostLease);
        var run = workerRun(taskId, runId, worker);
        String digest = digest(json.valueToTree(completion).toString());
        if (digest.equals(run.completionDigest)) return;
        Instant now = now();
        requireLease(task, run, now);
        JsonNode result = completion.result();
        if (result != null && !AgentTaskService.validObject(result, 1_048_576)) {
            throw new ApiException(400, "INVALID_TASK_RESULT", "El resultado no tiene un formato válido.");
        }
        task.activity = validatedActivity(completion.activity());
        if ("credit".equals(task.agentType) && completion.outcome() != Outcome.RETRY && run.researchState != null) {
            // Only the final, fenced checkpoint can contribute observed public facts.
            JsonNode observed = run.researchState.path("checkpoint").path("result");
            if (observed.isObject()) knowledge.publish(observed, now, postgres);
        }
        if ("application".equals(task.agentType)) resolveAction(task, completion, now);
        run.completionDigest = digest;
        switch (completion.outcome()) {
            case SUCCEEDED -> end(task, run, TaskStatus.COMPLETED, result, null, now);
            case WAITING_FOR_USER -> end(task, run, TaskStatus.WAITING_FOR_USER, result, null, now);
            case FAILED -> end(task, run, TaskStatus.FAILED, result, completion.errorCode(), now);
            case RETRY -> retry(task, run, TaskStatus.FAILED, completion.errorCode(), now);
        }
    }

    private void recover(Instant now) {
        var ids = sql.query("""
                SELECT t.id FROM agent_tasks t JOIN agent_task_runs r ON r.task_id = t.id
                WHERE t.available_at IS NOT NULL AND t.status = 'RUNNING' AND r.status = 'RUNNING'
                  AND (r.lease_until IS NULL OR r.lease_until <= :now)
                ORDER BY t.id LIMIT 32
                """ + rowLock(), Map.of("now", utc(now)), (rs, index) -> rs.getObject(1, UUID.class));
        for (UUID id : ids) {
            var task = tasks.lockForWorker(id).orElseThrow();
            retry(task, latest(id), TaskStatus.EXPIRED, "LEASE_EXPIRED", now);
        }
    }

    private void retry(AgentTask task, AgentTaskRun run, TaskStatus runStatus, String error, Instant now) {
        run.finish(runStatus, now);
        run.errorCode = error;
        if ("application".equals(task.agentType)) {
            consents.findByExecution(task.id).ifPresent(c -> {
                if (c.revokedAt == null && c.outcome == null) {
                    c.outcome = c.intentAt == null ? "FAILED" : "SUBMISSION_UNCONFIRMED";
                    c.resolvedAt = now;
                }
            });
            transition(task, run, TaskStatus.FAILED, null, now);
        } else if (run.attempt >= maxAttempts) {
            transition(task, run, TaskStatus.FAILED, null, now);
        } else {
            task.availableAt = now.plusSeconds(Math.min(maxRetrySeconds, retrySeconds * (1L << (run.attempt - 1))));
            transition(task, run, TaskStatus.QUEUED, null, now);
        }
    }

    private void end(AgentTask task, AgentTaskRun run, TaskStatus status, JsonNode result, String error, Instant now) {
        run.finish(status, now);
        run.errorCode = error;
        transition(task, run, status, result, now);
    }

    private void transition(AgentTask task, AgentTaskRun run, TaskStatus next, JsonNode result, Instant now) {
        short progress = next == TaskStatus.COMPLETED ? 100 : task.progress;
        task.apply(next, progress, result, now);
        events.save(new AgentTaskEvent(task, run, AgentTaskEvent.Type.STATUS_CHANGED));
    }

    private void renew(AgentTaskRun run, Instant now) {
        run.heartbeatAt = now;
        run.leaseUntil = now.plusSeconds(leaseSeconds);
    }

    private Lease lease(AgentTask task, AgentTaskRun run) {
        long elapsedMillis = 0;
        if ("credit".equals(task.agentType)) {
            Instant current = now();
            for (var attempt : runs.findByTask_IdOrderByAttempt(task.id)) {
                Instant end = attempt.finishedAt == null ? current : attempt.finishedAt;
                if (attempt.leaseUntil != null && attempt.leaseUntil.isBefore(end)) end = attempt.leaseUntil;
                elapsedMillis += Math.max(0, Duration.between(attempt.startedAt, end).toMillis());
            }
        }
        return new Lease(task.id, run.id, task.agentType, task.objective.deepCopy(), leaseSeconds,
                run.attempt, elapsedMillis, run.researchRevision, run.researchState);
    }

    private static void requireLease(AgentTask task, AgentTaskRun run, Instant now) {
        if (task.status != TaskStatus.RUNNING || run.status != TaskStatus.RUNNING
                || run.leaseUntil == null || !run.leaseUntil.isAfter(now)) throw lostLease();
    }

    private AgentTaskRun workerRun(UUID taskId, UUID runId, UUID worker) {
        return runs.findByIdAndTask_IdAndWorkerId(runId, taskId, worker).orElseThrow(DurableTaskQueue::lostLease);
    }

    private AgentTaskRun latest(UUID taskId) {
        return runs.findFirstByTask_IdOrderByAttemptDesc(taskId).orElseThrow();
    }

    private AgentTask lockOwner(Authentication auth, String agent, String id) {
        return forAgent(tasks.lockOwned(parse(id), AgentTaskService.owner(auth))
                .orElseThrow(AgentTaskService::notFound), agent);
    }

    private static AgentTask forAgent(AgentTask task, String agent) {
        if (!task.agentType.equals(agent) || task.availableAt == null) throw AgentTaskService.notFound();
        return task;
    }

    private Job job(AgentTask task) {
        String state = switch (task.status) {
            case RUNNING -> "INVESTIGATING";
            case WAITING_FOR_USER -> "WAITING_DATA";
            default -> task.status.name();
        };
        return new Job(task.id.toString().replace("-", ""), task.agentType, state, task.objective.deepCopy(),
                task.activity == null ? json.createObjectNode() : task.activity.deepCopy(),
                task.result == null ? null : task.result.deepCopy(), task.parentTaskId);
    }

    private Instant now() {
        return jdbc.queryForObject(postgres ? "SELECT clock_timestamp()" : "SELECT CURRENT_TIMESTAMP",
                (rs, index) -> rs.getObject(1, OffsetDateTime.class).toInstant());
    }

    private String rowLock() {
        return postgres ? " FOR UPDATE OF t SKIP LOCKED" : " FOR UPDATE SKIP LOCKED";
    }

    private static OffsetDateTime utc(Instant now) {
        return now.atOffset(java.time.ZoneOffset.UTC);
    }

    private static UUID parse(String id) {
        if (id == null || !id.matches("[0-9a-f]{32}")) throw AgentTaskService.notFound();
        return UUID.fromString(id.replaceFirst("(.{8})(.{4})(.{4})(.{4})(.{12})", "$1-$2-$3-$4-$5"));
    }

    private static JsonNode validatedActivity(JsonNode activity) {
        if (activity == null) return null;
        if (!AgentTaskService.validObject(activity, 8192) || activity.size() > 48
                || java.util.stream.StreamSupport.stream(activity.spliterator(), false).anyMatch(node -> !node.isTextual())) {
            throw new ApiException(400, "INVALID_TASK_ACTIVITY", "La actividad no tiene un formato válido.");
        }
        return activity.deepCopy();
    }

    // PostgreSQL JSONB can normalize decimal representation across round trips.
    private static boolean sameObjective(JsonNode left, JsonNode right) {
        return left.equals((a, b) -> a.isNumber() && b.isNumber() ? a.decimalValue().compareTo(b.decimalValue())
                : a.equals(b) ? 0 : 1, right);
    }

    private static String digest(String input) {
        try {
            return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(input.getBytes(StandardCharsets.UTF_8)));
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }

    private static ApiException lostLease() {
        return new ApiException(409, "TASK_LEASE_LOST", "El intento ya no tiene un lease vigente.");
    }

    private static ApiException conflict() {
        return new ApiException(409, "INVALID_TASK_TRANSITION", "La transición de la tarea no es válida.");
    }
}
