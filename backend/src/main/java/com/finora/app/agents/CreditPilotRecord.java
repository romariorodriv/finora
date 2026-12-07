package com.finora.app.agents;

import jakarta.persistence.*;
import java.time.Instant;

@Entity
@Table(name="credit_pilot_records", uniqueConstraints=@UniqueConstraint(columnNames={"user_id","job_id"}))
public class CreditPilotRecord {
  @Id @GeneratedValue(strategy=GenerationType.IDENTITY) public Long id;
  @Column(name="user_id",nullable=false) public Long userId;
  @Column(name="job_id",nullable=false,length=32) public String jobId;
  @Column(nullable=false,columnDefinition="text") public String profileJson;
  @Column(nullable=false,columnDefinition="text") public String resultJson;
  @Column(nullable=false) public Instant createdAt=Instant.now();
  public Integer rating;
  @Column(length=32) public String outcome;
  @Column(length=500) public String comment;
}
