package com.finora.app.agents.tasks;


import com.fasterxml.jackson.databind.ObjectMapper;
import com.finora.app.auth.*;
import com.finora.app.privacy.AccountDeletionService;
import com.finora.app.shared.error.ApiException;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.Authentication;
import org.springframework.test.context.bean.override.mockito.MockitoBean;

import java.math.BigDecimal;
import java.util.*;
import java.util.concurrent.*;

import static com.finora.app.agents.tasks.BrainInterpreter.Operation.*;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

@SpringBootTest
class BrainIntegrationTest {
    @Autowired BrainController brain;
    @Autowired ActivityController activity;
    @Autowired UserRepository users;
    @Autowired AgentTaskService tasks;
    @Autowired ObjectMapper json;
    @Autowired AccountDeletionService deletion;
    @Autowired Turns turns;
    @MockitoBean BrainInterpreter interpreter;

    Authentication user() {
        var user = users.saveAndFlush(new User("Brain", UUID.randomUUID() + "@example.test", "fixture"));
        return UsernamePasswordAuthenticationToken.authenticated(user.id, null, List.of());
    }

    BrainController.Chat request(UUID chat, String message, UUID task, BrainInterpreter.Operation operation) {
        var plan = new BrainInterpreter.Decision(operation, "credit",
                operation == CREATE || operation == CHANGE ? BigDecimal.valueOf(8000) : null,
                null, null, false, false, false, null);
        when(interpreter.interpret(anyLong(), eq(message), any(), any())).thenReturn(plan);
        return new BrainController.Chat(chat, UUID.randomUUID(), message, task);
    }

    @Test
    void concurrentReplayOwnershipCancellationAndDeletion() throws Exception {
        var owner = user();
        var other = user();
        var id = brain.create(owner).id();
        var input = request(id, "Préstamo de 8000", null, CREATE);
        try (var executor = Executors.newFixedThreadPool(2)) {
            var first = executor.submit(() -> brain.chat(owner, input));
            var second = executor.submit(() -> brain.chat(owner, input));
            assertEquals(first.get().taskIds(), second.get().taskIds());
        }
        var task = brain.chat(owner, input).taskIds().getFirst();
        assertEquals(1, brain.messages(owner, id, 0).size());
        assertEquals(1, activity.list(owner, null, null, 0).size());
        assertEquals(TaskStatus.QUEUED, activity.get(owner, task).status());
        assertThrows(ApiException.class, () -> brain.messages(other, id, 0));
        assertThrows(ApiException.class, () -> brain.chat(other, input));
        assertThrows(ApiException.class, () -> activity.get(other, task));
        var foreign = request(brain.create(other).id(), "Cancela", task, CANCEL);
        assertThrows(ApiException.class, () -> brain.chat(other, foreign));
        assertEquals(List.of(task), brain.chat(owner, request(id, "Estado", task, STATUS)).taskIds());
        brain.chat(owner, request(id, "Cancela", task, CANCEL));
        assertEquals(TaskStatus.CANCELLED, tasks.get(owner, task).status());
        deletion.delete((Long) owner.getPrincipal());
        assertTrue(turns.findByConversation_IdAndRequestId(id, input.requestId()).isEmpty());
        assertThrows(ApiException.class, () -> brain.chat(owner, input));
    }

    @Test
    void recallAndLinkedResearch() {
        var owner = user();
        var id = brain.create(owner).id();
        var source = tasks.create(owner, "credit", json.createObjectNode().put("amount", 5000), 0, null).id();
        tasks.recordStatus(owner, source, TaskStatus.QUEUED, null);
        tasks.recordStatus(owner, source, TaskStatus.RUNNING, null);
        tasks.recordStatus(owner, source, TaskStatus.COMPLETED, json.createObjectNode().put("completion", "PARTIAL"));
        var recalled = brain.chat(owner, request(id, "Resultado", null, RESULT));
        assertTrue(recalled.reply().contains("parcial"));
        assertEquals(List.of(source), recalled.taskIds());
        var changed = brain.chat(owner, request(id, "Ahora 8000", null, CHANGE));
        assertEquals(source, tasks.get(owner, changed.taskIds().getFirst()).parentTaskId());
        assertEquals(5000, tasks.get(owner, source).objective().get("amount").asInt());
        var next = brain.chat(owner, request(id, "Continúa", source, CONTINUE));
        assertEquals(source, tasks.get(owner, next.taskIds().getFirst()).parentTaskId());
        deletion.delete((Long) owner.getPrincipal());
    }

    @Test
    void outageDoesNotCommit() {
        var owner = user();
        var id = brain.create(owner).id();
        var input = request(id, "Consulta", null, RESULT);
        when(interpreter.interpret(anyLong(), anyString(), any(), any())).thenThrow(new ApiException(503, "DOWN", "test"));
        assertThrows(ApiException.class, () -> brain.chat(owner, input));
        assertTrue(brain.messages(owner, id, 0).isEmpty());
        assertTrue(tasks.history(owner, 0, 10).isEmpty());
    }
}
