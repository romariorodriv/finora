package com.finora.app.agents;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;
class CreditFollowupControllerTest {
 @Test void reportedOfferIsNotVerified(){
  assertTrue(CreditFollowupController.message("BCP","USER_REPORTED_OFFER").contains("no la verificó"));
 }
 @Test void emailDoesNotClaimMonitoring(){
  assertTrue(CreditFollowupController.message("BCP","USER_REPORTED_WAITING_EMAIL").contains("no está leyendo tu correo"));
 }
 @Test void unverifiedChannelDoesNotClaimSubmission(){
  assertTrue(CreditFollowupController.message("BCP","NOT_VERIFIED").contains("No se han enviado"));
 }
}
