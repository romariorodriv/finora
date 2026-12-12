package com.finora.app.agents.tasks;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.finora.app.shared.error.ApiException;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.data.domain.PageRequest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

import java.net.URI;
import java.time.Duration;
import java.time.Instant;
import java.util.*;
import java.util.regex.Pattern;

@Service
class PublicKnowledgeService {
    enum Kind { PRODUCT_TERMS, FORM, ROUTE }
    record Entry(String sourceUrl, Kind kind, String topic, JsonNode content, String sourceType, String verification,
                 Instant verifiedAt, Instant expiresAt, JsonNode previousContent, Instant previousVerifiedAt) {}
    private record Key(String source, Kind kind) {}
    private record Observation(Instant at, JsonNode content) {}

    private static final String MONEY = "(?:S/|PEN) ?(?:[0-9]{1,3}(?:,[0-9]{3}){1,2}|[0-9]{1,8})(?:\\.[0-9]{1,2})?";
    private static final Map<String, Pattern> STATEMENTS = Map.of(
            "amount", Pattern.compile("(?i)(?:desde " + MONEY + "(?: hasta " + MONEY + ")?|hasta " + MONEY + ")\\.?",
                    Pattern.UNICODE_CASE),
            "term", Pattern.compile("(?i)(?:(?:de|desde|entre) [0-9]{1,3} (?:a|hasta|y) )?[0-9]{1,3} (?:meses|días|cuotas|años)\\.?"),
            "rate", Pattern.compile("(?i)(?:TCEA|TEA) *:? *[0-9]{1,3}(?:[.,][0-9]{1,4})? ?%\\.?"),
            "fee", Pattern.compile("(?i)(?:comisión|seguro de desgravamen|gastos administrativos) *:? *" + MONEY + "\\.?",
                    Pattern.UNICODE_CASE));
    private static final Set<String> FORMS = Set.of("CREDIT_SIMULATOR", "CREDIT_PREQUALIFICATION",
            "CREDIT_EVALUATION", "CREDIT_APPLICATION", "CONTACT");
    private static final Set<String> ROUTE_OUTCOMES = Set.of("FINISHED", "USER_ACTION_REQUIRED", "HTTP_NOT_FOUND",
            "HTTP_AUTH_REQUIRED", "HTTP_FORBIDDEN", "HTTP_RATE_LIMITED", "REDIRECT_BLOCKED", "DNS_FAILURE");
    private static final Pattern HOST = Pattern.compile("(?i)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\\.)+[a-z]{2,24}");
    private static final Pattern PUBLIC_PATH = Pattern.compile(
            "/[a-zA-Z0-9/._~-]*");
    private static final Pattern RESTRICTED_PATH = Pattern.compile(
            "(?i)(?:^|/)(?:login|signin|auth|otp|session|token|account|mi-cuenta|callback|profile|perfil|usuario|private|privado)"
                    + "(?:[./_-]|$)|[0-9]{7,}|(?:^|/)[a-z0-9_-]{40,}(?:/|$)");

    private final PublicKnowledgeRepository repository;
    private final ObjectMapper json;
    private final JdbcTemplate jdbc;
    private final Map<Kind, Duration> ttl;
    private final Duration staleRetention;

    PublicKnowledgeService(PublicKnowledgeRepository repository, ObjectMapper json, JdbcTemplate jdbc,
            @Value("${SARELA_KNOWLEDGE_TERMS_HOURS:48}") long termsHours,
            @Value("${SARELA_KNOWLEDGE_FORMS_HOURS:24}") long formsHours,
            @Value("${SARELA_KNOWLEDGE_ROUTES_HOURS:12}") long routesHours,
            @Value("${SARELA_KNOWLEDGE_STALE_DAYS:30}") long staleDays) {
        if (List.of(termsHours, formsHours, routesHours).stream().anyMatch(hours -> hours < 1 || hours > 720)
                || staleDays < 1 || staleDays > 365) throw new IllegalArgumentException("Invalid public knowledge retention");
        this.repository = repository;
        this.json = json;
        this.jdbc = jdbc;
        this.ttl = Map.of(Kind.PRODUCT_TERMS, Duration.ofHours(termsHours), Kind.FORM, Duration.ofHours(formsHours),
                Kind.ROUTE, Duration.ofHours(routesHours));
        this.staleRetention = Duration.ofDays(staleDays);
    }

    List<Entry> suggest(String purpose, Instant now) {
        var topics = purpose == null || purpose.equals("general") ? List.of("general") : List.of(purpose, "general");
        var fresh = repository.findByTopicInAndKindAndExpiresAtAfterOrderByVerifiedAtDescIdAsc(
                topics, Kind.PRODUCT_TERMS, now, PageRequest.of(0, 4));
        var stale = repository.findByTopicInAndKindAndExpiresAtBetweenOrderByVerifiedAtDescIdAsc(
                topics, Kind.PRODUCT_TERMS, now.minus(staleRetention), now, PageRequest.of(0, 2));
        var result = new ArrayList<Entry>();
        fresh.forEach(row -> result.add(view(row, now, false)));
        stale.forEach(row -> result.add(view(row, now, false)));
        return List.copyOf(result);
    }

    List<Entry> source(String requested, Instant now) {
        String url = canonical(requested);
        if (url == null) throw new ApiException(400, "INVALID_PUBLIC_SOURCE", "La fuente pública no es válida.");
        return repository.findBySourceUrlOrderByKind(url).stream()
                .filter(row -> row.expiresAt.isAfter(now.minus(staleRetention)))
                .map(row -> view(row, now, true)).toList();
    }

    // Invoked inside the task completion transaction, after validating the lease.
    void publish(JsonNode result, Instant now, boolean postgres) {
        var observations = new LinkedHashMap<Key, Observation>();
        for (JsonNode item : result.path("results")) {
            String product = canonical(item.path("url").asText());
            if (product == null || item.path("cached").asBoolean() || item.path("memory_reused").asBoolean()) continue;
            Instant observedAt;
            try {
                observedAt = Instant.parse(item.path("observed_at").asText());
            } catch (java.time.format.DateTimeParseException invalid) {
                continue;
            }
            if (observedAt.isAfter(now) || observedAt.isBefore(now.minus(Duration.ofHours(1)))) continue;
            var navigation = item.path("navigation");
            var pages = new LinkedHashSet<String>();
            for (JsonNode page : navigation.path("page_urls")) {
                String source = canonical(page.asText());
                if (sameHost(product, source) && pages.size() < 8) pages.add(source);
            }
            String outcome = navigation.path("stop_reason").asText();
            if (ROUTE_OUTCOMES.contains(outcome) && (!"FINISHED".equals(outcome) || !pages.isEmpty())) {
                add(observations, new Key(product, Kind.ROUTE), observedAt, json.createObjectNode()
                        .put("outcome", outcome).set("pages", json.valueToTree(pages)));
            }
            if (!"CHANNEL_REVIEW_REQUIRED".equals(item.path("status").asText())) continue;
            for (String source : pages) {
                var facts = new TreeMap<String, Set<String>>();
                for (JsonNode row : item.path("public_evidence")) {
                    String kind = row.path("kind").asText();
                    var pattern = STATEMENTS.get(kind);
                    String statement = row.path("text").asText().strip();
                    if (pattern != null && statement.length() <= 120 && source.equals(canonical(row.path("source").asText()))
                            && pattern.matcher(statement).matches()) {
                        var statements = facts.computeIfAbsent(kind, ignored -> new TreeSet<>());
                        if (statements.size() < 3) statements.add(statement.replaceFirst("\\.$", ""));
                    }
                }
                if (!facts.isEmpty()) add(observations, new Key(source, Kind.PRODUCT_TERMS), observedAt,
                        json.createObjectNode().set("statements", json.valueToTree(facts)));
                var forms = new TreeSet<String>();
                for (JsonNode row : item.path("observed_forms")) {
                    String kind = row.path("kind").asText();
                    if (FORMS.contains(kind) && source.equals(canonical(row.path("source").asText()))) forms.add(kind);
                }
                if (!forms.isEmpty()) add(observations, new Key(source, Kind.FORM), observedAt,
                        json.createObjectNode().set("types", json.valueToTree(forms)));
            }
            if (observations.size() >= 48) break;
        }
        if (observations.isEmpty()) return;
        // Serialize the bounded batch across workers, including concurrent first inserts of the same URL.
        if (postgres) jdbc.execute("SELECT pg_advisory_xact_lock(73910652020)");
        jdbc.update("""
                DELETE FROM agent_public_knowledge WHERE id IN (
                    SELECT id FROM agent_public_knowledge WHERE expires_at < ? ORDER BY expires_at LIMIT 64)
                """, now.minus(staleRetention).atOffset(java.time.ZoneOffset.UTC));
        for (var entry : observations.entrySet()) {
            Key key = entry.getKey();
            Observation observation = entry.getValue();
            var row = repository.findBySourceUrlAndKind(key.source(), key.kind())
                    .orElseGet(() -> new PublicKnowledge(key.source(), key.kind(), topic(key.source())));
            if (row.verifiedAt != null && !row.verifiedAt.isBefore(observation.at())) continue;
            boolean changed = row.content != null && !row.content.equals(observation.content());
            if (changed) {
                row.previousContent = row.content;
                row.previousVerifiedAt = row.verifiedAt;
            }
            row.content = observation.content();
            row.needsReview = conflicting(row.content) || (row.kind == Kind.PRODUCT_TERMS && changed);
            row.verifiedAt = observation.at();
            row.expiresAt = observation.at().plus(ttl.get(key.kind()));
            repository.save(row);
            if (row.kind == Kind.ROUTE && Set.of("HTTP_NOT_FOUND", "HTTP_AUTH_REQUIRED", "HTTP_FORBIDDEN",
                    "REDIRECT_BLOCKED").contains(row.content.path("outcome").asText())) {
                for (Kind kind : List.of(Kind.PRODUCT_TERMS, Kind.FORM)) {
                    repository.findBySourceUrlAndKind(row.sourceUrl, kind)
                            .filter(prior -> prior.verifiedAt.isBefore(observation.at()))
                            .ifPresent(prior -> prior.needsReview = true);
                }
            }
        }
    }

    private static void add(Map<Key, Observation> observations, Key key, Instant at, JsonNode content) {
        if (observations.size() < 48 || observations.containsKey(key)) {
            observations.merge(key, new Observation(at, content), (first, next) ->
                    first.at().isAfter(next.at()) ? first : next);
        }
    }

    private static Entry view(PublicKnowledge row, Instant now, boolean includePrevious) {
        String status = !row.expiresAt.isAfter(now) ? "EXPIRED" : row.needsReview ? "NEEDS_REVIEW" : "PUBLICLY_OBSERVED";
        return new Entry(row.sourceUrl, row.kind, row.topic, row.content, "PUBLIC_WEB", status, row.verifiedAt, row.expiresAt,
                includePrevious ? row.previousContent : null, includePrevious ? row.previousVerifiedAt : null);
    }

    private static boolean conflicting(JsonNode content) {
        var dimensions = content.path("statements").elements();
        while (dimensions.hasNext()) if (dimensions.next().size() > 1) return true;
        return false;
    }

    private static boolean sameHost(String first, String second) {
        return second != null && URI.create(first).getHost().equals(URI.create(second).getHost());
    }

    static String canonical(String source) {
        if (source == null || source.length() > 512) return null;
        try {
            URI uri = URI.create(source);
            if (!"https".equalsIgnoreCase(uri.getScheme()) || uri.getHost() == null
                    || uri.getRawUserInfo() != null || uri.getRawQuery() != null || uri.getRawFragment() != null
                    || (uri.getPort() != -1 && uri.getPort() != 443) || !HOST.matcher(uri.getHost()).matches()) return null;
            String host = uri.getHost().toLowerCase(Locale.ROOT);
            String path = uri.getRawPath().isEmpty() ? "/" : uri.getRawPath();
            if (!PUBLIC_PATH.matcher(path).matches() || RESTRICTED_PATH.matcher(path).find()
                    || !path.equals(uri.normalize().getRawPath()) && !"/".equals(path)
                    || host.endsWith(".local") || host.endsWith(".internal") || host.endsWith(".localhost")) return null;
            return "https://" + host + path;
        } catch (IllegalArgumentException invalid) {
            return null;
        }
    }

    private static String topic(String source) {
        String path = URI.create(source).getPath().toLowerCase(Locale.ROOT);
        if (path.matches(".*(?:tarjeta|card).*")) return "card";
        if (path.matches(".*(?:vehicular|automovil).*")) return "vehicle";
        if (path.matches(".*(?:hipotec|vivienda).*")) return "housing";
        if (path.matches(".*(?:negocio|microempresa|capital-de-trabajo).*")) return "business";
        if (path.matches(".*(?:compra-de-deuda|refinanci|consolid).*")) return "debt";
        if (path.matches(".*(?:personal|consumo).*")) return "personal";
        return "general";
    }
}
