package com.finora.app.agents;

import com.finora.app.agents.tasks.DurableTaskQueue;
import com.finora.app.agents.tasks.AgentTaskService;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.*;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import java.util.Map;
import org.springframework.security.core.Authentication;
import org.springframework.web.client.RestClientResponseException;

@RestController
@RequestMapping({"/api/v1/agents/credit", "/api/agents/credit"})
public class CreditAgentController {
  private final String url, key;
  private final RestClient client;
  private final CreditPilotRepository pilot;
  private final com.fasterxml.jackson.databind.ObjectMapper mapper;
  private final com.finora.app.auth.UserRepository users;
  private final DurableTaskQueue queue;
  public CreditAgentController(@Value("${SARELA_AGENT_URL:}") String url,
      @Value("${SARELA_AGENT_INTERNAL_KEY:}") String key, CreditPilotRepository pilot, com.fasterxml.jackson.databind.ObjectMapper mapper, com.finora.app.auth.UserRepository users,
      DurableTaskQueue queue) {
    this.pilot=pilot;this.mapper=mapper;this.users=users;
    this.url=url; this.key=key;
    this.queue=queue;
    var factory=new SimpleClientHttpRequestFactory();
    factory.setConnectTimeout(5000); factory.setReadTimeout(150000);
    this.client=RestClient.builder().requestFactory(factory).build();
  }
  public record Request(@Size(min=2,max=120) String name,
      @Pattern(regexp="[0-9]{8}") String dni, @AssertTrue boolean consent) {}
  @PostMapping("/search")
  public ResponseEntity<?> search(@Valid @RequestBody Request request) {
    if(url.isBlank() || key.isBlank()) return ResponseEntity.status(503).body(Map.of("message","Agente no habilitado"));
    try {
      String result=client.post().uri(url+"/internal/v1/credit/search").header("X-Sarela-Agent-Key",key)
        .contentType(MediaType.APPLICATION_JSON).body(request).retrieve().body(String.class);
      return ResponseEntity.ok().cacheControl(CacheControl.noStore()).contentType(MediaType.APPLICATION_JSON).body(result);
    } catch(RestClientException ex) {
      return ResponseEntity.status(502).body(Map.of("message","No se pudo completar la consulta"));
    }
  }

  public record Finish(@NotNull @DecimalMin("0.01") @DecimalMax("1000000") java.math.BigDecimal amount,
      @AssertTrue boolean consent, @Min(1) @Max(120) @com.fasterxml.jackson.annotation.JsonProperty("term_months") Integer termMonths) {}
  public record Objective(@DecimalMin("0.01") @DecimalMax("1000000") java.math.BigDecimal amount,
      @Min(1) @Max(120) @com.fasterxml.jackson.annotation.JsonProperty("term_months") Integer termMonths,
      @Pattern(regexp="personal|vehicle|business|debt|housing|other|card") String purpose,
      @com.fasterxml.jackson.annotation.JsonProperty("research_only") boolean researchOnly,
      @com.fasterxml.jackson.annotation.JsonProperty("previous_task_id") @Size(max=36) String previousTaskId) {}
  @PostMapping("/jobs")
  public ResponseEntity<?> start(Authentication auth, @Valid @RequestBody(required=false) Objective objective,
      @RequestHeader(value="Idempotency-Key", required=false) String requestKey) {
    var payload = mapper.createObjectNode().put("research_only", objective != null && objective.researchOnly());
    if (objective != null) {
      if (objective.amount() != null) payload.put("amount", objective.amount());
      if (objective.termMonths() != null) payload.put("term_months", objective.termMonths());
      if (objective.purpose() != null) payload.put("purpose", objective.purpose());
    }
    var parent = objective == null || objective.previousTaskId() == null ? null :
            AgentTaskService.taskReference(objective.previousTaskId());
    return view(queue.enqueue(auth, "credit", payload, requestKey, parent));
  }
  @GetMapping("/jobs/{id}")
  public ResponseEntity<?> status(Authentication auth,@PathVariable String id) {
    return view(queue.get(auth, "credit", id));
  }
  @DeleteMapping("/jobs/{id}")
  public ResponseEntity<?> cancel(Authentication auth,@PathVariable String id) {
    return view(queue.cancel(auth, "credit", id));
  }
  @PostMapping("/jobs/{id}/finish")
  public ResponseEntity<?> finish(Authentication auth,@PathVariable String id,@Valid @RequestBody Finish body) {
    var job = queue.get(auth, "credit", id);
    if (!"WAITING_DATA".equals(job.state())) return ResponseEntity.badRequest().build();
    var response = proxy(auth, "/summary", HttpMethod.POST, new JobRequest(job, body));
    if (!response.getStatusCode().is2xxSuccessful()) return response;
    try {
      return view(queue.confirmSummary(auth, id, mapper.readTree((String) response.getBody())));
    } catch (com.fasterxml.jackson.core.JsonProcessingException ex) {
      return ResponseEntity.status(502).build();
    }
  }
  public record ChatRequest(@NotBlank @Size(max=500) String message, Map<String,Object> objective) {}
  @PostMapping("/chat")
  public ResponseEntity<?> chat(Authentication auth,@Valid @RequestBody ChatRequest body) { return proxy(auth,"/chat",HttpMethod.POST,body); }
  public record Followup(@NotBlank @Size(max=500) String message) {}
  @PostMapping("/jobs/{id}/ask")
  public ResponseEntity<?> ask(Authentication auth,@PathVariable String id,@Valid @RequestBody Followup body) {
    return artifact(auth, id, "/ask", body);
  }
  public record Profile(@NotNull @DecimalMin("0.01") @DecimalMax("1000000") java.math.BigDecimal income,
      @NotNull @DecimalMin("0") @DecimalMax("1000000") java.math.BigDecimal expenses,
      @NotNull @DecimalMin("0") @DecimalMax("1000000") java.math.BigDecimal debts,
      @NotNull @Pattern(regexp="DEPENDENT|INDEPENDENT|OTHER") String employment,
      @Min(0) @Max(720) @com.fasterxml.jackson.annotation.JsonProperty("tenure_months") Integer tenureMonths,
      @NotNull @Pattern(regexp="YES|NO|UNKNOWN") @com.fasterxml.jackson.annotation.JsonProperty("late_payments") String latePayments) {}
  public record Snapshot(@NotNull @Valid Profile profile,
      @NotNull @DecimalMin("0.01") @DecimalMax("1000000") java.math.BigDecimal amount,
      @NotNull @Min(1) @Max(120) @com.fasterxml.jackson.annotation.JsonProperty("term_months") Integer termMonths,
      @AssertTrue boolean consent) {}
  @PostMapping("/jobs/{id}/snapshot")
  @org.springframework.transaction.annotation.Transactional
  public ResponseEntity<?> snapshot(Authentication auth,@PathVariable String id,@Valid @RequestBody Snapshot body){
    var response=artifact(auth,id,"/snapshot",body);
    if(!response.getStatusCode().is2xxSuccessful()) return response;
    try {
      String result=(String)response.getBody();
      if(!"COMPLETED".equals(mapper.readTree(result).path("state").asText())) return ResponseEntity.status(502).build();
      Long userId=(Long)auth.getPrincipal();
      users.locked(userId).orElseThrow();
      var row=pilot.findByUserIdAndJobId(userId,id).orElseGet(CreditPilotRecord::new);
      row.userId=userId;row.jobId=id;row.profileJson=mapper.writeValueAsString(body.profile());
      row.resultJson=result;pilot.save(row);
      return response;
    } catch(com.fasterxml.jackson.core.JsonProcessingException ex){return ResponseEntity.status(502).build();}
  }
  @GetMapping("/jobs/{id}/application-plan")
  public ResponseEntity<?> applicationPlan(Authentication auth,@PathVariable String id){
    return artifact(auth, id, "/application-plan", null);
  }
  @PostMapping("/jobs/{id}/application-execute")
  public ResponseEntity<?> applicationExecute(Authentication auth,@PathVariable String id){
    var job = queue.get(auth, "credit", id);
    if (!"COMPLETED".equals(job.state())) return ResponseEntity.notFound().build();
    return view(Map.of("job_id", id, "status", "EXECUTION_DISABLED", "available_connectors", 0,
            "submitted_count", 0, "message", "No hay ejecución bancaria habilitada en esta versión."));
  }
  private record JobRequest(DurableTaskQueue.Job job, Object input) {}
  private ResponseEntity<?> artifact(Authentication auth, String id, String action, Object body) {
    var job = queue.get(auth, "credit", id);
    if (!"COMPLETED".equals(job.state())) return ResponseEntity.notFound().build();
    return proxy(auth, action, HttpMethod.POST, new JobRequest(job, body));
  }
  private static ResponseEntity<?> view(Object value) {
    return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(value);
  }
  private ResponseEntity<?> proxy(Authentication auth,String suffix,HttpMethod method,Object body) {
    if(auth==null || !auth.isAuthenticated()) return ResponseEntity.status(401).build();
    if(url.isBlank() || key.isBlank()) return ResponseEntity.status(503).build();
    try {
      var request=client.method(method).uri(url+"/internal/v1/credit"+suffix)
        .header("X-Sarela-Agent-Key",key).header("X-Sarela-Owner",auth.getName());
      if(body!=null) request.contentType(MediaType.APPLICATION_JSON).body(body);
      String result=request.retrieve().body(String.class);
      return ResponseEntity.ok().cacheControl(CacheControl.noStore()).contentType(MediaType.APPLICATION_JSON).body(result);
    } catch(RestClientResponseException ex) {
      int status=ex.getStatusCode().value();
      if (status == 429) {
        String retry = ex.getResponseHeaders() == null ? null : ex.getResponseHeaders().getFirst("Retry-After");
        return ResponseEntity.status(429).header("Retry-After", retry == null ? "60" : retry).build();
      }
      return ResponseEntity.status(status==404||status==400||status==504?status:502).build();
    } catch(RestClientException ex) { return ResponseEntity.status(502).build(); }
  }
}
