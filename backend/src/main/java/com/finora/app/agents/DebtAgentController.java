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
@RequestMapping({"/api/v1/agents/debt", "/api/agents/debt"})
public class DebtAgentController {
  private final String url, key;
  private final RestClient client;
  public DebtAgentController(@Value("${SARELA_AGENT_URL:}") String url,
      @Value("${SARELA_AGENT_INTERNAL_KEY:}") String key) {
    this.url=url; this.key=key;
    var factory=new SimpleClientHttpRequestFactory();
    factory.setConnectTimeout(5000); factory.setReadTimeout(150000);
    this.client=RestClient.builder().requestFactory(factory).build();
  }
  public record DebtItem(@NotBlank @Size(max=80) String label,
      @NotNull @DecimalMin(value="0",inclusive=false) @DecimalMax("10000000") java.math.BigDecimal balance,
      @DecimalMin("0") @DecimalMax("10000000") java.math.BigDecimal payment) {}
  public record Objective(@NotNull @Size(min=1,max=60) java.util.List<@NotNull @Valid DebtItem> debts,
      @DecimalMin("0") @DecimalMax("10000000") java.math.BigDecimal income,
      @DecimalMin("0") @DecimalMax("10000000") java.math.BigDecimal expenses) {}
  @PostMapping("/jobs")
  public ResponseEntity<?> start(Authentication auth,@Valid @RequestBody Objective body) {return proxy(auth,"/jobs",HttpMethod.POST,body);}
  @GetMapping("/jobs/{id}")
  public ResponseEntity<?> status(Authentication auth,@PathVariable String id) {
    if(!id.matches("[A-Za-z0-9_-]{32}")) return ResponseEntity.notFound().build();
    return proxy(auth,"/jobs/"+id,HttpMethod.GET,null);
  }
  private ResponseEntity<?> proxy(Authentication auth,String suffix,HttpMethod method,Object body) {
    if(auth==null || !auth.isAuthenticated()) return ResponseEntity.status(401).build();
    if(url.isBlank() || key.isBlank()) return ResponseEntity.status(503).build();
    try {
      var request=client.method(method).uri(url+"/internal/v1/debt"+suffix)
        .header("X-Sarela-Agent-Key",key).header("X-Sarela-Owner",auth.getName());
      if(body!=null) request.contentType(MediaType.APPLICATION_JSON).body(body);
      String result=request.retrieve().body(String.class);
      return ResponseEntity.ok().cacheControl(CacheControl.noStore()).contentType(MediaType.APPLICATION_JSON).body(result);
    } catch(RestClientResponseException ex) {
      int status=ex.getStatusCode().value();
      return ResponseEntity.status(status==404||status==400||status==429?status:502).build();
    } catch(RestClientException ex) { return ResponseEntity.status(502).build(); }
  }
}
