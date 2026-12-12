package com.finora.app.agents.tasks;

import org.springframework.data.domain.Pageable;
import org.springframework.data.repository.Repository;

import java.time.Instant;
import java.util.Collection;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

interface PublicKnowledgeRepository extends Repository<PublicKnowledge, UUID> {
    PublicKnowledge save(PublicKnowledge knowledge);
    Optional<PublicKnowledge> findBySourceUrlAndKind(String sourceUrl, PublicKnowledgeService.Kind kind);
    List<PublicKnowledge> findBySourceUrlOrderByKind(String sourceUrl);
    List<PublicKnowledge> findByTopicInAndKindAndExpiresAtAfterOrderByVerifiedAtDescIdAsc(
            Collection<String> topics, PublicKnowledgeService.Kind kind, Instant now, Pageable page);
    List<PublicKnowledge> findByTopicInAndKindAndExpiresAtBetweenOrderByVerifiedAtDescIdAsc(
            Collection<String> topics, PublicKnowledgeService.Kind kind, Instant from, Instant to, Pageable page);
}
