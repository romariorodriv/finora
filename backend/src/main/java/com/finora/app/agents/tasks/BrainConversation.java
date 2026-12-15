package com.finora.app.agents.tasks;


import com.finora.app.auth.User;
import jakarta.persistence.*;
import org.hibernate.annotations.OnDelete;
import org.hibernate.annotations.OnDeleteAction;
import org.springframework.data.domain.Pageable;
import org.springframework.data.repository.Repository;

import java.time.Instant;
import java.util.*;

@Entity
@Table(name = "agent_conversations")
class BrainConversation {
    @Id @GeneratedValue(strategy = GenerationType.UUID)
    UUID id;
    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "owner_id")
    @OnDelete(action = OnDeleteAction.CASCADE)
    User owner;
    @Column(length = 100)
    String title;
    Instant createdAt;
    Instant updatedAt;

    @Column(precision = 12, scale = 2)
    java.math.BigDecimal draftAmount;
    @Column(length = 3)
    String draftCurrency;
    Integer draftTerm;
    @Column(length = 20)
    String draftPurpose;
    UUID creditTask;

    void remember(BrainInterpreter.Decision plan, BrainActions.Answer answer) {
        if (!"credit".equals(answer.agent())) return;
        if (answer.operation() == BrainInterpreter.Operation.CLARIFY && plan.currency() != null) {
            draftAmount = plan.amount();
            draftCurrency = plan.currency();
            draftTerm = plan.term();
            draftPurpose = plan.purpose();
        }
        if (answer.ids().size() == 1) {
            UUID selected = answer.ids().getFirst();
            // With no draft, the purpose is a conversational clarification scoped to this task.
            if (draftCurrency == null && !selected.equals(creditTask)) draftPurpose = null;
            creditTask = selected;
            if (plan.operation() == BrainInterpreter.Operation.PURPOSE && draftCurrency == null)
                draftPurpose = plan.purpose();
            if (Set.of("CREATE", "CHANGE", "CONTINUE").contains(answer.operation().name())) {
                draftAmount = null;
                draftCurrency = draftPurpose = null;
                draftTerm = null;
            }
        }
    }

    record Summary(UUID id, String title, Instant updatedAt) {}
    Summary summary() { return new Summary(id, title, updatedAt); }
}

interface Conversations extends Repository<BrainConversation, UUID> {
    BrainConversation save(BrainConversation conversation);
    Optional<BrainConversation> findByIdAndOwner_Id(UUID id, Long owner);
    List<BrainConversation> findByOwner_IdOrderByUpdatedAtDescIdDesc(Long owner, Pageable page);
}

@Entity
@Table(name = "agent_turns", uniqueConstraints = @UniqueConstraint(columnNames = {"conversation_id", "request_id"}))
class BrainTurn {
    @Id @GeneratedValue(strategy = GenerationType.UUID)
    UUID id;
    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "conversation_id")
    @OnDelete(action = OnDeleteAction.CASCADE)
    BrainConversation conversation;
    UUID requestId;
    @Column(length = 500)
    String message;
    @Column(length = 2400)
    String reply;
    String operation;
    String agent;
    UUID selection;
    @Column(length = 512)
    String taskIds;
    Instant createdAt;

    record View(UUID requestId, String message, String reply, String operation, String agent,
                List<UUID> taskIds, Instant createdAt) {}
    View view() {
        var ids = taskIds.isEmpty() ? List.<UUID>of() :
                Arrays.stream(taskIds.split(",")).map(UUID::fromString).toList();
        return new View(requestId, message, reply, operation, agent, ids, createdAt);
    }
}

interface Turns extends Repository<BrainTurn, UUID> {
    BrainTurn save(BrainTurn turn);
    Optional<BrainTurn> findByConversation_IdAndRequestId(UUID conversation, UUID request);
    List<BrainTurn> findByConversation_IdOrderByCreatedAtDescIdDesc(UUID conversation, Pageable page);
}
