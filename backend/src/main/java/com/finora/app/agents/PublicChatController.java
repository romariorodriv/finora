package com.finora.app.agents;

import jakarta.servlet.http.HttpServletRequest;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.*;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;
import org.springframework.http.client.JdkClientHttpRequestFactory;
import java.net.http.HttpClient;
import java.time.*;
import java.util.*;

@RestController
@RequestMapping("/api/v1/public/chat")
public class PublicChatController {
  private final RestClient client;
  private final String url, key;
  private final int dailyLimit, globalLimit;
  private LocalDate day = LocalDate.now(ZoneOffset.UTC);
  private final Map<String,Integer> counts = new HashMap<>();
  private int total;
  public PublicChatController(RestClient.Builder builder,
      @Value("${SARELA_AGENT_URL:}") String url,
      @Value("${SARELA_AGENT_INTERNAL_KEY:}") String key,
      @Value("${SARELA_CHAT_DAILY_LIMIT:30}") int dailyLimit,
      @Value("${SARELA_CHAT_GLOBAL_LIMIT:1000}") int globalLimit) {
    this.url=url; this.key=key; this.dailyLimit=dailyLimit; this.globalLimit=globalLimit;
    var factory=new JdkClientHttpRequestFactory(HttpClient.newBuilder()
        .version(HttpClient.Version.HTTP_1_1).connectTimeout(Duration.ofSeconds(5)).build());
    factory.setReadTimeout(Duration.ofSeconds(30));
    this.client=builder.requestFactory(factory).build();
  }
  public record Message(@Pattern(regexp="user|assistant") @NotNull String role,
      @NotBlank @Size(max=2000) String content) {}
  public record ChatRequest(@NotEmpty @Size(max=20) List<@NotNull @Valid Message> messages) {}
  private synchronized boolean reserve(String address) {
    LocalDate now=LocalDate.now(ZoneOffset.UTC);
    if (!now.equals(day)) { day=now; counts.clear(); total=0; }
    int count=counts.getOrDefault(address,0);
    if (count>=dailyLimit || total>=globalLimit) return false;
    counts.put(address,count+1); total++; return true;
  }
  @PostMapping
  public ResponseEntity<?> chat(@Valid @RequestBody ChatRequest body, HttpServletRequest request) {
    if (!"user".equals(body.messages().get(body.messages().size()-1).role()))
      return ResponseEntity.badRequest().build();
    if (url.isBlank() || key.isBlank())
      return ResponseEntity.status(503).body(Map.of("message","Chat temporalmente no disponible."));
    if (!reserve(request.getRemoteAddr()))
      return ResponseEntity.status(429).body(Map.of("message","Límite temporal alcanzado. Vuelve mañana."));
    try {
      String answer=client.post().uri(url+"/internal/v1/public/chat")
          .header("X-Sarela-Agent-Key",key).contentType(MediaType.APPLICATION_JSON)
          .body(body).retrieve().body(String.class);
      return ResponseEntity.ok().contentType(MediaType.APPLICATION_JSON).body(answer);
    } catch (RestClientException ex) {
      return ResponseEntity.status(503).body(Map.of("message","Chat temporalmente no disponible."));
    }
  }
}
