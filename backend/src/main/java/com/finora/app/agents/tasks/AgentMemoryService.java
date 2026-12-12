package com.finora.app.agents.tasks;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.finora.app.auth.UserRepository;
import com.finora.app.shared.error.ApiException;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.data.domain.PageRequest;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.security.core.Authentication;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.math.BigDecimal;
import java.time.Duration;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.*;

@Service
@Transactional(readOnly = true)
class AgentMemoryService {
    static final String SHARED = "shared";
    private static final Set<String> PURPOSES = Set.of("personal", "vehicle", "business", "debt", "housing", "other", "card");
    private static final Set<String> RECALL_WORDS = Set.of("a", "ahora", "anterior", "anteriormente", "busqueda",
            "con", "continuar", "credito", "de", "del", "el", "en", "encontre", "encontraste", "encontro", "esa",
            "investigacion", "la", "lo", "mi", "para", "pedi", "prestamo", "que", "quiero", "revisar", "se", "sobre",
            "solicitado", "te", "una", "un");
    private static final Map<String, String> PURPOSE_TERMS = Map.of("vivienda", "housing", "hipotecario", "housing",
            "vehicular", "vehicle", "negocio", "business", "tarjeta", "card", "deuda", "debt");
    enum PreferenceKind {
        LANGUAGE(Set.of("es", "en")),
        PRESENTATION(Set.of("brief", "detailed", "table")),
        INTERACTION(Set.of("direct", "step_by_step")),
        GOAL(Set.of("research_credit", "organize_debt", "build_savings"));

        final Set<String> values;
        PreferenceKind(Set<String> values) { this.values = values; }
    }

    record Preference(String scope, PreferenceKind kind, String value, String sourceType, String verification,
                      Instant updatedAt, Instant expiresAt, long version) {}
    record Query(String agent, String purpose, BigDecimal amount, String text, Instant from, Instant to) {}
    record Match(UUID taskId, UUID parentTaskId, String agent, String status, Instant createdAt, Instant completedAt,
                 String purpose, BigDecimal amount) {}
    record Context(String resolution, List<Match> candidates, Match relatedTask, List<Preference> preferences,
                   List<PublicKnowledgeService.Entry> publicKnowledge, int payloadBytes) {}
    record Episode(AgentTaskService.TaskView task, String sourceType, String quality, String endReason,
                   AgentTaskService.RunView lastRun, List<AgentTaskService.EventView> events) {}
    record Working(UUID taskId, String status, JsonNode objective, int attempt, int revision,
                   JsonNode checkpoint, JsonNode budget) {}

    private final AgentTaskRepository tasks;
    private final AgentTaskRunRepository runs;
    private final AgentTaskService taskHistory;
    private final PersonalMemoryRepository personal;
    private final PublicKnowledgeService knowledge;
    private final UserRepository users;
    private final NamedParameterJdbcTemplate jdbc;
    private final ObjectMapper json;
    private final Duration preferenceTtl;
    private final Duration goalTtl;
    private final Duration lookback;
    private final int contextBytes;

    AgentMemoryService(AgentTaskRepository tasks, AgentTaskRunRepository runs, AgentTaskService taskHistory,
                       PersonalMemoryRepository personal, PublicKnowledgeService knowledge, UserRepository users,
                       NamedParameterJdbcTemplate jdbc, ObjectMapper json,
                       @Value("${SARELA_MEMORY_PREFERENCE_DAYS:365}") int preferenceDays,
                       @Value("${SARELA_MEMORY_GOAL_DAYS:90}") int goalDays,
                       @Value("${SARELA_MEMORY_RECALL_DAYS:180}") int recallDays,
                       @Value("${SARELA_MEMORY_CONTEXT_BYTES:8192}") int contextBytes) {
        if (List.of(preferenceDays, goalDays, recallDays).stream().anyMatch(days -> days < 1 || days > 3650)
                || contextBytes < 2048 || contextBytes > 16384) throw new IllegalArgumentException("Invalid memory limits");
        this.tasks = tasks;
        this.runs = runs;
        this.taskHistory = taskHistory;
        this.personal = personal;
        this.knowledge = knowledge;
        this.users = users;
        this.jdbc = jdbc;
        this.json = json;
        this.preferenceTtl = Duration.ofDays(preferenceDays);
        this.goalTtl = Duration.ofDays(goalDays);
        this.lookback = Duration.ofDays(recallDays);
        this.contextBytes = contextBytes;
    }

    @Transactional
    public Preference remember(Authentication authentication, String scope, PreferenceKind kind, String value,
                               boolean consent, long expectedVersion) {
        requireScope(scope);
        if (!consent || kind == null || value == null || !kind.values.contains(value) ||
                expectedVersion < -1 || (kind == PreferenceKind.GOAL && !SHARED.equals(scope))) throw invalid();
        Long owner = AgentTaskService.owner(authentication);
        var user = users.locked(owner).orElseThrow(AgentTaskService::unauthenticated);
        Instant now = Instant.now();
        var row = personal.findByOwner_IdAndScopeAndKind(owner, scope, kind).orElseGet(() -> {
            if (personal.countByOwner_Id(owner) >= 32)
                throw new ApiException(429, "MEMORY_LIMIT", "El límite es de 32 preferencias guardadas.");
            return new PersonalMemory(user, scope, kind, now);
        });
        if ((row.version == null ? -1 : row.version) != expectedVersion)
            throw new ApiException(409, "MEMORY_VERSION_CONFLICT", "La preferencia cambió. Consulta su versión actual.");
        row.value = value;
        row.updatedAt = now;
        row.expiresAt = now.plus(kind == PreferenceKind.GOAL ? goalTtl : preferenceTtl);
        personal.save(row);
        // The row is locked by owner, so the next JPA version is known before the transaction flushes.
        return view(row, now, expectedVersion + 1);
    }

    public List<Preference> preferences(Authentication authentication, String scope) {
        requireScope(scope);
        Instant now = Instant.now();
        var rows = personal.findByOwner_IdAndScopeInOrderByScopeAscKindAsc(
                AgentTaskService.owner(authentication), scopes(scope), PageRequest.of(0, 8));
        return rows.stream().map(row -> view(row, now, row.version)).toList();
    }

    @Transactional
    public void forget(Authentication authentication, String scope, PreferenceKind kind) {
        requireScope(scope);
        Long owner = AgentTaskService.owner(authentication);
        users.locked(owner).orElseThrow(AgentTaskService::unauthenticated);
        personal.findByOwner_IdAndScopeAndKind(owner, scope, kind).ifPresent(personal::delete);
    }

    public Episode episode(Authentication authentication, UUID id) {
        var task = ownedMemory(id, AgentTaskService.owner(authentication));
        var run = runs.findFirstByTask_IdOrderByAttemptDesc(id).orElse(null);
        var last = run == null ? null :
                new AgentTaskService.RunView(run.id, run.attempt, run.status, run.startedAt, run.finishedAt);
        String quality = task.result == null ? null : task.result.path("completion").asText(null);
        return new Episode(taskHistory.get(authentication, id), "TASK_HISTORY", quality,
                run == null ? null : run.errorCode, last, taskHistory.events(authentication, id, 0, 12));
    }

    public Working working(Authentication authentication, UUID id) {
        var task = ownedMemory(id, AgentTaskService.owner(authentication));
        var run = runs.findFirstByTask_IdOrderByAttemptDesc(id).orElse(null);
        JsonNode state = run == null ? null : run.researchState;
        return new Working(id, task.status.name(), task.objective, run == null ? 0 : run.attempt,
                run == null ? 0 : run.researchRevision,
                state == null ? null : state.get("checkpoint"), state == null ? null : state.get("budget"));
    }

    @Transactional
    public void excludeEpisode(Authentication authentication, UUID id) {
        var task = tasks.lockOwned(id, AgentTaskService.owner(authentication)).orElseThrow(AgentTaskService::notFound);
        task.memoryExcluded = true;
    }

    public Context retrieve(Authentication authentication, Query query) {
        return retrieve(AgentTaskService.owner(authentication), query, null, null, Instant.now());
    }

    Context forTask(AgentTask task, Instant now) {
        String purpose = task.objective.path("purpose").asText(null);
        return retrieve(tasks.ownerId(task.id), new Query(task.agentType, PURPOSES.contains(purpose == null ? "" : purpose)
                ? purpose : null, null, null, null, null), task.parentTaskId, task.id, now);
    }

    public List<PublicKnowledgeService.Entry> publicSource(Authentication authentication, String sourceUrl) {
        AgentTaskService.owner(authentication);
        return knowledge.source(sourceUrl, Instant.now());
    }

    private Context retrieve(Long owner, Query query, UUID parent, UUID excluded, Instant now) {
        validate(query);
        var candidates = new ArrayList<>(findMatches(owner, query, excluded, now));
        var preferenceRows = personal.findByOwner_IdAndScopeInAndExpiresAtAfterOrderByScopeAscKindAsc(
                owner, scopes(query.agent()), now, PageRequest.of(0, 8));
        var preferences = new ArrayList<>(preferenceRows.stream().map(row -> view(row, now, row.version)).toList());
        var publicRows = new ArrayList<>("credit".equals(query.agent()) ?
                knowledge.suggest(query.purpose(), now) : List.<PublicKnowledgeService.Entry>of());
        var related = parent == null ? null : tasks.findByIdAndOwner_Id(parent, owner)
                .filter(task -> !task.memoryExcluded && query.agent().equals(task.agentType))
                .map(AgentMemoryService::match).orElse(null);
        String resolution = candidates.isEmpty() ? "NONE" : candidates.size() == 1 ? "MATCH" : "AMBIGUOUS";
        while (true) {
            var context = new Context(resolution, List.copyOf(candidates), related, List.copyOf(preferences),
                    List.copyOf(publicRows), 0);
            int bytes = json.valueToTree(context).toString().getBytes(java.nio.charset.StandardCharsets.UTF_8).length;
            if (bytes + 5 <= contextBytes) return new Context(resolution, context.candidates(), related,
                    context.preferences(), context.publicKnowledge(), bytes + Integer.toString(bytes).length() - 1);
            if (!publicRows.isEmpty()) publicRows.removeLast();
            else if (!preferences.isEmpty()) preferences.removeLast();
            else candidates.removeLast();
        }
    }

    private List<Match> findMatches(Long owner, Query query, UUID excluded, Instant now) {
        var params = new HashMap<String, Object>();
        params.put("owner", owner);
        params.put("agent", query.agent());
        params.put("from", utc(query.from() == null ? now.minus(lookback) : query.from()));
        params.put("to", utc(query.to() == null ? now : query.to()));
        var sql = new StringBuilder("""
                SELECT id, parent_task_id, agent_type, status, created_at, completed_at,
                    CASE WHEN agent_type = 'credit' THEN CAST(objective AS varchar) ELSE NULL END AS criteria
                FROM agent_tasks
                WHERE user_id = :owner AND agent_type = :agent AND NOT memory_excluded
                  AND status IN ('COMPLETED', 'WAITING_FOR_USER', 'FAILED')
                  AND created_at >= :from AND created_at <= :to
                """);
        if (excluded != null) {
            params.put("excluded", excluded);
            sql.append(" AND id <> :excluded");
        }
        if (query.purpose() != null) {
            params.put("purpose", "\"purpose\"\\s*:\\s*\"" + query.purpose() + "\"");
            sql.append(" AND regexp_like(CAST(objective AS varchar), :purpose)");
        }
        if (query.amount() != null) {
            String amount = query.amount().stripTrailingZeros().toPlainString();
            String number = amount.contains(".") ? amount.replace(".", "\\.") + "0*" : amount + "(?:\\.0+)?";
            params.put("amount", "\"amount\"\\s*:\\s*" + number + "\\s*[,}]");
            sql.append(" AND regexp_like(CAST(objective AS varchar), :amount)");
        }
        int token = 0;
        for (String term : textTerms(query.text(), query.agent())) {
            String name = "term" + token++;
            params.put(name, term);
            sql.append(" AND position(:").append(name).append(" in lower(CAST(objective AS varchar))) > 0");
        }
        sql.append(" ORDER BY created_at DESC, id DESC LIMIT 6");
        return jdbc.query(sql.toString(), params, (rs, index) -> {
            JsonNode objective = null;
            try {
                String criteria = rs.getString("criteria");
                if (criteria != null) objective = json.readTree(criteria);
            } catch (com.fasterxml.jackson.core.JsonProcessingException invalid) {
                throw new IllegalStateException("Invalid task objective", invalid);
            }
            var completed = rs.getObject("completed_at", OffsetDateTime.class);
            return new Match(rs.getObject("id", UUID.class), rs.getObject("parent_task_id", UUID.class),
                    rs.getString("agent_type"), rs.getString("status"), rs.getObject("created_at", OffsetDateTime.class).toInstant(),
                    completed == null ? null : completed.toInstant(), purpose(objective), amount(objective));
        });
    }

    private static Match match(AgentTask task) {
        JsonNode criteria = "credit".equals(task.agentType) ? task.objective : null;
        return new Match(task.id, task.parentTaskId, task.agentType, task.status.name(), task.createdAt, task.completedAt,
                purpose(criteria), amount(criteria));
    }

    private static List<String> textTerms(String text, String agent) {
        if (text == null) return List.of();
        return Arrays.stream(text.toLowerCase(Locale.ROOT).split("[^\\p{L}\\p{N}]+"))
                .filter(word -> word.length() >= 2)
                .map(word -> {
                    String normalized = java.text.Normalizer.normalize(word, java.text.Normalizer.Form.NFD)
                            .replaceAll("\\p{M}+", "");
                    if (RECALL_WORDS.contains(normalized)) return "";
                    return "credit".equals(agent) ? PURPOSE_TERMS.getOrDefault(normalized, word) : word;
                }).filter(word -> !word.isEmpty()).distinct().limit(4).toList();
    }

    private static String purpose(JsonNode objective) {
        String value = objective == null ? "" : objective.path("purpose").asText("");
        return PURPOSES.contains(value) ? value : null;
    }

    private static BigDecimal amount(JsonNode objective) {
        if (objective == null || !objective.path("amount").isNumber()) return null;
        var amount = objective.get("amount").decimalValue();
        return amount.signum() > 0 && amount.compareTo(BigDecimal.valueOf(1_000_000)) <= 0 && amount.scale() <= 2
                ? amount : null;
    }

    private AgentTask ownedMemory(UUID id, Long owner) {
        return tasks.findByIdAndOwner_Id(id, owner).filter(task -> !task.memoryExcluded)
                .orElseThrow(AgentTaskService::notFound);
    }

    private static Preference view(PersonalMemory row, Instant now, long version) {
        return new Preference(row.scope, row.kind, row.value, "USER_DECLARED",
                row.expiresAt.isAfter(now) ? "AUTHORIZED" : "EXPIRED", row.updatedAt, row.expiresAt, version);
    }

    private static List<String> scopes(String scope) {
        return SHARED.equals(scope) ? List.of(SHARED) : List.of(scope, SHARED);
    }

    private static OffsetDateTime utc(Instant instant) { return instant.atOffset(ZoneOffset.UTC); }

    private static void validate(Query query) {
        requireScope(query.agent());
        if ((query.purpose() != null && (!"credit".equals(query.agent()) || !PURPOSES.contains(query.purpose())))
                || (query.amount() != null && (!"credit".equals(query.agent()) || query.amount().signum() <= 0
                || query.amount().precision() > 9 || query.amount().scale() < -6 || query.amount().scale() > 2
                || query.amount().compareTo(BigDecimal.valueOf(1_000_000)) > 0))
                || (query.text() != null && query.text().length() > 80)
                || (query.from() != null && query.to() != null && query.from().isAfter(query.to()))) throw invalid();
    }

    private static void requireScope(String scope) {
        if (scope == null || !scope.matches("[a-z][a-z0-9_-]{0,39}")) throw invalid();
    }

    private static ApiException invalid() {
        return new ApiException(400, "INVALID_MEMORY_REQUEST", "La selección o autorización de memoria no es válida.");
    }
}
