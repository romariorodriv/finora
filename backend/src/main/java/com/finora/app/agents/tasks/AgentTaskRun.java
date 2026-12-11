package com.finora.app.agents.tasks;

import jakarta.persistence.*;
import org.hibernate.annotations.OnDelete;
import org.hibernate.annotations.OnDeleteAction;

import java.time.Instant;
import java.util.UUID;

@Entity
@Table(name = "agent_task_runs", uniqueConstraints = @UniqueConstraint(columnNames = {"task_id", "attempt"}))
class AgentTaskRun {
    @Id @GeneratedValue(strategy = GenerationType.UUID)
    UUID id;
    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "task_id", nullable = false, updatable = false)
    @OnDelete(action = OnDeleteAction.CASCADE)
    AgentTask task;
    @Column(nullable = false, updatable = false)
    int attempt;
    @Enumerated(EnumType.STRING) @Column(nullable = false, length = 20)
    TaskStatus status;
    @Column(nullable = false, updatable = false)
    Instant startedAt;
    Instant finishedAt;
    UUID workerId;
    Instant leaseUntil;
    Instant heartbeatAt;
    @Column(length = 40)
    String errorCode;
    @Column(length = 64)
    String completionDigest;

    protected AgentTaskRun() {}

    AgentTaskRun(AgentTask task, int attempt, Instant now) {
        this.task = task;
        this.attempt = attempt;
        this.startedAt = now;
        this.status = TaskStatus.RUNNING;
    }

    void finish(TaskStatus status, Instant now) {
        this.status = status;
        this.finishedAt = now;
    }
}
