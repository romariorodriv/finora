package com.finora.app.agents.tasks;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.finora.app.auth.User;
import com.finora.app.auth.UserRepository;
import com.finora.app.shared.error.ApiException;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.authority.SimpleGrantedAuthority;

import java.util.List;
import java.util.UUID;
import java.util.concurrent.Callable;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;

import static org.junit.jupiter.api.Assertions.*;

@SpringBootTest
class AgentTaskServiceTest {
    @Autowired AgentTaskService service;
    @Autowired UserRepository users;
    @Autowired ObjectMapper json;
    @Autowired JdbcTemplate jdbc;

    @Test
    void keepsTaskAttemptsAndEventsAcrossTransactions() {
        Authentication owner = user("USER");
        var objective = json.createObjectNode().put("amount", 1000);
        var task = service.create(owner, "credit", objective, 4, null);
        objective.put("amount", 25);
        assertEquals(1000, service.get(owner, task.id()).objective().get("amount").asInt());
        assertEquals(TaskStatus.CREATED, task.status());
        assertEquals(4, task.priority());
        assertEquals(task.id(), service.create(owner, "debt", objective, 0, task.id()).parentTaskId());

        service.recordStatus(owner, task.id(), TaskStatus.QUEUED, null);
        var running = service.recordStatus(owner, task.id(), TaskStatus.RUNNING, null);
        assertNotNull(running.startedAt());
        service.recordProgress(owner, task.id(), 30);
        service.recordProgress(owner, task.id(), 30);
        service.recordStatus(owner, task.id(), TaskStatus.WAITING_FOR_USER, null);
        service.recordStatus(owner, task.id(), TaskStatus.QUEUED, null);
        service.recordStatus(owner, task.id(), TaskStatus.RUNNING, null);
        service.recordStatus(owner, task.id(), TaskStatus.COMPLETED,
                json.createObjectNode().put("completion", "PARTIAL"));

        var saved = service.get(owner, task.id());
        assertEquals(TaskStatus.COMPLETED, saved.status());
        assertEquals(100, saved.progress());
        assertEquals("PARTIAL", saved.result().get("completion").asText());
        assertNotNull(saved.completedAt());
        assertEquals(running.startedAt().getEpochSecond(), saved.startedAt().getEpochSecond());
        var runs = service.runs(owner, task.id(), 0, 10);
        assertEquals(List.of(2, 1), runs.stream().map(AgentTaskService.RunView::attempt).toList());
        assertEquals(List.of(TaskStatus.COMPLETED, TaskStatus.WAITING_FOR_USER),
                runs.stream().map(AgentTaskService.RunView::status).toList());
        assertTrue(runs.stream().allMatch(r -> r.finishedAt() != null));
        var events = service.events(owner, task.id(), 0, 20);
        assertEquals(8, events.size());
        assertEquals(runs.getFirst().id(), events.getFirst().runId());
        assertEquals(1, events.stream().filter(e -> e.type().equals("PROGRESS_UPDATED")).count());
        assertEquals("CREATED", events.getLast().type());
        assertEquals(2, service.history(owner, 0, 10).size());
        assertEquals(1, service.history(owner, 1, 1).size());
    }

    @Test
    void deniesCrossOwnerAccessIncludingAdminsAndRelatedTasks() {
        Authentication owner = user("USER");
        Authentication outsider = user("ADMIN");
        var objective = json.createObjectNode().put("amount", 1000);
        UUID id = service.create(owner, "credit", objective, 0, null).id();
        assertEquals(401, assertThrows(ApiException.class, () -> service.get(null, id)).status);
        assertEquals(401, assertThrows(ApiException.class, () -> service.get(
                UsernamePasswordAuthenticationToken.unauthenticated(owner.getPrincipal(), null), id)).status);
        assertEquals(404, assertThrows(ApiException.class, () -> service.get(outsider, id)).status);
        assertEquals(404, assertThrows(ApiException.class, () -> service.runs(outsider, id, 0, 10)).status);
        assertEquals(404, assertThrows(ApiException.class, () -> service.events(outsider, id, 0, 10)).status);
        assertEquals(404, assertThrows(ApiException.class, () -> service.recordStatus(
                outsider, id, TaskStatus.QUEUED, null)).status);
        assertEquals(404, assertThrows(ApiException.class, () -> service.recordProgress(outsider, id, 10)).status);
        assertEquals(404, assertThrows(ApiException.class, () -> service.create(outsider, "debt", objective, 0, id)).status);
        assertTrue(service.history(outsider, 0, 10).isEmpty());
        assertEquals(1, service.events(owner, id, 0, 10).size());
    }

    @Test
    void rejectsInvalidPayloadsAndTransitionsWithoutRecordingHistory() {
        Authentication owner = user("USER");
        var objective = json.createObjectNode().put("amount", 1000);
        assertEquals(400, assertThrows(ApiException.class, () -> service.create(
                owner, "../credit", objective, -1, null)).status);
        assertEquals(400, assertThrows(ApiException.class, () -> service.create(
                owner, "credit", json.createObjectNode(), 0, null)).status);
        assertEquals(400, assertThrows(ApiException.class, () -> service.history(owner, 0, 101)).status);
        UUID id = service.create(owner, "credit", objective, 0, null).id();
        assertEquals(409, assertThrows(ApiException.class, () -> service.recordStatus(
                owner, id, TaskStatus.RUNNING, null)).status);
        assertEquals(400, assertThrows(ApiException.class, () -> service.recordStatus(
                owner, id, TaskStatus.QUEUED, objective)).status);
        service.recordStatus(owner, id, TaskStatus.CANCELLED, null);
        assertEquals(409, assertThrows(ApiException.class, () -> service.recordStatus(
                owner, id, TaskStatus.QUEUED, null)).status);
        assertTrue(service.runs(owner, id, 0, 10).isEmpty());
        assertEquals(2, service.events(owner, id, 0, 10).size());
    }

    @Test
    void concurrentTransitionsWriteOnlyOneAttemptAndAccountRemovalCascades() throws Exception {
        Authentication owner = user("USER");
        var objective = json.createObjectNode().put("amount", 1000);
        UUID id = service.create(owner, "credit", objective, 0, null).id();
        UUID child = service.create(owner, "credit", objective, 0, id).id();
        service.recordStatus(owner, id, TaskStatus.QUEUED, null);
        var ready = new CountDownLatch(2);
        var go = new CountDownLatch(1);
        Callable<Integer> transition = () -> {
            ready.countDown();
            assertTrue(go.await(10, TimeUnit.SECONDS));
            try {
                service.recordStatus(owner, id, TaskStatus.RUNNING, null);
                return 200;
            } catch (ApiException rejected) {
                return rejected.status;
            }
        };
        try (var threads = Executors.newFixedThreadPool(2)) {
            var first = threads.submit(transition);
            var second = threads.submit(transition);
            assertTrue(ready.await(10, TimeUnit.SECONDS));
            go.countDown();
            int a = first.get(15, TimeUnit.SECONDS);
            int b = second.get(15, TimeUnit.SECONDS);
            assertEquals(List.of(200, 409), java.util.stream.IntStream.of(a, b).sorted().boxed().toList());
        }
        assertEquals(1, service.runs(owner, id, 0, 10).size());
        assertEquals(3, service.events(owner, id, 0, 10).size());
        users.deleteById((Long) owner.getPrincipal());
        assertTrue(service.history(owner, 0, 10).isEmpty());
        assertEquals(0, jdbc.queryForObject("select count(*) from agent_task_runs where task_id = ?", Integer.class, id));
        assertEquals(0, jdbc.queryForObject(
                "select count(*) from agent_task_events where task_id in (?, ?)", Integer.class, id, child));
        assertEquals(401, assertThrows(ApiException.class, () -> service.create(owner, "credit", objective, 0, null)).status);
    }

    private Authentication user(String role) {
        User user = users.saveAndFlush(new User("Task QA", UUID.randomUUID() + "@example.test", "test-hash"));
        return UsernamePasswordAuthenticationToken.authenticated(user.id, null,
                List.of(new SimpleGrantedAuthority("ROLE_" + role)));
    }
}
