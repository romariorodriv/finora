package com.finora.app.agents.tasks;

import org.springframework.data.domain.Pageable;
import org.springframework.data.repository.Repository;

import java.time.Instant;
import java.util.Collection;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

interface PersonalMemoryRepository extends Repository<PersonalMemory, UUID> {
    PersonalMemory save(PersonalMemory memory);
    void delete(PersonalMemory memory);
    long countByOwner_Id(Long owner);
    Optional<PersonalMemory> findByOwner_IdAndScopeAndKind(Long owner, String scope, AgentMemoryService.PreferenceKind kind);
    List<PersonalMemory> findByOwner_IdAndScopeInAndExpiresAtAfterOrderByScopeAscKindAsc(
            Long owner, Collection<String> scopes, Instant now, Pageable page);
    List<PersonalMemory> findByOwner_IdAndScopeInOrderByScopeAscKindAsc(Long owner, Collection<String> scopes, Pageable page);
}
