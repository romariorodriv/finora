package com.finora.app.agents;

import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.Authentication;
import org.springframework.web.bind.annotation.*;
import org.springframework.data.domain.PageRequest;
import org.springframework.transaction.annotation.Transactional;
import java.util.*;

@RestController
@RequestMapping({"/api/v1/agents/credit/pilot","/api/agents/credit/pilot"})
public class CreditPilotController {
  private final CreditPilotRepository repo;
  public CreditPilotController(CreditPilotRepository repo){this.repo=repo;}
  public record Feedback(@NotNull @Min(1) @Max(5) Integer rating,
      @NotNull @Pattern(regexp="NOT_CONTACTED|CONTACTED|OFFER_RECEIVED|NO_OFFER|FUNDED") String outcome,
      @Size(max=500) String comment){}
  @GetMapping("/history")
  public ResponseEntity<?> history(Authentication auth){
    return ResponseEntity.ok().cacheControl(org.springframework.http.CacheControl.noStore())
      .body(repo.findByUserIdOrderByCreatedAtDesc((Long)auth.getPrincipal(),PageRequest.of(0,20)));
  }
  @PostMapping("/history/{jobId}/feedback")
  @Transactional
  public ResponseEntity<?> feedback(Authentication auth,@PathVariable String jobId,@Valid @RequestBody Feedback body){
    var record=repo.findByUserIdAndJobId((Long)auth.getPrincipal(),jobId);
    if(record.isEmpty()) return ResponseEntity.notFound().build();
    var row=record.get();row.rating=body.rating();row.outcome=body.outcome();row.comment=body.comment();
    repo.save(row);
    return ResponseEntity.noContent().build();
  }
  @DeleteMapping("/history/{jobId}")
  @Transactional
  public ResponseEntity<?> delete(Authentication auth,@PathVariable String jobId){
    var row=repo.findByUserIdAndJobId((Long)auth.getPrincipal(),jobId);
    if(row.isEmpty()) return ResponseEntity.notFound().build();
    repo.delete(row.get());return ResponseEntity.noContent().build();
  }
}
