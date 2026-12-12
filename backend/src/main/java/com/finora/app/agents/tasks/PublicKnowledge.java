package com.finora.app.agents.tasks;

import com.fasterxml.jackson.databind.JsonNode;
import jakarta.persistence.*;
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

import java.time.Instant;
import java.util.UUID;

@Entity
@Table(name = "agent_public_knowledge", uniqueConstraints = @UniqueConstraint(columnNames = {"source_url", "kind"}))
class PublicKnowledge {
    @Id @GeneratedValue(strategy = GenerationType.UUID)
    UUID id;
    @Column(nullable = false, updatable = false, length = 512)
    String sourceUrl;
    @Column(nullable = false, length = 16)
    String topic;
    @Enumerated(EnumType.STRING)
    @Column(nullable = false, updatable = false, length = 24)
    PublicKnowledgeService.Kind kind;
    @JdbcTypeCode(SqlTypes.JSON)
    @Column(nullable = false)
    JsonNode content;
    @JdbcTypeCode(SqlTypes.JSON)
    JsonNode previousContent;
    Instant previousVerifiedAt;
    @Column(nullable = false)
    Instant verifiedAt;
    @Column(nullable = false)
    Instant expiresAt;
    @Column(nullable = false)
    boolean needsReview;
    @Version
    Long version;

    protected PublicKnowledge() {}

    PublicKnowledge(String sourceUrl, PublicKnowledgeService.Kind kind, String topic) {
        this.sourceUrl = sourceUrl;
        this.kind = kind;
        this.topic = topic;
    }
}
