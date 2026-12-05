const authPanel = document.getElementById("auth-panel");
const chatPanel = document.getElementById("chat-panel");
const loginForm = document.getElementById("login-form");
const registerForm = document.getElementById("register-form");
const authMessage = document.getElementById("auth-message");
const chatStatus = document.getElementById("chat-status");
const currentUsername = document.getElementById("current-username");
const conversationList = document.getElementById("conversation-list");
const chatForm = document.getElementById("chat-form");
const userInput = document.getElementById("user-input");
const botOutput = document.getElementById("bot-output");
const historyBox = document.getElementById("history-box");
const historyLog = document.getElementById("history-log");
const openHistory = document.getElementById("open-history");
const closeHistory = document.getElementById("close-history");
const thinkButton = document.getElementById("btn-think");

let currentConversationId = null;

document.getElementById("show-login").addEventListener("click", () => {
    loginForm.classList.remove("hidden");
    registerForm.classList.add("hidden");
    authMessage.textContent = "";
});

document.getElementById("show-register").addEventListener("click", () => {
    registerForm.classList.remove("hidden");
    loginForm.classList.add("hidden");
    authMessage.textContent = "";
});

loginForm.addEventListener("submit", (event) => authenticate(event, loginForm, "/auth/login"));
registerForm.addEventListener("submit", (event) => authenticate(event, registerForm, "/auth/register"));

async function authenticate(event, form, endpoint) {
    event.preventDefault();
    authMessage.textContent = "";
    const formData = new FormData(form);

    try {
        const response = await fetch(endpoint, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(Object.fromEntries(formData)),
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || "No se pudo iniciar sesión.");
        await showChat(data.username);
        form.reset();
    } catch (error) {
        authMessage.textContent = error.message || "No se pudo conectar con el servidor.";
    }
}

async function initialize() {
    try {
        const response = await fetch("/auth/me");
        if (response.status === 401) return;
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || "No se pudo verificar la sesión.");
        await showChat(data.username);
    } catch (error) {
        authMessage.textContent = error.message || "No se pudo conectar con el servidor.";
    }
}

async function showChat(username) {
    currentUsername.textContent = username;
    authPanel.hidden = true;
    chatPanel.hidden = false;
    chatStatus.textContent = "";
    currentConversationId = null;
    resetConversation();
    await refreshConversations();
}

async function refreshConversations() {
    const response = await fetch("/conversations");
    const conversations = await response.json();
    if (!response.ok) throw new Error(conversations.detail || "No se cargó el historial.");

    const selectedId = String(currentConversationId ?? "");
    conversationList.replaceChildren();
    const newOption = document.createElement("option");
    newOption.value = "";
    newOption.textContent = "Nueva conversación";
    conversationList.append(newOption);

    for (const conversation of conversations) {
        const option = document.createElement("option");
        option.value = String(conversation.id);
        option.textContent = conversation.title;
        conversationList.append(option);
    }
    conversationList.value = selectedId;
}

function resetConversation() {
    historyLog.replaceChildren();
    botOutput.textContent = "Hola. ¿De qué quieres hablar hoy?";
    setHistoryOpen(false);
    userInput.focus();
}

async function loadConversation(conversationId) {
    const response = await fetch(`/conversations/${conversationId}`);
    const conversation = await response.json();
    if (!response.ok) throw new Error(conversation.detail || "No se pudo abrir la conversación.");

    currentConversationId = conversation.id;
    historyLog.replaceChildren();
    for (const message of conversation.messages) {
        appendMessage(message.role, message.content);
    }
    const lastAnswer = [...conversation.messages]
        .reverse()
        .find((message) => message.role === "assistant");
    botOutput.textContent = lastAnswer?.content || "Hola. ¿De qué quieres hablar hoy?";
    setHistoryOpen(false);
    historyLog.scrollTop = historyLog.scrollHeight;
}

chatForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const prompt = userInput.value.trim();
    if (!prompt) return;

    botOutput.classList.add("thinking");
    botOutput.textContent = "Pensando...";
    thinkButton.disabled = true;
    chatStatus.textContent = "";

    try {
        const endpoint = currentConversationId === null
            ? "/conversations"
            : `/conversations/${currentConversationId}/messages`;
        const response = await fetch(endpoint, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ content: prompt }),
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || "No pude obtener una respuesta.");

        currentConversationId = data.id;
        botOutput.textContent = data.answer;
        const isFirstMessage = historyLog.childElementCount === 0;
        appendMessage("user", prompt);
        appendMessage("assistant", data.answer);
        historyLog.scrollTop = historyLog.scrollHeight;
        if (isFirstMessage) setHistoryOpen(true);
        await refreshConversations();
    } catch (error) {
        botOutput.textContent = error.message || "No pude obtener una respuesta.";
    } finally {
        botOutput.classList.remove("thinking");
        thinkButton.disabled = false;
        userInput.value = "";
        userInput.focus();
    }
});

function appendMessage(role, content) {
    const entry = document.createElement("div");
    entry.className = role === "user" ? "log-user" : "log-bot";
    const label = document.createElement("strong");
    label.textContent = role === "user" ? "Tú: " : "Bot: ";
    entry.append(label, document.createTextNode(content));
    historyLog.append(entry);
}

document.getElementById("new-conversation").addEventListener("click", () => {
    currentConversationId = null;
    conversationList.value = "";
    chatStatus.textContent = "";
    resetConversation();
});

conversationList.addEventListener("change", async () => {
    if (!conversationList.value) {
        currentConversationId = null;
        chatStatus.textContent = "";
        resetConversation();
        return;
    }
    try {
        await loadConversation(Number(conversationList.value));
        chatStatus.textContent = "";
    } catch (error) {
        chatStatus.textContent = error.message || "No se pudo cargar el chat.";
    }
});

document.getElementById("logout-button").addEventListener("click", async () => {
    try {
        const response = await fetch("/auth/logout", { method: "POST" });
        if (!response.ok) throw new Error("No se pudo cerrar la sesión.");
        currentConversationId = null;
        chatPanel.hidden = true;
        authPanel.hidden = false;
        historyLog.replaceChildren();
        loginForm.classList.remove("hidden");
        registerForm.classList.add("hidden");
        authMessage.textContent = "";
    } catch (error) {
        chatStatus.textContent = error.message || "No se pudo cerrar la sesión.";
    }
});

closeHistory.addEventListener("click", () => setHistoryOpen(false));
openHistory.addEventListener("click", () => setHistoryOpen(true));

function setHistoryOpen(isOpen) {
    historyBox.classList.toggle("hidden", !isOpen);
    historyBox.setAttribute("aria-hidden", String(!isOpen));
    openHistory.hidden = isOpen || historyLog.childElementCount === 0;
    openHistory.setAttribute("aria-expanded", String(isOpen));
}

initialize();
