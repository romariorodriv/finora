package com.finora.app.agents.tasks;

public enum TaskStatus {
    CREATED, QUEUED, RUNNING, WAITING_FOR_USER, COMPLETED, FAILED, CANCELLED, EXPIRED;

    boolean allows(TaskStatus next) {
        return switch (this) {
            case CREATED, WAITING_FOR_USER -> next == QUEUED || next == CANCELLED || next == EXPIRED;
            case QUEUED -> next == RUNNING || next == CANCELLED || next == EXPIRED;
            case RUNNING -> next == WAITING_FOR_USER || next.isTerminal();
            default -> false;
        };
    }

    boolean isTerminal() {
        return this == COMPLETED || this == FAILED || this == CANCELLED || this == EXPIRED;
    }
}
