package com.finora.app.shared.error;

import jakarta.servlet.http.HttpServletRequest;
import org.springframework.http.*;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.web.bind.annotation.*;
import java.time.Instant;
import java.util.Map;

@RestControllerAdvice
public class GlobalExceptionHandler {
  private static final org.slf4j.Logger log=org.slf4j.LoggerFactory.getLogger(GlobalExceptionHandler.class);
  @ExceptionHandler(ApiException.class)
  ResponseEntity<?> api(ApiException e, HttpServletRequest r) {
    var response = ResponseEntity.status(e.status);
    if (e.retryAfter > 0) response.header(HttpHeaders.RETRY_AFTER, Integer.toString(e.retryAfter));
    return response.body(body(e.status, e.code, e.getMessage(), r));
  }

  @ExceptionHandler(MethodArgumentNotValidException.class)
  ResponseEntity<?> validation(MethodArgumentNotValidException e, HttpServletRequest r) {
    String message = e.getBindingResult().getFieldErrors().stream().findFirst()
        .map(x -> x.getField() + ": " + x.getDefaultMessage())
        .orElse("Datos inválidos");
    return ResponseEntity.badRequest().body(body(400, "VALIDATION_ERROR", message, r));
  }

  @ExceptionHandler(org.springframework.http.converter.HttpMessageNotReadableException.class)
  ResponseEntity<?> malformedJson(Exception e, HttpServletRequest r) {
    return ResponseEntity.badRequest().body(body(400, "BAD_REQUEST", "Datos o fechas invalidos.", r));
  }

  @ExceptionHandler(IllegalArgumentException.class)
  ResponseEntity<?> illegalArgument(IllegalArgumentException e, HttpServletRequest r) {
    return ResponseEntity.badRequest().body(body(400, "BAD_REQUEST", e.getMessage(), r));
  }

  @ExceptionHandler({org.springframework.dao.DataIntegrityViolationException.class, org.springframework.orm.ObjectOptimisticLockingFailureException.class})
  ResponseEntity<?> conflict(Exception e, HttpServletRequest r) {
    return ResponseEntity.status(409).body(body(409,"DATA_CONFLICT","Los datos cambiaron o existe un registro duplicado. Recarga e intenta nuevamente.",r));
  }
  @ExceptionHandler(org.springframework.web.method.annotation.MethodArgumentTypeMismatchException.class)
  ResponseEntity<?> invalidParameter(Exception e, HttpServletRequest r) {
    return ResponseEntity.badRequest().body(body(400,"BAD_REQUEST","Parámetro o fecha inválidos.",r));
  }

  @ExceptionHandler({org.springframework.web.servlet.resource.NoResourceFoundException.class,
      org.springframework.web.servlet.NoHandlerFoundException.class})
  ResponseEntity<?> missing(Exception e, HttpServletRequest r) {
    return ResponseEntity.status(404).body(body(404, "NOT_FOUND", "Recurso no disponible.", r));
  }

  @ExceptionHandler(Exception.class)
  ResponseEntity<?> unknown(Exception e, HttpServletRequest r) {
    log.error("Unhandled exception on {} {}",r.getMethod(),r.getRequestURI(),e);
    return ResponseEntity.status(500).body(body(500, "INTERNAL_ERROR", "Ocurrió un error inesperado", r));
  }

  private Map<String, Object> body(int status, String code, String message, HttpServletRequest r) {
    return Map.of("timestamp", Instant.now(), "status", status, "code", code, "message", message, "path",
        r.getRequestURI());
  }
}
