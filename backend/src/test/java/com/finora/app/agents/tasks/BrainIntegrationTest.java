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

    @Autowired Conversations conversations;
    @Autowired DurableTaskQueue queue;

    @Test
    void storedDraftAndRetry() {
        var owner = user();
        var id = brain.create(owner).id();
        var first = request(id, "Capital para mi negocio", null, CLARIFY);
        when(interpreter.interpret(anyLong(), eq(first.message()), any(), any())).thenReturn(
                new BrainInterpreter.Decision(CLARIFY, "credit", BigDecimal.valueOf(4600), null, "business",
                        false, false, false, "Elige el plazo", "PEN"));
        brain.chat(owner, first);
        for (int i = 0; i < 5; i++) brain.chat(owner, request(id, "Otro tema " + i, null, GENERAL));
        var next = request(id, "En 2 años", null, CREATE);
        when(interpreter.interpret(anyLong(), eq(next.message()), any(), any()))
                .thenThrow(new ApiException(429, "CHAT_LIMIT", "test"))
                .thenAnswer(invocation -> {
                    BrainInterpreter.Context context = invocation.getArgument(3);
                    var draft = context.draft();
                    assertEquals(4600, draft.amount().intValueExact());
                    assertEquals("business", draft.purpose());
                    assertEquals("PEN", draft.currency());
                    return new BrainInterpreter.Decision(CREATE, "credit", draft.amount(), 24, draft.purpose(),
                            false, false, false, null, draft.currency());
                });
        assertThrows(ApiException.class, () -> brain.chat(owner, next));
        assertEquals(6, brain.messages(owner, id, 0).size());
        assertThrows(ApiException.class, () -> brain.messages(user(), id, 0));
        var answer = brain.chat(owner, next);
        assertEquals(answer.taskIds(), brain.chat(owner, next).taskIds());
        assertEquals(1, tasks.history(owner, 0, 10).size());
        var saved = conversations.findByIdAndOwner_Id(id, (Long) owner.getPrincipal()).orElseThrow();
        assertNull(saved.draftCurrency);
        assertEquals(answer.taskIds().getFirst(), saved.creditTask);
        assertEquals(24, tasks.get(owner, saved.creditTask).objective().path("term_months").asInt());
    }

    @Test
    void admissionIsPerOwnerAndReplayIsFree() {
        var first = user();
        var objective = json.createObjectNode().put("amount", 3300);
        var initial = queue.enqueue(first, "credit", objective, "key0");
        for (int i = 1; i < 6; i++) queue.enqueue(first, "credit", objective, "key" + i);
        var failure = assertThrows(ApiException.class, () -> queue.enqueue(first, "credit", objective, "key6"));
        assertEquals("RESEARCH_LIMIT", failure.code);
        assertEquals(initial.id(), queue.enqueue(first, "credit", objective, "key0").id());
        assertNotEquals(initial.id(), queue.enqueue(user(), "credit", objective, "key0").id());
    }
}
