package com.finora.app.agents;
import com.finora.app.auth.UserRepository;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.data.domain.PageRequest;
import org.springframework.http.*;
import org.springframework.security.core.Authentication;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import java.time.Instant;
import java.util.*;
@RestController
@RequestMapping({"/api/v1/agents/credit/followup","/api/agents/credit/followup"})
public class CreditFollowupController {
 private final CreditFollowupRepository repo;
 private final UserRepository users;
 // Only names from the reviewed local seed; no arbitrary URL, identifiers or free-text evidence.
 private static final Set<String> PROVIDERS=Set.of("BCP","Interbank","BBVA","Scotiabank","Mibanco","Caja Arequipa","Prestamype","Merite","Solventa","Wandoo");
 public CreditFollowupController(CreditFollowupRepository repo,UserRepository users){this.repo=repo;this.users=users;}
 public record Input(@NotBlank @Size(max=160) String provider,
  @NotNull @Pattern(regexp="NOT_VERIFIED|USER_REPORTED_WAITING_EMAIL|USER_REPORTED_OFFER|USER_REPORTED_NO_OFFER|USER_REPORTED_MORE_DATA") String status,
  @AssertTrue boolean consent){}
 public record View(UUID id,String provider,String status,Instant updatedAt,String message){}
 public record Channel(String provider,String status,String officialGuide,String message){}
 @GetMapping("/channels")
 public ResponseEntity<?> channels(Authentication a){
  if(owner(a)==null)return ResponseEntity.status(401).build();
  return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(List.of(
    new Channel("BCP","USER_ACTION_REQUIRED","https://www.viabcp.com/ayuda-bcp/prestamos/como-se-si-tengo-un-prestamo-pre-aprobado-en-bcp","BCP publica una guía para consultar préstamos preaprobados en Mi Espacio BCP. Completa la consulta directamente en el canal oficial. Sarela aún no puede automatizarla.")
  ));
 }
 static String message(String provider,String status){
  return switch(status){
   case "USER_REPORTED_WAITING_EMAIL" -> provider+": indicaste que responderá por correo. Sigue pendiente; Sarela no está leyendo tu correo.";
   case "USER_REPORTED_OFFER" -> provider+": indicaste que recibiste una oferta. Revisa sus condiciones en el canal oficial; Sarela aún no la verificó.";
   case "USER_REPORTED_NO_OFFER" -> provider+": indicaste que no hay oferta disponible. Esto no determina tus opciones en otras entidades.";
   case "USER_REPORTED_MORE_DATA" -> provider+": indicaste que necesita datos adicionales. Complétalos en su canal oficial, sin compartir claves ni códigos con Sarela.";
   default -> provider+": el canal de consulta automatizada aún no está validado. No se han enviado tus datos.";
  };
 }
 private View view(CreditFollowup row){return new View(row.id,row.provider,row.status,row.updatedAt,message(row.provider,row.status));}
 private Long owner(Authentication a){return a!=null&&a.isAuthenticated()&&a.getPrincipal() instanceof Long id?id:null;}
 @GetMapping public ResponseEntity<?> list(Authentication a){
  Long id=owner(a);if(id==null)return ResponseEntity.status(401).build();
  return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(repo.findByUserIdOrderByUpdatedAtDesc(id,PageRequest.of(0,50)).stream().map(this::view).toList());
 }
 @PutMapping @Transactional public ResponseEntity<?> save(Authentication a,@Valid @RequestBody Input input){
  Long id=owner(a);if(id==null)return ResponseEntity.status(401).build();
  if(!PROVIDERS.contains(input.provider()))return ResponseEntity.badRequest().build();
  users.locked(id).orElseThrow();
  CreditFollowup row=repo.findByUserIdAndProvider(id,input.provider()).orElseGet(CreditFollowup::new);
  if(row.id==null)row.id=UUID.randomUUID();
  row.userId=id;row.provider=input.provider();row.status=input.status();row.updatedAt=Instant.now();
  return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(view(repo.save(row)));
 }
 @DeleteMapping("/{id}") @Transactional public ResponseEntity<?> delete(Authentication a,@PathVariable UUID id){
  Long user=owner(a);if(user==null)return ResponseEntity.status(401).build();
  users.locked(user).orElseThrow();
  var row=repo.findByIdAndUserId(id,user);if(row.isEmpty())return ResponseEntity.notFound().build();
  repo.delete(row.get());return ResponseEntity.noContent().build();
 }
}
