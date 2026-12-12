package com.finora.app.agents.tasks;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.finora.app.auth.User;
import com.finora.app.auth.UserRepository;
import com.finora.app.shared.error.ApiException;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.Authentication;
import org.springframework.test.web.servlet.MockMvc;

import java.sql.Timestamp;
import java.time.Instant;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;

import static org.junit.jupiter.api.Assertions.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest(properties = {
        "SARELA_TASK_WORKER_KEY=test-worker-only", "SARELA_TASK_GLOBAL_CONCURRENCY=2",
        "SARELA_TASK_USER_CONCURRENCY=1", "SARELA_TASK_MAX_ATTEMPTS=2",
        "SARELA_TASK_RETRY_SECONDS=60", "SARELA_TASK_MAX_RETRY_SECONDS=240"
})
@AutoConfigureMockMvc
class DurableTaskQueueTest {
    @Autowired DurableTaskQueue queue;
    @Autowired AgentTaskService tasks;
    @Autowired UserRepository users;
    @Autowired JdbcTemplate jdbc;
    @Autowired ObjectMapper json;
    @Autowired MockMvc mvc;

    @Test
    void serializedClaimsRespectGlobalAndOwnerCapacityAndReplayTheSameLease() throws Exception {
        String agent = type();
        var alice = user();
        var bob = user();
        var carol = user();
        var first = queue.enqueue(alice, agent, objective(1), null);
        var second = queue.enqueue(alice, agent, objective(2), null);
        var third = queue.enqueue(bob, agent, objective(3), null);
        var fourth = queue.enqueue(carol, agent, objective(4), null);
        UUID workerA = UUID.randomUUID();
        UUID workerB = UUID.randomUUID();
        UUID workerC = UUID.randomUUID();
        var gate = new CountDownLatch(1);
        try (var pool = Executors.newFixedThreadPool(2)) {
            var one = pool.submit(() -> { gate.await(); return queue.claim(workerA, List.of(agent)); });
            var two = pool.submit(() -> { gate.await(); return queue.claim(workerB, List.of(agent)); });
            gate.countDown();
            var a = one.get(10, TimeUnit.SECONDS);
            var b = two.get(10, TimeUnit.SECONDS);
            assertNotNull(a);
            assertNotNull(b);
            assertEquals(java.util.Set.of(first.id(), third.id()),
                    java.util.Set.of(publicId(a.taskId()), publicId(b.taskId())));
            assertEquals(a.runId(), queue.claim(workerA, List.of(agent)).runId());
            assertNull(queue.claim(workerC, List.of(agent)));
            assertEquals("QUEUED", queue.get(alice, agent, second.id()).state());
            assertEquals("QUEUED", queue.get(carol, agent, fourth.id()).state());
        } finally {
            queue.cancel(alice, agent, first.id());
            queue.cancel(alice, agent, second.id());
            queue.cancel(bob, agent, third.id());
            queue.cancel(carol, agent, fourth.id());
        }
    }

    @Test
    void expiryAndBackoffRecoverWorkAndRejectWritesFromOldAttempts() {
        var owner = user();
        String agent = type();
        var job = queue.enqueue(owner, agent, objective(1000), null);
        UUID oldWorker = UUID.randomUUID();
        var old = queue.claim(oldWorker, List.of(agent));
        var activity = json.createObjectNode().put("Browser", "REVIEWED");
        queue.heartbeat(old.taskId(), old.runId(), oldWorker, activity);
        assertEquals(activity, queue.get(owner, agent, job.id()).activity());
        assertStatus(409, () -> queue.heartbeat(old.taskId(), old.runId(), UUID.randomUUID(), activity));
        jdbc.update("UPDATE agent_task_runs SET lease_until = ? WHERE id = ?", past(), old.runId());
        var outcome = new DurableTaskQueue.Completion(DurableTaskQueue.Outcome.SUCCEEDED, objective(1000), activity, null);
        assertStatus(409, () -> queue.heartbeat(old.taskId(), old.runId(), oldWorker, activity));
        assertStatus(409, () -> queue.complete(old.taskId(), old.runId(), oldWorker, outcome));
        UUID replacement = UUID.randomUUID();
        assertNull(queue.claim(replacement, List.of(agent)));
        assertEquals("QUEUED", queue.get(owner, agent, job.id()).state());
        assertEquals(TaskStatus.EXPIRED, tasks.runs(owner, old.taskId(), 0, 10).getFirst().status());
        jdbc.update("UPDATE agent_tasks SET available_at = ? WHERE id = ?", past(), old.taskId());
        var fresh = queue.claim(replacement, List.of(agent));
        assertEquals(old.taskId(), fresh.taskId());
        assertNotEquals(old.runId(), fresh.runId());
        assertStatus(409, () -> queue.complete(old.taskId(), old.runId(), oldWorker, outcome));
        queue.complete(fresh.taskId(), fresh.runId(), replacement, outcome);
        int eventCount = tasks.events(owner, fresh.taskId(), 0, 20).size();
        queue.complete(fresh.taskId(), fresh.runId(), replacement, outcome);
        assertEquals(eventCount, tasks.events(owner, fresh.taskId(), 0, 20).size());
        assertEquals("COMPLETED", queue.get(owner, agent, job.id()).state());
        assertEquals(1000, queue.get(owner, agent, job.id()).result().get("amount").intValue());
        assertStatus(409, () -> queue.complete(fresh.taskId(), fresh.runId(), replacement,
                new DurableTaskQueue.Completion(DurableTaskQueue.Outcome.SUCCEEDED, objective(2), activity, null)));
    }

    @Test
    void enforcesSubmissionIdempotencyCancellationAndOwnership() {
        var owner = user();
        var outsider = user();
        String agent = type();
        var job = queue.enqueue(owner, agent, objective(3), "request-1");
        assertEquals(job.id(), queue.enqueue(owner, agent, objective(3), "request-1").id());
        assertStatus(409, () -> queue.enqueue(owner, agent, objective(4), "request-1"));
        assertStatus(404, () -> queue.get(outsider, agent, job.id()));
        assertStatus(404, () -> queue.cancel(outsider, agent, job.id()));
        assertStatus(404, () -> queue.get(owner, "other", job.id()));
        UUID worker = UUID.randomUUID();
        var lease = queue.claim(worker, List.of(agent));
        if (lease == null || !publicId(lease.taskId()).equals(job.id())) fail("Expected owner's task to be claimed");
        assertStatus(409, () -> tasks.recordStatus(owner, lease.taskId(), TaskStatus.COMPLETED, objective(3)));
        assertEquals("CANCELLED", queue.cancel(owner, agent, job.id()).state());
        assertEquals("CANCELLED", queue.cancel(owner, agent, job.id()).state());
        assertStatus(409, () -> queue.complete(lease.taskId(), lease.runId(), worker,
                new DurableTaskQueue.Completion(DurableTaskQueue.Outcome.SUCCEEDED, objective(3), null, null)));
        assertStatus(409, () -> queue.heartbeat(lease.taskId(), lease.runId(), worker, null));
        assertNull(queue.claim(UUID.randomUUID(), List.of(agent)));
        assertEquals(job.id(), queue.enqueue(owner, agent, objective(3), "request-1").id());
    }

    @Test
    void transientFailuresStopAtConfiguredAttemptLimit() {
        var owner = user();
        String agent = type();
        var job = queue.enqueue(owner, agent, objective(7), null);
        UUID worker = UUID.randomUUID();
        var first = queue.claim(worker, List.of(agent));
        var retry = new DurableTaskQueue.Completion(DurableTaskQueue.Outcome.RETRY, null, null, "TEST_TRANSIENT");
        queue.complete(first.taskId(), first.runId(), worker, retry);
        assertEquals("QUEUED", queue.get(owner, agent, job.id()).state());
        assertNull(queue.claim(worker, List.of(agent)));
        jdbc.update("UPDATE agent_tasks SET available_at = ? WHERE id = ?", past(), first.taskId());
        var second = queue.claim(worker, List.of(agent));
        queue.complete(second.taskId(), second.runId(), worker, retry);
        assertEquals("FAILED", queue.get(owner, agent, job.id()).state());
        assertEquals(2, tasks.runs(owner, second.taskId(), 0, 10).size());
        assertNull(queue.claim(worker, List.of(agent)));
    }

    @Test
    void researchWritesAreVersionedAndSurviveLeaseReplacement() throws Exception {
        var owner = user();
        var job = queue.enqueue(owner, "credit", objective(1309), "research-checkpoint-test");
        UUID worker = UUID.randomUUID();
        var lease = queue.claim(worker, List.of("credit"));
        assertNotNull(lease);
        assertNull(lease.researchState());
        var state = json.createObjectNode().put("version", 1);
        state.putObject("checkpoint").put("stage", "inspect_public_evidence");
        state.putObject("budget").put("reserved_tokens", 4000);
        UUID write = UUID.randomUUID();
        queue.saveResearch(lease.taskId(), lease.runId(), worker, write, 0, state);
        queue.saveResearch(lease.taskId(), lease.runId(), worker, write, 0, state);
        assertStatus(409, () -> queue.saveResearch(lease.taskId(), lease.runId(), worker, UUID.randomUUID(), 0, state));
        assertStatus(409, () -> queue.saveResearch(lease.taskId(), lease.runId(), UUID.randomUUID(), write, 1, state));
        assertEquals(1, queue.claim(worker, List.of("credit")).researchRevision());
        jdbc.update("""
                UPDATE agent_task_runs SET started_at = ?, lease_until = ?
                WHERE id = ?
                """, Timestamp.from(Instant.now().minusSeconds(10)), Timestamp.from(Instant.now().minusSeconds(2)),
                lease.runId());
        assertStatus(409, () -> queue.saveResearch(lease.taskId(), lease.runId(), worker, write, 0, state));
        UUID replacement = UUID.randomUUID();
        assertNull(queue.claim(replacement, List.of("credit")));
        jdbc.update("UPDATE agent_tasks SET available_at = ? WHERE id = ?", past(), lease.taskId());
        var fresh = queue.claim(replacement, List.of("credit"));
        assertNotNull(fresh);
        assertEquals(2, fresh.attempt());
        assertTrue(fresh.elapsedMillis() >= 7000);
        assertEquals(0, fresh.researchRevision());
        assertEquals(state, fresh.researchState());
        var request = post("/internal/v1/agent-tasks/{task}/runs/{run}/research", fresh.taskId(), fresh.runId())
                .contentType("application/json").content(json.createObjectNode().put("worker", replacement.toString())
                        .put("writeId", UUID.randomUUID().toString()).put("revision", 0).set("state", state).toString());
        mvc.perform(request).andExpect(status().isUnauthorized());
        mvc.perform(request.header("X-Sarela-Task-Key", "test-worker-only")).andExpect(status().isNoContent());
        queue.cancel(owner, "credit", job.id());
        assertStatus(409, () -> queue.saveResearch(fresh.taskId(), fresh.runId(), replacement, UUID.randomUUID(), 1, state));
    }

    @Test
    void requiresDedicatedCredentialAtInternalEndpoints() throws Exception {
        String body = "{\"worker\":\"" + UUID.randomUUID() + "\",\"agents\":[\"unused\"]}";
        var request = post("/internal/v1/agent-tasks/claim").contentType("application/json").content(body);
        mvc.perform(request).andExpect(status().isUnauthorized());
        mvc.perform(request.header("X-Sarela-Task-Key", "test-worker-only")).andExpect(status().isNoContent());
    }

    private static void assertStatus(int status, org.junit.jupiter.api.function.Executable action) {
        assertEquals(status, assertThrows(ApiException.class, action).status);
    }

    private Authentication user() {
        var user = users.saveAndFlush(new User("Durable task QA", UUID.randomUUID() + "@example.test", "test"));
        return UsernamePasswordAuthenticationToken.authenticated(user.id, null, List.of());
    }

    private static String type() {
        return "a_" + UUID.randomUUID().toString().replace("-", "");
    }

    private static Timestamp past() {
        return Timestamp.from(Instant.now().minusSeconds(120));
    }

    private com.fasterxml.jackson.databind.node.ObjectNode objective(int value) {
        return json.createObjectNode().put("amount", value).put("research_only", true);
    }

    private static String publicId(UUID id) {
        return id.toString().replace("-", "");
    }
}
