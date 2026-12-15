package com.finora.app.agents.tasks;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.finora.app.auth.*;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import java.util.*;
import static org.junit.jupiter.api.Assertions.*;

@SpringBootTest
@EnabledIfEnvironmentVariable(named = "SARELA_RESTART_PHASE", matches = "write|read")
class BrainRestartIT {
    @Autowired UserRepository users;
    @Autowired BrainController brain;
    @Autowired AgentTaskService tasks;
    @Autowired AgentTaskRepository repository;
    @Autowired ObjectMapper json;

    @Test
    void acrossProcesses() throws Exception {
        assertTrue(System.getenv("SPRING_DATASOURCE_URL").matches("jdbc:postgresql://127[.]0[.]0[.]1:[0-9]+/sarela_811"));
        assertEquals("http://127.0.0.1:55782", System.getenv("SARELA_AGENT_URL"));
        String email = "restart811-" + System.getenv("SARELA_RESTART_RUN") + "@example.invalid";
        boolean write = "write".equals(System.getenv("SARELA_RESTART_PHASE"));
        var user = write ? users.saveAndFlush(new User("QA", email, "fixture")) :
                users.findByEmailIgnoreCase(email).orElseThrow();
        var owner = UsernamePasswordAuthenticationToken.authenticated(user.id, null, List.of());
        var id = write ? brain.create(owner).id() : brain.list(owner, 0).getFirst().id();
        java.util.function.Function<String, BrainTurn.View> send = text ->
                brain.chat(owner, new BrainController.Chat(id, UUID.randomUUID(), text, null));
        if (write) {
            assertEquals("CLARIFY", send.apply("Necesito financiar mi negocio con 4600 soles").operation());
            for (int i = 0; i < 5; i++) send.apply("¿Qué es la inflación?");
            return;
        }
        assertEquals(6, brain.messages(owner, id, 0).size());
        var answer = send.apply("Me vendrían bien 2 años");
        assertEquals("CREATE", answer.operation());
        var task = repository.findByIdAndOwner_Id(answer.taskIds().getFirst(), user.id).orElseThrow();
        assertEquals(4600, task.objective.path("amount").asInt());
        assertEquals(24, task.objective.path("term_months").asInt());
        assertEquals("business", task.objective.path("purpose").asText());
        assertEquals("PEN", task.objective.path("currency").asText());
        task.status = TaskStatus.COMPLETED;
        task.result = json.readTree("""
            {"results":[{"bank":"Banco QA","url":"https://qa.example/p","public_evidence":[
              {"kind":"amount","text":"Desde S/ 200 hasta S/ 5000","source":"https://qa.example/p"},
              {"kind":"term","text":"Plazo de 6 a 36 meses","source":"https://qa.example/p"},
              {"kind":"rate","text":"TCEA 16%","source":"https://qa.example/p"},
              {"kind":"requirement","text":"Independientes con recibos","source":"https://qa.example/p"}]}]}
            """);
        repository.save(task);
        for (String question : List.of("¿Cuál tiene el menor costo conocido?",
                "¿Qué entidades tienen requisitos para independientes?", "¿De dónde obtuviste esa información?",
                "¿Qué información falta confirmar?", "¿Cuánto terminaría pagando?")) {
            var turn = send.apply(question);
            assertEquals("RESULT", turn.operation());
            assertEquals(List.of(task.id), turn.taskIds());
            assertTrue(turn.reply().contains("Banco QA"), turn.reply());
        }
        assertEquals(1, tasks.history(owner, 0, 10).size());
    }
}
