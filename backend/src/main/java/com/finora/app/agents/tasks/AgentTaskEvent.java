package com.finora.app.agents.tasks;

import jakarta.persistence.*;
import org.hibernate.annotations.OnDelete;
import org.hibernate.annotations.OnDeleteAction;

import java.time.Instant;
import java.util.UUID;

@Entity
@Table(name = "agent_task_events")
class AgentTaskEvent {
    enum Type { CREATED, STATUS_CHANGED, PROGRESS_UPDATED }

    @Id @GeneratedValue(strategy = GenerationType.IDENTITY)
    Long id;
    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "task_id", nullable = false, updatable = false)
    @OnDelete(action = OnDeleteAction.CASCADE)
    AgentTask task;
    @ManyToOne(fetch = FetchType.LAZY)
    @JoinColumn(name = "run_id", updatable = false)
    @OnDelete(action = OnDeleteAction.CASCADE)
    AgentTaskRun run;
    @Column(name = "run_id", insertable = false, updatable = false)
    UUID runId;
    @Enumerated(EnumType.STRING) @Column(nullable = false, length = 20, updatable = false)
    Type eventType;
    @Enumerated(EnumType.STRING) @Column(nullable = false, length = 20, updatable = false)
    TaskStatus status;
    @Column(nullable = false, updatable = false)
    short progress;
    @Column(nullable = false, updatable = false)
    Instant createdAt;

    protected AgentTaskEvent() {}

    AgentTaskEvent(AgentTask task, AgentTaskRun run, Type type) {
        this.task = task;
        this.run = run;
        this.eventType = type;
        this.status = task.status;
        this.progress = task.progress;
        this.createdAt = task.updatedAt;
    }
}
