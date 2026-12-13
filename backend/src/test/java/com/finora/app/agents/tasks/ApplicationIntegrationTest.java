package com.finora.app.agents.tasks;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.finora.app.auth.*;
import com.finora.app.shared.error.ApiException;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.Authentication;
import java.util.*;
import static org.junit.jupiter.api.Assertions.*;

@SpringBootTest(properties={"SARELA_ACTION_MODE=SIMULATION","SARELA_REQUIREMENT_KEY=synthetic-test-only-never-used-in-deployment"})
class ApplicationIntegrationTest {
    @Autowired ApplicationController api;
    @Autowired UserRepository users;
    @Autowired AgentTaskRepository tasks;
    @Autowired ObjectMapper json;

    Authentication user() {
        var user = users.saveAndFlush(new User("Demo", UUID.randomUUID()+"@example.test","fixture"));
        return UsernamePasswordAuthenticationToken.authenticated(user.id, null, List.of());
    }

    AgentTask research(Authentication auth) {
        var task = new AgentTask(users.findById(AgentTaskService.owner(auth)).orElseThrow(), "credit",
                json.createObjectNode().put("amount", 5000).put("term_months", 12), (short)0, null, java.time.Instant.now());
        task.status = TaskStatus.COMPLETED;
        return tasks.save(task);
    }

    @Autowired DurableTaskQueue queue;

    @Autowired PrivateRequirementController requirements;

    @Test void privateEmploymentOnlyWhenRequired() {
        var owner = user();
        var other = user();
        var task = research(owner);
        var choice = new PrivateRequirementController.Choice(PrivateRequirementController.Employment.INDEPENDENT, true);
        assertThrows(ApiException.class, () -> requirements.store(owner, task.id, choice));
        var result = json.createObjectNode();
        result.putArray("results").addObject().putArray("observed_forms").addObject()
                .put("kind","CREDIT_EVALUATION").put("verification_status","PUBLIC_PURPOSE_VERIFIED")
                .putArray("required_fields").add("employment");
        task.result = result;
        tasks.save(task);
        requirements.store(owner, task.id, choice);
        assertFalse(tasks.findByIdAndOwner_Id(task.id, AgentTaskService.owner(owner)).orElseThrow()
                .employmentCipher.contains("INDEPENDENT"));
        assertTrue(requirements.list(other, task.id.toString()).isEmpty());
        assertThrows(ApiException.class, () -> requirements.forget(other, task.id));
        assertEquals(choice.employment(), requirements.list(owner, null).getFirst().employment());
        requirements.forget(owner, task.id);
        assertTrue(requirements.list(owner, null).isEmpty());
    }

    @Test void oneIntentAndReceipt() {
        var owner = user();
        var review = api.review(owner, research(owner).id.toString());
        api.decide(owner, review.id(), new ApplicationController.Approval(review.scope(), true));
        var worker = UUID.randomUUID();
        var lease = queue.claim(worker, List.of("application"));
        while (!lease.objective().path("consent").asText().equals(review.id().toString())) {
            queue.complete(lease.taskId(), lease.runId(), worker,
                    new DurableTaskQueue.Completion(DurableTaskQueue.Outcome.FAILED, null, null, "BLOCKED"));
            lease = queue.claim(worker, List.of("application"));
        }
        var task = lease.taskId();
        var run = lease.runId();
        assertEquals(review.id(), queue.authorizeIntent(task,run,worker).consent());
        assertThrows(ApiException.class, () -> queue.authorizeIntent(task,run,worker));
        assertEquals("SUBMISSION_UNCONFIRMED", api.history(owner).getFirst().state());
        var result = json.createObjectNode().put("state","SUBMITTED").put("reference","SIM-"+review.id());
        queue.complete(task,run,worker,new DurableTaskQueue.Completion(DurableTaskQueue.Outcome.SUCCEEDED,result,null,null));
        assertEquals("SUBMITTED", api.history(owner).getFirst().state());
    }

    @Autowired org.springframework.jdbc.core.JdbcTemplate jdbc;

    @Test void expiredReviewAndDisabledChannels() {
        var owner = user();
        var review = api.review(owner, research(owner).id.toString());
        jdbc.update("update credit_consents set expires_at=created_at where id=?", review.id());
        assertEquals("EXPIRED", api.history(owner).getFirst().state());
        assertThrows(ApiException.class, () -> api.decide(owner, review.id(),
                new ApplicationController.Approval(review.scope(), true)));
        assertThrows(ApiException.class, () -> queue.enqueue(owner, "debt",
                json.createObjectNode().put("amount", 1), null));
        assertNull(queue.claim(UUID.randomUUID(), List.of("debt")));
    }

    @Test void concurrentDecisionsAndUserBudget() throws Exception {
        var owner = user();
        var r = api.review(owner, research(owner).id.toString());
        var yes = new ApplicationController.Approval(r.scope(), true);
        java.util.concurrent.Callable<Boolean> decision = () -> {
            try {
                return "QUEUED".equals(api.decide(owner, r.id(), yes).state());
            } catch (ApiException blocked) {
                return false;
            }
        };
        try (var executor = java.util.concurrent.Executors.newVirtualThreadPerTaskExecutor()) {
            var attempts = executor.invokeAll(List.of(decision, decision));
            assertNotEquals(attempts.getFirst().get(), attempts.getLast().get());
        }
        for (int i = 0; i < 2; i++) {
            var next = api.review(owner, research(owner).id.toString());
            api.decide(owner, next.id(), yes);
        }
        var excess = api.review(owner, research(owner).id.toString());
        assertThrows(ApiException.class, () -> api.decide(owner, excess.id(), yes));
    }

    @Test void ownershipScopeAndRevocation() {
        var owner = user();
        var other = user();
        var id = research(owner).id.toString();
        assertThrows(ApiException.class, () -> api.review(other, id));
        var r = api.review(owner, id);
        assertEquals(r.id(), api.review(owner, id).id());
        var yes = new ApplicationController.Approval(r.scope(), true);
        assertThrows(ApiException.class, () -> api.decide(other, r.id(), yes));
        assertThrows(ApiException.class, () -> api.decide(owner, r.id(), new ApplicationController.Approval("otro", true)));
        assertEquals("QUEUED", api.decide(owner, r.id(), yes).state());
        assertEquals("CANCELLED", api.decide(owner, r.id(), new ApplicationController.Approval(r.scope(), false)).state());
        assertThrows(ApiException.class, () -> api.decide(owner, r.id(), yes));
        assertTrue(api.history(other).isEmpty());
    }
}
