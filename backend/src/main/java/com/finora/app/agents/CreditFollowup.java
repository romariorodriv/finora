package com.finora.app.agents;
import jakarta.persistence.*;
import java.time.Instant;
import java.util.UUID;
@Entity
@Table(name="credit_followup",uniqueConstraints=@UniqueConstraint(columnNames={"user_id","provider"}))
public class CreditFollowup {
 @Id public UUID id;
 @Column(name="user_id",nullable=false) public Long userId;
 @Column(nullable=false,length=160) public String provider;
 @Column(nullable=false,length=40) public String status;
 @Column(nullable=false) public Instant updatedAt;
}
