package com.finora.app.agents.tasks;

import com.fasterxml.jackson.databind.JsonNode;
import com.finora.app.auth.User;
import jakarta.persistence.*;
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.annotations.OnDelete;
import org.hibernate.annotations.OnDeleteAction;
import org.hibernate.type.SqlTypes;

import java.time.Instant;
import java.util.UUID;

@Entity
@Table(name = "agent_tasks")
class AgentTask {
    @Id @GeneratedValue(strategy = GenerationType.UUID)
    UUID id;
    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "user_id", nullable = false, updatable = false)
    @OnDelete(action = OnDeleteAction.CASCADE)
    User owner;
    @Column(nullable = false, length = 40, updatable = false)
    String agentType;
    @JdbcTypeCode(SqlTypes.JSON)
    @Column(nullable = false, updatable = false)
    JsonNode objective;
    @Enumerated(EnumType.STRING) @Column(nullable = false, length = 20)
    TaskStatus status;
    @Column(nullable = false)
    short priority;
    @Column(nullable = false)
    short progress;
    @Column(nullable = false, updatable = false)
    Instant createdAt;
    @Column(nullable = false)
    Instant updatedAt;
    Instant startedAt;
    Instant completedAt;
    @Column(updatable = false)
    UUID parentTaskId;
    @Version
    Long version;
    @JdbcTypeCode(SqlTypes.JSON)
    JsonNode result;
    Instant availableAt;
    @Column(length = 128, updatable = false)
    String idempotencyKey;
    @JdbcTypeCode(SqlTypes.JSON)
    JsonNode activity;
    @Column(nullable = false)
    boolean memoryExcluded;
    String employmentCipher;
    Instant employmentExpiry;

    protected AgentTask() {}

    AgentTask(User owner, String agentType, JsonNode objective, short priority, UUID parent, Instant now) {
        this.owner = owner;
        this.agentType = agentType;
        this.objective = objective.deepCopy();
        this.priority = priority;
        this.parentTaskId = parent;
        this.status = TaskStatus.CREATED;
        this.createdAt = now;
        this.updatedAt = now;
    }

    void apply(TaskStatus next, short progress, JsonNode result, Instant now) {
        status = next;
        this.progress = progress;
        if (next == TaskStatus.RUNNING && startedAt == null) startedAt = now;
        if (next.isTerminal()) completedAt = now;
        this.result = result == null ? null : result.deepCopy();
        updatedAt = now;
    }
}
