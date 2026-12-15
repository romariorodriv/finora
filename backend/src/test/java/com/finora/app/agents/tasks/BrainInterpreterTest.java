package com.finora.app.agents.tasks;

import com.finora.app.shared.error.ApiException;
import com.sun.net.httpserver.HttpServer;
import java.net.InetSocketAddress;
import java.util.List;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class BrainInterpreterTest {
    @Test
    void preservesTransportFailuresAndRetryHint() throws Exception {
        var server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        try {
            server.start();
            var client = new BrainInterpreter("http://127.0.0.1:" + server.getAddress().getPort(), "test");
            for (int status : new int[]{429, 502, 504, 500}) {
                server.createContext("/", exchange -> {
                    exchange.getRequestBody().readAllBytes();
                    exchange.getResponseHeaders().set("Retry-After", "17");
                    exchange.sendResponseHeaders(status, -1);
                    exchange.close();
                });
                var failure = assertThrows(ApiException.class, () -> client.interpret(1L, "test", List.of(), null));
                assertEquals(status, failure.status);
                if (status == 429) assertEquals(17, failure.retryAfter);
                server.removeContext("/");
            }
        } finally {
            server.stop(0);
        }
    }
}
