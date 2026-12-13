package com.finora.app.agents.tasks;


import com.finora.app.shared.error.ApiException;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.*;

import java.math.BigDecimal;
import java.util.Set;

@Component
class BrainInterpreter {
    enum Operation { GENERAL, CREATE, CLARIFY, STATUS, RESULT, LIST, CONTINUE, CANCEL, CHANGE, UNSUPPORTED }
    record Decision(Operation operation, String agent, BigDecimal amount, Integer term, String purpose,
                    boolean yesterday, boolean latest, boolean pending, String reply) {}
    record Context(String status, BigDecimal amount, Integer term, int references, java.util.List<String> preferences) {}
    record Exchange(String message, String reply) {}
    record Intake(String message, String previous, java.util.List<Exchange> history, Context context) {}
    private final RestClient client;
    private final String key;
    private final String url;

    BrainInterpreter(@Value("${SARELA_AGENT_URL:}") String url, @Value("${SARELA_AGENT_INTERNAL_KEY:}") String key) {
        this.url = url;
        this.key = key;
        var factory = new SimpleClientHttpRequestFactory();
        factory.setConnectTimeout(2000);
        factory.setReadTimeout(10000);
        client = RestClient.builder().requestFactory(factory).build();
    }

    Decision interpret(Long owner, String message, java.util.List<BrainTurn> turns, Context context) {
        if (key.isBlank() || url.isBlank()) throw unavailable();
        try {
            var decision = client.post().uri(url + "/internal/v1/brain")
                    .header("X-Sarela-Agent-Key", key).header("X-Sarela-Owner", owner.toString())
                    .body(new Intake(message, turns.isEmpty() || !turns.getFirst().operation.equals("CLARIFY") ? null : turns.getFirst().agent,
                            turns.reversed().stream().map(t -> new Exchange(t.message, t.reply)).toList(), context)).retrieve().body(Decision.class);
            if (decision == null || decision.operation == null || decision.reply != null && decision.reply.length() > 2400
                    || decision.agent != null && !Set.of("credit", "debt").contains(decision.agent)
                    || decision.amount != null && (decision.amount.scale() > 2 || decision.amount.signum() <= 0
                        || decision.amount.compareTo(BigDecimal.valueOf(1000000)) > 0)
                    || decision.term != null && (decision.term < 1 || decision.term > 120)
                    || decision.purpose != null && !decision.purpose.matches("personal|vehicle|business|debt|housing|other|card"))
                throw unavailable();
            return decision;
        } catch (RestClientException failure) {
            throw unavailable();
        }
    }

    private ApiException unavailable() {
        return new ApiException(503, "BRAIN_UNAVAILABLE", "Sarela no está disponible ahora. Vuelve a intentarlo.");
    }
}
