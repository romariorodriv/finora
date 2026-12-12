package com.finora.app.agents.tasks;

import com.finora.app.auth.User;
import jakarta.persistence.*;
import org.hibernate.annotations.OnDelete;
import org.hibernate.annotations.OnDeleteAction;

import java.time.Instant;
import java.util.UUID;

@Entity
@Table(name = "agent_memories", uniqueConstraints = @UniqueConstraint(columnNames = {"owner_id", "scope", "kind"}))
class PersonalMemory {
    @Id @GeneratedValue(strategy = GenerationType.UUID)
    UUID id;
    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "owner_id", nullable = false, updatable = false)
    @OnDelete(action = OnDeleteAction.CASCADE)
    User owner;
    @Column(nullable = false, updatable = false, length = 40)
    String scope;
    @Enumerated(EnumType.STRING)
    @Column(nullable = false, updatable = false, length = 24)
    AgentMemoryService.PreferenceKind kind;
    @Column(name = "preference_value", nullable = false, length = 32)
    String value;
    @Column(nullable = false, updatable = false)
    Instant createdAt;
    @Column(nullable = false)
    Instant updatedAt;
    @Column(nullable = false)
    Instant expiresAt;
    @Version
    Long version;

    protected PersonalMemory() {}

    PersonalMemory(User owner, String scope, AgentMemoryService.PreferenceKind kind, Instant createdAt) {
        this.owner = owner;
        this.scope = scope;
        this.kind = kind;
        this.createdAt = createdAt;
    }
}
