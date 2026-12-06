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
  @PostMapping("/analyze")
  public ResponseEntity<?> analyze(Authentication auth,@RequestBody Map<String,Object> body) {
    if(auth==null || !auth.isAuthenticated() || "anonymousUser".equals(auth.getName())) return ResponseEntity.status(401).build();
    if(url.isBlank() || key.isBlank()) return ResponseEntity.status(503).build();
    try {
      String result=client.post().uri(url+"/internal/v1/debt/analyze")
        .header("X-Sarela-Agent-Key",key).header("X-Sarela-Owner",auth.getName())
        .contentType(MediaType.APPLICATION_JSON).body(body).retrieve().body(String.class);
      return ResponseEntity.ok().cacheControl(CacheControl.noStore()).contentType(MediaType.APPLICATION_JSON).body(result);
    } catch(RestClientResponseException ex) {
      return ResponseEntity.status(ex.getStatusCode().value()==422?400:502).build();
    } catch(RestClientException ex) { return ResponseEntity.status(502).build(); }
  }
}
