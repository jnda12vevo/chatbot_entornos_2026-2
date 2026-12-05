const chatForm = document.getElementById("chat-form");
const userInput = document.getElementById("user-input");
const botOutput = document.getElementById("bot-output");
const historyBox = document.getElementById("history-box");
const historyLog = document.getElementById("history-log");
const openHistory = document.getElementById("open-history");
const closeHistory = document.getElementById("close-history");
const thinkButton = document.getElementById("btn-think");

chatForm.addEventListener("submit", async (event) => {
    event.preventDefault();

    const prompt = userInput.value.trim();
    if (!prompt) return;

    botOutput.classList.add("thinking");
    botOutput.textContent = "Pensando...";
    thinkButton.disabled = true;

 try {
        const response = await fetch(
            "http://localhost:8000/chat/" + encodeURIComponent(prompt)
        );

        if (!response.ok) {
            throw new Error("El servidor respondió con el estado " + response.status);
        }

        const datos = await response.json();
        const answer =
            datos.Respuesta ??
            datos.respuesta ??
            datos.response ??
            datos.answer ??
            datos.message ??
            datos.text ??
            (typeof datos === "string" ? datos : null);

        if (answer === null || answer === undefined) {
            throw new Error("La respuesta no contiene un texto válido");
        }

        botOutput.textContent = String(answer);
        const isFirstMessage = historyLog.childElementCount === 0;
        historyLog.insertAdjacentHTML(
            "beforeend",
            `<div class="log-user"><strong>Tú:</strong> ${escapeHtml(prompt)}</div>
             <div class="log-bot"><strong>Bot:</strong> ${escapeHtml(String(answer))}</div>`
        );
        historyLog.scrollTop = historyLog.scrollHeight;
        if (isFirstMessage) {
            setHistoryOpen(true);
        }
    } catch (error) {
        botOutput.textContent = "No pude obtener una respuesta.";
        console.error(error);
    } finally {
        botOutput.classList.remove("thinking");
        thinkButton.disabled = false;
        userInput.value = "";
        userInput.focus();
    }
});

closeHistory.addEventListener("click", () => {
    setHistoryOpen(false);
});

openHistory.addEventListener("click", () => {
    setHistoryOpen(true);
});

function setHistoryOpen(isOpen) {
    historyBox.classList.toggle("hidden", !isOpen);
    historyBox.setAttribute("aria-hidden", String(!isOpen));
    openHistory.hidden = isOpen;
    openHistory.setAttribute("aria-expanded", String(isOpen));
}

function escapeHtml(text) {
    const element = document.createElement("div");
    element.textContent = text;
    return element.innerHTML;
}