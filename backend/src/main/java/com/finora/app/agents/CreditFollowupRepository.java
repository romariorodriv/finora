package com.finora.app.agents;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.domain.Pageable;
import java.util.*;
public interface CreditFollowupRepository extends JpaRepository<CreditFollowup,UUID> {
 List<CreditFollowup> findByUserIdOrderByUpdatedAtDesc(Long userId,Pageable page);
 Optional<CreditFollowup> findByUserIdAndProvider(Long userId,String provider);
 Optional<CreditFollowup> findByIdAndUserId(UUID id,Long userId);
}
