/* First-page guest chatbot. Uses the public endpoint at /wellness/assistant/. */

(function () {
    "use strict";

    const form = document.getElementById("chatForm");
    const log = document.getElementById("chatLog");
    const input = document.getElementById("chatInput");
    const sendBtn = document.getElementById("chatSend");
    const chips = document.querySelectorAll("[data-chat-prompt]");

    if (!form || !log || !input || !sendBtn) return;

    let busy = false;

    function scrollToBottom() {
        log.scrollTop = log.scrollHeight;
    }

    function setBusy(state) {
        busy = state;
        input.disabled = state;
        sendBtn.disabled = state;
        chips.forEach(function (chip) {
            chip.disabled = state;
        });
    }

    function addMessage(text, role) {
        const row = document.createElement("div");
        row.className = "lp-msg" + (role === "user" ? " lp-msg-user" : "");

        if (role === "assistant") {
            const avatar = document.createElement("span");
            avatar.className = "lp-msg-avatar";
            avatar.setAttribute("aria-hidden", "true");
            const icon = document.createElement("i");
            icon.setAttribute("data-lucide", "sparkles");
            avatar.appendChild(icon);
            row.appendChild(avatar);
        }

        const bubble = document.createElement("div");
        bubble.className = "lp-msg-bubble";
        bubble.textContent = text;
        row.appendChild(bubble);
        log.appendChild(row);

        if (role === "assistant" && window.lucide) {
            lucide.createIcons();
        }
        scrollToBottom();
        return bubble;
    }

    function renderSources(bubble, sources) {
        if (!bubble || !Array.isArray(sources) || !sources.length) return;

        const box = document.createElement("div");
        box.className = "lp-msg-sources";

        const label = document.createElement("span");
        label.className = "lp-msg-sources-label";
        label.textContent = "Sources";
        box.appendChild(label);

        sources.forEach(function (source) {
            if (!source || !source.name) return;
            const item = document.createElement(source.url ? "a" : "span");
            item.className = "lp-msg-source";

            if (source.url && /^https?:\/\//i.test(source.url)) {
                item.href = source.url;
                item.target = "_blank";
                item.rel = "noopener noreferrer";
            }

            const name = document.createElement("span");
            name.textContent = source.org ? source.name + " · " + source.org : source.name;
            item.appendChild(name);

            if (item.tagName === "A") {
                const icon = document.createElement("i");
                icon.setAttribute("data-lucide", "external-link");
                item.appendChild(icon);
            }
            box.appendChild(item);
        });

        if (box.querySelectorAll(".lp-msg-source").length) {
            bubble.appendChild(box);
            if (window.lucide) lucide.createIcons();
        }
        scrollToBottom();
    }

    function showTyping() {
        const bubble = addMessage("", "assistant");
        bubble.innerHTML = '<span class="lp-typing" role="status" aria-label="MamaMate is typing"><span></span><span></span><span></span></span>';
        return bubble;
    }

    async function ask(question) {
        if (busy) return;

        addMessage(question, "user");
        input.value = "";
        setBusy(true);
        const bubble = showTyping();

        try {
            const tokenInput = form.querySelector('input[name="csrfmiddlewaretoken"]');
            const response = await fetch(form.action, {
                method: "POST",
                credentials: "same-origin",
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRFToken": tokenInput ? tokenInput.value : "",
                },
                body: JSON.stringify({ message: question }),
            });

            const data = await response.json().catch(function () { return {}; });

            if (!response.ok) {
                throw new Error(data.error || "Request failed");
            }

            bubble.textContent = data.reply || "I could not prepare an answer. Please ask your care team.";
            renderSources(bubble, data.sources);
        } catch (error) {
            bubble.textContent = "I could not connect just now. Please try again, or ask your doctor or midwife for personal advice.";
        } finally {
            setBusy(false);
            scrollToBottom();
            input.focus();
        }
    }

    form.addEventListener("submit", function (event) {
        event.preventDefault();
        const question = input.value.trim();
        if (!question || busy) return;
        ask(question);
    });

    chips.forEach(function (chip) {
        chip.addEventListener("click", function () {
            if (busy) return;
            ask(chip.dataset.chatPrompt);
        });
    });

    scrollToBottom();
})();
