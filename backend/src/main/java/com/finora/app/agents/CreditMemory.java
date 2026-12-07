package com.finora.app.agents;
import jakarta.persistence.*;
import java.math.BigDecimal;
import java.time.Instant;
@Entity @Table(name="credit_memory")
public class CreditMemory {
 @Id @Column(name="user_id") public Long userId;
 @Column(precision=16,scale=2) public BigDecimal income;
 @Column(precision=16,scale=2) public BigDecimal expenses;
 @Column(precision=16,scale=2) public BigDecimal payments;
 @Column(precision=16,scale=2) public BigDecimal amount;
 @Column(name="term_months") public Integer termMonths;
 @Column(length=20) public String purpose;
 @Column(name="updated_at",nullable=false) public Instant updatedAt;
 protected CreditMemory(){}
 CreditMemory(Long userId){this.userId=userId;}
}
