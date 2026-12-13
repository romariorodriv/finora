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

@SpringBootTest(properties="SARELA_ACTION_MODE=SIMULATION")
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
        assertEquals("AUTHORIZED", api.decide(owner, r.id(), yes).state());
        assertEquals("CANCELLED", api.decide(owner, r.id(), new ApplicationController.Approval(r.scope(), false)).state());
        assertThrows(ApiException.class, () -> api.decide(owner, r.id(), yes));
        assertTrue(api.history(other).isEmpty());
    }
}
