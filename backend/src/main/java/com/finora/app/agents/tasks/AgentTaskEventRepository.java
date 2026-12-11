package com.finora.app.agents.tasks;

import org.springframework.data.domain.Pageable;
import org.springframework.data.repository.Repository;

import java.util.List;
import java.util.UUID;

interface AgentTaskEventRepository extends Repository<AgentTaskEvent, Long> {
    AgentTaskEvent save(AgentTaskEvent event);
    List<AgentTaskEvent> findByTask_IdAndTask_Owner_IdOrderByIdDesc(UUID taskId, Long userId, Pageable page);
}
