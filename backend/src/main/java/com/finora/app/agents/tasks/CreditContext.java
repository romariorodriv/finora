package com.finora.app.agents.tasks;

import com.fasterxml.jackson.databind.JsonNode;
import java.util.*;

// Only public observations cross the interpreter boundary. Never copy application data or raw forms.
record CreditContext(String bank, String url, List<Evidence> public_evidence) {
    record Evidence(String kind, String text, String source) {}

    static List<CreditContext> from(JsonNode result) {
        if (result == null) return List.of();
        List<CreditContext> rows = new ArrayList<>();
        for (var row : result.path("results")) {
            if (rows.size() >= 30) break;
            if ("ERROR".equals(row.path("status").asText())) continue;
            var evidence = new ArrayList<Evidence>();
            for (var item : row.path("public_evidence")) {
                if (evidence.size() >= 15) break;
                String text = item.path("text").asText("");
                String url = item.path("source").asText("");
                String kind = item.path("kind").asText("");
                if (kind.matches("amount|term|rate|fee|requirement") && !text.isBlank()
                        && text.length() <= 300 && url.startsWith("https://") && url.length() <= 500)
                    evidence.add(new Evidence(kind, text, url));
            }
            for (var form : row.path("observed_forms")) {
                String url = form.path("source").asText("");
                if (evidence.size() >= 15 || !url.startsWith("https://") || url.length() > 500) continue;
                var fields = new ArrayList<String>();
                for (var field : form.path("required_fields")) {
                    String label = switch (field.asText()) {
                        case "income" -> "ingresos";
                        case "employment" -> "situación laboral";
                        case "tenure" -> "antigüedad laboral";
                        case "amount" -> "monto";
                        case "term" -> "plazo";
                        default -> null;
                    };
                    if (label != null && !fields.contains(label)) fields.add(label);
                }
                if (!fields.isEmpty()) evidence.add(new Evidence("requirement",
                        "Campos del formulario observado — " + String.join(", ", fields), url));
            }
            rows.add(new CreditContext(row.path("bank").asText("Entidad"), row.path("url").asText(""), evidence));
        }
        return rows;
    }
}
