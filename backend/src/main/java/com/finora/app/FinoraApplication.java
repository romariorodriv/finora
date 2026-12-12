package com.finora.app;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;

@SpringBootApplication(exclude = org.springframework.boot.autoconfigure.security.servlet.UserDetailsServiceAutoConfiguration.class)
public class FinoraApplication {
  public static void main(String[] args) { SpringApplication.run(FinoraApplication.class, args); }
}
