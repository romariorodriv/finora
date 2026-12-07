package com.finora.app.agents;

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
  public CreditAgentController(@Value("${SARELA_AGENT_URL:}") String url,
      @Value("${SARELA_AGENT_INTERNAL_KEY:}") String key, CreditPilotRepository pilot, com.fasterxml.jackson.databind.ObjectMapper mapper) {
    this.pilot=pilot; this.mapper=mapper;
    this.url=url; this.key=key;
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

  public record Profile(@NotNull @DecimalMin("0.01") @DecimalMax("1000000") java.math.BigDecimal income,
      @NotNull @DecimalMin("0") @DecimalMax("1000000") java.math.BigDecimal expenses,
      @NotNull @DecimalMin("0") @DecimalMax("1000000") java.math.BigDecimal debts,
      @NotNull @Pattern(regexp="DEPENDENT|INDEPENDENT|OTHER") String employment,
      @Min(0) @Max(720) @com.fasterxml.jackson.annotation.JsonProperty("tenure_months") Integer tenureMonths,
      @NotNull @Pattern(regexp="YES|NO|UNKNOWN") @com.fasterxml.jackson.annotation.JsonProperty("late_payments") String latePayments) {}
  public record Finish(@NotNull @DecimalMin("0.01") @DecimalMax("1000000") java.math.BigDecimal amount,
      @AssertTrue boolean consent, @Min(1) @Max(120) @com.fasterxml.jackson.annotation.JsonProperty("term_months") Integer termMonths, @Valid Profile profile) {}
  @PostMapping("/jobs")
  public ResponseEntity<?> start(Authentication auth) { return job(auth, "", HttpMethod.POST, null); }
  @GetMapping("/jobs/{id}")
  public ResponseEntity<?> status(Authentication auth,@PathVariable String id) {
    if(!id.matches("[A-Za-z0-9_-]{32}")) return ResponseEntity.notFound().build();
    return job(auth,"/"+id,HttpMethod.GET,null);
  }
  @PostMapping("/jobs/{id}/finish")
  public ResponseEntity<?> finish(Authentication auth,@PathVariable String id,@Valid @RequestBody Finish body) {
    if(!id.matches("[A-Za-z0-9_-]{32}")) return ResponseEntity.notFound().build();
    return job(auth,"/"+id+"/finish",HttpMethod.POST,body);
  }
  private ResponseEntity<?> job(Authentication auth,String suffix,HttpMethod method,Object body) {
    if(auth==null || !auth.isAuthenticated()) return ResponseEntity.status(401).build();
    if(url.isBlank() || key.isBlank()) return ResponseEntity.status(503).build();
    try {
      var request=client.method(method).uri(url+"/internal/v1/credit/jobs"+suffix)
        .header("X-Sarela-Agent-Key",key).header("X-Sarela-Owner",auth.getName());
      if(body!=null) request.contentType(MediaType.APPLICATION_JSON).body(body);
      String result=request.retrieve().body(String.class);
      if(body instanceof Finish f && f.profile()!=null){
        try {
          var json=mapper.readTree(result);
          if("COMPLETED".equals(json.path("state").asText())){
            String jobId=json.path("id").asText();
            Long userId=(Long)auth.getPrincipal();
            var row=pilot.findByUserIdAndJobId(userId,jobId).orElseGet(CreditPilotRecord::new);
            row.userId=userId;row.jobId=jobId;row.profileJson=mapper.writeValueAsString(f.profile());
            row.resultJson=result;pilot.save(row);
          }
        } catch(com.fasterxml.jackson.core.JsonProcessingException ex){
          return ResponseEntity.status(502).build();
        }
      }
      return ResponseEntity.ok().cacheControl(CacheControl.noStore()).contentType(MediaType.APPLICATION_JSON).body(result);
    } catch(RestClientResponseException ex) {
      int status=ex.getStatusCode().value();
      return ResponseEntity.status(status==404||status==400||status==429?status:502).build();
    } catch(RestClientException ex) { return ResponseEntity.status(502).build(); }
  }
}
