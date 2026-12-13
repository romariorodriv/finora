package com.finora.app.agents.tasks;

import jakarta.persistence.*;
import org.hibernate.annotations.OnDelete;
import org.hibernate.annotations.OnDeleteAction;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.repository.Repository;
import java.time.Instant;
import java.util.*;

@Entity
@Table(name="credit_consents")
class CreditConsent {
    @Id @GeneratedValue(strategy=GenerationType.UUID) UUID id;
    @OneToOne(optional=false) @OnDelete(action=OnDeleteAction.CASCADE)
    @JoinColumn(name="source_id", unique=true) AgentTask source;
    @Version long revision;
    String scope;
    UUID execution;
    Instant createdAt, authorizedAt, expiresAt, revokedAt, intentAt, resolvedAt;
    String outcome, evidence;

    String state(Instant now) {
        if (outcome != null) return outcome;
        if (intentAt != null) return "SUBMISSION_UNCONFIRMED";
        if (revokedAt != null) return "CANCELLED";
        if (!expiresAt.isAfter(now)) return "EXPIRED";
        if (execution != null) return "QUEUED";
        return authorizedAt == null ? "WAITING_FOR_CONSENT" : "AUTHORIZED";
    }
}

interface Consents extends Repository<CreditConsent, UUID> {
    long countBySource_Owner_IdAndAuthorizedAtAfter(Long owner, Instant since);
    CreditConsent saveAndFlush(CreditConsent consent);
    Optional<CreditConsent> findBySource_Id(UUID source);
    List<CreditConsent> findTop50BySource_Owner_IdOrderByCreatedAtDesc(Long owner);
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    Optional<CreditConsent> findByIdAndSource_Owner_Id(UUID id, Long owner);
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    Optional<CreditConsent> findByExecution(UUID execution);
}
