package com.finora.app.agents.tasks;

import org.springframework.data.domain.Pageable;
import org.springframework.data.repository.Repository;

import java.util.List;
import java.util.Optional;
import java.util.UUID;

interface AgentTaskRunRepository extends Repository<AgentTaskRun, UUID> {
    AgentTaskRun save(AgentTaskRun run);
    Optional<AgentTaskRun> findFirstByTask_IdAndTask_Owner_IdOrderByAttemptDesc(UUID taskId, Long userId);
    List<AgentTaskRun> findByTask_IdAndTask_Owner_IdOrderByAttemptDesc(UUID taskId, Long userId, Pageable page);
    Optional<AgentTaskRun> findFirstByTask_IdOrderByAttemptDesc(UUID taskId);
    List<AgentTaskRun> findByTask_IdOrderByAttempt(UUID taskId);
    Optional<AgentTaskRun> findByIdAndTask_IdAndWorkerId(UUID id, UUID taskId, UUID workerId);
}
