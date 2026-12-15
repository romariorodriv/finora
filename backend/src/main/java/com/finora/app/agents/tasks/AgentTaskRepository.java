package com.finora.app.agents.tasks;

import jakarta.persistence.LockModeType;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.Repository;
import org.springframework.data.repository.query.Param;

import java.util.List;
import java.util.Optional;
import java.util.UUID;

interface AgentTaskRepository extends Repository<AgentTask, UUID> {
    long countByOwner_IdAndAgentTypeAndCreatedAtAfter(Long owner, String agent, java.time.Instant since);

    @Query("""
        select t from AgentTask t where t.owner.id = :owner and (:agent is null or t.agentType = :agent)
        and t.status in :statuses order by t.updatedAt desc, t.id desc
        """)
    List<AgentTask> browse(@Param("owner") Long owner, @Param("agent") String agent,
                           @Param("statuses") List<TaskStatus> statuses, Pageable page);
    @org.springframework.data.jpa.repository.Modifying
    @Query("update AgentTask t set t.employmentCipher=null,t.employmentExpiry=null,t.version=t.version+1 where t.employmentExpiry<=:now")
    int purgePrivateData(@Param("now") java.time.Instant now);

    @Query("select t from AgentTask t where t.owner.id=:owner and t.employmentExpiry>:now order by t.employmentExpiry desc")
    List<AgentTask> savedData(@Param("owner") Long owner, @Param("now") java.time.Instant now);

    AgentTask save(AgentTask task);
    Optional<AgentTask> findByIdAndOwner_Id(UUID id, Long userId);
    boolean existsByIdAndOwner_Id(UUID id, Long userId);
    List<AgentTask> findByOwner_IdOrderByCreatedAtDescIdDesc(Long userId, Pageable page);
    Optional<AgentTask> findByOwner_IdAndAgentTypeAndIdempotencyKey(Long userId, String agentType, String key);
    List<AgentTask> findByOwner_IdAndAvailableAtIsNotNullAndStatusIn(Long userId, List<TaskStatus> statuses);

    @Query("select task.owner.id from AgentTask task where task.id = :id")
    Long ownerId(@Param("id") UUID id);

    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select task from AgentTask task where task.id = :id")
    Optional<AgentTask> lockForWorker(@Param("id") UUID id);

    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select task from AgentTask task where task.id = :id and task.owner.id = :userId")
    Optional<AgentTask> lockOwned(@Param("id") UUID id, @Param("userId") Long userId);
}
