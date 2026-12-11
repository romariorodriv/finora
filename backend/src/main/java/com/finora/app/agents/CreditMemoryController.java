package com.finora.app.agents;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import java.math.BigDecimal;
import java.time.Instant;
import org.springframework.security.core.Authentication;
import org.springframework.web.bind.annotation.*;
import org.springframework.http.ResponseEntity;
import org.springframework.transaction.annotation.Transactional;
import com.finora.app.auth.UserRepository;

@RestController @RequestMapping({"/api/v1/agents/credit/memory","/api/agents/credit/memory"})
public class CreditMemoryController {
 private final CreditMemoryRepository memory;
 private final UserRepository users;
 public CreditMemoryController(CreditMemoryRepository memory,UserRepository users){this.memory=memory;this.users=users;}
 public record Input(
  @NotNull @DecimalMin("0") @DecimalMax("10000000") BigDecimal income,
  @NotNull @DecimalMin("0") @DecimalMax("10000000") BigDecimal expenses,
  @NotNull @DecimalMin("0") @DecimalMax("10000000") BigDecimal payments,
  @DecimalMin("0.01") @DecimalMax("1000000") BigDecimal amount,
  @Min(1) @Max(120) Integer termMonths,
  @Pattern(regexp="personal|vehicle|business|debt|housing|other|card") String purpose,
  @AssertTrue boolean consent){}
 @GetMapping public ResponseEntity<?> get(Authentication a){
  return ResponseEntity.ok().cacheControl(org.springframework.http.CacheControl.noStore()).body(memory.findById((Long)a.getPrincipal()).orElse(null));
 }
 @PutMapping @Transactional public ResponseEntity<?> put(Authentication a,@Valid @RequestBody Input input){
  Long id=(Long)a.getPrincipal();
  users.locked(id).orElseThrow();
  CreditMemory m=memory.findById(id).orElseGet(()->new CreditMemory(id));
  m.income=input.income();m.expenses=input.expenses();m.payments=input.payments();m.amount=input.amount();m.termMonths=input.termMonths();m.purpose=input.purpose();m.updatedAt=Instant.now();
  return ResponseEntity.ok().cacheControl(org.springframework.http.CacheControl.noStore()).body(memory.save(m));
 }
 @DeleteMapping @Transactional public ResponseEntity<Void> delete(Authentication a){
  Long id=(Long)a.getPrincipal();users.locked(id).orElseThrow();memory.deleteById(id);return ResponseEntity.noContent().build();
 }
}
