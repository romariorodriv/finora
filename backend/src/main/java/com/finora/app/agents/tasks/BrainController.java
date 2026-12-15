package com.finora.app.agents.tasks;


import com.finora.app.auth.UserRepository;
import com.finora.app.shared.error.ApiException;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.data.domain.PageRequest;
import org.springframework.security.core.Authentication;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.web.bind.annotation.*;

import java.time.Instant;
import java.util.*;

@RestController
@RequestMapping("/api/v1/brain")
class BrainController {
    private final Conversations conversations;
    private final Turns turns;
    private final UserRepository users;
    private final BrainInterpreter interpreter;
    private final BrainActions actions;
    private final TransactionTemplate tx;

    BrainController(Conversations conversations, Turns turns, UserRepository users, BrainInterpreter interpreter,
                    BrainActions actions, TransactionTemplate tx) {
        this.conversations = conversations;
        this.turns = turns;
        this.users = users;
        this.interpreter = interpreter;
        this.actions = actions;
        this.tx = tx;
    }

    @PostMapping("/conversations")
    BrainConversation.Summary create(Authentication auth) {
        var conversation = new BrainConversation();
        conversation.owner = users.findById(AgentTaskService.owner(auth)).orElseThrow(AgentTaskService::notFound);
        conversation.title = "Nuevo chat";
        conversation.updatedAt = conversation.createdAt = Instant.now();
        return conversations.save(conversation).summary();
    }

    @GetMapping("/conversations")
    List<BrainConversation.Summary> list(Authentication auth, @RequestParam(defaultValue = "0") int page) {
        return conversations.findByOwner_IdOrderByUpdatedAtDescIdDesc(AgentTaskService.owner(auth), page(page))
                .stream().map(BrainConversation::summary).toList();
    }

    @GetMapping("/conversations/{id}/messages")
    List<BrainTurn.View> messages(Authentication auth, @PathVariable UUID id, @RequestParam(defaultValue = "0") int page) {
        owned(AgentTaskService.owner(auth), id);
        return turns.findByConversation_IdOrderByCreatedAtDescIdDesc(id, page(page))
                .stream().map(BrainTurn::view).toList();
    }

    private PageRequest page(int page) {
        if (page < 0 || page > 5000) throw new ApiException(400, "PAGE", "Página inválida.");
        return PageRequest.of(page, 20);
    }

    record Chat(@NotNull UUID conversationId, @NotNull UUID requestId,
                @NotBlank @Size(max = 500) String message, UUID taskId) {}

    @PostMapping("/chat")
    BrainTurn.View chat(Authentication auth, @Valid @RequestBody Chat input) {
        var owner = AgentTaskService.owner(auth);
        var initial = owned(owner, input.conversationId);
        var previous = replay(input);
        if (previous != null) return previous;
        if (input.message.contains("@") || input.message.matches("(?is).*\\b(?:password|dni|otp|contraseña|clave|token|cvv)\\b.*|(?s).*\\d{8,}.*"))
            throw new ApiException(400, "PRIVATE_DATA", "Omite documentos, claves y números de cuenta.");
        var history = turns.findByConversation_IdOrderByCreatedAtDescIdDesc(input.conversationId, PageRequest.of(0, 12));
        var last = history.isEmpty() ? null : history.getFirst();
        var context = actions.context(auth, history, initial, input.taskId);
        var plan = interpreter.interpret(owner, input.message, history, context);
        return tx.execute(status -> {
            users.locked(owner).orElseThrow(AgentTaskService::notFound);
            var conversation = owned(owner, input.conversationId);
            var duplicate = replay(input);
            if (duplicate != null) return duplicate;
            var current = latest(conversation.id);
            if (!Objects.equals(last == null ? null : last.id, current == null ? null : current.id))
                throw new ApiException(409, "CHAT_CHANGED", "Actualiza la conversación antes de enviar.");
            var answer = actions.run(auth, input, plan, current, context);
            conversation.remember(plan, answer);
            var turn = new BrainTurn();
            turn.conversation = conversation;
            turn.requestId = input.requestId;
            turn.selection = input.taskId;
            turn.message = input.message;
            turn.operation = answer.operation().name();
            turn.agent = answer.agent();
            turn.reply = answer.reply();
            turn.taskIds = String.join(",", answer.ids().stream().map(UUID::toString).toList());
            conversation.updatedAt = turn.createdAt = Instant.now();
            if (current == null) {
                String title = input.message.strip().replaceAll("\\s+", " ");
                conversation.title = title.substring(0, Math.min(80, title.length()));
            }
            return turns.save(turn).view();
        });
    }

    private BrainTurn latest(UUID id) {
        return turns.findByConversation_IdOrderByCreatedAtDescIdDesc(id, PageRequest.of(0, 1))
                .stream().findFirst().orElse(null);
    }

    private BrainTurn.View replay(Chat input) {
        return turns.findByConversation_IdAndRequestId(input.conversationId, input.requestId).map(turn -> {
            if (!turn.message.equals(input.message) || !Objects.equals(turn.selection, input.taskId))
                throw new ApiException(409, "CHAT_CONFLICT", "Esta solicitud ya se utilizó.");
            return turn.view();
        }).orElse(null);
    }

    private BrainConversation owned(Long owner, UUID id) {
        return conversations.findByIdAndOwner_Id(id, owner).orElseThrow(AgentTaskService::notFound);
    }
}
