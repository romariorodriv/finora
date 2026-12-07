package com.finora.app.agents;
import org.springframework.data.jpa.repository.JpaRepository;
import java.util.*;
import org.springframework.data.domain.Pageable;
public interface CreditPilotRepository extends JpaRepository<CreditPilotRecord,Long> {
  Optional<CreditPilotRecord> findByUserIdAndJobId(Long userId,String jobId);
  List<CreditPilotRecord> findByUserIdOrderByCreatedAtDesc(Long userId, Pageable pageable);
}
