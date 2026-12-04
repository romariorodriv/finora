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

@RestController
@RequestMapping({"/api/v1/agents/credit", "/api/agents/credit"})
public class CreditAgentController {
  private final String url, key;
  private final RestClient client;
  public CreditAgentController(@Value("${SARELA_AGENT_URL:}") String url,
      @Value("${SARELA_AGENT_INTERNAL_KEY:}") String key) {
    this.url=url; this.key=key;
    var factory=new SimpleClientHttpRequestFactory();
    factory.setConnectTimeout(5000); factory.setReadTimeout(30000);
    this.client=RestClient.builder().requestFactory(factory).build();
  }
  public record Request(@NotBlank @Size(min=2,max=120) String name,
      @NotNull @Pattern(regexp="[0-9]{8}") String dni, @AssertTrue boolean consent) {}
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
}
